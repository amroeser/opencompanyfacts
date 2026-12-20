"""Fair value history (point-in-time DCF) and reverse DCF: unit tests with hand-checked numbers + API tests (dev DB)."""
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from app.analysis import dcf
from app.analysis import fair_value as fv
from app.analysis import prices
from app.analysis import reference as ref
from app.main import app

client = TestClient(app)


def simple_inputs(**kw) -> dcf.DcfInputs:
    base = dict(base_year=2025, revenue=1000.0, growth_start=0.05, terminal_growth=0.02, margin_start=0.20,
                margin_target=0.20, tax_rate=0.25, capex_pct=0.05, da_pct=0.05, nwc_pct=0.0, nwc_base=0.0, years=5,
                wacc=0.08, net_debt=100.0, shares=10.0)
    base.update(kw)
    return dcf.DcfInputs(**base)


# ---------- reverse DCF ----------

def test_zero_growth_no_reinvestment_perpetuity_by_hand():
    """g = 0, capex = D&A, NWC flat: FCFF = NOPAT = 1000 × 20% × 75% = 150 every year.
    EV = 150 / 8% = 1875 (terminal value with g = 0 and RONIC = WACC); equity 1775; per share 177.5."""
    inp = simple_inputs(growth_start=0.0, terminal_growth=0.0)
    r = dcf.project(inp, 0.08)
    assert r["enterprise_value"] == pytest.approx(1875.0, rel=1e-9)
    assert r["per_share"] == pytest.approx(177.5, rel=1e-9)


def test_solve_recovers_known_growth():
    inp = simple_inputs()
    target = dcf.project(_with(inp, growth_start=0.12), 0.08)["per_share"]
    res = fv.solve(inp, 0.08, target, "growth_start", "per_share")
    assert res["status"] == "solved"
    assert res["value"] == pytest.approx(0.12, abs=1e-5)


def _with(inp, **kw):
    from dataclasses import replace
    return replace(inp, **kw)


def test_solve_recovers_known_margin():
    inp = simple_inputs()
    target = dcf.project(_with(inp, margin_target=0.30), 0.08)["per_share"]
    res = fv.solve(inp, 0.08, target, "margin_target", "per_share")
    assert res["status"] == "solved" and res["value"] == pytest.approx(0.30, abs=1e-5)


def test_solve_reports_out_of_range_instead_of_inventing():
    inp = simple_inputs()
    res = fv.solve(inp, 0.08, 1e9, "growth_start", "per_share")
    assert res["status"] == "above_range" and res["value"] == fv.SOLVE_BOUNDS["growth_start"][1]


def test_reverse_dcf_needs_net_debt_and_shares():
    with pytest.raises(ValueError, match="Net debt"):
        fv.reverse_dcf(simple_inputs(net_debt=None), {}, price=100)
    with pytest.raises(ValueError, match="share count"):
        fv.reverse_dcf(simple_inputs(shares=None), {}, price=100)
    # g = 0 hand case: equity 1775. A market cap of 1775 must imply 0% starting growth (terminal 0%).
    r = fv.reverse_dcf(simple_inputs(shares=None, growth_start=0.05, terminal_growth=0.0), {}, market_cap=1775.0,
                       solve_for="growth_start")
    assert r["metric"] == "equity_value" and r["implied"]["growth_start"]["value"] == pytest.approx(0.0, abs=1e-5)


# ---------- point-in-time selection ----------

def v(code, year, value, public, known_from="2026-11-07"):
    return {"line_item_code": code, "fiscal_year": year, "value": value, "method": "xbrl", "source_page": None,
            "source_filing_id": f"f-{year}-{public}", "filing_title": "t", "concept": None,
            "public_on": date.fromisoformat(public), "known_from": datetime.fromisoformat(known_from),
            "public_estimated": False, "released_at": datetime.fromisoformat(public), "period_end": date(year, 12, 31)}


def test_series_as_of_uses_only_published_versions():
    versions = [v("revenue", 2023, 100.0, "2024-03-01"),
                v("revenue", 2023, 105.0, "2025-03-01"),   # restated a year later
                v("revenue", 2024, 120.0, "2025-03-01")]
    s23 = fv.series_as_of(versions, date(2024, 6, 30))
    assert s23["revenue"] == {2023: s23["revenue"][2023]} and s23["revenue"][2023]["value"] == 100.0
    s24 = fv.series_as_of(versions, date(2025, 6, 30))
    assert s24["revenue"][2023]["value"] == 105.0 and s24["revenue"][2024]["value"] == 120.0


def test_report_dates_take_first_publication():
    versions = [v("revenue", 2023, 100.0, "2024-03-01"), v("revenue", 2023, 105.0, "2025-03-01")]
    assert fv.report_dates(versions)[2023]["public_on"] == date(2024, 3, 1)


def test_detect_splits_by_hand():
    pts = [{"fiscal_year": 2019, "shares": {"value": 4.65e9}}, {"fiscal_year": 2020, "shares": {"value": 17.53e9}},
           {"fiscal_year": 2021, "shares": {"value": 16.86e9}}]
    s = fv.detect_splits(pts)
    assert len(s) == 1 and s[0]["ratio"] == 4 and s[0]["between"] == [2019, 2020]  # buyback 2020→21 is not a split


def test_risk_free_at_takes_latest_observation_on_or_before(monkeypatch):
    fake = {"observations": {"2024-01-02": 0.02, "2024-01-05": 0.025}, "label": "x", "url": "u"}
    monkeypatch.setattr(ref, "_cached_forever", lambda *a, **k: fake)
    assert ref.risk_free_at("EUR", "2024-01-04")["value"] == 0.02
    assert ref.risk_free_at("EUR", "2024-01-05")["as_of"] == "2024-01-05"
    assert "precedes" in ref.risk_free_at("EUR", "2023-12-31")["note"]


def test_manual_prices_parse():
    pts = prices.ManualPrices.parse("date,price\n2026-01-02,700.5\nbad,line\n2025-12-31;690\n2026-01-05,0")
    assert [(p.day.isoformat(), p.price) for p in pts] == [("2026-01-02", 700.5)]
    pts = prices.ManualPrices.parse("2025-12-31;690\n2026-01-02;700")
    assert len(pts) == 2 and pts[0].price == 690.0


# ---------- API (dev DB) ----------

def test_api_history_asml_point_in_time():
    r = client.get("/v1/companies/asml-holding-n-v/analysis/fair-value-history")
    assert r.status_code == 200
    d = r.json()
    plotted = [p for p in d["points"] if p["plotted"]]
    assert d["metric"] == "per_share" and len(plotted) >= 3
    dates = [p["date"] for p in plotted]
    assert dates == sorted(dates)
    for p in plotted:
        assert p["bear"] <= p["base"] <= p["bull"]
        assert p["risk_free"]["as_of"] <= p["date"]        # never a rate from after the valuation date
        assert p["filing"]["id"]
    assert all(not p["plotted"] for p in d["points"] if p.get("backfilled"))


def test_api_history_overrides_move_every_point():
    a = client.get("/v1/companies/asml-holding-n-v/analysis/fair-value-history").json()
    b = client.get("/v1/companies/asml-holding-n-v/analysis/fair-value-history?terminal_growth=0.03").json()
    pa = {p["fiscal_year"]: p["base"] for p in a["points"] if p["plotted"]}
    pb = {p["fiscal_year"]: p["base"] for p in b["points"] if p["plotted"]}
    assert pa and all(pb[y] > pa[y] for y in pa)


def test_api_reverse_dcf_round_trip():
    price = 700.0
    r = client.post("/v1/companies/asml-holding-n-v/analysis/reverse-dcf", json={"price": price})
    assert r.status_code == 200
    g = r.json()["implied"]["growth_start"]
    assert g["status"] == "solved"
    check = client.post("/v1/companies/asml-holding-n-v/analysis/dcf", json={"growth_start": g["value"], "price": price}).json()
    assert check["base"]["per_share"] == pytest.approx(price, rel=0.005)


def test_api_reverse_dcf_needs_price_or_cap():
    # without a price: the latest stored close (opt-in provider) is used; with no stored price the API answers 422
    r = client.post("/v1/companies/asml-holding-n-v/analysis/reverse-dcf", json={})
    if r.status_code == 200:
        assert r.json()["price_source"].startswith("latest stored close")
    else:
        assert r.status_code == 422
