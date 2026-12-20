"""Scores, screener, industry peers and KPI history. Formulas: """
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routers.kpis import cagr
from app.scores.models import altman, beneish, classify, piotroski, quality

client = TestClient(app)

PREV = {"total_assets": 1000.0, "net_income": 50.0, "operating_cash_flow": 60.0, "noncurrent_borrowings": 300.0,
        "total_current_assets": 400.0, "total_current_liabilities": 250.0, "shares_weighted_basic": 100.0,
        "revenue": 800.0, "gross_profit": 240.0}
CUR = {"total_assets": 1100.0, "net_income": 80.0, "operating_cash_flow": 120.0, "noncurrent_borrowings": 280.0,
       "total_current_assets": 480.0, "total_current_liabilities": 260.0, "shares_weighted_basic": 100.0,
       "revenue": 1000.0, "gross_profit": 320.0}


def test_piotroski_all_nine_signals_pass():
    r = piotroski(CUR, PREV, {"total_assets": 950.0})
    assert r["value"] == 9.0 and r["zone"] == "strong" and r["n_inputs"] == 9


def test_piotroski_needs_seven_signals():
    r = piotroski({"net_income": 1.0, "total_assets": 10.0}, None)
    assert r["value"] is None and "fewer than 7" in r["details"]["note"]


def test_piotroski_dilution_fails_signal():
    cur = {**CUR, "shares_weighted_basic": 110.0}
    r = piotroski(cur, PREV, {"total_assets": 950.0})
    assert r["value"] == 8.0
    assert next(s for s in r["details"]["signals"] if s["code"] == "no_dilution")["pass"] is False


def test_altman_double_prime_hand_checked():
    v = {"total_assets": 1000.0, "working_capital": 200.0, "retained_earnings": 300.0, "ebit": 100.0,
         "total_equity": 500.0, "total_liabilities": 500.0, "revenue": 1200.0}
    r = altman(v, manufacturing=False)
    # 6.56*0.2 + 3.26*0.3 + 6.72*0.1 + 1.05*1.0 = 1.312 + 0.978 + 0.672 + 1.05 = 4.012
    assert r["value"] == pytest.approx(4.012, abs=1e-6) and r["zone"] == "safe"


def test_altman_prime_manufacturing_hand_checked():
    v = {"total_assets": 1000.0, "working_capital": 100.0, "retained_earnings": 100.0, "ebit": 50.0,
         "total_equity": 300.0, "total_liabilities": 700.0, "revenue": 1000.0}
    r = altman(v, manufacturing=True)
    # 0.717*0.1 + 0.847*0.1 + 3.107*0.05 + 0.42*(300/700) + 0.998*1.0 = 1.4896...
    assert r["value"] == pytest.approx(0.0717 + 0.0847 + 0.15535 + 0.42 * 300 / 700 + 0.998, abs=1e-4)
    assert r["zone"] == "grey"


def test_altman_missing_input_is_none():
    r = altman({"total_assets": 1000.0}, manufacturing=False)
    assert r["value"] is None and r["details"]["missing"]


def test_beneish_neutral_company():
    base = {"trade_receivables": 100.0, "revenue": 1000.0, "gross_profit": 300.0, "total_current_assets": 400.0, "ppe": 300.0,
            "total_assets": 1000.0, "depreciation_amortisation": 50.0, "selling_general_admin": 100.0,
            "net_income": 50.0, "operating_cash_flow": 50.0, "total_liabilities": 500.0}
    r = beneish(dict(base), dict(base))
    # all indices 1, TATA 0: -4.84 + 0.92 + 0.528 + 0.404 + 0.892 + 0.115 - 0.172 - 0.327 = -2.48
    assert r["value"] == pytest.approx(-2.48, abs=1e-6) and r["zone"] == "unlikely manipulator"


def test_quality_score_bounds_and_pillars():
    years = {y: {"revenue": 1000.0, "operating_income": 200.0, "net_income": 150.0, "total_equity": 750.0, "total_assets": 1500.0,
                 "ebitda": 260.0, "net_debt": -100.0, "operating_cash_flow": 180.0, "capex": 30.0} for y in range(2020, 2026)}
    r = quality(years, 2025)
    assert 0 <= r["value"] <= 100 and r["n_inputs"] == 4
    assert r["value"] == pytest.approx(100.0)  # every component at its cap


def test_classify():
    assert classify("Insurance", "wikidata", "Q43183", set()) == (True, False)
    assert classify("Electronic Computers", "sic", "3571", set()) == (False, True)
    assert classify(None, None, None, {"insurance_revenue"})[0] is True


def test_cagr():
    pts = [(2020, 100.0), (2021, 110.0), (2022, 121.0), (2023, 133.1)]
    assert cagr(pts, 3).value == pytest.approx(0.10)
    assert cagr(pts, 5).value is None and cagr(pts, 5).null_reason
    assert cagr([(2020, -1.0), (2023, 5.0)], 3).value is None


def test_api_screener_filters_and_validation():
    r = client.get("/v1/screener", params=[("f", "piotroski_f:gte:7"), ("limit", "5")])
    assert r.status_code == 200
    d = r.json()
    assert d["total"] >= 1 and all(i["values"]["piotroski_f"] >= 7 for i in d["items"])
    assert client.get("/v1/screener", params={"f": "unknown:gt:1"}).status_code == 422
    assert client.get("/v1/screener", params={"f": "roe;drop table:gt:1"}).status_code == 422


def test_api_scores_kpis_peers():
    s = client.get("/v1/companies/asml-holding-n-v/scores").json()
    assert {x["score"] for x in s["scores"]} >= {"piotroski", "quality"}
    k = client.get("/v1/companies/asml-holding-n-v/kpis/revenue").json()
    years = [p["fiscal_year"] for p in k["points"]]
    assert years == sorted(years) and {c["years"] for c in k["cagr"]} == {3, 5, 10}
    p = client.get("/v1/companies/apple-inc/peers/industry").json()
    assert p["items"][0]["is_self"] and p["basis"] in ("sic2", "industry", "country")
    assert client.get("/v1/companies/asml-holding-n-v/kpis/not_a_metric").status_code == 404
