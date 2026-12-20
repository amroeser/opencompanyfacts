"""Build esg_values from ESRS XBRL facts and from ESRS tables in report text.

    .venv/bin/python -m app.esg                 # all companies with an annual or sustainability report text
    .venv/bin/python -m app.esg --company <slug>
    .venv/bin/python -m app.esg --discover      # list ESRS-like concepts present in xbrl_facts, change nothing

Idempotent: rows of a (company, fiscal year, method) are replaced on each run.
"""
import argparse
import sys

from psycopg.types.json import Jsonb

from app.db import connect
from app.esg.extract import from_text, match_xbrl_concept, normalise
from app.esg.mapping import BY_CODE
from app.storage import read_text



def discover(conn) -> list[dict]:
    return conn.execute(
        """select taxonomy, concept, count(*) as n from xbrl_facts
           where taxonomy ilike '%esrs%' or concept ~* '(scope[123]|greenhouse|ghg|taxonomyaligned|genderpaygap|energyconsumption)'
           group by 1, 2 order by n desc limit 200""").fetchall()


def run_xbrl(conn, company_id: str | None) -> int:
    rows = conn.execute(
        """select x.company_id, x.filing_id, x.taxonomy, x.concept, x.value::float8 as value, x.unit, x.period_end,
                  f.fiscal_year from xbrl_facts x join filings f on f.id = x.filing_id
           where x.taxonomy ilike '%%esrs%%' and x.dimensions = '{}'::jsonb and x.value is not null
             and (%s::uuid is null or x.company_id = %s::uuid)""", (company_id, company_id)).fetchall()
    n = 0
    for r in rows:
        kpi = match_xbrl_concept(r["concept"])
        if not kpi:
            continue
        unit = (r["unit"] or "").replace("utr:", "")
        norm = normalise(kpi, r["value"], unit, unit)
        if norm is None:
            continue
        v, u = norm
        fy = r["fiscal_year"] or r["period_end"].year
        conn.execute(
            """insert into esg_values (company_id, fiscal_year, code, label, value, unit, source_filing_id, concept, method,
                                       reported_value, reported_unit, confidence)
               values (%s,%s,%s,%s,%s,%s,%s,%s,'xbrl',%s,%s,1.0)
               on conflict (company_id, fiscal_year, code, dimension, method) do update set value = excluded.value,
                 unit = excluded.unit, source_filing_id = excluded.source_filing_id, concept = excluded.concept""",
            (r["company_id"], fy, kpi.code, kpi.label, v, u, r["filing_id"], f"{r['taxonomy']}:{r['concept']}",
             str(r["value"]), unit))
        n += 1
    return n


def run_text(conn, company_id: str | None) -> tuple[int, int]:
    """Latest annual report and sustainability report with text per company and fiscal year."""
    filings = conn.execute(
        """select distinct on (f.company_id, fy, t.code) f.id, f.company_id, fy as fiscal_year, t.code, ft.storage_key
           from filings f join filing_types t on t.id = f.filing_type_id
           join filing_texts ft on ft.filing_id = f.id and ft.is_current
           -- issuer PDFs without a stored fiscal year: the year before the release (as app.guidance.run does)
           cross join lateral (select coalesce(f.fiscal_year, extract(year from f.released_at)::int - 1) as fy) y
           where t.code in ('AR', 'SR') and fy >= 2023 and (%s::uuid is null or f.company_id = %s::uuid)
           order by f.company_id, fy, t.code, f.released_at desc""", (company_id, company_id)).fetchall()
    stored = 0
    # replace earlier text values of every (company, fiscal year) read now (a row that no longer matches goes away)
    for cid, fy in {(f["company_id"], f["fiscal_year"]) for f in filings}:
        conn.execute("delete from esg_values where company_id = %s and fiscal_year = %s and method = 'text_table'", (cid, fy))
    for f in filings:
        try:
            text = read_text(f["storage_key"])  # plain or gzip-compressed Markdown
        except FileNotFoundError:
            continue
        found = from_text(text, f["fiscal_year"])
        for x in found:
            kpi = BY_CODE[x.code]
            conn.execute(
                """insert into esg_values (company_id, fiscal_year, code, label, value, unit, dimension, source_filing_id,
                                           method, source_page, source_char, evidence, reported_value, reported_unit, confidence)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,'text_table',%s,%s,%s,%s,%s,%s)
                   on conflict (company_id, fiscal_year, code, dimension, method) do update set value = excluded.value,
                     unit = excluded.unit, source_filing_id = excluded.source_filing_id, source_page = excluded.source_page,
                     source_char = excluded.source_char, evidence = excluded.evidence,
                     reported_value = excluded.reported_value, reported_unit = excluded.reported_unit""",
                (f["company_id"], f["fiscal_year"], x.code, kpi.label, x.value, x.unit, Jsonb({}), f["id"], x.page, x.char,
                 x.evidence, x.reported_value, x.reported_unit, x.confidence))
            stored += 1
    return len(filings), stored


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.esg")
    ap.add_argument("--company")
    ap.add_argument("--discover", action="store_true")
    a = ap.parse_args(argv)
    with connect() as conn:
        if a.discover:
            for r in discover(conn):
                print(f"{r['n']:>6}  {r['taxonomy']}:{r['concept']}")
            return 0
        cid = None
        if a.company:
            row = conn.execute("select id::text from companies where slug = %s", (a.company,)).fetchone()
            if not row:
                print("unknown company", file=sys.stderr)
                return 1
            cid = row["id"]
        nx = run_xbrl(conn, cid)
        nf, nt = run_text(conn, cid)
        conn.commit()
        print(f"xbrl values: {nx}; text: {nt} values from {nf} filings")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
