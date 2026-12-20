"""Price and market-metric routes (opt-in provider; prices are never exported)."""
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app import current
from app.core.config import _get
from app.core.singleflight import Flight
from app.db import connect
from app.i18n import pick, tl
from app.main import _company_id
from app.prices import ATTRIBUTION
from app.prices.freshness import is_stale, max_lag, trading_days_behind
from app.prices.metrics import range_52w

router = APIRouter(tags=["prices"])


class PriceBar(BaseModel):
    date: str
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float
    adj_close: float | None = None
    volume: int | None = None


class Prices(BaseModel):
    company_id: str
    symbol: str | None
    currency: str | None
    provider: str | None
    attribution: str | None
    interval: str
    bars: list[PriceBar]
    market_cap: list[dict] = []   # derived: close × shares outstanding as of the latest fiscal year known at that date
    benchmark: dict | None = None  # benchmark=auto|<code>|<symbol>: the index on the bar dates, first bar = 100 (relative performance)


class MarketMetric(BaseModel):
    code: str
    label: str
    value: float | None
    unit: str
    formula: str
    basis: str | None = None       # 'ttm': earnings of the last four quarters; 'fy': of the last fiscal year
    basis_end: str | None = None   # last day of that period


class Market(BaseModel):
    company_id: str
    symbol: str | None
    currency: str | None
    provider: str | None
    attribution: str | None
    last_close: float | None
    last_date: str | None
    price_at: str | None = None    # when the last close was fetched (UTC)
    stale: bool = False            # more than PRICES_STALE_TRADING_DAYS sessions of the home exchange behind (app.prices.freshness)
    change_pct_1d: float | None
    low_52w: float | None
    high_52w: float | None
    fundamentals_year: int | None
    fundamentals_currency: str | None
    metrics: list[MarketMetric]
    notes: list[str]


def _symbol(conn, cid: str):
    return conn.execute("select symbol, currency, provider, mic from price_symbols where company_id = %s and status = 'ok'", (cid,)).fetchone()


@router.get("/v1/companies/{key}/prices", response_model=Prices)
def prices(key: str, from_: str | None = Query(None, alias="from"), to: str | None = None,
           interval: str = Query("1d", pattern="^(1d|1wk)$"),
           benchmark: str = Query("none", max_length=24, description="auto (the company's benchmark index), none, an index code (DAX) or its symbol (^GDAXI)")):
    """Daily (or weekly: last close of each ISO week) bars. 404 when no provider data exist for the company.

    With benchmark, the index level on each bar date (the last level on or before it) as a series that starts at 100 on
    the first bar, for a relative-performance overlay; per date the best stored level of any opt-in provider (not exported)."""
    with connect() as conn:
        cid = _company_id(conn, key)
        s = _symbol(conn, cid)
        if not s:
            raise HTTPException(404, tl("No price data for this company in this instance", "Für dieses Unternehmen liegen in dieser Instanz keine Kursdaten vor"))
        rows = conn.execute(
            """select date, open::float8, high::float8, low::float8, close::float8, adj_close::float8, volume
               from price_bars where company_id = %s and provider = %s
                 and (%s::date is null or date >= %s::date) and (%s::date is null or date <= %s::date)
               order by date""", (cid, s["provider"], from_, from_, to, to)).fetchall()
        bench = _benchmark_series(conn, cid, benchmark, [r["date"] for r in rows]) if benchmark.lower() != "none" else None
        shares = conn.execute(
            """select fiscal_year, period_end, value::float8 from financial_values
               where company_id = %s and line_item_code in ('shares_outstanding', 'shares_weighted_diluted') and known_to is null
                 and fiscal_period = 'FY' order by line_item_code = 'shares_outstanding' desc, period_end""", (cid,)).fetchall()
    if interval == "1wk":
        weekly: dict[tuple[int, int], dict] = {}
        for r in rows:
            weekly[r["date"].isocalendar()[:2]] = r
        rows = list(weekly.values())
        if bench:
            keep = {r["date"].isoformat() for r in rows}
            bench["points"] = [p for p in bench["points"] if p["date"] in keep]
    bars = [PriceBar(date=r["date"].isoformat(), open=r["open"], high=r["high"], low=r["low"], close=r["close"],
                     adj_close=r["adj_close"], volume=r["volume"]) for r in rows]
    # market cap series: shares as of the most recent period end on or before the bar date
    sh = sorted({(x["period_end"], x["value"]) for x in shares})
    mcap = []
    j = -1
    for r in rows[:: max(1, len(rows) // 400)]:  # thin out for the chart
        while j + 1 < len(sh) and sh[j + 1][0] <= r["date"]:
            j += 1
        if j >= 0:
            mcap.append({"date": r["date"].isoformat(), "value": r["close"] * sh[j][1], "shares_as_of": sh[j][0].isoformat()})
    return Prices(company_id=cid, symbol=s["symbol"], currency=s["currency"], provider=s["provider"],
                  attribution=pick(ATTRIBUTION.get(s["provider"])), interval=interval, bars=bars, market_cap=mcap, benchmark=bench)


def _benchmark_series(conn, cid: str, wanted: str, dates: list) -> dict | None:
    """The benchmark index on the bar dates, rebased to 100 on the first bar date with a level (None: no levels)."""
    from app.price_moves import benchmark_for, level_on, load_levels

    if wanted.lower() == "auto":
        code = benchmark_for(conn, cid)
    else:
        r = conn.execute("select code from indices where upper(code) = upper(%s) or upper(yahoo_symbol) = upper(%s)", (wanted, wanted)).fetchone()
        if not r:
            raise HTTPException(422, tl("benchmark must be auto, none, an index code or its symbol", "benchmark muss auto, none, ein Indexkürzel oder sein Symbol sein"))
        code = r["code"]
    if not code or not dates:
        return None
    meta = conn.execute("select code, name, yahoo_symbol from indices where code = %s", (code,)).fetchone()
    levels = load_levels(conn, code, dates[0] - timedelta(days=7))   # best level per date, any provider
    ld, lc = [x[0] for x in levels], [x[1] for x in levels]
    vals = [(d, level_on(ld, lc, d)) for d in dates]
    base = next((v for _, v in vals if v), None)
    if not base:
        return None
    return {"code": meta["code"], "name": meta["name"], "symbol": meta["yahoo_symbol"],
            "base_date": next(d for d, v in vals if v).isoformat(),
            "points": [{"date": d.isoformat(), "value": v / base * 100} for d, v in vals if v]}


@router.get("/v1/companies/{key}/market", response_model=Market)
def market(key: str):
    """Last close, 1-day change, 52-week range and valuation multiples from price + latest fundamentals.

    P/E and EV/EBITDA use the last four quarters where a company's quarterly reports are read (SEC filers), else the last
    fiscal year; `basis` and `basis_end` of each metric say which."""
    with connect() as conn:
        cid = _company_id(conn, key)
        s = _symbol(conn, cid)
        if not s:
            raise HTTPException(404, tl("No price data for this company in this instance", "Für dieses Unternehmen liegen in dieser Instanz keine Kursdaten vor"))
        last = conn.execute("select date, close::float8, fetched_at from price_bars where company_id = %s and provider = %s order by date desc limit 2",
                            (cid, s["provider"])).fetchall()
        if not last:
            raise HTTPException(404, tl("No price data for this company in this instance", "Für dieses Unternehmen liegen in dieser Instanz keine Kursdaten vor"))
        since = last[0]["date"] - timedelta(days=365)
        yr = conn.execute("select date, close::float8 from price_bars where company_id = %s and provider = %s and date >= %s",
                          (cid, s["provider"], since)).fetchall()
        c = current.load(conn, cid)
    close = last[0]["close"]
    prev = last[1]["close"] if len(last) > 1 else None
    fy, fcur, shares = c.fy, c.currency, c.shares
    notes = [pick(ATTRIBUTION.get(s["provider"])) or ""]
    stale = is_stale(last[0]["date"], mic=s.get("mic"))
    if stale:
        lag = trading_days_behind(last[0]["date"], mic=s.get("mic"))
        notes.append(tl(f"The last close is from {last[0]['date'].isoformat()}, {lag} trading days behind: the price data are not current.",
                        f"Der letzte Schlusskurs ist vom {last[0]['date'].strftime('%d.%m.%Y')}, {lag} Handelstage zurück: die Kursdaten sind nicht aktuell."))
    # multiples need price and fundamentals in one currency: convert the close with ECB rates (cross via EUR);
    # US listings of non-US reporters (likely ADRs with an unknown depositary ratio) are not converted
    from app.analysis.prices import StoredPrices
    with connect() as conn:
        conv, info = StoredPrices(conn, cid, fcur)._convert(close, s["currency"], last[0]["date"])
    rs = current.ratios(c, conv if conv is not None else close)
    metrics = [{k: x.get(k) for k in ("code", "label", "value", "unit", "formula")} for code, x in rs.items() if code != "fcf_yield"]
    if conv is None:
        for m in metrics:
            m["value"] = None
        notes.append(info.get("note") or tl(f"Price currency {s['currency']} differs from reporting currency {fcur}; "
                                            "currency-mixing multiples are not shown.",
                                            f"Die Kurswährung {s['currency']} weicht von der Berichtswährung {fcur} ab; "
                                            "Multiplikatoren aus gemischten Währungen werden nicht gezeigt."))
    elif info.get("converted_from"):
        notes.append(tl(f"Close converted from {info['converted_from']} to {fcur} for the multiples ({info['fx_basis']}).",
                        f"Schlusskurs für die Multiplikatoren von {info['converted_from']} in {fcur} umgerechnet ({info['fx_basis']})."))
    if conv is not None:
        why = current.implausible(c, conv)
        if why:
            for m in metrics:
                m["value"] = None
            notes.append(why)
    notes += c.notes
    if not shares:
        notes.append(tl("Shares outstanding are missing in the standardised data; market cap and multiples need them.",
                        "Die Zahl ausstehender Aktien fehlt in den standardisierten Daten; Marktkapitalisierung und Multiplikatoren brauchen sie."))
    for m in metrics:
        x = rs[m["code"]]
        m["basis"], m["basis_end"] = "fy" if x["basis"] == "fy" else "ttm", x["end"].isoformat() if x["end"] else None
    lo, hi = range_52w([(r["date"].isoformat(), r["close"]) for r in yr])
    return Market(company_id=cid, symbol=s["symbol"], currency=s["currency"], provider=s["provider"],
                  attribution=pick(ATTRIBUTION.get(s["provider"])), last_close=close, last_date=last[0]["date"].isoformat(),
                  price_at=last[0]["fetched_at"].isoformat() if last[0].get("fetched_at") else None, stale=stale,
                  change_pct_1d=(close / prev - 1) if prev else None, low_52w=lo, high_52w=hi,
                  fundamentals_year=fy, fundamentals_currency=fcur, metrics=[MarketMetric(**m) for m in metrics], notes=[n for n in notes if n])


# The newest close per symbol is one index lookup per symbol (about 6,500: 1.4 s on the production database with cold
# index pages, 80 ms warm): computed once for every concurrent caller and kept PRICE_STATUS_CACHE_S seconds
# (singleflight), keyed by the newest fetch and run of the price job, so new prices are seen at once; the cheap parts
# (provider breakers, counts, runs) stay live.
_status_flight = Flight("price_status", ttl=float(_get("PRICE_STATUS_CACHE_S", "300") or 300), max_entries=8)


def _last_dates(conn) -> list[dict]:
    return [dict(r) for r in conn.execute(
        """select s.company_id, s.status, s.mic, m.company_id is not null as member,
                  (select b.date from price_bars b where b.company_id = s.company_id and b.provider = s.provider
                   order by b.date desc limit 1) as last_date
           from price_symbols s left join (select distinct company_id from index_members) m on m.company_id = s.company_id
           where s.status = 'ok'""").fetchall()]


@router.get("/v1/prices/status")
def price_status():
    """Provider status for the UI: the provider chain with its breaker state, how many companies have prices, the date
    of the newest stored close (as_of), the outcome counts and how current the prices of index members are."""
    from app.prices.gate import load_states
    from app.prices.providers import provider_chain

    chain = provider_chain()
    p = chain[0] if chain else None
    with connect() as conn:
        load_states(conn, [x.gate for x in chain])
        r = conn.execute(
            """select count(*) filter (where status = 'ok') as ok, count(*) filter (where status = 'no_data') as no_data,
                      count(*) filter (where status = 'error') as error, count(*) as tried,
                      count(*) filter (where status <> 'ok' and (retry_after is null or retry_after <= now())) as due_retry
               from price_symbols""").fetchone()
        outcomes = {x["o"] or "unknown": x["n"] for x in conn.execute(
            "select last_outcome as o, count(*) as n from price_symbols group by 1").fetchall()}
        # the cache key changes with every fetch of the price job (last_fetched_at) and every run: never older than the data
        ver = conn.execute("""select (select max(last_fetched_at) from price_symbols) as f,
                                     (select max(coalesce(finished_at, started_at)) from price_runs) as r""").fetchone()
        last = _status_flight.get(("last_dates", ver["f"], ver["r"], r["ok"], r["tried"]), lambda: _last_dates(conn))
        members = conn.execute(
            """select count(distinct m.company_id) as n,
                      count(distinct m.company_id) filter (where s.status = 'ok') as with_prices
               from index_members m left join price_symbols s on s.company_id = m.company_id""").fetchone()
        runs = conn.execute(
            """select distinct on (kind) kind, started_at, finished_at, providers, targets, ok, not_found, rate_limited, error,
                      skipped, reloaded, coverage, degraded, note
               from price_runs order by kind, started_at desc""").fetchall()
    dates = [x["last_date"] for x in last if x["last_date"]]
    mdates = [x["last_date"] for x in last if x["member"] and x["last_date"]]
    stale = [x for x in last if x["last_date"] and is_stale(x["last_date"], mic=x["mic"])]
    iso = lambda v: v.isoformat() if v else None  # noqa: E731
    providers = []
    for x in chain:
        s = x.gate.state()
        providers.append({"name": x.name, "primary": x is p, "breaker_open": x.gate.is_open(), "open_until": iso(s["open_until"]),
                          "consecutive_failures": s["consecutive_failures"], "last_error": s["last_error"],
                          "last_error_at": iso(s["last_error_at"]), "last_ok_at": iso(s["last_ok_at"]),
                          "attribution": pick(ATTRIBUTION.get(x.name))})
    return {"provider": p.name if p else None, "attribution": pick(ATTRIBUTION.get(p.name)) if p else None,
            "providers": providers,
            "companies_with_prices": r["ok"], "symbols_tried": r["tried"],
            "as_of": max(dates).isoformat() if dates else None,     # newest stored close, not the date of the request
            "coverage": {"ok": r["ok"], "no_data": r["no_data"], "error": r["error"], "due_retry": r["due_retry"],
                         "outcomes": outcomes, "stale": len(stale), "stale_after_trading_days": max_lag(),
                         "index_members": members["n"], "index_members_with_prices": members["with_prices"],
                         "index_members_stale": sum(1 for x in stale if x["member"]),
                         "index_members_oldest_last_date": min(mdates).isoformat() if mdates else None},
            "runs": {x["kind"]: {k: (iso(v) if k.endswith("_at") else v) for k, v in x.items() if k != "kind"} for x in runs}}
