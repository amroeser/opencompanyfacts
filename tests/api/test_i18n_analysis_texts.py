"""Texts the server writes for market data, analysis (cash flow, DCF, fair value), banks, OICS, KPIs and decision support
follow the request's language (app.i18n): English by default, German when asked for. Keys stay English. Pure: no database."""
import pytest

from app.analysis import cashflow, suitability
from app.dss import profile, scoring
from app.i18n import API_LANG, pick
from app.routers import kpis, market
from app.routers.banks import LABELS, NOTE


@pytest.fixture
def de():
    token = API_LANG.set("de")
    yield
    API_LANG.reset(token)


ROWS = [{"fiscal_year": y, "cash_conversion": 0.5, "accruals_ratio": 0.2, "capex_to_da": 0.5, "fcf": -1.0, "net_income": 5.0}
        for y in (2023, 2024)]
SEC_ROW = {"regulator": "SEC", "accession": "0000000000-24-000001", "issuer_cik": "320193", "transaction_code": "P",
           "shares": 10, "price": 2.0, "person_name": "X", "relationship": None, "form": "4", "filed_on": None,
           "transaction_date": None, "security_title": None, "acquired_disposed": "A", "is_derivative": False}


def test_english_by_default():
    assert cashflow.flags(ROWS)[0]["message"].startswith("Operating cash flow below 80%")
    assert suitability.not_applicable({"oics_code": "FI.BK"}).startswith("No cash-flow valuation: this company is a bank.")
    assert market.insider_item(SEC_ROW).code_label == "Open-market purchase"
    assert kpis.cagr([], 3).null_reason == "no data"
    assert profile.questionnaire()["tolerance"][0]["question"].startswith("How long")
    assert scoring.risk_fit(None, "neutral")["text"].startswith("Without share prices")
    assert pick(LABELS["total_assets"]) == "Total assets" and pick(NOTE).startswith("Supervisory data")


def test_german_when_asked(de):
    flags = cashflow.flags(ROWS)
    assert [f["code"] for f in flags] == ["low_cash_conversion", "high_accruals", "capex_below_da", "negative_fcf_positive_profit"]
    assert flags[0]["message"].startswith("Operativer Cashflow in 2 Jahren")
    assert "eine Bank" in suitability.not_applicable({"oics_code": "FI.BK"})
    assert market.insider_item(SEC_ROW).code_label == "Kauf am Markt"
    assert kpis.cagr([], 3).null_reason == "keine Daten"
    q = profile.questionnaire()
    assert q["tolerance"][0]["question"].startswith("Wie lange") and q["tolerance"][0]["id"] == "horizon"
    fit = scoring.risk_fit("seeking", "averse")
    assert fit["fits"] is False and "risikofreudig" in fit["text"] and fit["company_class"] == "seeking"
    assert pick(LABELS["total_assets"]) == "Bilanzsumme" and pick(NOTE).startswith("Aufsichtsdaten")


def test_dss_criteria_keep_the_english_key(de):
    out = scoring.performance({"available": True, "performance": {"full": {"sharpe": 1.0, "sortino": 1.0},
                                                                  "one_year": {"annual_return": 0.1}}})
    assert out["criteria"][0]["name"] == "Sharpe ratio (full period)"
    assert out["criteria"][0]["label"] == "Sharpe-Ratio (gesamter Zeitraum)"


def test_dcf_bridge_and_trace_labels(de):
    from app.analysis.dcf import bridge
    steps = bridge({"pv_fcff_sum": 1.0, "pv_terminal_value": 2.0, "enterprise_value": 3.0, "net_debt": 1.0,
                    "minorities": 0.0, "pensions": 0.0, "equity_value": 2.0})
    assert [s["label"] for s in steps] == ["Barwert der prognostizierten FCFF", "Barwert des Endwerts", "Unternehmenswert",
                                           "Nettoverschuldung", "Eigenkapitalwert"]
