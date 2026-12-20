"""Qualitative analysis: prepared chapters with sources, events, rules; optional AI text (level 2)."""
from __future__ import annotations

import hashlib
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app import ai as ai_layer
from app.ai import gate
from app.db import connect
from app.i18n import pick, tl
from app.qualitative import store

router = APIRouter(tags=["Qualitative analysis"])
NOTE = ("Passages are chosen by fixed rules from stored reports and quoted in their original language. Most are the company's own statements. "
        "For research and private use only, not investment advice.",
        "Die Passagen werden nach festen Regeln aus gespeicherten Berichten ausgewählt und in ihrer Originalsprache zitiert. "
        "Die meisten sind Aussagen des Unternehmens selbst. Nur für Forschung und private Nutzung, keine Anlageberatung.")


def _cid(conn, key: str) -> str:
    from app.main import _uuid_or_none

    r = conn.execute("select id::text from companies where slug = %s or id = %s", (key, _uuid_or_none(key))).fetchone()
    if not r:
        raise HTTPException(404, tl("Company not found", "Unternehmen nicht gefunden"))
    return r["id"]


@router.get("/v1/companies/{key}/qualitative")
def qualitative(key: str, on: date | None = Query(None, description="valuation date: nothing dated later is used"),
                language: Literal["de", "en"] = Query("de", description="language of the AI text returned in 'ai' (the prepared chapters are German)")):
    """Chapters (business model, market, risks, outlook ...) with quoted evidence, page and date; recent events; rules that matter;
    which value driver they may touch; named gaps. Prepared ahead; built on the spot for a past date. 'ai' is the stored AI text in the language asked for."""
    if on and on > date.today():
        raise HTTPException(422, tl("The date lies in the future.", "Das Datum liegt in der Zukunft."))
    with connect() as conn:
        cid = _cid(conn, key)
        d = store.get_or_build(conn, cid, on)
        return {**d, "ai": store.get_ai(conn, cid, d["hash"], lang=language), "note": pick(NOTE)}


def _with_figures(conn, d: dict) -> dict:
    """The analysis plus the figures hypotheses are tested with; an unusable set of figures just leaves them out."""
    from app.report_content.facts import figure_facts
    try:
        return {**d, "figure_facts": figure_facts(conn, d["company"]["id"])}
    except Exception:  # noqa: BLE001
        conn.rollback()
        return d


def _context(request: Request) -> tuple[str, str | None, dict | None, str | None]:
    """(provider, model, personal key, owner of cached answers)"""
    byok = ai_layer.byok_from_headers(request.headers)
    if byok:
        # answers paid with a personal key stay with that key; only a fingerprint of it is used
        return byok.get("provider") or "anthropic", byok.get("model"), byok, "key:" + hashlib.sha256(byok["key"].encode()).hexdigest()[:20]
    s = ai_layer.settings()
    return s["provider"], s["model"], None, None


@router.get("/v1/companies/{key}/qualitative/estimate")
def estimate(key: str, request: Request, profile: Literal["sparsam", "ausgewogen"] = "sparsam", budget_usd: float | None = Query(None, gt=0, le=5),
             language: Literal["de", "en"] = Query("de", description="language of the AI text: German or English")):
    """Likely and highest cost of the AI text, counted from the real prompts. No call is made. The answer holds the token the start asks for;
    'already_paid' is per language."""
    from app.qualitative import agents
    with connect() as conn:
        cid = _cid(conn, key)
        d = _with_figures(conn, store.get_or_build(conn, cid))
        have = store.get_ai(conn, cid, d["hash"], profile, language)
    provider, model, byok, _ = _context(request)
    shown = provider if provider != "off" else "anthropic"
    e = agents.estimate(d, profile, shown, model, language)
    budget = budget_usd or min(5.0, max(0.02, round((e["cost_usd"] or 0.05) * 3, 3)))
    return {**e, "available": provider != "off", "already_paid": bool(have), "budget_usd": budget, "parallel": agents.parallel(), "own_key": bool(byok),
            "confirm": agents.confirm_token(d, profile, shown, model, budget, language)}


class AiIn(BaseModel):
    profile: Literal["sparsam", "ausgewogen"] = "sparsam"
    budget_usd: float = Field(gt=0, le=5, description="hard limit, as shown with the estimate")
    confirm: str = Field(max_length=40, description="token of the estimate the user confirmed")
    language: Literal["de", "en"] = Field("de", description="language of the AI text; must be the one of the confirmed estimate")


@router.post("/v1/companies/{key}/qualitative/ai", status_code=202)
def make_ai(key: str, inp: AiIn, request: Request):
    """Start the AI text of one company, after the user clicked and confirmed the estimate. Unchanged evidence is answered from the store and costs nothing."""
    from app.qualitative import agents, jobs
    provider, model, byok, owner = _context(request)
    if provider == "off":
        raise HTTPException(503, {"reason": "off", "message": tl("AI is not configured on this instance.",
                                                                 "KI ist in dieser Instanz nicht eingerichtet.")})
    with connect() as conn:
        cid = _cid(conn, key)
        d = _with_figures(conn, store.get_or_build(conn, cid))
        if not byok and (have := store.get_ai(conn, cid, d["hash"], inp.profile, inp.language)):
            return {"status": "done", "cached": True, "result": have}
        if inp.confirm != agents.confirm_token(d, inp.profile, provider, model, inp.budget_usd, inp.language):
            raise HTTPException(428, tl("The estimate changed or was not confirmed. Get the estimate again and confirm it.",
                                        "Die Schätzung hat sich geändert oder wurde nicht bestätigt. Die Schätzung erneut "
                                        "abrufen und bestätigen."))
        conn.rollback()
        with gate.confirmed():
            jid = jobs.start(conn, d, inp.profile, provider, model, inp.budget_usd, owner, byok, inp.language)
    return {"status": "queued", "id": jid, "cached": False}


@router.get("/v1/companies/{key}/report-content")
def report_content(key: str):
    """The shared content object of report and presentation: five chapters, hypotheses, plan, investment case, sources. No AI is called."""
    from app.report_content.__main__ import load
    with connect() as conn:
        return load(conn, _cid(conn, key))


def _job(jid: str) -> dict:
    from app.main import _uuid_or_none
    from app.qualitative import jobs
    with connect() as conn:
        j = jobs.get(conn, jid) if _uuid_or_none(jid) else None
    if not j:
        raise HTTPException(404, tl("Job not found", "Auftrag nicht gefunden"))
    return j


@router.get("/v1/qualitative/jobs/{job_id}")
def ai_job(job_id: str):
    """Progress per chapter, money spent so far, result when done."""
    return _job(job_id)


@router.post("/v1/qualitative/jobs/{job_id}/cancel")
def ai_cancel(job_id: str):
    """Stops all chapters. Calls already sent are still charged; nothing new is sent."""
    from app.qualitative import jobs
    _job(job_id)
    with connect() as conn:
        return {"cancelled": jobs.cancel(conn, job_id)}
