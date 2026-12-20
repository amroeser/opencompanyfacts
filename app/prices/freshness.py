"""When is a stored close stale? The one rule for share prices: /v1/companies/{key}/market (stale flag and note),
/v1/prices/status, the coverage gate of market_metrics (app.prices.market_job) and the company freshness
(app.freshness.company_prices, /v1/companies/{key}/freshness, the "out of date" badge in the web app) all ask here.

A close is behind by the trading days of its home exchange (app.market_calendar) whose session has ended since it:
weekends and exchange holidays do not count. For a symbol without a known exchange a day counts when any of the
exchanges prices come from traded (PRICES_MICS). Stale when more than PRICES_STALE_TRADING_DAYS (default 2) sessions
are missing: one for a provider that publishes the close the next morning, one more as a margin.

An exchange whose rules do not know every holiday (lunar and announced ones: Korea, Hong Kong, China, India, ...;
market_calendar.Exchange.complete False, and every MIC without rules) gets at most one more session of tolerance for
the days its learned closures (app.exchange_closures) do not cover yet (market_calendar.holiday_tolerance): an
unknown holiday never makes a close stale on its own. A MIC without rules counts with the calendar's fallback
(Monday to Friday).
"""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from app import market_calendar as cal

DEFAULT_MAX_LAG = 2


def max_lag() -> int:
    from app.prices import env
    try:
        return max(0, int(env("PRICES_STALE_TRADING_DAYS", str(DEFAULT_MAX_LAG)) or DEFAULT_MAX_LAG))
    except ValueError:
        return DEFAULT_MAX_LAG


def mics_for(mic: str | None) -> list[str]:
    """The exchange whose calendar counts: the symbol's own (a MIC without rules with the fallback calendar), else every
    exchange prices come from."""
    cal.ensure_learned()
    if mic and mic.strip():
        return [cal.resolve(mic.strip()).mic]
    return [m for m in cal.price_mics() if cal.known(m)] or ["XETR"]


def tolerance(now: date | datetime | None = None, mic: str | None = None) -> int:
    """Sessions forgiven for holidays the calendar cannot know yet (0 or 1; 0 as soon as one exchange of the union
    has a complete calendar or learned closures up to the expected close)."""
    mics = mics_for(mic)
    upto = expected_close(now, mic)
    return min(cal.holiday_tolerance(m, upto) for m in mics)


def _moment(now: date | datetime | None) -> datetime:
    """A date is read as its midnight UTC: the sessions of that day have not ended yet."""
    if now is None:
        return datetime.now(UTC)
    if isinstance(now, datetime):
        return now if now.tzinfo else now.replace(tzinfo=UTC)
    return datetime(now.year, now.month, now.day, tzinfo=UTC)


def expected_close(now: date | datetime | None = None, mic: str | None = None) -> date:
    """The newest close there can be at that moment (the latest session that has ended)."""
    when = _moment(now)
    return max(cal.last_closed_session(m, when) for m in mics_for(mic))


def trading_days_behind(last: date, now: date | datetime | None = None, mic: str | None = None) -> int:
    """Sessions of the exchange that have ended after the close dated last. Pure."""
    return cal.sessions_behind(last, _moment(now), mics_for(mic))


def is_stale(last: date | None, today: date | datetime | None = None, lag: int | None = None, mic: str | None = None) -> bool:
    """True when more than lag (default PRICES_STALE_TRADING_DAYS, 2) sessions lie between the last close and now;
    no close at all is stale."""
    if last is None:
        return True
    return trading_days_behind(last, today, mic) > (max_lag() if lag is None else lag) + tolerance(today, mic)


def close_freshness(last: date, mic: str | None = None, now: date | datetime | None = None) -> dict:
    """The freshness of a company's newest close: sessions behind, the expected close, stale and a status
    (OK up to one session behind, AGING until stale, STALE, CRITICAL beyond twice the allowed lag)."""
    lag, limit, tol = trading_days_behind(last, now, mic), max_lag(), tolerance(now, mic)
    eff = max(0, lag - tol)   # an unknown holiday among the missing sessions is forgiven (at most one)
    stale = eff > limit
    status = "CRITICAL" if eff > 2 * max(limit, 1) else "STALE" if stale else "OK" if eff <= 1 else "AGING"
    return {"as_of": last.isoformat(), "mic": cal.resolve(mic).mic if mic and mic.strip() else None,
            "trading_days_behind": lag, "holiday_tolerance": tol, "status": status, "stale": stale, "max_trading_days": limit,
            "expected": expected_close(now, mic).isoformat()}


# an exchange without a calendar here: every session of a date has ended by 22:00 UTC of that date (the Americas close
# by 21:00 UTC, Asia-Pacific and the Middle East long before), so a bar is final once that hour has passed
UNKNOWN_CLOSE_UTC_HOUR = 22


def _has_calendar(mic: str | None) -> bool:
    """A MIC whose session end the calendar can tell: one with rules (aliases included) or one whose country it knows
    (the documented fallback, Monday to Friday until 17:30 local time; app.market_calendar.resolve). A MIC of no known
    country falls back to the 22:00 UTC rule."""
    return bool(mic and mic.strip() and (cal.known(mic) or cal.resolve(mic.strip()).country))


def final_through(mic: str | None, when: date | datetime | None = None) -> date:
    """The newest date whose daily bar is final at that moment: the latest closed session of the exchange
    (app.market_calendar), or for an exchange without a calendar the date whose 22:00 UTC has passed. A bar dated
    later was fetched during its session (an intraday price, not a close). Pure."""
    at = _moment(when)
    if _has_calendar(mic):
        return cal.last_closed_session(mic, at)
    return (at.astimezone(UTC) - timedelta(hours=UNKNOWN_CLOSE_UTC_HOUR)).date()


def provisional(day: date, mic: str | None, when: date | datetime | None = None) -> bool:
    """True for a bar of a session that had not ended at that moment: dated after final_through and not in the past at
    the exchange (a bar of a past holiday is not intraday). Pure."""
    at = _moment(when)
    if day <= final_through(mic, at):
        return False
    if _has_calendar(mic):
        from zoneinfo import ZoneInfo
        return day >= at.astimezone(ZoneInfo(cal.resolve(mic).tz)).date()
    return True


def new_session_since(last_run: datetime | None, now: datetime | None = None, mics: list[str] | tuple[str, ...] | None = None) -> bool:
    """True when an exchange we take prices from (PRICES_MICS) has closed a session after the last successful price
    run started: there is something new to load, whatever the weekday (a run missed on Friday is caught up on
    Saturday; nothing is fetched twice for the same close). No run yet: True. Pure apart from the setting."""
    if last_run is None:
        return True
    at, then = _moment(now), _moment(last_run)
    # share-price exchanges only: the 24/7 crypto calendar (XCRY) closes a day every midnight
    known = [m for m in (mics or cal.price_mics()) if cal.known(m) and not cal.continuous(m)]
    return any(cal.last_closed_session(m, at) > cal.last_closed_session(m, then) for m in known)
