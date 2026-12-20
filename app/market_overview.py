"""Market overview per index, precomputed from stored prices for the API (which only reads): market breadth
(advancers, decliners, members above their 50- and 200-day lines, new 52-week highs and lows, with history) and sector
returns (day, week, month, year to date, year; equal- and cap-weighted) with each member's return for the heat map.

    python -m app.market_overview [--index DAX,SPX] [--history-days 400] [--full] [--max-minutes 20]

Rules (one place, used by the job, the API and the tests):
- Members: the members of each index (index_members) when the row is computed. The first run computes the history
  with today's members (survivorship: the list's past composition is not kept); later runs recompute the last
  RECOMPUTE_DAYS days, so older rows keep the members they had.
- Prices: each company's own provider (price_symbols). A member's series is its adjusted close where every bar in
  the window has one, else its close (a series never mixes the two). Any exchange: nothing here depends on a region.
- Trading days of an index: dates on which at least half of its members with prices have a bar (members trade on
  several exchanges with different holidays). A member counts on a day only with a bar on that day.
- Advancer / decliner: close above / below its previous bar (at most MAX_GAP_DAYS earlier), else unchanged.
- Above the 50- / 200-day line: close above the mean of its last 50 / 200 bars, that day's included; a member with
  fewer bars is left out of that share (with_50 / with_200 count who is in).
- New 52-week high / low: close above the highest / below the lowest close of the previous bars within 365 days;
  needs bars going back at least 360 days (with_52w). Closes, not intraday highs.
- Sector returns: OICS sector (first level of companies.oics_code; 'unclassified' without one). Period return of a
  member: its close on the index's latest trading day (at most STALE_DAYS older) against its last close on or before
  the base date (1d: the index's previous trading day; 1w: 7 days, 1m: one month, 1y: one year before; ytd: the last
  day of the previous year). Equal-weighted: the mean of the members' returns. Cap-weighted: weights are the market
  caps at the start of the period (market_metrics market_cap, converted to EUR with the latest ECB rate, divided by
  1 + the member's return), so the sector return is that of a buy-and-hold portfolio; members without a market cap
  are left out of it (cap_members says how many are in). The whole index has the sector code '*'.
Derived from provider prices: never exported (app/exports.py).
"""
from __future__ import annotations

import argparse
import math
import sys
import time
from bisect import bisect_right
from datetime import date, timedelta

MAX_GAP_DAYS = 7          # a previous bar further back gives no daily change (missing data, suspension)
STALE_DAYS = 4            # a member's last bar may be this many calendar days older than the index's day
BASE_STALE_DAYS = 7       # and its base bar this many days older than the base date
MIN_DAY_SHARE = 0.5       # a date is a trading day of the index when this share of members with prices has a bar
MA_SHORT, MA_LONG = 50, 200
HIGH_LOW_DAYS = 365
HIGH_LOW_MIN_SPAN = 360   # calendar days of history a 52-week high/low needs
RECOMPUTE_DAYS = 10       # calendar days of breadth recomputed on every run (late bars, revised prices)
LOOKBACK_DAYS = 420       # calendar days loaded before the first computed day (200 bars, 52 weeks)
PERIODS = ("1d", "1w", "1m", "ytd", "1y")
BREADTH_COLS = ("members", "with_price", "advancers", "decliners", "unchanged", "above_50", "with_50", "above_200", "with_200",
                "new_highs", "new_lows", "with_52w")
ALL = "*"                 # sector code of the whole index
UNCLASSIFIED = "unclassified"


# ---------------------------------------------------------------- pure rules


def series(bars: list[tuple[date, float, float | None]]) -> tuple[list[date], list[float]]:
    """(dates, prices) from (date, close, adj_close) bars in date order: adjusted when every bar has an adjusted close."""
    use_adj = bool(bars) and all(a is not None and a > 0 for _, _, a in bars)
    pts = [(d, a if use_adj else c) for d, c, a in bars]
    pts = [(d, p) for d, p in pts if p is not None and p > 0]
    return [d for d, _ in pts], [p for _, p in pts]


def index_days(member_dates: list[list[date]], since: date) -> list[date]:
    """Trading days of an index from its members' bar dates: dates with bars of at least MIN_DAY_SHARE of the members
    that have prices."""
    have = [ds for ds in member_dates if ds]
    if not have:
        return []
    count: dict[date, int] = {}
    for ds in have:
        for d in ds:
            if d >= since:
                count[d] = count.get(d, 0) + 1
    need = max(1, math.ceil(len(have) * MIN_DAY_SHARE))
    return sorted(d for d, n in count.items() if n >= need)


def member_day(dates: list[date], px: list[float], d: date) -> dict | None:
    """One member on day d (None without a bar that day): change against the previous bar, position against its
    moving averages and its 52-week range."""
    i = bisect_right(dates, d) - 1
    if i < 0 or dates[i] != d:
        return None
    p = px[i]
    out: dict = {"change": None, "above_50": None, "above_200": None, "high": None, "low": None}
    if i > 0 and (d - dates[i - 1]).days <= MAX_GAP_DAYS:
        out["change"] = (p > px[i - 1]) - (p < px[i - 1])          # 1 up, -1 down, 0 unchanged
    if i + 1 >= MA_SHORT:
        out["above_50"] = p > sum(px[i + 1 - MA_SHORT:i + 1]) / MA_SHORT
    if i + 1 >= MA_LONG:
        out["above_200"] = p > sum(px[i + 1 - MA_LONG:i + 1]) / MA_LONG
    if (d - dates[0]).days >= HIGH_LOW_MIN_SPAN:
        j = bisect_right(dates, d - timedelta(days=HIGH_LOW_DAYS))
        prev = px[j:i]
        if prev:
            out["high"], out["low"] = p > max(prev), p < min(prev)
    return out


def breadth_row(members: list[tuple[list[date], list[float]]], d: date) -> dict:
    """The breadth of one day from the members' series."""
    days = [member_day(ds, px, d) for ds, px in members]
    days = [x for x in days if x is not None]
    ch = [x["change"] for x in days if x["change"] is not None]
    a50 = [x["above_50"] for x in days if x["above_50"] is not None]
    a200 = [x["above_200"] for x in days if x["above_200"] is not None]
    hl = [x for x in days if x["high"] is not None]
    return {"members": len(members), "with_price": len(days), "advancers": sum(c > 0 for c in ch), "decliners": sum(c < 0 for c in ch),
            "unchanged": sum(c == 0 for c in ch), "above_50": sum(a50), "with_50": len(a50), "above_200": sum(a200), "with_200": len(a200),
            "new_highs": sum(bool(x["high"]) for x in hl), "new_lows": sum(bool(x["low"]) for x in hl), "with_52w": len(hl)}


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(y, m, day)
        except ValueError:
            continue
    return date(y, m, 28)


def base_date(period: str, as_of: date, previous_day: date | None) -> date | None:
    """The date a period's return starts from (the last close on or before it is the base)."""
    if period == "1d":
        return previous_day
    if period == "1w":
        return as_of - timedelta(days=7)
    if period == "1m":
        return add_months(as_of, -1)
    if period == "ytd":
        return date(as_of.year - 1, 12, 31)
    if period == "1y":
        return add_months(as_of, -12)
    raise ValueError(period)


def price_on(dates: list[date], px: list[float], d: date, stale: int) -> float | None:
    i = bisect_right(dates, d) - 1
    if i < 0 or (d - dates[i]).days > stale:
        return None
    return px[i]


def period_return(dates: list[date], px: list[float], as_of: date, base: date | None) -> float | None:
    if base is None or base >= as_of:
        return None
    end, start = price_on(dates, px, as_of, STALE_DAYS), price_on(dates, px, base, BASE_STALE_DAYS)
    if end is None or start is None:
        return None
    if bisect_right(dates, base) == bisect_right(dates, as_of):   # no bar after the base: no move in the period
        return None
    return end / start - 1


def aggregate(rows: list[dict]) -> dict:
    """Equal- and cap-weighted return of members ({ret, cap_eur}); cap weights at the start of the period."""
    rets = [r for r in rows if r["ret"] is not None]
    capped = [r for r in rets if r.get("cap_eur") and r["cap_eur"] > 0 and r["ret"] > -1]
    w = [r["cap_eur"] / (1 + r["ret"]) for r in capped]
    return {"members": len(rows), "with_return": len(rets),
            "ret_equal": sum(r["ret"] for r in rets) / len(rets) if rets else None,
            "ret_cap": sum(wi * r["ret"] for wi, r in zip(w, capped)) / sum(w) if w else None,
            "cap_members": len(capped), "cap_eur": sum(r["cap_eur"] for r in capped) if capped else None,
            "advancers": sum(r["ret"] > 0 for r in rets), "decliners": sum(r["ret"] < 0 for r in rets)}


def sector_rows(members: list[dict]) -> dict[str, dict]:
    """Per sector code (and ALL for the whole index): the aggregate of its members ({sector, ret, cap_eur})."""
    by: dict[str, list[dict]] = {ALL: members}
    for m in members:
        by.setdefault(m["sector"] or UNCLASSIFIED, []).append(m)
    return {k: aggregate(v) for k, v in by.items()}


# ---------------------------------------------------------------- database


def eur_rates(conn) -> dict[str, float]:
    """Units of each currency per euro, the latest ECB reference rate."""
    rows = conn.execute("""select distinct on (currency) currency, rate::float8 as rate from fx_rates
                           where source = 'ecb' and base = 'EUR' and rate > 0 order by currency, day desc""").fetchall()
    return {"EUR": 1.0, **{r["currency"]: r["rate"] for r in rows}}


def to_eur(value: float | None, currency: str | None, rates: dict[str, float]) -> float | None:
    if value is None or not currency:
        return None
    r = rates.get(currency.upper())
    return value / r if r else None


def index_members(conn, code: str) -> list[dict]:
    return conn.execute(
        """select m.company_id::text as cid, coalesce(nullif(split_part(c.oics_code, '.', 1), ''), null) as sector,
                  mm.value as cap, mm.currency as cap_currency
           from index_members m join companies c on c.id = m.company_id
           left join market_metrics mm on mm.company_id = m.company_id and mm.code = 'market_cap'
           where m.index_code = %s""", (code,)).fetchall()


def load_series(conn, cids: list[str], since: date, cache: dict) -> dict[str, tuple[list[date], list[float]]]:
    """Price series per company from its own provider since a date (cached across indices within one run: a series
    loaded from an earlier date serves a later one too)."""
    want = [c for c in cids if c not in cache or cache[c][0] > since]
    if want:
        rows = conn.execute(
            """select b.company_id::text as cid, b.date, b.close::float8 as close, b.adj_close::float8 as adj
               from price_bars b join price_symbols ps on ps.company_id = b.company_id and ps.provider = b.provider and ps.status = 'ok'
               where b.company_id = any(%s::uuid[]) and b.date >= %s order by b.company_id, b.date""", (want, since)).fetchall()
        by: dict[str, list] = {c: [] for c in want}
        for r in rows:
            by[r["cid"]].append((r["date"], r["close"], r["adj"]))
        for c, bars in by.items():
            cache[c] = (since, series(bars))
    return {c: cache[c][1] for c in cids}


def refresh_index(conn, code: str, *, history_days: int, full: bool, today: date, rates: dict, cache: dict) -> dict:
    members = index_members(conn, code)
    if not members:
        return {"days": 0, "sectors": 0}
    last = conn.execute("select max(date) as d from market_breadth where index_code = %s", (code,)).fetchone()["d"]
    first = today - timedelta(days=history_days) if full or last is None else last - timedelta(days=RECOMPUTE_DAYS)
    load_from = min(first, date(today.year - 1, 12, 31) - timedelta(days=BASE_STALE_DAYS), add_months(today, -12) - timedelta(days=BASE_STALE_DAYS)) \
        - timedelta(days=LOOKBACK_DAYS)
    ser = load_series(conn, [m["cid"] for m in members], load_from, cache)
    days = index_days([ser[m["cid"]][0] for m in members], load_from)
    if not days:
        return {"days": 0, "sectors": 0}
    todo = [d for d in days if d >= first]
    mser = [ser[m["cid"]] for m in members]
    cols = BREADTH_COLS
    rows = [(code, d, *(r[c] for c in cols)) for d in todo for r in [breadth_row(mser, d)]]
    with conn.cursor() as cur:
        cur.executemany(
            f"""insert into market_breadth (index_code, date, {', '.join(cols)}) values (%s, %s, {', '.join(['%s'] * len(cols))})
                on conflict (index_code, date) do update set {', '.join(f'{c} = excluded.{c}' for c in cols)}, computed_at = now()""", rows)
        # sector returns and member returns as of the index's latest trading day: replaced as a whole
        as_of, prev = days[-1], (days[-2] if len(days) > 1 else None)
        cur.execute("delete from market_sector_returns where index_code = %s", (code,))
        cur.execute("delete from market_member_returns where index_code = %s", (code,))
        n = 0
        for period in PERIODS:
            base = base_date(period, as_of, prev)
            mrows = [{"cid": m["cid"], "sector": m["sector"], "cap_eur": to_eur(m["cap"], m["cap_currency"], rates),
                      "ret": period_return(*ser[m["cid"]], as_of, base)} for m in members]
            cur.executemany("""insert into market_member_returns (index_code, company_id, period, as_of, ret, cap_eur, sector_code)
                               values (%s, %s, %s, %s, %s, %s, %s)""",
                            [(code, m["cid"], period, as_of, m["ret"], m["cap_eur"], m["sector"] or UNCLASSIFIED) for m in mrows])
            sec = sector_rows(mrows)
            cur.executemany(
                """insert into market_sector_returns (index_code, period, sector_code, as_of, base_date, members, with_return, ret_equal,
                       ret_cap, cap_members, cap_eur, advancers, decliners) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                [(code, period, k, as_of, base, v["members"], v["with_return"], v["ret_equal"], v["ret_cap"], v["cap_members"], v["cap_eur"],
                  v["advancers"], v["decliners"]) for k, v in sec.items()])
            n += len(sec)
    conn.commit()
    return {"days": len(rows), "sectors": n, "as_of": as_of.isoformat()}


def run(conn, *, only: list[str] | None = None, history_days: int = 400, full: bool = False, max_minutes: float = 20,
        today: date | None = None, log=print) -> dict:
    started = time.monotonic()
    today = today or date.today()
    conn.execute("set lock_timeout = '5s'")
    codes = [r["code"] for r in conn.execute("select code from indices order by sort_order, code")]
    if only:
        codes = [c for c in codes if c in {o.upper() for o in only}]
    rates, cache, out = eur_rates(conn), {}, {}
    for code in codes:
        if time.monotonic() - started > max_minutes * 60:
            log("time budget used up; the rest follows next run")
            break
        out[code] = refresh_index(conn, code, history_days=history_days, full=full, today=today, rates=rates, cache=cache)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--index", help="comma list of index codes (default: all)")
    ap.add_argument("--history-days", type=int, default=400, help="first run of an index (or --full): how far back")
    ap.add_argument("--full", action="store_true", help="recompute the whole history, not only the last days")
    ap.add_argument("--max-minutes", type=float, default=20)
    a = ap.parse_args(argv)
    from app.db import connect
    with connect() as conn:
        out = run(conn, only=a.index.split(",") if a.index else None, history_days=a.history_days, full=a.full, max_minutes=a.max_minutes)
    print(f"market overview: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
