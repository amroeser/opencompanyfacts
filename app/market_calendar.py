"""Exchange calendar: trading days and sessions per exchange (ISO 10383 MIC), computed from rules, no list to download.

    is_trading_day("XETR", date(2026, 12, 24))              -> False (Xetra closes on Christmas Eve)
    session("XNYS", datetime(2026, 11, 27, 18, tzinfo=UTC)) -> "post" (13:00 New York early close after Thanksgiving)
    previous_trading_day / next_trading_day / trading_days_between / last_closed_session / close_time
    should_fetch_prices(today)                              -> False when no exchange we take prices from traded that day

Rules are written here from each exchange's published holiday principles: fixed dates, dates relative to Easter
(Gregorian computus), n-th weekday rules, US "observed" shifts, UK, Australian, New Zealand and Canadian substitute
days, the Korean, Hong Kong, Singapore and South African substitute rules, the Japanese substitute and "citizens'
holiday" rules and the equinox formula; the Orthodox Easter (Julian computus) for Athens. Weekends are per exchange (Tadawul: Friday and Saturday; Tel Aviv: Friday
and Saturday until 2 January 2026, Saturday and Sunday from the change to a Monday-Friday week on 5 January 2026).
Local times go through zoneinfo (summer time included), never a fixed UTC offset. An early close that an exchange
group sets in one time zone (Euronext: 14:05 Paris time on 24 and 31 December) is converted to each market's own
time (13:05 in Lisbon and Dublin). One-off closures (a state funeral, a coronation) are the only dated entries
(SPECIAL_CLOSURES).

Holidays that follow the lunar or lunisolar calendar or are announced each year (Lunar New Year, Chuseok, Diwali,
Eid, Vesak, the Chinese Golden Weeks, Jewish holidays, Matariki, election days) are not kept as hand-made lists. The
job app.exchange_closures learns them from the stored prices: a weekday on which the exchange's main index and more
than 90 % of its shares have no bar although the neighbouring sessions have them is a closure (exchange_closures,
source 'learned'). Dates that were closed in most of the past years are projected forward (source 'pattern') for
the days not yet observed. This module reads both through set_learned / load_learned / refresh_learned (a process
without them runs on the rules alone). An exchange whose rules do not know every closure (Exchange.complete False)
gets one session of tolerance in staleness checks for the days its learned closures do not cover yet
(holiday_tolerance): an unknown holiday never raises a stale alarm on its own.

Vienna, Warsaw, Prague, Budapest and Athens have rules for their public holidays (complete False: Hungarian bridge
days and one-offs are learned). Unknown MIC: resolve() gives a documented fallback, Monday to Friday, regular session 09:00-17:30 in the local time of
the exchange's country (MIC_COUNTRY, else the country passed in, else UTC), no holidays from rules (learned
closures apply), complete False. exchange() and known() still answer for the exchanges with rules only.
Meant for the years 1990-2099; outside them the weekday rule still holds but one-off closures may be missing.
"""
from __future__ import annotations

import logging
import time as _time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

log = logging.getLogger(__name__)

MON, TUE, WED, THU, FRI, SAT, SUN = range(7)
GOOD_FRIDAY, EASTER_MONDAY, MAUNDY_THURSDAY, ASCENSION, WHIT_MONDAY = -2, 1, -3, 39, 50  # days from Easter Sunday
CARNIVAL_MONDAY, CARNIVAL_TUESDAY, CORPUS_CHRISTI = -48, -47, 60


# ───────────────────────── date helpers ─────────────────────────

@lru_cache(maxsize=512)
def easter_sunday(year: int) -> date:
    """Gregorian Easter Sunday (anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    wd = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * wd) // 451
    month, day = divmod(h + wd - 7 * m + 114, 31)
    return date(year, month, day + 1)


def nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """n-th weekday of a month (n=1 first, n=-1 last)."""
    if n > 0:
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))
    last = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7 + 7 * (-n - 1))


def weekday_on_or_after(d: date, weekday: int) -> date:
    return d + timedelta(days=(weekday - d.weekday()) % 7)


def us_observed(d: date) -> date:
    """US federal rule: Saturday -> the Friday before, Sunday -> the Monday after."""
    return d - timedelta(days=1) if d.weekday() == SAT else d + timedelta(days=1) if d.weekday() == SUN else d


def weekend(d: date) -> bool:
    """Saturday or Sunday (the weekend of most exchanges; is_weekend knows each exchange's own)."""
    return d.weekday() >= SAT


def _easter_days(year: int, *offsets: int) -> set[date]:
    e = easter_sunday(year)
    return {e + timedelta(days=o) for o in offsets}


def _fixed(year: int, *md: tuple[int, int]) -> set[date]:
    return {date(year, m, d) for m, d in md}


def _midsummer_eve(year: int) -> date:
    """Friday between 19 and 25 June (Sweden, Finland)."""
    return weekday_on_or_after(date(year, 6, 19), FRI)


def _substitute(days: Iterable[date], *, saturday: bool = True, taken: Iterable[date] = ()) -> set[date]:
    """Substitute days: a holiday on a Sunday (and with saturday=True on a Saturday) is made up on the next weekday
    that is not a holiday itself. Returns the holidays and their substitutes (Christmas on Saturday and Boxing Day on
    Sunday: Monday 27 and Tuesday 28)."""
    out = set(days) | set(taken)
    for d in sorted(set(days)):
        if d.weekday() == SUN or (saturday and d.weekday() == SAT):
            n = d + timedelta(days=1)
            while n.weekday() >= SAT or n in out:
                n += timedelta(days=1)
            out.add(n)
    return out - set(taken) | set(days)


# ───────────────────────── holiday rules per calendar ─────────────────────────
# Each returns (closed days, early closes {day: local closing time, or (time, zone) when the exchange group sets it
# in one zone for all its markets}) for one year.

def _germany(year: int):
    # Xetra and the Frankfurt floor: Whit Monday and 3 October are trading days; 24 and 31 December are not
    return _easter_days(year, GOOD_FRIDAY, EASTER_MONDAY) | _fixed(year, (1, 1), (5, 1), (12, 24), (12, 25), (12, 26), (12, 31)), {}


def _euronext(year: int):
    # one early close for every Euronext market at 14:05 Paris time (13:05 local time in Lisbon and Dublin)
    return (_easter_days(year, GOOD_FRIDAY, EASTER_MONDAY) | _fixed(year, (1, 1), (5, 1), (12, 25), (12, 26)),
            {date(year, 12, 24): (time(14, 5), "Europe/Paris"), date(year, 12, 31): (time(14, 5), "Europe/Paris")})


def _milan(year: int):
    # Borsa Italiana closes on 15 August (Ferragosto) and on 24 and 31 December (checked against the stored closes:
    # 2 of 37 Milan shares have a bar on those days in 2024 and 2025, all 37 on the days around them)
    return _easter_days(year, GOOD_FRIDAY, EASTER_MONDAY) | _fixed(year, (1, 1), (5, 1), (8, 15), (12, 24), (12, 25), (12, 26), (12, 31)), {}


def _madrid(year: int):
    # 24 and 31 December are short sessions until 14:00 (stored closes: every Madrid share has a bar on them)
    return (_easter_days(year, GOOD_FRIDAY, EASTER_MONDAY) | _fixed(year, (1, 1), (5, 1), (12, 25), (12, 26)),
            {date(year, 12, 24): time(14, 0), date(year, 12, 31): time(14, 0)})


def _swiss(year: int):
    return (_easter_days(year, GOOD_FRIDAY, EASTER_MONDAY, ASCENSION, WHIT_MONDAY)
            | _fixed(year, (1, 1), (1, 2), (5, 1), (8, 1), (12, 24), (12, 25), (12, 26), (12, 31))), {}

def orthodox_easter_sunday(year: int) -> date:
    """Orthodox Easter Sunday: the Julian computus, converted to the Gregorian calendar (13 days for 1900-2099)."""
    a, b, c = year % 4, year % 7, year % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    month, day = divmod(d + e + 114, 31)
    return date(year, month, day + 1) + timedelta(days=13)


def _vienna(year: int):
    # Wiener Börse: Good Friday, Easter Monday, Whit Monday and the Christmas days; Ascension and Corpus Christi trade
    return (_easter_days(year, GOOD_FRIDAY, EASTER_MONDAY, WHIT_MONDAY)
            | _fixed(year, (1, 1), (5, 1), (12, 24), (12, 25), (12, 26), (12, 31))), {}


def _warsaw(year: int):
    # GPW: the Polish public holidays on weekdays (Epiphany, Constitution Day, Corpus Christi, Assumption, All Saints,
    # Independence Day) plus Christmas Eve and New Year's Eve
    return (_easter_days(year, GOOD_FRIDAY, EASTER_MONDAY, CORPUS_CHRISTI)
            | _fixed(year, (1, 1), (1, 6), (5, 1), (5, 3), (8, 15), (11, 1), (11, 11), (12, 24), (12, 25), (12, 26), (12, 31))), {}


def _prague(year: int):
    # Prague Stock Exchange: the Czech public holidays on weekdays (no substitute days)
    return (_easter_days(year, GOOD_FRIDAY, EASTER_MONDAY)
            | _fixed(year, (1, 1), (5, 1), (5, 8), (7, 5), (7, 6), (9, 28), (10, 28), (11, 17), (12, 24), (12, 25), (12, 26))), {}


def _budapest(year: int):
    # Budapest Stock Exchange: the Hungarian public holidays on weekdays. The bridge days Hungary announces each year
    # (a weekday off, a Saturday worked instead) are not rules: they are learned (Exchange.complete False).
    return (_easter_days(year, GOOD_FRIDAY, EASTER_MONDAY, WHIT_MONDAY)
            | _fixed(year, (1, 1), (3, 15), (5, 1), (8, 20), (10, 23), (11, 1), (12, 24), (12, 25), (12, 26))), {}


def _athens(year: int):
    # Athens Exchange: Clean Monday, Good Friday, Easter Monday and Whit Monday follow the Orthodox Easter
    e = orthodox_easter_sunday(year)
    return ({e + timedelta(days=o) for o in (CARNIVAL_MONDAY, GOOD_FRIDAY, EASTER_MONDAY, WHIT_MONDAY)}
            | _fixed(year, (1, 1), (1, 6), (3, 25), (5, 1), (8, 15), (10, 28), (12, 24), (12, 25), (12, 26), (12, 31))), {}


def _london(year: int):
    closed = _easter_days(year, GOOD_FRIDAY, EASTER_MONDAY)
    ny = date(year, 1, 1)
    closed.add(ny if not weekend(ny) else ny + timedelta(days=7 - ny.weekday()))   # on a weekend: the next Monday
    if year != 2020:                                                                # 2020: moved to 8 May (one-off)
        closed.add(nth_weekday(year, 5, MON, 1))                                    # early May bank holiday
    closed.add({2012: date(2012, 6, 4), 2022: date(2022, 6, 2)}.get(year) or nth_weekday(year, 5, MON, -1))  # spring bank holiday
    closed.add(nth_weekday(year, 8, MON, -1))                                       # summer bank holiday
    closed |= _substitute(_fixed(year, (12, 25), (12, 26)))                         # Christmas, Boxing Day, substitutes
    early = {}
    for d in _fixed(year, (12, 24), (12, 31)):   # half days; on a weekend the Friday before is the short session
        early[d - timedelta(days=max(0, d.weekday() - FRI))] = time(12, 30)
    return closed, early


def _us(year: int):
    thanksgiving = nth_weekday(year, 11, THU, 4)
    closed = {
        nth_weekday(year, 1, MON, 3),                 # Martin Luther King Jr. Day
        nth_weekday(year, 2, MON, 3),                 # Washington's Birthday
        easter_sunday(year) + timedelta(days=GOOD_FRIDAY),
        nth_weekday(year, 5, MON, -1),                # Memorial Day
        us_observed(date(year, 7, 4)),                # Independence Day
        nth_weekday(year, 9, MON, 1),                 # Labor Day
        thanksgiving,
        us_observed(date(year, 12, 25)),
    }
    if date(year, 1, 1).weekday() != SAT:            # New Year on a Saturday is not made up on the Friday before
        closed.add(us_observed(date(year, 1, 1)))
    if year >= 2022:
        closed.add(us_observed(date(year, 6, 19)))   # Juneteenth
    early = {thanksgiving + timedelta(days=1): time(13, 0)}
    for d in (date(year, 7, 3), date(year, 12, 24)):  # the day before Independence Day and Christmas Eve, when they trade
        if d not in closed:
            early[d] = time(13, 0)
    return closed, early


def japan_holidays(year: int) -> set[date]:
    """Japanese national holidays (Act on National Holidays as in force since 2020), substitutes included."""
    y = year - 1980
    vernal = date(year, 3, int(20.8431 + 0.242194 * y - y // 4))
    autumnal = date(year, 9, int(23.2488 + 0.242194 * y - y // 4))
    base = {date(year, 1, 1), nth_weekday(year, 1, MON, 2), date(year, 2, 11), vernal, date(year, 4, 29),
            date(year, 5, 3), date(year, 5, 4), date(year, 5, 5), nth_weekday(year, 9, MON, 3), autumnal,
            date(year, 11, 3), date(year, 11, 23)}
    if year >= 2020:
        base.add(date(year, 2, 23))                   # Emperor's Birthday
    moved = {2020: (date(2020, 7, 23), date(2020, 7, 24), date(2020, 8, 10)),   # Olympic years: holidays moved by law
             2021: (date(2021, 7, 22), date(2021, 7, 23), date(2021, 8, 9))}
    base |= set(moved.get(year) or (nth_weekday(year, 7, MON, 3), date(year, 8, 11), nth_weekday(year, 10, MON, 2)))
    out = set(base)
    for d in sorted(base):                            # citizens' holiday: a weekday between two holidays
        mid = d + timedelta(days=1)
        if d + timedelta(days=2) in base and mid not in base and mid.weekday() != SUN:
            out.add(mid)
    for d in sorted(base):                            # substitute: a holiday on Sunday moves to the next free day
        if d.weekday() == SUN:
            n = d + timedelta(days=1)
            while n in out:
                n += timedelta(days=1)
            out.add(n)
    return out


def _tokyo(year: int):
    return japan_holidays(year) | _fixed(year, (1, 2), (1, 3), (12, 31)), {}


def _stockholm(year: int):
    e = easter_sunday(year)
    closed = _easter_days(year, GOOD_FRIDAY, EASTER_MONDAY, ASCENSION) | {_midsummer_eve(year)} | _fixed(
        year, (1, 1), (1, 6), (5, 1), (6, 6), (12, 24), (12, 25), (12, 26), (12, 31))
    # half days until 13:00: the eves of Epiphany, Good Friday (Maundy Thursday), 1 May (Walpurgis), Ascension and
    # All Saints' Day (All Saints' Day is the Saturday between 31 October and 6 November, its eve the Friday before)
    all_saints_eve = weekday_on_or_after(date(year, 10, 31), SAT) - timedelta(days=1)
    early = {date(year, 1, 5): time(13), e + timedelta(days=MAUNDY_THURSDAY): time(13), date(year, 4, 30): time(13),
             e + timedelta(days=ASCENSION - 1): time(13), all_saints_eve: time(13)}
    return closed, early


def _helsinki(year: int):
    return (_easter_days(year, GOOD_FRIDAY, EASTER_MONDAY, ASCENSION) | {_midsummer_eve(year)}
            | _fixed(year, (1, 1), (1, 6), (5, 1), (12, 6), (12, 24), (12, 25), (12, 26), (12, 31))), {}


def _copenhagen(year: int):
    offs = [MAUNDY_THURSDAY, GOOD_FRIDAY, EASTER_MONDAY, ASCENSION, ASCENSION + 1, WHIT_MONDAY]
    if year < 2024:
        offs.append(26)                               # Great Prayer Day, no longer a holiday from 2024
    return _easter_days(year, *offs) | _fixed(year, (1, 1), (6, 5), (12, 24), (12, 25), (12, 26), (12, 31)), {}


def _oslo(year: int):
    return (_easter_days(year, MAUNDY_THURSDAY, GOOD_FRIDAY, EASTER_MONDAY, ASCENSION, WHIT_MONDAY)
            | _fixed(year, (1, 1), (5, 1), (5, 17), (12, 24), (12, 25), (12, 26), (12, 31))), {}


def _iceland(year: int):
    first_day_of_summer = weekday_on_or_after(date(year, 4, 19), THU)
    return (_easter_days(year, MAUNDY_THURSDAY, GOOD_FRIDAY, EASTER_MONDAY, ASCENSION, WHIT_MONDAY)
            | {first_day_of_summer, nth_weekday(year, 8, MON, 1)}                    # Commerce Day: first Monday of August
            | _fixed(year, (1, 1), (5, 1), (6, 17), (12, 24), (12, 25), (12, 26), (12, 31))), {}


def _baltic(year: int) -> set[date]:
    """The days all three Nasdaq Baltic markets close."""
    return _easter_days(year, GOOD_FRIDAY, EASTER_MONDAY, ASCENSION) | _fixed(year, (1, 1), (5, 1), (6, 24), (12, 24), (12, 25), (12, 26), (12, 31))


def _tallinn(year: int):
    return _baltic(year) | _fixed(year, (2, 24), (6, 23), (8, 20)), {}


def _riga(year: int):
    # 4 May and 18 November on a weekend: the next Monday (Latvian law); bridge days are announced (learned closures)
    return _baltic(year) | _fixed(year, (6, 23)) | _substitute(_fixed(year, (5, 4), (11, 18))), {}


def _vilnius(year: int):
    return _baltic(year) | _fixed(year, (2, 16), (3, 11), (7, 6), (8, 15), (11, 1), (11, 2)), {}


# ── Americas ──

def _canada(year: int):
    closed = _substitute(_fixed(year, (1, 1), (7, 1), (12, 25), (12, 26)))
    closed |= {nth_weekday(year, 2, MON, 3),                          # Family Day
               easter_sunday(year) + timedelta(days=GOOD_FRIDAY),
               weekday_on_or_after(date(year, 5, 18), MON),             # Victoria Day: the Monday before 25 May
               nth_weekday(year, 8, MON, 1),                            # Civic Holiday
               nth_weekday(year, 9, MON, 1),                            # Labour Day
               nth_weekday(year, 10, MON, 2)}                           # Thanksgiving
    return closed, {date(year, 12, 24): time(13, 0)}


def _brazil(year: int):
    closed = _easter_days(year, CARNIVAL_MONDAY, CARNIVAL_TUESDAY, GOOD_FRIDAY, CORPUS_CHRISTI) | _fixed(
        year, (1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (12, 24), (12, 25), (12, 31))
    if year >= 2024:
        closed.add(date(year, 11, 20))                                  # Black Consciousness Day, national from 2024
    return closed, {}


def _mexico(year: int):
    closed = _easter_days(year, MAUNDY_THURSDAY, GOOD_FRIDAY) | _fixed(year, (1, 1), (5, 1), (9, 16), (11, 2), (12, 12), (12, 25))
    closed |= {nth_weekday(year, 2, MON, 1), nth_weekday(year, 3, MON, 3), nth_weekday(year, 11, MON, 3)}
    if year >= 2024 and (year - 2024) % 6 == 0:
        closed.add(date(year, 10, 1))                                   # inauguration of the president, every six years
    return closed, {}


# ── Asia-Pacific ──

def _korea(year: int):
    # KRX: national holidays, 1 May and the year-end closure on 31 December. Seollal, Buddha's Birthday, Chuseok and
    # election days are learned. Substitute days (weekend -> next free weekday): Children's Day from 2014, the national
    # days from 2021, Christmas from 2023.
    base = _fixed(year, (1, 1), (3, 1), (5, 1), (5, 5), (6, 6), (8, 15), (10, 3), (10, 9), (12, 25), (12, 31))
    subst = set()
    if year >= 2014:
        subst |= _fixed(year, (5, 5))
    if year >= 2021:
        subst |= _fixed(year, (3, 1), (8, 15), (10, 3), (10, 9))
    if year >= 2023:
        subst |= _fixed(year, (12, 25))
    return base | _substitute(subst, taken=base), {}


def _hong_kong(year: int):
    # HKEX: a holiday on a Sunday is made up on the next weekday, one on a Saturday is not. Half days (morning session
    # only, closing at 12:00) on Christmas Eve and New Year's Eve. Lunar New Year, Ching Ming, Buddha's Birthday,
    # Tuen Ng, the day after Mid-Autumn and Chung Yeung are learned.
    base = _easter_days(year, GOOD_FRIDAY, EASTER_MONDAY) | _fixed(year, (1, 1), (5, 1), (7, 1), (10, 1), (12, 25), (12, 26))
    return _substitute(base, saturday=False), {date(year, 12, 24): time(12, 0), date(year, 12, 31): time(12, 0)}


def _china(year: int):
    # Shanghai and Shenzhen: the statutory days fixed by date; the rest of the Spring Festival, Qingming, Labour Day,
    # Dragon Boat, Mid-Autumn and National Day holiday weeks are set by the State Council each year (learned, pattern)
    closed = _fixed(year, (1, 1), (5, 1), (10, 1), (10, 2), (10, 3))
    if year >= 2025:
        closed.add(date(year, 5, 2))
    return closed, {}


def _india(year: int):
    # NSE and BSE: the fixed national and exchange holidays, Good Friday; Holi, Diwali, Eid and the other festivals
    # by the lunar calendars are learned. No substitute days.
    return _easter_days(year, GOOD_FRIDAY) | _fixed(year, (1, 26), (4, 14), (5, 1), (8, 15), (10, 2), (12, 25)), {}


def _taiwan(year: int):
    # TWSE: fixed national days, on a Saturday the Friday before, on a Sunday the Monday after; Lunar New Year,
    # Tomb Sweeping, Dragon Boat and Mid-Autumn are learned
    return {us_observed(d) for d in _fixed(year, (1, 1), (2, 28), (5, 1), (10, 10))}, {}


def _australia(year: int):
    closed = _substitute(_fixed(year, (1, 1), (1, 26), (12, 25), (12, 26))) | _fixed(year, (4, 25))   # ANZAC Day: no substitute
    closed |= _easter_days(year, GOOD_FRIDAY, EASTER_MONDAY) | {nth_weekday(year, 6, MON, 2)}       # King's Birthday
    return closed, {date(year, 12, 24): time(14, 10), date(year, 12, 31): time(14, 10)}


def _new_zealand(year: int):
    # NZX: Mondayised New Year, Waitangi, ANZAC, Christmas and Boxing Day; Matariki (set by law per year) is learned
    closed = _substitute(_fixed(year, (1, 1), (1, 2), (12, 25), (12, 26)))
    closed |= _substitute(_fixed(year, (2, 6), (4, 25))) if year >= 2014 else _fixed(year, (2, 6), (4, 25))
    closed |= _easter_days(year, GOOD_FRIDAY, EASTER_MONDAY) | {nth_weekday(year, 6, MON, 1), nth_weekday(year, 10, MON, 4)}
    return closed, {}


def _singapore(year: int):
    # SGX: a holiday on a Sunday is made up on Monday; half days until 12:00 on Christmas Eve and New Year's Eve
    # (also on the eve of Lunar New Year, learned as part of that holiday); Lunar New Year, Hari Raya, Vesak and
    # Deepavali are learned
    closed = _substitute(_easter_days(year, GOOD_FRIDAY) | _fixed(year, (1, 1), (5, 1), (8, 9), (12, 25)), saturday=False)
    return closed, {date(year, 12, 24): time(12, 0), date(year, 12, 31): time(12, 0)}


def _indonesia(year: int):
    # IDX: fixed national days, Good Friday, Ascension, the exchange holiday on 31 December; the Islamic, Chinese,
    # Hindu and Buddhist holidays and the collective leave days (cuti bersama) are learned
    return _easter_days(year, GOOD_FRIDAY, ASCENSION) | _fixed(year, (1, 1), (5, 1), (6, 1), (8, 17), (12, 25), (12, 31)), {}


# ── Middle East and Africa ──

def _saudi(year: int):
    # Tadawul (weekend Friday and Saturday): Founding Day (from 2022) and National Day; on a Friday the Thursday before,
    # on a Saturday the Sunday after. Eid al-Fitr and Eid al-Adha are learned.
    days = [date(year, 9, 23)] + ([date(year, 2, 22)] if year >= 2022 else [])
    shift = {FRI: -1, SAT: 1}
    return {d + timedelta(days=shift.get(d.weekday(), 0)) for d in days}, {}


def _tel_aviv(year: int):
    # TASE: the Jewish holidays and their eves follow the Hebrew calendar (learned). From 5 January 2026 the week runs
    # Monday to Friday with a short Friday session until 13:50.
    early = {}
    d = max(date(year, 1, 1), date(2026, 1, 5))
    d = weekday_on_or_after(d, FRI)
    while d.year == year:
        early[d] = time(13, 50)
        d += timedelta(days=7)
    return set(), early


def _south_africa(year: int):
    # JSE: public holidays; one on a Sunday is made up on the Monday (Public Holidays Act); election days are learned
    days = _fixed(year, (1, 1), (3, 21), (4, 27), (5, 1), (6, 16), (8, 9), (9, 24), (12, 16), (12, 25), (12, 26))
    return _substitute(days, saturday=False) | _easter_days(year, GOOD_FRIDAY, EASTER_MONDAY), {}


def _istanbul(year: int):
    # Borsa Istanbul: national days; the eve of Republic Day (28 October) is a half day until 13:00. Ramadan and
    # Sacrifice Feast (and their half-day eves) follow the Hijri calendar and are learned.
    return (_fixed(year, (1, 1), (4, 23), (5, 1), (5, 19), (7, 15), (8, 30), (10, 29)),
            {date(year, 10, 28): time(13, 0)})


def _weekdays(year: int):
    """Fallback for an exchange without rules: no holidays known (learned closures still apply)."""
    return set(), {}


# one-off closures announced by the exchanges (national days of mourning, state funerals, coronations, storms)
SPECIAL_CLOSURES: dict[str, frozenset[date]] = {
    "us": frozenset({date(2012, 10, 29), date(2012, 10, 30), date(2018, 12, 5), date(2025, 1, 9)}),
    "london": frozenset({date(2011, 4, 29), date(2012, 6, 5), date(2020, 5, 8), date(2022, 6, 3), date(2022, 9, 19), date(2023, 5, 8)}),
    "tokyo": frozenset({date(2019, 4, 30), date(2019, 5, 1), date(2019, 5, 2), date(2019, 10, 22)}),
}

CONTINUOUS = "continuous"   # crypto venues: every day, every hour (XCRY); no weekends, holidays or closing time


def _continuous(year: int):
    return set(), {}


_RULES = {CONTINUOUS: _continuous, "germany": _germany, "euronext": _euronext, "milan": _milan, "madrid": _madrid, "swiss": _swiss, "london": _london,
          "us": _us, "tokyo": _tokyo, "stockholm": _stockholm, "helsinki": _helsinki, "copenhagen": _copenhagen, "oslo": _oslo,
          "iceland": _iceland, "tallinn": _tallinn, "riga": _riga, "vilnius": _vilnius, "canada": _canada, "brazil": _brazil,
          "mexico": _mexico, "korea": _korea, "hong_kong": _hong_kong, "china": _china, "india": _india, "taiwan": _taiwan,
          "australia": _australia, "new_zealand": _new_zealand, "singapore": _singapore, "indonesia": _indonesia,
          "saudi": _saudi, "tel_aviv": _tel_aviv, "south_africa": _south_africa, "istanbul": _istanbul, "vienna": _vienna,
          "warsaw": _warsaw, "prague": _prague, "budapest": _budapest, "athens": _athens, "weekdays": _weekdays}

WEEKEND = (SAT, SUN)


@dataclass(frozen=True)
class Exchange:
    mic: str
    name: str
    tz: str
    regular: tuple[time, time]
    pre: tuple[time, time] | None = None
    post: tuple[time, time] | None = None
    lunch: tuple[time, time] | None = None    # Tokyo, Hong Kong, China, Singapore, Jakarta: no trading over midday ("closed")
    rules: str = "germany"
    country: str = ""
    weekend: tuple[int, ...] = WEEKEND
    weekend_before: tuple[date, tuple[int, ...]] | None = None   # a different weekend that applied before that date
    complete: bool = True                     # False: lunar or announced holidays exist that the rules do not know


def _x(mic, name, tz, regular, rules, country, pre=None, post=None, lunch=None, **kw) -> Exchange:
    t = lambda p: (time(*p[0]), time(*p[1])) if p else None  # noqa: E731
    return Exchange(mic, name, tz, t(regular), t(pre), t(post), t(lunch), rules, country, **kw)


EXCHANGES: dict[str, Exchange] = {x.mic: x for x in (
    _x("XETR", "Xetra", "Europe/Berlin", ((9,), (17, 30)), "germany", "DE", pre=((8,), (9,)), post=((17, 30), (20,))),
    _x("XFRA", "Börse Frankfurt", "Europe/Berlin", ((8,), (22,)), "germany", "DE"),
    _x("XNYS", "New York Stock Exchange", "America/New_York", ((9, 30), (16,)), "us", "US", pre=((4,), (9, 30)), post=((16,), (20,))),
    _x("XNAS", "Nasdaq", "America/New_York", ((9, 30), (16,)), "us", "US", pre=((4,), (9, 30)), post=((16,), (20,))),
    _x("XLON", "London Stock Exchange", "Europe/London", ((8,), (16, 30)), "london", "GB", pre=((7, 50), (8,)), post=((16, 30), (16, 40))),
    _x("XPAR", "Euronext Paris", "Europe/Paris", ((9,), (17, 30)), "euronext", "FR", pre=((7, 15), (9,)), post=((17, 30), (17, 40))),
    _x("XAMS", "Euronext Amsterdam", "Europe/Amsterdam", ((9,), (17, 30)), "euronext", "NL", pre=((7, 15), (9,)), post=((17, 30), (17, 40))),
    _x("XBRU", "Euronext Brussels", "Europe/Brussels", ((9,), (17, 30)), "euronext", "BE", pre=((7, 15), (9,)), post=((17, 30), (17, 40))),
    _x("XLIS", "Euronext Lisbon", "Europe/Lisbon", ((8,), (16, 30)), "euronext", "PT", pre=((6, 15), (8,)), post=((16, 30), (16, 40))),
    _x("XDUB", "Euronext Dublin", "Europe/Dublin", ((8,), (16, 30)), "euronext", "IE", pre=((7, 15), (8,)), post=((16, 30), (16, 40))),
    _x("XMIL", "Euronext Milan", "Europe/Rome", ((9,), (17, 30)), "milan", "IT", pre=((8,), (9,)), post=((17, 30), (17, 42))),
    _x("XMAD", "Bolsa de Madrid", "Europe/Madrid", ((9,), (17, 30)), "madrid", "ES", pre=((8, 30), (9,)), post=((17, 30), (17, 35))),
    _x("XSWX", "SIX Swiss Exchange", "Europe/Zurich", ((9,), (17, 30)), "swiss", "CH", pre=((6,), (9,)), post=((17, 30), (17, 40))),
    # Central and South-East Europe: rules for the public holidays; complete False, so a closure the rules miss (a
    # Hungarian bridge day, a one-off) is learned and forgiven once in staleness checks
    _x("XWBO", "Wiener Börse", "Europe/Vienna", ((9,), (17, 30)), "vienna", "AT", complete=False),
    _x("XWAR", "Warsaw Stock Exchange", "Europe/Warsaw", ((9,), (17,)), "warsaw", "PL", complete=False),
    _x("XPRA", "Prague Stock Exchange", "Europe/Prague", ((9,), (16, 20)), "prague", "CZ", complete=False),
    _x("XBUD", "Budapest Stock Exchange", "Europe/Budapest", ((9,), (17,)), "budapest", "HU", complete=False),
    _x("XATH", "Athens Exchange", "Europe/Athens", ((10,), (17, 20)), "athens", "GR", complete=False),
    _x("XSTO", "Nasdaq Stockholm", "Europe/Stockholm", ((9,), (17, 30)), "stockholm", "SE", pre=((8, 45), (9,)), post=((17, 30), (17, 35))),
    _x("XHEL", "Nasdaq Helsinki", "Europe/Helsinki", ((10,), (18, 30)), "helsinki", "FI", pre=((9, 45), (10,)), post=((18, 30), (18, 35))),
    _x("XCSE", "Nasdaq Copenhagen", "Europe/Copenhagen", ((9,), (17,)), "copenhagen", "DK", pre=((8, 45), (9,)), post=((17,), (17, 5))),
    _x("XOSL", "Oslo Børs", "Europe/Oslo", ((9,), (16, 20)), "oslo", "NO", pre=((8, 15), (9,)), post=((16, 20), (16, 25))),
    _x("XICE", "Nasdaq Iceland", "Atlantic/Reykjavik", ((9, 30), (15, 30)), "iceland", "IS"),
    _x("XTAL", "Nasdaq Tallinn", "Europe/Tallinn", ((10,), (16,)), "tallinn", "EE"),
    _x("XRIS", "Nasdaq Riga", "Europe/Riga", ((10,), (16,)), "riga", "LV", complete=False),
    _x("XLIT", "Nasdaq Vilnius", "Europe/Vilnius", ((10,), (16,)), "vilnius", "LT"),
    _x("XIST", "Borsa Istanbul", "Europe/Istanbul", ((10,), (18,)), "istanbul", "TR", complete=False),
    _x("XTKS", "Tokyo Stock Exchange", "Asia/Tokyo", ((9,), (15, 30)), "tokyo", "JP", lunch=((11, 30), (12, 30))),
    _x("XKRX", "Korea Exchange (KOSPI)", "Asia/Seoul", ((9,), (15, 30)), "korea", "KR", complete=False),
    _x("XKOS", "Korea Exchange (KOSDAQ)", "Asia/Seoul", ((9,), (15, 30)), "korea", "KR", complete=False),
    _x("XHKG", "Hong Kong Exchanges", "Asia/Hong_Kong", ((9, 30), (16,)), "hong_kong", "HK", lunch=((12,), (13,)), complete=False),
    _x("XSHG", "Shanghai Stock Exchange", "Asia/Shanghai", ((9, 30), (15,)), "china", "CN", lunch=((11, 30), (13,)), complete=False),
    _x("XSHE", "Shenzhen Stock Exchange", "Asia/Shanghai", ((9, 30), (15,)), "china", "CN", lunch=((11, 30), (13,)), complete=False),
    _x("XNSE", "National Stock Exchange of India", "Asia/Kolkata", ((9, 15), (15, 30)), "india", "IN", complete=False),
    _x("XBOM", "BSE (Bombay Stock Exchange)", "Asia/Kolkata", ((9, 15), (15, 30)), "india", "IN", complete=False),
    _x("XTAI", "Taiwan Stock Exchange", "Asia/Taipei", ((9,), (13, 30)), "taiwan", "TW", complete=False),
    _x("XASX", "Australian Securities Exchange", "Australia/Sydney", ((10,), (16,)), "australia", "AU"),
    _x("XNZE", "NZX", "Pacific/Auckland", ((10,), (16, 45)), "new_zealand", "NZ", complete=False),
    _x("XSES", "Singapore Exchange", "Asia/Singapore", ((9,), (17,)), "singapore", "SG", lunch=((12,), (13,)), complete=False),
    _x("XIDX", "Indonesia Stock Exchange", "Asia/Jakarta", ((9,), (16,)), "indonesia", "ID", lunch=((12,), (13, 30)), complete=False),
    _x("XTSE", "Toronto Stock Exchange", "America/Toronto", ((9, 30), (16,)), "canada", "CA"),
    _x("XTSX", "TSX Venture Exchange", "America/Toronto", ((9, 30), (16,)), "canada", "CA"),
    _x("BVMF", "B3 (Brasil Bolsa Balcão)", "America/Sao_Paulo", ((10,), (17,)), "brazil", "BR"),
    _x("XMEX", "Bolsa Mexicana de Valores", "America/Mexico_City", ((8, 30), (15,)), "mexico", "MX"),
    _x("XSAU", "Saudi Exchange (Tadawul)", "Asia/Riyadh", ((10,), (15,)), "saudi", "SA", weekend=(FRI, SAT),
       weekend_before=(date(2013, 6, 29), (THU, FRI)), complete=False),
    _x("XTAE", "Tel Aviv Stock Exchange", "Asia/Jerusalem", ((10,), (17, 35)), "tel_aviv", "IL", weekend=(SAT, SUN),
       weekend_before=(date(2026, 1, 5), (FRI, SAT)), complete=False),
    _x("XJSE", "Johannesburg Stock Exchange", "Africa/Johannesburg", ((9,), (17,)), "south_africa", "ZA"),
    # not an exchange: the 24/7 market of crypto assets (app/crypto). Its daily close is the price at 00:00 UTC; no
    # weekend, no holidays, never learned closures, never a share-price day (price_mics, should_fetch_prices)
    Exchange("XCRY", "Crypto assets (24/7)", "UTC", (time(0), time.max), rules=CONTINUOUS, weekend=()),
)}
# other venues trade on the calendar of the main exchange
# other MICs of an exchange with rules here: the US venues, the German regional exchanges (their price is made on
# Xetra's calendar), the Canadian alternative venues, SIX's blue-chip segment, the Japan Exchange group code, the Taipei
# Exchange (TPEx, Taiwan's holidays) and the Athens Exchange's operating code
ALIASES = {"ARCX": "XNYS", "XASE": "XNYS", "BATS": "XNYS", "XSTU": "XETR", "XMUN": "XETR", "XDUS": "XETR",
           "XHAM": "XETR", "XBER": "XETR", "XNEO": "XTSE", "XCNQ": "XTSE", "XVTX": "XSWX", "XJPX": "XTKS",
           "ROCO": "XTAI", "ATHX": "XATH"}
NORDICS = ("XSTO", "XHEL", "XCSE", "XOSL")

# the country of MICs without rules here (their fallback session runs in that country's time)
MIC_COUNTRY = {"XWBO": "AT", "XWAR": "PL", "XATH": "GR", "XPRA": "CZ", "XBUD": "HU", "XLUX": "LU", "XBUC": "RO",
               "XBUL": "BG", "XLJU": "SI", "XZAG": "HR", "XBEL": "RS", "XCYS": "CY", "XMAL": "MT", "XKLS": "MY",
               "XBKK": "TH", "XPHS": "PH", "XSTC": "VN", "XHNX": "VN", "XKAR": "PK", "XDFM": "AE", "XADS": "AE",
               "DSMD": "QA", "XKUW": "KW", "XCAI": "EG", "XCAS": "MA", "XNSA": "NG", "XNAI": "KE", "XBUE": "AR",
               "XSGO": "CL", "XBOG": "CO", "XLIM": "PE", "XCOL": "LK", "XDHA": "BD"}
# the time zone of a country's main exchange (for the fallback session)
COUNTRY_TZ = {"DE": "Europe/Berlin", "AT": "Europe/Vienna", "CH": "Europe/Zurich", "FR": "Europe/Paris", "NL": "Europe/Amsterdam",
              "BE": "Europe/Brussels", "LU": "Europe/Luxembourg", "IT": "Europe/Rome", "ES": "Europe/Madrid", "PT": "Europe/Lisbon",
              "IE": "Europe/Dublin", "GB": "Europe/London", "SE": "Europe/Stockholm", "FI": "Europe/Helsinki",
              "DK": "Europe/Copenhagen", "NO": "Europe/Oslo", "IS": "Atlantic/Reykjavik", "EE": "Europe/Tallinn",
              "LV": "Europe/Riga", "LT": "Europe/Vilnius", "PL": "Europe/Warsaw", "CZ": "Europe/Prague", "HU": "Europe/Budapest",
              "GR": "Europe/Athens", "RO": "Europe/Bucharest", "BG": "Europe/Sofia", "SI": "Europe/Ljubljana",
              "HR": "Europe/Zagreb", "RS": "Europe/Belgrade", "CY": "Asia/Nicosia", "MT": "Europe/Malta", "TR": "Europe/Istanbul",
              "US": "America/New_York", "CA": "America/Toronto", "MX": "America/Mexico_City", "BR": "America/Sao_Paulo",
              "AR": "America/Argentina/Buenos_Aires", "CL": "America/Santiago", "CO": "America/Bogota", "PE": "America/Lima",
              "JP": "Asia/Tokyo", "KR": "Asia/Seoul", "CN": "Asia/Shanghai", "HK": "Asia/Hong_Kong", "TW": "Asia/Taipei",
              "IN": "Asia/Kolkata", "SG": "Asia/Singapore", "MY": "Asia/Kuala_Lumpur", "TH": "Asia/Bangkok",
              "ID": "Asia/Jakarta", "PH": "Asia/Manila", "VN": "Asia/Ho_Chi_Minh", "PK": "Asia/Karachi", "LK": "Asia/Colombo",
              "BD": "Asia/Dhaka", "AU": "Australia/Sydney", "NZ": "Pacific/Auckland", "SA": "Asia/Riyadh", "AE": "Asia/Dubai",
              "QA": "Asia/Qatar", "KW": "Asia/Kuwait", "IL": "Asia/Jerusalem", "EG": "Africa/Cairo", "MA": "Africa/Casablanca",
              "NG": "Africa/Lagos", "KE": "Africa/Nairobi", "ZA": "Africa/Johannesburg"}
# the home exchange of a country (news alignment when a company has no price symbol with a MIC)
HOME_MIC = {"DE": "XETR", "FR": "XPAR", "NL": "XAMS", "BE": "XBRU", "PT": "XLIS", "ES": "XMAD", "IT": "XMIL",
            "CH": "XSWX", "AT": "XWBO", "GB": "XLON", "IE": "XDUB", "DK": "XCSE", "SE": "XSTO", "FI": "XHEL",
            "NO": "XOSL", "IS": "XICE", "EE": "XTAL", "LV": "XRIS", "LT": "XLIT", "PL": "XWAR", "GR": "XATH",
            "CZ": "XPRA", "HU": "XBUD", "TR": "XIST", "JP": "XTKS", "KR": "XKRX", "HK": "XHKG", "CN": "XSHG",
            "IN": "XNSE", "TW": "XTAI", "AU": "XASX", "NZ": "XNZE", "SG": "XSES", "ID": "XIDX", "CA": "XTSE",
            "BR": "BVMF", "MX": "XMEX", "SA": "XSAU", "IL": "XTAE", "ZA": "XJSE", "US": "XNYS", "LU": "XETR"}
# venues whose own session is not what moves a company's price: the Frankfurt floor trades until 22:00, but the
# price is made on Xetra until 17:30 (news alignment, app.news_sessions)
PRICE_HOME = {"XFRA": "XETR", "XSTU": "XETR", "XMUN": "XETR", "XDUS": "XETR", "XHAM": "XETR", "XBER": "XETR"}
FALLBACK_SESSION = (time(9), time(17, 30))


def exchange(mic: str) -> Exchange:
    """The calendar of an exchange with rules here; KeyError for any other (resolve() gives the fallback)."""
    m = (mic or "").upper()
    return EXCHANGES[ALIASES.get(m, m)]


def known(mic: str | None) -> bool:
    m = (mic or "").upper()
    return ALIASES.get(m, m) in EXCHANGES


@lru_cache(maxsize=256)
def _fallback(mic: str, country: str) -> Exchange:
    c = MIC_COUNTRY.get(mic) or country
    return Exchange(mic, mic, COUNTRY_TZ.get(c, "UTC"), FALLBACK_SESSION, rules="weekdays", country=c, complete=False)


def resolve(mic: str | None, country: str | None = None) -> Exchange:
    """The exchange's calendar, or for an unknown MIC the fallback: Monday to Friday, 09:00-17:30 in the local time of
    its country (MIC_COUNTRY, else the given country, else UTC), no rule holidays, complete False."""
    m = (mic or "").upper()
    m = ALIASES.get(m, m)
    return EXCHANGES.get(m) or _fallback(m, (country or "").upper())


def _is_weekend(x: Exchange, day: date) -> bool:
    days = x.weekend_before[1] if x.weekend_before and day < x.weekend_before[0] else x.weekend
    return day.weekday() in days


def is_weekend(mic: str, day: date) -> bool:
    """A weekend day of that exchange (Friday and Saturday at Tadawul)."""
    return _is_weekend(resolve(mic), day)


@lru_cache(maxsize=4096)
def _year(mic: str, year: int) -> tuple[frozenset[date], dict[date, time]]:
    x = resolve(mic)
    closed, early = _RULES[x.rules](year)
    closed = frozenset(set(closed) | {d for d in SPECIAL_CLOSURES.get(x.rules, ()) if d.year == year})
    out = {}
    for d, t in early.items():
        if d in closed or _is_weekend(x, d):
            continue
        if isinstance(t, tuple):   # set in another zone for the whole group: the market's own time that day
            t = datetime.combine(d, t[0], ZoneInfo(t[1])).astimezone(ZoneInfo(x.tz)).time().replace(tzinfo=None)
        out[d] = t
    return closed, out


# ───────────────────────── learned closures (app.exchange_closures) ─────────────────────────

_LEARNED: dict[str, frozenset[date]] = {}    # MIC -> weekdays seen closed in the stored prices
_PATTERN: dict[str, frozenset[date]] = {}    # MIC -> coming days closed in most past years (only after _OBSERVED)
_OBSERVED: dict[str, date] = {}              # MIC -> the last day the stored prices could decide
_loaded_at: float | None = None


def set_learned(learned: dict[str, Iterable[date]] | None = None, observed: dict[str, date] | None = None,
                pattern: dict[str, Iterable[date]] | None = None) -> None:
    """Replace the learned closures this process uses (MIC -> days). Pure state, no database."""
    global _LEARNED, _PATTERN, _OBSERVED, _loaded_at
    canon = lambda m: resolve(m).mic  # noqa: E731
    _LEARNED = {canon(m): frozenset(v) for m, v in (learned or {}).items()}
    _PATTERN = {canon(m): frozenset(v) for m, v in (pattern or {}).items()}
    _OBSERVED = {canon(m): d for m, d in (observed or {}).items() if d}
    _loaded_at = _time.monotonic()


def load_learned(conn) -> bool:
    """Read exchange_closures and exchange_calendar_state; False (and the rules alone) when the tables are missing."""
    try:
        if not conn.execute("select to_regclass('exchange_closures') is not null as x").fetchone()["x"]:
            set_learned()
            return False
        learned: dict[str, set[date]] = {}
        pattern: dict[str, set[date]] = {}
        for r in conn.execute("select mic, day, source from exchange_closures").fetchall():
            (learned if r["source"] == "learned" else pattern).setdefault(r["mic"], set()).add(r["day"])
        observed = {r["mic"]: r["observed_until"] for r in conn.execute("select mic, observed_until from exchange_calendar_state").fetchall()}
    except Exception as e:  # noqa: BLE001 - the calendar must answer without the learned part
        log.warning("learned exchange closures not loaded: %s", e)
        return False
    set_learned(learned, observed, pattern)
    return True


def refresh_learned(conn, max_age_s: float = 900) -> None:
    """load_learned at most every max_age_s seconds (the API and the jobs call it where they hold a connection)."""
    if _loaded_at is None or _time.monotonic() - _loaded_at > max_age_s:
        load_learned(conn)


def ensure_learned(max_age_s: float = 900) -> None:
    """Load the learned closures through app.db when this process has none or they are older than max_age_s: for the
    callers without a connection at hand (share price staleness, news alignment). A failed load keeps what there was
    and is tried again after max_age_s; MARKET_CALENDAR_LEARNED=0 switches the lookup off (rules only)."""
    global _loaded_at
    if _loaded_at is not None and _time.monotonic() - _loaded_at <= max_age_s:
        return
    from app.prices import env  # environment, then the project's .env file
    if (env("MARKET_CALENDAR_LEARNED") or "1").strip() == "0":
        _loaded_at = _time.monotonic()
        return
    try:
        from app.db import connect
        with connect() as conn:
            if load_learned(conn):
                return
    except Exception as e:  # noqa: BLE001 - no database: the rules alone
        log.info("learned exchange closures not loaded: %s", e)
    _loaded_at = _time.monotonic()


def _extra_closed(mic: str, day: date) -> bool:
    if day in _LEARNED.get(mic, ()):
        return True
    obs = _OBSERVED.get(mic)
    return day in _PATTERN.get(mic, ()) and (obs is None or day > obs)


def observed_until(mic: str) -> date | None:
    return _OBSERVED.get(resolve(mic).mic)


def holiday_tolerance(mic: str, upto: date | None = None) -> int:
    """Sessions a staleness check may forgive for holidays the calendar cannot know yet: 0 for an exchange whose rules
    know every closure, else 1 unless its learned closures already cover the days up to upto."""
    x = resolve(mic)
    if x.complete:
        return 0
    obs = _OBSERVED.get(x.mic)
    return 0 if obs is not None and upto is not None and obs >= upto else 1


# ───────────────────────── trading days and sessions ─────────────────────────

def closures(mic: str, year: int) -> list[dict]:
    """Every weekday the exchange is closed in a year with its source: rule, special (one-off), learned (from the stored
    prices) or pattern (closed in most past years, not observed yet)."""
    x = resolve(mic)
    closed = _year(x.mic, year)[0]
    special = SPECIAL_CLOSURES.get(x.rules, frozenset())
    out = {d: ("special" if d in special else "rule") for d in closed if d.year == year and not _is_weekend(x, d)}
    obs = _OBSERVED.get(x.mic)
    for d in _PATTERN.get(x.mic, ()):
        if d.year == year and (obs is None or d > obs) and not _is_weekend(x, d):
            out.setdefault(d, "pattern")
    for d in _LEARNED.get(x.mic, ()):
        if d.year == year and not _is_weekend(x, d):
            out.setdefault(d, "learned")
    return [{"date": d, "source": s} for d, s in sorted(out.items())]


def holidays(mic: str, year: int) -> list[date]:
    """Weekdays on which the exchange is closed in a year, sorted (rules, learned closures and patterns)."""
    return [c["date"] for c in closures(mic, year)]


def early_close(mic: str, day: date) -> time | None:
    """Local closing time on a shortened day, else None."""
    return _year(resolve(mic).mic, day.year)[1].get(day)


def early_closes(mic: str, year: int) -> dict[date, time]:
    """Shortened sessions of a year: day -> local closing time."""
    return {d: t for d, t in sorted(_year(resolve(mic).mic, year)[1].items()) if d.year == year}


def close_time(mic: str, day: date, country: str | None = None) -> time:
    """Local closing time of the regular session that day (a shortened one's when there is one)."""
    x = resolve(mic, country)
    return early_close(x.mic, day) or x.regular[1]


def rule_holiday(mic: str, day: date) -> bool:
    """A weekday the rules (or a one-off closure) close the exchange on, learned closures left aside."""
    x = resolve(mic)
    return not _is_weekend(x, day) and day in _year(x.mic, day.year)[0]


def continuous(mic: str | None) -> bool:
    """True for a market that never closes (XCRY): every calendar day is a session."""
    return known(mic) and exchange(mic).rules == CONTINUOUS  # type: ignore[arg-type]


def is_trading_day(mic: str, day: date) -> bool:
    x = resolve(mic)
    if x.rules == CONTINUOUS:
        return True
    return not _is_weekend(x, day) and day not in _year(x.mic, day.year)[0] and not _extra_closed(x.mic, day)


def previous_trading_day(mic: str, day: date) -> date:
    """The last trading day strictly before day."""
    d = day - timedelta(days=1)
    while not is_trading_day(mic, d):
        d -= timedelta(days=1)
    return d


def next_trading_day(mic: str, day: date) -> date:
    """The first trading day strictly after day."""
    d = day + timedelta(days=1)
    while not is_trading_day(mic, d):
        d += timedelta(days=1)
    return d


def trading_days_between(mic: str, start: date, end: date) -> int:
    """Trading days d with start < d <= end (0 when end <= start): how many sessions a series dated start is behind end."""
    n, d = 0, start + timedelta(days=1)
    while d <= end:
        n += is_trading_day(mic, d)
        d += timedelta(days=1)
    return n


def sessions_behind(newest: date, when: datetime, mics: list[str] | tuple[str, ...]) -> int:
    """Sessions after the close dated newest up to the latest one that had ended at that moment, on the union of the
    given exchanges (a day counts when any of them traded): how far a daily series is behind. An unknown MIC counts
    with its fallback calendar."""
    mics = [m for m in mics if m]
    if not mics:
        return 0
    expected = max(last_closed_session(m, when) for m in mics)
    n, d = 0, newest + timedelta(days=1)
    while d <= expected:
        n += any(is_trading_day(m, d) for m in mics)
        d += timedelta(days=1)
    return n


def _local(mic: str, when: datetime, country: str | None = None) -> datetime:
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)  # a naive time is read as UTC, like everywhere else in the code base
    return when.astimezone(ZoneInfo(resolve(mic, country).tz))


def session(mic: str, when: datetime) -> str:
    """'pre', 'regular', 'post' or 'closed' at a moment (a lunch break is 'closed')."""
    x = resolve(mic)
    loc = _local(mic, when)
    if not is_trading_day(x.mic, loc.date()):
        return "closed"
    t = loc.time()
    open_, close = x.regular[0], early_close(x.mic, loc.date()) or x.regular[1]
    if x.lunch and x.lunch[0] <= t < x.lunch[1] and close > x.lunch[0]:
        return "closed"
    if open_ <= t < close:
        return "regular"
    if x.pre and x.pre[0] <= t < x.pre[1]:
        return "pre"
    if x.post and close <= t < x.post[1]:
        return "post"
    return "closed"


def last_closed_session(mic: str, when: datetime) -> date:
    """The latest trading day whose regular session had ended at that moment: the newest daily close there can be."""
    x = resolve(mic)
    loc = _local(mic, when)
    if x.rules == CONTINUOUS:
        return loc.date() - timedelta(days=1)   # the UTC day before: today's close is taken at midnight
    d = loc.date()
    if is_trading_day(x.mic, d) and loc.time() >= (early_close(x.mic, d) or x.regular[1]):
        return d
    return previous_trading_day(x.mic, d)


def describe(mic: str, country: str | None = None) -> dict:
    """What the calendar knows about an exchange (API, app.routers.exchange_calendar)."""
    x = resolve(mic, country)
    hm = lambda t: t.strftime("%H:%M") if t else None  # noqa: E731
    span = lambda p: [hm(p[0]), hm(p[1])] if p else None  # noqa: E731
    days = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
    return {"mic": x.mic, "name": x.name, "country": x.country or None, "time_zone": x.tz, "known": known(x.mic),
            "regular": span(x.regular), "pre": span(x.pre), "post": span(x.post), "lunch": span(x.lunch),
            "weekend": [days[d] for d in x.weekend],
            "weekend_before": ({"until": x.weekend_before[0].isoformat(), "weekend": [days[d] for d in x.weekend_before[1]]}
                               if x.weekend_before else None),
            "complete": x.complete, "observed_until": (o.isoformat() if (o := _OBSERVED.get(x.mic)) else None)}


# ───────────────────────── price job hook ─────────────────────────

# Exchanges the price job takes daily closes from (the MICs of app.prices.MIC_SUFFIX that have a calendar here; MICs
# added there later with rules here join by themselves, see price_mics). PRICES_MICS (comma separated) narrows the
# list, e.g. "XETR,XFRA" on an instance that loads German prices only.
DEFAULT_PRICE_MICS = ("XETR", "XFRA", "XNYS", "XNAS", "XLON", "XPAR", "XAMS", "XBRU", "XLIS", "XDUB", "XMIL", "XMAD", "XSWX", *NORDICS)


def default_price_mics() -> tuple[str, ...]:
    """DEFAULT_PRICE_MICS plus every other exchange of app.prices.MIC_SUFFIX that has rules here."""
    try:
        from app.prices import MIC_SUFFIX
    except ImportError:  # pragma: no cover - depends on the deployment
        MIC_SUFFIX = {}
    extra = [exchange(m).mic for m in MIC_SUFFIX if known(m) and not continuous(m)]
    return tuple(dict.fromkeys((*DEFAULT_PRICE_MICS, *extra)))


def price_mics() -> tuple[str, ...]:
    from app.prices import env as setting  # environment, then the project's .env file
    env = (setting("PRICES_MICS") or "").strip()
    # share prices only: the 24/7 crypto calendar (XCRY) would make every weekend a price day
    picked = tuple(m for m in (p.strip().upper() for p in env.split(",")) if known(m) and not continuous(m)) if env else ()
    return picked or default_price_mics()


def should_fetch_prices(today: date, mics: tuple[str, ...] | list[str] | None = None) -> bool:
    """True when at least one exchange we take prices from had a session on that day (the job runs after the US
    close). Weekends and days on which all of them are closed (25 December, 1 January) are skipped: nothing new to
    load. A missed day is caught up by the next run: the provider download is a date range, not a single day."""
    return any(is_trading_day(m, today) for m in (mics or price_mics()) if known(m) and not continuous(m))
