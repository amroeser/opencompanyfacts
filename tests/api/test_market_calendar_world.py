"""Exchange calendar beyond Europe, the US and Japan (app.market_calendar): weekends per exchange, holiday rules with
their substitute days 2025-2027, early closes, the learned closures and the staleness tolerance for unknown holidays."""
from datetime import UTC, date, datetime, time

import pytest

from app import market_calendar as M
from app.prices import freshness as PF

D = date


@pytest.fixture(autouse=True)
def _no_learned():
    M.set_learned()
    yield
    M.set_learned()


def hol(mic, y):
    return set(M.holidays(mic, y))


def test_weekends_per_exchange():
    # Tadawul: Friday and Saturday off, Sunday a trading day
    assert not M.is_trading_day("XSAU", D(2026, 12, 11)) and not M.is_trading_day("XSAU", D(2026, 12, 12))
    assert M.is_trading_day("XSAU", D(2026, 12, 13)) and M.is_weekend("XSAU", D(2026, 12, 11))
    # Tel Aviv: Sunday to Thursday until 2 January 2026, Monday to Friday from 5 January 2026 (Friday until 13:50)
    assert M.is_trading_day("XTAE", D(2025, 12, 28)) and not M.is_trading_day("XTAE", D(2025, 12, 26))
    assert M.is_trading_day("XTAE", D(2026, 1, 4)) and not M.is_trading_day("XTAE", D(2026, 1, 11))   # the last Sunday session
    assert M.is_trading_day("XTAE", D(2026, 1, 9)) and not M.is_trading_day("XTAE", D(2026, 1, 2))
    assert M.early_close("XTAE", D(2026, 1, 9)) == time(13, 50) and M.early_close("XTAE", D(2026, 1, 8)) is None
    assert M.early_close("XTAE", D(2025, 12, 26)) is None
    assert M.next_trading_day("XSAU", D(2026, 12, 10)) == D(2026, 12, 13)


def test_korea_substitute_days():
    h = hol("XKRX", 2026)
    assert {D(2026, 1, 1), D(2026, 3, 2), D(2026, 5, 1), D(2026, 5, 5), D(2026, 8, 17), D(2026, 10, 5), D(2026, 10, 9),
            D(2026, 12, 25), D(2026, 12, 31)} == h            # 1 Mar on Sunday, 15 Aug and 3 Oct on Saturday
    assert D(2025, 10, 3) in hol("XKOS", 2025) and D(2025, 12, 31) in hol("XKOS", 2025)
    assert D(2027, 12, 27) in hol("XKRX", 2027)               # Christmas on Saturday, substitute from 2023
    assert D(2027, 10, 4) in hol("XKRX", 2027) and D(2027, 10, 11) in hol("XKRX", 2027)   # 3 and 9 Oct on Sunday
    assert not M.resolve("XKRX").complete


def test_hong_kong_china_india_taiwan():
    assert {D(2026, 1, 1), D(2026, 4, 3), D(2026, 4, 6), D(2026, 5, 1), D(2026, 7, 1), D(2026, 10, 1), D(2026, 12, 25)} == hol("XHKG", 2026)
    assert {D(2022, 12, 26), D(2022, 12, 27)} <= hol("XHKG", 2022)          # Christmas on Sunday: the next weekday after Boxing Day
    assert D(2023, 7, 3) not in hol("XHKG", 2023)                          # 1 July on a Saturday: no substitute
    assert M.early_close("XHKG", D(2026, 12, 24)) == time(12) and M.early_close("XHKG", D(2026, 12, 31)) == time(12)
    assert M.session("XHKG", datetime(2026, 12, 14, 4, 30, tzinfo=UTC)) == "closed"    # 12:30 lunch break
    assert M.session("XHKG", datetime(2026, 12, 14, 6, 0, tzinfo=UTC)) == "regular"
    assert {D(2026, 1, 1), D(2026, 5, 1), D(2026, 10, 1), D(2026, 10, 2)} == hol("XSHG", 2026) == hol("XSHE", 2026)
    assert {D(2026, 1, 26), D(2026, 4, 3), D(2026, 4, 14), D(2026, 5, 1), D(2026, 10, 2), D(2026, 12, 25)} == hol("XNSE", 2026)
    assert hol("XBOM", 2025) == hol("XNSE", 2025) and D(2025, 8, 15) in hol("XNSE", 2025)
    assert {D(2026, 1, 1), D(2026, 2, 27), D(2026, 5, 1), D(2026, 10, 9)} == hol("XTAI", 2026)   # Saturdays -> Friday before


def test_australia_new_zealand_singapore_indonesia():
    assert {D(2026, 1, 1), D(2026, 1, 26), D(2026, 4, 3), D(2026, 4, 6), D(2026, 6, 8), D(2026, 12, 25), D(2026, 12, 28)} == hol("XASX", 2026)
    assert {D(2027, 12, 27), D(2027, 12, 28), D(2027, 1, 26)} <= hol("XASX", 2027)
    assert D(2025, 1, 27) in hol("XASX", 2025)                              # Australia Day on Sunday
    assert M.early_close("XASX", D(2026, 12, 24)) == time(14, 10) and M.early_close("XASX", D(2026, 12, 31)) == time(14, 10)
    assert {D(2026, 1, 1), D(2026, 1, 2), D(2026, 2, 6), D(2026, 4, 3), D(2026, 4, 6), D(2026, 4, 27), D(2026, 6, 1),
            D(2026, 10, 26), D(2026, 12, 25), D(2026, 12, 28)} == hol("XNZE", 2026)           # Matariki is learned
    assert {D(2027, 1, 1), D(2027, 1, 4)} <= hol("XNZE", 2027)              # 2 January on Saturday: Monday 4th
    assert {D(2026, 1, 1), D(2026, 4, 3), D(2026, 5, 1), D(2026, 8, 10), D(2026, 12, 25)} == hol("XSES", 2026)
    assert M.early_close("XSES", D(2026, 12, 24)) == time(12)
    assert {D(2026, 1, 1), D(2026, 4, 3), D(2026, 5, 1), D(2026, 5, 14), D(2026, 6, 1), D(2026, 8, 17), D(2026, 12, 25),
            D(2026, 12, 31)} == hol("XIDX", 2026)


def test_americas():
    assert {D(2026, 1, 1), D(2026, 2, 16), D(2026, 4, 3), D(2026, 5, 18), D(2026, 7, 1), D(2026, 8, 3), D(2026, 9, 7),
            D(2026, 10, 12), D(2026, 12, 25), D(2026, 12, 28)} == hol("XTSE", 2026) == hol("XTSX", 2026)
    assert D(2023, 7, 3) in hol("XTSE", 2023) and M.early_close("XTSE", D(2026, 12, 24)) == time(13)
    assert {D(2026, 1, 1), D(2026, 2, 16), D(2026, 2, 17), D(2026, 4, 3), D(2026, 4, 21), D(2026, 5, 1), D(2026, 6, 4),
            D(2026, 9, 7), D(2026, 10, 12), D(2026, 11, 2), D(2026, 11, 20), D(2026, 12, 24), D(2026, 12, 25),
            D(2026, 12, 31)} == hol("BVMF", 2026)
    assert D(2023, 11, 20) not in hol("BVMF", 2023)                         # national from 2024
    assert {D(2026, 1, 1), D(2026, 2, 2), D(2026, 3, 16), D(2026, 4, 2), D(2026, 4, 3), D(2026, 5, 1), D(2026, 9, 16),
            D(2026, 11, 2), D(2026, 11, 16), D(2026, 12, 25)} == hol("XMEX", 2026)
    assert D(2030, 10, 1) in hol("XMEX", 2030) and D(2026, 10, 1) not in hol("XMEX", 2026)


def test_middle_east_africa_turkey():
    assert {D(2026, 2, 22), D(2026, 9, 23)} == hol("XSAU", 2026)            # 22 Feb 2026 is a Sunday: a Tadawul weekday
    assert D(2025, 9, 23) in hol("XSAU", 2025) and D(2027, 2, 22) in hol("XSAU", 2027)
    assert D(2028, 9, 24) in hol("XSAU", 2028)                              # National Day on a Saturday: the Sunday after
    assert hol("XTAE", 2026) == set()                                       # Jewish holidays: learned
    assert {D(2026, 1, 1), D(2026, 4, 3), D(2026, 4, 6), D(2026, 4, 27), D(2026, 5, 1), D(2026, 6, 16), D(2026, 8, 10),
            D(2026, 9, 24), D(2026, 12, 16), D(2026, 12, 25)} == hol("XJSE", 2026)
    assert {D(2026, 1, 1), D(2026, 4, 23), D(2026, 5, 1), D(2026, 5, 19), D(2026, 7, 15), D(2026, 10, 29)} == hol("XIST", 2026)
    assert M.early_close("XIST", D(2026, 10, 28)) == time(13)


def test_iceland_and_baltics():
    assert {D(2026, 4, 23), D(2026, 8, 3), D(2026, 6, 17), D(2026, 12, 31), D(2026, 5, 25)} <= hol("XICE", 2026)
    common = {D(2026, 1, 1), D(2026, 4, 3), D(2026, 4, 6), D(2026, 5, 1), D(2026, 5, 14), D(2026, 6, 24), D(2026, 12, 24),
              D(2026, 12, 25), D(2026, 12, 31)}
    assert hol("XTAL", 2026) == common | {D(2026, 2, 24), D(2026, 6, 23), D(2026, 8, 20)}
    assert hol("XLIT", 2026) == common | {D(2026, 2, 16), D(2026, 3, 11), D(2026, 7, 6), D(2026, 11, 2)}
    assert hol("XRIS", 2026) >= common | {D(2026, 5, 4), D(2026, 6, 23), D(2026, 11, 18)}
    assert D(2025, 11, 18) in hol("XRIS", 2025) and D(2028, 11, 20) in hol("XRIS", 2028)    # 18 Nov 2028 Saturday -> Monday
    assert M.session("XTAL", datetime(2026, 12, 14, 9, tzinfo=UTC)) == "regular"           # 11:00 Tallinn


def test_learned_and_pattern_closures():
    M.set_learned({"XKRX": [D(2026, 2, 16), D(2026, 2, 17), D(2026, 2, 18)], "BATS": [D(2026, 3, 10)]},
                  {"XKRX": D(2026, 12, 11), "XSHG": D(2026, 9, 30)},
                  {"XSHG": [D(2026, 10, 5), D(2026, 10, 6), D(2026, 9, 29)]})
    assert not M.is_trading_day("XKRX", D(2026, 2, 17)) and M.is_trading_day("XKRX", D(2026, 2, 19))
    assert not M.is_trading_day("XNYS", D(2026, 3, 10))                    # stored under the calendar MIC (BATS -> XNYS)
    assert not M.is_trading_day("XSHG", D(2026, 10, 5))                    # pattern for a day not observed yet
    assert M.is_trading_day("XSHG", D(2026, 9, 29))                        # observed (and traded): the pattern no longer counts
    src = {c["date"]: c["source"] for c in M.closures("XKRX", 2026)}
    assert src[D(2026, 2, 16)] == "learned" and src[D(2026, 3, 2)] == "rule"
    assert {c["source"] for c in M.closures("XSHG", 2026) if c["date"].month == 10} == {"rule", "pattern"}
    assert M.next_trading_day("XKRX", D(2026, 2, 13)) == D(2026, 2, 19)
    assert M.holiday_tolerance("XKRX", D(2026, 12, 11)) == 0 and M.holiday_tolerance("XKRX", D(2026, 12, 14)) == 1
    assert M.describe("XKRX")["observed_until"] == "2026-12-11"
    assert M.rule_holiday("XKRX", D(2026, 3, 2)) and not M.rule_holiday("XKRX", D(2026, 2, 17))


def test_staleness_forgives_one_unknown_holiday(monkeypatch):
    monkeypatch.delenv("PRICES_STALE_TRADING_DAYS", raising=False)
    monkeypatch.setattr(M, "ensure_learned", lambda *a, **k: None)
    now = datetime(2026, 12, 17, 12, tzinfo=UTC)              # Thursday 21:00 Seoul, after the close
    # Seoul: last close Friday 11 Dec, 4 sessions behind (14-17 Dec): 2 allowed + 1 for a holiday the calendar cannot know
    f = PF.close_freshness(D(2026, 12, 14), "XKRX", now)    # 3 behind
    assert f["trading_days_behind"] == 3 and f["holiday_tolerance"] == 1 and not f["stale"]
    assert PF.is_stale(D(2026, 12, 11), now, mic="XKRX")      # 4 behind: stale even with the tolerance
    assert not PF.is_stale(D(2026, 12, 14), now, mic="XKRX")
    # Xetra's calendar is complete: no tolerance
    assert PF.is_stale(D(2026, 12, 14), datetime(2026, 12, 17, 18, tzinfo=UTC), mic="XETR")
    # learned closures up to the expected close: nothing left to forgive
    M.set_learned({}, {"XKRX": D(2026, 12, 17)}, {})
    assert PF.close_freshness(D(2026, 12, 14), "XKRX", now)["holiday_tolerance"] == 0
    assert PF.is_stale(D(2026, 12, 14), now, mic="XKRX")
