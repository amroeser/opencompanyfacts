"""SEC EDGAR ingest. Unit tests run anywhere; integration tests use the dev database and skip without US data.

    .venv/bin/python -m pytest tests/api/test_edgar.py -q
"""
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.financials_us.mapping import CONCEPTS, CORE_INFO, INSTANT
from app.ingest_edgar import currency_of, acceptance_utc, form_title, form_type, select_values
from app.main import app

client = TestClient(app)


# ── unit ───────────────────────────────────────────────────────────────────────
def test_form_type_crosswalk():
    assert form_type("10-K", None) == "AR"
    assert form_type("20-F/A", None) == "AR"
    assert form_type("10-Q", None) == "IR"
    assert form_type("8-K", "2.02,9.01") == "ER"
    assert form_type("8-K", "5.02") == "CR"
    assert form_type("DEF 14A", None) == "REM"
    assert form_type("SC 13G/A", None) == "MAJ"


def test_form_title_is_our_own_wording():
    assert form_title("10-K", "2025-09-27", None) == "Annual report (10-K), period ended 2025-09-27"
    assert "amendment" in form_title("10-Q/A", "2025-06-28", None)


def test_acceptance_time_is_utc_as_its_z_says():
    summer = acceptance_utc("2025-07-31T16:30:00.000Z")
    winter = acceptance_utc("2025-01-30T16:30:00.000Z")
    assert summer.hour == 16 and winter.hour == 16
    assert summer.utcoffset().total_seconds() == 0 and isinstance(summer, datetime)


def test_mapping_uses_core_codes_and_balance_sheet_is_instant():
    assert all(c in CORE_INFO for c in CONCEPTS)
    assert "total_assets" in INSTANT and "revenue" not in INSTANT


def _rec(val, start, end, fy, fp, form, accn, filed):
    r = {"val": val, "end": end, "fy": fy, "fp": fp, "form": form, "accn": accn, "filed": filed}
    if start:
        r["start"] = start
    return r


def test_select_values_first_reported_quarter_not_ytd_and_priority():
    cf = {"facts": {"us-gaap": {
        "Revenues": {"units": {"USD": [
            _rec(100, "2024-01-01", "2024-12-31", 2024, "FY", "10-K", "a1", "2025-02-01"),
            _rec(105, "2024-01-01", "2024-12-31", 2025, "FY", "10-K", "a2", "2026-02-01"),  # restated comparative in a later 10-K
            _rec(30, "2025-04-01", "2025-06-30", 2025, "Q2", "10-Q", "q2", "2025-08-01"),  # quarter
            _rec(55, "2025-01-01", "2025-06-30", 2025, "Q2", "10-Q", "q2", "2025-08-01"),  # year to date -> ignored
        ]}},
        "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [
            _rec(99, "2024-01-01", "2024-12-31", 2024, "FY", "10-K", "a1", "2025-02-01"),  # lower priority concept
        ]}},
        "Assets": {"units": {"USD": [_rec(500, None, "2024-12-31", 2024, "FY", "10-K", "a1", "2025-02-01")]}},
    }}}
    chosen, _ = select_values(cf)
    assert chosen[("revenue", 2024, "FY")]["value"] == 100          # first reported, priority concept
    assert chosen[("revenue", 2025, "Q2")]["value"] == 30           # 3-month value, not YTD
    assert chosen[("total_assets", 2024, "FY")]["value"] == 500     # instant
    assert ("revenue", 2025, "FY") not in chosen                    # the restated 2024 value is not the 2025 primary period


def test_select_values_uses_ifrs_core_concepts_for_foreign_filers():
    cf = {"facts": {"ifrs-full": {"Revenue": {"units": {"EUR": [
        _rec(10, "2024-01-01", "2024-12-31", 2024, "FY", "20-F", "f1", "2025-03-01")]}}}}}
    chosen, _ = select_values(cf)
    assert chosen[("revenue", 2024, "FY")]["unit"] == "EUR"


def test_currency_of_units():
    assert currency_of("revenue", "USD") == "USD"
    assert currency_of("eps_basic", "USD/shares") == "USD"
    assert currency_of("shares_weighted_basic", "shares") == "N/A"


# ── integration (dev DB) ───────────────────────────────────────────────────────
def _apple():
    with connect() as conn:
        return conn.execute("select id::text, slug from companies where cik = '0000320193'").fetchone()


needs_us = pytest.mark.skipif(_apple() is None, reason="US companies not ingested")


@needs_us
def test_apple_is_found_by_autocomplete():
    names = [h["name"].lower() for h in client.get("/v1/companies/autocomplete?q=apple").json()]
    assert any("apple" in n for n in names)


@needs_us
def test_apple_has_annual_reports_from_edgar():
    a = _apple()
    r = client.get(f"/v1/companies/{a['id']}/filings?type=AR&limit=10")
    assert r.status_code == 200
    filings = r.json()
    if not filings:
        pytest.skip("submissions not ingested yet")
    assert any("10-K" in f["title"] for f in filings)
    assert all(f["source_name"] == "SEC EDGAR" for f in filings)


@needs_us
def test_apple_financials_have_revenue_and_balance():
    a = _apple()
    r = client.get(f"/v1/companies/{a['slug']}/financials")
    assert r.status_code == 200
    data = r.json()
    codes = {row["code"] for row in data["rows"]}
    if not codes:
        pytest.skip("facts not ingested yet")
    assert {"revenue", "net_income", "total_assets", "operating_cash_flow"} <= codes
    rev = next(row for row in data["rows"] if row["code"] == "revenue")
    assert all(v["value"] > 1e11 for v in rev["values"].values())  # Apple revenue > USD 100 bn every year
