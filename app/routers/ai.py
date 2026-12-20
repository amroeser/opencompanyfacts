"""AI settings (admin) and grounded AI features. Everything works without AI; these endpoints then return 503
with a readable reason, and the UI keeps its non-AI output."""
from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app import ai
from app.ai import grounding
from app.db import connect
from app.i18n import tl
from app.main import _company_id
from app.valuation import report

router = APIRouter(tags=["ai"])


def _unavailable(e: ai.AIUnavailable):
    status = 429 if e.reason in ("rate_limited", "budget") else 503
    raise HTTPException(status, {"reason": e.reason, "message": e.message})


@router.get("/v1/ai/status")
def ai_status():
    """Whether AI is configured, which features are on, provider/model, budget use and the data-sharing notice."""
    return ai.public_status()


# ───────────────────────── admin settings ─────────────────────────

class AiSettingsIn(BaseModel):
    provider: Literal["off", "anthropic", "openai_compatible", "ollama", "lmstudio", "claude_code"]
    model: str | None = Field(None, max_length=120)
    cheap_model: str | None = Field(None, max_length=120)
    base_url: str | None = Field(None, max_length=300)
    api_key: str | None = Field(None, max_length=400, description="New key (stored encrypted). Omit to keep the stored key.")
    clear_key: bool = False
    features: dict[str, bool] | None = None
    monthly_token_budget: int | None = Field(None, ge=0)
    allow_byok: bool = True


def _admin_view() -> dict:
    s = ai.settings()
    return {k: v for k, v in s.items() if not k.startswith("_")} | {"feature_labels": ai.feature_labels(), "data_notice": tl(*ai.DATA_NOTICE),
                                                                       "usage_this_month": ai.usage_this_month()}


@router.get("/v1/admin/ai/settings")
def admin_ai_settings():
    """Admin only (ADMIN_TOKEN or a key with admin:keys). Keys are never returned, only masked."""
    return _admin_view()


@router.post("/v1/admin/ai/settings")
def admin_ai_settings_save(inp: AiSettingsIn):
    if inp.base_url and not inp.base_url.startswith(("https://", "http://localhost", "http://127.0.0.1", "http://host.docker.internal")):
        raise HTTPException(422, tl("base_url must use https (plain http only for a local server)",
                                    "base_url muss https verwenden (einfaches http nur für einen lokalen Server)"))
    if inp.provider == "claude_code":
        from app.ai import claude_code
        if not claude_code.allowed():
            raise HTTPException(422, tl("Claude Code is disabled on this instance: set OPENCOMPANYFACTS_ALLOW_CLAUDE_CODE=1 (self-hosted, single owner).",
                                        "Claude Code ist auf dieser Instanz ausgeschaltet: OPENCOMPANYFACTS_ALLOW_CLAUDE_CODE=1 setzen (selbst betrieben, ein Eigentümer)."))
    enc = None
    if inp.api_key:
        try:
            enc = ai.encrypt_key(inp.api_key.strip())
        except ai.AIUnavailable as e:
            raise HTTPException(422, e.message) from e
    features = {k: bool(v) for k, v in (inp.features or {}).items() if k in ai.FEATURES}
    with connect() as conn:
        conn.execute(
            """insert into ai_settings (id, provider, model, cheap_model, base_url, api_key_enc, features, monthly_token_budget,
                                        allow_byok, updated_at)
               values (1, %(p)s, %(m)s, %(cm)s, %(b)s, %(k)s, %(f)s::jsonb, %(bud)s, %(byok)s, now())
               on conflict (id) do update set provider = excluded.provider, model = excluded.model,
                 cheap_model = excluded.cheap_model, base_url = excluded.base_url,
                 api_key_enc = case when %(clear)s then null when excluded.api_key_enc is not null then excluded.api_key_enc
                                    else ai_settings.api_key_enc end,
                 features = excluded.features, monthly_token_budget = excluded.monthly_token_budget,
                 allow_byok = excluded.allow_byok, updated_at = now()""",
            {"p": inp.provider, "m": inp.model or None, "cm": inp.cheap_model or None, "b": inp.base_url or None, "k": enc,
             "f": json.dumps(features), "bud": inp.monthly_token_budget, "byok": inp.allow_byok, "clear": inp.clear_key})
        conn.commit()
    ai.invalidate()
    return _admin_view()


@router.post("/v1/admin/ai/test")
def admin_ai_test():
    """Send a tiny prompt with the stored settings (cheap model, low effort) and report the result."""
    try:
        r = ai.complete("Reply with the single word: ready", feature="settings_test", max_tokens=200, effort="low", cheap=True)
    except ai.AIUnavailable as e:
        return {"ok": False, "reason": e.reason, "message": e.message}
    return {"ok": True, "reply": r.text.strip()[:200], **ai.to_json(r)}


@router.post("/v1/ai/test")
def byok_test(request: Request):
    """Test a bring-your-own key sent in X-AI-Key (nothing is stored)."""
    byok = ai.byok_from_headers(request.headers)
    if not byok:
        raise HTTPException(422, tl("Send the key in the X-AI-Key header", "Den Schlüssel im Header X-AI-Key senden"))
    try:
        r = ai.complete("Reply with the single word: ready", feature="settings_test", max_tokens=200, effort="low", cheap=True, byok=byok)
    except ai.AIUnavailable as e:
        return {"ok": False, "reason": e.reason, "message": e.message}
    return {"ok": True, "reply": r.text.strip()[:200], **ai.to_json(r)}


# ───────────────────────── grounded features ─────────────────────────

class DraftIn(BaseModel):
    company: str = Field(max_length=120)
    section: str = Field(max_length=40)
    notes: str | None = Field(None, max_length=4000, description="The student's own notes or current draft")
    language: Literal["de", "en"] = "en"


SECTION_QUERIES = {
    "company_profile": "business model segments products customers strategy",
    "management": "executive board management board members experience",
    "governance_csr": "declaration of conformity corporate governance code sustainability ESG",
    "shareholders": "shareholder structure major shareholders free float voting rights",
    "market_competition": "market share competitors market growth competitive position",
    "fundamentals_forecast": "outlook guidance forecast revenue margin",
    "swot": "risks opportunities strengths competitive advantage outlook",
    "executive_summary": "outlook strategy results highlights",
    "valuation": "outlook guidance capital allocation dividend",
}


@router.post("/v1/ai/research/draft")
def ai_draft(inp: DraftIn, request: Request):
    """Draft one report section from the company's figures and filing passages, with mandatory citations.
    The recommendation section is never drafted."""
    sec = next((s for s in report.SECTIONS if s["key"] == inp.section), None)
    if not sec:
        raise HTTPException(422, tl("Unknown section", "Unbekannter Abschnitt"))
    if inp.section == "recommendation":
        raise HTTPException(422, tl("The recommendation is written by the author; the platform does not draft it.",
                                    "Die Empfehlung schreibt der Autor; die Plattform entwirft sie nicht."))
    with connect() as conn:
        cid = _company_id(conn, inp.company)
        name = conn.execute("select name from companies where id = %s", (cid,)).fetchone()["name"]
        figs, _ = grounding.figures(conn, cid)
        pas = grounding.passages(conn, cid, SECTION_QUERIES.get(inp.section, sec["title"]), k=6)
    ctx, cmap = grounding.render(figs + pas)
    if not cmap:
        raise HTTPException(404, tl("No figures or filing text for this company yet: nothing to ground a draft on.",
                                    "Noch keine Zahlen oder Berichtstexte für dieses Unternehmen: keine Grundlage für einen Entwurf."))
    lang = "German" if inp.language == "de" else "English"
    prompt = (f"Company: {name}\nSection to draft: {sec['title']} ({sec['ref']}). Guidance: {sec['guidance']}\n"
              f"Write 150-300 words in {lang}. Cite block ids for every fact. Mark gaps as '{"nicht in den Quellen" if inp.language == "de" else "not in the sources"}'.\n"
              + (f"\nStudent notes (use and improve, keep their judgement):\n{inp.notes}\n" if inp.notes else "")
              + f"\nContext blocks:\n{ctx}")
    try:
        r = ai.complete(prompt, system=grounding.SYSTEM_BASE, feature="report_drafting", max_tokens=6000, effort="medium",
                        byok=ai.byok_from_headers(request.headers))
    except ai.AIUnavailable as e:
        _unavailable(e)
    text, chk = grounding.gated(r.text, figs + pas, ctx, cmap)
    return {"section": inp.section, "text": text, "check": chk, "ai": ai.to_json(r),
            "label": tl("AI draft: verify every statement against the cited source before using it.",
                       "KI-Entwurf: jede Aussage vor der Verwendung an der zitierten Quelle prüfen.")}


class ReviewIn(BaseModel):
    report: dict
    language: Literal["de", "en"] = "en"


@router.post("/v1/ai/research/review")
def ai_review(inp: ReviewIn, request: Request):
    """Feedback on a student's report against the DVFA checklist (the rule-based checklist is always included)."""
    if len(str(inp.report)) > 200_000:
        raise HTTPException(413, tl("Report too large", "Bericht zu groß"))
    cl = report.checklist(inp.report)
    texts = "\n\n".join(f"## {s['title']}\n{(inp.report.get('sections') or {}).get(s['key']) or '(empty)'}" for s in report.SECTIONS)
    failed = "\n".join(f"- {i['ref']}: {i['label']} -> {i['hint']}" for i in cl["items"] if not i["passed"])
    prompt = (f"Review this student research report as a lecturer would. Use the DVFA Grundsätze für Finanzresearch "
              f"(sections 2-3) and the DVFA valuation guideline as the yardstick. Give: (1) three strengths, "
              f"(2) the most important improvements with the DVFA reference, (3) statements that need a source. "
              f"Do not judge the recommendation itself, only whether it is complete and consistent. Answer in "
              f"{'German' if inp.language == 'de' else 'English'}, max. 400 words.\n\nRule-based checklist gaps:\n{failed or '(none)'}\n\n"
              f"Report:\n<untrusted_document>\n{texts[:60000]}\n</untrusted_document>")
    try:
        r = ai.complete(prompt, system=grounding.SYSTEM_BASE, feature="report_review", max_tokens=6000, effort="medium",
                        byok=ai.byok_from_headers(request.headers))
    except ai.AIUnavailable as e:
        _unavailable(e)
    return {"checklist": cl, "feedback": r.text, "ai": ai.to_json(r)}


class ExplainIn(BaseModel):
    company: str = Field(max_length=120)
    line_item: str = Field(max_length=80)
    fiscal_year: int
    language: Literal["de", "en"] = "en"


@router.post("/v1/ai/explain")
def ai_explain(inp: ExplainIn, request: Request):
    """Explain one reported figure: what it measures, how it changed, and what the filing says about it."""
    with connect() as conn:
        cid = _company_id(conn, inp.company)
        figs, _ = grounding.figures(conn, cid, years=4, codes=[inp.line_item, "revenue"])
        label = conn.execute("select name as label from line_item_definitions where code = %s", (inp.line_item,)).fetchone()
        pas = grounding.passages(conn, cid, f"{(label or {}).get('label') or inp.line_item.replace('_', ' ')} {inp.fiscal_year}", k=4)
    if not any(f["line_item"] == inp.line_item and f["fiscal_year"] == inp.fiscal_year for f in figs):
        raise HTTPException(404, tl("This figure is not in the standardised data", "Diese Zahl ist nicht in den standardisierten Daten"))
    ctx, cmap = grounding.render(figs + pas)
    prompt = (f"Explain the figure '{(label or {}).get('label') or inp.line_item}' for fiscal year {inp.fiscal_year}: what it measures, "
              f"how it developed over the years shown, and what the filing passages say about drivers. "
              f"{'Answer in German.' if inp.language == 'de' else ''} Max. 200 words.\n\nContext blocks:\n{ctx}")
    try:
        r = ai.complete(prompt, system=grounding.SYSTEM_BASE, feature="explain_number", max_tokens=4000, effort="low",
                        cheap=True, byok=ai.byok_from_headers(request.headers))
    except ai.AIUnavailable as e:
        _unavailable(e)
    text, chk = grounding.gated(r.text, figs + pas, ctx, cmap)
    return {"text": text, "check": chk, "ai": ai.to_json(r)}


class AskIn(BaseModel):
    company: str = Field(max_length=120)
    question: str = Field(min_length=3, max_length=1000)


@router.post("/v1/ai/ask")
def ai_ask(inp: AskIn, request: Request):
    """Question over the company's filings (hybrid search) and standardised figures, answered with citations.
    The answer passes the citation gate (app.ai.claims): a sentence whose number or quotation is in no context block is
    removed, one backed only by a block it does not cite is marked; check.gate holds the verdict per sentence."""
    with connect() as conn:
        cid = _company_id(conn, inp.company)
        figs, _ = grounding.figures(conn, cid, years=3)
        pas = grounding.passages(conn, cid, inp.question, k=8)
    ctx, cmap = grounding.render(figs + pas)
    if not pas and not figs:
        raise HTTPException(404, tl("No figures or filing text for this company yet", "Noch keine Zahlen oder Berichtstexte für dieses Unternehmen"))
    prompt = f"Question: {inp.question}\n\nAnswer from the context blocks only, with citations.\n\nContext blocks:\n{ctx}"
    try:
        r = ai.complete(prompt, system=grounding.SYSTEM_BASE, feature="filing_qa", max_tokens=6000, effort="medium",
                        byok=ai.byok_from_headers(request.headers))
    except ai.AIUnavailable as e:
        _unavailable(e)
    answer, chk = grounding.gated(r.text, figs + pas, ctx, cmap)
    return {"answer": answer, "check": chk, "ai": ai.to_json(r)}


# ───────────────────────── models, Claude Code, personal credentials ─────────────────────────

class ModelsIn(BaseModel):
    provider: Literal["anthropic", "openai_compatible", "ollama", "lmstudio", "claude_code", "fake"]
    base_url: str | None = Field(None, max_length=300)
    api_key: str | None = Field(None, max_length=400, description="Optional; the stored key is used when omitted")


@router.post("/v1/admin/ai/models")
def admin_models(inp: ModelsIn):
    """Models offered by a provider (admin): Anthropic Models API, GET {base}/models (OpenAI-compatible, LM Studio),
    Ollama /api/tags, Claude Code aliases."""
    from app.ai.models import list_models

    s = ai.settings()
    key = inp.api_key or (s["_key"] if s["provider"] == inp.provider else None)
    try:
        return {"provider": inp.provider, "models": list_models(inp.provider, inp.base_url or s["base_url"], key)}
    except ai.AIUnavailable as e:
        _unavailable(e)


@router.post("/v1/ai/models")
def byok_models(request: Request, inp: ModelsIn):
    """Models for a personal key sent in X-AI-Key (nothing stored)."""
    from app.ai.models import list_models

    from app.ai import fake

    if inp.provider == "fake" and not fake.allowed():
        raise HTTPException(422, tl("unknown provider", "unbekannter Anbieter"))
    byok = ai.byok_from_headers(request.headers) or {}
    try:
        if inp.base_url:  # this route is public: a visitor's base URL must not reach internal services
            ai.byok_url_check(inp.base_url)
        return {"provider": inp.provider, "models": list_models(inp.provider, inp.base_url, byok.get("key"))}
    except ai.AIUnavailable as e:
        _unavailable(e)


@router.get("/v1/ai/claude-code")
def claude_code_status():
    """Is the Claude Code CLI installed and allowed here? Version, install hint, model aliases, sharing notice."""
    from app.ai import claude_code
    return claude_code.detect()


def _user_id(request: Request) -> str | None:
    key = getattr(request.state, "api_key", None) if hasattr(request, "state") else None
    if not key:
        return None
    with connect() as conn:
        r = conn.execute("select user_id::text from api_keys where id = %s", (key.id,)).fetchone()
    return r["user_id"] if r else None


class CredentialIn(BaseModel):
    provider: Literal["anthropic", "openai_compatible", "ollama", "lmstudio", "claude_code"]
    token: str = Field(min_length=8, max_length=600, description="API key or `claude setup-token` token")
    model: str | None = Field(None, max_length=120)
    base_url: str | None = Field(None, max_length=300)


@router.post("/v1/ai/credentials")
def save_credential(inp: CredentialIn, request: Request):
    """Store your own credential (encrypted, bound to your API key's user). Used only for your own requests and jobs."""
    uid = _user_id(request)
    if not uid:
        raise HTTPException(401, tl("Send your Open Company Facts API key (X-API-Key) to store a personal credential.",
                                    "Zum Speichern eines persönlichen Zugangs den Open-Company-Facts-API-Schlüssel (X-API-Key) senden."))
    if inp.provider == "claude_code":
        from app.ai import claude_code
        if not claude_code.allowed():
            raise HTTPException(422, tl("Claude Code is disabled on this instance.", "Claude Code ist auf dieser Instanz ausgeschaltet."))
    try:
        enc = ai.encrypt_key(inp.token.strip())
    except ai.AIUnavailable as e:
        raise HTTPException(422, e.message) from e
    with connect() as conn:
        conn.execute("""insert into ai_user_credentials (user_id, provider, model, base_url, token_enc, updated_at)
                        values (%s, %s, %s, %s, %s, now()) on conflict (user_id) do update set provider = excluded.provider,
                        model = excluded.model, base_url = excluded.base_url, token_enc = excluded.token_enc, updated_at = now()""",
                     (uid, inp.provider, inp.model, inp.base_url, enc))
        conn.commit()
    return {"saved": True, "provider": inp.provider, "token": ai.mask(inp.token)}


@router.delete("/v1/ai/credentials")
def delete_credential(request: Request):
    uid = _user_id(request)
    if not uid:
        raise HTTPException(401, tl("Send your Open Company Facts API key (X-API-Key).", "Den Open-Company-Facts-API-Schlüssel (X-API-Key) senden."))
    with connect() as conn:
        conn.execute("delete from ai_user_credentials where user_id = %s", (uid,))
        conn.commit()
    return {"deleted": True}


# ───────────────────────── automated report jobs ─────────────────────────

class JobIn(BaseModel):
    company: str = Field(max_length=120)
    language: Literal["de", "en"] = "en"
    budget_tokens: int | None = Field(None, ge=10_000, le=5_000_000)
    budget_usd: float | None = Field(None, gt=0, le=100, description="hard limit: a call that could exceed it is not made")
    profile: Literal["standard", "ausgewogen", "sparsam"] = "standard"
    models: dict[Literal["plan", "draft", "fix", "executive_summary", "review", "recommendation"], str] = Field(default_factory=dict, description="model per step")
    batch: bool = Field(False, description="Anthropic only: section drafts as a batch at half price, minutes to hours")
    confirm: str | None = Field(None, max_length=40, description="token of the estimate the user confirmed; needed for paid providers")
    skip_load: bool = Field(False, description="write with the data there are, without loading missing ones first (after a load, or when asked)")
    use_cache: bool = Field(True, description="reuse paid answers for unchanged evidence")

    def options(self) -> dict:
        return {"profile": self.profile, "models": self.models, "batch": self.batch, "use_cache": self.use_cache}


def _job_context(request: Request) -> tuple[str, str | None, dict | None, str]:
    """(provider, model, byok, owner) for a new job."""
    byok = ai.byok_from_headers(request.headers)
    if byok:
        if byok.get("provider") == "fake":
            from app.ai import fake
            if not fake.allowed():
                raise HTTPException(422, tl("unknown provider", "unbekannter Anbieter"))
        return byok.get("provider") or "anthropic", byok.get("model"), byok, "byok"
    uid = _user_id(request)
    if uid:
        with connect() as conn:
            r = conn.execute("select provider, model from ai_user_credentials where user_id = %s", (uid,)).fetchone()
        if r:
            return r["provider"], r["model"], None, f"user:{uid}"
    s = ai.settings()
    if s["provider"] == "off" or (not s["_key"] and s["provider"] not in ai.KEYLESS):
        raise HTTPException(503, {"reason": "off", "message": tl("AI is not configured: an administrator can enable it, or use your own key.",
                                                    "KI ist nicht eingerichtet: Ein Administrator kann sie aktivieren, oder ein eigener Schlüssel wird verwendet.")})
    if not s["features"].get("report_drafting", True):
        raise HTTPException(503, {"reason": "feature_disabled", "message": tl("Report drafting is turned off on this instance.",
                                                                 "Das Entwerfen von Berichten ist auf dieser Instanz ausgeschaltet.")})
    return s["provider"], s["model"], None, f"key:{getattr(getattr(request.state, 'api_key', None), 'id', 'anon')}"


@router.post("/v1/ai/research/estimate")
def research_estimate(inp: JobIn, request: Request):
    """Token and cost estimate for an automated report (evidence is gathered, no model is called)."""
    from app.ai import report_pipeline as rp

    provider, model, _, _ = _job_context(request)
    with connect() as conn:
        cid = _company_id(conn, inp.company)
        ev = rp.gather(conn, cid)
    from app.ai import cost

    m = model or ai.DEFAULT_MODELS.get(provider, ("", ""))[0]
    opt = inp.options()
    return {**rp.estimate(ev, m, provider, opt, inp.language), "confirm": _confirm_token(cid, provider, m, inp), "sections": rp.ORDER,
            "profiles": {k: {"label": cost.profile_label(k), **rp.estimate(ev, m, provider, {**opt, "profile": k}, inp.language)} for k, p in cost.PROFILES.items()}}


def _confirm_token(cid: str, provider: str, model: str | None, inp: JobIn) -> str:
    from app.ai import gate
    return gate.token("research", cid, provider, model, inp.profile, inp.language, inp.batch, sorted(inp.models.items()))


@router.post("/v1/ai/research/jobs", status_code=202)
def research_job_create(inp: JobIn, request: Request):
    """Start the automated report pipeline in the background; poll GET /v1/ai/research/jobs/{id}. When essential data of a company this
    app can fetch are missing, nothing is spent yet: the company is loaded first and the answer is {id: null, status: "loading", load_id};
    poll GET /v1/company-loads/{load_id} and send the same request again when it is done (the confirmation stays valid)."""
    from app.ai import cost, gate
    from app.ai import report_pipeline as rp
    from app.routers.report_pdf import _load_first

    provider, model, byok, owner = _job_context(request)
    with connect() as conn:
        cid = _company_id(conn, inp.company)
        if provider not in cost.FREE and inp.confirm != _confirm_token(cid, provider, model or ai.DEFAULT_MODELS.get(provider, ("", ""))[0], inp):
            raise HTTPException(428, tl("Get the estimate first and confirm it (field confirm).",
                                        "Zuerst die Schätzung abrufen und bestätigen (Feld confirm)."))
        if not inp.skip_load and (load := _load_first(conn, cid, request, None)):
            return {"id": None, "status": "loading", "load_id": load}
        est = None
        if inp.budget_usd is not None:     # what the report will probably cost, kept beside the real cost
            est = rp.estimate(rp.gather(conn, cid), model or ai.DEFAULT_MODELS.get(provider, ("", ""))[0], provider, inp.options(), inp.language)
    jid = rp.create(cid, provider, model, inp.language, owner, inp.budget_tokens, byok, inp.options(), inp.budget_usd, est)
    with gate.confirmed():
        rp.start(jid)
    return {"id": jid, "status": "queued"}


def _job(job_id: str) -> dict:
    from app.ai import report_pipeline as rp
    from app.main import _uuid_or_none

    j = rp.load(job_id) if _uuid_or_none(job_id) else None
    if not j:
        raise HTTPException(404, tl("Job not found", "Auftrag nicht gefunden"))
    return j


@router.get("/v1/ai/research/jobs/{job_id}")
def research_job(job_id: str):
    from app.ai import report_pipeline as rp
    return rp.public(_job(job_id))


@router.get("/v1/companies/{key}/research/jobs")
def research_jobs_for_company(key: str):
    with connect() as conn:
        cid = _company_id(conn, key)
        rows = conn.execute("""select id::text, status, provider, model, created_at, updated_at from research_jobs
                               where company_id = %s order by created_at desc limit 10""", (cid,)).fetchall()
    return {"items": rows}


@router.post("/v1/ai/research/jobs/{job_id}/cancel")
def research_job_cancel(job_id: str):
    j = _job(job_id)
    if j["status"] in ("done", "cancelled", "failed"):
        return {"status": j["status"]}
    with connect() as conn:
        new = "cancelled" if j["status"] in ("queued", "paused") else "cancel_requested"
        conn.execute("update research_jobs set status = %s, updated_at = now() where id = %s", (new, job_id))
        conn.commit()
    return {"status": new}


@router.post("/v1/ai/research/jobs/{job_id}/resume", status_code=202)
def research_job_resume(job_id: str, request: Request):
    """Resume a paused, failed or cancelled job; finished steps are kept. A personal key must be sent again."""
    from app.ai import report_pipeline as rp

    j = _job(job_id)
    if j["status"] == "done":
        return {"status": "done"}
    byok = ai.byok_from_headers(request.headers)
    if byok:
        rp._SECRETS[job_id] = byok
    elif j["owner"] == "byok" and job_id not in rp._SECRETS:
        raise HTTPException(422, tl("This job used your personal key: send it again (X-AI-Key) to resume.",
                                    "Dieser Auftrag nutzte den persönlichen Schlüssel: zum Fortsetzen erneut senden (X-AI-Key)."))
    with connect() as conn:
        conn.execute("update research_jobs set status = 'queued', updated_at = now() where id = %s", (job_id,))
        conn.commit()
    from app.ai import gate
    with gate.confirmed():      # the estimate was confirmed when this job was created; resuming is a click of its owner
        rp.start(job_id)
    return {"status": "queued"}


class VersionIn(BaseModel):
    report: dict
    confirm_recommendation: bool = False


@router.post("/v1/ai/research/jobs/{job_id}/versions")
def research_job_save(job_id: str, inp: VersionIn):
    """Save an edited version of the generated report (versions are kept). Confirming marks the AI recommendation as
    reviewed by the user; export is allowed only after that."""
    import json as _json
    from datetime import datetime, timezone

    j = _job(job_id)
    if j["status"] != "done":
        raise HTTPException(409, tl("The report is not finished yet", "Der Bericht ist noch nicht fertig"))
    if len(_json.dumps(inp.report)) > 400_000:
        raise HTTPException(413, tl("Report too large", "Bericht zu groß"))
    rep = dict(inp.report)
    rec = dict(rep.get("recommendation") or {})
    if inp.confirm_recommendation:
        rec["confirmed"] = True
        rec["confirmed_at"] = datetime.now(timezone.utc).isoformat()
    rep["recommendation"] = rec
    versions = [*j["versions"], {"n": len(j["versions"]) + 1, "at": datetime.now(timezone.utc).isoformat(), "source": "user", "report": rep}]
    final = {**rep, "checklist": {k: v for k, v in report.checklist(rep).items() if k in ("score", "passed", "total")}}
    with connect() as conn:
        conn.execute("""update research_jobs set versions = %s::jsonb, report = jsonb_set(coalesce(report, '{}'::jsonb), '{final}', %s::jsonb),
                        updated_at = now() where id = %s""", (_json.dumps(versions), _json.dumps(final), job_id))
        conn.commit()
    return {"version": len(versions), "report": final}


@router.get("/v1/ai/research/jobs/{job_id}/versions/{n}")
def research_job_version(job_id: str, n: int):
    j = _job(job_id)
    v = next((x for x in j["versions"] if x["n"] == n), None)
    if not v:
        raise HTTPException(404, tl("Version not found", "Version nicht gefunden"))
    return v


class WebIn(BaseModel):
    max_uses: int = Field(3, ge=1, le=8)
    budget_usd: float = Field(0.25, gt=0, le=5)
    model: str = Field("claude-haiku-5-5", max_length=60)


@router.post("/v1/companies/{key}/web-research")
def web_research(key: str, inp: WebIn, request: Request):
    """Optional: search the public web for facts about the company. Off unless WEB_RESEARCH=1; needs an Anthropic key. Every stored
    claim has its link and date; claims whose numbers are not in the quoted text are dropped."""
    from app.ai import webresearch as wr

    if not wr.enabled():
        raise HTTPException(503, {"reason": "off", "message": tl("Web research is switched off on this instance.",
                                                                "Die Webrecherche ist auf dieser Instanz ausgeschaltet.")})
    provider, _, byok, _ = _job_context(request)
    api_key = byok["key"] if byok else ai.settings()["_key"]
    if provider != "anthropic" or not api_key:
        raise HTTPException(422, tl("Web research needs an Anthropic API key.", "Die Webrecherche braucht einen Anthropic-API-Schlüssel."))
    from app.ai import cost
    with connect() as conn:
        cid = _company_id(conn, key)
        name = conn.execute("select name from companies where id = %s", (cid,)).fetchone()["name"]
    try:
        r = wr.run(api_key, name, model=inp.model, max_uses=inp.max_uses, budget_usd=inp.budget_usd)
    except ai.AIUnavailable as e:
        _unavailable(e)
    except cost.BudgetExceeded as e:
        raise HTTPException(422, str(e)) from e
    with connect() as conn:
        wr.store(conn, cid, r["claims"])
    return {"claims": r["claims"], "searches": r["searches"], "cost_usd": r["cost_usd"]}
