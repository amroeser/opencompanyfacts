"""Exchange calendar (app.market_calendar): known holidays 2024-2027, early closes, sessions across summer time, the price job hook."""
from datetime import UTC, date, datetime, time

import pytest

from app import market_calendar as M

D = date


@pytest.mark.parametrize("year,easter", [(2024, D(2024, 3, 31)), (2025, D(2025, 4, 20)), (2026, D(2026, 4, 5)),
                                         (2027, D(2027, 3, 28)), (2019, D(2019, 4, 21)), (2038, D(2038, 4, 25))])
def test_easter(year, easter):
    assert M.easter_sunday(year) == easter


def test_xetra_holidays():
    assert M.holidays("XETR", 2024) == [D(2024, 1, 1), D(2024, 3, 29), D(2024, 4, 1), D(2024, 5, 1), D(2024, 12, 24),
                                        D(2024, 12, 25), D(2024, 12, 26), D(2024, 12, 31)]
    assert M.holidays("XETR", 2026) == [D(2026, 1, 1), D(2026, 4, 3), D(2026, 4, 6), D(2026, 5, 1), D(2026, 12, 24),
                                        D(2026, 12, 25), D(2026, 12, 31)]
    for d in (D(2025, 4, 18), D(2025, 4, 21), D(2026, 12, 24), D(2026, 12, 31), D(2027, 3, 26), D(2027, 3, 29)):
        assert not M.is_trading_day("XETR", d) and not M.is_trading_day("XFRA", d)
    for d in (D(2024, 5, 20), D(2026, 5, 25), D(2026, 10, 5), D(2025, 10, 3), D(2026, 12, 30)):  # Whit Monday, Unity Day: open
        assert M.is_trading_day("XETR", d)


def test_us_holidays_with_observed_rules():
    assert M.holidays("XNYS", 2026) == [D(2026, 1, 1), D(2026, 1, 19), D(2026, 2, 16), D(2026, 4, 3), D(2026, 5, 25),
                                        D(2026, 6, 19), D(2026, 7, 3), D(2026, 9, 7), D(2026, 11, 26), D(2026, 12, 25)]
    assert M.holidays("XNAS", 2027) == [D(2027, 1, 1), D(2027, 1, 18), D(2027, 2, 15), D(2027, 3, 26), D(2027, 5, 31),
                                        D(2027, 6, 18), D(2027, 7, 5), D(2027, 9, 6), D(2027, 11, 25), D(2027, 12, 24)]
    assert D(2025, 1, 9) in M.holidays("XNYS", 2025)          # national day of mourning
    assert D(2024, 6, 19) in M.holidays("XNYS", 2024) and D(2021, 6, 18) not in M.holidays("XNYS", 2021)  # Juneteenth from 2022
    assert M.is_trading_day("XNYS", D(2027, 12, 31))          # New Year 2028 on a Saturday: not made up on Friday
    assert M.is_trading_day("ARCX", D(2026, 6, 18)) and not M.is_trading_day("ARCX", D(2026, 6, 19))


def test_us_early_closes():
    assert M.early_close("XNYS", D(2024, 7, 3)).hour == 13 and M.early_close("XNYS", D(2025, 7, 3)).hour == 13
    assert M.early_close("XNYS", D(2026, 7, 2)) is None       # 3 July 2026 is the observed holiday itself
    assert M.early_close("XNYS", D(2026, 11, 27)).hour == 13 and M.early_close("XNYS", D(2026, 12, 24)).hour == 13
    assert M.early_close("XNYS", D(2027, 12, 24)) is None     # a holiday in 2027 (Christmas on a Saturday)


def test_london_substitute_days():
    assert M.holidays("XLON", 2024) == [D(2024, 1, 1), D(2024, 3, 29), D(2024, 4, 1), D(2024, 5, 6), D(2024, 5, 27),
                                        D(2024, 8, 26), D(2024, 12, 25), D(2024, 12, 26)]
    assert M.holidays("XLON", 2026)[-2:] == [D(2026, 12, 25), D(2026, 12, 28)]    # Boxing Day on Saturday
    assert M.holidays("XLON", 2027)[-2:] == [D(2027, 12, 27), D(2027, 12, 28)]    # Christmas on Saturday
    assert D(2027, 5, 3) in M.holidays("XLON", 2027) and D(2027, 8, 30) in M.holidays("XLON", 2027)
    assert M.early_close("XLON", D(2026, 12, 24)).strftime("%H:%M") == "12:30"
    # 24 or 31 December on a weekend: the Friday before is the half day
    assert M.early_close("XLON", D(2022, 12, 23)).strftime("%H:%M") == "12:30" and M.early_close("XLON", D(2022, 12, 30)) is not None
    assert M.early_close("XLON", D(2023, 12, 22)) is not None and M.early_close("XLON", D(2023, 12, 29)) is not None
    assert M.early_close("XLON", D(2027, 12, 24)).strftime("%H:%M") == "12:30" and M.early_close("XLON", D(2027, 12, 23)) is None
    assert D(2023, 5, 8) in M.holidays("XLON", 2023)          # coronation


def test_euronext_swiss_italy_spain():
    assert M.holidays("XPAR", 2026) == [D(2026, 1, 1), D(2026, 4, 3), D(2026, 4, 6), D(2026, 5, 1), D(2026, 12, 25)]
    assert M.is_trading_day("XAMS", D(2026, 12, 24)) and M.early_close("XAMS", D(2026, 12, 24)).strftime("%H:%M") == "14:05"
    assert {D(2026, 1, 2), D(2026, 5, 14), D(2026, 5, 25), D(2026, 12, 24), D(2026, 12, 31)} <= set(M.holidays("XSWX", 2026))
    assert D(2025, 8, 1) in M.holidays("XSWX", 2025)
    assert D(2024, 8, 15) in M.holidays("XMIL", 2024) and D(2026, 12, 24) in M.holidays("XMIL", 2026)
    assert M.is_trading_day("XMAD", D(2026, 12, 24)) and M.early_close("XMAD", D(2026, 12, 24)).hour == 14
    assert M.is_trading_day("XMAD", D(2026, 12, 31)) and M.early_close("XMAD", D(2026, 12, 31)).hour == 14
    assert D(2025, 8, 15) in M.holidays("XMIL", 2025) and D(2025, 12, 31) in M.holidays("XMIL", 2025)


def test_euronext_early_close_is_paris_time_everywhere():
    # 14:05 Paris time on 24 and 31 December: 13:05 local time in Lisbon and Dublin
    for mic in ("XPAR", "XAMS", "XBRU"):
        assert M.early_close(mic, D(2026, 12, 24)).strftime("%H:%M") == "14:05"
    for mic in ("XLIS", "XDUB"):
        assert M.early_close(mic, D(2026, 12, 24)).strftime("%H:%M") == "13:05"
        assert M.early_close(mic, D(2025, 12, 31)).strftime("%H:%M") == "13:05"
    assert M.session("XLIS", datetime(2026, 12, 24, 13, 10, tzinfo=UTC)) == "post"     # 13:10 Lisbon, after the short close
    assert M.last_closed_session("XDUB", datetime(2026, 12, 24, 13, 6, tzinfo=UTC)) == D(2026, 12, 24)


def test_nordics():
    assert D(2026, 6, 19) in M.holidays("XSTO", 2026) and D(2026, 6, 19) in M.holidays("XHEL", 2026)   # Midsummer Eve
    assert D(2025, 6, 6) in M.holidays("XSTO", 2025) and D(2025, 12, 6) not in M.holidays("XSTO", 2025)
    assert D(2024, 12, 6) in M.holidays("XHEL", 2024)
    assert {D(2026, 4, 2), D(2026, 5, 14), D(2026, 5, 15), D(2026, 5, 25), D(2026, 6, 5)} <= set(M.holidays("XCSE", 2026))
    assert D(2024, 4, 26) not in M.holidays("XCSE", 2024) and D(2023, 5, 5) in M.holidays("XCSE", 2023)  # Great Prayer Day gone
    assert {D(2026, 4, 2), D(2026, 5, 14), D(2026, 5, 25)} <= set(M.holidays("XOSL", 2026)) and D(2027, 5, 17) in M.holidays("XOSL", 2027)


def test_stockholm_half_days():
    # 13:00 on the eves of Epiphany, Good Friday, 1 May, Ascension and All Saints' Day (Nasdaq Stockholm 2025-2027)
    half = {d for d in (D(2026, 1, 5), D(2026, 4, 2), D(2026, 4, 30), D(2026, 5, 13), D(2026, 10, 30)) if M.early_close("XSTO", d)}
    assert len(half) == 5 and all(M.early_close("XSTO", d).hour == 13 for d in half)
    for d in (D(2025, 10, 31), D(2026, 10, 30), D(2027, 11, 5)):          # the day before All Saints' Day
        assert M.early_close("XSTO", d).strftime("%H:%M") == "13:00"
    assert M.early_close("XSTO", D(2027, 10, 29)) is None and M.early_close("XSTO", D(2025, 10, 30)) is None


def test_tokyo():
    h = set(M.holidays("XTKS", 2026))
    assert {D(2026, 1, 1), D(2026, 1, 2), D(2026, 1, 12), D(2026, 2, 11), D(2026, 2, 23), D(2026, 3, 20), D(2026, 4, 29),
            D(2026, 5, 4), D(2026, 5, 5), D(2026, 5, 6), D(2026, 7, 20), D(2026, 8, 11), D(2026, 9, 21), D(2026, 9, 22),
            D(2026, 9, 23), D(2026, 10, 12), D(2026, 11, 3), D(2026, 11, 23), D(2026, 12, 31)} == h
    assert D(2024, 9, 23) in M.holidays("XTKS", 2024)          # autumnal equinox on Sunday 22nd: substitute Monday
    assert D(2027, 3, 22) in M.holidays("XTKS", 2027)          # vernal equinox on Sunday 21st
    assert D(2025, 2, 24) in M.holidays("XTKS", 2025)          # Emperor's Birthday on Sunday


def test_neighbours_and_counting():
    assert M.previous_trading_day("XETR", D(2026, 12, 28)) == D(2026, 12, 23)
    assert M.next_trading_day("XETR", D(2026, 12, 23)) == D(2026, 12, 28)
    assert M.next_trading_day("XNYS", D(2026, 4, 2)) == D(2026, 4, 6)
    assert M.trading_days_between("XETR", D(2026, 12, 23), D(2026, 12, 31)) == 3   # 28, 29, 30
    assert M.trading_days_between("XETR", D(2026, 12, 4), D(2026, 12, 4)) == 0
    assert M.trading_days_between("XNYS", D(2026, 11, 20), D(2026, 11, 30)) == 5


def test_sessions_follow_summer_time():
    # 9:30 New York is 14:30 UTC in winter and 13:30 UTC in summer
    assert M.session("XNYS", datetime(2026, 1, 15, 14, 29, tzinfo=UTC)) == "pre"
    assert M.session("XNYS", datetime(2026, 1, 15, 14, 30, tzinfo=UTC)) == "regular"
    assert M.session("XNYS", datetime(2026, 7, 15, 13, 30, tzinfo=UTC)) == "regular"
    assert M.session("XNYS", datetime(2026, 7, 15, 20, 30, tzinfo=UTC)) == "post"
    assert M.session("XNYS", datetime(2026, 11, 27, 18, 30, tzinfo=UTC)) == "post"      # 13:30 ET after the 13:00 early close
    assert M.session("XNYS", datetime(2026, 11, 26, 16, tzinfo=UTC)) == "closed"       # Thanksgiving
    assert M.session("XETR", datetime(2026, 3, 30, 7, 30, tzinfo=UTC)) == "regular"    # 9:30 CEST
    assert M.session("XETR", datetime(2026, 3, 27, 7, 30, tzinfo=UTC)) == "pre"        # 8:30 CET
    assert M.session("XETR", datetime(2026, 12, 13, 12, tzinfo=UTC)) == "closed"       # Sunday
    assert M.session("XTKS", datetime(2026, 12, 14, 3, tzinfo=UTC)) == "closed"        # 12:00 Tokyo lunch break
    assert M.session("XTKS", datetime(2026, 12, 14, 1, tzinfo=UTC)) == "regular"
    assert M.session("XNYS", datetime(2026, 1, 15, 14, 30)) == "regular"                # naive = UTC


def test_last_closed_session():
    assert M.last_closed_session("XETR", datetime(2026, 12, 14, 12, tzinfo=UTC)) == D(2026, 12, 11)
    assert M.last_closed_session("XETR", datetime(2026, 12, 14, 17, tzinfo=UTC)) == D(2026, 12, 14)
    assert M.last_closed_session("XNYS", datetime(2026, 11, 27, 18, 5, tzinfo=UTC)) == D(2026, 11, 27)


def test_unknown_exchange_uses_the_documented_fallback():
    assert not M.known("XXXX") and not M.known(None) and M.known("xetr")
    with pytest.raises(KeyError):
        M.exchange("XXXX")
    # Monday to Friday, 09:00-17:30 in the country's time, no rule holidays, incomplete
    assert M.is_trading_day("XXXX", D(2026, 1, 5)) and not M.is_trading_day("XXXX", D(2026, 1, 3))
    assert M.is_trading_day("XBUC", D(2026, 12, 25)) and M.holidays("XBUC", 2026) == []
    w = M.resolve("XBUC")
    assert w.tz == "Europe/Bucharest" and w.regular == (time(9), time(17, 30)) and not w.complete
    assert M.resolve("QQQQ", "ar").tz == "America/Argentina/Buenos_Aires" and M.resolve("QQQQ").tz == "UTC"
    assert M.session("XBUC", datetime(2026, 12, 14, 8, 30, tzinfo=UTC)) == "regular"    # 10:30 Bucharest
    assert M.last_closed_session("XBUC", datetime(2026, 12, 14, 15, tzinfo=UTC)) == D(2026, 12, 11)
    assert M.holiday_tolerance("XBUC", D(2026, 12, 14)) == 1 and M.holiday_tolerance("XETR", D(2026, 12, 14)) == 0


def test_price_job_skips_days_without_any_session(monkeypatch):
    monkeypatch.delenv("PRICES_MICS", raising=False)
    assert not M.should_fetch_prices(D(2026, 12, 12))          # Saturday
    eu_us = M.DEFAULT_PRICE_MICS
    assert not M.should_fetch_prices(D(2026, 12, 25), eu_us)   # every European and US exchange closed
    assert not M.should_fetch_prices(D(2027, 1, 1), eu_us)
    # with the exchanges beyond Europe and the US (app.prices.MIC_SUFFIX): Tokyo trades on 25 December, the NSE on
    # 1 January, Tadawul on a Sunday
    assert M.should_fetch_prices(D(2026, 12, 25)) and M.should_fetch_prices(D(2027, 1, 1)) and M.should_fetch_prices(D(2026, 12, 13))
    assert M.should_fetch_prices(D(2026, 12, 24))              # Euronext, US trade (Xetra does not)
    assert M.should_fetch_prices(D(2026, 4, 6))                # Easter Monday: New York trades
    assert not M.should_fetch_prices(D(2026, 4, 6), ["XETR", "XPAR"])
    monkeypatch.setenv("PRICES_MICS", "XETR, XFRA")
    assert not M.should_fetch_prices(D(2026, 12, 24)) and M.should_fetch_prices(D(2026, 12, 23))
    monkeypatch.setenv("PRICES_MICS", "nonsense")
    assert M.price_mics() == M.default_price_mics()
    assert M.default_price_mics()[:len(M.DEFAULT_PRICE_MICS)] == M.DEFAULT_PRICE_MICS


def test_every_listed_year_has_plausible_holidays():
    for mic, x in M.EXCHANGES.items():
        if M.continuous(mic):
            continue                       # XCRY: crypto trades every day
        for y in range(2024, 2028):
            n = len(M.holidays(mic, y))
            # incomplete calendars hold only the rule part (Tel Aviv: none, its holidays are all learned)
            assert (3 if x.complete else 0) <= n <= 20, (mic, y, n)
            assert all(not M.is_weekend(mic, d) for d in M.holidays(mic, y))

def test_every_price_mic_has_a_calendar_and_aliases_fold():
    from app.prices import MIC_SUFFIX
    assert [m for m in MIC_SUFFIX if not M.known(m)] == []
    assert {M.exchange(m).mic for m in ("XVTX", "XJPX", "ROCO", "ATHX", "XMUN")} == {"XSWX", "XTKS", "XTAI", "XATH", "XETR"}
    assert {M.exchange(m).mic for m in MIC_SUFFIX} <= set(M.default_price_mics())
    assert M.is_trading_day("XSAU", D(2026, 12, 13)) and not M.is_trading_day("XSAU", D(2026, 12, 11))   # Sunday to Thursday


def test_central_european_and_athens_rules():
    assert [M.orthodox_easter_sunday(y) for y in (2024, 2025, 2026, 2027)] == [D(2024, 5, 5), D(2025, 4, 20), D(2026, 4, 12), D(2027, 5, 2)]
    assert not M.is_trading_day("XATH", D(2026, 4, 10)) and M.is_trading_day("XATH", D(2026, 4, 3))   # Orthodox, not Western Good Friday
    assert not M.is_trading_day("XATH", D(2026, 2, 23))                                               # Clean Monday
    assert not M.is_trading_day("XWAR", D(2026, 6, 4)) and not M.is_trading_day("XWAR", D(2026, 11, 11))
    assert M.is_trading_day("XWBO", D(2026, 5, 14)) and not M.is_trading_day("XWBO", D(2026, 5, 25))  # Ascension trades, Whit Monday not
    assert not M.is_trading_day("XPRA", D(2026, 7, 6)) and not M.is_trading_day("XBUD", D(2026, 10, 23))
    assert not M.exchange("XBUD").complete and M.holiday_tolerance("XBUD", D(2026, 12, 14)) == 1     # bridge days are learned
    assert M.close_time("XPRA", D(2026, 12, 14)).isoformat() == "16:20:00"


def test_main_index_per_exchange():
    from app.indices import main_index
    assert [main_index(m) for m in ("XFRA", "XMUN", "XKOS", "XKRX", "XBOM", "XSHE", "ROCO", "XNAS")] == \
        ["DAX", "DAX", "KOSDAQ", "KOSPI", "SENSEX", "SZSC", "TAIEX", "SPX"]
    assert main_index("XSAU") is None and main_index(None) is None
