"""PDF investment reports: start, status, download, scenarios. The API only reads and queues; printing is the worker's job."""
from __future__ import annotations

import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.db import connect
from app.report_pdf import jobs, planning

router = APIRouter(tags=["Report PDF"])


class PlanRow(BaseModel):
    year: int = Field(ge=1990, le=2100)
    revenue: float = Field(gt=0)
    ebit: float


class ScenarioIn(BaseModel):
    overrides: dict[Literal["down", "base", "up"], dict[str, float | None]] | None = Field(None, description="changed drivers per scenario")
    probabilities: dict[Literal["down", "base", "up"], float] | None = Field(None, description="set by the user; all three, adding up to 1")
    planning: list[PlanRow] | None = Field(None, max_length=10, description="own planning figures; replace the extrapolation in the base case")


class ReportIn(ScenarioIn):
    presentation: bool = Field(True, description="also make the presentation (PowerPoint) from the same figures")
    language: Literal["de", "en"] = Field("de", description="language of the PDF report and the presentation")
    research_job_id: str | None = Field(None, max_length=40, description="finished AI report (research job) whose text and recommendation are added; an unconfirmed recommendation is marked as an AI draft")
    web: bool = Field(False, description="add stored web research claims")
    events_overlay: bool = Field(False, description="show recent events as a separate, labelled scenario (before/after); the base value never changes")
    exclude_pictures: list[str] = Field(default_factory=list, max_length=50)


def _cid(conn, key: str) -> str:
    from app.main import _uuid_or_none

    r = conn.execute("select id::text from companies where slug = %s or id = %s", (key, _uuid_or_none(key))).fetchone()
    if not r:
        raise HTTPException(404, "Company not found")
    return r["id"]


def _check(inp: ScenarioIn) -> dict:
    try:
        planning.clean_overrides(inp.overrides)
        planning.clean_probabilities(inp.probabilities)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return {"overrides": inp.overrides or {}, "probabilities": inp.probabilities, "planning": [r.model_dump() for r in inp.planning] if inp.planning else None}


@router.post("/v1/companies/{key}/report-pdf/scenarios")
def scenarios(key: str, inp: ScenarioIn):
    """Downside, base and upside values per share with their drivers; the same calculation as in the PDF. Nothing is stored."""
    from app.report_pdf import data

    opt = _check(inp)
    with connect() as conn:
        cid = _cid(conn, key)
        try:
            m = data.build(conn, cid, overrides=opt["overrides"], probabilities=opt["probabilities"], planning_rows=opt["planning"])
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        conn.rollback()
        jobs.warm(conn)     # the page that asks for scenarios is the one with the report button: start the report service now
        conn.commit()
    sc = m.get("scenarios")
    return {"type": m["type"], "missing": m["missing"], "limits": m["limits"], "currency": m["currency"], "base_year": m["base"], "price": {k: m["price"][k] for k in ("date", "close", "currency")} if m["price"] else None,
            "margin_basis": (m.get("drivers") or {}).get("basis"), "allowed": planning.EDITABLE, "outlook": m.get("outlook"), "gap": m.get("gap"), "sensitivity": m.get("sensitivity"),
            "weighted": sc["weighted"] if sc else None, "note": "Computed following IDW S 1, not an expert opinion by an auditor. For research and private use only, not investment advice.",
            "scenarios": {k: {"drivers": x["drivers"], "k": x["k"], "per_share": x["per_share"], "rows": x["rows"]} for k, x in sc["items"].items()} if sc else None}


def _load_first(conn, cid: str, request: Request, report: dict) -> str | None:
    """Queues a load when essential data are missing; None: make the report with what is there (data complete, company just
    loaded, not loadable, daily limit reached, or a crawler)."""
    from app import company_load, completeness
    from app.routers.company_load import CRAWLER

    if CRAWLER.search(request.headers.get("user-agent") or "") or not company_load.eligible(conn, cid):
        return None
    if not company_load.open_load(conn, cid) and not completeness.missing(completeness.check(conn, cid), completeness.ESSENTIAL):
        return None
    try:
        return str(company_load.enqueue(conn, cid, "report", report)["id"])
    except company_load.Refused:
        return None


@router.post("/v1/companies/{key}/report-pdf", status_code=202)
def create(key: str, inp: ReportIn, request: Request):
    """Queue a PDF report. Without AI it is ready within seconds; poll GET /v1/report-pdf/{id}. Is essential data missing that this app
    can fetch, it loads the company first: the answer has status "loading" and load_id; poll GET /v1/company-loads/{load_id}, the
    report is made by itself when the data are there (report_job_id)."""
    opt = {**_check(inp), "web": inp.web, "events_overlay": inp.events_overlay, "exclude_pictures": inp.exclude_pictures,
           "presentation": inp.presentation, "language": inp.language}
    from app.main import _uuid_or_none

    if inp.research_job_id and not _uuid_or_none(inp.research_job_id):
        raise HTTPException(404, "Research job not found")
    with connect() as conn:
        cid = _cid(conn, key)
        try:
            jobs.narrative_for(conn, inp.research_job_id, cid)     # the research job must be finished
            if load := _load_first(conn, cid, request, {**opt, "research_job_id": inp.research_job_id}):
                return {"id": None, "status": "loading", "load_id": load}
            jid = jobs.create(conn, cid, opt, inp.research_job_id)
        except PermissionError as e:
            raise HTTPException(409, str(e)) from e
        except jobs.QueueFull as e:
            raise HTTPException(429, "Too many reports are waiting; try again in a minute.") from e
    return {"id": jid, "status": "queued"}


class FundReportIn(BaseModel):
    language: Literal["de", "en"] = Field("de", description="language of the PDF report")
    ai: bool = Field(False, description="add the stored AI assessment of this language as a marked chapter (write it first: POST /v1/funds/{id}/ai-assessment)")


@router.post("/v1/funds/{fund_id}/report-pdf", status_code=202)
def create_fund(fund_id: str, inp: FundReportIn):
    """Queue a PDF fund report from the stored N-PORT history (composition over time, returns, costs, flows, risk, companies held,
    comparable funds). Poll GET /v1/report-pdf/{id}; download from /v1/report-pdf/{id}/download."""
    from app.main import _uuid_or_none

    fid = _uuid_or_none(fund_id)
    with connect() as conn:
        if not fid or not conn.execute("select 1 from fund_profiles where fund_id = %s", (fid,)).fetchone():
            raise HTTPException(404, "Fund not found or without a stored portfolio")
        try:
            jid = jobs.create_fund(conn, fid, {"language": inp.language, "ai": inp.ai})
        except jobs.QueueFull as e:
            raise HTTPException(429, "Too many reports are waiting; try again in a minute.") from e
    return {"id": jid, "status": "queued"}


class TrendReportIn(BaseModel):
    scope: str = Field("all", max_length=13, pattern=r"^(all|[A-Z]{2}(\.[A-Z]{2})?|c:[A-Z]{2})$", description="'all', an OICS sector (e.g. 'IN') or group (e.g. 'CE.EG'), or a country ('c:' + ISO code, e.g. 'c:DE')")
    year: int | None = Field(None, ge=1990, le=2100, description="fiscal year; default the latest with a panel")
    language: Literal["de", "en"] = Field("de", description="language of the PDF report")
    theme: int | None = Field(None, ge=1, description="a topic id: its profile (a few pages: numbers, quotes, who names it, elsewhere) instead of the whole report")


@router.post("/v1/trends/report-pdf", status_code=202)
def create_trends(inp: TrendReportIn):
    """Queue the industry trend report of one scope and year (app/report_pdf/trends.py): rising topics with their numbers, quotes,
    leaders and the largest companies that do not name them, segments, fading topics, other industries, early signals, method.
    Poll GET /v1/report-pdf/{id}; download from /v1/report-pdf/{id}/download."""
    from app.report_pdf.trends import latest_year
    from app.trends import MIN_PANEL
    with connect() as conn:
        year = inp.year or latest_year(conn, inp.scope)
        ok = year and conn.execute("select 1 from trend_window where scope = %s and year = %s and panel >= %s and (%s::int is null or theme_id = %s) limit 1",
                                   (inp.scope, year, MIN_PANEL, inp.theme, inp.theme)).fetchone()
        if not ok:
            raise HTTPException(404, "No trend radar for this industry and year: too few companies with an annual report in both years.")
        try:
            jid = jobs.create_trends(conn, inp.scope, {"year": year, "language": inp.language, **({"theme": inp.theme} if inp.theme else {})})
        except jobs.QueueFull as e:
            raise HTTPException(429, "Too many reports are waiting; try again in a minute.") from e
    return {"id": jid, "status": "queued", "scope": inp.scope, "year": year, "theme": inp.theme}


def _job(job_id: str) -> dict:
    from app.main import _uuid_or_none

    with connect() as conn:
        j = jobs.get(conn, job_id) if _uuid_or_none(job_id) else None
    if not j:
        raise HTTPException(404, "Report not found")
    return j


@router.get("/v1/report-pdf/{job_id}")
def status(job_id: str):
    j = _job(job_id)
    return {k: j[k] for k in ("id", "slug", "status", "result", "error", "created_at", "updated_at")}


@router.get("/v1/report-pdf/{job_id}/download")
def download(job_id: str):
    j = _job(job_id)
    if j["status"] != "done" or not re.fullmatch(r"[0-9a-f]{32}\.pdf", j["file"] or ""):
        raise HTTPException(409, "The report is not ready")
    f = jobs.folder() / j["file"]
    if not f.exists():
        raise HTTPException(410, "This file was cleaned up; create the report again.")
    return FileResponse(f, media_type="application/pdf", filename=f"{'fondsbericht' if j.get('fund_id') else 'themensteckbrief' if (j.get('options') or {}).get('theme') else 'trendreport' if j.get('trend_scope') else 'bericht'}-{re.sub(r'[^A-Za-z0-9-]+', '-', j['slug'] or 'report')}.pdf", headers={"Cache-Control": "private, no-store", "X-Robots-Tag": "noindex"})


PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


@router.get("/v1/report-pdf/{job_id}/presentation")
def download_presentation(job_id: str):
    """The presentation made beside the PDF, from the same figures."""
    j = _job(job_id)
    name = (j["result"] or {}).get("presentation") or ""
    if j["status"] != "done" or not re.fullmatch(r"[0-9a-f]{32}-(de|en)\.pptx", name):
        raise HTTPException(409, "There is no presentation for this report")
    f = jobs.folder() / name
    if not f.exists():
        raise HTTPException(410, "This file was cleaned up; create the report again.")
    return FileResponse(f, media_type=PPTX, filename=f"praesentation-{j['slug']}-{name[-7:-5]}.pptx", headers={"Cache-Control": "private, no-store", "X-Robots-Tag": "noindex"})
