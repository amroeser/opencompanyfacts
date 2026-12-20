"""Data status per company: are standardised figures / searchable text there, or still in the extraction queue?

    GET  /v1/companies/{key}/data-status             state + queue position per job kind
    GET  /v1/data-status/sources                     sources closed by robots.txt, freshness of SEC filings
    POST /v1/companies/{key}/data-status/prioritise  move this company's queued jobs to the front (idempotent)

Why: filings.xbrl.org lists ~27k ESEF reports, and the queue extracts them over many hours. A company page opened
before its turn would otherwise show empty financials without saying why.
"""
from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException

from app.db import connect
from app.i18n import pick, tl
from app.main import _company_id

router = APIRouter(tags=["companies"])

PRIORITY_ON_VISIT = 1000          # normal queue priority is 100; visited companies go first
_BUMP_COOLDOWN_S = 60.0
_last_bump: dict[str, float] = {}  # per-process rate limit (company id -> monotonic time)

KINDS = ("extract_facts", "fetch_text")
# what each state means, (English, German)
EXPLAIN = {
    "ready": ("Standardised figures are available.", "Standardisierte Zahlen liegen vor."),
    "running": ("The XBRL report is being extracted right now; figures appear in a minute or two.",
                "Der XBRL-Bericht wird gerade ausgelesen; die Zahlen erscheinen in ein bis zwei Minuten."),
    "queued": ("An XBRL report was found and is waiting in the extraction queue.",
               "Ein XBRL-Bericht wurde gefunden und wartet in der Warteschlange auf das Auslesen."),
    "failed": ("Extraction of the XBRL report failed after several attempts; see errors.",
               "Das Auslesen des XBRL-Berichts ist nach mehreren Versuchen gescheitert; siehe Fehler."),
    "not_queued": ("XBRL filings exist, but no extraction job is scheduled for them yet.",
                   "XBRL-Berichte liegen vor, aber für sie ist noch kein Auslese-Auftrag geplant."),
    "none": ("No machine-readable (XBRL) filing for this company; figures can only come from PDF reports.",
             "Für dieses Unternehmen gibt es keinen maschinenlesbaren (XBRL-)Bericht; Zahlen können nur aus PDF-Berichten kommen."),
}


def _jobs(conn, cid: str) -> list[dict]:
    return conn.execute(
        """select j.id::text, j.kind, j.status, j.priority, j.attempts, j.run_after, j.created_at, j.updated_at,
                  left(j.last_error, 300) as last_error, j.payload->>'filing_id' as filing_id
           from jobs j where j.payload->>'company_id' = %s and j.kind = any(%s)""", (cid, list(KINDS))).fetchall()


def _position(conn, job: dict) -> int:
    """1-based place in the queue for its kind (same order as app.queue.claim)."""
    return conn.execute(
        """select count(*) + 1 as n from jobs where kind = %s and status in ('queued', 'failed') and run_after <= now()
             and (priority > %s or (priority = %s and (run_after, created_at) < (%s, %s)))""",
        (job["kind"], job["priority"], job["priority"], job["run_after"], job["created_at"])).fetchone()["n"]


def status_of(conn, cid: str) -> dict:
    has_fin = conn.execute("select exists (select 1 from financial_values where company_id = %s and known_to is null) as x",
                           (cid,)).fetchone()["x"]
    has_text = conn.execute(
        """select exists (select 1 from filing_texts ft join filings f on f.id = ft.filing_id
                          where f.company_id = %s and ft.is_current) as x""", (cid,)).fetchone()["x"]
    xbrl = conn.execute(
        """select count(*) filter (where m.filing_id is not null) as esef,
                  count(*) filter (where s.filing_id is not null) as sec
           from filings f left join fxo_filing_meta m on m.filing_id = f.id left join sec_filing_meta s on s.filing_id = f.id
           where f.company_id = %s and f.withdrawn_at is null""", (cid,)).fetchone()
    jobs = _jobs(conn, cid)
    kinds: dict[str, dict] = {}
    for k in KINDS:
        js = [j for j in jobs if j["kind"] == k]
        counts = {s: sum(1 for j in js if j["status"] == s) for s in ("queued", "running", "done", "failed", "dead")}
        waiting = [j for j in js if j["status"] in ("queued", "failed")]
        nxt = min(waiting, key=lambda j: (-j["priority"], j["run_after"], j["created_at"])) if waiting else None
        errors = [j["last_error"].splitlines()[0] for j in js if j["status"] in ("failed", "dead") and j["last_error"]]
        kinds[k] = {**counts, "total": len(js), "position": _position(conn, nxt) if nxt else None,
                    "retry_at": nxt["run_after"].isoformat() if nxt and nxt["status"] == "failed" else None,
                    "priority": nxt["priority"] if nxt else None, "errors": errors[:3]}
    fx = kinds["extract_facts"]
    if has_fin:
        state = "ready"
    elif fx["running"]:
        state = "running"
    elif fx["queued"] or fx["failed"]:
        state = "queued"
    elif fx["dead"]:
        state = "failed"
    elif xbrl["esef"] or xbrl["sec"]:
        state = "not_queued"   # XBRL filings exist, but no extraction job (e.g. US facts run not done yet)
    else:
        state = "none"         # no machine-readable filing: figures can only come from PDF reports
    return {"company_id": cid, "state": state, "has_financials": has_fin, "has_text": has_text,
            "xbrl_filings": {"esef": xbrl["esef"], "sec": xbrl["sec"]}, "jobs": kinds,
            "explain": pick(EXPLAIN[state])}


@router.get("/v1/data-status/sources")
def sources_status():
    """Sources closed by robots.txt (daily check), requests stopped in the last week, and how fresh the SEC filings are."""
    from app import blocked_sources, edgar_live
    with connect() as conn:
        return {**blocked_sources.status(conn), "edgar": edgar_live.freshness(conn)}


@router.get("/v1/companies/{key}/data-status")
def data_status(key: str):
    with connect() as conn:
        cid = _company_id(conn, key)
        if not cid:
            raise HTTPException(404, tl("Company not found", "Unternehmen nicht gefunden"))
        return status_of(conn, cid)


@router.post("/v1/companies/{key}/data-status/prioritise")
def prioritise(key: str):
    """Move this company's waiting jobs to the front of the queue. Idempotent; at most once a minute per company."""
    with connect() as conn:
        cid = _company_id(conn, key)
        if not cid:
            raise HTTPException(404, tl("Company not found", "Unternehmen nicht gefunden"))
        now = time.monotonic()
        bumped = 0
        if now - _last_bump.get(cid, 0.0) >= _BUMP_COOLDOWN_S:
            _last_bump[cid] = now
            bumped = conn.execute(
                """update jobs set priority = greatest(priority, %s),
                          run_after = case when status = 'failed' then least(run_after, now()) else run_after end,
                          updated_at = now()
                   where payload->>'company_id' = %s and kind = any(%s) and status in ('queued', 'failed')
                     and priority < %s""", (PRIORITY_ON_VISIT, cid, list(KINDS), PRIORITY_ON_VISIT)).rowcount
            conn.commit()
        return {**status_of(conn, cid), "bumped": bumped}
