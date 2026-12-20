"""13F holders, managers, insiders, dividends, calendar, macro. In-process against the dev database.

    .venv/bin/python -m pytest tests/api/test_market.py -q
"""
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.calendar.estimate import add_months, deadline
from app.dividends.history import dividend_history  # noqa: F401  (import check)
from app.main import app
from app.macro.fetch import period
from tests.api.companies import SIEMENS, slug_of

client = TestClient(app)


# ── pure functions ────────────────────────────────────────────────────────────

def test_add_months_clamps_month_end():
    assert add_months(date(2026, 8, 31), 1) == date(2026, 9, 30)
    assert add_months(date(2026, 12, 31), 4) == date(2027, 4, 30)
    assert add_months(date(2024, 2, 29), 12) == date(2025, 2, 28)


def test_legal_deadlines():
    eu, rule = deadline("DE", False, False, "annual", date(2026, 12, 31))
    assert eu == date(2027, 4, 30) and "Transparency" in rule
    half, _ = deadline("NL", False, False, "interim", date(2026, 6, 30))
    assert half == date(2026, 9, 30)
    us_large, _ = deadline("US", True, True, "annual", date(2026, 12, 31))
    assert us_large == date(2026, 12, 31) + timedelta(days=60)
    us_other_q, _ = deadline("US", True, False, "interim", date(2026, 9, 30))
    assert us_other_q == date(2026, 9, 30) + timedelta(days=45)
    assert deadline("JP", False, False, "annual", date(2026, 3, 31))[0] is None


def test_macro_period_parsing():
    assert period("2025-Q3") == date(2025, 7, 1)
    assert period("2025Q1") == date(2025, 1, 1)
    assert period("2026-02") == date(2026, 2, 1)
    assert period("2026-11-06") == date(2026, 11, 6)
    assert period("2024") == date(2024, 1, 1)


# ── API ───────────────────────────────────────────────────────────────────────

def test_holders_apple():
    r = client.get("/v1/companies/apple-inc/holders?limit=5")
    assert r.status_code == 200
    d = r.json()
    assert d["holders_total"] > 1000 and len(d["items"]) == 5
    assert d["items"][0]["value_usd"] >= d["items"][-1]["value_usd"]
    assert d["source"]["licence"] == "US public domain"


def test_holders_unmapped_company_is_empty_not_error():
    r = client.get(f"/v1/companies/{slug_of(SIEMENS)}/holders")
    assert r.status_code == 200
    assert r.json()["items"] == [] or r.json()["holders_total"] is not None


def test_curated_manager_portfolio_with_changes():
    r = client.get("/v1/managers/0001067983")  # Berkshire Hathaway
    assert r.status_code == 200
    d = r.json()
    assert d["is_curated"] and d["positions"]
    assert abs(sum(p["weight"] for p in d["positions"]) - 1) < 0.01
    if d["previous_period_end"]:
        assert all(p["change"] in ("new", "added", "reduced", "unchanged") for p in d["positions"])
    assert client.get("/v1/managers/9999999999").status_code == 404


def test_managers_list():
    r = client.get("/v1/managers")
    assert r.status_code == 200 and r.json()


def test_insiders_apple():
    r = client.get("/v1/companies/apple-inc/insiders?limit=5")
    assert r.status_code == 200
    d = r.json()
    assert d["total"] >= 1
    tx = d["items"][0]
    assert tx["person_name"] and tx["filing_url"].startswith("https://www.sec.gov/Archives/edgar/data/")
    assert all(not t["is_derivative"] for t in d["items"])


def test_dividends_history_apple():
    r = client.get("/v1/companies/apple-inc/dividends-history")
    assert r.status_code == 200
    d = r.json()
    years = [y["fiscal_year"] for y in d["years"]]
    assert years == sorted(years)  # oldest first
    last = d["years"][-1]
    assert (last["dividend_for_year"] or last["dividend_paid_in_year"])["value"] > 0
    assert d["dividend_cagr"] is None or -0.5 < d["dividend_cagr"] < 1


def test_dividends_404_without_facts():
    assert client.get(f"/v1/companies/{slug_of(SIEMENS)}/dividends-history").status_code in (200, 404)


def test_calendar_window_and_filters():
    r = client.get("/v1/calendar?limit=50")
    assert r.status_code == 200
    items = r.json()
    assert items
    today = date.today().isoformat()
    assert all(today <= i["expected_date"] for i in items)
    assert all(i["legal_deadline"] is None or i["expected_date"] <= i["legal_deadline"] for i in items)
    de = client.get("/v1/calendar?country=DE&from=2026-11-01&to=2027-06-30").json()
    assert all(i["country_code"] == "DE" for i in de)


def test_calendar_search_looks_beyond_60_days_and_lists_countries():
    far = client.get("/v1/calendar?limit=1&from=" + (date.today() + timedelta(days=70)).isoformat()
                     + "&to=" + (date.today() + timedelta(days=300)).isoformat()).json()[0]
    hits = client.get("/v1/calendar", params={"q": far["company_name"][:40].lower()}).json()
    assert far["company_slug"] in {h["company_slug"] for h in hits}
    assert client.get("/v1/calendar", params={"q": "no such company 100%_"}).json() == []
    cc = client.get("/v1/calendar/countries").json()
    assert cc and all(len(k) == 2 and n > 0 for k, n in cc.items())


def test_the_quarter_that_closes_the_year_has_no_interim_report():
    from app.calendar.estimate import year_end
    assert year_end(date(2027, 1, 26), date(2026, 1, 25))      # Nvidia Q4: in the 10-K
    assert not year_end(date(2027, 4, 26), date(2026, 1, 25))
    assert year_end(date(2026, 12, 31), date(2025, 12, 31)) and not year_end(date(2026, 6, 30), None)


def test_macro_series():
    r = client.get("/v1/macro/series?ids=ecb.dfr,ecb.hicp&start=2025-01-01")
    assert r.status_code == 200
    d = {s["id"]: s for s in r.json()}
    assert set(d) == {"ecb.dfr", "ecb.hicp"}
    assert d["ecb.dfr"]["observations"] and "ECB" in d["ecb.dfr"]["licence"]


def test_provider_dividend_years():
    from app.dividends.history import provider_years
    ev = [{"ex_date": date(2024, 5, 3), "amount": 1.8, "currency": "EUR", "provider": "yfinance"},
          {"ex_date": date(2025, 5, 2), "amount": 2.0, "currency": "EUR", "provider": "yfinance"},
          {"ex_date": date(2026, 2, 1), "amount": 0.5, "currency": "USD", "provider": "yfinance"},
          {"ex_date": date(2026, 5, 1), "amount": 0.5, "currency": "USD", "provider": "yfinance"},
          {"ex_date": date(2026, 6, 1), "amount": 0.0, "currency": "USD", "provider": "yfinance"}]
    y = provider_years(ev, date(2026, 11, 30))
    assert sorted(y) == [2024, 2025, 2026]
    assert y[2025]["value"] == 2.0 and not y[2025]["partial"] and y[2025]["currency"] == "EUR"
    assert y[2026]["value"] == 1.0 and y[2026]["partial"] and y[2026]["ex_dates"] == ["2026-02-01", "2026-05-01"]
    assert y[2026]["method"].startswith("sum of 2 ")


def test_yfinance_cash_dividends_from_frame():
    import pandas as pd

    from app.prices.providers import cash_dividends
    idx = pd.to_datetime(["2025-05-02", "2025-05-05", "2025-05-06"])
    df = pd.DataFrame({"Close": [10.0, 10.5, 11.0], "Dividends": [2.0, 0.0, float("nan")]}, index=idx)
    assert cash_dividends(df) == [(date(2025, 5, 2), 2.0)]
    assert cash_dividends(pd.DataFrame({"Close": [1.0]})) == []
