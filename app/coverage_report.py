"""Coverage report: how many companies have filings, text, financials, industry, logo and ticker, by region.

    .venv/bin/python -m app.coverage_report [--json] [--save data/coverage/<name>.json]

Regions: DE (Germany), EU (other EU/EEA countries plus GB and CH), US, UA (Ukraine; UA IFRS filers on
filings.xbrl.org), other. Merged duplicates are not counted. Also prints free disk space and the size of the
object store and database, so batch runs can be compared before and after.
"""
import argparse
import json
import shutil
from pathlib import Path

from app.db import connect
from app.ingest_esef import OBJECTS

EUROPE = ("AT BE BG HR CY CZ DK EE FI FR GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE IS LI NO GB CH").split()

SQL = """
with c as (
  select c.id, case when c.country_code = 'DE' then 'DE' when c.country_code = 'US' then 'US'
                    when c.country_code = 'UA' then 'UA' when c.country_code = any(%(eu)s) then 'EU' else 'other' end as region,
         c.industry_label is not null or c.industry_code is not null as has_industry,
         c.logo_path is not null and coalesce(c.logo_status, 'ok') = 'ok' as has_logo,
         c.listing_status
  from companies c where c.merged_into_id is null)
select region,
       count(*) as companies,
       count(*) filter (where exists (select 1 from filings f where f.company_id = c.id)) as with_filings,
       count(*) filter (where exists (select 1 from filing_texts t join filings f on f.id = t.filing_id
                                      where f.company_id = c.id and t.is_current)) as with_text,
       count(*) filter (where exists (select 1 from financial_values v where v.company_id = c.id and v.known_to is null)) as with_financials,
       count(*) filter (where has_industry) as with_industry,
       count(*) filter (where has_logo) as with_logo,
       count(*) filter (where exists (select 1 from company_identifiers i where i.company_id = c.id and i.scheme = 'ticker')) as with_ticker,
       count(*) filter (where listing_status = 'listed') as listed,
       count(*) filter (where listing_status = 'unknown') as listing_unknown
from c group by rollup(region) order by region nulls last
"""

COLS = ["companies", "with_filings", "with_text", "with_financials", "with_industry", "with_logo", "with_ticker", "listed", "listing_unknown"]


def dir_bytes(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0


def collect() -> dict:
    with connect() as conn:
        rows = conn.execute(SQL, {"eu": EUROPE}).fetchall()
        db = conn.execute("select pg_database_size(current_database()) as b").fetchone()["b"]
        jobs = conn.execute("select kind, status, count(*) as n from jobs group by 1, 2 order by 1, 2").fetchall()
        from app.markets import coverage as market_coverage
        markets = market_coverage(conn)
    store = {d.name: dir_bytes(d) for d in sorted(OBJECTS.iterdir()) if d.is_dir()} if OBJECTS.exists() else {}
    return {
        "regions": [{"region": r["region"] or "total", **{k: r[k] for k in COLS}} for r in rows],
        "disk_free_gb": round(shutil.disk_usage(OBJECTS).free / 1e9, 1),
        "db_gb": round(db / 1e9, 2),
        "objects_gb": {k: round(v / 1e9, 2) for k, v in store.items()},
        "jobs": [dict(j) for j in jobs],
        "markets": [{k: (str(v) if k == "latest" and v else v) for k, v in m.items()} for m in markets],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--save")
    a = ap.parse_args()
    rep = collect()
    if a.save:
        Path(a.save).parent.mkdir(parents=True, exist_ok=True)
        Path(a.save).write_text(json.dumps(rep, indent=2))
    if a.json:
        print(json.dumps(rep, indent=2))
        return
    print("| region | " + " | ".join(COLS) + " |")
    print("| --- |" + " ---: |" * len(COLS))
    for r in rep["regions"]:
        print(f"| {r['region']} | " + " | ".join(f"{r[k]:,}" for k in COLS) + " |")
    print("\n| register (app.markets) | companies | filings | values | flagged | latest |")
    print("| --- | ---: | ---: | ---: | ---: | --- |")
    for m in rep["markets"]:
        print(f"| {m['name']} | {m['companies']:,} | {m['filings']:,} | {m['values']:,} | {m['flagged']:,} | {m['latest'] or '-'} |")
    print(f"\ndisk free {rep['disk_free_gb']} GB · database {rep['db_gb']} GB · objects {rep['objects_gb']}")


if __name__ == "__main__":
    main()
