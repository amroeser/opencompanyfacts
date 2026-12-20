"""Texts the server writes for data, prices, data status, instruments and valuation follow the request's language
(app.i18n): English by default, German when asked for. Pure: no database."""
from datetime import date

import pytest

from app.i18n import API_LANG, pick
from app.prices import ATTRIBUTION
from app.prices.metrics import derive_inputs, market_metrics
from app.routers import data, data_status, instruments
from app.valuation import bridge, multiples, report, standards


@pytest.fixture
def de():
    token = API_LANG.set("de")
    yield
    API_LANG.reset(token)


def test_english_by_default():
    assert pick(data.REASONS["yoy_jump"]).startswith("Changes by more than 60%")
    assert {m["code"]: m["label"] for m in market_metrics(10.0, 100.0, {"eps_diluted": 1.0})}["pe"] == "P/E"
    assert multiples.labels()["pe"] == "P / E" and multiples.LABELS["pe"] == "P / E"
    assert report.sections()[0]["title"] == report.SECTIONS[0]["title"]
    assert instruments.note().startswith("Reference data as reported to ESMA")
    assert pick(ATTRIBUTION["manual"]) == "Prices: entered by the user"


def test_german_texts(de):
    assert pick(data.REASONS["yoy_jump"]).startswith("Ändert sich um mehr als 60 %")
    assert pick(data_status.EXPLAIN["ready"]) == "Standardisierte Zahlen liegen vor."
    m = {m["code"]: m for m in market_metrics(10.0, 100.0, {"eps_diluted": 1.0, "dividends_per_share": 0.5})}
    assert m["pe"]["label"] == "KGV" and m["dividend_yield"]["label"] == "Dividendenrendite" and m["market_cap"]["label"] == "Marktkapitalisierung"
    _, _, notes = derive_inputs({"eps_basic": 1.0})
    assert notes[0].startswith("Das KGV beruht auf dem unverwässerten")
    assert multiples.labels()["pe"] == "KGV" and multiples.LABELS["pe"] == "P / E"      # keys and the English table stay
    assert multiples.comparability_note({"oics_code": "TC.1.2.3"}, {"oics_code": "TC.1.2.3"}) == "gleiche OICS-Branche"
    b = bridge.net_debt_bridge({"financial_debt": 10.0, "cash": 3.0})
    assert b["items"][0]["label"] == "Finanzverbindlichkeiten" and b["items"][0]["code"] == "financial_debt" and b["net_debt"] == 7.0
    assert report.sections()[2]["title"] == "Bewertung" and report.SECTIONS[2]["title"] == "Valuation"
    assert report.product_types()["comment"]["label"] == "Kommentar" and report.default_disclaimer().startswith("Dieses Dokument")
    cl = report.checklist({"product_type": "comment"})
    assert any(i["label"] == "Haftungsausschluss enthalten" for i in cl["items"])
    rows = standards.benchmark_warnings({"wacc": 0.20})
    assert rows[0]["status"] == "justify" and rows[0]["note"].startswith("Der WACC weicht")
    assert standards.kpmg_2024()["values"]["mrp"]["label"] == "Durchschnittliche Marktrisikoprämie"
    assert instruments.sources()[0]["name"].startswith("ESMA-Referenzdatensystem")
    assert pick(ATTRIBUTION["manual"]) == "Kurse: vom Nutzer eingegeben"
    assert multiples.forecast_years(date(2026, 3, 1), 2025) == [2026, 2027]       # logic unchanged
