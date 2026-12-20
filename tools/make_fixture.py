"""Build the CI fixture: a small, redistributable subset of a filled Open Company Facts database.

    .venv/bin/python tools/make_fixture.py                 # writes tests/fixtures/opencompanyfacts-fixture.sql.gz
    .venv/bin/python tools/make_fixture.py --check         # print row counts only
    .venv/bin/python tools/make_fixture.py --scrub         # apply the e-mail and text rules to the existing file (no database)

The fixture follows the export policy (app.exports): only tables that may be redistributed, no price data,
no user, key or log tables. On top of that it leaves out every filing from issuer websites (sources
de_issuer_ir and eu_issuer_ir) and the values extracted from them, so the fixture holds regulator data only:
ESEF reports from filings.xbrl.org and SEC EDGAR filings. Natural persons are pseudonymised (see PSEUDONYMS).
Report text (filing_chunks) comes from SEC EDGAR filings only (TEXT_SOURCES): the wording of an ESEF annual report is
the issuer's copyright, so ESEF filings contribute their XBRL facts, statements and table figures, not their prose.

Load it into an empty database after db/schema.sql, app/seed.sql and the migrations:

    gunzip -c tests/fixtures/opencompanyfacts-fixture.sql.gz | psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -q
"""
from __future__ import annotations

import argparse
import gzip
import io
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.db import connect  # noqa: E402
from app.exports import EXCLUDED_PREFIXES, EXCLUDED_TABLES  # noqa: E402

OUT = ROOT / "tests" / "fixtures" / "opencompanyfacts-fixture.sql.gz"

# companies the tests refer to by slug, plus a few peers so peer, index and screener views have something to show
COMPANIES = [
    "asml-holding-n-v", "siemens-aktiengesellschaft", "sap-se", "mercedes-benz-group-ag", "bayer-aktiengesellschaft",
    "deutsche-telekom-ag", "infineon-technologies-ag", "nokia-oyj", "enel-spa", "novo-nordisk-a-s",
    "koninklijke-philips-n-v", "rsted-salg-service-a-s", "apple-inc", "microsoft-corp",
]
# key figures and scores (no filings, no text) for one index, so screener and regression examples have a panel.
# DJI: SEC data, public domain; AEX: ESEF reports. Neither has issuer-website sources.
# CI runs the regression notebook with OPENCOMPANYFACTS_INDEX=DJI.
PANEL_INDEXES = ("DJI", "AEX")
PANEL_FROM_YEAR = 2022
PANEL = {"company_metrics", "company_scores"}
# company rows and identifiers only: an ambiguous ticker (AAL) for the batch-resolve test
REFERENCE_ONLY = ["anglo-american-plc", "american-airlines-group-inc"]
RESTRICTED_SOURCES = ("de_issuer_ir", "eu_issuer_ir")
# sources whose report text may be redistributed (US federal filings); every other filing keeps its figures, not its text
TEXT_SOURCES = ("sec_edgar",)
TEXT_TABLES = {"filing_chunks"}

# reference tables copied in full (small, no company data)
FULL = ["sources", "countries", "languages", "filing_categories", "filing_types", "filing_type_crosswalk",
        "line_item_definitions", "concept_mappings", "oics_nodes", "indices", "macro_countries", "macro_indicators",
        "macro_series", "macro_observations", "reg_sources", "reg_topics", "reg_items", "reg_item_topics",
        "universes"]
# tables filtered by company
BY_COMPANY = ["company_identifiers", "company_metrics", "company_scores", "cusip_map", "dividends", "esg_values",
              "holdings_13f", "holdings_13f_summary", "index_members", "insider_transactions", "kpi_values",
              "reporting_calendar", "sec_company_meta", "universe_members", "fund_holdings", "company_people"]
# of these, rows for every index constituent (not only COMPANIES)
LISTED = {"company_identifiers", "index_members"}
# tables filtered by filing
BY_FILING = ["filing_documents", "filing_texts", "filing_events", "fxo_filing_meta", "sec_filing_meta",
             "statement_roles", "concept_anchors", "doc_table_runs", "doc_tables", "xbrl_facts", "filing_chunks"]


# text chunks per filing: the first ones are enough for search, citation and RAG tests
MAX_CHUNKS = 200
# embeddings rounded to 4 decimals: a third of the size, and cosine similarity is unchanged to about 1e-4
# logo image files are not part of the fixture, so no row may claim a stored logo
EXPR_NULL = {("companies", c) for c in ("logo_path", "logo_sha256", "logo_width", "logo_height", "logo_status",
                                       "logo_licence", "logo_attribution", "logo_source_url", "logo_checked_at",
                                       "logo_error")}
# natural persons are not part of the fixture: insiders become "Insider <n>" (their CIK is dropped), and 13F managers
# whose name does not look like an organisation become "Manager <cik>". Company names stay.
ORG_RX = (r"(llc|l\.l\.c|\binc\b|incorporated|ltd|limited|corp|\bco\b|\bcos\b|company|group|trust|bank|fund|advis|"
          r"capital|management|mgmt|partners|plc|\bag\b|\bsa\b|\bs\.a\.|\bnv\b|n\.v\.|associates|invest|securities|"
          r"asset|wealth|financ|holding|\blp\b|l\.\s?p\.|\bllp\b|\bulc\b|\bsas\b|gmbh|\bkg\b|pension|retirement|"
          r"foundation|insurance|assurance|forsakring|university|college|state of|board|office|services|ministry|"
          r"authority|endowment|\bse\b|a/s|\bab\b|oyj|\bbv\b|counsel|planning|strateg|research|global|international|"
          r"markets|equity|ventures|caisse|gestion|establishment|partnership|society|council|church|system)")
PSEUDONYMS = {
    ("insider_transactions", "person_name"): "'Insider ' || dense_rank() over (order by person_cik, person_name)",
    ("insider_transactions", "person_cik"): "null",
    ("managers_13f", "name"): f"case when name ~* '{ORG_RX}' then name else 'Manager ' || cik end",
    # company_people is not exported (EXCLUDED_TABLES), so the fixture skips it; if that changes, names stay pseudonymous
    ("company_people", "person_name"): "'Person ' || dense_rank() over (order by person_key)",
    ("company_people", "display_name"): "'Person ' || dense_rank() over (order by person_key)",
    ("company_people", "person_key"): "'person ' || dense_rank() over (order by person_key)",
    ("company_people", "source_ref"): "null",
}
EXPR = {("companies", "logo_has_2x"): "false", ("filing_chunks", "embedding"): """case when embedding is null then null else ('[' || array_to_string(array(
    select round(x::numeric, 4) from unnest(embedding::real[]) with ordinality as u(x, i) order by i), ',') || ']')::vector
    end as embedding""",
        # a fund report date after the build day (some N-PORT rows carry the end of the fiscal year) breaks the check
        # funds_report_date_past when the fixture is loaded: moved back whole years into the year before the build
        ("funds", "report_date"): """case when report_date > current_date then (report_date - make_interval(years =>
    extract(year from report_date)::int - extract(year from current_date)::int + 1))::date else report_date end"""}


# flags the application derives from the rows, set again after loading: a column the dump lacks (an older fixture) or a
# subset that cuts a series would otherwise leave them at their column default (funds.is_latest: app.funds.lookthrough.mark_latest)
POST_LOAD = [
    """with l as (select distinct on (coalesce(series_id, accession)) id from funds
           order by coalesce(series_id, accession), report_date desc nulls last, filing_date desc nulls last, accession desc)
update funds f set is_latest = (f.id in (select id from l)) where f.is_latest is distinct from (f.id in (select id from l));""",
]


# e-mail addresses in report texts belong to natural persons (press and investor-relations contacts): never in the fixture
EMAIL = re.compile(rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


def restrict_text(dump: bytes) -> bytes:
    """The dump without rows of TEXT_TABLES whose filing is not from TEXT_SOURCES (sources and filings precede them)."""
    out, cols, table = [], {}, None
    source_key, filing_source = {}, {}
    for line in dump.split(b"\n"):
        m = re.match(rb'copy "(\w+)" \((.*)\) from stdin;$', line)
        if m:
            table = m.group(1).decode()
            cols[table] = [c.strip(' "') for c in m.group(2).decode().split(",")]
            out.append(line)
            continue
        if line == b"\\.":
            table = None
        elif table:
            row, c = line.split(b"\t"), cols[table]
            if table == "sources":
                source_key[row[c.index("id")]] = row[c.index("key")].decode()
            elif table == "filings":
                filing_source[row[c.index("id")]] = source_key.get(row[c.index("source_id")])
            elif table in TEXT_TABLES and filing_source.get(row[c.index("filing_id")]) not in TEXT_SOURCES:
                continue
        out.append(line)
    return b"\n".join(out)


def scrub(gz_bytes: bytes) -> bytes:
    """The gzipped dump with every e-mail address replaced and report text limited to TEXT_SOURCES
    (deterministic: same input, same bytes)."""
    dump = restrict_text(EMAIL.sub(b"[e-mail removed]", gzip.decompress(gz_bytes)))
    return gzip.compress(dump, compresslevel=9, mtime=0)


def _cols(conn, table: str) -> list[str]:
    return [r["column_name"] for r in conn.execute(
        """select column_name from information_schema.columns where table_schema = 'public' and table_name = %s
           and is_generated = 'NEVER' order by ordinal_position""", (table,)).fetchall()]


def _exists(conn, table: str) -> bool:
    return conn.execute("select to_regclass(%s) is not null as ok", (f"public.{table}",)).fetchone()["ok"]


def selections(conn, slugs: list[str]) -> list[tuple[str, str]]:
    """(table, select statement) in load order."""
    conn.execute("drop table if exists fx_companies; drop table if exists fx_filings; drop table if exists fx_listed")
    conn.execute("create temp table fx_companies as select id from companies where slug = any(%s) and merged_into_id is null",
                 (slugs,))
    # index constituents: company rows and identifiers only (no filings), so index pages and name matching work
    conn.execute("""create temp table fx_listed as select id from fx_companies
                    union select company_id from index_members
                    union select id from companies where slug = any(%s)""", (REFERENCE_ONLY,))
    conn.execute(
        """create temp table fx_filings as
           select f.id from filings f join sources s on s.id = f.source_id
           where f.company_id in (select id from fx_companies) and s.key <> all(%s)""", (list(RESTRICTED_SOURCES),))
    out = [(t, f'select * from "{t}"') for t in FULL]
    out.append(("companies", "select * from companies where id in (select id from fx_listed)"))
    out.append(("filings", "select * from filings where id in (select id from fx_filings)"))
    out.append(("funds", """select * from funds where id in (select fund_id from fund_holdings
                            where company_id in (select id from fx_companies))"""))
    out.append(("managers_13f", "select * from managers_13f"))
    for t in BY_COMPANY:
        scope = "fx_listed" if t in LISTED else "fx_companies"
        sql = f'select * from "{t}" where company_id in (select id from {scope})'
        if t in PANEL:
            sql += (f""" or (fiscal_year >= {PANEL_FROM_YEAR} and company_id in
                       (select company_id from index_members where index_code in {PANEL_INDEXES!r}))""")
        out.append((t, sql))
    for t in BY_FILING:
        cap = f" and ordinal < {MAX_CHUNKS}" if t == "filing_chunks" else ""
        if t in TEXT_TABLES:
            cap += (" and filing_id in (select f.id from filings f join sources s on s.id = f.source_id"
                    f" where s.key in {TEXT_SOURCES!r})")
        out.append((t, f'select * from "{t}" where filing_id in (select id from fx_filings){cap}'))
    out.append(("statement_lines", """select * from statement_lines where role_id in
                                      (select id from statement_roles where filing_id in (select id from fx_filings))"""))
    out.append(("financial_values", """select * from financial_values where company_id in (select id from fx_companies)
                                       and (source_filing_id is null or source_filing_id in (select id from fx_filings))"""))
    keep = []
    for t, sql in out:
        if not _exists(conn, t) or t in EXCLUDED_TABLES or t.startswith(EXCLUDED_PREFIXES):
            continue
        keep.append((t, sql))
    return keep


def _serials(conn, table: str) -> list[str]:
    return [r["column_name"] for r in conn.execute(
        """select column_name from information_schema.columns where table_schema = 'public' and table_name = %s
           and (column_default like 'nextval(%%' or is_identity = 'YES')""", (table,)).fetchall()]


def build(slugs: list[str], check: bool) -> None:
    with connect() as conn:
        sel = selections(conn, slugs)
        missing = sorted(set(slugs) - {r["slug"] for r in conn.execute(
            "select slug from companies where slug = any(%s)", (slugs,)).fetchall()})
        if missing:
            print(f"  not in this database (skipped): {', '.join(missing)}")
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=9, mtime=0) as gz:
            gz.write(b"-- Open Company Facts CI fixture (tools/make_fixture.py). Regulator data only; see the script header.\n")
            gz.write(b"set session_replication_role = replica;\n")
            # reference rows from seed.sql and the migrations are replaced, so every id matches the source database
            gz.write(("truncate " + ", ".join(f'"{t}"' for t, _ in sel) + " cascade;\n").encode())
            for t, sql in sel:
                cols = _cols(conn, t)
                collist = ", ".join(f'"{c}"' for c in cols)
                n = conn.execute(f"select count(*) as n from ({sql}) q").fetchone()["n"]
                print(f"  {t}: {n} rows")
                if check or n == 0:
                    continue
                gz.write(f'copy "{t}" ({collist}) from stdin;\n'.encode())
                exprs = ", ".join("null" if (t, c) in EXPR_NULL else PSEUDONYMS.get((t, c)) or EXPR.get((t, c), f'"{c}"')
                                  for c in cols)
                with conn.cursor().copy(f"copy (select {exprs} from ({sql}) q) to stdout") as cp:
                    for chunk in cp:
                        gz.write(bytes(chunk))
                gz.write(b"\\.\n")
            gz.write(b"set session_replication_role = origin;\n")
            for sql in POST_LOAD:
                gz.write((sql + "\n").encode())
            for t, _ in sel:
                for col in _serials(conn, t):
                    gz.write((f"select setval(pg_get_serial_sequence('{t}', '{col}'), "
                              f"coalesce((select max(\"{col}\") from \"{t}\"), 1));\n").encode())
        if not check:
            OUT.parent.mkdir(parents=True, exist_ok=True)
            OUT.write_bytes(scrub(buf.getvalue()))
            print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--companies", nargs="*", default=COMPANIES)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--scrub", action="store_true", help="only scrub the existing fixture file (no database)")
    a = ap.parse_args()
    if a.scrub:
        OUT.write_bytes(scrub(OUT.read_bytes()))
    else:
        build(a.companies, a.check)
