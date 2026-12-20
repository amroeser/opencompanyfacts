"""Analysis engine: formula unit tests (numbers checked by hand) and API tests against the dev DB."""
import math

import pytest
from fastapi.testclient import TestClient

from app.analysis import cashflow as cf
from app.analysis import dcf
from app.main import app

client = TestClient(app)


def pt(v):
    return {"value": v}


# ---------- cash-flow formulas ----------

SERIES = {
    "revenue": {2023: pt(1000.0), 2024: pt(1100.0)},
    "net_income": {2023: pt(100.0), 2024: pt(120.0)},
    "operating_cash_flow": {2023: pt(90.0), 2024: pt(150.0)},
    "capex": {2023: pt(40.0), 2024: pt(50.0)},
    "capex_intangibles": {2024: pt(10.0)},
    "cf_depreciation_amortisation": {2023: pt(50.0), 2024: pt(40.0)},
    "total_assets": {2023: pt(800.0), 2024: pt(1000.0)},
    "inventories": {2023: pt(100.0), 2024: pt(120.0)},
    "trade_receivables": {2023: pt(80.0), 2024: pt(90.0)},
    "trade_payables": {2023: pt(60.0), 2024: pt(70.0)},
    "operating_income": {2023: pt(150.0), 2024: pt(170.0)},
    "income_tax": {2023: pt(30.0), 2024: pt(35.0)},
    "profit_before_tax": {2023: pt(130.0), 2024: pt(155.0)},
    "total_equity": {2023: pt(500.0), 2024: pt(560.0)},
    "total_debt": {2023: pt(200.0), 2024: pt(180.0)},
    "cash": {2023: pt(100.0), 2024: pt(140.0)},
}


def test_cashflow_metrics_by_hand():
    out = cf.analyse(SERIES)
    assert out["years"] == [2023, 2024]  # oldest first
    r = out["rows"][1]
    assert r["capex_total"] == 60.0                          # 50 + 10
    assert r["fcf"] == 90.0                                  # 150 - 60
    assert math.isclose(r["cash_conversion"], 1.25)          # 150 / 120
    assert math.isclose(r["fcf_margin"], 90 / 1100)
    assert math.isclose(r["capex_to_da"], 1.5)               # 60 / 40
    assert math.isclose(r["accruals_ratio"], (120 - 150) / 900)   # avg assets (800 + 1000) / 2
    assert r["operating_nwc"] == 140.0                       # 120 + 90 - 70
    assert r["delta_nwc"] == 20.0                            # 140 - 120
    # ROIC: EBIT 170 × (1 − 35/155) / avg IC ((500+200−100) + (560+180−140)) / 2 = 600
    assert math.isclose(r["roic"], 170 * (1 - 35 / 155) / 600)


def test_cashflow_flags():
    s = {k: dict(v) for k, v in SERIES.items()}
    s["operating_cash_flow"] = {2023: pt(50.0), 2024: pt(60.0)}   # conversion 0.5 in both years
    codes = {f["code"] for f in cf.analyse(s)["flags"]}
    assert "low_cash_conversion" in codes


def test_missing_inputs_give_none_not_zero():
    out = cf.analyse({"revenue": {2024: pt(10.0)}, "operating_cash_flow": {2024: pt(3.0)}})
    r = out["rows"][0]
    assert r["fcf"] is None and r["cash_conversion"] is None
    assert "fcf" in r["null_reasons"]


# ---------- WACC and DCF formulas ----------

def test_wacc_by_hand():
    w = dcf.wacc_of(dcf.WaccInputs(risk_free=0.03, erp=0.05, unlevered_beta=1.0, debt_to_equity=0.5, tax_rate=0.25,
                                   credit_spread=0.02))
    assert math.isclose(w["levered_beta"], 1.375)            # 1 × (1 + 0.75 × 0.5)
    assert math.isclose(w["cost_of_equity"], 0.03 + 1.375 * 0.05)
    assert math.isclose(w["cost_of_debt_after_tax"], 0.05 * 0.75)
    assert math.isclose(w["wacc"], (2 / 3) * 0.09875 + (1 / 3) * 0.0375)


def simple_inputs(**kw):
    base = dict(base_year=2024, revenue=1000.0, growth_start=0.0, terminal_growth=0.0, margin_start=0.10, margin_target=0.10,
                tax_rate=0.0, capex_pct=0.0, da_pct=0.0, nwc_pct=0.0, nwc_base=0.0, years=5, wacc=0.10,
                net_debt=100.0, shares=10.0)
    base.update(kw)
    return dcf.DcfInputs(**base)


def test_dcf_flat_perpetuity_equals_nopat_over_wacc():
    # zero growth, no tax, no reinvestment: FCFF = 100 every year -> EV = 100 / 0.10 = 1000
    r = dcf.project(simple_inputs(), 0.10)
    assert math.isclose(r["enterprise_value"], 1000.0, rel_tol=1e-9)
    assert math.isclose(r["equity_value"], 900.0, rel_tol=1e-9)
    assert math.isclose(r["per_share"], 90.0, rel_tol=1e-9)


def test_dcf_first_year_by_hand():
    inp = simple_inputs(growth_start=0.10, terminal_growth=0.02, tax_rate=0.25, capex_pct=0.05, da_pct=0.03, nwc_pct=0.10,
                        nwc_base=100.0)
    r = dcf.project(inp, 0.10)
    y1 = r["rows"][0]
    assert math.isclose(y1["revenue"], 1100.0)
    # NOPAT 110 × 0.75 = 82.5; reinvestment 55 − 33 + (110 − 100) = 32; FCFF = 50.5
    assert math.isclose(y1["fcff"], 50.5)
    assert math.isclose(y1["pv_fcff"], 50.5 / 1.1)


def test_terminal_value_value_driver():
    inp = simple_inputs(terminal_growth=0.02, years=1, growth_start=0.02)
    r = dcf.project(inp, 0.10)
    nopat1 = 1020 * 0.10
    expected_tv = nopat1 * 1.02 * (1 - 0.02 / 0.10) / (0.10 - 0.02)   # RONIC = WACC
    assert math.isclose(r["terminal_value"], expected_tv)


def test_wacc_must_exceed_growth():
    with pytest.raises(ValueError):
        dcf.project(simple_inputs(terminal_growth=0.098), 0.10)


def test_unknown_net_debt_gives_no_equity():
    r = dcf.project(simple_inputs(net_debt=None), 0.10)
    assert r["equity_value"] is None and r["per_share"] is None
    v = dcf.valuation(simple_inputs(net_debt=None))
    assert v["metric"] == "enterprise_value"


def test_sensitivity_grid_shape_and_monotonic():
    v = dcf.valuation(simple_inputs(terminal_growth=0.02))
    s = v["sensitivity"]
    assert len(s["values"]) == 9 and all(len(row) == 5 for row in s["values"])
    col = [row[2] for row in s["values"]]
    assert col == sorted(col, reverse=True)      # higher WACC -> lower value
    assert v["scenarios"]["bear"]["per_share"] < v["scenarios"]["base"]["per_share"] < v["scenarios"]["bull"]["per_share"]
    assert v["bridge"][-1]["label"] == "Equity value"


# ---------- API (dev DB) ----------

def test_api_cashflow_asml():
    r = client.get("/v1/companies/asml-holding-n-v/analysis/cashflow")
    assert r.status_code == 200
    d = r.json()
    assert d["years"] == sorted(d["years"]) and len(d["years"]) >= 3
    last = d["rows"][-1]
    assert last["fcf"] is not None and last["cash_conversion"] is not None
    assert any(s.get("source_filing_id") for s in last["sources"])


def test_api_dcf_asml_and_override():
    d = client.get("/v1/companies/asml-holding-n-v/analysis/dcf").json()
    assert d["currency"] == "EUR" and d["metric"] == "per_share" and d["base"]["per_share"] > 0
    assert d["assumptions"]["risk_free"]["kind"] == "reference" and d["assumptions"]["risk_free"]["url"]
    hi = client.get("/v1/companies/asml-holding-n-v/analysis/dcf", params={"wacc": 0.12}).json()["base"]["per_share"]
    lo = client.get("/v1/companies/asml-holding-n-v/analysis/dcf", params={"wacc": 0.07}).json()["base"]["per_share"]
    assert hi < lo
    p = client.post("/v1/companies/asml-holding-n-v/analysis/dcf", json={"years": 7, "terminal_method": "multiple", "exit_multiple": 12})
    assert p.status_code == 200 and len(p.json()["base"]["rows"]) == 7


@pytest.mark.live  # Siemens AG figures come from its website annual report (not in the CI fixture)
def test_api_dcf_siemens_unknown_debt_is_explicit():
    d = client.get("/v1/companies/siemens-aktiengesellschaft/analysis/dcf").json()
    assert d["base"]["enterprise_value"] > 0
    if d["base"]["equity_value"] is None:
        assert any("net debt is unknown" in n for n in d["notes"])
    d2 = client.get("/v1/companies/siemens-aktiengesellschaft/analysis/dcf", params={"net_debt": 40e9}).json()
    assert d2["base"]["equity_value"] is not None


def test_api_validation_and_reference():
    assert client.get("/v1/companies/asml-holding-n-v/analysis/dcf", params={"years": 99}).status_code == 422
    assert client.get("/v1/companies/asml-holding-n-v/analysis/dcf", params={"wacc": 0.01}).status_code == 422
    assert client.get("/v1/companies/does-not-exist/analysis/dcf").status_code == 404
    ref = client.get("/v1/reference/rates", params={"currency": "EUR", "country": "DE"}).json()
    assert 0 < ref["risk_free"]["value"] < 0.1 and 0 < ref["country"]["erp"] < 0.15
    ind = client.get("/v1/reference/industries").json()
    assert len(ind["industries"]) > 50


def test_a_split_is_read_from_the_share_count():
    from app.prices.metrics import split_factors
    years = {2018: {"shares_weighted_diluted": 5000, "net_income": 59.5, "eps_diluted": 11.9},
             2019: {"shares_weighted_diluted": 4649, "net_income": 55.3, "eps_diluted": 11.89},
             2020: {"shares_weighted_diluted": 17528, "net_income": 57.4, "eps_diluted": 3.28},     # 4:1 split in 2020
             2021: {"shares_weighted_diluted": 16865, "net_income": 94.7, "eps_diluted": 5.61}}
    f = split_factors(years)
    assert f == {2021: 1.0, 2020: 1.0, 2019: 4.0, 2018: 4.0}
    merger = {2020: {"shares_weighted_diluted": 100, "net_income": 10}, 2021: {"shares_weighted_diluted": 200, "net_income": 25}}
    assert split_factors(merger) == {2021: 1.0, 2020: 1.0}         # earnings moved as much: not a split
