"""Learned exchange closures (app/exchange_closures.py): detection on synthetic price series with the known lunar and
announced holidays of 2025-2027, the share filter, the index condition, the patterns, and the job against the database."""
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest

from app import exchange_closures as EC
from app import market_calendar as M
from app.db import connect

D = date
# Seoul: Seollal, Buddha's Birthday (and its substitute), election days, Chuseok - none of them in the rules
KRX_LUNAR = {D(2025, 1, 27), D(2025, 1, 28), D(2025, 1, 29), D(2025, 1, 30), D(2025, 5, 6), D(2025, 6, 3), D(2025, 10, 6),
             D(2025, 10, 7), D(2025, 10, 8), D(2026, 2, 16), D(2026, 2, 17), D(2026, 2, 18), D(2026, 5, 25), D(2026, 6, 3),
             D(2026, 9, 24), D(2026, 9, 25), D(2027, 2, 8), D(2027, 2, 9), D(2027, 5, 13), D(2027, 9, 14), D(2027, 9, 15),
             D(2027, 9, 16)}


@pytest.fixture(autouse=True)
def _no_learned():
    M.set_learned()
    yield
    M.set_learned()


def series(mic, first, last, closed, n=100, glitch=()):
    """Bars per day: n shares on trading days (a little noise), 0-3 on closures, 60 % on provider glitches."""
    out, d, i = {}, first, 0
    while d <= last:
        i += 1
        if M.is_weekend(mic, d) or M.rule_holiday(mic, d):
            pass
        elif d in closed:
            out[d] = i % 4               # a few shares priced elsewhere
        elif d in glitch:
            out[d] = int(n * 0.6)
        else:
            out[d] = n - i % 5
        d += timedelta(days=1)
    return out


def run_detect(mic, counts, first, last, **kw):
    return EC.detect(counts, first, last, is_weekday=lambda d: not M.is_weekend(mic, d),
                     rule_holiday=lambda d: M.rule_holiday(mic, d), **kw)


def test_detects_the_lunar_holidays_2025_2027_and_nothing_else():
    first, last = D(2025, 1, 2), D(2027, 12, 30)
    glitch = {D(2025, 3, 12), D(2026, 7, 7)}
    res = run_detect("XKRX", series("XKRX", first, last, KRX_LUNAR, glitch=glitch), first, last)
    assert {d for d, _, _ in res.closed} == KRX_LUNAR             # glitches (60 % of the shares) are not closures
    assert res.observed_from == D(2025, 1, 2) and res.observed_until == D(2027, 12, 30)
    assert all(ref >= 95 and miss > 0.9 for _, ref, miss in res.closed)
    assert res.rule_open_days == []


def test_the_last_day_waits_for_the_next_session_and_small_exchanges_are_left_out():
    first, last = D(2026, 2, 2), D(2026, 2, 18)
    res = run_detect("XKRX", series("XKRX", first, last, KRX_LUNAR), first, last)
    assert res.closed == [] and res.observed_until == D(2026, 2, 13)    # no session after the 16th-18th yet: undecided
    first, last = D(2026, 2, 2), D(2026, 2, 27)
    assert run_detect("XKRX", series("XKRX", first, last, KRX_LUNAR, n=4), first, last).closed == []   # fewer than 5 shares


def test_index_condition_and_share_threshold():
    first, last = D(2026, 2, 2), D(2026, 2, 27)
    counts = series("XKRX", first, last, KRX_LUNAR)
    index_days = {d for d in counts if counts[d] > 50} | {D(2026, 2, 17)}    # the index has a level on the 17th
    res = run_detect("XKRX", counts, first, last, index_days=index_days)
    assert {d for d, _, _ in res.closed} == {D(2026, 2, 16), D(2026, 2, 18)}
    counts[D(2026, 2, 16)] = 12                                              # 88 % without a bar: not more than 90 %
    assert D(2026, 2, 16) not in {d for d, _, _ in run_detect("XKRX", counts, first, last).closed}


def test_china_golden_week_and_spring_festival():
    cn = {D(2025, 1, 28), D(2025, 1, 29), D(2025, 1, 30), D(2025, 1, 31), D(2025, 2, 3), D(2025, 2, 4), D(2025, 4, 4),
          D(2025, 5, 5), D(2025, 6, 2), D(2025, 10, 6), D(2025, 10, 7), D(2025, 10, 8), D(2026, 2, 16), D(2026, 2, 17),
          D(2026, 2, 18), D(2026, 2, 19), D(2026, 2, 20), D(2026, 2, 23), D(2026, 10, 5), D(2026, 10, 6), D(2026, 10, 7)}
    first, last = D(2025, 1, 2), D(2026, 12, 11)
    res = run_detect("XSHG", series("XSHG", first, last, cn, n=300), first, last)
    assert {d for d, _, _ in res.closed} == cn                               # an 8-day Spring Festival included


def test_tadawul_weekend_is_not_a_closure():
    eid = {D(2026, 3, 19), D(2026, 3, 22), D(2026, 3, 23), D(2026, 3, 24), D(2026, 5, 26), D(2026, 5, 27), D(2026, 5, 28)}
    first, last = D(2026, 3, 1), D(2026, 6, 30)
    res = run_detect("XSAU", series("XSAU", first, last, eid, n=40), first, last)
    assert {d for d, _, _ in res.closed} == eid and all(not M.is_weekend("XSAU", d) for d, _, _ in res.closed)


def test_off_calendar_shares_and_rule_conflicts():
    hb = {D(2026, 1, 2): {"a", "b", "c"}, D(2025, 12, 24): {"a", "b"}, D(2025, 8, 1): {f"s{i}" for i in range(20)}}
    off, conflicts = EC.off_calendar(hb, level=21)
    assert off == ["a", "b", "c"] and conflicts == [D(2025, 8, 1)]      # 20 of 21 traded on a rule holiday: a rule to check
    off, conflicts = EC.off_calendar({D(2026, 4, 6): {"only"}}, level=1)   # an exchange with one share proves nothing
    assert conflicts == [] and off == ["only"]


def test_patterns_project_the_same_dates_only():
    learned = [D(2024, 10, 4), D(2024, 10, 7), D(2025, 10, 6), D(2025, 10, 7), D(2025, 10, 8), D(2026, 10, 5), D(2026, 10, 6),
               D(2026, 10, 7), D(2025, 1, 28), D(2026, 2, 17)]
    out = EC.patterns(learned, D(2024, 1, 2), D(2026, 12, 11), is_weekday=lambda d: d.weekday() < 5,
                      rule_holiday=lambda d: M.rule_holiday("XSHG", d))
    assert out == [(D(2027, 10, 6), 2), (D(2027, 10, 7), 3)]           # lunar dates move: no pattern


# ───────────────────────── database ─────────────────────────

@pytest.fixture
def krx_shares():
    tag = uuid.uuid4().hex[:8]
    with connect() as conn:
        ids = [str(conn.execute("insert into companies (slug, name, country_code) values (%s, %s, 'KR') returning id",
                                (f"t-r2cal-{tag}-{i}", f"Kalendertest {i}")).fetchone()["id"]) for i in range(7)]
        for i, cid in enumerate(ids):
            conn.execute("insert into price_symbols (company_id, symbol, mic, provider, status) values (%s, %s, 'XKRX', 'test', 'ok')",
                         (cid, f"{i:06d}.KS"))
        conn.commit()
    yield ids
    with connect() as conn:
        conn.execute("delete from companies where id = any(%s::uuid[])", (ids,))
        conn.execute("delete from exchange_closures where mic = 'XKRX'")
        conn.execute("delete from exchange_calendar_state where mic = 'XKRX'")
        conn.commit()
    M.set_learned()


def test_job_learns_from_stored_bars(krx_shares):
    regular, odd = krx_shares[:6], krx_shares[6]          # odd: has bars every weekday, rule holidays included
    rows, d = [], D(2026, 1, 5)
    while d <= D(2026, 3, 13):
        if d.weekday() < 5:
            for cid in regular:
                if M.is_trading_day("XKRX", d) and d not in KRX_LUNAR:
                    rows.append((cid, "x", d, 100, "test"))
            rows.append((odd, "y", d, 100, "test"))
        d += timedelta(days=1)
    with connect() as conn:
        with conn.cursor() as cur:
            cur.executemany("insert into price_bars (company_id, symbol, date, close, provider) values (%s, %s, %s, %s, %s)", rows)
        conn.commit()
        out = EC.run(conn, today=D(2026, 3, 13), only="XKRX")
        assert out[0]["closed"] == ["2026-02-16", "2026-02-17", "2026-02-18"] and out[0]["off_calendar"] == 1
        st = conn.execute("select * from exchange_calendar_state where mic = 'XKRX'").fetchone()
        assert st["observed_until"] == D(2026, 3, 13) and st["learned"] == 3 and st["rule_open_days"] == []
        assert not M.is_trading_day("XKRX", D(2026, 2, 17))          # the calendar of this process was reloaded
        assert M.holiday_tolerance("XKRX", D(2026, 3, 13)) == 0
        # a late bar for every share on the 18th: the next run removes that closure
        with conn.cursor() as cur:
            cur.executemany("insert into price_bars (company_id, symbol, date, close, provider) values (%s, 'x', %s, 100, 'test')",
                            [(cid, D(2026, 2, 18)) for cid in regular])
        conn.commit()
        EC.run(conn, today=D(2026, 3, 13), only="XKRX")
        days = [r["day"] for r in conn.execute("select day from exchange_closures where mic = 'XKRX' and source = 'learned' order by day")]
        assert days == [D(2026, 2, 16), D(2026, 2, 17)]
    M.set_learned()
    with connect() as conn:
        assert M.load_learned(conn) and not M.is_trading_day("XKRX", D(2026, 2, 16))


def test_exchange_calendar_api():
    from fastapi.testclient import TestClient

    from app.main import app
    client = TestClient(app)
    r = client.get("/v1/exchanges").json()
    assert {"XKRX", "XHKG", "XSAU", "XTAE", "XTAL"} <= {x["mic"] for x in r}
    c = client.get("/v1/exchanges/xlis/calendar?year=2026").json()
    assert c["mic"] == "XLIS" and {"date": "2026-12-24", "close": "13:05"} in c["early_closes"]
    assert all(x["source"] in ("rule", "special", "learned", "pattern") and x["source_text"] for x in c["closed"])
    f = client.get("/v1/exchanges/XBUC/calendar?year=2026").json()
    assert f["known"] is False and f["time_zone"] == "Europe/Bucharest" and f["notes"]
    assert client.get("/v1/exchanges/x-y/calendar").status_code == 422
    assert datetime.now(UTC).year == client.get("/v1/exchanges/XSAU/calendar").json()["year"]
