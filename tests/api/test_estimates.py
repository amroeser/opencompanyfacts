"""Licensed analyst estimates (app/estimates): provider mapping, cache, licence rules, API.

The provider responses below are written by hand from each provider's public API documentation (no live credentials
were used). They check our mapping, not the providers themselves.
"""
from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

import app.estimates as est
import app.estimates.providers as prov
from app.db import connect
from app.estimates import EstimatesUnavailable, Instrument
from app.main import app

SAP = Instrument(company_id="00000000-0000-0000-0000-000000000001", name="SAP SE", country="DE",
                 ticker="SAP", mic="XETR", isin="DE0007164600")


def keys(monkeypatch, **values):
    def fake_get_key(name):
        return values.get(name)
    monkeypatch.setattr(est, "get_key", fake_get_key)
    monkeypatch.setattr(prov, "get_key", fake_get_key)


def mock_client(routes: dict[str, tuple[int, object]]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        for path, (status, body) in routes.items():
            if request.url.path.endswith(path):
                return httpx.Response(status, json=body)
        return httpx.Response(404, json={"error": "not mocked"})
    return httpx.Client(transport=httpx.MockTransport(handler))


def company_id(slug: str = "sap-se") -> str:
    with connect() as conn:
        row = conn.execute("select id::text from companies where slug = %s", (slug,)).fetchone()
    if not row:
        pytest.skip(f"{slug} not in this database")
    return row["id"]


# ── pure helpers ──────────────────────────────────────────────────────────────

def test_ratings_mean_and_label():
    assert prov.ratings_mean(10, 0, 0, 0, 0) == 1.0
    assert prov.ratings_mean(0, 0, 0, 0, 4) == 5.0
    assert prov.ratings_mean(8, 10, 5, 1, 0) == 1.96
    assert prov.ratings_mean(0, 0, 0, 0, 0) is None
    assert prov.ratings_label(1.96) == "Buy" and prov.ratings_label(3.0) == "Hold"


def test_suffixed_symbol_never_guesses():
    assert prov.suffixed_symbol(SAP) == "SAP.DE"
    with pytest.raises(EstimatesUnavailable):
        prov.suffixed_symbol(Instrument("x", "No listing", "DE"))


# ── provider mapping against documented response shapes ───────────────────────

def test_finnhub_mapping(monkeypatch):
    keys(monkeypatch, FINNHUB_API_KEY="test")
    client = mock_client({
        "/stock/recommendation": (200, [
            {"buy": 12, "hold": 6, "period": "2026-10-01", "sell": 1, "strongBuy": 9, "strongSell": 0, "symbol": "SAP.DE"},
            {"buy": 11, "hold": 7, "period": "2026-09-01", "sell": 1, "strongBuy": 8, "strongSell": 0, "symbol": "SAP.DE"}]),
        "/stock/price-target": (200, {"lastUpdated": "2026-10-30 00:00:00", "symbol": "SAP.DE", "targetHigh": 320,
                                      "targetLow": 210, "targetMean": 281.5, "targetMedian": 285, "numberAnalysts": 27}),
        "/stock/eps-estimate": (403, {"error": "You don't have access to this resource."}),
        "/stock/revenue-estimate": (200, {"data": [{"numberAnalysts": 25, "period": "2026-12-31", "revenueAvg": 36.9e9,
                                                    "revenueHigh": 37.6e9, "revenueLow": 36.1e9, "year": 2026}],
                                          "freq": "annual", "symbol": "SAP.DE"}),
    })
    r = prov.FinnhubProvider().fetch(SAP, client=client)
    assert r.instrument == "SAP.DE"
    assert r.ratings.strong_buy == 9 and r.ratings.as_of == "2026-10-01"  # latest period wins
    assert r.price_target.mean == 281.5 and r.price_target.n == 27
    assert [c.metric for c in r.consensus] == ["revenue"] and r.consensus[0].n == 25
    assert any("not included in this Finnhub plan" in n for n in r.notes)


def test_fmp_mapping(monkeypatch):
    keys(monkeypatch, FMP_API_KEY="test")
    client = mock_client({
        "/analyst-estimates": (200, [
            {"symbol": "SAP.DE", "date": "2027-12-31", "revenueLow": 38e9, "revenueHigh": 41e9, "revenueAvg": 39.8e9,
             "epsAvg": 7.9, "epsHigh": 8.6, "epsLow": 7.1, "numAnalystsRevenue": 22, "numAnalystsEps": 21},
            {"symbol": "SAP.DE", "date": "2020-12-31", "revenueAvg": 27e9, "epsAvg": 4.0}]),
        "/grades-consensus": (200, [{"symbol": "SAP.DE", "strongBuy": 2, "buy": 20, "hold": 6, "sell": 1,
                                     "strongSell": 0, "consensus": "Buy"}]),
        "/price-target-consensus": (200, [{"symbol": "SAP.DE", "targetHigh": 330, "targetLow": 200,
                                           "targetConsensus": 280.2, "targetMedian": 284}]),
    })
    r = prov.FMPProvider().fetch(SAP, client=client)
    assert {(c.metric, c.fiscal_period) for c in r.consensus} == {("eps", "FY2027"), ("revenue", "FY2027")}  # past year dropped
    assert r.ratings.label == "Buy" and r.ratings.buy == 20
    assert r.price_target.mean == 280.2


def test_factset_mapping(monkeypatch):
    keys(monkeypatch, FACTSET_USERNAME_SERIAL="USER-123", FACTSET_API_KEY="test")
    client = mock_client({
        "/consensus": (200, {"data": [
            {"fsymId": "X", "metric": "EPS", "periodicity": "ANN", "fiscalYear": 2026, "fiscalEndDate": "2026-12-31",
             "estimateDate": "2026-11-05", "mean": 6.4, "median": 6.45, "high": 6.9, "low": 5.8, "estimateCount": 24,
             "currency": "EUR", "requestId": "DE0007164600"},
            {"fsymId": "X", "metric": "PRICE_TGT", "periodicity": "ANN", "fiscalYear": 2026, "estimateDate": "2026-11-05",
             "mean": 279.0, "median": 282.0, "high": 325.0, "low": 205.0, "estimateCount": 26, "currency": "EUR"}]}),
        "/consensus-ratings": (200, {"data": [{"requestId": "DE0007164600", "estimateDate": "2026-11-05",
                                               "meanLabel": "Overweight", "mean": 1.6, "buyCount": 15, "overweightCount": 6,
                                               "holdCount": 5, "underweightCount": 0, "sellCount": 1, "totalCount": 27}]}),
    })
    r = prov.FactSetProvider().fetch(SAP, client=client)
    assert r.instrument == "DE0007164600"
    assert r.consensus[0].metric == "eps" and r.consensus[0].fiscal_period == "FY2026" and r.consensus[0].n == 24
    assert r.price_target.mean == 279.0 and r.price_target.currency == "EUR"
    assert r.ratings.label == "Overweight" and r.ratings.strong_buy == 15


def test_lseg_mapping_via_frame_function(monkeypatch):
    keys(monkeypatch, LSEG_APP_KEY="test")

    def frame(universe, fields, parameters):
        assert universe == ["DE0007164600"]
        if fields[0] == "TR.EPSMean":
            return [{"Instrument": universe[0], "a": 6.4, "b": 6.5, "c": 6.9, "d": 5.8, "e": 24}]
        if fields[0] == "TR.RevenueMean":
            return [{"Instrument": universe[0], "a": 36.9e9, "b": 37e9, "c": 37.6e9, "d": 36.1e9, "e": 23}]
        if fields[0] == "TR.PriceTargetMean":
            return [{"Instrument": universe[0], "a": 280.0, "b": 283.0, "c": 325.0, "d": 205.0, "e": 26}]
        return [{"Instrument": universe[0], "sb": 9, "b": 12, "h": 6, "s": 1, "ss": 0, "mean": 1.9, "label": "Buy"}]

    r = prov.LSEGProvider().fetch(SAP, frame_fn=frame)
    assert len(r.consensus) == 4 and r.consensus[0].metric == "eps" and r.consensus[0].n == 24
    assert r.price_target.median == 283.0 and r.ratings.label == "Buy" and r.ratings.mean == 1.9


def test_missing_key_is_reported(monkeypatch):
    keys(monkeypatch)
    with pytest.raises(EstimatesUnavailable) as e:
        prov.FinnhubProvider().fetch(SAP, client=mock_client({}))
    assert e.value.code == "missing_key" and "FINNHUB_API_KEY" in str(e.value)


# ── API, cache and licence rules (dev database) ───────────────────────────────

@pytest.fixture
def cleanup():
    ids = []
    yield ids
    with connect() as conn:
        conn.execute("delete from estimates_cache where provider = 'fake' and company_id::text = any(%s)", (ids,))
        conn.commit()


def test_no_provider_gives_404(monkeypatch):
    keys(monkeypatch)
    r = TestClient(app).get("/v1/companies/sap-se/estimates")
    if r.status_code == 404 and "Company not found" in r.text:
        pytest.skip("sap-se not in this database")
    assert r.status_code == 404 and "No estimates provider configured" in r.text


def test_fake_provider_end_to_end_with_cache(monkeypatch, cleanup):
    keys(monkeypatch, ESTIMATES_PROVIDER="fake")
    cid = company_id()
    cleanup.append(cid)
    c = TestClient(app)
    first = c.get("/v1/companies/sap-se/estimates").json()
    assert first["provider"] == "fake" and first["cached"] is False
    assert first["attribution"].startswith("Source: Fake provider") and "licensed to this instance" in first["attribution"]
    assert first["consensus"] and first["ratings"]["mean"] and first["price_target"]["mean"]
    second = c.get("/v1/companies/sap-se/estimates").json()
    assert second["cached"] is True and second["fetched_at"] == first["fetched_at"]
    with connect() as conn:
        row = conn.execute("select payload from estimates_cache where company_id = %s and provider = 'fake'", (cid,)).fetchone()
    assert row and json.dumps(row["payload"])  # stored in the cache table only


def test_refresh_needs_admin(monkeypatch):
    keys(monkeypatch, ESTIMATES_PROVIDER="fake")
    company_id()
    assert TestClient(app).get("/v1/companies/sap-se/estimates", params={"refresh": "true"}).status_code == 403


def test_cache_table_is_never_exported():
    from app.exports import _tables
    with connect() as conn:
        assert "estimates_cache" not in _tables(conn)


def test_ai_gets_licensed_data_only_when_allowed(monkeypatch, cleanup):
    cid = company_id()
    cleanup.append(cid)
    keys(monkeypatch, ESTIMATES_PROVIDER="fake")
    assert est.for_ai(cid) is None  # default: off
    keys(monkeypatch, ESTIMATES_PROVIDER="fake", ESTIMATES_ALLOW_AI="1")
    d = est.for_ai(cid)
    assert d and d["attribution"].startswith("Source:")


def test_key_specs_registered():
    from app.core.source_keys import SPECS
    for name in ("ESTIMATES_PROVIDER", "ESTIMATES_ALLOW_AI", "FINNHUB_API_KEY", "FMP_API_KEY", "FACTSET_API_KEY",
                 "FACTSET_USERNAME_SERIAL", "LSEG_APP_KEY", "LSEG_SESSION"):
        assert name in SPECS, name
    assert "fake" not in SPECS["ESTIMATES_PROVIDER"]["choices"]
