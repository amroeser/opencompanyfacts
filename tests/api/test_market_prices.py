"""Stored prices in the analysis engine, market metrics, plausibility guard, data status.

Hand-checked numbers; DB-backed checks skip when the instance has no stored prices.
"""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.analysis import dcf, loaders
from app.analysis.prices import StoredPrices, fx_factor, implausible_market_cap, normalise_currency
from app.db import connect
from app.main import app

client = TestClient(app)


def pt(v):
    return {"value": v}


# ---------- currency handling ----------

class FakeConn:
    """Answers the two ECB look-ups of per_eur: USD per EUR 1.10, GBP per EUR 0.85."""
    rates = {"ecb.eurusd": 1.10, "ecb.fx_vs_eur.GB": 0.85}

    def execute(self, sql, params):
        sid = params[0]

        class R:
            def __init__(self, v):
                self.v = v

            def fetchone(self):
                return None if self.v is None else {"period": date(2026, 10, 31), "v": self.v}
        return R(self.rates.get(sid))


def test_pence_quotes_become_pounds():
    assert normalise_currency("GBp") == ("GBP", 100.0)
    assert normalise_currency("eur") == ("EUR", 1.0)
    assert normalise_currency(None) == (None, 1.0)


def test_cross_rate_via_eur_by_hand():
    # 1 USD = 1/1.10 EUR = 0.85/1.10 GBP = 0.772727...
    f, basis = fx_factor(FakeConn(), "USD", "GBP", date(2026, 11, 6))
    assert f == pytest.approx(0.85 / 1.10)
    assert "ECB" in basis
    assert fx_factor(FakeConn(), "EUR", "EUR", date(2026, 11, 6))[0] == 1.0
    assert fx_factor(FakeConn(), "USD", "XYZ", date(2026, 11, 6)) is None


def _stored(symbol, currency, reporting):
    sp = StoredPrices.__new__(StoredPrices)
    sp.conn, sp.company_id, sp.reporting_currency = FakeConn(), "x", reporting
    sp.symbol = {"symbol": symbol, "currency": currency, "provider": "yfinance"}
    return sp


def test_convert_home_listing_and_reject_adr():
    # London listing quoted in pence, reporting in USD: 1,000 GBp = 10 GBP = 10 * 1.10/0.85 USD = 12.941...
    price, info = _stored("SHEL.L", "GBp", "USD")._convert(1000.0, "GBp", date(2026, 11, 6))
    assert price == pytest.approx(10 * 1.10 / 0.85)
    assert info["converted_from"] == "GBP"
    # US listing of a GBP reporter: probably an ADR, ratio unknown -> not used
    price, info = _stored("BP", "USD", "GBP")._convert(30.0, "USD", date(2026, 11, 6))
    assert price is None and "ADR" in info["note"]
    # same currency: unchanged
    assert _stored("SAP.DE", "EUR", "EUR")._convert(200.0, "EUR", date(2026, 11, 6))[0] == 200.0


# ---------- plausibility ----------

def test_implausible_market_cap_bounds():
    assert implausible_market_cap(1_000.0, net_income=100.0) is None            # P/E 10
    assert "P/E" in implausible_market_cap(100.0, net_income=100.0)              # P/E 1
    assert "P/S" in implausible_market_cap(1e6, revenue=1e11)                    # P/S 0.00001
    assert "EPS" in implausible_market_cap(None, price=160.67, eps=165.57)       # post-split price vs pre-split EPS
    assert implausible_market_cap(None, price=342.37, eps=8.98) is None          # P/E 38
    assert implausible_market_cap(1e9, net_income=-5e7) is None                  # losses: P/E check skipped


# ---------- market values in the DCF ----------

SERIES = {
    "revenue": {2023: pt(1000.0), 2024: pt(1100.0)},
    "operating_income": {2023: pt(150.0), 2024: pt(170.0)},
    "net_income": {2023: pt(100.0), 2024: pt(120.0)},
    "income_tax": {2023: pt(30.0), 2024: pt(35.0)},
    "profit_before_tax": {2023: pt(130.0), 2024: pt(155.0)},
    "total_equity": {2023: pt(500.0), 2024: pt(560.0)},
    "total_debt": {2023: pt(200.0), 2024: pt(180.0)},
    "cash": {2023: pt(100.0), 2024: pt(140.0)},
    "operating_cash_flow": {2024: pt(150.0)},
    "capex": {2024: pt(50.0)},
    "shares_outstanding": {2024: pt(10.0)},
}
COMPANY = {"id": "x", "country_code": "DE", "country_name": "Germany"}


def test_market_de_replaces_book_de_by_hand():
    market = {"price": 120.0, "source": "stored", "date": "2026-11-06"}
    # market cap = 120 * 10 = 1,200; D/E = 180 / 1,200 = 0.15 (book would be 180 / 560 = 0.3214)
    inp, S, notes = loaders.build_inputs(SERIES, "EUR", COMPANY, {}, market=market)
    assert S["debt_to_equity"]["kind"] == "market"
    assert inp.wacc_inputs.debt_to_equity == pytest.approx(0.15)
    assert not any("No market price used" in n for n in notes)
    # without a price: book D/E as before
    inp2, S2, notes2 = loaders.build_inputs(SERIES, "EUR", COMPANY, {})
    assert inp2.wacc_inputs.debt_to_equity == pytest.approx(180 / 560)
    assert any("No market price used" in n for n in notes2)


def test_market_block_by_hand():
    market = {"price": 120.0, "source": "stored", "date": "2026-11-06"}
    inp, S, _ = loaders.build_inputs(SERIES, "EUR", COMPANY, {"shares": 10.0}, market=market)
    val = dcf.valuation(inp)
    m = loaders.market_block(market, val, inp, SERIES)
    assert m["market_cap"] == pytest.approx(1200.0)
    assert m["enterprise_value_market"] == pytest.approx(1200.0 + 40.0)      # net debt 180 - 140
    assert m["pe"] == pytest.approx(1200.0 / 120.0)                           # 10x
    assert m["fcf_yield"] == pytest.approx((150.0 - 50.0) / 1200.0)
    assert m["upside"] == pytest.approx(val["base"]["per_share"] / 120.0 - 1)


def test_implausible_price_is_not_used_for_weights():
    market = {"price": 1.0, "source": "stored", "date": "2026-11-06"}          # market cap 10 -> P/E 0.08
    inp, S, notes = loaders.build_inputs(SERIES, "EUR", COMPANY, {}, market=market)
    assert S["debt_to_equity"]["kind"] != "market"
    assert "implausible" in market


# ---------- API ----------

def _company_with_prices(need_shares: bool = False):
    """A company with a stored EUR close, a market cap and a revenue history (share counts read from report text give
    a market cap to companies whose statements lack revenue; a DCF answers 404 for them). need_shares: also a share count in its latest annual
    figures (a price per share is only usable with one; market_metrics is a snapshot of the last prices run, so
    a later re-extraction of the fundamentals can leave a market cap without a current share count)."""
    with connect() as conn:
        r = conn.execute(
            """select c.slug from price_symbols ps join companies c on c.id = ps.company_id
               join market_metrics mm on mm.company_id = c.id and mm.code = 'market_cap'
               where ps.status = 'ok' and ps.currency = 'EUR'
                 and exists (select 1 from financial_values rv where rv.company_id = c.id and rv.line_item_code = 'revenue'
                             and rv.fiscal_period = 'FY' and rv.known_to is null and rv.value > 0)  -- a DCF needs revenue
                 and (not %(shares)s or exists (
                     select 1 from financial_values v join company_latest_fy l on l.company_id = v.company_id
                     where v.company_id = c.id and v.fiscal_year = l.fiscal_year and v.fiscal_period = 'FY'
                       and v.known_to is null and v.value > 0
                       and v.line_item_code in ('shares_weighted_diluted', 'shares_outstanding', 'shares_weighted_basic')))
               order by c.slug limit 1""", {"shares": need_shares}).fetchone()
    return r["slug"] if r else None


def test_api_dcf_uses_stored_price_and_user_override():
    slug = _company_with_prices()
    if not slug:
        pytest.skip("no stored prices in this instance (PRICES_PROVIDER not enabled)")
    d = client.get(f"/v1/companies/{slug}/analysis/dcf").json()
    assert d["market"]["source"] == "stored" and d["market"]["price"] > 0
    u = client.get(f"/v1/companies/{slug}/analysis/dcf", params={"price": 50}).json()
    assert u["market"]["source"] == "user" and u["market"]["price"] == 50
    off = client.get(f"/v1/companies/{slug}/analysis/dcf", params={"use_market": "false"}).json()
    assert off["market"] is None


def test_api_reverse_dcf_defaults_to_stored_price():
    slug = _company_with_prices(need_shares=True)
    if not slug:
        pytest.skip("no company with stored prices and a reported share count in this instance")
    r = client.get(f"/v1/companies/{slug}/analysis/reverse-dcf")
    if r.status_code == 422 and ("net debt" in r.text.lower() or "share count" in r.text.lower()):
        pytest.skip("company without net debt or share count")
    assert r.status_code == 200, r.text
    assert r.json()["price_source"].startswith("latest stored close")


def test_api_screener_market_metric_and_export_exclusion():
    from app.exports import EXCLUDED_TABLES
    assert {"market_metrics", "price_bars", "price_symbols"} <= EXCLUDED_TABLES
    codes = {m["code"] for m in client.get("/v1/screener/metrics").json()}
    if "mkt_pe" not in codes:
        pytest.skip("no market metrics computed")
    d = client.get("/v1/screener", params={"f": "mkt_pe:gt:0", "columns": "mkt_pe", "sort": "mkt_pe", "order": "asc", "limit": 5}).json()
    vals = [i["values"]["mkt_pe"] for i in d["items"]]
    assert vals == sorted(vals) and all(2 <= v <= 1000 for v in vals)


def test_api_data_status_and_prioritise():
    with connect() as conn:
        r = conn.execute(
            """select c.slug from jobs j join companies c on c.id::text = j.payload ->> 'company_id'
               where j.kind = 'extract_facts' and j.status = 'queued'
                 and not exists (select 1 from financial_values v where v.company_id = c.id) limit 1""").fetchone()
    if not r:
        pytest.skip("no queued extraction jobs")
    s = client.get(f"/v1/companies/{r['slug']}/data-status").json()
    assert s["state"] == "queued" and s["jobs"]["extract_facts"]["position"] >= 1
    p = client.post(f"/v1/companies/{r['slug']}/data-status/prioritise").json()
    assert p["jobs"]["extract_facts"]["position"] <= 5   # moved to the front (other visited companies may be ahead)
    again = client.post(f"/v1/companies/{r['slug']}/data-status/prioritise").json()
    assert again["bumped"] == 0                          # idempotent / rate-limited
    ready = client.get("/v1/companies/asml-holding-n-v/data-status").json()
    assert ready["state"] == "ready"


def test_separate_only_ifrs_filer_gets_figures():
    """Entities reporting only separate statements tag every fact with SeparateMember (e.g. Ørsted Salg & Service)."""
    with connect() as conn:
        r = conn.execute("select id from companies where slug = 'rsted-salg-service-a-s'").fetchone()
        if not r:
            pytest.skip("company not in this instance")
        n = conn.execute("select count(*) as n from financial_values where company_id = %s and known_to is null "
                         "and line_item_code = 'revenue'", (r["id"],)).fetchone()["n"]
    assert n >= 2
