"""Open Company Facts background worker: migrations + scheduled ingest jobs.

    python -m app.worker                 # run forever (schedule below)
    python -m app.worker once <job>      # run one job now (esef, facts, ir, pdf, embed, exports, financials, all)
    python -m app.worker migrate         # apply app/migrations/*.sql that have not been applied yet
    python -m app.worker list            # show jobs and whether their module exists

Design:
- Every job is an existing, idempotent module run as a subprocess (`python -m app.<module>`), so a
  crash or memory leak in one job never takes the worker down, and modules stay runnable by hand.
- Optional jobs (embed, exports, financials) are skipped when their module does not exist yet.
- A Postgres advisory lock per job prevents two workers (or a worker and a human) from running the
  same job at once.
- Schedule (UTC): ESEF ingest hourly at :05, then facts + financials + PDF conversion + embeddings;
  issuer-IR ingest daily 02:30; exports nightly 04:00; EDGAR latest-filings feed every 5 minutes;
  webhook deliveries every minute; fundamentals digests (app.digest) every 15 minutes; log retention nightly 04:30; short positions daily 19:40;
  company-compiled consensus (discovery, then ingest) daily 04:40; markets (JP, KR, UK registers) daily 08:20;
  filing sections, people and red flags daily 08:50; prices, index levels, learned exchange closures (app.exchange_closures), market breadth and sector returns (app.market_overview), price moves (app.price_moves) and the market sentiment index (app.market_sentiment) daily 22:30 when an exchange closed a session since the last price run, price moves again after each news run; FX rates and yield curves daily 23:20;
  issuer instruments (FIRDS) daily 10:30; companies listed in Germany (FIRDS) Saturdays 23:40; trend radar (themes,
  then research and media signals) Sundays 11:10; track record (app.accuracy) daily 09:40; release gate
  (app.release_gate: score and ranking drift against last week's snapshot) Sundays 10:20; MCP tool canary (app.mcp_canary)
  daily 10:25; public procurement (app.procurement) Saturdays 13:10; crypto closes and holdings daily 00:25; prediction
  markets every 12 hours; CFTC Commitments of Traders Fridays 21:45; news every 6 hours, then headline sentiment and news stories
  (app.news_cluster: same-event grouping, source tiers, scores).
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import logging
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg

from app.db import DSN

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS = Path(__file__).resolve().parent / "migrations"
JOB_TIMEOUT_S = 3 * 3600

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s worker %(message)s", datefmt="%Y-%m-%dT%H:%M:%SZ")
logging.Formatter.converter = time.gmtime
log = logging.getLogger("worker")


@dataclass(frozen=True)
class Job:
    name: str
    module: str
    args: tuple[str, ...] = ()
    optional: bool = False  # skip silently if the module does not exist yet
    inputs: str | None = None  # SQL, one row: what the job reads. Same row and same code as after its last success: not run again for a day
    inproc: bool = False  # light, frequent job: call module.main(args) in the worker instead of a new interpreter


# What the two long text readers of the hourly chain read (they took 5-10 minutes every hour with no new report)
TEXT_INPUTS = "select (select (count(*), max(created_at))::text from filing_texts), (select (count(*), max(created_at), sum(fiscal_year))::text from filings " \
              "where source_id not in (select id from sources where key = 'sec_edgar'))"  # no ESRS facts there; every run touches updated_at
REPORT_INPUTS = """
select (select (count(*), max(created_at))::text from filing_texts), (select (count(*), max(created_at))::text from statement_roles),
       (select (count(*), max(known_from), max(known_to))::text from financial_values
        where company_id in (select f.company_id from filings f join filing_texts x on x.filing_id = f.id))"""
INPUTS_MAX_AGE = timedelta(hours=23)  # a change the fingerprint does not see is picked up within a day


JOBS: dict[str, Job] = {
    "qualitative": Job("qualitative", "app.qualitative", ("run", "--limit", "800", "--max-minutes", "40"), optional=True),  # chapters of the report, prepared ahead (no AI)
    "esef": Job("esef", "app.ingest_esef", ("--all",)),
    "facts": Job("facts", "app.facts"),
    "financials": Job("financials", "app.financials", optional=True), # full statements: filings.xbrl.org xBRL-JSON + ESEF package linkbases
    "financials_pdf": Job("financials_pdf", "app.financials_pdf.run", optional=True), # PDF statements
    "segments_pdf": Job("segments_pdf", "app.financials_pdf.segments", optional=True),  # revenue breakdowns from PDF report text
    "ixbrl": Job("ixbrl", "app.financials_pdf.ixbrl", optional=True),  # ESEF inline XBRL from issuer websites -> xbrl_facts
    "shares_pdf": Job("shares_pdf", "app.financials_pdf.shares", optional=True),  # share count from the share-capital statement
    "text_figures": Job("text_figures", "app.financials_pdf.textread", ("--apply",), optional=True, inputs=REPORT_INPUTS),  # key figures the table reading missed
    "share_units": Job("share_units", "app.share_units", ("--apply",), optional=True),  # share counts tagged in millions
    "ir": Job("ir", "app.ingest_ir"),
    "pdf": Job("pdf", "app.convert_pdf"),
    "embed": Job("embed", "app.embed", optional=True), # embeddings for hybrid search
    "fts": Job("fts", "app.fts", optional=True),  # stored 'simple' tsvectors for search: batched backfill + concurrent GIN index (no-op once complete)
    "exports": Job("exports", "app.exports", optional=True), # Parquet + DuckDB snapshot
    # added by the main session (v3): full EU coverage queue, US EDGAR, German pipeline, news
    "eu_queue_facts": Job("eu_queue_facts", "app.queue", ("run", "--kind", "extract_facts", "--limit", "200", "--max-seconds", "3000"), optional=True),
    "eu_queue_text": Job("eu_queue_text", "app.queue", ("run", "--kind", "fetch_text", "--limit", "50", "--max-seconds", "3000"), optional=True),
    "us_submissions": Job("us_submissions", "app.ingest_edgar", ("submissions",), optional=True),
    "us_facts": Job("us_facts", "app.ingest_edgar", ("facts", "--top", "500"), optional=True),
    "consistency": Job("consistency", "app.consistency", optional=True),  # the same ratio everywhere; its exit code 1 marks the run as failed
    "guards": Job("guards", "app.guards", optional=True),  # data invariants (fund holdings complete, no future years, valid classes); exit 1 on a breach
    # public correction log: relevant changes of published values (settled 48 h) and mapping/catalog version changes
    "corrections": Job("corrections", "app.corrections", ("--max-minutes", "30"), optional=True),
    # reading test of the finished report text, another 150 companies each night (all within about two weeks)
    "report_audit": Job("report_audit", "app.report_pdf.audit", ("--limit", "150", "--rotate", "--fail-on-hard", "--out", "/tmp/report_audit.jsonl"), optional=True),
    "ttm": Job("ttm", "app.ttm", ("--limit", "600"), optional=True),  # last four quarters of SEC filers outside the daily top 500
    "us_text": Job("us_text", "app.ingest_edgar", ("text", "--limit", "300", "--history", "2021", "--window"), optional=True),  # every company's reports of the trend window
    "de_pipeline": Job("de_pipeline", "app.pipeline_de", optional=True),
    "news": Job("news", "app.news", optional=True),
    "industry": Job("industry", "app.industry", optional=True),
    # SEC + ESEF duplicates (e.g. a 20-F filer that also files ESEF) merge into the LEI company (conservative rule)
    "dedupe": Job("dedupe", "app.dedupe", ("--apply",), optional=True),
    "esg": Job("esg", "app.esg", optional=True, inputs=TEXT_INPUTS),
    "regulation": Job("regulation", "app.regulation", optional=True),
    "wikidata": Job("wikidata", "app.wikidata_enrich", ("--max-minutes", "30"), optional=True),
    # links LEIs and CIKs to Wikidata items from the official dump (44 GB stream, one core for hours): start by hand, see docs/self-hosting.md
    "wikidata_dump": Job("wikidata_dump", "app.wikidata_dump", optional=True),
    "scores": Job("scores", "app.scores", optional=True),
    "oics": Job("oics", "app.oics", optional=True),
    "holdings": Job("holdings", "app.holdings", ("--previous",), optional=True),
    "insiders": Job("insiders", "app.insiders", optional=True),
    "calendar": Job("calendar", "app.calendar", optional=True),
    "macro": Job("macro", "app.macro", optional=True),
    "factors": Job("factors", "app.factors", optional=True),
    "sentiment": Job("sentiment", "app.sentiment", optional=True),
    "news_cluster": Job("news_cluster", "app.news_cluster", ("--max-minutes", "30"), optional=True),  # stories, tiers, scores of new news items
    "tables": Job("tables", "app.tables", ("--max-minutes", "45"), optional=True),
    # time budget instead of a symbol count (PRICES_MAX_MINUTES, default 150): every due symbol in a fair order, app.prices
    "prices": Job("prices", "app.prices", ("--since", "2015-01-01"), optional=True),
    "identifiers": Job("identifiers", "app.identifiers", ("--skip-gleif", "--minutes", "40"), optional=True),
    "identifiers_gleif": Job("identifiers_gleif", "app.identifiers", ("--minutes", "20"), optional=True),
    "blocked_sources": Job("blocked_sources", "app.blocked_sources", optional=True),  # which sources robots.txt closes
    # near-realtime EDGAR (XBRL feed, daily index, data.sec.gov) and webhook delivery
    "edgar_live": Job("edgar_live", "app.edgar_live", optional=True),
    # every minute: in-process (a fresh interpreter cost ~0.6 CPU-s per run, 1440 runs a day, for usually no work)
    "webhooks": Job("webhooks", "app.webhooks", ("dispatch",), optional=True, inproc=True),
    # fundamentals digest (app/digest): confirmation mails and the digests that are due, by e-mail, Slack, Discord, Telegram
    "digest": Job("digest", "app.digest", ("run", "--max-minutes", "10"), optional=True),
    "retention": Job("retention", "app.retention"),
    "sec_known_from": Job("sec_known_from", "app.sec_known_from", ("--max-minutes", "30"), optional=True),  # known_from of SEC values = filing publication (backfill, idempotent)
    "slug_aliases": Job("slug_aliases", "app.slug_alias", ("reslug",), optional=True),  # ASCII slugs, old ones kept as 301 aliases  # old operational log rows (MCP audit 90 d, admin audit 365 d)
    "banks": Job("banks", "app.banks", ("all",), optional=True),  # EBA transparency exercise + FDIC call reports
    "supply_chain": Job("supply_chain", "app.supply_chain", optional=True),  # disclosed customers/suppliers from report text
    "consensus": Job("consensus", "app.consensus", optional=True),
    # ingest of every found source without a discovery batch of its own: runs right after consensus_discover, so a page
    # found tonight has its figures tonight (it used to wait for the Sunday run)
    "consensus_ingest": Job("consensus_ingest", "app.consensus", ("--discover-batch", "0"), optional=True),
    "consensus_discover": Job("consensus_discover", "app.consensus.discover", (), optional=True),  # batch + budget grow with the due queue  # finds issuers' consensus pages (consensus_sources)  # company-compiled analyst consensus (IR websites)
    "issuer_notices": Job("issuer_notices", "app.issuer_notices", (), optional=True),  # non-US index members; budget grows with unread sites  # EU managers' transactions (MAR 19) + voting-rights notifications: issuer IR sites, AFM
    "shorts": Job("shorts", "app.shorts", optional=True),  # net short positions (AMF, FCA archive)
    # filing sections (table of contents), people and governing bodies, red flags
    "sections": Job("sections", "app.sections", ("--limit", "300"), optional=True),
    "people": Job("people", "app.people", ("--recent-days", "14"), optional=True),
    "red_flags": Job("red_flags", "app.red_flags", ("--signals", "300"), optional=True),
    "guidance": Job("guidance", "app.guidance.run", optional=True),  # company outlook from forecast reports and 8-K releases
    # track record: consensus and guidance against reported figures, own signals recorded and settled (bounded)
    "accuracy": Job("accuracy", "app.accuracy", ("--max-minutes", "40"), optional=True),
    # release gate: score distributions and cohort rankings against last week's snapshot (report only, data/release-gate)
    "release_gate": Job("release_gate", "app.release_gate", ("weekly",), optional=True),
    "markets": Job("markets", "app.markets", ("all",), optional=True),  # Japan (EDINET), Korea (OpenDART), UK (Companies House); skips without keys
    "indices": Job("indices", "app.indices", ("--no-levels",), optional=True),  # index constituents (DAX, MDAX, ...), matched to companies
    "us_companies": Job("us_companies", "app.ingest_edgar", ("companies",), optional=True),  # newly listed SEC issuers
    "us_rank": Job("us_rank", "app.ingest_edgar", ("rank",), optional=True),  # revenue ranking incl. IFRS filers (20-F/40-F)
    "listed_universe": Job("listed_universe", "app.listed_universe", optional=True),  # every share on a German regulated market (ESMA FIRDS)
    "completeness": Job("completeness", "app.completeness", optional=True),  # what each listed German company misses, and why; queues loads
    "discover": Job("discover", "app.discover_reports", optional=True),  # new annual-report URLs for the DE index list
    "funds": Job("funds", "app.funds", optional=True),  # SEC N-PORT fund holdings: newest quarter, downloaded when new
    "market_metrics": Job("market_metrics", "app.prices.market_job", optional=True),  # market cap/multiples from stored prices
    # abnormal moves vs the benchmark index, the headline that explains them, follow-up of unexplained ones (incremental)
    "price_moves": Job("price_moves", "app.price_moves", ("--max-minutes", "30", "--no-levels"), optional=True),
    # daily index levels (benchmarks of the price moves, index charts), only indices that are behind; after the prices
    "index_levels": Job("index_levels", "app.indices", ("--levels-only",), optional=True),
    # exchange closures the calendar rules cannot know (lunar and announced holidays), learned from the stored bars
    "exchange_closures": Job("exchange_closures", "app.exchange_closures", optional=True),
    # breadth and sector returns per index from the stored prices (app.market_overview), read by /v1/market/*; after the prices
    "market_overview": Job("market_overview", "app.market_overview", ("--max-minutes", "20"), optional=True),
    # OCF sentiment index 0-100 per region (app.market_sentiment), last in the price slot: reads breadth and the day's moves
    "market_sentiment": Job("market_sentiment", "app.market_sentiment", optional=True),
    "rates": Job("rates", "app.rates", optional=True),  # daily ECB FX reference rates; ECB, Bundesbank and US Treasury yield curves
    # crypto: daily closes of the top assets (CoinPaprika; CoinGecko only with a robots.txt exception), then companies' holdings
    "crypto": Job("crypto", "app.crypto", optional=True),
    # Polymarket + Kalshi markets with a company or macro link, today's price (twice a day)
    "prediction_markets": Job("prediction_markets", "app.prediction_markets", optional=True),
    "cot": Job("cot", "app.market_sentiment.cot", optional=True),  # CFTC Commitments of Traders (weekly, Fridays)
    "instruments": Job("instruments", "app.instruments", ("--minutes", "40"), optional=True),  # equity + debt per issuer and subsidiaries (ESMA FIRDS, GLEIF)
    "trends": Job("trends", "app.trends", optional=True),  # trend radar: themes from annual reports (rebuilt as a whole)
    "trend_signals": Job("trend_signals", "app.trends.signals", ("--max-minutes", "90"), optional=True),  # arXiv + tech news per theme, hype phase
    # names and kinds of the trend topics: the configured AI, else a small model on this CPU (hours; goes on next run)
    "trend_names": Job("trend_names", "app.trends.names", ("--max-minutes", "300"), optional=True),
    # every MCP tool once with example arguments, answers checked against the output schemas; result in mcp_canary_runs
    "mcp_canary": Job("mcp_canary", "app.mcp_canary", ("--store",), optional=True),
    # official sanctions and export-control lists (OFAC, US CSL, EU, UK, UN): delta, screening, red flags, sanctions.match
    "sanctions": Job("sanctions", "app.sanctions", ("run",), optional=True),
    # public procurement: US federal contracts (USAspending) and EU award notices (TED), new ones and a bounded backfill
    # towards PROCUREMENT_SINCE, then the supplier links (unambiguous keys only) and GLEIF parents
    "procurement": Job("procurement", "app.procurement", ("--max-minutes", "120"), optional=True),
}
# what runs after an ingest, in order
# full statements first (app.financials, >= 150 line items); the legacy 14-item extractor only fills filings it
# could not handle (no ESEF package). The old order let legacy facts claim every filing first, so a fresh
# container install ended with 14 line items per report (smoke test, 2026-11-08).
AFTER_INGEST = ("financials", "facts", "pdf", "ixbrl", "financials_pdf", "text_figures", "segments_pdf", "shares_pdf", "share_units", "embed", "esg", "tables", "scores",
                "market_metrics")  # new statements change shares/net debt: refresh market cap and multiples


def module_exists(module: str) -> bool:
    """True if `python -m <module>` can run: a module, or a package that has a __main__.py."""
    try:
        spec = importlib.util.find_spec(module)
        if spec is None:
            return False
        if spec.submodule_search_locations is not None:  # package: needs __main__
            return importlib.util.find_spec(f"{module}.__main__") is not None
        return True
    except ModuleNotFoundError:
        return False


def _lock_key(name: str) -> int:
    return int.from_bytes(hashlib.sha256(f"opencompanyfacts-job:{name}".encode()).digest()[:8], "big", signed=True)


def _code_hash() -> str:
    h = hashlib.sha256()
    for f in sorted((ROOT / "app").rglob("*.py")):
        h.update(f.read_bytes())
    return h.hexdigest()


def _fingerprint(conn, job: Job) -> str:
    return hashlib.sha256((_code_hash() + str(job.args) + str(conn.execute(job.inputs).fetchone())).encode()).hexdigest()


def _inputs_file() -> Path:
    return STATE.with_name("worker_inputs.json")


def _unchanged(conn, job: Job, now: datetime) -> bool:
    try:
        old = json.loads(_inputs_file().read_text())[job.name]
        return now - datetime.fromisoformat(old["at"]) < INPUTS_MAX_AGE and old["print"] == _fingerprint(conn, job)
    except (FileNotFoundError, ValueError, KeyError, TypeError, psycopg.Error):
        return False


def _remember_inputs(conn, job: Job, now: datetime) -> None:
    """After a success, its own results included: only what others write later makes it due again."""
    path = _inputs_file()
    try:
        st = json.loads(path.read_text())
    except (FileNotFoundError, ValueError):
        st = {}
    try:
        st[job.name] = {"at": now.isoformat(), "print": _fingerprint(conn, job)}
        tmp = path.with_suffix(f".{id(st)}.tmp")
        tmp.write_text(json.dumps(st, indent=1, sort_keys=True))
        tmp.replace(path)
    except (OSError, psycopg.Error):
        log.exception("inputs of %s not remembered; it runs again next time", job.name)


def run_job(name: str) -> bool:
    """Run one job under an advisory lock. Returns True on success or skip."""
    job = JOBS[name]
    if not module_exists(job.module):
        level = log.info if job.optional else log.error
        level("skip %s: module %s not present", name, job.module)
        return job.optional
    with psycopg.connect(DSN, autocommit=True) as conn:
        got = conn.execute("select pg_try_advisory_lock(%s)", (_lock_key(name),)).fetchone()[0]
        if not got:
            log.warning("skip %s: already running elsewhere", name)
            return True
        try:
            started = time.monotonic()
            if job.inputs and _unchanged(conn, job, datetime.now(UTC)):
                log.info("unchanged %s: nothing new to read", name)
                return True
            log.info("start %s (%s %s)", name, job.module, " ".join(job.args))
            if job.inproc:
                return _run_inproc(job, started)
            proc = subprocess.run(
                [sys.executable, "-m", job.module, *job.args],
                cwd=ROOT, timeout=JOB_TIMEOUT_S, capture_output=True, text=True,
            )
            tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-15:])
            took = time.monotonic() - started
            if proc.returncode == 0:
                log.info("done %s in %.0fs\n%s", name, took, tail)
                if job.inputs:
                    _remember_inputs(conn, job, datetime.now(UTC))
                return True
            log.error("failed %s (exit %s) after %.0fs\n%s", name, proc.returncode, took, tail)
            return False
        except subprocess.TimeoutExpired:
            log.error("timeout %s after %ss", name, JOB_TIMEOUT_S)
            return False
        finally:
            conn.execute("select pg_advisory_unlock(%s)", (_lock_key(name),))


def _run_inproc(job: Job, started: float) -> bool:
    """A light job in the worker process: same exit-code contract as the subprocess path, errors are logged."""
    try:
        code = importlib.import_module(job.module).main(list(job.args))
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    except Exception:  # noqa: BLE001 - one failed delivery round must not stop the scheduler
        log.exception("failed %s after %.0fs", job.name, time.monotonic() - started)
        return False
    took = time.monotonic() - started
    if not code:
        log.info("done %s in %.0fs", job.name, took)
        return True
    log.error("failed %s (exit %s) after %.0fs", job.name, code, took)
    return False


def run_pipeline(first: str) -> None:
    """An ingest job followed by everything that depends on new filings."""
    if run_job(first):
        for name in AFTER_INGEST:
            run_job(name)


# ───────────────────────── migrations ─────────────────────────

MIGRATION_LOCK_TIMEOUT = "5s"
MIGRATION_LOCK_RETRIES = 20  # 20 x (5 s + 30 s pause): about 12 minutes before a start gives up
ALREADY_THERE = {"42P07", "42701", "42710", "42P06", "42723", "42P16"}  # duplicate table/column/object/schema/function/...
# A migration whose first line is this marker runs statement by statement outside a transaction (autocommit): needed
# for CREATE INDEX CONCURRENTLY and to keep each lock on a busy table short (add a column, then add a CHECK as NOT VALID,
# then VALIDATE it under a lock that lets reads and writes go on). Every statement must be safe to run again: a retry
# after a lock timeout starts the file from the top, a statement whose object exists already is skipped.
NO_TRANSACTION = "-- migrate: no-transaction"
CONCURRENT_INDEX = re.compile(r"create\s+(?:unique\s+)?index\s+concurrently\s+if\s+not\s+exists\s+(\w+)", re.I)


def statements(sql: str) -> list[str]:
    """The statements of a no-transaction migration: split at a semicolon that ends a line (no function bodies in
    such files); comment-only pieces dropped."""
    out = []
    for part in re.split(r";[ \t]*(?:--[^\n]*)?\n", sql + "\n"):
        body = "\n".join(line for line in part.splitlines() if not line.strip().startswith("--")).strip()
        if body:
            out.append(part.strip())
    return out


def _apply_without_transaction(conn, name: str, sql: str) -> None:
    """Run each statement on its own (conn in autocommit). An index that an earlier, interrupted CREATE INDEX
    CONCURRENTLY left invalid is dropped first, so the retry builds it properly."""
    for stmt in statements(sql):
        m = CONCURRENT_INDEX.search(stmt)
        if m:
            bad = conn.execute("""select 1 from pg_index i join pg_class c on c.oid = i.indexrelid
                                  where c.relname = %s and not i.indisvalid""", (m.group(1).lower(),)).fetchone()
            if bad:
                log.warning("migration %s: index %s was left invalid; building it again", name, m.group(1))
                conn.execute(f"drop index concurrently if exists {m.group(1)}")
        try:
            conn.execute(stmt)
        except psycopg.errors.LockNotAvailable:
            raise
        except psycopg.Error as e:
            if getattr(e, "sqlstate", None) not in ALREADY_THERE:
                raise
            log.info("migration %s: already there (%s): %s", name, e.sqlstate, stmt.splitlines()[0][:80])


def migrate() -> int:
    """Apply app/migrations/*.sql in name order, once each (tracked in schema_migrations).

    A migration that fails only because its objects already exist (applied by hand earlier) is
    recorded as applied with a warning, so the dev DB and fresh DBs converge.
    """
    files = sorted(MIGRATIONS.glob("*.sql")) if MIGRATIONS.is_dir() else []
    applied_now = 0
    with psycopg.connect(DSN) as conn:
        conn.execute(
            """create table if not exists schema_migrations (
                 name text primary key, sha256 char(64) not null, applied_at timestamptz not null default now())""")
        conn.commit()
        done = {r[0] for r in conn.execute("select name from schema_migrations").fetchall()}
        for f in files:
            if f.name in done:
                continue
            sql = f.read_text(encoding="utf-8")
            sha = hashlib.sha256(sql.encode()).hexdigest()
            plain = sql.lstrip().startswith(NO_TRANSACTION)
            for attempt in range(MIGRATION_LOCK_RETRIES):
                try:
                    # a migration that waits for a table lock would queue every API request behind it:
                    # give up after a few seconds and try again (running jobs commit in between)
                    conn.execute(f"set lock_timeout = '{MIGRATION_LOCK_TIMEOUT}'")
                    if plain:
                        conn.commit()
                        conn.autocommit = True
                        try:
                            _apply_without_transaction(conn, f.name, sql)
                        finally:
                            conn.autocommit = False
                    else:
                        conn.execute(sql)
                    log.info("applied migration %s", f.name)
                    break
                except psycopg.errors.LockNotAvailable:
                    conn.rollback()
                    log.warning("migration %s: table busy, retry %d/%d in 30 s", f.name, attempt + 1, MIGRATION_LOCK_RETRIES)
                    time.sleep(30)
                except psycopg.Error as e:
                    conn.rollback()
                    if getattr(e, "sqlstate", None) not in ALREADY_THERE:
                        log.error("migration %s failed: %s", f.name, str(e).splitlines()[0])
                        return 1
                    log.warning("migration %s: objects already exist (%s); recording as applied", f.name, e.sqlstate)
                    break
            else:
                log.error("migration %s: tables stayed locked; not applied (next start retries)", f.name)
                return 1
            conn.execute("set lock_timeout = 0")
            conn.execute("insert into schema_migrations (name, sha256) values (%s, %s)", (f.name, sha))
            conn.commit()
            applied_now += 1
    log.info("migrations: %d applied now, %d files total", applied_now, len(files))
    return 0


# ───────────────────────── schedule ─────────────────────────

def _next(now: datetime, *, minute: int, hour: int | None = None) -> datetime:
    """Next time at hh:mm (daily) or at :mm (hourly) strictly after now."""
    if hour is None:
        t = now.replace(minute=minute, second=0, microsecond=0)
        return t if t > now else t + timedelta(hours=1)
    t = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return t if t > now else t + timedelta(days=1)


def _every_hours(now: datetime, *, hours: int, minute: int) -> datetime:
    """Next hh:mm strictly after now with hh a multiple of `hours` (at 12:29, every 6 hours at :50 is 12:50, not 18:50)."""
    t = now.replace(hour=now.hour // hours * hours, minute=minute, second=0, microsecond=0)
    return t if t > now else t + timedelta(hours=hours)


def _weekly(now: datetime, *, weekday: int, hour: int, minute: int) -> datetime:
    """Next given weekday (Monday = 0) at hh:mm, strictly after now."""
    t = now.replace(hour=hour, minute=minute, second=0, microsecond=0) + timedelta(days=(weekday - now.weekday()) % 7)
    return t if t > now else t + timedelta(days=7)


def enrich_new_members() -> tuple:  # noqa: N802 - runs the jobs in order when called
    return tuple(run_job(name) for name in ("wikidata", "identifiers", "industry", "oics", "market_metrics"))


def consensus_chain() -> tuple:
    """Consensus discovery, then the ingest of every found source (discovered ones included) in the same night."""
    return run_job("consensus_discover"), run_job("consensus_ingest")


def _every(now: datetime, *, minutes: int) -> datetime:
    """Next multiple of `minutes` past the hour, strictly after now (e.g. every 5 minutes: :00, :05, ...)."""
    t = now.replace(second=0, microsecond=0)
    return t + timedelta(minutes=minutes - t.minute % minutes)


def last_price_run() -> datetime | None:
    """Start of the latest successful price run: one that loaded something, or one in which nothing failed (every
    symbol was current). None before the first run or without the table."""
    try:
        with psycopg.connect(DSN, autocommit=True) as conn:
            row = conn.execute(
                """select max(started_at) from price_runs where kind = 'prices'
                   and (coalesce(ok, 0) > 0 or coalesce(error, 0) + coalesce(rate_limited, 0) + coalesce(skipped, 0) = 0)""").fetchone()
    except psycopg.Error:
        return None
    return row[0] if row else None


def prices_slot(now=None, last_run=None) -> bool:
    """The daily price chain: share prices (app.prices), index levels, the exchange closures learned from them
    (app.exchange_closures), breadth and sector returns per index (app.market_overview), then the abnormal moves with their headlines (app.price_moves). Runs when an exchange we take prices from has closed a session since the last successful
    price run (app.prices.freshness.new_session_since), not by weekday: a Friday run that failed or was missed is
    caught up on Saturday, and a day without a new close (a weekend after a good Friday run, 25 December) is skipped.
    The run loads the missed range, so nothing is lost; the moves of news that arrive on a skipped day are taken by
    the price_moves run after each news run."""
    from app.prices.freshness import new_session_since
    now = now or datetime.now(UTC)
    last_run = last_run if last_run is not None else last_price_run()
    if not new_session_since(last_run, now):
        log.info("skip prices: no session closed since the last price run (%s)", last_run)
        return True
    ok = run_job("prices")
    ok = run_job("index_levels") and ok
    ok = run_job("exchange_closures") and ok
    ok = run_job("market_overview") and ok
    ok = run_job("price_moves") and ok
    # the sentiment index reads breadth (market_overview) and the day's moves: last in the slot
    return run_job("market_sentiment") and ok


def listed_chain() -> tuple:
    """Listed companies from the register, then what new ones need before the night's report discovery (01:40) and the
    daily instrument lookup (10:30, never looked up first). The follow-up jobs take only what is new or due."""
    if not run_job("listed_universe"):
        return ()
    return enrich_new_members()


SCHEDULE = [  # (label, next-run function, action)
    # first in the list: after a deployment the new companies exist before the other overdue jobs look for work
    ("listed universe", lambda n: _weekly(n, weekday=5, hour=23, minute=40), listed_chain),
    ("esef pipeline", lambda n: _next(n, minute=5), lambda: run_pipeline("esef")),
    ("ir pipeline", lambda n: _next(n, minute=30, hour=2), lambda: run_pipeline("ir")),
    ("exports", lambda n: _next(n, minute=0, hour=4), lambda: run_job("exports")),
    # v3: EU queue hourly (facts then text, bounded), US daily, German pipeline nightly, news every 6 h
    ("identifiers queue", lambda n: _next(n, minute=35), lambda: run_job("identifiers")),
    ("eu queue", lambda n: _next(n, minute=20), lambda: (run_job("eu_queue_facts"), run_job("eu_queue_text"), run_job("embed"))),
    ("us edgar", lambda n: _next(n, minute=15, hour=6), lambda: (run_job("us_submissions"), run_job("dedupe"), run_job("us_facts"), run_job("ttm"), run_job("market_metrics"), run_job("consistency"), run_job("us_text"), run_job("embed"), run_job("scores"))),
    ("de pipeline", lambda n: _next(n, minute=45, hour=3), lambda: (run_job("de_pipeline"), run_job("ixbrl"), run_job("text_figures"), run_job("segments_pdf"), run_job("shares_pdf"),
                                                                 run_job("market_metrics"))),
    # prices, then index levels, then abnormal moves and their headlines (skipped on days without a session; the moves
    # run again after every news run below, once the new headlines have their stories and scores)
    ("prices", lambda n: _next(n, minute=30, hour=22), lambda: prices_slot()),
    # market data (K2): calendar + macro daily, 13F + insiders daily as well (re-runs are idempotent; SEC publishes quarterly)
    ("market data", lambda n: _next(n, minute=0, hour=7), lambda: (run_job("calendar"), run_job("macro"), run_job("insiders"), run_job("holdings"))),
    ("regulation", lambda n: _every_hours(n, hours=3, minute=40), lambda: run_job("regulation")),
    ("identifiers + industry", lambda n: _next(n, minute=10, hour=5), lambda: (run_job("wikidata"), run_job("identifiers_gleif"), run_job("industry"), run_job("oics"))),
    ("news", lambda n: _every_hours(n, hours=6, minute=50), lambda: (run_job("news"), run_job("sentiment"), run_job("news_cluster"), run_job("price_moves"))),
    ("factors", lambda n: _next(n, minute=20, hour=6), lambda: run_job("factors")),
    # the SEC builds its feed at :00, :10, ... and it is there two minutes later; webhook deliveries (new events + due retries) every minute
    ("edgar live", lambda n: _every(n - timedelta(minutes=3), minutes=10) + timedelta(minutes=3), lambda: run_job("edgar_live")),
    ("webhooks", lambda n: _every(n, minutes=1), lambda: run_job("webhooks")),
    # digests go out at the local hour of the subscriber: every 15 minutes the due ones (a few minutes late at most)
    ("digest", lambda n: _every(n, minutes=15), lambda: run_job("digest")),
    ("blocked sources", lambda n: _next(n, minute=50, hour=0), lambda: run_job("blocked_sources")),  # once a day; log error when one is new
    ("retention", lambda n: _next(n, minute=30, hour=4), lambda: (run_job("retention"), run_job("fts"))),
    # bank supervision data (FDIC quarterly, EBA yearly; cached files are reused) and supply-chain edges from new report text
    ("banks + supply chain", lambda n: _next(n, minute=50, hour=6), lambda: (run_job("banks"), run_job("supply_chain"))),
    ("shorts", lambda n: _next(n, minute=40, hour=19), lambda: run_job("shorts")),
    ("issuer notices", lambda n: _next(n, minute=20, hour=1), lambda: run_job("issuer_notices")),  # nightly, outside web peak hours  # AMF updates its file on working days
    # consensus: discovery of new/stale pages, then the ingest of every found source, daily (issuers update after reports)
    ("consensus", lambda n: _next(n, minute=40, hour=4), consensus_chain),
    ("governance", lambda n: _next(n, minute=50, hour=8), lambda: (run_job("sections"), run_job("people"), run_job("red_flags"))),
    # sanctions lists daily (OFAC and the CSL publish during the US day, EU/UK/UN in the European day); screening right after
    ("sanctions", lambda n: _next(n, minute=10, hour=7), lambda: run_job("sanctions")),
    ("qualitative", lambda n: _next(n, minute=10, hour=5), lambda: run_job("qualitative")),  # bounded; changed companies only
    ("markets", lambda n: _next(n, minute=20, hour=8), lambda: run_job("markets")),
    # coverage upkeep: index changes weekly, SEC listings and ranking weekly (the daily SEC chain takes the top N
    # by this rank), new report URLs daily ahead of the issuer-IR and German pipelines (02:30, 03:45)
    # new constituents get their identifiers, website, industry and OICS class the same morning, not a day later
    ("indices", lambda n: _weekly(n, weekday=0, hour=4, minute=50), lambda: (run_job("indices"), *enrich_new_members())),
    ("us listings + rank", lambda n: _weekly(n, weekday=6, hour=5, minute=20), lambda: (run_job("us_companies"), run_job("us_rank"))),
    ("report discovery", lambda n: _next(n, minute=40, hour=1), lambda: run_job("discover")),
    # after the German pipeline of the night; what is still missing is loaded company by company through the queue
    ("completeness", lambda n: _next(n, minute=40, hour=9), lambda: run_job("completeness")),
    # after the night's loads and classes: data invariants, then the reading test of 150 reports (about 4 minutes)
    ("guards", lambda n: _next(n, minute=10, hour=10), lambda: (run_job("guards"), run_job("report_audit"))),
    # after the night's loads: what changed in the published values (logged once settled), and new method versions
    ("corrections", lambda n: _next(n, minute=40, hour=10), lambda: run_job("corrections")),
    ("fund holdings", lambda n: _weekly(n, weekday=5, hour=3, minute=10), lambda: run_job("funds")),  # SEC publishes quarterly
    # FX + curves after the Treasury's evening release (ECB 16:00 CET, Bundesbank same day); FIRDS publishes every morning
    ("rates", lambda n: _next(n, minute=20, hour=23), lambda: run_job("rates")),
    ("instruments", lambda n: _next(n, minute=30, hour=10), lambda: run_job("instruments")),
    # crypto trades every day: the UTC day's close exists from 00:00 UTC; the job runs every day, weekends included
    ("crypto", lambda n: _next(n, minute=25, hour=0), lambda: run_job("crypto")),
    ("prediction markets", lambda n: _every_hours(n, hours=12, minute=15), lambda: run_job("prediction_markets")),
    # the CFTC publishes on Fridays 15:30 Eastern (20:30 UTC, 19:30 in US summer time); a holiday week moves it to Monday,
    # which the next Friday's run catches up (it loads every report since the newest stored one)
    ("cot", lambda n: _weekly(n, weekday=4, hour=21, minute=45), lambda: run_job("cot")),
    # company slugs in ASCII ('deutsche-boerse' for 'deutsche-b-rse'); the old slug answers 301 (app.slug_alias)
    ("slug aliases", lambda n: _next(n, minute=35, hour=4), lambda: run_job("slug_aliases")),
    ("sec known_from", lambda n: _next(n, minute=50, hour=4), lambda: run_job("sec_known_from")),
    ("guidance", lambda n: _next(n, minute=10, hour=9), lambda: run_job("guidance")),  # after the reports and the SEC chain  # after the Asian filing day
    # track record after the guidance of the morning and the prices of the night before
    ("track record", lambda n: _next(n, minute=40, hour=9), lambda: run_job("accuracy")),
    # weekly drift audit of scores and rankings (after the Saturday loads, before the trend radar)
    ("release gate", lambda n: _weekly(n, weekday=6, hour=10, minute=20), lambda: run_job("release_gate")),
    # trend radar weekly: themes from the reports, then their research and media signals (new arXiv days, new headlines)
    ("trend radar", lambda n: _weekly(n, weekday=6, hour=11, minute=10), lambda: (run_job("trends"), run_job("trend_signals"), run_job("trend_names"))),
    # after the night's loads and the guards: every MCP tool once (the tools call the API at OPENCOMPANYFACTS_API)
    ("mcp canary", lambda n: _next(n, minute=25, hour=10), lambda: run_job("mcp_canary")),
    # public procurement weekly (USAspending updates daily, TED publishes on working days); Saturday afternoon, outside
    # the night pipelines; a first run continues the backfill each week until PROCUREMENT_SINCE is reached
    ("procurement", lambda n: _weekly(n, weekday=5, hour=13, minute=10), lambda: run_job("procurement")),
]


# When each schedule entry last ran, kept in the data volume: a worker that starts (new install, image rebuild,
# host reboot) runs whatever never ran or missed its slot, instead of waiting for the next one (macro data at
# 07:00 the next day, 2026-11-30). Two workers share the file: one that finds a slot already done skips it.
STATE = ROOT / "data" / "worker_state.json"


def _state() -> dict[str, str]:
    try:
        return json.loads(STATE.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def _mark(label: str, when: datetime) -> None:
    st = _state()
    st[label] = when.isoformat()
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(f".{id(st)}.tmp")
    tmp.write_text(json.dumps(st, indent=1, sort_keys=True))
    tmp.replace(STATE)


def first_due(label: str, nxt, now: datetime, state: dict[str, str]) -> datetime:
    """now for a schedule entry that never ran or missed a slot since its last run, else its next slot."""
    last = state.get(label)
    if last is None:
        return now
    try:
        prev = datetime.fromisoformat(last)
    except ValueError:
        return now
    return now if nxt(prev) <= now else nxt(now)


_stopping = False


def _on_term(signum, frame) -> None:
    """docker stop: the job in progress is cut off, so its schedule entry must not be marked as done."""
    global _stopping
    _stopping = True
    log.warning("stop requested; the running job will not be marked as done")
    raise SystemExit(0)


def run_slot(label: str, due: datetime, action) -> bool:
    """Run one schedule entry once across all workers. False: another worker is running it right now.

    The job locks alone let the second worker follow the first one through a pipeline and repeat every job."""
    with psycopg.connect(DSN, autocommit=True) as conn:
        key = _lock_key(f"slot:{label}")
        if not conn.execute("select pg_try_advisory_lock(%s)", (key,)).fetchone()[0]:
            return False
        done = _state().get(label)
        if done and datetime.fromisoformat(done) >= due:
            return True  # finished elsewhere between the look at the state file and the lock
        started = datetime.now(UTC)
        try:
            action()
        except Exception:  # never let one job kill the loop
            log.exception("job %s crashed", label)
        if not _stopping:
            _mark(label, started)
        return True  # closing the connection releases the lock


def loop() -> None:
    signal.signal(signal.SIGTERM, _on_term)
    if migrate() != 0:
        log.error("migrations failed; worker keeps running but jobs may fail")
    now = datetime.now(UTC)
    state = _state()
    due = {label: first_due(label, nxt, now, state) for label, nxt, _ in SCHEDULE}
    for label, t in due.items():
        log.info("%s %s at %s", "catch up" if t == now else "scheduled", label, t.strftime("%Y-%m-%d %H:%M UTC"))
    while True:
        now = datetime.now(UTC)
        for label, nxt, action in SCHEDULE:
            if now >= due[label]:
                done = _state().get(label)
                if done and datetime.fromisoformat(done) >= due[label]:
                    due[label] = nxt(datetime.fromisoformat(done))  # the other worker ran this slot
                    continue
                try:
                    ran = run_slot(label, due[label], action)
                except psycopg.Error:  # database away (restart): the entry stays due
                    log.exception("no database for %s; trying again", label)
                    break
                if not ran:
                    continue  # the other worker is on it: due stays, so a crash of that worker is caught up here
                if _stopping:
                    return
                due[label] = nxt(datetime.now(UTC))
                log.info("next %s at %s", label, due[label].strftime("%Y-%m-%d %H:%M UTC"))
        time.sleep(20)

def main(argv: list[str]) -> int:
    if not argv:
        loop()
        return 0
    cmd = argv[0]
    if cmd == "migrate":
        return migrate()
    if cmd == "list":
        for j in JOBS.values():
            print(f"{j.name:15} {j.module:22} {'present' if module_exists(j.module) else 'missing'}{' (optional)' if j.optional else ''}")
        return 0
    if cmd == "once" and len(argv) == 2:
        name = argv[1]
        if name == "all":
            run_pipeline("esef")
            run_pipeline("ir")
            return 0 if run_job("exports") else 1
        if name not in JOBS:
            print(f"unknown job {name!r}; choose from {', '.join(JOBS)} or all", file=sys.stderr)
            return 2
        return 0 if run_job(name) else 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
