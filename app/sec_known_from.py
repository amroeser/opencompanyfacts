"""Point in time of SEC values: known_from is the publication of the source filing, not the moment this instance read it.

    python -m app.sec_known_from                 # backfill in batches (worker job, idempotent)
    python -m app.sec_known_from --dry-run       # count what would change, write nothing
    python -m app.sec_known_from --batch 200 --max-minutes 20

Until December 2026, app.ingest_edgar.ingest_facts inserted SEC values without known_from, so the column took its
default now(): every SEC value carried the day this instance first read it (0 of 19,044 sampled SEC values carried the
publication date on the production instance on 2026-12-16). The ingest now sets it (app.ingest_edgar.published); this
job corrects the rows written before, by the same rule:

- method 'xbrl': the acceptance time of the source filing (filings.released_at);
- method 'derived' (Q4 = FY - Q1..Q3, template items such as EBITDA): the latest publication among the period's XBRL
  values of the same company and year (for Q4: the FY and Q1-Q3 values of the same line item), and never earlier than
  the source filing; a derived figure is not known before all of its inputs.

Only SEC rows of the US mapping (mapping_version = app.financials_us.mapping.US_MAPPING_VERSION, source sec_edgar) are
touched, only to move known_from back (never forward), and never past a row's own known_to. A second run finds nothing
to change. Batches of companies, one transaction each, so the job can stop at any time and continue the next night.
"""
from __future__ import annotations

import argparse
import sys
import time

from app.db import connect
from app.financials_us.mapping import US_MAPPING_VERSION

XBRL_SQL = """
update financial_values v set known_from = f.released_at
from filings f, sources s
where v.company_id = any(%(ids)s::uuid[]) and v.mapping_version = %(mv)s and v.method = 'xbrl'
  and f.id = v.source_filing_id and s.id = f.source_id and s.key = 'sec_edgar'
  and f.released_at is not null and f.released_at < v.known_from
  and (v.known_to is null or f.released_at < v.known_to)"""

DERIVED_SQL = """
with d as (
  select v.id, greatest(f.released_at, (
           select max(f2.released_at) from financial_values x join filings f2 on f2.id = x.source_filing_id
           where x.company_id = v.company_id and x.fiscal_year = v.fiscal_year and x.mapping_version = v.mapping_version
             and x.method = 'xbrl' and x.known_to is null
             and (case when v.fiscal_period = 'Q4' then x.line_item_code = v.line_item_code and x.fiscal_period in ('FY', 'Q1', 'Q2', 'Q3')
                       else x.fiscal_period = v.fiscal_period end))) as published
  from financial_values v join filings f on f.id = v.source_filing_id join sources s on s.id = f.source_id
  where v.company_id = any(%(ids)s::uuid[]) and v.mapping_version = %(mv)s and v.method = 'derived' and s.key = 'sec_edgar'
    and f.released_at is not null)
update financial_values v set known_from = d.published
from d where v.id = d.id and d.published is not null and d.published < v.known_from
  and (v.known_to is null or d.published < v.known_to)"""

COUNT_SQL = """
select count(*) filter (where v.method = 'xbrl') xbrl, count(*) filter (where v.method = 'derived') derived
from financial_values v join filings f on f.id = v.source_filing_id join sources s on s.id = f.source_id
where v.mapping_version = %(mv)s and v.method in ('xbrl', 'derived') and s.key = 'sec_edgar'
  and f.released_at is not null and f.released_at < v.known_from"""


def companies(conn) -> list[str]:
    return [r["company_id"] for r in conn.execute(
        """select distinct company_id::text from financial_values where mapping_version = %s and method in ('xbrl', 'derived')
           order by 1""", (US_MAPPING_VERSION,)).fetchall()]


def fix_batch(conn, ids: list[str]) -> tuple[int, int]:
    """Moves known_from back to the publication for the companies in ids: xbrl rows first (derived rows read them)."""
    p = {"ids": ids, "mv": US_MAPPING_VERSION}
    a = conn.execute(XBRL_SQL, p).rowcount
    b = conn.execute(DERIVED_SQL, p).rowcount
    return a, b


def run(batch: int = 200, max_minutes: float = 30, dry_run: bool = False) -> dict:
    t0 = time.time()
    with connect() as conn:
        if dry_run:
            r = conn.execute(COUNT_SQL, {"mv": US_MAPPING_VERSION}).fetchone()
            print(f"would move known_from back: {r['xbrl']} xbrl values, at least {r['derived']} derived values")
            return {"dry_run": True, **dict(r)}
        ids = companies(conn)
        nx = nd = done = 0
        for i in range(0, len(ids), batch):
            if time.time() - t0 > max_minutes * 60:
                print(f"time budget reached after {done} of {len(ids)} companies; the next run continues", flush=True)
                break
            a, b = fix_batch(conn, ids[i:i + batch])
            conn.commit()
            nx, nd, done = nx + a, nd + b, done + len(ids[i:i + batch])
            print(f"  {done}/{len(ids)} companies: {nx} xbrl, {nd} derived values moved to their publication", flush=True)
    out = {"companies": done, "xbrl": nx, "derived": nd, "seconds": round(time.time() - t0)}
    print(f"sec_known_from: {out}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="known_from of SEC values = publication of the source filing (backfill)")
    ap.add_argument("--batch", type=int, default=200, help="companies per transaction")
    ap.add_argument("--max-minutes", type=float, default=30)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    run(a.batch, a.max_minutes, a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
