"""Database jobs for PDF reports. Used by the API (create, look up) and the worker (claim, finish). No browser here.

Waking the worker needs no polling: create() sends NOTIFY report_pdf, the worker LISTENs (app.report_pdf.worker).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from app.core.config import _get

CHANNEL = "report_pdf"
MAX_OPEN = 30            # queued and running together: a full queue answers 429 instead of growing
MAX_ATTEMPTS = 2
STALE_S = 300


WARM = "warm"


def warm(conn) -> None:
    """Asks the report service to start its worker now (imports, browser); nothing is queued. Cheap, and ignored while it runs."""
    conn.execute("select pg_notify(%s, %s)", (CHANNEL, WARM))

def folder() -> Path:
    return Path(_get("REPORT_PDF_DIR") or (Path(__file__).resolve().parents[2] / "data" / "reports"))


def pictures_dir() -> Path:
    return Path(_get("REPORT_PICTURES_DIR") or (Path(__file__).resolve().parents[2] / "data" / "cache" / "pictures"))


class QueueFull(Exception):
    pass


def create(conn, company_id: str, options: dict, research_job_id: str | None = None) -> str:
    n = conn.execute("select count(*) as n from report_pdf_jobs where status in ('queued', 'running')").fetchone()["n"]
    if n >= MAX_OPEN:
        raise QueueFull()
    r = conn.execute("insert into report_pdf_jobs (company_id, options, research_job_id) values (%s, %s::jsonb, %s) returning id::text",
                     (company_id, json.dumps(options), research_job_id)).fetchone()
    conn.execute("select pg_notify(%s, %s)", (CHANNEL, r["id"]))
    conn.commit()
    return r["id"]


def create_fund(conn, fund_id: str, options: dict) -> str:
    n = conn.execute("select count(*) as n from report_pdf_jobs where status in ('queued', 'running')").fetchone()["n"]
    if n >= MAX_OPEN:
        raise QueueFull()
    r = conn.execute("insert into report_pdf_jobs (fund_id, options) values (%s, %s::jsonb) returning id::text", (fund_id, json.dumps(options))).fetchone()
    conn.execute("select pg_notify(%s, %s)", (CHANNEL, r["id"]))
    conn.commit()
    return r["id"]


def create_trends(conn, scope: str, options: dict) -> str:
    """An industry trend report (app.report_pdf.trends) for a trend radar scope; options: year, language."""
    n = conn.execute("select count(*) as n from report_pdf_jobs where status in ('queued', 'running')").fetchone()["n"]
    if n >= MAX_OPEN:
        raise QueueFull()
    r = conn.execute("insert into report_pdf_jobs (trend_scope, options) values (%s, %s::jsonb) returning id::text", (scope, json.dumps(options))).fetchone()
    conn.execute("select pg_notify(%s, %s)", (CHANNEL, r["id"]))
    conn.commit()
    return r["id"]


def get(conn, job_id: str) -> dict | None:
    r = conn.execute("""select j.id::text, j.company_id::text, j.fund_id::text, j.trend_scope,
                               coalesce(c.slug, f.series_id, f.id::text, lower(j.trend_scope) || coalesce('-' || (j.options->>'year'), '') || coalesce('-topic-' || (j.options->>'theme'), '')) as slug,
                               coalesce(c.name, f.name, j.result->>'name') as name,
                               j.research_job_id::text, j.status, j.options, j.result, j.file, j.error, j.created_at, j.updated_at
                        from report_pdf_jobs j left join companies c on c.id = j.company_id left join funds f on f.id = j.fund_id where j.id = %s""", (job_id,)).fetchone()
    return dict(r) if r else None


def claim(conn) -> dict | None:
    conn.execute("""update report_pdf_jobs set status = case when attempts >= %s then 'failed' else 'queued' end,
                           error = case when attempts >= %s then 'The worker stopped while making this report.' end, updated_at = now()
                    where status = 'running' and updated_at < now() - make_interval(secs => %s)""", (MAX_ATTEMPTS, MAX_ATTEMPTS, STALE_S))
    r = conn.execute("""update report_pdf_jobs set status = 'running', attempts = attempts + 1, updated_at = now()
                        where id = (select id from report_pdf_jobs where status = 'queued' order by created_at for update skip locked limit 1)
                        returning id::text, company_id::text, fund_id::text, trend_scope, options, research_job_id::text""").fetchone()
    conn.commit()
    return dict(r) if r else None


def finish(conn, job_id: str, file: str | None, result: dict | None, error: str | None = None) -> None:
    conn.execute("update report_pdf_jobs set status = %s, file = %s, result = %s::jsonb, error = %s, updated_at = now() where id = %s",
                 ("failed" if error else "done", file, json.dumps(result, default=str) if result is not None else None, error, job_id))
    conn.commit()


def pending(conn) -> bool:
    return bool(conn.execute("select 1 from report_pdf_jobs where status = 'queued' limit 1").fetchone())


def narrative_for(conn, research_job_id: str | None, company_id: str, lang: str | None = None) -> dict | None:
    """The AI text of a finished research job for the report: sections, citations and the recommendation. A recommendation the user has
    not confirmed is passed on as a draft (confirmed false) and the report names it so; raises PermissionError while the job is not done.
    Texts are cleaned (app.ai.clean): no notes of the model to the reviewer, the gap phrase in the job's language. lang: the report's
    language; a rationale written in another language is left out and named (rationale_language), not printed in the wrong language."""
    from app.ai import clean
    if not research_job_id:
        return None
    r = conn.execute("select status, report, versions, language from research_jobs where id = %s and company_id = %s", (research_job_id, company_id)).fetchone()
    if not r or r["status"] != "done" or not r["report"]:
        raise PermissionError("This research report does not exist or is not finished.")
    final = (r["report"] or {}).get("final") or {}
    rec = final.get("recommendation") or {}
    tl = r.get("language")
    out = {"sections": {k: clean.clean_section(v, tl) for k, v in (final.get("sections") or {}).items()}, "citations": final.get("citations") or {}}
    if final.get("valuation_source") != "report":
        # written from the valuation workbench, whose rates and values differ from this report's: its valuation chapter and every
        # sentence that cites one of its figures are left out, so the text does not contradict the report's own valuation
        out["sections"].pop("valuation", None)
        out["valuation_outdated"] = True
        for k, v in list(out["sections"].items()):
            out["sections"][k] = clean.drop_cited(v, clean.workbench_ids(out["citations"].get(k)))
    if rec.get("rating") or rec.get("rationale"):
        why = clean.clean_section(rec.get("rationale"), tl) or None
        out["recommendation"] = {"rating": rec.get("rating"), "rationale": why, "horizon_months": rec.get("horizon_months"),
                                 "confirmed": bool(rec.get("confirmed")) or not rec.get("ai_draft")}
        wl = clean.language_of(why) if why and lang else None
        if out.get("valuation_outdated") and why:      # argued with the workbench's values
            out["recommendation"].update(rationale=None, rationale_outdated=True)
        elif wl in ("de", "en") and wl != lang:
            out["recommendation"].update(rationale=None, rationale_language=wl)
    return out


def web_claims(conn, company_id: str) -> list[dict]:
    rows = conn.execute("""select claim, url, title, published, retrieved_at::date::text as on from report_web_claims where company_id = %s
                           and retrieved_at > now() - interval '90 days' order by retrieved_at desc limit 24""", (company_id,)).fetchall()
    return [{"claim": r["claim"], "url": r["url"], "title": r["title"], "date_label": (f"veröffentlicht {r['published']}, " if r["published"] else "ohne Datum auf der Seite, ") + f"abgerufen am {r['on']}"} for r in rows]


def prune(keep_days: int = int(os.environ.get("REPORT_PDF_KEEP_DAYS") or 30)) -> int:
    """Delete PDF files older than keep_days; they are made again in seconds."""
    import time
    n = 0
    for f in [*folder().glob("*.pdf"), *folder().glob("*.pptx")]:
        if time.time() - f.stat().st_mtime > keep_days * 86400:
            f.unlink(missing_ok=True)
            n += 1
    return n
