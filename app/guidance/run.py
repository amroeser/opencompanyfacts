"""Extract and store guidance statements.

    .venv/bin/python -m app.guidance.run                      # every index member + the US sample below
    .venv/bin/python -m app.guidance.run --index DAX --index MDAX
    .venv/bin/python -m app.guidance.run --company siemens-aktiengesellschaft
    .venv/bin/python -m app.guidance.run --no-sec             # annual reports only, no SEC requests

Annual reports: the latest stored report text of each company (ESEF Markdown or issuer PDF converted to Markdown).
Interim reports and earnings releases stored as filings (types IR, ER; issuer IR sites): the latest one published
after the latest annual report, for the outlook update of the running year (needs migration 0054).
Earnings releases: Exhibit 99.1 of the latest 8-K filings with Item 2.02 (US filers), fetched once and cached.
Re-running replaces the statements of each processed filing (idempotent).
"""
from __future__ import annotations

import argparse
import sys

from app.db import connect
from app.guidance.extract import EXTRACTOR_VERSION, extract
from app.storage import read_text

# US large caps that publish an outlook in their earnings release (8-K, Exhibit 99.1); a teaching sample, not a universe
US_SAMPLE = ["nvidia-corp", "johnson-johnson", "salesforce-inc", "cisco-systems-inc", "advanced-micro-devices-inc",
             "caterpillar-inc", "honeywell-international-inc", "walmart-inc", "home-depot-inc", "procter-gamble-co",
             "coca-cola-co", "pepsico-inc", "international-business-machines-corp", "qualcomm-inc-de",
             "texas-instruments-inc", "abbott-laboratories", "eli-lilly-co", "3m-co", "intel-corp", "merck-co-inc",
             "adobe-inc", "unitedhealth-group-inc"]
RELEASES_PER_COMPANY = 2
REPORTS_PER_COMPANY = 2  # the latest report guides the coming year; the one before gives a checkable track record

COLS = ("company_id", "filing_id", "source_kind", "published_at", "source_url", "char_offset", "page", "fiscal_year", "fiscal_period",
        "scope", "metric", "line_item_code", "kind", "low", "high", "unit", "currency", "scale", "direction", "strength",
        "basis", "sentence", "confidence", "metrics_in_sentence", "method", "extractor_version")


def store(conn, company_id, filing_id, source_kind, published_at, recs: list[dict], source_url: str | None = None) -> int:
    conn.execute("delete from guidance_statements where filing_id = %s", (filing_id,))
    n = 0
    for r in recs:
        row = {**r, "company_id": company_id, "filing_id": filing_id, "source_kind": source_kind, "published_at": published_at,
               "source_url": source_url,
               "char_offset": r.get("char_offset") if source_kind in ("annual_report", "interim_report") else None,
               "page": r.get("page") if source_kind in ("annual_report", "interim_report") else None,
               "method": "rules", "extractor_version": EXTRACTOR_VERSION}
        conn.execute(
            f"""insert into guidance_statements ({", ".join(COLS)}) values ({", ".join("%s" for _ in COLS)})
                on conflict do nothing""", [row.get(c) for c in COLS])
        n += 1
    return n


def companies(conn, indices: list[str], slugs: list[str], listed: bool = False) -> list[dict]:
    rows = []
    if indices:
        rows += conn.execute(
            """select distinct c.id, c.name, c.slug from index_members im join companies c on c.id = im.company_id
               where im.index_code = any(%s)""", (indices,)).fetchall()
    if listed:
        rows += conn.execute("select c.id, c.name, c.slug from companies c join de_listed l on l.company_id = c.id "
                             "where c.merged_into_id is null").fetchall()
    for s in slugs:
        r = conn.execute("select id, name, slug from companies where slug = %s or slug like %s order by length(slug) limit 1",
                         (s, f"{s}%")).fetchone()
        if r:
            rows.append(r)
    seen, out = set(), []
    for r in rows:
        if r["id"] not in seen:
            seen.add(r["id"])
            out.append(r)
    return out


def default_indices(conn) -> list[str]:
    """Every index with members: guidance is read for all constituents, not a fixed sample (the DAX-only default left
    MDAX/SDAX/TecDAX companies without guidance although their reports were stored)."""
    return [r["index_code"] for r in conn.execute("select distinct index_code from index_members order by 1").fetchall()]


def interim_supported(conn) -> bool:
    """True once migration 0054 allows source_kind 'interim_report'."""
    r = conn.execute("""select pg_get_constraintdef(oid) as d from pg_constraint
                        where conname = 'guidance_statements_source_kind_check'""").fetchone()
    return bool(r and "interim_report" in r["d"])


def latest_interim(conn, company_id):
    """The newest interim report or earnings release with text, published after the newest annual report and within
    the last 400 days (older ones are superseded by the annual report)."""
    return conn.execute(
        """select f.id, f.fiscal_year, f.released_at, ft.storage_key
           from filings f join filing_types t on t.id = f.filing_type_id and t.code in ('IR', 'ER')
           join filing_texts ft on ft.filing_id = f.id and ft.is_current
           where f.company_id = %(c)s and f.withdrawn_at is null and f.released_at > now() - interval '400 days'
             and f.released_at > coalesce((select max(a.released_at) from filings a join filing_types at on at.id = a.filing_type_id
                                           and at.code = 'AR' where a.company_id = %(c)s and a.withdrawn_at is null), '-infinity')
           order by f.released_at desc, ft.char_count desc limit 1""", {"c": company_id}).fetchone()


def latest_reports(conn, company_id, limit: int = REPORTS_PER_COMPANY):
    """Latest annual reports with text, one per fiscal year (ESEF and PDF copies of the same year count once)."""
    rows = conn.execute(
        """select distinct on (coalesce(f.fiscal_year, extract(year from f.released_at)::int - 1))
                  f.id, f.fiscal_year, f.released_at, ft.storage_key
           from filings f join filing_types t on t.id = f.filing_type_id and t.code = 'AR'
           join filing_texts ft on ft.filing_id = f.id and ft.is_current
           where f.company_id = %s and f.withdrawn_at is null
           order by coalesce(f.fiscal_year, extract(year from f.released_at)::int - 1) desc, ft.char_count desc""",
        (company_id,)).fetchall()
    return rows[:limit]


def releases(conn, company_id, limit: int):
    return conn.execute(
        """select f.id, f.released_at, m.cik, m.accession from filings f join sec_filing_meta m on m.filing_id = f.id
           where f.company_id = %s and m.form = '8-K' and m.items like '%%2.02%%'
           order by f.released_at desc limit %s""", (company_id, limit)).fetchall()


def run_company(conn, c, sec: bool, interim: bool = False) -> tuple[int, int]:
    n_ar = n_er = 0
    rep = latest_interim(conn, c["id"]) if interim else None
    if rep:
        try:
            text = read_text(rep["storage_key"])
        except FileNotFoundError:
            text = None
        if text:
            fy = rep["fiscal_year"] or (rep["released_at"].year if rep["released_at"] else None)
            n_er += store(conn, c["id"], rep["id"], "interim_report", rep["released_at"],
                          extract(text, fy, "interim_report", company=c["name"]))
    for rep in latest_reports(conn, c["id"]):
        try:
            text = read_text(rep["storage_key"])
        except FileNotFoundError:
            continue
        fy = rep["fiscal_year"] or (rep["released_at"].year - 1 if rep["released_at"] else None)
        n_ar += store(conn, c["id"], rep["id"], "annual_report", rep["released_at"],
                      extract(text, fy, "annual_report", company=c["name"]))
    if sec:
        from app.guidance.sec import release_text

        for r in releases(conn, c["id"], RELEASES_PER_COMPANY):
            got = release_text(r["cik"], r["accession"])
            if not got:
                continue
            text, url = got
            year = r["released_at"].year if r["released_at"] else None
            n_er += store(conn, c["id"], r["id"], "earnings_release", r["released_at"],
                          extract(text, year, "earnings_release", company=c["name"]), source_url=url)
    conn.commit()
    return n_ar, n_er


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", action="append", default=[])
    ap.add_argument("--company", action="append", default=[])
    ap.add_argument("--no-sec", action="store_true")
    a = ap.parse_args(argv)
    with connect() as conn:
        indices = a.index or ([] if a.company else default_indices(conn))
        slugs = a.company or ([] if a.index else US_SAMPLE)
        todo = companies(conn, indices, slugs, listed=not (a.index or a.company))
        interim = interim_supported(conn)
        conn.commit()
        tot_ar = tot_er = 0
        for c in todo:
            n_ar, n_er = run_company(conn, c, sec=not a.no_sec, interim=interim)
            tot_ar += n_ar
            tot_er += n_er
            print(f"  {c['name'][:40]:40} report {n_ar:3}  releases {n_er:3}", flush=True)
    print(f"{len(todo)} companies, {tot_ar} statements from annual reports, {tot_er} from earnings releases")


if __name__ == "__main__":
    main(sys.argv[1:])
