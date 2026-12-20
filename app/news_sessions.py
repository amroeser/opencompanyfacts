"""Which trading day a news item can move: the session alignment of a headline.

A headline published before the close of a trading day at the company's home exchange can move that day's close; one
published after the close, on a weekend or on a holiday reaches the market on the next trading day. Times are compared
in the exchange's own time zone (zoneinfo), so summer time and the different closes of Frankfurt, London and New York
need no special cases.

One source for every calendar fact: app.market_calendar (trading days, rule and learned holidays, early closes such as
13:05 in Lisbon on 24 December, weekends such as Friday and Saturday at Tadawul, time zones). An exchange without rules
there gets its documented fallback (Monday to Friday, 09:00-17:30 local time of its country, learned closures).

The home exchange is where the price that moves is made: the price symbol's MIC, with the German regional floors
mapped to Xetra (market_calendar.PRICE_HOME: the Frankfurt floor trades until 22:00, but the reference price closes on
Xetra at 17:30, so a headline at 18:00 belongs to the next day), else the country's main exchange
(market_calendar.HOME_MIC), else Xetra. A holiday the calendar does not know is harmless for the price-move job: the
news of such a day is matched to the next bar that exists (app.price_moves compares effective days with the dates of
the stored bars).
"""
from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from app import market_calendar as cal

DEFAULT_MIC = "XETR"
easter = cal.easter_sunday   # kept for callers of the former own computus


def home_mic(mic: str | None, country: str | None = None) -> str:
    """The MIC to align with: where the symbol's price is made, else the country's main exchange, else Xetra."""
    m = (mic or "").strip().upper()
    if m and (cal.known(m) or m in cal.MIC_COUNTRY):
        m = cal.resolve(m).mic
        return cal.PRICE_HOME.get(m, m)
    return cal.HOME_MIC.get((country or "").upper(), DEFAULT_MIC)


def is_trading_day(mic: str, d: date) -> bool:
    return cal.is_trading_day(mic, d)


def next_trading_day(mic: str, d: date) -> date:
    return cal.next_trading_day(mic, d)


def close_time(mic: str, d: date):
    """Local closing time on a trading day (a shortened session's when there is one)."""
    return cal.close_time(mic, d)


def effective_trading_day(published_at: datetime, mic: str | None, country: str | None = None) -> date:
    """The first trading day whose close can reflect a headline published at published_at (aware; naive = UTC).

    Before the close of a trading day (overnight and pre-market included): that day. At or after the close, or on a
    closed day: the next trading day."""
    cal.ensure_learned()
    m = home_mic(mic, country)
    if published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=UTC)
    tz = ZoneInfo(cal.resolve(m, country).tz)
    d = published_at.astimezone(tz).date()
    if cal.is_trading_day(m, d) and published_at < datetime.combine(d, cal.close_time(m, d, country), tz):
        return d
    return cal.next_trading_day(m, d)
