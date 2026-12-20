"""Freshness register: for each kind of data, how long ago its job ran (fetch age) and how old its newest data point
is (content age), each measured against what is expected, so a job that runs but brings nothing new is seen as well
as a job that stopped. Share prices and other daily market data count their age in trading days (app.market_calendar):
a weekend or a holiday does not make them stale.

Status per data kind (the worse of fetch and content):
    OK           within the expected interval (ratio <= 1; content age in days: <= 0.8, an early warning before the budget)
    AGING        1-2 times the interval (content age in days: 0.8-2)
    FUTURE_DATED rows dated after now (more than FUTURE_TOLERANCE ahead: a time zone or parser error, a pre-dated entry);
                 they are left out of the newest data point, so they cannot hide a stopped feed, and reported as a
                 warning of their own (content.future = how many, at least)
    STALE        2-4 times
    CRITICAL     more than 4 times
    EMPTY        the job ran, but fewer rows than min_records exist
    NOT_YET_RUN  no run on record and no rows: a source not activated on this instance (no alarm)
    DISABLED     an opt-in source that is switched off (e.g. no price provider configured)

Fetch age comes from the worker's schedule state (data/worker_state.json, written by app.worker per schedule entry)
and, where the table has one, from the newest fetched/computed time stored with the rows; the newer of the two counts.

    GET /v1/health/data                    every data kind (+ news channel health, app.news_health)
    GET /v1/companies/{key}/freshness      per company: prices in trading days of its exchange, news by its rotation
"""
from __future__ import annotations

import json
import threading
import time as _time
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from app import market_calendar as cal

STATE = Path(__file__).resolve().parent.parent / "data" / "worker_state.json"   # app.worker.STATE (not imported: side effects)
RATIOS = ((1.0, "OK"), (2.0, "AGING"), (4.0, "STALE"))
CONTENT_RATIOS = ((0.8, "OK"), (2.0, "AGING"), (4.0, "STALE"))   # content age in days: AGING from 0.8 of the budget
ORDER = ("NOT_YET_RUN", "DISABLED", "OK", "AGING", "FUTURE_DATED", "EMPTY", "STALE", "CRITICAL")   # worse to the right
FUTURE_TOLERANCE = timedelta(hours=1)   # newer than now + this: future-dated (a date column: after tomorrow, UTC)
FUTURE_LIMIT = 1000                     # future-dated rows are counted up to this many
ALARM = ("STALE", "CRITICAL", "EMPTY")
CACHE_S = 120


@dataclass(frozen=True)
class Dataset:
    key: str
    label: tuple[str, str]               # (English, German)
    table: str
    sql: str                             # one row: newest (date or timestamptz), fetched (timestamptz or null)
    slots: tuple[str, ...]               # schedule labels of app.worker.SCHEDULE that load it
    interval: timedelta                  # expected time between runs (schedule plus the time a run takes)
    max_stale: timedelta | int           # allowed content age; an int counts trading days
    min_records: int = 1
    enabled_env: str | None = None       # opt-in source: off unless this setting is there
    note: tuple[str, str] | None = None
    mics: tuple[str, ...] | None = None  # calendar of a trading-day max_stale (default: the share price exchanges)


H, D = timedelta(hours=1), timedelta(days=1)


def _sql(table: str, col: str, fetched: str, *, where: str = "", day: bool = False) -> str:
    """newest (rows dated up to now + FUTURE_TOLERANCE; a date column: up to tomorrow), fetched, and future: the rows
    dated later, counted up to FUTURE_LIMIT. Each part is its own subquery, so an index on the column serves it."""
    cond = f"{where} and " if where else ""
    limit = "%(future_day)s" if day else "%(future)s"
    return (f"select (select max({col}) from {table} where {cond}{col} <= {limit}) as newest, "
            f"{f'(select {fetched} from {table})' if fetched.startswith('max(') else fetched} as fetched, "
            f"(select count(*) from (select 1 from {table} where {cond}{col} > {limit} limit %(limit)s) f) as future")

# macro: observations up to tomorrow, projections (period on or after the series' projection_from) left out; later
# periods that are no projection are future-dated (FUTURE_DATED, as for the other kinds)
_NOT_PROJECTION = "(s.projection_from is null or o.period < s.projection_from)"
MACRO_SQL = (
    "select (select max(o.period) from macro_observations o join macro_series s on s.id = o.series_id "
    f"where o.period <= %(future_day)s and {_NOT_PROJECTION}) as newest, null::timestamptz as fetched, "
    "(select count(*) from (select 1 from macro_observations o join macro_series s on s.id = o.series_id "
    f"where o.period > %(future_day)s and {_NOT_PROJECTION} limit %(limit)s) f) as future")

DATASETS: tuple[Dataset, ...] = (
    Dataset("prices", ("Share prices", "Aktienkurse"), "price_bars",
            # median of each symbol's newest close (one index lookup per symbol): a few current symbols do not hide a stopped feed
            """select percentile_disc(0.5) within group (order by d) as newest, max(f) as fetched, max(d) as newest_any,
                      count(*) filter (where fut) as future
               from (select (select max(b.date) from price_bars b where b.company_id = ps.company_id and b.date <= %(future_day)s) as d,
                            exists (select 1 from price_bars b where b.company_id = ps.company_id and b.date > %(future_day)s) as fut,
                            ps.last_fetched_at as f
                     from price_symbols ps where ps.status = 'ok') x""",
            ("prices",), 25 * H, 1, enabled_env="prices",
            note=("Median of the newest close per symbol, in trading days of the exchanges prices come from.",
                  "Median des jüngsten Schlusskurses je Wertpapier, in Handelstagen der Börsen, von denen die Kurse stammen.")),
    Dataset("index_levels", ("Index levels", "Indexstände"), "index_levels",
            _sql("index_levels", "date", "max(fetched_at)", day=True), ("prices",), 25 * H, 2, enabled_env="prices",
            note=("Loaded by the index_levels job right after the share prices.", "Geladen vom Job index_levels direkt nach den Aktienkursen.")),
    Dataset("exchange_closures", ("Learned exchange closures", "Gelernte Börsenschließtage"), "exchange_calendar_state",
            "select max(observed_until) as newest, max(updated_at) as fetched from exchange_calendar_state", ("prices",), 25 * H, 3,
            enabled_env="prices",
            note=("Holidays the calendar rules cannot know (lunar, announced), learned from the stored prices after each price run.",
                  "Feiertage, die die Kalenderregeln nicht kennen können (Mondkalender, angekündigt), nach jedem Kurslauf aus den gespeicherten Kursen gelernt.")),
    Dataset("market_metrics", ("Market cap and multiples", "Marktkapitalisierung und Multiplikatoren"), "market_metrics",
            _sql("market_metrics", "price_date", "max(computed_at)", day=True), ("prices", "us edgar", "de pipeline"),
            25 * H, 2, enabled_env="prices"),
    Dataset("news", ("News headlines", "Nachrichten-Schlagzeilen"), "news_items",
            _sql("news_items", "published_at", "(select max(last_run_at) from news_targets)"),
            ("news",), 7 * H, 2 * D),
    Dataset("news_sentiment", ("News sentiment", "Nachrichten-Stimmung"), "news_sentiment",
            """select n.published_at as newest, s.scored_at as fetched from news_items n join news_sentiment s on s.news_id = n.id
               where n.published_at <= %(future)s order by n.published_at desc limit 1""", ("news",), 7 * H, 2 * D),
    Dataset("news_stories", ("News stories and scores", "Meldungsgruppen und Bewertungen"), "news_stories",
            _sql("news_stories", "last_seen", "max(updated_at)"), ("news",), 7 * H, 2 * D,
            note=("Same-event grouping, source tiers, importance and credibility (app.news_cluster) after each news run.",
                  "Gruppierung gleicher Ereignisse, Quellenstufen, Wichtigkeit und Glaubwürdigkeit (app.news_cluster) nach jedem Nachrichtenlauf.")),
    Dataset("price_moves", ("Price moves and their news", "Kursbewegungen und ihre Nachrichten"), "price_move_state",
            "select max(last_bar_date) as newest, max(computed_at) as fetched from price_move_state", ("prices", "news"), 7 * H, 2,
            enabled_env="prices",
            note=("Abnormal moves against the benchmark index (app.price_moves), after the prices and after each news run.",
                  "Auffällige Bewegungen gegenüber dem Vergleichsindex (app.price_moves), nach den Kursen und nach jedem Nachrichtenlauf.")),
    Dataset("market_overview", ("Market breadth and sector returns", "Marktbreite und Sektorrenditen"), "market_breadth",
            "select max(date) as newest, max(computed_at) as fetched from market_breadth", ("prices",), 25 * H, 2, enabled_env="prices",
            note=("Breadth and sector returns per index (app.market_overview), right after the share prices.",
                  "Marktbreite und Sektorrenditen je Index (app.market_overview), direkt nach den Aktienkursen.")),
    Dataset("crypto_prices", ("Crypto prices", "Krypto-Kurse"), "crypto_prices",
            """select min(d) as newest, max(f) as fetched from (select (select max(p.date) from crypto_prices p where p.asset_id = a.id) as d,
                      (select max(p.fetched_at) from crypto_prices p where p.asset_id = a.id) as f from crypto_assets a where a.tracked) x""",
            ("crypto",), 25 * H, 2, mics=("XCRY",),
            note=("Daily close of the tracked assets (oldest of them), counted in calendar days: crypto trades every day.",
                  "Tagesschlusskurs der beobachteten Werte (der älteste zählt), in Kalendertagen: Krypto wird täglich gehandelt.")),
    Dataset("crypto_holdings", ("Crypto holdings of companies", "Krypto-Bestände von Unternehmen"), "company_crypto_holdings",
            "select max(as_of) as newest, max(fetched_at) as fetched from company_crypto_holdings", ("crypto",), 25 * H, 200 * D,
            note=("Balance-sheet dates of quarterly and annual reports: the newest is a few months old by nature.",
                  "Bilanzstichtage von Quartals- und Jahresberichten: Der jüngste ist naturgemäß einige Monate alt.")),
    Dataset("prediction_markets", ("Prediction markets", "Prognosemärkte"), "prediction_market_days",
            "select max(day) as newest, (select max(updated_at) from prediction_markets) as fetched from prediction_market_days",
            ("prediction markets",), 13 * H, 2 * D),
    Dataset("cot", ("CFTC Commitments of Traders", "CFTC Commitments of Traders"), "cot_positions",
            "select max(report_date) as newest, max(fetched_at) as fetched from cot_positions", ("cot",), 8 * D, 11 * D,
            note=("Weekly: Tuesday's positions, published on Friday (in US federal holiday weeks on the next business day).",
                  "Wöchentlich: die Positionen vom Dienstag, veröffentlicht am Freitag (in Wochen mit US-Feiertag am nächsten Werktag).")),
    Dataset("market_sentiment", ("Market sentiment index", "Markt-Stimmungsindex"), "market_sentiment",
            "select max(date) as newest, max(computed_at) as fetched from market_sentiment", ("prices",), 25 * H, 2, enabled_env="prices",
            note=("Computed after the daily prices from breadth, highs and lows, momentum, volatility, bonds, news and futures positioning.",
                  "Nach den Tageskursen berechnet aus Marktbreite, Hochs und Tiefs, Momentum, Volatilität, Anleihen, Nachrichten und Futures-Positionierung.")),
    Dataset("filings", ("Filings", "Veröffentlichungen"), "filings",
            _sql("filings", "released_at", "null::timestamptz", where="withdrawn_at is null"),
            ("esef pipeline", "edgar live", "us edgar"), 2 * H, 3 * D),
    Dataset("regulation", ("Regulation radar", "Regulierungsradar"), "reg_items",
            _sql("reg_items", "published_at", "max(fetched_at)", where="hidden_reason is null"),
            ("regulation",), 4 * H, 7 * D),
    Dataset("macro", ("Macro indicators", "Makro-Indikatoren"), "macro_observations",
            MACRO_SQL, ("market data",), 25 * H, 120 * D,
            note=("Monthly and quarterly series: the newest period is a few weeks old by nature. Projections (IMF WEO) do not count; "
                  "an observation dated after tomorrow that is no projection is future-dated.",
                  "Monats- und Quartalsreihen: Die jüngste Periode ist naturgemäß einige Wochen alt. Prognosen (IWF WEO) zählen nicht; "
                  "eine Beobachtung nach morgen, die keine Prognose ist, gilt als in die Zukunft datiert.")),
    Dataset("fx_rates", ("FX reference rates", "Devisen-Referenzkurse"), "fx_rates",
            _sql("fx_rates", "day", "null::timestamptz", day=True), ("rates",), 25 * H, 2),
    Dataset("yield_curves", ("Yield curves", "Zinsstrukturkurven"), "yield_curve_points",
            _sql("yield_curve_points", "day", "null::timestamptz", day=True), ("rates",), 25 * H, 3),
    Dataset("consensus", ("Analyst consensus", "Analystenkonsens"), "consensus_snapshots",
            _sql("consensus_snapshots", "as_of", "max(retrieved_at)", day=True), ("consensus",), 25 * H, 30 * D),
    Dataset("accuracy", ("Track record", "Treffsicherheit"), "accuracy_guidance",
            "select max(checked_at) as newest, max(checked_at) as fetched from accuracy_guidance", ("track record",), 25 * H, 2 * D,
            note=("Consensus and guidance against the reported figures, own signals settled (app.accuracy), daily after the guidance.",
                  "Konsens und Prognosen gegen die berichteten Zahlen, eigene Signale aufgelöst (app.accuracy), täglich nach den Prognosen.")),
    Dataset("short_positions", ("Net short positions", "Netto-Leerverkaufspositionen"), "short_positions",
            _sql("short_positions", "position_date", "max(retrieved_at)", day=True), ("shorts",), 25 * H, 7 * D),
    Dataset("insiders", ("Insider transactions", "Insidergeschäfte"), "insider_transactions",
            _sql("insider_transactions", "filed_on", "null::timestamptz", day=True), ("market data",), 25 * H, 14 * D),
    # content = the newest run in which every MCP tool answered within its schema: a failing day turns it AGING, two STALE
    Dataset("mcp_canary", ("MCP tool check", "MCP-Werkzeugprüfung"), "mcp_canary_runs",
            "select max(started_at) filter (where tools_failed = 0) as newest, max(started_at) as fetched from mcp_canary_runs",
            ("mcp canary",), 25 * H, 25 * H,
            note=("Daily call of every MCP tool with example arguments (app.mcp_canary); content age counts from the last run without failures.",
                  "Täglicher Aufruf jedes MCP-Werkzeugs mit Beispielargumenten (app.mcp_canary); das Inhaltsalter zählt ab dem letzten Lauf ohne Fehler.")),
    Dataset("sanctions", ("Sanctions lists", "Sanktionslisten"), "sanctions_entries",
            "select max(checked_at) filter (where status = 'ok') as newest, max(checked_at) as fetched from sanctions_lists",
            ("sanctions",), 25 * H, 3 * D,
            note=("OFAC, US Consolidated Screening List, EU and UK lists (UN when enabled in SANCTIONS_LISTS), read daily (app.sanctions); newest = last good read.",
                  "OFAC, US Consolidated Screening List, EU- und UK-Listen (UN, wenn in SANCTIONS_LISTS eingeschaltet), täglich gelesen (app.sanctions); jüngster Stand = letzter erfolgreicher Abruf.")),
    Dataset("procurement", ("Public procurement awards", "Öffentliche Aufträge"), "procurement_awards",
            "select max(award_date) as newest, max(fetched_at) as fetched from procurement_awards", ("procurement",), 8 * D, 21 * D,
            note=("USAspending and TED, weekly (app.procurement); award date of the newest award.",
                  "USAspending und TED, wöchentlich (app.procurement); Vergabedatum des jüngsten Auftrags.")),
)
BY_KEY = {d.key: d for d in DATASETS}


# ───────────────────────── pure logic ─────────────────────────

def grade(ratio: float | None, ratios: tuple = RATIOS) -> str | None:
    if ratio is None:
        return None
    for limit, status in ratios:
        if ratio <= limit:
            return status
    return "CRITICAL"


def worst(*statuses: str | None) -> str:
    present = [s for s in statuses if s]
    return max(present, key=ORDER.index) if present else "NOT_YET_RUN"


def _as_dt(v) -> datetime | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=UTC)
    return datetime(v.year, v.month, v.day, tzinfo=UTC)


def _mics(mics) -> list[str]:
    return [m for m in (mics or cal.price_mics()) if cal.known(m)] or ["XETR"]


def trading_lag(newest: date, now: datetime, mics: tuple[str, ...] | list[str] | None = None) -> int:
    """Sessions since the newest close: trading days after it up to the latest session that has closed, on the union
    of the given exchanges (a day counts when any of them traded)."""
    return cal.sessions_behind(newest, now, _mics(mics))


def holiday_tolerance(now: datetime, mics: tuple[str, ...] | list[str] | None = None) -> int:
    """At most one session forgiven when every exchange of the union may have a holiday its calendar cannot know yet
    (market_calendar.holiday_tolerance): no stale alarm from an unknown holiday."""
    ms = _mics(mics)
    upto = max(cal.last_closed_session(m, now) for m in ms)
    return min(cal.holiday_tolerance(m, upto) for m in ms)


def evaluate(ds: Dataset, *, now: datetime, last_run: datetime | None, fetched: datetime | None, newest, count: int,
             enabled: bool = True, mics: tuple[str, ...] | list[str] | None = None, future: int = 0) -> dict:
    """Status of one data kind from what was measured (newest: the newest data point not dated in the future; future:
    how many rows are, at least). Pure."""
    ran = max((x for x in (_as_dt(last_run), _as_dt(fetched)) if x), default=None)
    fetch_ratio = (now - ran) / ds.interval if ran else None
    content: dict = {"newest": newest.isoformat() if newest else None}
    content_ratio = None
    if newest is not None:
        if isinstance(ds.max_stale, int):
            d = newest.date() if isinstance(newest, datetime) else newest
            lag = trading_lag(d, now, mics)
            content.update(age=lag, unit="trading_days", max=ds.max_stale)
            tol = holiday_tolerance(now, mics) if lag else 0
            if tol:
                content["holiday_tolerance"] = tol
            content_ratio = max(0, lag - tol) / ds.max_stale
        else:
            age = now - _as_dt(newest)
            content.update(age=round(age / D, 2), unit="days", max=round(ds.max_stale / D, 2))
            content_ratio = max(age, timedelta(0)) / ds.max_stale
    fetch = {"last_run_at": ran.isoformat() if ran else None, "age_hours": round((now - ran) / H, 1) if ran else None,
             "expected_hours": round(ds.interval / H, 1), "ratio": round(fetch_ratio, 2) if fetch_ratio is not None else None,
             "status": grade(fetch_ratio)}
    content["ratio"] = round(content_ratio, 2) if content_ratio is not None else None
    # trading days are whole sessions (one behind is the normal state of a close published the next morning): the
    # early warning at 0.8 applies to budgets in time
    content["status"] = grade(content_ratio, RATIOS if isinstance(ds.max_stale, int) else CONTENT_RATIOS)
    if future:
        content["future"] = future
    if not enabled and count == 0:
        status = "DISABLED"
    elif ran is None and count == 0:
        status = "NOT_YET_RUN"
    elif count < ds.min_records:
        status = "EMPTY"
    else:
        status = worst(fetch["status"], content["status"]) if (fetch["status"] or content["status"]) else "OK"
        if future:
            status = worst(status, "FUTURE_DATED")
    return {"key": ds.key, "status": status, "fetch": fetch, "content": content, "records_at_least": count,
            "min_records": ds.min_records}


# ───────────────────────── measuring ─────────────────────────

def worker_state(path: Path | None = None) -> dict[str, datetime]:
    """Schedule label -> start of its last run (app.worker writes it; the API reads the same data volume)."""
    try:
        raw = json.loads((path or STATE).read_text())
    except (FileNotFoundError, ValueError, OSError):
        return {}
    out = {}
    for k, v in raw.items():
        try:
            out[k] = _as_dt(datetime.fromisoformat(v))
        except (TypeError, ValueError):
            continue
    return out


def _enabled(ds: Dataset) -> bool:
    if ds.enabled_env != "prices":
        return True
    from app.prices.providers import provider_chain
    return bool(provider_chain())   # PRICES_PROVIDERS / PRICES_PROVIDER, Twelve Data with its key


def measure(conn, ds: Dataset, now: datetime | None = None) -> dict:
    """newest, fetched, count (bounded by min_records) and future (rows dated after now, bounded) of one data kind; a
    missing table or a slow query gives nothing."""
    now = now or datetime.now(UTC)
    try:
        with conn.transaction():
            conn.execute("set local statement_timeout = '5s'")
            if not conn.execute("select to_regclass(%s) is not null as x", (ds.table,)).fetchone()["x"]:
                return {"newest": None, "fetched": None, "count": 0, "error": "table missing"}
            params = {"future": now + FUTURE_TOLERANCE, "future_day": (now + D).date(), "limit": FUTURE_LIMIT}
            row = (conn.execute(ds.sql, params) if "%(" in ds.sql else conn.execute(ds.sql)).fetchone() or {}
            n = conn.execute(f"select count(*)::int as n from (select 1 from {ds.table} limit %s) x", (max(ds.min_records, 1),)).fetchone()["n"]
            return {"newest": row.get("newest"), "fetched": row.get("fetched"), "count": n, "future": int(row.get("future") or 0)}
    except Exception as e:  # noqa: BLE001 - one slow or broken query must not hide the other data kinds
        return {"newest": None, "fetched": None, "count": 0, "error": type(e).__name__}


_cache: dict = {}
_cache_lock = threading.Lock()


def data_health(conn, now: datetime | None = None, use_cache: bool = True) -> dict:
    """All data kinds, measured at most every CACHE_S seconds (labels are added per request by the router)."""
    with _cache_lock:
        hit = _cache.get("all")
        if use_cache and now is None and hit and _time.monotonic() - hit[0] < CACHE_S:
            return hit[1]
    now = now or datetime.now(UTC)
    cal.refresh_learned(conn)
    state = worker_state()
    out = []
    for ds in DATASETS:
        m = measure(conn, ds, now)
        last_run = max((state[s] for s in ds.slots if s in state), default=None)
        r = evaluate(ds, now=now, last_run=last_run, fetched=m["fetched"], newest=m["newest"], count=m["count"], enabled=_enabled(ds),
                     future=m.get("future", 0), mics=ds.mics)
        if m.get("error"):
            r["error"] = m["error"]
        out.append(r)
    res = {"checked_at": now.isoformat(timespec="seconds"), "status": worst(*(r["status"] for r in out if r["status"] in ORDER[2:])) if out else "OK",
           "datasets": out, "worker_state_found": bool(state)}
    with _cache_lock:
        _cache["all"] = (_time.monotonic(), res)
    return res


# ───────────────────────── per company ─────────────────────────

NEWS_ROTATION = {"indexed": 24 * H, "other": 7 * D}   # app.news: index members daily, the rest weekly


def company_prices(conn, cid: str, as_of: date | None, now: datetime | None = None) -> dict | None:
    """The company's newest stored close against its own exchange's calendar (prices in trading days). The stale rule
    is the one of the share price endpoints (app.prices.freshness), so the badge and /market never disagree."""
    if as_of is None:
        return None
    from app.prices.freshness import close_freshness
    cal.refresh_learned(conn)
    mic = None
    if conn.execute("select to_regclass('price_symbols') is not null as x").fetchone()["x"]:
        r = conn.execute("select mic from price_symbols where company_id = %s", (cid,)).fetchone()
        mic = r["mic"] if r and r["mic"] else None
    return close_freshness(as_of, mic, now or datetime.now(UTC))


def company_news(conn, cid: str, now: datetime | None = None) -> dict | None:
    """When the company's news were last read, against its rotation (index members daily, others weekly)."""
    if not conn.execute("select to_regclass('news_targets') is not null as x").fetchone()["x"]:
        return None
    now = now or datetime.now(UTC)
    r = conn.execute(
        """select nt.last_run_at, exists (select 1 from index_members m where m.company_id = nt.company_id) as indexed,
                  (select max(published_at) from news_items n where n.company_id = nt.company_id) as newest
           from news_targets nt where nt.company_id = %s""", (cid,)).fetchone()
    if not r or not r["last_run_at"]:
        return {"last_run_at": None, "newest": None, "status": "NOT_YET_RUN", "stale": False}
    interval = NEWS_ROTATION["indexed" if r["indexed"] else "other"]
    # one missed rotation is normal (the job's time budget); stale from twice the rotation on
    status = grade((now - r["last_run_at"]) / interval)
    return {"last_run_at": r["last_run_at"].isoformat(), "newest": r["newest"].isoformat() if r["newest"] else None,
            "expected_hours": round(interval / H), "status": status, "stale": status in ("STALE", "CRITICAL")}


def reset_cache() -> None:
    with _cache_lock:
        _cache.clear()
    from app.core.singleflight import reset_all
    reset_all()   # the API's short caches over this (app.routers.health_data)
