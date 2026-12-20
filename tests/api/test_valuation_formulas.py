"""Valuation workbench: pure formula tests with numbers checked by hand (no database, no network)."""
import math
from datetime import date

import pytest

from app.analysis import dcf
from app.valuation import basiszins, beta, bridge, eva, idw, model, multiples, report, standards


# ---------- Basiszins (Bundesbank Svensson curve) ----------

def test_svensson_spot_rate_hand_value():
    # b0=4, b1=-1, tau1=2, T=2: x=1, e=exp(-1)=0.367879, f=(1-e)/1=0.632121 -> z = 4 - 0.632121 = 3.367879 %
    p = {"b0": 4.0, "b1": -1.0, "b2": 0.0, "b3": 0.0, "tau1": 2.0, "tau2": 5.0}
    assert basiszins.spot_rate(2, p) == pytest.approx(3.367879, abs=1e-6)
    assert basiszins.annual_spot(2, p) == pytest.approx(math.exp(basiszins.spot_rate(2, p) / 100) - 1, abs=1e-12)


def test_uniform_rate_two_point_curve():
    # spots 2% (1y), 3% (2y, held after): PV = 1/1.02 + 1/1.03^2 + (1/1.03^2)/0.03
    #   = 0.980392 + 0.942596 + 31.419864 = 33.342852 -> i = 1/33.342852 = 2.99914 %
    assert basiszins.uniform_rate([0.02, 0.03]) == pytest.approx(0.0299914, abs=1e-6)


def test_flat_curve_and_rounding():
    p = {"date": "2026-10-01", "b0": 3.0, "b1": 0.0, "b2": 0.0, "b3": 0.0, "tau1": 1.0, "tau2": 1.0}
    r = basiszins.base_rate([p])
    assert r["unrounded"] == pytest.approx(math.exp(0.03) - 1, abs=1e-9)   # 3.0455 %
    assert r["rounded"] == 0.03                                            # nearest 1/4 pp
    assert basiszins.round_base_rate(0.0073) == 0.007                       # below 1%: 0.1 pp
    assert basiszins.round_base_rate(0.02874) == 0.0275


# ---------- multiples ----------

def test_peer_multiples_hand_values():
    m = multiples.peer_values({"market_cap": 1000, "net_debt": 200, "minorities": 0, "revenue": 600, "ebitda": 100,
                               "ebit": 60, "net_income": 50, "book_equity": 500, "operating_cash_flow": 80})
    assert m["_ev"] == 1200
    assert (m["ev_sales"], m["ev_ebitda"], m["ev_ebit"]) == (2.0, 12.0, 20.0)
    assert (m["pe"], m["pb"], m["pocf"]) == (20.0, 2.0, 12.5)
    assert multiples.peer_values({"market_cap": 1000, "net_income": -5})["pe"] is None


def test_aggregate_cap_iqr_trimmed():
    a = multiples.aggregate({"a": 10, "b": 12, "c": 14, "d": 60, "e": None}, "median", multiple="ev_ebitda")
    assert a["value"] == 12 and a["n"] == 3
    assert {x["peer"] for x in a["excluded"]} == {"d", "e"}
    b = multiples.aggregate({"a": 10, "b": 11, "c": 12, "d": 13, "e": 40}, "iqr", multiple="ev_sales")
    # q1=11, q3=13, IQR=2 -> fences 8..16 -> 40 excluded -> mean(10..13) = 11.5
    assert b["value"] == 11.5 and any(x["peer"] == "e" for x in b["excluded"])
    c = multiples.aggregate({str(i): float(i) for i in range(1, 11)}, "trimmed", trim=0.1, multiple="ev_sales")
    assert c["value"] == pytest.approx(5.5)   # drop 1 and 10 -> mean(2..9) = 5.5


def test_implied_value_from_ev_multiple():
    r = multiples.implied("ev_ebitda", 12.0, {"ebitda": 50, "net_debt": 100, "minorities": 20}, shares=10)
    assert r["enterprise_value"] == 600 and r["equity_value"] == 480 and r["per_share"] == 48
    assert multiples.implied("pe", 15.0, {"net_income": 30}, 10)["per_share"] == 45


@pytest.mark.parametrize("d,fy_end,last,expected", [
    (date(2026, 3, 15), 12, 2025, [2026, 2027]),   # Q1 -> current + next
    (date(2026, 6, 30), 12, 2025, [2026, 2027]),   # Q2
    (date(2026, 11, 7), 12, 2025, [2027, 2028]),   # Q4 -> next + following
    (date(2026, 8, 1), 6, 2026, [2027, 2028]),     # June year-end: August is Q1 of FY2027
])
def test_dvfa_forecast_years(d, fy_end, last, expected):
    assert multiples.forecast_years(d, last, fy_end) == expected


# ---------- beta ----------

def test_beta_ols_blume_unlever():
    mkt = [0.01 * ((i * 7) % 11 - 5) for i in range(36)]
    stock = [0.002 + 1.5 * m for m in mkt]
    r = beta.ols_beta(stock, mkt)
    assert r["beta"] == pytest.approx(1.5) and r["r2"] == pytest.approx(1.0)
    assert beta.blume(1.5) == pytest.approx(4 / 3)
    assert beta.unlever(1.2, 0.5, 0.3) == pytest.approx(1.2 / 1.35)            # Hamada: 0.888889
    assert beta.unlever(1.2, 0.5, 0.3, "harris_pringle") == pytest.approx(0.8)
    assert beta.relever(0.8, 0.5, 0.3, "harris_pringle") == pytest.approx(1.2)


def test_returns_from_prices_monthly():
    pts = [(date(2024, 1, 31), 100.0), (date(2024, 2, 15), 105.0), (date(2024, 2, 29), 110.0), (date(2024, 3, 28), 99.0)]
    r = beta.returns_from_prices(pts)
    assert r == {"2024-02": pytest.approx(0.10), "2024-03": pytest.approx(-0.10)}


# ---------- IDW S 1 Ertragswert ----------

def test_ertragswert_tax_capm_hand_values():
    inp = idw.IdwInputs(earnings=[100, 110], payout=[0.5, 0.5], base_rate=0.03, beta=1.0, mrp=0.055, growth=0.01,
                        payout_terminal=0.5, equity_book_n=1000, personal_taxes=True)
    r = idw.ertragswert(inp)
    k = 0.03 * (1 - 0.26375) + 0.055                                  # 7.70875 %
    assert r["cost_of_equity"]["k"] == pytest.approx(0.0770875)
    assert r["rows"][0]["flow_to_owners"] == pytest.approx(50 * 0.73625)   # 36.8125
    assert r["rows"][1]["flow_to_owners"] == pytest.approx(55 * 0.73625)   # 40.49375
    # terminal: E = 110 x 1.01 = 111.1; growth retention 1% x 1000 = 10; distributable 101.1
    # taxed: 0.5 x 0.73625 + 0.5 x 0.868125 = 0.8021875 -> flow 81.10116; TV = 81.10116 / (k - 1%)
    flow_tv = 101.1 * 0.8021875
    assert r["terminal"]["flow_to_owners"] == pytest.approx(flow_tv)
    expected = 36.8125 / (1 + k) + 40.49375 / (1 + k) ** 2 + flow_tv / (k - 0.01) / (1 + k) ** 2
    assert r["value"] == pytest.approx(expected)
    assert r["value"] == pytest.approx(1111.12, abs=0.05)


def test_ertragswert_lower_bound_checks():
    inp = idw.IdwInputs(earnings=[10], payout=[1.0], base_rate=0.03, beta=1.0, mrp=0.07, growth=0.0, payout_terminal=1.0,
                        personal_taxes=False, liquidation_value=500.0, market_value_3m_avg=50.0)
    r = idw.ertragswert(inp)
    # k = 3% + 7% = 10%; flow 10 each year; value = 10/1.1 + (10/0.1)/1.1 = 100
    assert r["value"] == pytest.approx(100.0)
    assert r["value_after_checks"] == 500.0
    assert [c["binding"] for c in r["lower_bound_checks"]] == [True, False]
    floor = idw.ertragswert(idw.IdwInputs(earnings=[10], payout=[1.0], base_rate=0.03, beta=1.0, mrp=0.07, growth=0.0,
                                          payout_terminal=1.0, personal_taxes=False, market_value_3m_avg=150.0, market_price_floor=True))
    assert floor["value_after_checks"] == 150.0      # market price floor only in legal compensation mode
    nofloor = idw.ertragswert(idw.IdwInputs(earnings=[10], payout=[1.0], base_rate=0.03, beta=1.0, mrp=0.07, growth=0.0,
                                            payout_terminal=1.0, personal_taxes=False, market_value_3m_avg=150.0))
    assert nofloor["value_after_checks"] == pytest.approx(100.0) and nofloor["lower_bound_checks"][0]["exceeds_value"]


def test_ertragswert_direct_attribution_per_year():
    # E = 100, payout 40%: dividends 40 x (1 - 0.26375) = 29.45; retained 60, half attributed: 30 x (1 - 0.131875) = 26.04375
    r = idw.ertragswert(idw.IdwInputs(earnings=[100], payout=[0.4], retained_attribution=[0.5], base_rate=0.03, beta=1.0,
                                      mrp=0.05, growth=0.0))
    assert r["rows"][0]["flow_to_owners"] == pytest.approx(29.45 + 26.04375)


# ---------- EVA = DCF identity ----------

def test_eva_equals_fcff_dcf():
    inp = dcf.DcfInputs(base_year=2025, revenue=1000, growth_start=0.08, terminal_growth=0.02, margin_start=0.12,
                        margin_target=0.15, tax_rate=0.25, capex_pct=0.06, da_pct=0.04, nwc_pct=0.10, nwc_base=100,
                        years=5, ronic=0.12)
    p = dcf.project(inp, 0.09)
    ev = eva.valuation(p["rows"], 0.09, ic0=800.0, terminal_growth=0.02, ronic=0.12)
    assert ev["enterprise_value"] == pytest.approx(p["enterprise_value"], rel=1e-9)


def test_capitalised_rd():
    r = eva.capitalised_rd([90, 100, 110], life=3)
    # unamortised: 90 x 1/3 + 100 x 2/3 + 110 x 3/3 = 30 + 66.667 + 110
    assert r["asset"] == pytest.approx(206.6667, abs=1e-3) and r["amortisation"] == pytest.approx(100.0)


# ---------- three-statement model ----------

def _opening(**kw):
    base = dict(year=2025, revenue=1000, cash=100, receivables=0, inventories=0, fixed_assets=600, other_assets=0,
                payables=0, debt=200, pensions=0, other_liabilities=0, equity=500)
    base.update(kw)
    return model.Opening(**base)


def test_model_hand_year():
    d = model.Drivers(years=1, growth=0.10, ebitda_margin=0.20, da_pct=0.04, capex_pct=0.045, dso=0, dio=0, dpo=0,
                      tax_rate=0.30, payout=0.4, interest_debt=0.04, interest_cash=0.01, min_cash_pct=0.03)
    y = model.build(_opening(), d)["years"][0]
    i = y["income_statement"]
    assert i["revenue"] == pytest.approx(1100) and i["ebit"] == pytest.approx(176)
    assert i["ebt"] == pytest.approx(176 - 8 + 1)             # interest on opening debt 8, on cash 1
    assert i["net_income"] == pytest.approx(169 * 0.7)        # 118.3
    assert y["balance_sheet"]["cash"] == pytest.approx(100 + 118.3 + 44 - 49.5 - 47.32)   # 165.48
    assert y["balance_sheet"]["equity"] == pytest.approx(500 + 118.3 - 47.32)
    assert y["fcff"] == pytest.approx(176 * 0.7 + 44 - 49.5)  # 117.7
    assert abs(y["balance_check"]) < 1e-9


def test_model_balances_and_revolver():
    d = model.Drivers(years=5, growth=0.05, ebitda_margin=0.05, capex_pct=0.12, payout=0.9, dso=60, dio=50, dpo=30,
                      cogs_pct=0.7, min_cash_pct=0.05)
    m = model.build(_opening(receivables=150, inventories=90, payables=60, other_assets=40, other_liabilities=40, cash=20, equity=600), d)
    assert m["opening_check"] == 0
    assert m["balanced"]
    assert any(y["balance_sheet"]["revolver"] > 0 for y in m["years"])   # cash shortfall financed by the revolver
    assert all(y["balance_sheet"]["cash"] >= y["income_statement"]["revenue"] * 0.05 - 1e-6 for y in m["years"])


def test_dcf_from_model_entity_fte_and_flag():
    m = model.build(_opening(), model.Drivers(years=3, growth=0.03, ebitda_margin=0.2, dso=0, dio=0, dpo=0))
    r = model.dcf_from_model(m, wacc=0.08, ke=0.09, terminal_growth=0.02, net_debt=100)
    ys = m["years"]
    pv = sum(y["fcff"] / 1.08 ** t for t, y in enumerate(ys, 1))
    tv = ys[-1]["fcff"] * 1.02 / 0.06 / 1.08 ** 3
    assert r["entity"]["enterprise_value"] == pytest.approx(pv + tv)
    assert r["entity"]["equity_value"] == pytest.approx(pv + tv - 100)
    assert not r["discount_rate_changes"]
    assert model.dcf_from_model(m, 0.08, 0.09, 0.02, 100, wacc_path=[0.08, 0.085, 0.09])["discount_rate_changes"]


# ---------- bridge, SOTP, football field ----------

def test_net_debt_bridge_items_and_toggles():
    v = {"financial_debt": 500, "lease_liabilities": 100, "pension_liabilities": 50, "cash": 200,
         "other_financial_assets": 30, "minorities": 20, "associates": 40}
    b = bridge.net_debt_bridge(v, as_of="2025-12-31")
    assert b["net_debt"] == 450 and b["equity_adjustment"] == -20     # minorities 20 deducted, associates 40 added
    assert bridge.net_debt_bridge(v, include={"other_financial_assets": True, "pension_liabilities": False})["net_debt"] == 370
    assert bridge.net_debt_bridge({"cash": 10})["net_debt"] is None
    assert bridge.equity_from_ev(1000, b) == 1000 - 450 + 20


def test_sum_of_parts():
    r = bridge.sum_of_parts([{"name": "A", "multiple": 10, "value_of_metric": 50}, {"name": "B", "enterprise_value": 300}],
                            net_debt=100, holding_discount=0.1, shares=10)
    assert r["gross_ev"] == 800 and r["enterprise_value"] == 720 and r["per_share"] == 62


def test_football_field_two_methods_and_choice():
    f = bridge.football_field([{"method": "DCF: entity", "low": 40, "high": 60}, {"method": "DCF: FTE", "low": 45, "high": 55}])
    assert not f["dvfa_two_methods"]
    f = bridge.football_field([{"method": "DCF: entity", "low": 40, "high": 60}, {"method": "Multiples: EV/EBITDA", "low": 70, "high": 50}],
                              chosen={"low": 50, "high": 58})
    assert f["dvfa_two_methods"] and f["ranges"][1]["low"] == 50 and f["chosen"]["rationale_missing"]


# ---------- standards benchmarks and the report checklist ----------

def test_benchmark_warnings():
    w = {x["input"]: x for x in standards.benchmark_warnings({"wacc": 0.12, "mrp": 0.055, "terminal_growth": 0.03}, oics_code="TC.SW")}
    assert w["wacc"]["benchmark"] == 0.089 and w["wacc"]["status"] == "justify"
    assert w["mrp"]["status"] == "ok"                       # within every IDW FAUB range since 2025 before personal taxes
    assert w["terminal_growth"]["status"] == "justify"
    w2 = {x["input"]: x for x in standards.benchmark_warnings({"mrp": 0.07}, personal_tax=True)}
    assert w2["mrp"]["status"] == "justify"                 # above 6.5% after personal taxes


def test_checklist_empty_vs_complete():
    empty = report.checklist({"product_type": "basis"})
    assert empty["score"] == 0 and empty["total"] > 20
    long = "x" * 120
    full = {
        "product_type": "basis",
        "sections": {s["key"]: long for s in report.SECTIONS},
        "meta": {"author": "A. Student", "supervisory_authority": "none (student work)", "conflicts_of_interest": "none",
                 "sources": ["Annual report 2025"], "disclaimer": report.DEFAULT_DISCLAIMER, "documentation_date": "2026-11-07",
                 "price_reference": "EUR 100 on 2026-11-06"},
        "valuation": {"methods": ["dcf", "multiples"], "chosen_low": 90, "rationale": "DCF weighted 70%", "peer_count": 6,
                      "multiple_years": [2027, 2028], "central_measure": "median", "net_debt_items": ["debt", "cash"],
                      "risk_free": 0.025, "mrp": 0.06, "beta": 1.1, "weights_basis": "target, market", "tv_share": 0.6,
                      "terminal_growth": 0.01, "terminal_growth_rationale": "half of expected inflation", "forecast_years": 5},
        "recommendation": {"rating": "Hold", "type": "relative", "reference_index": "DAX", "horizon_months": 12},
    }
    r = report.checklist(full)
    assert r["score"] == 1.0, [i for i in r["items"] if not i["passed"]]
    comment = report.checklist({"product_type": "comment", "sections": {"executive_summary": long}, "meta": full["meta"]})
    assert comment["score"] == 1.0
