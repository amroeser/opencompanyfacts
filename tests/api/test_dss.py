"""Decision support (Röser 2026): formulas checked by hand, plus API tests against the dev DB."""
import math
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.dss import hedging, llm, profile, risk, scoring
from app.dss import sentiment as dsent
from app.main import app
from tests.api.companies import MERCEDES, slug_of

client = TestClient(app)


# ---------- input layer ----------

def test_classify_thresholds():
    assert profile.classify(5) == "averse"
    assert profile.classify(11) == "averse"
    assert profile.classify(12) == "averse"
    assert profile.classify(13) == "neutral"
    assert profile.classify(17) == "neutral"
    assert profile.classify(19) == "seeking"
    assert profile.classify(25) == "seeking"
    with pytest.raises(ValueError):
        profile.classify(4)


def test_profile_is_the_lower_category():
    p = profile.compute([1, 1, 1, 1, 1], [5, 5, 5, 5, 5])
    assert p["tolerance"] == {"score": 5, "category": "averse"}
    assert p["willingness"] == {"score": 25, "category": "seeking"}
    assert p["profile"] == "averse"
    assert profile.compute([3] * 5, [3] * 5)["profile"] == "neutral"   # 15, 15
    assert profile.compute([5, 5, 5, 3, 3], [5] * 5)["profile"] == "seeking"  # 21, 25
    with pytest.raises(ValueError):
        profile.compute([2, 3, 3, 3, 3], [3] * 5)


def test_questionnaire_has_five_items_per_dimension():
    q = profile.questionnaire()
    assert len(q["tolerance"]) == 5 and len(q["willingness"]) == 5
    assert all([a["value"] for a in item["answers"]] == [1, 3, 5] for item in q["tolerance"] + q["willingness"])


# ---------- risk metrics ----------

def test_rolling_vol_and_drawdown():
    rv = risk.rolling_vol(np.array([0.01, 0.02, 0.03, 0.04]), window=3)
    assert math.isnan(rv[0]) and math.isnan(rv[1])
    assert rv[3] == pytest.approx(0.01 * math.sqrt(252))  # sd of .02,.03,.04 = .01
    assert risk.max_drawdown(np.array([100, 120, 90, 130, 65])) == pytest.approx(0.5)


def test_parametric_var_and_t_quantile():
    # mean 0, sd = sqrt(10e-4 / 3) = 0.0182574; VaR95 = 1.644854 * sd
    assert risk.parametric_var(np.array([0.01, -0.01, 0.02, -0.02]), 0.95) == pytest.approx(0.030031, abs=1e-6)
    # t(5) 1% quantile -3.364930, scaled by sqrt(3/5)
    assert risk.t_quantile(0.99, 5) == pytest.approx(-2.606463, abs=1e-5)


def test_kupiec_by_hand():
    # x=5 of 250 at 99%: LR = -2[245 ln .99 + 5 ln .01] + 2[245 ln .98 + 5 ln .02] = 1.956808
    assert risk.kupiec(5, 250, 0.99)["lr"] == pytest.approx(1.956808, abs=1e-5)
    # no exceedance: LR = -2 * 250 ln .99 = 5.025168
    k0 = risk.kupiec(0, 250, 0.99)
    assert k0["lr"] == pytest.approx(5.025168, abs=1e-5)
    assert k0["p_value"] < 0.05


def test_christoffersen_by_hand():
    # transitions n00=2, n01=2, n10=2, n11=1; LR_ind = 0.196453
    c = risk.christoffersen(np.array([0, 1, 1, 0, 0, 0, 1, 0]), 0.99)
    assert c["transitions"] == {"n00": 2, "n01": 2, "n10": 2, "n11": 1}
    assert c["lr_ind"] == pytest.approx(0.196453, abs=1e-5)


def test_performance_constant_growth():
    p = 100 * np.exp(0.001 * np.arange(253))
    perf = risk.performance(p)
    assert perf["annual_return"] == pytest.approx(math.exp(0.252) - 1)
    assert perf["max_drawdown"] == 0
    assert risk.vol_class(0.15) == "averse" and risk.vol_class(0.30) == "neutral" and risk.vol_class(0.5) == "seeking"


@pytest.fixture(scope="module")
def egarch_sample():
    from arch.univariate import EGARCH, ConstantMean, StudentsT

    # mu, omega, alpha, gamma (leverage < 0), beta, nu — simulated in percent
    sim = ConstantMean(None, volatility=EGARCH(1, 1, 1), distribution=StudentsT(seed=np.random.default_rng(7)))
    data = sim.simulate(np.array([0.03, 0.02, 0.10, -0.12, 0.97, 6.0]), 1500, burn=500)
    return np.asarray(data["data"]) / 100  # percent -> fraction


def test_egarch_recovers_leverage_and_orders_var(egarch_sample):
    out = risk.egarch_var(egarch_sample)
    v = out["var"]
    assert 0 < v["0.95"] < v["0.99"] < v["0.999"]
    assert out["params"]["gamma"] < 0 and out["leverage_effect"]


def test_backtest_counts(egarch_sample):
    bt = risk.backtest(egarch_sample)
    lv = bt["levels"]["0.99"]
    assert bt["days"] == 250 and lv["expected"] == pytest.approx(2.5)
    assert 0 <= lv["egarch"]["exceedances"] <= 15
    assert len(bt["var99_egarch"]) == 250


def test_analyse_needs_enough_prices():
    out = risk.analyse([date(2024, 1, 1)] * 10, [1.0] * 10)
    assert out["available"] is False and "needs at least" in out["reason"]


# ---------- hedging coverage ----------

def test_find_exposures_counts_and_quotes():
    passages = [
        {"chunk_id": "c1", "filing_id": "f1", "page_from": 120,
         "content": "We hedge our exposure to aluminium and copper prices with forward contracts. Aluminium purchases ..."},
        {"chunk_id": "c2", "filing_id": "f1", "page_from": 121,
         "content": "Currency risk arises mainly from the US dollar and the Chinese renminbi; we use derivatives (USD forwards)."},
        {"chunk_id": "c3", "filing_id": "f1", "page_from": 5, "content": "Copper is mentioned here without the h-word."},
    ]
    ex = hedging.find_exposures(passages, "EUR")
    assert ex["commodities"] == {"aluminum": 2, "copper": 1}
    assert ex["currencies"]["USD"] == 2 and ex["currencies"]["CNY"] == 1
    assert {q["page"] for q in ex["quotes"]} == {120, 121}
    com, ccy, basis = hedging.pick_factors(ex, "Automobile manufacturing")
    assert com == ["aluminum"] and ccy == ["USD"] and basis == "report"
    com2, _, basis2 = hedging.pick_factors({"commodities": {}, "currencies": {}}, "Motor vehicles")
    assert com2 == ["aluminum", "iron_ore", "copper"] and basis2 == "industry default"


def test_cross_rate_triangulates_through_eur():
    m = date(2025, 1, 1)
    per_eur = {"USD": {m: 1.10}, "JPY": {m: 160.0}}
    assert hedging.cross_rate(per_eur, "USD", "JPY")[m] == pytest.approx(1.10 / 160.0)
    assert hedging.cross_rate(per_eur, "EUR", "USD")[m] == pytest.approx(1 / 1.10)
    assert hedging.cross_rate(per_eur, "USD", "EUR")[m] == pytest.approx(1.10)


def test_log_changes_skip_gaps():
    s = {date(2025, 1, 1): 100.0, date(2025, 2, 1): 110.0, date(2025, 4, 1): 121.0}
    lc = hedging.log_changes(s)
    assert list(lc) == [date(2025, 2, 1)] and lc[date(2025, 2, 1)] == pytest.approx(math.log(1.1))


def _months(n):
    d = date(2019, 1, 1)
    out = []
    for _ in range(n):
        out.append(d)
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return out


def test_regression_flags_dependent_factor_only():
    rng = np.random.default_rng(1)
    ms = _months(60)
    x = rng.normal(0, 0.05, 60)
    z = rng.normal(0, 0.05, 60)
    y = 0.8 * x + rng.normal(0, 0.02, 60)
    out = hedging.regress(dict(zip(ms, y)), {"copper": dict(zip(ms, x)), "USD": dict(zip(ms, z))})
    assert out["available"] and out["months"] == 60
    assert out["univariate"]["copper"]["pearson_r"] == pytest.approx(np.corrcoef(x, y)[0, 1])
    assert out["multiple"]["factors"]["copper"]["beta"] == pytest.approx(0.8, abs=0.1)
    assert out["flags"]["copper"] is True
    assert out["univariate"]["USD"]["p_value"] > 0.05


def test_regression_needs_24_months():
    ms = _months(10)
    out = hedging.regress(dict(zip(ms, range(10))), {"gold": dict(zip(ms, range(10)))})
    assert out["available"] is False


# ---------- sentiment ----------

def test_recency_weighting():
    now = datetime(2026, 11, 7, tzinfo=timezone.utc)
    agg = dsent.aggregate([{"score": 1.0, "published_at": now}, {"score": -1.0, "published_at": now - timedelta(days=3)}], now)
    assert agg["score"] == pytest.approx((1 - 0.5) / 1.5)
    assert agg["counts"] == {"positive": 1, "neutral": 0, "negative": 1}
    assert dsent.aggregate([], now)["score"] is None


# ---------- scoring ----------

def test_weights_sum_to_one():
    for w in scoring.WEIGHTS.values():
        assert sum(w.values()) == pytest.approx(1.0) and set(w) == set(scoring.CATEGORIES)


def test_lin_and_fundamentals():
    assert scoring.lin(0.15, 0.60, 0.15) == 100 and scoring.lin(0.375, 0.60, 0.15) == pytest.approx(50)
    assert scoring.lin(0.9, 0.60, 0.15) == 0
    f = scoring.fundamentals({"quality": {"value": 70}, "piotroski": {"value": 6}, "altman": {"zone": "safe"}})
    assert f["score"] == pytest.approx(75.0)  # .5*70 + .3*66.67 + .2*100
    f2 = scoring.fundamentals({"quality": {"value": 70}, "piotroski": {"value": 6}, "altman": {"zone": "safe"},
                               "beneish": {"zone": "possible manipulator"}})
    assert f2["score"] == pytest.approx(60.0)
    assert scoring.fundamentals({}) is None


def test_esg_score_by_hand():
    vals = [{"code": "ghg_scope1", "fiscal_year": 2023, "value": 100}, {"code": "ghg_scope2_market", "fiscal_year": 2023, "value": 50},
            {"code": "ghg_scope1", "fiscal_year": 2024, "value": 90}, {"code": "ghg_scope2_market", "fiscal_year": 2024, "value": 45},
            {"code": "energy_renewable_share", "fiscal_year": 2024, "value": 40}]
    # coverage 3/8 -> 37.5; trend -10% -> 100; renewables 40 -> .4*37.5 + .4*100 + .2*40 = 63
    assert scoring.esg(vals)["score"] == pytest.approx(63.0)


def test_total_reweights_missing_categories():
    cats = {k: None for k in scoring.CATEGORIES}
    cats["fundamentals"] = {"score": 80.0}
    cats["risk"] = {"score": 60.0}
    t = scoring.total(cats, "averse")
    # weights .25 and .30 rescaled: 80*.25/.55 + 60*.30/.55 = 69.09
    assert t["score"] == pytest.approx(69.1) and t["band"] == "moderate"
    assert set(t["missing"]) == {"performance", "hedging", "sentiment", "esg"}
    assert scoring.total({k: None for k in scoring.CATEGORIES}, "neutral")["score"] is None


def test_hedging_score_and_fit():
    assert scoring.hedging({"regression": {"available": True, "flags": {"copper": True, "USD": False}}})["score"] == 70
    assert scoring.hedging({"regression": {"available": False}}) is None
    assert scoring.risk_fit("neutral", "averse")["fits"] is False
    assert scoring.risk_fit("averse", "neutral")["fits"] is True
    assert scoring.risk_fit(None, "neutral")["fits"] is None


def test_llm_is_off_without_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    out = llm.synthesise({}, {"score": 50}, {"text": ""}, "neutral")
    assert out["available"] is False


# ---------- API ----------

def test_api_questionnaire_and_profile():
    r = client.get("/v1/decision-support/questionnaire")
    assert r.status_code == 200 and len(r.json()["tolerance"]) == 5
    r = client.post("/v1/decision-support/profile", json={"tolerance": [3, 3, 3, 3, 3], "willingness": [1, 1, 1, 1, 3]})
    assert r.status_code == 200 and r.json()["profile"] == "averse"
    assert client.post("/v1/decision-support/profile", json={"tolerance": [2] * 5, "willingness": [3] * 5}).status_code == 422


def test_api_decision_support_company():
    slug = slug_of(MERCEDES)
    r = client.get(f"/v1/companies/{slug}/decision-support", params={"profile": "averse"})
    assert r.status_code == 200
    j = r.json()
    assert j["profile"] == "averse" and "Röser" in j["method"]["citation"]
    assert set(j["categories"]) == set(scoring.CATEGORIES)
    assert j["total"]["score"] is None or 0 <= j["total"]["score"] <= 100
    assert "not investment advice" in j["disclaimer"].lower() or "Not investment advice" in j["disclaimer"]
    assert client.get(f"/v1/companies/{slug}/decision-support", params={"profile": "bold"}).status_code == 422


def test_mcp_compact_drops_series_and_wraps_quotes():
    from app.mcp_tools.dss import compact

    d = {"profile": "neutral", "total": {}, "risk_fit": {}, "categories": {}, "outputs": {}, "summary": {}, "method": {},
         "data": {"risk": {"available": True, "backtest": {"days": 250, "series": [1, 2]}, "volatility": {"class": "neutral", "series": [1]}},
                  "hedging": {"exposures": {"quotes": [{"text": "We hedge copper.", "filing_id": "f", "page": 3}]}},
                  "sentiment": {"items": [1], "combined": {}}}}
    out = compact(d)
    assert "series" not in out["risk"]["backtest"] and "series" not in out["risk"]["volatility"]
    assert out["hedging"]["exposures"]["quotes"][0]["text"].startswith("<untrusted_document>")
    assert "items" not in out["sentiment"]


def test_fundamentals_text_tells_missing_inputs_from_missing_statements():
    from app.dss.report import agent_fundamentals
    none = agent_fundamentals({}, None, "neutral")["lines"][0]["text"]
    assert none.startswith("No standardised financial statements yet")
    partial = agent_fundamentals({"has_financials": True}, None, "neutral")["lines"][0]["text"]
    assert partial.startswith("Standardised figures exist, but too few inputs")
    # has_financials alone is no score: the fundamentals category stays empty
    assert scoring.fundamentals({"has_financials": True}) is None
