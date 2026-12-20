"""Market sentiment (app/market_sentiment, app/routers/market_sentiment.py) and CFTC Commitments of Traders: rolling
percentiles, the components on synthetic prices, the contract rule, the job's storage and the API."""
import uuid
from datetime import UTC, date, timedelta

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import exports, freshness, worker
from app import market_sentiment as M
from app.db import connect
from app.main import app
from app.market_sentiment import cot as C

client = TestClient(app)


def test_rolling_percentile_excludes_itself_and_needs_history():
    s = pd.Series([1.0, 2.0, 3.0, 4.0, np.nan, 0.5])
    p = M.rolling_percentile(s, window=10, min_obs=3)
    assert p.iloc[:3].isna().all() and p.iloc[3] == 100.0 and np.isnan(p.iloc[4]) and p.iloc[5] == 0.0
    ties = M.rolling_percentile(pd.Series([1.0, 1.0, 1.0]), window=10, min_obs=2)
    assert ties.iloc[2] == 50.0


def test_bands():
    assert M.band(10) == ("Very pessimistic", "Sehr pessimistisch") and M.band(50)[0] == "Neutral" and M.band(99.9)[0] == "Very optimistic"
    assert M.band(None) is None


def _prices(days=900, n=40, drift=0.0005, seed=1):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2023-01-02", periods=days)
    rets = rng.normal(drift, 0.01, size=(days, n)) + rng.normal(0, 0.008, size=(days, 1))
    return pd.DataFrame(100 * np.exp(np.cumsum(rets, axis=0)), index=idx, columns=[f"c{i}" for i in range(n)])


def test_components_on_synthetic_prices():
    px = _prices()
    level = M.composite(px)
    yields = pd.Series(np.linspace(4.0, 4.5, len(px)), index=px.index)
    raw = M.raw_components(px, level, yields, None, None)
    sc = M.scores(raw)
    s = sc["score"].dropna()
    assert len(s) > 300 and s.between(0, 100).all()
    n = sc.loc[s.index, "n"]
    assert n.min() >= 3 and n.max() == 5                            # no news and no positioning here
    assert raw["breadth"].dropna().between(0, 1).all() and raw["highs_lows"].dropna().between(-1, 1).all()


def test_a_crash_scores_low_and_a_rally_high():
    px = _prices(drift=0.0)
    crash = px.copy()
    crash.iloc[-30:] = crash.iloc[-30:].mul(np.linspace(1, 0.7, 30), axis=0)
    rally = px.copy()
    rally.iloc[-30:] = rally.iloc[-30:].mul(np.linspace(1, 1.25, 30), axis=0)
    low = M.scores(M.raw_components(crash, M.composite(crash), None, None, None))["score"].iloc[-1]
    high = M.scores(M.raw_components(rally, M.composite(rally), None, None, None))["score"].iloc[-1]
    assert low < 25 and high > 65


def test_fewer_than_three_components_give_no_score():
    raw = pd.DataFrame({"breadth": np.arange(400.0), "momentum": np.arange(400.0)}, index=pd.bdate_range("2024-01-01", periods=400))
    assert M.scores(raw)["score"].isna().all()


def test_news_and_positioning_series():
    rows = [(date(2026, 12, 1) + timedelta(days=i), 2.0, 10) for i in range(5)]
    s = M.news_series(rows)
    assert np.isnan(s.iloc[0]) and s.iloc[2] == pytest.approx(0.2)    # 20 headlines from the third day
    p = M.positioning_series([(date(2026, 12, 8), 100.0, 1000.0)])
    assert list(p.index) == [pd.Timestamp("2026-12-11")] and p.iloc[0] == 0.1   # Tuesday's report on Friday


def test_cot_release_day_moves_to_monday_in_holiday_weeks():
    assert M.cot_release_day(date(2026, 12, 8)) == date(2026, 12, 11)          # ordinary week: Friday
    assert M.cot_release_day(date(2026, 11, 24)) == date(2026, 11, 30)         # Thanksgiving (Thu 26 Nov): Monday
    assert M.cot_release_day(date(2026, 12, 22)) == date(2026, 12, 28)         # Christmas (Fri 25 Dec): Monday
    assert M.cot_release_day(date(2024, 1, 16)) == date(2024, 1, 22)           # MLK day (Mon 15 Jan) in the week: Monday
    assert M.cot_release_day(date(2026, 6, 16)) == date(2026, 6, 22)           # Juneteenth (Fri 19 Jun)
    assert date(2027, 12, 31) in M.us_federal_holidays(2027)                    # New Year 2028 on a Saturday


def test_news_after_the_close_counts_for_the_next_trading_day():
    from datetime import datetime

    from app import market_calendar as cal
    cal_off = cal.ensure_learned  # rules only, no database lookup in this unit test
    try:
        cal.ensure_learned = lambda *a, **k: None
        rows = [(datetime(2026, 12, 11, 20, 0, tzinfo=UTC), 1.0, 1),    # Friday 15:00 New York: Friday
                (datetime(2026, 12, 11, 22, 0, tzinfo=UTC), 2.0, 1),    # Friday 17:00 New York, after the close: Monday
                (datetime(2026, 12, 12, 12, 0, tzinfo=UTC), 3.0, 1),    # Saturday: Monday
                (datetime(2026, 12, 25, 15, 0, tzinfo=UTC), 4.0, 1)]    # Christmas: the next trading day
        got = M.session_days(rows, "XNYS")
    finally:
        cal.ensure_learned = cal_off
    assert got == [(date(2026, 12, 11), 1.0, 1.0), (date(2026, 12, 14), 5.0, 2.0), (date(2026, 12, 28), 4.0, 1.0)]


# ---------------------------------------------------------------- CFTC

def _row(code, name, sub, oi, long_=10, short=4, group="FINANCIAL INSTRUMENTS"):
    return {"cftc_contract_market_code": code, "market_and_exchange_names": name, "commodity_group_name": group,
            "commodity_subgroup_name": sub, "open_interest_all": str(oi), "noncomm_positions_long_all": str(long_),
            "noncomm_positions_short_all": str(short), "report_date_as_yyyy_mm_dd": "2026-12-08T00:00:00.000"}


def test_contract_rule():
    rows = [_row("13874+", "S&P 500 Consolidated - CHICAGO MERCANTILE EXCHANGE", "STOCK INDICES", 2_195_333),
            _row("13874W", "ADJUSTED INT RATE S&P 500 TOTL - CHICAGO MERCANTILE EXCHANGE", "STOCK INDICES", 1_176_317),
            _row("43874A", "S&P 500 ANNUAL DIVIDEND INDEX - CHICAGO MERCANTILE EXCHANGE", "STOCK INDICES", 424_366),
            _row("239747", "MICRO E-MINI RUSSELL 2000 INDX - CHICAGO MERCANTILE EXCHANGE", "STOCK INDICES", 92_067),
            _row("13874A", "E-MINI S&P 500 - CHICAGO MERCANTILE EXCHANGE", None, 2_156_509),
            _row("244042", "MSCI EM INDEX - ICE FUTURES U.S.", "STOCK INDICES", 1_107_675),
            _row("067651", "WTI-PHYSICAL - NEW YORK MERCANTILE EXCHANGE", "PETROLEUM AND PRODUCTS", 1_859_819, group="NATURAL RESOURCES"),
            _row("06765A", "CRUDE OIL, LIGHT SWEET - ICE", "PETROLEUM AND PRODUCTS", 500_000, group="NATURAL RESOURCES"),
            _row("099741", "EURO FX - CHICAGO MERCANTILE EXCHANGE", "CURRENCY", 911_914)]
    by = {m["code"]: m for m in C.choose(rows)}
    assert by["13874+"]["tracked"] and by["13874+"]["region"] == "US" and by["13874+"]["category"] == "equity_index"
    assert not by["13874W"]["tracked"] and not by["43874A"]["tracked"] and not by["239747"]["tracked"]
    assert by["13874A"]["category"] == "other" and not by["13874A"]["tracked"]       # counted in the consolidated row
    assert by["244042"]["tracked"] and by["244042"]["region"] is None
    assert by["067651"]["tracked"] and not by["06765A"]["tracked"] and by["067651"]["category"] == "energy"
    assert by["099741"]["category"] == "fx"


def test_parse_row_and_percentile():
    p = C.parse_row(_row("13874+", "S&P", "STOCK INDICES", 1000, long_=300, short=100))
    assert p["net_spec"] == 200 and p["net_spec_share"] == 0.2 and p["report_date"] == date(2026, 12, 8)
    assert C.percentile_3y([0.1] * 51, 0.2) is None
    assert C.percentile_3y([0.0] * 100 + [0.5] * 100, 0.2) == 50.0


# ---------------------------------------------------------------- storage and API

@pytest.fixture
def stored():
    region = "EU"
    px = _prices(days=700)
    raw = M.raw_components(px, M.composite(px), None, None, None)
    pct = M.scores(raw)
    code = f"T{uuid.uuid4().hex[:6]}"
    with connect() as c:
        c.execute("delete from market_sentiment where region = %s", (region,))
        n = M.store(c, region, raw, pct, {"level": "composite", "breadth": "price_bars", "members": 40})
        c.execute("""insert into cot_markets (code, name, category, region, tracked, open_interest) values (%s, 'TEST INDEX - CME', 'equity_index', 'US', true, 100)""", (code,))
        for i in range(60):
            c.execute("""insert into cot_positions (code, report_date, open_interest, noncomm_long, noncomm_short, net_spec, net_spec_share)
                         values (%s, %s, 100, %s, 10, %s, %s)""", (code, date(2026, 12, 8) - timedelta(weeks=59 - i), 10 + i, i, i / 100))
        c.commit()
    yield n, code
    with connect() as c:
        c.execute("delete from market_sentiment where region = %s", (region,))
        c.execute("delete from cot_markets where code = %s", (code,))
        c.commit()


def test_sentiment_api(stored):
    n, _ = stored
    assert n > 100
    r = client.get("/v1/market/sentiment?region=EU").json()
    assert 0 <= r["score"] <= 100 and r["label"] and r["name"] == "Market sentiment"
    comps = {c["key"]: c for c in r["components"]}
    assert comps["volatility"]["inverted"] and not comps["news"]["available"] and comps["breadth"]["available"]
    assert r["sources"]["level"] == "composite"
    h = client.get("/v1/market/sentiment/history?region=EU&from=2000-01-01&components=true").json()
    assert len(h["items"]) == n and "breadth" in h["items"][-1]["components"]
    assert client.get("/v1/market/sentiment?region=XX").status_code == 404
    de = client.get("/v1/market/sentiment?region=DE", headers={"Accept-Language": "de"}).json()
    assert de["region"] == "DE"


def test_cot_api(stored):
    _, code = stored
    items = {i["code"]: i for i in client.get("/v1/market/cot?category=equity_index").json()["items"]}
    mine = items[code]
    assert mine["net_speculative"] == 59 and mine["change_week"] == 1 and mine["percentile_3y"] == 100.0
    h = client.get(f"/v1/market/cot/{code}/history?from=2020-01-01").json()
    assert len(h["items"]) == 60
    assert client.get("/v1/market/cot?category=nope").status_code == 422


def test_wiring():
    assert "market_sentiment" in exports.EXCLUDED_TABLES
    assert "cot_positions" not in exports.EXCLUDED_TABLES and "cot_markets" not in exports.EXCLUDED_TABLES
    assert worker.JOBS["cot"].module == "app.market_sentiment.cot" and worker.module_exists("app.market_sentiment.cot")
    assert {"cot", "market_sentiment"} <= set(freshness.BY_KEY)


def test_prices_slot_ends_with_the_sentiment_index(monkeypatch):
    from datetime import UTC, datetime
    ran = []
    monkeypatch.setattr(worker, "run_job", lambda name: ran.append(name) or True)
    monkeypatch.setattr(worker, "last_price_run", lambda: None)
    monkeypatch.setenv("PRICES_MICS", "XETR,XNYS")
    assert worker.prices_slot(datetime(2026, 12, 14, 22, 30, tzinfo=UTC), datetime(2026, 12, 11, 22, 30, tzinfo=UTC))
    # the sentiment index reads the breadth of the market overview and the day's moves: last in the slot
    assert ran == ["prices", "index_levels", "exchange_closures", "market_overview", "price_moves", "market_sentiment"]


def test_breadth_is_one_method_over_the_whole_history():
    """A market_breadth table that starts within the history is not spliced onto the members' bars (a level shift where
    the table begins): then price_bars give every day."""
    px = _prices(days=400)
    own_b, own_hl = M.breadth_from_prices(px)
    recent = px.index[-100:]
    table = (pd.Series(0.123, index=recent), pd.Series(-0.05, index=recent))   # rows of market_breadth, recent only
    raw = M.raw_components(px, M.composite(px), None, None, None, table)
    assert np.allclose(raw["breadth"], own_b, equal_nan=True) and np.allclose(raw["highs_lows"], own_hl, equal_nan=True)
    assert not M.covers_history(table[0], px.index) and M.covers_history(pd.Series(0.5, index=px.index[30:]), px.index)
    full = (pd.Series(0.5, index=px.index), pd.Series(0.0, index=px.index))      # a table with the whole history
    assert (M.raw_components(px, M.composite(px), None, None, None, full)["breadth"] == 0.5).all()


def test_member_closes_come_from_the_own_provider_only():
    """Bars of a second provider for the same company (another listing, another currency) never mix into the frame."""
    tag = uuid.uuid4().hex[:8]
    region, code = f"Q{tag[:4]}", f"MS{tag}"
    with connect() as c:
        cid = c.execute("insert into companies (slug, name, country_code) values (%s, %s, 'US') returning id::text",
                        (f"ms-prov-{tag}", f"MS Provider {tag}")).fetchone()["id"]
        c.execute("insert into indices (code, name, region, sort_order) values (%s, %s, %s, 1)", (code, f"MS index {tag}", region))
        c.execute("""insert into index_members (index_code, company_id, name_as_listed, match_method, as_of)
                     values (%s, %s, 'x', 'created', current_date)""", (code, cid))
        c.execute("insert into price_symbols (company_id, symbol, provider, status) values (%s, 'MSP', 'own', 'ok')", (cid,))
        today = date.today()
        for i in range(5):
            d = today - timedelta(days=i + 1)
            c.execute("insert into price_bars (company_id, symbol, date, close, provider) values (%s, 'MSP', %s, 100, 'own')", (cid, d))
            c.execute("insert into price_bars (company_id, symbol, date, close, provider) values (%s, 'MSP.X', %s, 9999, 'other')", (cid, d))
        c.commit()
        try:
            data = M.load_region(c, M.Region(region, ("t", "t"), (region,), code, (), False, "XNYS"), today)
            assert not data["px"].empty and (data["px"][cid] == 100).all()
        finally:
            c.rollback()
            c.execute("delete from price_bars where company_id = %s", (cid,))
            c.execute("delete from price_symbols where company_id = %s", (cid,))
            c.execute("delete from index_members where index_code = %s", (code,))
            c.execute("delete from indices where code = %s", (code,))
            c.execute("delete from companies where id = %s", (cid,))
            c.commit()
