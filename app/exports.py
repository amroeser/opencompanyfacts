"""Bulk exports: one Parquet file per public table + one self-contained DuckDB file.

    .venv/bin/python -m app.exports            # writes data/exports/<YYYY-MM-DD>/

Tables are discovered dynamically (every table in schema `public` except user/ops tables), so tables
added by later migrations (e.g. statement lines) are exported without code changes.
Columns of types that make no sense outside Postgres (vector embeddings, tsvector) are left out.
numeric columns are written as float64 (exact to well below one currency unit for values < 1e12).

Incremental and bounded (a full snapshot is tens of GB; a full disk stops the database):
- a table whose change counters and export rules are unchanged since the previous snapshot is not exported again: its
  Parquet file is a hard link to the previous one, so it costs no space (fingerprints() and EXPORTS_FULL_EVERY_DAYS);
- the newest EXPORTS_KEEP snapshots are kept; only the newest keeps the DuckDB file (prune());
- a run starts only with EXPORTS_MIN_FREE_GB free on top of the size of the previous snapshot (check_space());
- a failed run removes its half-written folder, and folders left by aborted runs are removed at the next start.
"""
import csv
import hashlib
import json
import os
import re
import shutil
from datetime import date, datetime, timezone
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from app.db import connect

EXPORTS = Path(__file__).resolve().parent.parent / "data" / "exports"

# never exported: personal data, credentials, operational state
# price data come from providers whose terms forbid redistribution (yfinance/Yahoo, Twelve Data): never exported
# also excluded: Fama-French factors (no licence stated), third-party news headlines and derived sentiment
# (GDELT/issuer feeds: link-out only), LLM cache
EXCLUDED_TABLES = {"users", "api_keys", "watchlists", "saved_searches", "missing_filing_reports", "jobs", "company_loads", "company_completeness", "ingest_cursors",
                   "price_bars", "price_symbols", "price_dividends", "price_providers", "price_runs", "factor_returns", "news_items", "news_sentiment", "news_stories", "news_story_aliases", "news_target_health", "reg_llm_cache",
                   "ai_settings", "ai_usage", "ai_user_credentials", "research_jobs", "report_pdf_jobs", "report_web_claims", "qualitative_docs", "qualitative_ai", "qualitative_jobs", "index_levels", "market_metrics", "price_move_events", "exchange_closures",
                   "market_breadth", "market_sector_returns", "market_member_returns",
                   "webhook_endpoints", "webhook_deliveries", "webhook_attempts", "webhook_cursor",
                   "api_audit_log", "api_usage", "mcp_audit", "sec_text_queue", "identifier_lookups", "robots_blocks", "source_checks",
                   "source_keys",  # data-source credentials (encrypted, never exported)
                   "company_people", "people_erasures", "filing_signals",  # officers and board members, erasure list; report quotes
                   "accuracy_consensus", "accuracy_signals",  # track record: issuers' consensus values; returns from provider prices
                   "crypto_assets", "crypto_prices", "prediction_markets", "prediction_market_days", "market_sentiment"}
# crypto_assets, crypto_prices: provider data (CoinPaprika free plan, attribution required; CoinGecko), shown, not redistributed
# prediction_markets, prediction_market_days: third-party market prices (Polymarket, Kalshi), link-out like news headlines
# market_sentiment: derived from provider prices (like market_metrics). Exported: cot_markets, cot_positions (CFTC, public
# domain) and company_crypto_holdings (from SEC XBRL and the companies' own reports)
# index_levels, market_metrics, price_move_events, exchange_closures, market_breadth, market_sector_returns,
# market_member_returns: derived from provider prices, not redistributable (price_move_state, exchange_calendar_state: by suffix)
# news_stories: third-party headlines like news_items; news_story_aliases: ids of merged stories (follows news_stories);
# news_target_health, price_providers, price_runs: operational state (news_cluster_state: by suffix)
# api_audit_log, api_usage, mcp_audit: request logs (identities, IP addresses); sec_text_queue, identifier_lookups: queue and lookup cache
# operational tables added later are kept out by prefix as well (keys, logs, webhook secrets and deliveries, AI settings)
EXCLUDED_PREFIXES = ("api_", "webhook", "ai_", "estimates", "consensus_", "short_position_erasures", "sanctions_", "digest_")  # estimates_*: licensed analyst data from the operator's provider
# sanctions_*: screening results name people and companies by similarity (unchecked hints); the lists are read from their publishers
# digest_*: digest subscriptions (e-mail addresses, webhook URLs) and what was sent to whom
# short_position_erasures: names removed on request; consensus_*: analyst consensus compiled and published by issuers on their IR websites (research use, like issuer documents)
# processing state, caches and bookkeeping, by what the name says it is (schema_migrations, pdf_extract_state,
# doc_table_runs, isin_checks, instrument_lookups): no facts for a reader of the export
INTERNAL_SUFFIXES = ("_migrations", "_state", "_runs", "_checks", "_lookups", "_queue", "_jobs", "_cursor", "_cursors", "_cache")
SKIPPED_TYPES = {"tsvector", "vector", "USER-DEFINED"}
LICENCE = (
    "Open Company Facts bulk export.\n"
    "Code: AGPL-3.0-only (client libraries: Apache-2.0). Taxonomy and concept mappings: CC BY 4.0.\n"
    "Data: each row keeps its source; see sources.csv for the upstream licence of every source.\n"
    "Documents from issuer websites (sources 'de_issuer_ir', 'eu_issuer_ir') are reproduced for research only and are not part of public redistribution;\n"
    "their text (filing_chunks) is excluded from this export unless the source licence allows reuse.\n"
)
BATCH = 5000

KEEP = max(1, int(os.environ.get("EXPORTS_KEEP") or 3))
MIN_FREE_GB = float(os.environ.get("EXPORTS_MIN_FREE_GB") or 50)
FULL_EVERY_DAYS = max(1, int(os.environ.get("EXPORTS_FULL_EVERY_DAYS") or 7))
DAY_DIR = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DUCKDB_NAME = "opencompanyfacts.duckdb"
# a change of the export rules (this file) means every table is exported again
RULES_HASH = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16]
# tables whose content decides what other tables export (issuer-document filter and redaction read filings and sources)
SHAPING = ("filings", "sources")


def snapshots(root: Path | None = None) -> list[Path]:
    """Published snapshot folders, oldest first."""
    root = root or EXPORTS
    return sorted(p for p in root.iterdir() if p.is_dir() and DAY_DIR.match(p.name)) if root.is_dir() else []


def read_manifest(folder: Path) -> dict | None:
    try:
        return json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_manifest(folder: Path, manifest: dict) -> None:
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")


def clear_stale(root: Path | None = None) -> list[str]:
    """Remove half-written folders of aborted runs (.<day>.tmp). Runs hold the job lock, so none is in progress."""
    root = root or EXPORTS
    gone = []
    for p in root.glob(".*.tmp") if root.is_dir() else []:
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
            gone.append(p.name)
    return gone


def check_space(root: Path, previous: dict | None, min_free_gb: float | None = None) -> None:
    """Refuse to start when the run could fill the disk: the database lives on the same disk."""
    reserve = MIN_FREE_GB if min_free_gb is None else min_free_gb
    need = sum(f.get("bytes") or 0 for f in previous["files"]) / 1e9 if previous else 0.0
    free = shutil.disk_usage(root).free / 1e9
    if free < reserve + need:
        raise RuntimeError(f"exports: {free:.0f} GB free, a run needs up to {need:.0f} GB plus a reserve of "
                           f"{reserve:.0f} GB (EXPORTS_MIN_FREE_GB); nothing written")


def prune(root: Path | None = None, keep: int | None = None) -> list[str]:
    """Keep the newest snapshots (EXPORTS_KEEP). Only the newest keeps its DuckDB file: it is built from the Parquet
    files, which every kept snapshot still has (unchanged ones as hard links, so a kept snapshot costs only what changed)."""
    keep = KEEP if keep is None else max(1, keep)
    snaps = snapshots(root)
    removed = []
    for d in snaps[:-keep]:
        shutil.rmtree(d, ignore_errors=True)
        removed.append(d.name)
    for d in snaps[-keep:-1]:
        db = d / DUCKDB_NAME
        if db.exists():
            db.unlink()
            m = read_manifest(d)
            if m:
                m["files"] = [f for f in m["files"] if f["name"] != DUCKDB_NAME]
                m["notes"] = (m.get("notes") or "") + "; DuckDB file removed after a newer snapshot (build it from the Parquet files)"
                write_manifest(d, m)
    return removed


def fingerprints(conn, tables: list[str]) -> dict[str, str]:
    """Per table: its change counters (rows inserted, updated, deleted, live), those of the tables that shape every
    export, the export rules and the time the statistics began. Equal fingerprint, equal content; a reset of the
    statistics (crash recovery, pg_stat_reset) changes every fingerprint, so the next run exports everything again."""
    rows = {r["relname"]: f'{r["n_tup_ins"]}/{r["n_tup_upd"]}/{r["n_tup_del"]}/{r["n_live_tup"]}' for r in conn.execute(
        """select relname, n_tup_ins, n_tup_upd, n_tup_del, n_live_tup from pg_stat_user_tables
           where schemaname = 'public'""").fetchall()}
    reset = conn.execute("""select coalesce(stats_reset::text, '') as r from pg_stat_database
                            where datname = current_database()""").fetchone()["r"]
    shaping = "|".join(rows.get(t, "") for t in SHAPING)
    return {t: hashlib.sha256(f"{RULES_HASH}|{reset}|{rows.get(t, '')}|{shaping}".encode()).hexdigest()[:32]
            for t in tables}


def _reusable(old: dict | None, fp: str, day: str, prev_dir: Path | None) -> bool:
    """The previous file stands for this table again: same fingerprint, exported fully within FULL_EVERY_DAYS."""
    if not old or not prev_dir or old.get("fingerprint") != fp or not (prev_dir / old["name"]).is_file():
        return False
    try:
        age = (date.fromisoformat(day) - date.fromisoformat(old.get("exported_on") or "")).days
    except ValueError:
        return False
    return 0 <= age < FULL_EVERY_DAYS


def _link_or_copy(src: Path, dst: Path) -> None:
    try:
        os.link(src, dst)
    except OSError:  # another file system: a copy still keeps the run correct
        shutil.copy2(src, dst)


def _columns(conn, table: str) -> list[tuple[str, str]]:
    rows = conn.execute(
        """select column_name, data_type, udt_name from information_schema.columns
           where table_schema = 'public' and table_name = %s order by ordinal_position""",
        (table,),
    ).fetchall()
    out = []
    for r in rows:
        if r["data_type"] in SKIPPED_TYPES or r["udt_name"] in SKIPPED_TYPES:
            continue
        out.append((r["column_name"], r["data_type"]))
    return out


def _select_expr(col: str, dtype: str) -> str:
    q = f'"{col}"'
    if dtype == "uuid":
        return f"{q}::text as {q}"
    if dtype in ("json", "jsonb"):
        return f"{q}::text as {q}"
    if dtype == "numeric":
        return f"{q}::float8 as {q}"
    if dtype == "character":
        return f"{q}::text as {q}"
    return q


# Allowlist. A table reaches the open export only when it is listed here, with the terms its rows carry; the terms
# are written into LICENSE.txt with the tables they cover. A table that is neither listed here nor kept out (EXCLUDED_*,
# INTERNAL_SUFFIXES, NOT_EXPORTED) makes tests/api/test_exports_rules.py fail, so a new table with third-party content
# cannot reach the export unnoticed: whoever adds it decides, here, under which terms it may be shared.
EXPORT_TERMS = {
    "own": "Computed by Open Company Facts from the rows' own sources (mappings, scores, checks, statistics); "
           "taxonomy and concept mappings CC BY 4.0. Cite Open Company Facts and the export date.",
    "filings": "Figures and identifiers read from regulatory filings; each row names its filing, whose source and licence are "
               "listed in sources.csv (SEC EDGAR: US public domain; filings.xbrl.org: no restrictions; issuer websites: "
               "figures only, no text). Text excerpts of issuer-website documents are removed (NULL) or their rows left out.",
    "us_public_domain": "US federal government works (SEC EDGAR, CFTC, FDIC, USAspending, US Treasury): public domain.",
    "registers": "Company register data: GLEIF LEI data (CC0 1.0), Wikidata (CC0 1.0), OpenFIGI identifiers (public domain "
                 "dedication by Bloomberg, OpenFIGI terms), SEC company data (US public domain).",
    "wikipedia": "Index constituent lists read from Wikipedia articles (CC BY-SA 4.0, Wikipedia contributors; the article is "
                 "named in indices.source_url). Attribution: 'Wikipedia contributors' with a link to the article; "
                 "adaptations of these tables must be shared under CC BY-SA 4.0, as far as a list of members is protected at all.",
    "reference_rates": "Reference rates and yield curves: European Central Bank and Deutsche Bundesbank (reuse with "
                       "attribution: 'Source: ECB', 'Source: Deutsche Bundesbank'); US Treasury (public domain).",
    "macro": "Macro series: ECB, Eurostat, IMF, OECD (reuse with attribution), World Bank (CC BY 4.0), BLS (public domain), "
             "Bundesbank (attribution); the source of each series is in macro_series.",
    "esma": "ESMA FIRDS instrument data: reproduction authorised provided the source is acknowledged ('Source: ESMA').",
    "banks": "EBA EU-wide transparency exercise (reproduction authorised, source: EBA) and FDIC call reports (public domain).",
    "short_positions": "Net short positions: AMF via data.gouv.fr (Licence Ouverte 2.0 / Etalab, attribution) and FCA "
                       "(Open Government Licence v3.0, attribution: 'Contains information from the FCA').",
    "procurement": "Public contracts: USAspending (US public domain) and TED (reuse authorised provided the source is "
                   "acknowledged, Commission Decision 2011/833/EU: 'Source: TED, Publications Office of the European Union').",
    "oics": "OICS sector taxonomy: CC BY 4.0 (credit in NOTICE).",
}
EXPORTED_TABLES: dict[str, str] = {
    **dict.fromkeys(("accuracy_guidance", "company_metrics", "company_scores", "company_ttm", "company_ttm_checked",
                     "concept_anchors", "concept_mappings", "countries", "filing_categories", "filing_events",
                     "filing_type_crosswalk", "filing_types", "fund_peers", "languages", "line_item_definitions",
                     "method_versions", "red_flags", "reg_sources", "reg_topics", "slug_aliases", "sources",
                     "trend_megatrends", "trend_mentions", "trend_signal_months", "trend_signal_phases", "trend_signal_totals",
                     "trend_stats", "trend_themes", "trend_window", "universe_members", "universes", "value_corrections"), "own"),
    **dict.fromkeys(("company_crypto_holdings", "dividends", "doc_tables", "esg_values", "filing_chunks", "filing_documents",
                     "filing_sections", "filing_texts", "filings", "financial_values", "fxo_filing_meta", "guidance_statements",
                     "kpi_values", "major_holdings", "report_segments", "reporting_calendar", "statement_lines",
                     "statement_roles", "supply_chain_edges", "xbrl_facts"), "filings"),
    **dict.fromkeys(("cot_markets", "cot_positions", "fund_classes", "fund_code_labels", "fund_holdings", "fund_months",
                     "fund_profiles", "fund_quarters", "fund_returns", "fund_weights", "funds", "holdings_13f",
                     "holdings_13f_summary", "insider_transactions", "managers_13f", "sec_company_meta", "sec_filing_meta"),
                    "us_public_domain"),
    **dict.fromkeys(("companies", "company_identifiers"), "registers"),
    **dict.fromkeys(("index_members", "indices"), "wikipedia"),
    **dict.fromkeys(("fx_rates", "yield_curve_points", "yield_curves"), "reference_rates"),
    **dict.fromkeys(("macro_countries", "macro_indicators", "macro_observations", "macro_series"), "macro"),
    **dict.fromkeys(("company_listings", "instruments"), "esma"),
    "bank_metrics": "banks",
    "short_positions": "short_positions",
    **dict.fromkeys(("procurement_awards", "procurement_suppliers"), "procurement"),
    "oics_nodes": "oics",
}
# Reviewed and kept out of the open export (besides EXCLUDED_TABLES): third-party text, AI-written text, crawl state.
NOT_EXPORTED = {
    "trend_media_items": "third-party headlines and teasers (RSS feeds of media): publisher's copyright, link-out only",
    "trend_signal_evidence": "titles and links of third-party media items",
    "trend_names": "AI-written theme names and summaries",
    "fund_ai_texts": "AI-written fund assessments",
    "reg_items": "titles and teasers of regulators' and courts' publications under differing terms: link-out only",
    "reg_item_topics": "topic links of reg_items (not exported)",
    "rendered_pages": "HTML of third-party web pages rendered for reading",
    "issuer_notice_docs": "crawl state of issuer websites", "issuer_notice_pages": "crawl state of issuer websites",
    "issuer_notice_sites": "crawl state of issuer websites",
    "news_hosts": "crawl state of news sources", "news_targets": "crawl state of news sources",
    "cusip_map": "CUSIP numbers: CUSIP Global Services licenses the CUSIP database; not redistributed",
    "filing_chunk_fts": "search index (passage ids and tsvector only)",
    "company_profiles": "embedding index of company texts (vectors only)",
}
# Text columns that quote documents: blanked for rows whose document came from an issuer website (research use only).
REDACT_IF_ISSUER_DOCUMENT = {("dividends", "evidence_quote"): "source_filing_id",
                             ("guidance_statements", "sentence"): "filing_id",
                             ("trend_mentions", "snippet"): "filing_id"}
ISSUER_DOCUMENT_FILINGS = """(select f.id from filings f join sources s on s.id = f.source_id
                                where s.key in ('de_issuer_ir', 'eu_issuer_ir'))"""


def _kept_out(table: str) -> bool:
    return (table in EXCLUDED_TABLES or table.startswith(EXCLUDED_PREFIXES) or table.endswith(INTERNAL_SUFFIXES)
            or table in NOT_EXPORTED)


def _all_tables(conn) -> list[str]:
    rows = conn.execute(
        "select table_name from information_schema.tables where table_schema = 'public' and table_type = 'BASE TABLE' order by table_name"
    ).fetchall()
    return [r["table_name"] for r in rows]


def _tables(conn) -> list[str]:
    """Tables of the open export: listed in EXPORTED_TABLES and not kept out by any rule (a table on both lists stays out)."""
    return [t for t in _all_tables(conn) if t in EXPORTED_TABLES and not _kept_out(t)]


def unclassified(conn) -> list[str]:
    """Tables that are neither exported nor kept out: a new table must be classified before an export can include it."""
    return [t for t in _all_tables(conn) if t not in EXPORTED_TABLES and not _kept_out(t)]


def licence_text(tables: list[str]) -> str:
    """LICENSE.txt: the general terms, then for each kind of terms the tables it covers."""
    by: dict[str, list[str]] = {}
    for t in tables:
        by.setdefault(EXPORTED_TABLES[t], []).append(t)
    parts = [LICENCE, "\nTerms per table:\n"]
    for key, text in EXPORT_TERMS.items():
        if by.get(key):
            parts.append(f"\n[{key}] {text}\n  tables: {', '.join(sorted(by[key]))}\n")
    return "".join(parts)


def _where(table: str) -> str:
    # text of documents that are not cleared for redistribution stays out of the public export
    if table in ("filing_chunks", "doc_tables", "filing_sections", "supply_chain_edges"):  # table cells, headings and quoted sentences from the same documents
        return """ where filing_id not in (select f.id from filings f join sources s on s.id = f.source_id
                                          where s.key in ('de_issuer_ir', 'eu_issuer_ir'))"""
    if table == "red_flags":  # text-based flags quote the report; keep those of restricted documents out
        return """ where not (flag in ('going_concern', 'auditor_change') and exists (
                     select 1 from filings f join sources s on s.id = f.source_id
                     where s.key in ('de_issuer_ir', 'eu_issuer_ir')
                       and f.id::text in (evidence->>'filing_id', evidence->'latest'->>'filing_id', evidence->'previous'->>'filing_id')))"""
    return ""


ARROW_TYPES = {
    "uuid": pa.string(), "text": pa.string(), "character varying": pa.string(), "character": pa.string(),
    "json": pa.string(), "jsonb": pa.string(), "numeric": pa.float64(), "double precision": pa.float64(),
    "real": pa.float64(), "integer": pa.int64(), "bigint": pa.int64(), "smallint": pa.int64(), "boolean": pa.bool_(),
    "date": pa.date32(), "timestamp with time zone": pa.timestamp("us", tz="UTC"), "timestamp without time zone": pa.timestamp("us"),
}


def _schema(cols: list[tuple[str, str]], batch: pa.Table) -> pa.Schema:
    """Column types from Postgres where known; inferred types (arrays, …) from the first batch, null -> string."""
    fields = []
    for (c, t), inferred in zip(cols, batch.schema, strict=True):
        typ = ARROW_TYPES.get(t, inferred.type)
        if pa.types.is_null(typ):
            typ = pa.list_(pa.string()) if t == "ARRAY" else pa.string()
        elif pa.types.is_list(typ) and pa.types.is_null(typ.value_type):  # empty arrays in the first batch
            typ = pa.list_(pa.string())
        fields.append(pa.field(c, typ))
    return pa.schema(fields)


def _column_expr(table: str, col: str, dtype: str) -> str:
    fk = REDACT_IF_ISSUER_DOCUMENT.get((table, col))
    if fk:
        return f'case when "{fk}" in {ISSUER_DOCUMENT_FILINGS} then null else "{col}" end as "{col}"'
    return _select_expr(col, dtype)


def export_table(conn, table: str, out: Path) -> int:
    cols = _columns(conn, table)
    if not cols:
        return 0
    sql = f'select {", ".join(_column_expr(table, c, t) for c, t in cols)} from "{table}"{_where(table)}'
    writer = None
    n = 0
    with conn.cursor(name=f"exp_{table}") as cur:  # server-side cursor: constant memory
        cur.execute(sql)
        while True:
            rows = cur.fetchmany(BATCH)
            if not rows:
                break
            data = {c: [r[c] for r in rows] for c, _ in cols}
            batch = pa.table(data)
            if writer is None:
                writer = pq.ParquetWriter(out, _schema(cols, batch), compression="zstd")
            batch = batch.cast(writer.schema, safe=False)
            writer.write_table(batch)
            n += len(rows)
    if writer is None:  # empty table: write schema-only file
        pq.write_table(pa.table({c: pa.array([], type=pa.string()) for c, _ in cols}), out, compression="zstd")
    else:
        writer.close()
    return n


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(day: str | None = None) -> Path:
    day = day or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    EXPORTS.mkdir(parents=True, exist_ok=True)
    stale = clear_stale()
    if stale:
        print(f"  removed folders of aborted runs: {', '.join(stale)}")
    prev_dir = next((d for d in reversed(snapshots()) if d.name != day and read_manifest(d)), None)
    prev = read_manifest(prev_dir) if prev_dir else None
    check_space(EXPORTS, prev)
    target = EXPORTS / day
    tmp = EXPORTS / f".{day}.tmp"
    tmp.mkdir(parents=True)
    try:
        _write(day, tmp, prev_dir, prev)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)  # never leave a half-written snapshot on the disk
        raise
    shutil.rmtree(target, ignore_errors=True)
    tmp.rename(target)  # atomic publish: readers never see a half-written export
    removed = prune()
    print(f"wrote {target}" + (f"; removed old snapshots {', '.join(removed)}" if removed else ""))
    return target


def _write(day: str, tmp: Path, prev_dir: Path | None, prev: dict | None) -> None:
    prev_files = {f["name"]: f for f in prev["files"]} if prev else {}
    files = []
    empty = []
    reused = 0
    with connect() as conn:
        tables = _tables(conn)
        new = unclassified(conn)
        if new:  # never silently: the export goes on without them, and says so
            print(f"  not classified for export (left out): {', '.join(new)}")
        fps = fingerprints(conn, tables)
        for t in tables:
            p = tmp / f"{t}.parquet"
            old = prev_files.get(p.name)
            if _reusable(old, fps[t], day, prev_dir):
                _link_or_copy(prev_dir / p.name, p)
                files.append({"name": p.name, "table": t, "format": "parquet", "rows": old["rows"],
                              "fingerprint": fps[t], "exported_on": old["exported_on"], "sha256": old.get("sha256")})
                reused += 1
                continue
            rows = export_table(conn, t, p)
            if not rows:              # an empty table is no data: left out, named in the manifest
                p.unlink(missing_ok=True)
                empty.append(t)
                continue
            files.append({"name": p.name, "table": t, "format": "parquet", "rows": rows,
                          "fingerprint": fps[t], "exported_on": day})
            print(f"  {t}: {rows} rows")
        sources = conn.execute("select key, name, url, licence from sources order by key").fetchall()
    with (tmp / "sources.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["key", "name", "url", "licence"])
        w.writeheader()
        w.writerows(sources)
    (tmp / "LICENSE.txt").write_text(licence_text([f["table"] for f in files]), encoding="utf-8")

    db_path = tmp / DUCKDB_NAME
    prev_db = prev_dir / DUCKDB_NAME if prev_dir else None
    same_tables = {f["name"] for f in files} == {f["name"] for f in prev_files.values() if f.get("table")}
    db_reused = bool(prev_db and prev_db.is_file() and reused == len(files) and same_tables)
    if db_reused:  # nothing changed: the previous DuckDB file holds exactly these tables
        _link_or_copy(prev_db, db_path)
    else:
        con = duckdb.connect(str(db_path))
        for fdesc in files:
            con.execute(f'create table "{fdesc["table"]}" as select * from read_parquet(?)', [str(tmp / fdesc["name"])])
        con.execute("create view latest_financials as select * from financial_values where known_to is null")
        con.close()
    files.append({"name": db_path.name, "table": None, "format": "duckdb", "rows": sum(f["rows"] for f in files),
                  "exported_on": prev_files.get(DUCKDB_NAME, {}).get("exported_on") if db_reused else day})
    if db_reused:
        files[-1]["sha256"] = prev_files.get(DUCKDB_NAME, {}).get("sha256")

    for fdesc in files:
        p = tmp / fdesc["name"]
        if not fdesc.get("sha256"):
            fdesc["sha256"] = sha256(p)
            old = prev_files.get(fdesc["name"])
            # written again but byte for byte the same: share the previous file instead
            if old and old.get("sha256") == fdesc["sha256"] and prev_dir and (prev_dir / p.name).is_file():
                p.unlink()
                _link_or_copy(prev_dir / p.name, p)
        fdesc["bytes"] = p.stat().st_size
    for extra in ("sources.csv", "LICENSE.txt"):
        p = tmp / extra
        files.append({"name": extra, "table": None, "format": extra.rsplit(".", 1)[1], "rows": None, "bytes": p.stat().st_size, "sha256": sha256(p)})
    manifest = {
        "date": day,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "licence": LICENCE,
        "excluded_tables": sorted(EXCLUDED_TABLES | set(NOT_EXPORTED)),
        "terms_per_table": {f["table"]: EXPORTED_TABLES[f["table"]] for f in files if f["table"]},
        "excluded_rules": {"prefixes": list(EXCLUDED_PREFIXES), "internal_suffixes": list(INTERNAL_SUFFIXES)},
        "empty_tables": empty,
        "notes": "numeric columns as float64; embeddings and tsvector columns omitted; issuer-website text excluded",
        "reused_from": prev_dir.name if prev_dir and reused else None,
        "tables_reused": reused,
        "files": files,
    }
    write_manifest(tmp, manifest)
    print(f"  {reused} tables unchanged since {prev_dir.name if prev_dir else '-'} (hard links)")


if __name__ == "__main__":
    run()
