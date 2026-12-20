"""Learned exchange closures: the holidays the rules of app.market_calendar cannot know (Lunar New Year, Chuseok,
Diwali, Eid, Vesak, the Chinese Golden Weeks, Jewish holidays, Matariki, election days, bridge days), read from the
stored daily prices instead of a hand-made list.

A weekday (by the exchange's own weekend) is a learned closure when
  - more than 90 % (EXCHANGE_CLOSURE_SHARE) of the exchange's shares that have bars on the nearest normal sessions
    before and after it (each at most NEIGHBOUR_DAYS away) have no bar that day,
  - at least EXCHANGE_CLOSURE_MIN_SYMBOLS (default 5) shares count, and
  - the exchange's main index (the index listed on that exchange, app.indices.main_index, else the first index of its
    country by sort order, when it has stored levels in the window) has no level that day either.
A share that has bars on the rule holidays of its exchange in the window does not follow that exchange's calendar
(a listing priced elsewhere, a provider filling gaps) and is left out of the vote: on 2 January 2026, Berchtoldstag,
3 of 21 Swiss shares had bars, all of them also on 24 and 31 December. A rule holiday on which the shares traded as
usual is reported as a rule conflict (exchange_calendar_state.rule_open_days, and a warning in the log) instead.

Only days the rules call trading days are stored (source 'learned'); the window is decided again on every run, so a
bar that arrives late removes a closure. Dates closed in at least two of the last PATTERN_YEARS observed years (and
in two thirds of them) are projected for the days after the last observed session (source 'pattern'), e.g. the
first week of October in Shanghai; app.market_calendar uses a pattern only until the day is observed.

    python -m app.exchange_closures                 # every exchange with stored prices (the worker, after the prices)
    python -m app.exchange_closures --mic XKRX --days 400 --dry-run

The first run of an exchange looks back BACKFILL_DAYS (about three years), later runs LOOKBACK_DAYS.
"""
from __future__ import annotations

import argparse
import logging
import statistics
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from app import market_calendar as cal

log = logging.getLogger(__name__)

LOOKBACK_DAYS = 60
OFF_CALENDAR_DAYS = 400      # rule holidays this far back tell which shares do not follow the exchange's calendar
BACKFILL_DAYS = 1100
NEIGHBOUR_DAYS = 12          # a normal session at most this far before and after (Golden Week: 9 days with the weekends)
PATTERN_YEARS = 3
PATTERN_HORIZON_DAYS = 400
DEFAULT_SHARE = 0.9
DEFAULT_MIN_SYMBOLS = 5
LOCK_KEY = 7_206_512_017     # advisory lock: one run at a time


def _env_float(name: str, default: float) -> float:
    from app.prices import env  # environment, then the project's .env file
    try:
        return float(env(name) or default)
    except ValueError:
        return default


def share() -> float:
    """Share of the shares without a bar that makes a closure (EXCHANGE_CLOSURE_SHARE, default 0.9, i.e. more than 90 %)."""
    return min(0.99, max(0.5, _env_float("EXCHANGE_CLOSURE_SHARE", DEFAULT_SHARE)))


def min_symbols() -> int:
    """Shares an exchange needs on the neighbouring sessions before a day can be learned (EXCHANGE_CLOSURE_MIN_SYMBOLS)."""
    return max(1, int(_env_float("EXCHANGE_CLOSURE_MIN_SYMBOLS", DEFAULT_MIN_SYMBOLS)))


# ───────────────────────── pure logic ─────────────────────────

@dataclass
class Detection:
    closed: list[tuple[date, int, float]] = field(default_factory=list)   # (day, shares on the neighbouring sessions, share without a bar)
    observed_from: date | None = None    # first normal session in the window
    observed_until: date | None = None   # last normal session: every weekday up to it is decided
    level: float | None = None           # median of the bar counts (shares per session)
    rule_open_days: list[date] = field(default_factory=list)


def detect(counts: dict[date, int], first: date, last: date, *, is_weekday: Callable[[date], bool],
           rule_holiday: Callable[[date], bool] = lambda d: False, index_days: set[date] | None = None,
           min_share: float = DEFAULT_SHARE, min_n: int = DEFAULT_MIN_SYMBOLS, gap: int = NEIGHBOUR_DAYS) -> Detection:
    """Closures in [first, last] from the number of shares with a bar per day (counts). Pure.

    index_days: the days the main index has a level (None: no index data, the condition is left out)."""
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    days = [d for d in days if is_weekday(d)]
    nonzero = [counts[d] for d in days if counts.get(d)]
    out = Detection()
    if not nonzero:
        return out
    out.level = level = statistics.median(nonzero)
    normal = [d for d in days if counts.get(d, 0) >= max(min_n, 0.5 * level)]
    if not normal:
        return out
    out.observed_from, out.observed_until = normal[0], normal[-1]
    out.rule_open_days = [d for d in normal if rule_holiday(d)]
    normal_set = set(normal)
    prev, ahead = None, iter(normal)
    nxt = next(ahead, None)
    for d in days:
        while nxt is not None and nxt <= d:
            prev, nxt = nxt, next(ahead, None)
        if d in normal_set or prev is None or nxt is None or rule_holiday(d):
            continue
        if (d - prev).days > gap or (nxt - d).days > gap:
            continue
        ref = min(counts.get(prev, 0), counts.get(nxt, 0))
        if ref < min_n:
            continue
        missing = 1 - counts.get(d, 0) / ref
        if missing <= min_share or (index_days is not None and d in index_days):
            continue
        out.closed.append((d, ref, round(missing, 4)))
    return out


def patterns(learned: list[date], observed_from: date, observed_until: date, *, is_weekday: Callable[[date], bool],
             rule_holiday: Callable[[date], bool] = lambda d: False, years: int = PATTERN_YEARS,
             horizon: int = PATTERN_HORIZON_DAYS) -> list[tuple[date, int]]:
    """Coming days (after observed_until, up to horizon days) whose month and day were a learned closure in at least two
    of the last observed years (the last "years" calendar years) and in two thirds of them. Returns (day, years
    closed). Pure."""
    closed = set(learned)
    first_year = observed_until.year - years + 1
    hits: dict[tuple[int, int], int] = defaultdict(int)
    seen: dict[tuple[int, int], int] = defaultdict(int)
    for md in {(d.month, d.day) for d in closed}:
        for y in range(first_year, observed_until.year + 1):
            try:
                d = date(y, *md)
            except ValueError:
                continue
            if observed_from <= d <= observed_until and is_weekday(d):
                seen[md] += 1
                hits[md] += d in closed
    out = []
    end = observed_until + timedelta(days=horizon)
    for md, n in hits.items():
        if n < 2 or n * 3 < seen[md] * 2:
            continue
        for y in (observed_until.year, observed_until.year + 1):
            try:
                d = date(y, *md)
            except ValueError:
                continue
            if observed_until < d <= end and is_weekday(d) and not rule_holiday(d):
                out.append((d, n))
    return sorted(out)


# ───────────────────────── database ─────────────────────────

def _groups(conn) -> dict[str, list[str]]:
    """Calendar MIC -> the MICs of the price symbols that trade on it (aliases such as BATS -> XNYS)."""
    out: dict[str, list[str]] = defaultdict(list)
    for r in conn.execute("select distinct mic from price_symbols where mic is not null and mic <> ''").fetchall():
        out[cal.resolve(r["mic"]).mic].append(r["mic"])
    return dict(out)


def _counts(conn, mics: list[str], first: date, last: date, exclude: list[str] | None = None) -> dict[date, int]:
    rows = conn.execute(
        """select b.date, count(distinct b.company_id)::int as n
           from price_symbols ps join price_bars b on b.company_id = ps.company_id
           where ps.mic = any(%(mics)s) and b.date between %(first)s and %(last)s
             and not (b.company_id::text = any(%(ex)s))
           group by b.date""", {"mics": mics, "first": first, "last": last, "ex": exclude or []}).fetchall()
    return {r["date"]: r["n"] for r in rows}


def _holiday_bars(conn, mics: list[str], days: list[date]) -> dict[date, set[str]]:
    """The shares with a bar on each of the given days (the rule holidays of the exchange)."""
    if not days:
        return {}
    out: dict[date, set[str]] = defaultdict(set)
    for r in conn.execute(
            """select b.date, b.company_id::text as cid from price_symbols ps join price_bars b on b.company_id = ps.company_id
               where ps.mic = any(%s) and b.date = any(%s)""", (mics, days)).fetchall():
        out[r["date"]].add(r["cid"])
    return out


def off_calendar(holiday_bars: dict[date, set[str]], level: float, min_n: int = DEFAULT_MIN_SYMBOLS) -> tuple[list[str], list[date]]:
    """Shares that do not follow the exchange's calendar (bars on a rule holiday on which the exchange was closed) and
    the rule holidays on which the exchange traded as usual (at least half the usual number of shares, and at least
    min_n: a rule to check; one share priced elsewhere on an exchange with one share proves nothing). Pure."""
    conflicts = sorted(d for d, ids in holiday_bars.items() if len(ids) >= max(min_n, 0.5 * level))
    off = set().union(*(ids for d, ids in holiday_bars.items() if d not in conflicts)) if holiday_bars else set()
    return sorted(off), conflicts


def _index_days(conn, mic: str, first: date, last: date) -> set[date] | None:
    """Days the exchange's main index has a level (app.indices.main_index: the index listed on that exchange, e.g. the
    KOSDAQ for XKOS and the SENSEX for XBOM; else the first index of its country by sort order); None without data."""
    from app.indices import main_index
    country = cal.resolve(mic).country
    if not conn.execute("select to_regclass('index_levels') is not null as x").fetchone()["x"]:
        return None
    own = main_index(mic)
    code = conn.execute("select code from indices where code = %s", (own,)).fetchone() if own else None
    if not code and country:
        code = conn.execute("select code from indices where region = %s order by sort_order, code limit 1", (country,)).fetchone()
    if not code:
        return None
    rows = conn.execute("select distinct date from index_levels where index_code = %s and date between %s and %s",
                        (code["code"], first, last)).fetchall()
    return {r["date"] for r in rows} or None


def learn(conn, mic: str, raw_mics: list[str], today: date, *, days: int | None = None, dry_run: bool = False) -> dict:
    """Learn the closures of one exchange over its window and store them with the patterns. Returns a summary."""
    x = cal.resolve(mic)
    state = conn.execute("select observed_until from exchange_calendar_state where mic = %s", (x.mic,)).fetchone()
    span = days or (LOOKBACK_DAYS if state and state["observed_until"] else BACKFILL_DAYS)
    first, last = today - timedelta(days=span), today
    is_weekday = lambda d: not cal.is_weekend(x.mic, d)  # noqa: E731
    rule_holiday = lambda d: cal.rule_holiday(x.mic, d)  # noqa: E731
    all_counts = _counts(conn, raw_mics, first, last)
    nonzero = [n for d, n in all_counts.items() if is_weekday(d) and n]
    if not nonzero:
        return {"mic": x.mic, "window": [first.isoformat(), last.isoformat()], "symbols": 0, "closed": [], "observed_until": None}
    # who follows the calendar: judged on the rule holidays of the last OFF_CALENDAR_DAYS (a short window may have none)
    start = min(first, last - timedelta(days=OFF_CALENDAR_DAYS))
    holidays = [start + timedelta(days=i) for i in range((last - start).days + 1)]
    off, conflicts = off_calendar(_holiday_bars(conn, raw_mics, [d for d in holidays if rule_holiday(d)]), statistics.median(nonzero), min_symbols())
    counts = _counts(conn, raw_mics, first, last, off) if off else all_counts
    index_days = _index_days(conn, x.mic, first, last)
    res = detect(counts, first, last, is_weekday=is_weekday, rule_holiday=rule_holiday, index_days=index_days,
                 min_share=share(), min_n=min_symbols())
    summary = {"mic": x.mic, "window": [first.isoformat(), last.isoformat()], "symbols": round(res.level or 0),
               "off_calendar": len(off), "index": index_days is not None, "closed": [d.isoformat() for d, _, _ in res.closed],
               "observed_until": res.observed_until.isoformat() if res.observed_until else None,
               "rule_open_days": [d.isoformat() for d in conflicts]}
    if conflicts:
        log.warning("%s traded on rule holidays %s: check the rules in app.market_calendar", x.mic, summary["rule_open_days"])
    if res.observed_until is None or dry_run:
        return summary
    conn.execute("delete from exchange_closures where mic = %s and source = 'learned' and day between %s and %s",
                 (x.mic, res.observed_from, res.observed_until))
    with conn.cursor() as cur:
        cur.executemany("""insert into exchange_closures (mic, day, source, symbols, missing_share, index_checked)
                           values (%s, %s, 'learned', %s, %s, %s)
                           on conflict (mic, day) do update set source = 'learned', symbols = excluded.symbols,
                             missing_share = excluded.missing_share, index_checked = excluded.index_checked, detected_at = now()""",
                        [(x.mic, d, ref, miss, index_days is not None) for d, ref, miss in res.closed])
    st = conn.execute(
        """insert into exchange_calendar_state as s (mic, observed_from, observed_until, symbols, rule_open_days, updated_at)
           values (%s, %s, %s, %s, %s, now())
           on conflict (mic) do update set observed_from = least(s.observed_from, excluded.observed_from),
             observed_until = greatest(s.observed_until, excluded.observed_until), symbols = excluded.symbols,
             rule_open_days = excluded.rule_open_days, updated_at = now()
           returning observed_from, observed_until""",
        (x.mic, res.observed_from, res.observed_until, round(res.level or 0), conflicts)).fetchone()
    learned = [r["day"] for r in conn.execute("select day from exchange_closures where mic = %s and source = 'learned'", (x.mic,)).fetchall()]
    pat = patterns(learned, st["observed_from"], st["observed_until"], is_weekday=is_weekday, rule_holiday=rule_holiday)
    conn.execute("delete from exchange_closures where mic = %s and source = 'pattern'", (x.mic,))
    with conn.cursor() as cur:
        cur.executemany("""insert into exchange_closures (mic, day, source, symbols) values (%s, %s, 'pattern', %s)
                           on conflict (mic, day) do nothing""", [(x.mic, d, n) for d, n in pat])
    conn.execute("update exchange_calendar_state set learned = %s, patterns = %s where mic = %s", (len(learned), len(pat), x.mic))
    conn.commit()
    summary["patterns"] = [d.isoformat() for d, _ in pat]
    return summary


def run(conn, *, today: date | None = None, only: str | None = None, days: int | None = None, dry_run: bool = False) -> list[dict]:
    """Every exchange with stored prices (or only one); the calendar of this process is reloaded afterwards."""
    today = today or datetime.now(UTC).date()
    out = []
    for mic, raw in sorted(_groups(conn).items()):
        if only and mic != cal.resolve(only).mic:
            continue
        try:
            out.append(learn(conn, mic, raw, today, days=days, dry_run=dry_run))
        except Exception as e:  # noqa: BLE001 - one exchange must not stop the others
            conn.rollback()
            log.exception("exchange closures of %s failed", mic)
            out.append({"mic": mic, "error": type(e).__name__})
    if not dry_run:
        cal.load_learned(conn)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--mic", help="one exchange only")
    ap.add_argument("--days", type=int, help="window in days back from today (default: 60, 1100 on an exchange's first run)")
    ap.add_argument("--dry-run", action="store_true", help="report, store nothing")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    from app.db import connect
    with connect() as conn:
        if not conn.execute("select to_regclass('exchange_closures') is not null as x").fetchone()["x"]:
            print("exchange_closures missing: run the migrations first")
            return 0
        if not conn.execute("select pg_try_advisory_lock(%s) as ok", (LOCK_KEY,)).fetchone()["ok"]:
            print("another run is active; nothing to do")
            return 0
        conn.execute("set statement_timeout = '120s'")
        conn.commit()
        for r in run(conn, only=args.mic, days=args.days, dry_run=args.dry_run):
            print(r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
