"""Automated research report: a background job that writes a DVFA-structured report with citations.

Steps (each persisted in research_jobs.steps, so a job can be cancelled and resumed):
  1. evidence  gather per section from our own data: standardised figures, the report model's valuation (plan, IDW S 1 value,
               scenarios, market view, peer multiples, cost of equity, net debt; the figures the PDF prints), holdings, governance/ESG, news and
               hybrid search over the company's filings. Every block gets an id ([F3] figure/fact, [P2] passage).
  2. plan      one JSON call: 2-4 key points per section.
  3. draft     per section (chunked: only that section's evidence), mandatory citations.
  4. check     numeric claim check: every number in the draft must appear in the evidence (scaled units allowed).
               Mismatches -> one correction call; anything still unverified is removed deterministically.
  5. review    DVFA checklist (rule-based) + one JSON review call -> at most 3 sections revised once, re-checked.
  6. recommend AI draft recommendation (rating, absolute/relative, reference index, horizon), labelled
               "AI draft, educational, not investment advice"; the user must confirm or edit it before export.
  7. final     report JSON in the format of the web report builder, version 1; later edits add versions.
Works with small local models: short per-section prompts, JSON parsed leniently with retries.
A subscription usage limit pauses the job (status `paused`, `resume_at`); it resumes automatically or on request.
"""
from __future__ import annotations

import contextvars
import json
import re
import threading
import time
from datetime import datetime, timezone

from app import ai
from app.ai import batch as ai_batch
from app.ai import cost, grounding
from app.ai.clean import clean_section
from app.db import connect
from app.i18n import tl
from app.valuation import report, research, workbench

ORDER = ["company_profile", "management", "governance_csr", "shareholders", "market_competition", "fundamentals_forecast",
         "valuation", "swot", "executive_summary"]
QUERIES = {
    "company_profile": "business model segments products customers strategy",
    "management": "executive board management board members experience",
    "governance_csr": "declaration of conformity corporate governance code sustainability ESG",
    "shareholders": "shareholder structure major shareholders free float voting rights",
    "market_competition": "market share competitors market growth competitive position",
    "fundamentals_forecast": "outlook guidance forecast revenue margin",
    "valuation": "outlook guidance capital allocation dividend",
    "swot": "risks opportunities strengths competitive advantage outlook",
    "executive_summary": "outlook strategy results highlights",
}
WORDS = {"executive_summary": "150-250", "swot": "200-300", "valuation": "200-300"}
REC_LABEL = "AI draft, educational, not investment advice"
_SECRETS: dict[str, dict] = {}      # job id -> bring-your-own credential, process memory only (never persisted)
_THREADS: dict[str, threading.Thread] = {}
LOCK = threading.Lock()


# ───────────────────────── evidence ─────────────────────────

def _facts_from_workbench(w: dict) -> list[dict]:
    cur = w.get("currency") or ""
    out = []

    def add(label, text):
        out.append({"kind": "fact", "label": label, "text": text})
    c = w["cost_of_capital"]
    add("WACC", f"{c['wacc']:.2%} (cost of equity {c['cost_of_equity']:.2%}, beta {c['beta']['value']:.2f}, "
                f"risk-free {c['risk_free']['value']:.2%}, MRP {c['mrp']['value']:.2%}; source: Open Company Facts valuation workbench)")
    if w.get("dcf"):
        e = w["dcf"]["entity"]
        add("DCF entity", f"enterprise value {e['enterprise_value']:,.0f} {cur}, equity value "
                          f"{(e['equity_value'] or 0):,.0f} {cur}, per share {e.get('per_share') or 0:,.2f}, terminal value share "
                          f"{(e['terminal_value_share'] or 0):.0%}")
        add("DCF flow to equity", f"equity value {w['dcf']['fte']['equity_value']:,.0f} {cur}, per share {w['dcf']['fte'].get('per_share') or 0:,.2f}")
    if w.get("idw") and w["idw"].get("value"):
        add("IDW S 1 Ertragswert", f"{w['idw']['value']:,.0f} {cur}, per share {w['idw'].get('per_share') or 0:,.2f}, "
                                   f"cost of equity {w['idw']['cost_of_equity']['k']:.2%}")
    if w.get("eva"):
        add("Economic profit", f"enterprise value {w['eva']['enterprise_value']:,.0f} {cur}")
    m = w["multiples"]
    if m.get("available"):
        for k, a in m["aggregate"].items():
            if a.get("value"):
                add(f"Peer {m['labels'][k]}", f"{m['central_measure']} {a['value']:.1f}x across {a['n']} peers ({m['peer_basis']})")
    if m.get("peers"):
        add("Peer group", ", ".join(p["name"] for p in m["peers"][:10]))
    if w.get("price"):
        add("Share price", f"{w['price']['close']:,.2f} {w['price']['currency']} on {w['price']['date']}")
    if w["net_debt"].get("net_debt") is not None:
        add("Net debt", f"{w['net_debt']['net_debt']:,.0f} {cur} ({w['net_debt']['as_of']})")
    if w.get("model"):
        y = w["model"]["years"]
        add("Forecast (model)", "; ".join(f"{r['year']}: revenue {r['income_statement']['revenue']:,.0f}, EBIT "
                                          f"{r['income_statement']['ebit']:,.0f}" for r in y[:3]) + f" {cur} (Open Company Facts forecast model, "
                                                                                                  "driver-based, not company guidance)")
    return out


def _facts_from_report(m: dict) -> list[dict]:
    """Valuation facts from the report model (app.report_pdf.data.build): the numbers the PDF prints, so text and tables agree.
    No value in the model: that, with its reasons, is the fact; no number from another method stands in for it."""
    cur = m.get("currency") or ""
    out = []

    def add(label, text):
        out.append({"kind": "fact", "label": label, "text": text})
    src = "Open Company Facts report model"
    if m.get("price"):
        add("Share price", f"{m['price']['close']:,.2f} {m['price'].get('currency') or cur} on {m['price']['date']}")
    if m.get("net_debt") is not None:
        add("Net debt", f"{m['net_debt']:,.0f} {cur} (fiscal year {m.get('base')})")
    if m.get("type") == "financial":
        ev = m.get("equity_value") or {}
        if ev.get("missing"):
            add("Valuation", f"no value from equity and return on equity; missing: {', '.join(ev['missing'])} ({src})")
        else:
            it = ev["items"]
            add("Value from equity (IDW S 1)", f"per share {it['base']['idw']:,.2f} {cur} at a return on equity of {it['base']['roe']:.1%}; "
                                               f"cost of equity {ev['k_after']:.2%} after personal taxes, beta {ev['beta']['beta']:.2f} ({ev['beta']['source']}), "
                                               f"base rate {ev['base_rate']['rate']:.2%} ({src})")
        return out
    if m.get("type") != "full":
        why = ", ".join(m.get("missing") or []) or "no plan"
        add("Valuation", f"no value per share in this report; reason: {why} ({src}). Do not derive one.")
        return out
    pa, v, d = m["params"], m["value"], m["drivers"]
    ke = v["cost_of_equity"]
    add("Cost of equity", f"{v['k']:.2%} after personal taxes (Tax-CAPM, IDW S 1): base rate {pa['base_rate']:.2%}, beta {pa['beta']:.2f} "
                          f"({m['beta']['source']}), market risk premium after personal taxes {pa['mrp']:.2%}, growth deduction {pa['growth']:.2%}; "
                          f"risk premium {ke['risk_premium']:.2%} ({src})")
    sc = m["scenarios"]["items"]
    add("Value IDW S 1 (base case)", f"equity value {v['equity_value']:,.0f} {cur}, per share {v['per_share']:,.2f} {cur} ({src})")
    cases = ", ".join(f"{k} {sc[k]['per_share']:,.2f}" for k in ("down", "base", "up") if sc.get(k) and sc[k].get("per_share"))
    w = m["scenarios"].get("weighted")
    add("Scenarios per share", f"{cases} {cur}" + (f"; probability-weighted {w:,.2f} {cur}" if w else "") + f" ({src})")
    rows = sc["base"]["rows"]
    t0 = d.get("tax0") if d.get("tax0") is not None else d["tax"]
    add("Plan (base case)", "; ".join(f"{r['year']}: revenue {r['revenue']:,.0f}, EBIT {r['ebit']:,.0f} ({r['ebit'] / r['revenue']:.1%}), tax rate "
                                      f"{r.get('tax_rate', d['tax']):.1%}" for r in rows[:3]) +
        f" {cur}; lasting EBIT margin {d['margin']:.1%}, lasting tax rate {d['tax']:.1%}" + (f" (own average {t0:.1%})" if abs(t0 - d["tax"]) >= 0.0005 else "") +
        f" (rule-based extrapolation by {src}, not company guidance)")
    mv = m.get("market_view") or {}
    if mv.get("dcf"):
        x = mv["dcf"]
        add("Market view DCF", f"per share {x['per_share']:,.2f} {cur} at a cost of equity of {x['k']:.2%} before personal taxes "
                               f"(market risk premium {x['mrp']:.2%}); terminal value share {x['tv_share']:.0%} ({src})")
    if mv.get("dcf_last_margin") and not (mv.get("dcf") and abs(mv["dcf_last_margin"]["per_share"] - mv["dcf"]["per_share"]) < 0.005 * abs(mv["dcf"]["per_share"])):
        x = mv["dcf_last_margin"]
        add("Market view DCF at last margin", f"per share {x['per_share']:,.2f} {cur} if the last margin of {x['margin']:.1%} holds ({src})")
    names = {"pe": "P/E", "pb": "P/B", "ev_ebit": "EV/EBIT"}
    for k, a in (mv.get("multiples") or {}).items():
        add(f"Peer {names.get(k, k)}", f"median {a['median']:.1f}x across {a['n']} peers, implied {a['per_share']:,.2f} {cur} per share ({src})")
    pe = m.get("peers") or {}
    if pe.get("rows"):
        add("Peer group", ", ".join(r["name"] for r in pe["rows"][:10]) + (f" ({pe['note']})" if pe.get("note") else ""))
    elif pe.get("note"):
        add("Peer group", f"none: {pe['note']}")
    return out


def _facts_from_prefill(key: str, f: dict) -> tuple[list[dict], list[dict]]:
    facts, passages = [], []
    for i in f.get("items") or []:
        if i.get("value"):
            facts.append({"kind": "fact", "label": i["label"], "text": str(i["value"])})
    for e in (f.get("esg_values") or [])[:8]:
        facts.append({"kind": "figure", "line_item": e["label"], "fiscal_year": e["fiscal_year"], "value": float(e["value"]),
                      "currency": e.get("unit"), "filing_id": e.get("source_filing_id"), "page": e.get("source_page"),
                      "filing_title": "sustainability data"})
    for h in (f.get("institutional_13f") or [])[:6]:
        facts.append({"kind": "fact", "label": "13F holder", "text": f"{h['manager']} ({h.get('period_end')})"})
    for n in (f.get("news") or [])[:5]:
        facts.append({"kind": "fact", "label": "News", "text": f"{n['title']} ({n.get('source_name')}, {n.get('date')})"})
    for p in (f.get("peers") or [])[:8]:
        facts.append({"kind": "fact", "label": "Peer", "text": p["name"]})
    for k in ("passages", "declaration_of_conformity", "off_balance_sheet"):
        for p in f.get(k) or []:
            passages.append({"kind": "passage", "chunk_id": p["chunk_id"], "filing_id": p["filing_id"],
                             "filing_title": p["filing_title"], "page": p.get("page_from"), "text": p["text"]})
    return facts, passages


def gather(conn, cid: str, max_figures: int = 30) -> dict:
    figs, cur = grounding.figures(conn, cid, years=4)
    try:
        w = workbench.run(conn, cid, {})
    except Exception as e:  # noqa: BLE001 - the report can still be written without the workbench
        w, wb_error = None, str(e)
    else:
        wb_error = None
    pre = research.prefill(conn, cid)
    dss_facts = _decision_support(conn, cid)
    name = pre["company"]["name"]
    sections: dict[str, list[dict]] = {}
    try:      # the numbers the PDF prints; the workbench only when the report model fails
        from app.report_pdf import data as report_data
        wfacts, vsource = _facts_from_report(report_data.build(conn, cid)), "report"
    except Exception:  # noqa: BLE001
        wfacts, vsource = (_facts_from_workbench(w) if w else []), "workbench"
    for key in ORDER:
        f, p = _facts_from_prefill(key, pre["facts"].get(key) or {})
        extra = grounding.passages(conn, cid, QUERIES[key], k=4)
        seen = {x["chunk_id"] for x in p}
        p += [x for x in extra if x["chunk_id"] not in seen]
        blocks = figs[:max_figures] + f
        if key in ("valuation", "executive_summary", "fundamentals_forecast", "swot"):
            blocks += wfacts + dss_facts
        sections[key] = blocks + p[:5]
    return {"company": pre["company"], "name": name, "currency": cur, "sections": sections, "workbench": _wb_summary(w), "valuation_source": vsource,
            "workbench_error": wb_error, "sources": pre["suggested_sources"], "disclaimer": pre["default_disclaimer"]}


def _decision_support(conn, cid: str) -> list[dict]:
    """Decision-support result (Röser 2026) for a neutral profile: score, risk fit, category findings."""
    try:
        from app.dss import report as dss_report

        d = dss_report.build(conn, cid, "neutral", use_llm=False)
    except Exception:  # noqa: BLE001 - optional evidence
        return []
    out = [{"kind": "fact", "label": "Decision support total",
            "text": f"{(d.get('total') or {}).get('score')} of 100 for a neutral risk profile (Open Company Facts decision support)"}]
    fit = (d.get("risk_fit") or {}).get("text")
    if fit:
        out.append({"kind": "fact", "label": "Risk fit", "text": fit})
    for k, o in (d.get("outputs") or {}).items():
        for line in (o.get("lines") or [])[:2]:
            out.append({"kind": "fact", "label": f"Decision support: {k}", "text": f"{line.get('text')} (source: {line.get('source') or 'opencompanyfacts'})"})
    return out[:14]


def _wb_summary(w: dict | None) -> dict | None:
    if not w:
        return None
    ff = w["football_field"]
    mids = [r["mid"] for r in ff["ranges"] if not r["method"].startswith("Market")]
    lo = hi = None
    if len(mids) >= 2:
        s = sorted(mids)
        lo, hi = s[len(s) // 4], s[(3 * len(s)) // 4]
    methods = [m for m, ok in (("dcf", w.get("dcf")), ("fte", w.get("dcf")), ("idw", (w.get("idw") or {}).get("value")),
                               ("eva", w.get("eva")), ("multiples", w["multiples"].get("available"))) if ok]
    return {"methods": methods, "peer_count": w["multiples"]["peer_count"], "peer_reason": w["multiples"]["peer_reason"] or "",
            "multiple_years": w["multiples"]["forecast_years"], "central_measure": w["multiples"]["central_measure"],
            "net_debt_items": [i["label"] for i in w["net_debt"]["items"] if i["included"]],
            "risk_free": w["cost_of_capital"]["risk_free"]["value"], "mrp": w["cost_of_capital"]["mrp"]["value"],
            "beta": w["cost_of_capital"]["beta"]["value"], "weights_basis": w["cost_of_capital"]["weights"]["basis"],
            "tv_share": (w.get("dcf") or {}).get("entity", {}).get("terminal_value_share"),
            "terminal_growth": (w.get("dcf") or {}).get("terminal_growth", {}).get("value"),
            "terminal_growth_rationale": "Below long-run inflation expectations (KPMG 2024 survey average 1.3%).",
            "forecast_years": len((w.get("model") or {}).get("years") or []), "chosen_low": lo, "chosen_high": hi,
            "unit": ff["unit"], "currency": w.get("currency"),
            "rationale": "AI draft: interquartile range of the base values of all methods; review and replace with your own choice."}


# ───────────────────────── estimate ─────────────────────────

def _options(job: dict) -> dict:
    return job.get("options") or {}


def _profile(job: dict) -> cost.Profile:
    return cost.PROFILES.get(_options(job).get("profile") or "standard", cost.PROFILES["standard"])


def evidence_for(ev: dict, key: str, prof: cost.Profile) -> tuple[str, str, dict]:
    """(shared prefix, section part, citation map). The figures every section starts with are the prefix, byte for byte the
    same in every call, so the provider's prompt cache works; the section part holds only what this section needs."""
    blocks = ev["sections"][key]
    lists = list(ev["sections"].values())
    n = 0
    while n < min(len(x) for x in lists) and all(x[n] == lists[0][n] for x in lists):
        n += 1
    shared, rest = blocks[:min(n, prof.figures)], blocks[n:]
    passages = [b for b in rest if b["kind"] == "passage"][:prof.passages]
    if prof.passage_chars < 1800:
        passages = [{**b, "text": b["text"][:prof.passage_chars]} for b in passages]
    use = shared + [b for b in rest if b["kind"] != "passage"] + passages
    full, cmap = grounding.render(use)
    prefix = grounding.render(shared)[0]
    return prefix, full[len(prefix):].strip(), cmap


def _prefix(ev: dict, figures: str, lang: str) -> str:
    from app.ai.clean import GAP
    return (f"Company: {ev['name']}\nWrite in {'German' if lang == 'de' else 'English'}. Cite block ids like [F2] for every fact. Use only numbers that "
            f"appear in the blocks. Write '{GAP.get(lang, GAP['en'])}' where information is missing. Return only the text of the report: no notes "
            f"to the reviewer, no list of changes, no remarks about these instructions or the block ids.\n\nContext blocks shared by all sections:\n{figures}")


def _draft_prompt(job: dict, key: str, plan: list[str], part: str, feedback: str | None = None) -> str:
    sec = _section(key)
    prior = ""
    if key == "executive_summary":
        prior = "\n\nSections written so far (summarise, keep their citations):\n" + "\n\n".join(
            f"## {_section(k)['title']}\n{v['text']}" for k, v in job["report"]["sections_full"].items() if v.get("text"))[:12000]
    return (f"TASK: {'revise' if feedback else 'draft'}\nSection: {sec['title']} ({sec['ref']}). Guidance: {sec['guidance']}\n"
            f"Key points to cover: {'; '.join(plan) or 'use your judgement from the evidence'}\n"
            + (f"Reviewer feedback to address: {feedback}\nCurrent text:\n{job['report']['sections_full'][key]['text']}\n" if feedback else "")
            + f"Write {WORDS.get(key, '150-250')} words.{prior}\n\nContext blocks for this section:\n{part}")


def estimate(ev: dict, model: str | None, provider: str, options: dict | None = None, lang: str = "de") -> dict:
    """Tokens and cost before the start, from the real prompts of this report (counted locally, no call)."""
    prof = cost.PROFILES.get((options or {}).get("profile") or "standard", cost.PROFILES["standard"])
    chosen = (options or {}).get("models")
    job = {"report": {"sections_full": {}}}

    def m(step: str) -> str | None:
        return cost.model_for(step, prof, provider, model, chosen)

    calls = []
    for key in ORDER:
        figs, part, _ = evidence_for(ev, key, prof)
        pre = _prefix(ev, figs, lang)
        step = "executive_summary" if key == "executive_summary" else "draft"
        prompt = _draft_prompt(job, key, [], part) + ("x" * 12000 if key == "executive_summary" else "")
        calls.append({"step": step, "model": m(step), "prefix": grounding.SYSTEM_BASE + pre, "prompt": prompt, "out": 650, "effort": prof.effort, "times": 1})
        # assumption: 40 % of the drafts need the one correction call
        calls.append({"step": "fix", "model": m("fix"), "prefix": grounding.SYSTEM_BASE + pre, "prompt": prompt[:len(part) + 800] + "x" * 1800, "out": 650, "effort": prof.effort, "times": 0.4})
    if prof.plan:
        calls.append({"step": "plan", "model": m("plan"), "prefix": "", "prompt": "x" * 8000, "out": 700, "effort": "low", "times": 1})
    if prof.review:
        calls.append({"step": "review", "model": m("review"), "prefix": "", "prompt": "x" * 16000, "out": 400, "effort": "low", "times": 1})
        calls.append({"step": "draft", "model": m("draft"), "prefix": calls[0]["prefix"], "prompt": calls[0]["prompt"], "out": 650, "effort": prof.effort, "times": 3})
    calls.append({"step": "recommendation", "model": m("recommendation"), "prefix": "", "prompt": "x" * 6000, "out": 300, "effort": "low", "times": 1})
    e = cost.estimate(calls, bool((options or {}).get("batch")) and provider == "anthropic")
    free = provider in cost.FREE
    return {**e, "cost_usd": 0.0 if free else e["cost_usd"], "provider": provider, "model": m("draft"), "profile": prof.key,
            "cost_note": (tl("Counts toward your Claude subscription's usage limits (no per-token bill).",
                             "Zählt auf die Nutzungslimits des Claude-Abonnements (keine Abrechnung je Token).") if provider == "claude_code"
                          else tl("Local model: no API cost.", "Lokales Modell: keine API-Kosten.") if free
                          else tl("Price unknown for this model.", "Preis für dieses Modell unbekannt.") if e["cost_usd"] is None
                          else tl("Estimate: tokens are counted locally from text length; thinking and corrections are assumed.",
                                  "Schätzung: Tokens werden lokal aus der Textlänge gezählt; Denkschritte und Korrekturen sind eingerechnet."))}


# ───────────────────────── model calls ─────────────────────────

def _json(text: str) -> dict | None:
    t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    m = re.search(r"\{.*\}", t, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        return None


class Budget(Exception):
    pass


def _provider_model(job: dict, step: str) -> tuple[str, str | None]:
    """(provider, model) of a step. The instance's model stays the default unless the job's profile or choice names another."""
    cred = _SECRETS.get(str(job["id"])) or _user_credential(job)
    if cred:
        provider = cred.get("provider") or "anthropic"
        default = cred.get("model") or ai.DEFAULT_MODELS.get(provider, ("", ""))[0]
    else:
        s = ai.settings()
        provider, default = s["provider"], s["model"]
    return provider, cost.model_for(step, _profile(job), provider, default, _options(job).get("models"))


def _spend(job: dict, provider: str, model: str | None, tin: int, tout: int, meta: dict, batch: bool = False) -> None:
    job["tokens_in"] += tin
    job["tokens_out"] += tout
    job["cost_usd"] = float(job.get("cost_usd") or 0) + cost.result_usd(provider, model, tin, tout, meta, batch)


def _call(job: dict, prompt: str, *, step: str = "draft", prefix: str | None = None, schema: dict | None = None, max_tokens: int | None = None,
          effort: str | None = None, retry: int = 0) -> str:
    prof = _profile(job)
    provider, model = _provider_model(job, step)
    effort, max_tokens = effort or prof.effort, max_tokens or prof.max_tokens
    key = cost.cache_key(job.get("owner"), provider, model, effort, grounding.SYSTEM_BASE, prefix, prompt + ("#" * retry), schema)
    use_cache = _options(job).get("use_cache", True)
    hit = cost.cache_get(key) if use_cache else None
    if hit:
        job["model"] = hit["model"]
        job["report"]["cached_calls"] = job["report"].get("cached_calls", 0) + 1
        return hit["text"]
    if job.get("budget_tokens") and job["tokens_in"] + job["tokens_out"] >= job["budget_tokens"]:
        raise Budget(f"token budget of {job['budget_tokens']:,} reached")
    try:
        max_tokens = cost.reserve(provider, model, grounding.SYSTEM_BASE + (prefix or "") + prompt, max_tokens, float(job["budget_usd"]) if job.get("budget_usd") is not None else None,
                                  float(job.get("cost_usd") or 0), fallback=model in ai.FALLBACK_MODELS)
    except cost.BudgetExceeded as e:
        raise Budget(str(e)) from e
    r = ai.complete(prompt, system=grounding.SYSTEM_BASE, feature="report_drafting", max_tokens=max_tokens, effort=effort,
                    byok=_SECRETS.get(str(job["id"])) or _user_credential(job), model=model, prefix=prefix, schema=schema)
    _spend(job, r.provider, r.model, r.input_tokens, r.output_tokens, r.meta)
    job["model"] = r.model
    if use_cache and r.stop_reason != "max_tokens":    # a cut-off answer is not worth keeping
        cost.cache_put(key, r.model, r.text, r.input_tokens, r.output_tokens)
    return r.text


def _call_json(job: dict, prompt: str, keys: tuple[str, ...], retries: int = 2, step: str = "plan", schema: dict | None = None) -> dict:
    last = ""
    for i in range(retries + 1):
        text = _call(job, prompt + ("" if i == 0 else f"\n\nYour previous answer was not valid JSON with keys {keys}. "
                                                      "Answer with one JSON object only."), step=step, schema=schema, max_tokens=3000, effort="low", retry=i)
        last = text
        d = _json(text)
        if d is not None and all(k in d for k in keys):
            return d
    raise ValueError(f"no valid JSON after {retries + 1} attempts: {last[:120]}")


def _obj(**props) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


STR = {"type": "string"}
PLAN_SCHEMA = _obj(sections=_obj(**{k: {"type": "array", "items": STR} for k in ORDER}))
REVIEW_SCHEMA = _obj(issues={"type": "array", "items": _obj(section={"type": "string", "enum": ORDER}, fix=STR)})
REC_SCHEMA = _obj(rating=STR, type={"type": "string", "enum": ["absolute", "relative"]}, reference_index={"anyOf": [STR, {"type": "null"}]},
                  horizon_months={"type": "integer"}, rationale=STR)
BATCH_POLL_S = 30


def _batch_drafts(job: dict, ev: dict, plan: dict, lang: str) -> None:
    """Drafts of all sections but the summary as one Message Batch (half price). The answers go into the answer cache, where the
    normal drafting step finds them; anything refused or failed is simply drafted by a normal call."""
    provider, model = _provider_model(job, "draft")
    cred = _SECRETS.get(str(job["id"])) or _user_credential(job)
    key = cred["key"] if cred else ai.settings()["_key"]
    if provider != "anthropic" or not key or not model:
        return
    prof, reqs, keys, worst = _profile(job), [], {}, 0.0
    for k in ORDER:
        if k == "executive_summary" or _step(job, f"draft:{k}")["status"] == "done":
            continue
        figs, part, _ = evidence_for(ev, k, prof)
        prefix, prompt = _prefix(ev, figs, lang), _draft_prompt(job, k, plan.get(k) or [], part)
        ck = cost.cache_key(job.get("owner"), provider, model, prof.effort, grounding.SYSTEM_BASE, prefix, prompt, None)
        keys[k] = ck
        if _options(job).get("use_cache", True) and cost.cache_get(ck):
            continue
        reqs.append({"custom_id": k, "params": ai.anthropic_params(model, grounding.SYSTEM_BASE, [{"role": "user", "content": prompt}], prof.max_tokens, prof.effort, prefix)})
        r = cost.rates(model)
        worst += cost.BATCH * (cost.safe_tokens(grounding.SYSTEM_BASE + prefix + prompt) * (r[0] if r else 0) * cost.CACHE_WRITE + prof.max_tokens * (r[1] if r else 0)) / 1e6
    bid = job["report"].get("batch_id")
    if not bid:
        if not reqs:
            return
        if job.get("budget_usd") is not None and (cost.rates(model) is None or float(job.get("cost_usd") or 0) + worst > float(job["budget_usd"])):
            raise Budget(f"Budget of USD {float(job['budget_usd']):.2f} is too small for the batch (worst case USD {worst:.4f}).")
        bid = ai_batch.submit(key, reqs)
        job["report"]["batch_id"] = bid       # kept: a restart waits for the same batch instead of paying again
        _save(job)
    while not ai_batch.ended(key, bid):
        if _cancelled(str(job["id"])):
            ai_batch.cancel(key, bid)
            raise _Cancel()
        time.sleep(BATCH_POLL_S)
    for k, r in ai_batch.results(key, bid).items():
        _spend(job, provider, r["model"], r["tin"], r["tout"], r["meta"], batch=True)
        if r["stop"] == "end_turn" and k in keys:
            cost.cache_put(keys[k], r["model"], r["text"], r["tin"], r["tout"])
    job["report"]["batch_id"] = None
    job["report"]["batch_done"] = True
    _save(job)


def _user_credential(job: dict) -> dict | None:
    owner = job.get("owner") or ""
    if not owner.startswith("user:"):
        return None
    with connect() as conn:
        r = conn.execute("select provider, model, base_url, token_enc from ai_user_credentials where user_id = %s",
                         (owner[5:],)).fetchone()
    if not r:
        return None
    key = ai.decrypt_key(r["token_enc"])
    return {"key": key, "provider": r["provider"], "model": r["model"], "base_url": r["base_url"]} if key else None


# ───────────────────────── steps ─────────────────────────

def _section(key: str) -> dict:
    return next(s for s in report.SECTIONS if s["key"] == key)


def draft_section(job: dict, ev: dict, key: str, plan: list[str], lang: str, feedback: str | None = None) -> dict:
    figs, part, cmap = evidence_for(ev, key, _profile(job))
    ctx = f"{figs}\n\n{part}"
    prefix = _prefix(ev, figs, lang)
    text = _call(job, _draft_prompt(job, key, plan, part, feedback), step="executive_summary" if key == "executive_summary" else "draft", prefix=prefix).strip()
    chk = grounding.check(text, ctx, cmap)
    fixes = 0
    if chk["unverified_numbers"] or chk["unknown_citations"]:
        fixes = 1
        fix = (f"TASK: fix\nThese numbers are not in the evidence: {', '.join(chk['unverified_numbers']) or 'none'}. "
               f"These citation ids do not exist: {', '.join(chk['unknown_citations']) or 'none'}. Rewrite the draft: correct each "
               "number from the context blocks or remove the claim. Keep all other text and citations.\n"
               f"<draft>\n{text}\n</draft>\n\nContext blocks for this section:\n{part}")
        text = _call(job, fix, step="fix", prefix=prefix).strip() or text
        chk = grounding.check(text, ctx, cmap)
    removed: list[str] = []
    if chk["unverified_numbers"] or chk["unknown_citations"]:
        text, removed = grounding.strip_unverified(text, chk["unverified_numbers"], chk["unknown_citations"])
        chk = grounding.check(text, ctx, cmap)
    text = clean_section(text, lang)
    return {"text": text, "citations": chk["citations"], "unverified_numbers": chk["unverified_numbers"],
            "removed_sentences": removed, "fix_calls": fixes, "ai_generated": True}


def build_report(job: dict, ev: dict) -> dict:
    full = job["report"]["sections_full"]
    wb = ev.get("workbench") or {}
    rec = job["report"].get("recommendation") or {}
    return {
        "version": 1, "company": ev["company"]["slug"], "product_type": "basis",
        "sections": {k: v["text"] for k, v in full.items()},
        "citations": {k: v["citations"] for k, v in full.items()},
        "meta": {"author": f"AI draft ({job.get('model') or job['provider']}) for review by the student",
                 "supervisory_authority": "none (student exercise; DVFA principles followed as a structure)",
                 "conflicts_of_interest": "none known (AI draft)", "sources": ev["sources"], "disclaimer": ev["disclaimer"],
                 "documentation_date": datetime.now(timezone.utc).date().isoformat(),
                 "price_reference": next((b["text"] for b in ev["sections"]["valuation"] if b.get("label") == "Share price"), "")},
        "valuation": {k: v for k, v in wb.items() if k not in ("unit", "currency")},
        "valuation_source": ev.get("valuation_source") or "workbench",      # "report": the figures are the report model's
        "recommendation": rec,
    }


def _steps_init() -> list[dict]:
    steps = [{"key": "evidence", "title": "Gather evidence", "status": "pending"}, {"key": "plan", "title": "Plan", "status": "pending"}]
    steps += [{"key": f"draft:{k}", "title": _section(k)["title"], "status": "pending"} for k in ORDER]
    steps += [{"key": "review", "title": "DVFA checklist review", "status": "pending"},
              {"key": "recommendation", "title": "Recommendation (AI draft)", "status": "pending"},
              {"key": "final", "title": "Final report", "status": "pending"}]
    return steps


def _save(job: dict, **extra) -> None:
    job["updated"] = time.time()
    with connect() as conn:
        conn.execute(
            """update research_jobs set status = %(status)s, steps = %(steps)s::jsonb, report = %(report)s::jsonb,
                      evidence = coalesce(%(evidence)s::jsonb, evidence), versions = %(versions)s::jsonb, error = %(error)s,
                      resume_at = %(resume_at)s, cost_usd = %(cost)s, tokens_in = %(tin)s, tokens_out = %(tout)s, model = %(model)s, updated_at = now()
               where id = %(id)s""",
            {"status": job["status"], "steps": json.dumps(job["steps"]), "report": json.dumps(job["report"]),
             "evidence": json.dumps(extra["evidence"]) if extra.get("evidence") is not None else None,
             "versions": json.dumps(job["versions"]), "error": job.get("error"), "resume_at": job.get("resume_at"),
             "cost": float(job.get("cost_usd") or 0), "tin": job["tokens_in"], "tout": job["tokens_out"], "model": job.get("model"), "id": job["id"]})
        conn.commit()


def load(job_id: str) -> dict | None:
    with connect() as conn:
        r = conn.execute("select * from research_jobs where id = %s", (job_id,)).fetchone()
    if not r:
        return None
    j = dict(r)
    j["id"] = str(j["id"])
    j["company_id"] = str(j["company_id"])
    j["report"] = j["report"] or {"sections_full": {}}
    j["resume_at"] = j["resume_at"].isoformat() if j.get("resume_at") else None
    return j


def _cancelled(job_id: str) -> bool:
    with connect() as conn:
        r = conn.execute("select status from research_jobs where id = %s", (job_id,)).fetchone()
    return bool(r and r["status"] in ("cancel_requested", "cancelled"))


def _step(job: dict, key: str) -> dict:
    return next(s for s in job["steps"] if s["key"] == key)


def run(job_id: str) -> None:
    """Execute (or resume) a job; steps already `done` are skipped."""
    job = load(job_id)
    if not job or job["status"] in ("done", "cancelled"):
        return
    if not job["steps"]:
        job["steps"] = _steps_init()
    job["status"], job["error"], job["resume_at"] = "running", None, None
    _save(job)
    lang = job.get("language") or "en"
    try:
        ev = job.get("evidence")
        if _step(job, "evidence")["status"] != "done" or not ev:
            s = _step(job, "evidence")
            s["status"] = "running"
            _save(job)
            with connect() as conn:
                ev = gather(conn, job["company_id"])
            s.update(status="done", note=f"{sum(len(v) for v in ev['sections'].values())} evidence blocks")
            _save(job, evidence=ev)
        plan = job["report"].get("plan") or {}
        if _step(job, "plan")["status"] != "done":
            s = _step(job, "plan")
            s["status"] = "running"
            _save(job)
            with_plan = _profile(job).plan
            outline = "\n".join(f"- section {k}: {_section(k)['title']}" for k in ORDER)
            figs = grounding.render(ev["sections"]["fundamentals_forecast"][:25])[0]
            try:
                if not with_plan:
                    raise ValueError("skipped by the cost profile")
                d = _call_json(job, f"TASK: plan\nCompany: {ev['name']}. Plan a DVFA equity research report. For each section give "
                                    f"2-4 short key points (no numbers). Return JSON {{\"sections\": {{key: [points]}}}}.\n"
                                    f"Sections:\n{outline}\n\nSome facts:\n{figs[:6000]}", ("sections",), schema=PLAN_SCHEMA)
                plan = {k: [str(x) for x in (v or [])][:4] for k, v in (d.get("sections") or {}).items()}
                s.update(status="done")
            except ValueError as e:
                plan, s["status"], s["note"] = {}, "done", f"no plan ({e}); sections drafted from guidance"
            job["report"]["plan"] = plan
            _save(job)
        if _options(job).get("batch") and not job["report"].get("batch_done"):
            _batch_drafts(job, ev, plan, lang)
        for key in ORDER:
            s = _step(job, f"draft:{key}")
            if s["status"] == "done":
                continue
            if _cancelled(job_id):
                raise _Cancel()
            s["status"] = "running"
            _save(job)
            r = draft_section(job, ev, key, plan.get(key) or [], lang)
            job["report"]["sections_full"][key] = r
            s.update(status="done", note=(f"{len(r['citations'])} citations"
                                          + (f", {len(r['removed_sentences'])} unverified sentence(s) removed" if r["removed_sentences"] else "")
                                          + (", corrected once" if r["fix_calls"] else "")))
            _save(job)
        s = _step(job, "review")
        if s["status"] != "done":
            s["status"] = "running"
            _save(job)
            cl = report.checklist(build_report(job, ev))
            gaps = [i for i in cl["items"] if not i["passed"] and i["id"].startswith("section:")]
            texts = "\n\n".join(f"## {k}\n{v['text']}" for k, v in job["report"]["sections_full"].items())[:30000]
            issues = []
            try:
                if not _profile(job).review:
                    raise ValueError("skipped by the cost profile; the rule-based checklist still runs")
                d = _call_json(job, "TASK: review\nReview this AI-drafted research report against the DVFA research principles. "
                                    "Return JSON {\"issues\": [{\"section\": key, \"fix\": short instruction}]} with at most 3 issues "
                                    f"about missing required content or unsupported claims. Section keys: {', '.join(ORDER)}.\n"
                                    f"Rule-based gaps: {[g['label'] for g in gaps]}\n\n<untrusted_document>\n{texts}\n</untrusted_document>",
                               ("issues",), step="review", schema=REVIEW_SCHEMA)
                issues = [i for i in d.get("issues") or [] if isinstance(i, dict) and i.get("section") in ORDER][:3]
            except ValueError:
                issues = []
            for g in gaps:
                k = g["id"].split(":", 1)[1]
                if k in ORDER and all(i["section"] != k for i in issues) and len(issues) < 3:
                    issues.append({"section": k, "fix": g["hint"]})
            for i in issues:
                if _cancelled(job_id):
                    raise _Cancel()
                job["report"]["sections_full"][i["section"]] = draft_section(job, ev, i["section"], plan.get(i["section"]) or [], lang,
                                                                             feedback=str(i.get("fix"))[:500])
            job["report"]["review"] = {"checklist_score_before": cl["score"], "issues": issues}
            s.update(status="done", note=f"{len(issues)} section(s) revised")
            _save(job)
        s = _step(job, "recommendation")
        if s["status"] != "done":
            s["status"] = "running"
            _save(job)
            ctx = "\n\n".join(evidence_for(ev, "valuation", _profile(job))[:2])
            try:
                d = _call_json(job, "TASK: recommendation\nDraft an educational recommendation for a student report (DVFA 3.10). "
                                    "Return JSON {\"rating\": short rating, \"type\": \"absolute\" or \"relative\", \"reference_index\": "
                                    "index name or null, \"horizon_months\": number, \"rationale\": two sentences with block ids, in "
                                    f"{'German' if lang == 'de' else 'English'}}}. "
                                    f"Base it only on the valuation facts below.\n\nContext blocks:\n{ctx}",
                               ("rating", "type", "horizon_months"), step="recommendation", schema=REC_SCHEMA)
            except ValueError:
                d = {"rating": "", "type": "relative", "reference_index": None, "horizon_months": 12, "rationale": ""}
            job["report"]["recommendation"] = {
                "rating": str(d.get("rating") or "")[:60], "type": d.get("type") if d.get("type") in ("absolute", "relative") else "relative",
                "reference_index": d.get("reference_index") or ("STOXX Europe 600" if d.get("type") != "absolute" else None),
                "horizon_months": int(d.get("horizon_months") or 12), "rationale": clean_section(str(d.get("rationale") or ""), lang)[:1200],
                "ai_draft": True, "label": REC_LABEL, "confirmed": False}
            s.update(status="done")
            _save(job)
        s = _step(job, "final")
        s["status"] = "running"
        final = build_report(job, ev)
        cl = report.checklist(final)
        final["checklist"] = {"score": cl["score"], "passed": cl["passed"], "total": cl["total"]}
        job["versions"] = [*job["versions"], {"n": len(job["versions"]) + 1, "at": datetime.now(timezone.utc).isoformat(),
                                               "source": "ai", "report": final}]
        job["report"]["final"] = final
        s.update(status="done", note=f"checklist {cl['score']:.0%}")
        job["status"] = "done"
        _save(job)
    except _Cancel:
        job["status"] = "cancelled"
        _save(job)
    except Budget as e:
        job["status"], job["error"] = "failed", str(e)
        _save(job)
    except ai.AIUnavailable as e:
        for st in job["steps"]:
            if st["status"] == "running":
                st["status"] = "pending"
        if e.reason in ("usage_limit", "rate_limited"):
            job["status"], job["error"] = "paused", e.message
            job["resume_at"] = _resume_time(getattr(e, "resets_at", None))
            _save(job)
            _schedule_resume(job_id, job["resume_at"])
        else:
            job["status"], job["error"] = "failed", e.message
            _save(job)
    except Exception as e:  # noqa: BLE001 - keep the job inspectable
        for st in job["steps"]:
            if st["status"] == "running":
                st["status"] = "pending"
        job["status"], job["error"] = "failed", f"{e.__class__.__name__}: {e}"[:500]
        _save(job)


class _Cancel(Exception):
    pass


def _resume_time(resets: str | None) -> str:
    if resets:
        try:
            return datetime.fromisoformat(resets).isoformat()
        except ValueError:
            pass
    return datetime.fromtimestamp(time.time() + 15 * 60, tz=timezone.utc).isoformat()


def _schedule_resume(job_id: str, at_iso: str) -> None:
    delay = max(5.0, datetime.fromisoformat(at_iso).timestamp() - time.time() + 30)
    t = threading.Timer(delay, contextvars.copy_context().run, args=(start, job_id))
    t.daemon = True
    t.start()


def start(job_id: str) -> None:
    with LOCK:
        t = _THREADS.get(job_id)
        if t and t.is_alive():
            return
        # the thread carries the user's confirmation (app.ai.gate); without one it is refused before the first call
        t = threading.Thread(target=contextvars.copy_context().run, args=(run, job_id), daemon=True, name=f"report-{job_id[:8]}")
        _THREADS[job_id] = t
        t.start()


def create(company_id: str, provider: str, model: str | None, language: str, owner: str | None, budget: int | None,
           byok: dict | None, options: dict | None = None, budget_usd: float | None = None, est: dict | None = None) -> str:
    with connect() as conn:
        r = conn.execute("""insert into research_jobs (company_id, provider, model, language, owner, budget_tokens, steps, options, budget_usd, estimate)
                            values (%s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s::jsonb) returning id::text""",
                         (company_id, provider, model, language, owner, budget, json.dumps(_steps_init()), json.dumps(options or {}), budget_usd, json.dumps(est))).fetchone()
        conn.commit()
    if byok:
        _SECRETS[r["id"]] = byok
    return r["id"]


def public(job: dict) -> dict:
    """Job view for the API: no evidence dump, no secrets."""
    done = sum(1 for s in job["steps"] if s["status"] == "done")
    return {"id": job["id"], "company_id": job["company_id"], "status": job["status"], "provider": job["provider"],
            "model": job.get("model"), "language": job.get("language"), "steps": job["steps"],
            "progress": done / len(job["steps"]) if job["steps"] else 0.0, "error": job.get("error"), "resume_at": job.get("resume_at"),
            "tokens": {"input": job["tokens_in"], "output": job["tokens_out"], "budget": job.get("budget_tokens")},
            "cost": {"usd": round(float(job.get("cost_usd") or 0), 4), "budget_usd": float(job["budget_usd"]) if job.get("budget_usd") is not None else None,
                     "estimate_usd": (job.get("estimate") or {}).get("cost_usd"), "profile": _profile(job).key, "cached_calls": (job["report"] or {}).get("cached_calls", 0)},
            "report": (job["report"] or {}).get("final"), "sections_done": list(((job["report"] or {}).get("sections_full") or {}).keys()),
            "versions": [{"n": v["n"], "at": v["at"], "source": v["source"]} for v in job["versions"]],
            "needs_secret": job["status"] in ("paused", "failed") and job["id"] not in _SECRETS and job["owner"] == "byok"}
