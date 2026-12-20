"""Beta, base rate and lift of the price moves (app/price_moves.py) and their scorecards (app/routers/price_moves.py)."""
import math
import random
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app import price_moves as pm
from app.main import app
from app.routers.price_moves import pooled_rates
from tests.api.test_price_moves import world  # noqa: F401 - the shared database fixture

client = TestClient(app)


def test_rolling_beta_recovers_a_planted_beta_and_shrinks_thin_data():
    rng = random.Random(7)
    b = [rng.gauss(0, 0.01) for _ in range(400)]
    r = [1.5 * x + rng.gauss(0, 0.004) for x in b]
    betas = pm.rolling_betas(r, b)
    assert betas[59] is None and betas[60] is not None          # 60 earlier pairs needed (bar 0..59)
    assert betas[399] == pytest.approx(1.5, abs=0.08)
    # noisy and short: pulled towards 1
    noisy = [0.5 * x + rng.gauss(0, 0.05) for x in b[:70]]
    raw = sum((x - sum(b[:69]) / 69) * (y - sum(noisy[:69]) / 69) for x, y in zip(b[:69], noisy[:69])) / sum((x - sum(b[:69]) / 69) ** 2 for x in b[:69])
    shrunk = pm.rolling_betas(noisy, b[:70])[69]
    assert abs(shrunk - 1) < abs(raw - 1)
    assert pm.shrink_beta(2.0, 0.0) == 2.0 and pm.shrink_beta(2.0, 0.25) == pytest.approx(1.5)
    # gaps and missing benchmark values are skipped, the bar itself is never in its own window
    r2, b2 = [None, *r[1:]], [None, *b[1:]]
    assert pm.rolling_betas(r2, b2)[61] is not None and pm.rolling_betas(r2, b2)[60] is None


def test_beta_uses_only_returns_over_the_same_two_days():
    """A missing index level (index holiday, level not loaded yet) must not pair a one-day share return with a two-day
    index return in the beta; the excess of that day still uses the stale level."""
    from datetime import date, timedelta

    d0 = date(2026, 1, 5)
    days = [d0 + timedelta(days=i) for i in range(6)]
    levels = [(d, 100.0 + i) for i, d in enumerate(days) if i != 3]           # no level on day 3
    assert pm.benchmark_returns(days, levels)[3] is not None                  # stale level stands in for the excess
    exact = pm.benchmark_returns(days, levels, max_stale=0)
    assert exact[3] is None and exact[4] is None and exact[2] is not None     # both pairs touching day 3 are left out
    # Deutsche Börse 2026: a defensive share whose OLS beta against the DAX is genuinely low (the exchange gains on
    # turbulent days); shrinkage with a small standard error moves it only a little towards 1
    assert pm.shrink_beta(0.186, 0.084 ** 2) == pytest.approx(0.208, abs=0.002)


def test_day_stats_with_beta():
    rets = [None] + [0.01] * 5
    brets = [None] + [0.01] * 5
    plain = pm.day_stats(rets, brets)
    assert plain[1].excess == pytest.approx(0.0) and plain[1].beta == 1.0 and plain[0].beta is None
    with_beta = pm.day_stats(rets, brets, [None, 2.0, None, 0.5, 2.0, 2.0])
    assert with_beta[1].excess == pytest.approx(-0.01) and with_beta[1].beta == 2.0
    assert with_beta[2].excess == pytest.approx(0.0) and with_beta[2].beta == 1.0      # no estimate: beta 1
    assert pm.day_stats([None, 0.02], [None, None], [None, 2.0])[1].beta is None     # no benchmark: raw return


def test_risk_ratio_by_hand():
    rr = pm.risk_ratio(30, 50, 40, 200)            # 0.6 / 0.2 = 3
    assert rr["lift"] == pytest.approx(3.0)
    se = math.sqrt(1 / 30 - 1 / 50 + 1 / 40 - 1 / 200)
    assert rr["ci_low"] == pytest.approx(3 * math.exp(-1.959964 * se)) and rr["ci_high"] == pytest.approx(3 * math.exp(1.959964 * se))
    zero = pm.risk_ratio(0, 5, 10, 100)              # Haldane: finite, wide
    assert 0 < zero["lift"] < 1 and zero["ci_high"] > 1
    assert pm.risk_ratio(1, 0, 1, 10) is None


def test_mantel_haenszel_by_hand_and_against_simpson():
    # one stratum: equals the crude ratio
    one = pm.mh_risk_ratio([(30, 50, 40, 200)])
    assert one["lift"] == pytest.approx(3.0)
    # two companies with very different base rates, each with lift 2; pooled counts would mislead, MH does not
    strata = [(9, 10, 225, 500), (2, 10, 5, 50)]       # 0.9/0.45 = 2 and 0.2/0.1 = 2
    mh = pm.mh_risk_ratio(strata)
    assert mh["lift"] == pytest.approx(2.0) and mh["ci_low"] < 2 < mh["ci_high"]
    crude = (11 / 20) / (230 / 550)
    assert abs(crude - 2.0) > 0.5
    assert pm.mh_risk_ratio([(0, 0, 0, 0)]) is None


def test_wilson_and_summary():
    lo, hi = pm.wilson(10, 100)
    assert lo == pytest.approx(0.0552, abs=1e-3) and hi == pytest.approx(0.1744, abs=1e-3)
    assert pm.wilson(0, 0) is None
    s = pm.rates_summary(10, 6, 200, 40)
    assert s["base_rate"] == 0.2 and s["news_given_move"] == 0.6 and s["lift"] == pytest.approx(3.0) and s["lift_significant"]
    empty = pooled_rates([])
    assert empty["companies"] == 0 and empty["lift"] is None and empty["base_rate"] is None


def test_news_rates_and_routine_follow_up():
    D = pm.Day
    days = [D(None, None, None, None, None), D(0.01, 0, 0.01, 0.01, 0.02), D(0.05, 0, 0.05, 0.01, 0.02),
            D(0.0, 0, 0.0, 0.01, 0.02), D(0.0, 0, 0.0, 0.01, 0.02), D(0.0, 0, 0.0, 0.01, 0.02)]
    vr = {"id": "v", "event_type": "voting_rights", "published_at": datetime(2026, 1, 1, tzinfo=UTC)}
    ok = {"id": "o", "event_type": "earnings", "published_at": datetime(2026, 1, 2, tzinfo=UTC)}
    buckets = [[], [vr], [], [ok], [], []]
    r = pm.news_rates(days, buckets)
    # day 2 is the move (news window: day 1 = routine only); day 3 and day 4 see the earnings headline (same day, day before)
    assert r == {"move_days": 1, "move_news_days": 0, "base_days": 4, "base_news_days": 2}
    assert pm.news_rates(days, buckets, routine=())["move_news_days"] == 1
    # reporting days (a results release on the bar or the bar before) count on neither side: here the move day 2 and the
    # days 3 and 4 around a release on day 3
    assert pm.news_rates(days, buckets, skip={2, 3, 4}) == {"move_days": 0, "move_news_days": 0, "base_days": 2, "base_news_days": 0}
    inv = {"id": "i", "event_type": "investor_event", "published_at": datetime(2026, 1, 2, tzinfo=UTC)}
    assert pm.news_rates(days, [[], [], [], [inv], [], []])["base_news_days"] == 0           # investor dates are routine
    # the follow-up of a silent move skips the voting-rights notice and finds the earnings headline after 1 day
    f = pm.followup([[], [], [], [vr], [ok], []], 2, None)
    assert f["later_news_id"] == "o" and f["later_lag_days"] == 2 and f["followup_1d"] is False and f["followup_3d"] is True


def test_settings(monkeypatch):
    monkeypatch.setenv("PRICE_MOVES_BETA", "off")
    assert not pm.beta_enabled()
    monkeypatch.setenv("PRICE_MOVES_BETA", "auto")
    assert pm.beta_enabled()
    monkeypatch.setenv("PRICE_MOVES_ROUTINE_TYPES", "voting_rights, product")
    assert pm.routine_types() == ("voting_rights", "product")


def test_job_with_beta_and_scorecards(world, monkeypatch):  # noqa: F811
    monkeypatch.setenv("PRICE_MOVES_BETA", "auto")
    conn, cid, slug, code, dates = world["conn"], world["cid"], world["slug"], world["code"], world["dates"]
    pm.run(conn, slug=slug, levels=False, history_days=400)
    e = conn.execute("select excess_ret::float8 as x, beta::float8 as b from price_move_events where company_id = %s and date = %s",
                     (cid, dates[70])).fetchone()
    # quiet days: the share moves 0.4 % when the index moves 0.1 %: beta 4 (hardly shrunk, the fit is exact)
    assert e["b"] == pytest.approx(4.0, abs=0.05) and e["x"] == pytest.approx(0.06 + e["b"] * 0.001, abs=1e-5)
    st = conn.execute("select * from price_move_state where company_id = %s", (cid,)).fetchone()
    assert 1.0 < st["beta"] < 4.0          # at the last bar the planted moves (one of them with the market) are in the window
    assert st["move_days"] >= 3 and st["base_days"] > 20 and st["base_news_days"] >= 1
    sc = client.get(f"/v1/companies/{slug}/price-moves/scorecard").json()
    assert sc["beta_enabled"] and sc["beta"] == pytest.approx(st["beta"]) and sc["benchmark"] == code
    nr = sc["news_rates"]
    assert nr["move_days"] == st["move_days"] and nr["base_rate"] == pytest.approx(st["base_news_days"] / st["base_days"])
    assert nr["lift"] is not None and len(nr["lift_ci"]) == 2 and nr["note"]
    assert sc["all"]["moves"] >= 3
    m = client.get(f"/v1/market/moves/scorecard?index={code}&days=365").json()
    assert m["news_rates"]["companies"] == 1 and m["news_rates"]["lift"] == pytest.approx(nr["lift"], rel=0.2)
    moves = client.get(f"/v1/companies/{slug}/price-moves").json()
    assert moves["events"][0]["beta"] is not None and "beta" in moves["method"].lower()
    de = client.get(f"/v1/companies/{slug}/price-moves/scorecard?lang=de").json()
    assert "Basisrate" in de["news_rates"]["note"]
    assert client.get("/v1/companies/does-not-exist-xyz/price-moves/scorecard").status_code == 404
