"""Extract tables from report documents and match KPIs.

    .venv/bin/python -m app.tables [--max-minutes 45] [--limit N] [--filing <uuid>] [--rematch]

Order: latest annual report per company and sustainability / remuneration documents first, then the rest.
Resumable: finished filings are recorded in doc_table_runs and skipped. --rematch re-runs KPI matching
on stored tables only (after a catalog change). Stops when free disk < 2 GB.
"""
from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

from psycopg.types.json import Jsonb

from app.storage import read_text
from app.db import connect
from app.kpis.match import catalog, match_table
from app.tables.extract import md_tables, text_tables, xhtml_tables

OBJECTS = Path(__file__).resolve().parent.parent.parent / "data" / "objects"
MIN_FREE = 2 * 1024**3

TODO_SQL = """
with latest_ar as (
  select distinct on (f.company_id) f.id from filings f join filing_types t on t.id = f.filing_type_id
  where t.code = 'AR' and exists (select 1 from filing_texts x where x.filing_id = f.id and x.is_current)
  order by f.company_id, f.period_end desc nulls last, f.released_at desc)
select f.id, f.company_id, f.fiscal_year, extract(year from f.released_at)::int as release_year, t.code as type_code,
       ft.storage_key as md_key, d.storage_key as doc_key, d.mime_type,
       (f.id in (select id from latest_ar)) as is_latest_ar
from filings f
join filing_texts ft on ft.filing_id = f.id and ft.is_current
left join filing_types t on t.id = f.filing_type_id
left join lateral (select storage_key, mime_type from filing_documents where filing_id = f.id and role = 'main' limit 1) d on true
where not exists (select 1 from doc_table_runs r where r.filing_id = f.id and r.status in ('done', 'skipped'))
  and (%(filing)s::uuid is null or f.id = %(filing)s::uuid)
order by (f.id in (select id from latest_ar)) desc, (t.code in ('SR', 'REM', 'CGS')) desc, f.released_at desc
limit %(limit)s
"""


def extract_for(row: dict) -> list[dict]:
    mime = row["mime_type"] or ""
    if row["doc_key"] and ("html" in mime) and (OBJECTS / row["doc_key"]).exists():
        tabs = xhtml_tables((OBJECTS / row["doc_key"]).read_bytes())
        if tabs:
            return tabs
    try:
        md = read_text(row["md_key"])  # plain or gzip-compressed markdown (app.storage)
    except (FileNotFoundError, TypeError):
        return []
    if "pdf" in mime:
        return text_tables(md)
    return md_tables(md) or text_tables(md)


def store(conn, row: dict, tabs: list[dict], version: str) -> tuple[int, int]:
    fy = row["fiscal_year"] or (row["release_year"] - 1 if row["release_year"] else None)
    n_tab = n_kpi = 0
    for i, t in enumerate(tabs):
        labels = " ".join(r[0] for r in t["rows"] if r)[:4000]
        tid = conn.execute(
            """insert into doc_tables (filing_id, company_id, ordinal, page, char_offset, heading_path, caption, unit_text, scale, currency,
                                       n_rows, n_cols, header, rows, year_columns, method, quality, row_hash, search_tsv)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, to_tsvector('simple', %s))
               on conflict (filing_id, row_hash) do nothing returning id""",
            (row["id"], row["company_id"], i, t["page"], t["offset"], t["heading_path"], t["caption"], t["unit_text"], t["scale"],
             t["currency"], t["n_rows"], t["n_cols"], Jsonb(t["header"]), Jsonb(t["rows"]), Jsonb(t["years"]), t["method"],
             t["quality"], t["hash"], f"{t['caption'] or ''} {labels}"),
        ).fetchone()
        if not tid:
            continue  # duplicate table in the same filing
        n_tab += 1
        if fy:
            n_kpi += insert_values(conn, row, tid["id"], t, fy, version)
    return n_tab, n_kpi


def insert_values(conn, row: dict, table_id, t: dict, fy: int, version: str) -> int:
    vals = match_table({"header": t["header"], "rows": t["rows"], "caption": t["caption"], "heading_path": t["heading_path"],
                        "decimal": t.get("decimal"), "method": t.get("method")}, fy)
    for v in vals:
        conn.execute(
            """insert into kpi_values (company_id, fiscal_year, kpi_code, value, unit, scale, reported_value, reported_unit, row_label,
                                       source_table_id, source_filing_id, page, confidence, catalog_version)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict do nothing""",
            (row["company_id"], fy, v["kpi_code"], v["value"], v["unit"], v["scale"], v["reported_value"], v["reported_unit"],
             v["row_label"], table_id, row["id"], t["page"], v["confidence"], version))
    return len(vals)


def rematch(conn, version: str) -> int:
    conn.execute("delete from kpi_values")
    n = 0
    for t in conn.execute(
            """select dt.*, f.fiscal_year, extract(year from f.released_at)::int as release_year, f.id as fid
               from doc_tables dt join filings f on f.id = dt.filing_id""").fetchall():
        fy = t["fiscal_year"] or (t["release_year"] - 1 if t["release_year"] else None)
        if not fy:
            continue
        from app.tables.parse import decimal_hint_of
        tab = {"header": t["header"], "rows": t["rows"], "caption": t["caption"], "heading_path": t["heading_path"], "page": t["page"],
               "decimal": decimal_hint_of([c for r in t["rows"] for c in r]), "method": t["method"]}
        n += insert_values(conn, {"company_id": t["company_id"], "id": t["fid"]}, t["id"], tab, fy, version)
    conn.commit()
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=45)
    ap.add_argument("--limit", type=int, default=100000)
    ap.add_argument("--filing")
    ap.add_argument("--rematch", action="store_true")
    a = ap.parse_args()
    version = catalog()[0]
    with connect() as conn:
        if a.rematch:
            print(f"rematched: {rematch(conn, version)} KPI values")
            return
        todo = conn.execute(TODO_SQL, {"filing": a.filing, "limit": a.limit}).fetchall()
        print(f"{len(todo)} filings to process", flush=True)
        t0 = time.time()
        tot_t = tot_k = 0
        for i, row in enumerate(todo):
            if time.time() - t0 > a.max_minutes * 60:
                print(f"time budget reached after {i} filings; {len(todo) - i} left (resumable)")
                break
            if shutil.disk_usage("/").free < MIN_FREE:
                print("free disk < 2 GB: stopping", file=sys.stderr)
                break
            try:
                tabs = extract_for(row)
                n_t, n_k = store(conn, row, tabs, version)
                conn.execute("insert into doc_table_runs (filing_id, status, n_tables) values (%s,'done',%s) on conflict (filing_id) do update set status='done', n_tables=excluded.n_tables, finished_at=now()", (row["id"], n_t))
                conn.commit()
                tot_t += n_t
                tot_k += n_k
            except Exception as e:  # one bad document must not stop the run
                conn.rollback()
                conn.execute("insert into doc_table_runs (filing_id, status, detail) values (%s,'failed',%s) on conflict (filing_id) do update set status='failed', detail=excluded.detail, finished_at=now()", (row["id"], f"{e.__class__.__name__}: {e}"[:500]))
                conn.commit()
                print(f"  failed {row['id']}: {e.__class__.__name__}: {str(e)[:120]}", flush=True)
                continue
            if (i + 1) % 10 == 0:
                print(f"  {i + 1}/{len(todo)}: tables {tot_t}, KPI values {tot_k} ({time.time() - t0:.0f}s)", flush=True)
        print(f"done: tables {tot_t}, KPI values {tot_k}")


if __name__ == "__main__":
    main()
