"""Guidance outcomes stored for the track record: app.guidance.evaluate.check for every outlook statement.

A statement counts only as a forecast when it was published before the figures it describes: a sentence in the
annual report about the year that report covers is a description, not guidance (status void, with the reason).
The check itself is app.guidance.evaluate (ranges with a rounding tolerance, points ± 5 %, directions against the
prior year); its rule text is stored with each row.
"""
from __future__ import annotations

from datetime import date, datetime

from app.accuracy import RULE_VERSION
from app.guidance import evaluate
from app.i18n import API_LANG

MARGIN_BASE = {"ebit_margin": "ebit", "ebitda_margin": "ebitda", "gross_margin": "gross_profit", "revenue_growth": "revenue"}

COLS = ("statement_id", "company_id", "metric", "fiscal_year", "published_at", "status", "label", "actual", "rule", "reason",
        "reported_on", "rule_version")


def reported_on(conn, cid: str, code: str | None, fy: int | None) -> date | None:
    """Release date of the first filing that published the full-year figure the statement is checked against."""
    if not code or fy is None:
        return None
    r = conn.execute(
        """select min(f.released_at) as d from financial_values fv join filings f on f.id = fv.source_filing_id
           where fv.company_id = %s and fv.line_item_code = %s and fv.fiscal_year = %s and fv.fiscal_period = 'FY'""",
        (cid, code, fy)).fetchone()
    d = r["d"] if r else None
    return d.date() if isinstance(d, datetime) else d


def outcome(s: dict, check: dict, rep: date | None) -> dict:
    """Row for accuracy_guidance from a statement, its check and the report date. Pure."""
    pub = s["published_at"].date() if isinstance(s["published_at"], datetime) else s["published_at"]
    status, reason = check["status"], check.get("reason")
    if status in ("within", "above", "below") and pub and rep and pub >= rep:
        status, reason = "void", "published on or after the report with the figures it describes"
    return {"statement_id": s["id"], "company_id": s["company_id"], "metric": s["metric"], "fiscal_year": s["fiscal_year"],
            "published_at": s["published_at"], "status": status, "label": check.get("label") if status != "void" else None,
            "actual": check.get("actual"), "rule": check.get("rule"), "reason": reason, "reported_on": rep,
            "rule_version": RULE_VERSION}


def run(conn, slug: str | None = None) -> dict:
    token = API_LANG.set("en")          # stored texts in English; the API words them per request
    try:
        rows = conn.execute(
            """select g.id::text as id, g.company_id::text as company_id, g.published_at, g.fiscal_year, g.fiscal_period, g.scope,
                      g.metric, g.line_item_code, g.kind, g.low, g.high, g.unit, g.currency, g.direction, g.basis, g.confidence,
                      g.metrics_in_sentence
               from guidance_statements g join companies c on c.id = g.company_id
               where (%s::text is null or c.slug = %s) order by g.company_id""", (slug, slug)).fetchall()
        out, stats = [], {"statements": len(rows)}
        cache: dict[tuple, date | None] = {}
        for s in rows:
            try:
                check = evaluate.check(conn, s)
            except (ArithmeticError, ValueError, TypeError) as e:     # a malformed statement must not stop the run
                check = {"status": "not_checkable", "reason": f"check failed: {e.__class__.__name__}"}
            code = MARGIN_BASE.get(s["metric"], s["line_item_code"])
            key = (s["company_id"], code, s["fiscal_year"])
            if key not in cache:
                cache[key] = reported_on(conn, s["company_id"], code, s["fiscal_year"])
            o = outcome(s, check, cache[key])
            out.append(o)
            stats[o["status"]] = stats.get(o["status"], 0) + 1
        with conn.cursor() as cur:
            if slug:
                cur.execute("delete from accuracy_guidance where company_id in (select id from companies where slug = %s)", (slug,))
            else:
                cur.execute("delete from accuracy_guidance")
            cur.executemany(f"insert into accuracy_guidance ({', '.join(COLS)}) values ({', '.join(['%s'] * len(COLS))}) "
                            "on conflict (statement_id) do nothing", [tuple(o[c] for c in COLS) for o in out])
        conn.commit()
        return stats
    finally:
        API_LANG.reset(token)
