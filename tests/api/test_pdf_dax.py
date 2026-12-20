"""(2026-11-08): label, unit and plausibility rules found while completing the DAX companies.

Each case is a line or header printed in a real report (CTS Eventim, adidas, IONOS, Volkswagen, DHL, Heidelberg Materials).
"""
import pytest

from app.financials_pdf.mapping import match
from app.financials_pdf.parse import page_scale, split_tokens
from app.financials_pdf.run import match_label


@pytest.mark.parametrize(("statement", "label", "code"), [
    # CTS Eventim, German income statement
    ("IS", "Vertriebskosten", "distribution_costs"),
    ("IS", "Allgemeine Verwaltungskosten", "administrative_expense"),
    ("IS", "Sonstige betriebliche Erträge", "other_operating_income"),
    ("IS", "Betriebsergebnis (EBIT)", "operating_income"),
    ("IS", "Erträge/Aufwendungen aus at equity bilanzierten Unternehmen", "share_of_associates"),
    ("IS", "Finanzerträge", "finance_income"),
    ("IS", "Finanzaufwendungen", "finance_costs"),
    ("IS", "Ergebnis vor Steuern (EBT)", "profit_before_tax"),
    ("IS", "Steuern", "income_tax"),
    ("IS", "Jahresergebnis", "net_income"),
    ("IS", "Aktionäre der CTS KGaA", "net_income_parent"),
    ("IS", "Anteile anderer Gesellschafter", "net_income_nci"),
    ("IS", "Ergebnis je Aktie (in EUR); unverwässert (= verwässert)", "eps_basic"),
    # Volkswagen, English income statement
    ("IS", "Sales revenue", "revenue"),
    ("IS", "Gross result", "gross_profit"),
    ("IS", "Distribution expenses", "distribution_costs"),
    ("IS", "Share of the result of equity-accounted investments", "share_of_associates"),
    ("IS", "Earnings before tax", "profit_before_tax"),
    ("IS", "Income tax income/expense", "income_tax"),
    ("IS", "Earnings after tax", "net_income"),
    ("IS", "Volkswagen AG shareholders", "net_income_parent"),
    # cash flow statements (DHL bridge signs, Deutsche Telekom, BMW)
    ("CF", "= Net cash from operating activities", "operating_cash_flow"),
    ("CF", "Net cash (used in) from investing activities", "investing_cash_flow"),
    ("CF", "Cash inflow/outflow from operating activities", "operating_cash_flow"),
    ("CF", "Cashflow aus laufender Geschäftstätigkeit", "operating_cash_flow"),
    # balance sheets (Heidelberg Materials: note number before totals, "Balance sheet total")
    ("BS", "Balance sheet total", "total_assets"),
    ("BS", "6 Total equity", "total_equity"),
    ("BS", "1 Total shareholders’ equity of Heidelberg Materials AG", "equity_parent"),
    ("BS", "Summe Eigenkapital", "total_equity"),
])
def test_label_mapping(statement, label, code):
    m = match(statement, match_label(label))
    assert m is not None and m[0] == code


def test_partial_revenue_lines_do_not_win_over_total_revenue():
    # IONOS prints "Revenue from contracts with customers" before "Total revenue"
    assert match("IS", match_label("Revenue from contracts with customers")) is None
    assert match("IS", match_label("Total revenue"))[0] == "revenue"


def test_hybrid_capital_line_is_not_parent_income():
    assert match("IS", match_label("Volkswagen AG hybrid capital investors")) is None


def test_bridge_sign_line_before_working_capital_is_not_operating_cash_flow():
    assert match("CF", match_label("= Net cash from operating activities before changes in working capital")) is None


@pytest.mark.parametrize(("line", "label", "tail"), [
    ("Net sales 36 24,811 23,683 4.8%", "Net sales", ["36", "24,811", "23,683"]),  # adidas: trailing % change column
    ("Cost of sales 12,006 11,658 3.0%", "Cost of sales", ["12,006", "11,658"]),
    ("Gross margin 51.6 50.8 0.8pp", "Gross margin", ["51.6", "50.8"]),
])
def test_trailing_percentage_column_is_dropped(line, label, tail):
    assert split_tokens(line) == (label, tail)


@pytest.mark.parametrize(("text", "scale"), [
    ("IONOS Group SE – Consolidated statement of comprehensive income, in €k", 1_000),
    ("in EUR k", 1_000),
    ("in € millions", 1_000_000),
    ("[TEUR] [TEUR]", 1_000),
])
def test_page_scale(text, scale):
    assert page_scale(text) == scale
