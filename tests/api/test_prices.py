"""Prices: symbol mapping, CSV parsing, derived metrics (network-free) + API shape when data exist."""
import pytest
from fastapi.testclient import TestClient

from app.prices import pick_listing, yahoo_symbol
from app.prices.metrics import market_metrics, range_52w
from app.prices.providers import ManualProvider


@pytest.mark.parametrize("ticker,mic,expected", [
    ("SIE", "XETR", "SIE.DE"), ("ASML", "XAMS", "ASML.AS"), ("MC", "XPAR", "MC.PA"), ("NOVO B", "XCSE", "NOVO-B.CO"),
    ("AAPL", "XNAS", "AAPL"), ("BRK.B", "XNYS", "BRK-B"), ("VOD", "XLON", "VOD.L"), ("NESN", "XSWX", "NESN.SW"),
])
def test_yahoo_symbol(ticker, mic, expected):
    assert yahoo_symbol(ticker, mic) == expected


def test_unknown_exchange_is_not_guessed():
    assert yahoo_symbol("ABC", "XXXX") is None
    assert yahoo_symbol("ABC", None) is None


def test_pick_listing_prefers_home_exchange():
    listings = [{"ticker": "ASML", "mic": "XNAS", "is_primary": False}, {"ticker": "ASML", "mic": "XAMS", "is_primary": False}]
    assert pick_listing(listings, "NL")["mic"] == "XAMS"
    assert pick_listing(listings, "US")["mic"] == "XNAS"
    assert pick_listing([{"ticker": "SIE", "mic": "XFRA"}, {"ticker": "SIE", "mic": "XETR"}], "DE")["mic"] == "XETR"


def test_manual_csv_parse():
    bars = ManualProvider.parse("date,close,volume\n2026-01-02,100.5,1000\n2026-01-01,1,234.0,\nbad,row\n")
    assert [b.date.isoformat() for b in bars] == ["2026-01-01", "2026-01-02"]
    assert bars[1].close == 100.5 and bars[1].volume == 1000


def test_market_metrics_hand_checked():
    f = {"net_income_parent": 10e9, "equity_parent": 50e9, "net_debt": -5e9, "ebitda": 15e9, "dividends_per_share": 2.0, "eps_diluted": 5.0}
    m = {x["code"]: x["value"] for x in market_metrics(close=100.0, shares=2e9, f=f)}
    assert m["market_cap"] == 200e9
    assert m["pe"] == 20.0                      # 100 / 5
    assert m["pb"] == 4.0                       # 200 / 50
    assert m["ev"] == 195e9                     # 200 + (-5)
    assert m["ev_ebitda"] == pytest.approx(13.0)
    assert m["dividend_yield"] == 0.02


def test_market_metrics_negative_earnings_and_missing_shares():
    m = {x["code"]: x["value"] for x in market_metrics(close=10.0, shares=None, f={"eps_diluted": -1.0, "net_income": -5})}
    assert m["market_cap"] is None and m["pe"] is None


def test_range_52w():
    assert range_52w([("2026-01-01", 3.0), ("2026-02-01", 1.0), ("2026-03-01", 2.0)]) == (1.0, 3.0)
    assert range_52w([]) == (None, None)


def test_api_shapes():
    from app.main import app

    c = TestClient(app)
    r = c.get("/v1/prices/status")
    assert r.status_code == 200 and "provider" in r.json()
    r = c.get("/v1/companies/asml-holding-n-v/market")
    if r.status_code == 404:
        pytest.skip("no price data loaded in this DB")
    d = r.json()
    assert d["last_close"] > 0 and d["attribution"] and {m["code"] for m in d["metrics"]} >= {"market_cap", "pe", "pb"}
    p = c.get("/v1/companies/asml-holding-n-v/prices?interval=1wk").json()
    assert p["bars"] and p["bars"] == sorted(p["bars"], key=lambda b: b["date"])


def test_prices_never_exported():
    from app import exports

    assert "price_bars" in exports.EXCLUDED_TABLES, "price data must not be redistributed in open exports"


def test_derive_inputs_from_basic_eps_and_operating_result():
    from app.prices.metrics import derive_inputs, market_metrics
    f = {"net_income_parent": 3.0e9, "eps_basic": 2.5, "operating_income": 5.0e9, "cf_depreciation_amortisation": -2.0e9,
         "equity_parent": 30e9, "net_debt": 10e9}
    g, shares, notes = derive_inputs(f)
    assert shares == 1.2e9 and g["eps_diluted"] == 2.5 and g["ebitda"] == 7.0e9 and len(notes) == 3
    ms = {m["code"]: m["value"] for m in market_metrics(50.0, shares, g)}
    assert ms["market_cap"] == 60e9 and ms["pe"] == 20.0 and ms["pb"] == 2.0 and abs(ms["ev_ebitda"] - 10.0) < 1e-9
    # reported figures win; nothing is derived from a loss with positive EPS (inconsistent inputs)
    g2, shares2, notes2 = derive_inputs({"shares_outstanding": 1e9, "eps_diluted": 3.0, "ebitda": 1.0, "eps_basic": 3.1})
    assert shares2 == 1e9 and g2["eps_diluted"] == 3.0 and notes2 == []
    assert derive_inputs({"net_income_parent": -1e9, "eps_basic": 2.0})[1] is None


def test_quote_currency_keeps_minor_units():
    """London quotes in pence stay 'GBp' (upper-casing to 'GBP' made prices a hundred times too large)."""
    from app.prices.providers import quote_currency
    assert quote_currency("GBp") == "GBp"
    assert quote_currency("ZAc") == "ZAc"
    assert quote_currency("usd") == "USD"
    assert quote_currency("") is None and quote_currency(None) is None



def test_status_computes_the_newest_closes_once(monkeypatch):
    """/v1/prices/status took 2.4 s: the per-symbol newest close is shared by concurrent callers and cached until the
    price job fetches again."""
    from concurrent.futures import ThreadPoolExecutor

    from app.main import app
    from app.routers import prices as rp

    rp._status_flight.clear()
    calls = []
    real = rp._last_dates
    monkeypatch.setattr(rp, "_last_dates", lambda conn: calls.append(1) or real(conn))
    c = TestClient(app)
    with ThreadPoolExecutor(4) as ex:
        bodies = list(ex.map(lambda _: c.get("/v1/prices/status").json(), range(6)))
    assert len(calls) == 1 and len({b["as_of"] for b in bodies}) == 1
    from app.db import connect
    with connect() as conn:                                       # the price job fetched again: the cache key changes
        cid = conn.execute("""select id from companies c where not exists (select 1 from price_symbols s where s.company_id = c.id)
                              limit 1""").fetchone()["id"]
        conn.execute("""insert into price_symbols (company_id, symbol, provider, status, last_fetched_at)
                        values (%s, 'R4TEST', 'r4test', 'no_data', now())""", (cid,))
        conn.commit()
        try:
            c.get("/v1/prices/status")
            assert len(calls) == 2
        finally:
            conn.execute("delete from price_symbols where company_id = %s and provider = 'r4test'", (cid,))
            conn.commit()
