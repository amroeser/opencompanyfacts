"""Second look at printed statement rows (app.financials_pdf.more), short reports, ratios that stay with one period. No database."""
from __future__ import annotations

from datetime import date

import pytest

from app import current
from app.financials_pdf import more
from app.report_content import hypotheses as HY
from app.report_content.content import money
from app.report_pdf import html as H
from app.report_pdf import planning as P
from tests.api.test_report_pdf import hist, model


def row(label, v, code=None, section=""):
    return {"label": label, "section": section, "code": code, "values": [v] if v is not None else []}


def named(st, rows):
    return {rows[i]["label"]: c for i, c in more.classify(st, rows, {r["code"] for r in rows if r["code"]}).items()}


@pytest.mark.parametrize("raw,want", [("Materialaufwand III.4.", "materialaufwand"), ("– Gezahlte Zinsen", "gezahlte zinsen"), ("7. Abschreibungen (6.)", "abschreibungen"), ("Leasingverbindlichkeiten 17. / 32.", "leasingverbindlichkeiten"), ("Sachanlagen", "sachanlagen")])
def test_labels_lose_numbers_of_notes(raw, want):
    assert more.clean(raw) == want


def test_debt_is_long_or_short_by_its_proven_subtotal():
    rows = [row("AKTIVA, GESAMT", 848, "total_assets"), row("Finanzielle Verbindlichkeiten 17.", 151), row("Leasingverbindlichkeiten 17. / 32.", 147), row("Pensionen und ähnliche Verpflichtungen 21.", 10), row("Langfristiges Fremdkapital", 308, "total_noncurrent_liabilities"),
            row("Finanzielle Verbindlichkeiten 17.", 7), row("Leasingverbindlichkeiten 17. / 32.", 41), row("Sonstige Verbindlichkeiten", 171), row("Kurzfristiges Fremdkapital", 219, "total_current_liabilities")]
    got = more.classify("BS", rows, {"total_assets", "total_noncurrent_liabilities", "total_current_liabilities"})
    assert got == {1: "noncurrent_borrowings", 2: "noncurrent_lease_liabilities", 3: "pension_liabilities", 5: "current_borrowings", 6: "current_lease_liabilities"}
    rows[4]["values"] = [999.0]          # the subtotal does not add up: nothing is said about these rows
    rows[8]["values"] = [999.0]
    assert not {c for c in more.classify("BS", rows, set()).values()} & {"noncurrent_borrowings", "current_borrowings"}


def test_other_financial_liabilities_are_not_debt():
    assert "Sonstige finanzielle Verbindlichkeiten" not in named("BS", [row("Summe Aktiva", 9, "total_assets"), row("Sonstige finanzielle Verbindlichkeiten", 5, section="Langfristige Schulden")])


def test_cash_flow_total_must_fit():
    rows = [row("CASHFLOW AUS OPERATIVER GESCHÄFTSTÄTIGKEIT", 86), row("x", -47, "investing_cash_flow"), row("y", -43, "financing_cash_flow"), row("Veränderung", -4)]
    assert named("CF", rows) == {"CASHFLOW AUS OPERATIVER GESCHÄFTSTÄTIGKEIT": "operating_cash_flow"}
    rows[3]["values"] = [500.0]
    assert named("CF", rows) == {}


def test_proceeds_are_not_investment_and_parts_are_not_the_total():
    assert named("CF", [row("Einzahlungen aus dem Verkauf von Sachanlagen", 5), row("Investitionen in Sachanlagevermögen", -14)]) == {"Investitionen in Sachanlagevermögen": "capex"}
    assert named("IS", [row("7. Abschreibungen auf Nutzungsrechte aus Leasing", -125), row("8. Übrige Abschreibungen", -90)]) == {}
    assert named("BS", [row("Forderungen aus Lieferungen und Leistungen und sonstige Forderungen", 312, section="Langfristige Vermögenswerte"),
                        row("Forderungen aus Lieferungen und Leistungen und sonstige Forderungen", 8031, section="Kurzfristige Vermögenswerte"), row("Summe Aktiva", 9000, "total_assets")]) == {"Forderungen aus Lieferungen und Leistungen und sonstige Forderungen": "trade_receivables"}


def test_a_column_of_note_numbers_is_no_column_of_years():
    assert more.note_column_rows([[668091.0, -9.0]] * 8 + [[936018.0, 900000.0]]) == set(range(8))
    assert more.note_column_rows([[668091.0, -9.0]] + [[5000.0, 4000.0]] * 9) == set()


def test_a_ratio_the_quarters_cannot_give_is_wholly_the_years():
    c = current.Current("x", currency="USD", fy=2025, fy_end=date(2025, 12, 31), basis="ttm", period_end=date(2026, 9, 30), shares=10.0,
                        values={"eps_diluted": 2.0, "net_income_parent": 20.0, "total_equity": 50.0}, on={"eps_diluted": ("ttm", date(2026, 9, 30))},
                        annual={"eps_diluted": 1.0, "total_debt": 30.0, "cash": 10.0, "ebitda": 25.0, "operating_cash_flow": 15.0, "capex": 5.0, "total_equity": 40.0})
    r = current.ratios(c, 20.0)
    assert r["pe"]["value"] == 10 and r["ev_ebitda"]["value"] == pytest.approx(220 / 25) and r["ev_ebitda"]["basis"] == "fy" and r["fcf_yield"]["value"] == pytest.approx(0.05) and r["fcf_yield"]["basis"] == "fy"
    c.values["ebitda"] = -3.0         # a loss of today is not hidden behind last year's profit
    assert current.ratios(c, 20.0)["ev_ebitda"]["value"] is None


def test_working_capital_counts_what_staff_and_contracts_lend():
    a = P.drivers(hist(), 0.01)[0]["nwc_pct"]
    b = P.drivers(hist(total_current_assets=[400] * 6, total_current_liabilities=[300] * 6, current_borrowings=[10] * 6), 0.01)[0]["nwc_pct"]
    assert 0 <= b < a


def test_growth_that_slows_down_every_year_starts_at_the_last_rate():
    h = hist(revenue=[678, 900, 1136, 1297, 1400, 1470])
    assert P.trend_growth(h, 2022, 2025) == pytest.approx(0.05, abs=0.001)


def test_small_numbers_keep_a_decimal():
    assert money(18.147e6, "EUR") == "18,1 Mio. EUR" and money(1465e6, "EUR") == "1.465 Mio. EUR"


def test_a_margin_below_its_average_is_a_question_of_coming_back():
    m = model()
    r = {"ebit_margin": {2020: 0.10, 2021: 0.10, 2022: 0.10, 2023: 0.02, 2024: 0.03, 2025: 0.04}}
    h = next(x for x in HY.by_rule(m, r, None) if x["measure"] == "ebit_margin")
    assert "kehrt" in h["statement"] and h["status"] == "open"


def test_a_report_without_a_value_is_short_and_has_no_picture_pages():
    m = model("short", missing=["history"])
    doc, info = H.render(m, [])
    assert info["pages"] <= 14 and "Kapitel 4" not in "".join(t for _, t, _ in info["toc"])


def test_an_incomplete_newest_period_does_not_replace_the_year():
    from app.report_pdf import data
    h = hist()
    on = {"revenue": ("ttm", None), "net_income_parent": ("ttm", None)}
    cur = current.Current("x", currency="EUR", fy=2025, fy_end=date(2025, 12, 31), basis="ttm", period_end=date(2026, 9, 30), values={"revenue": 1.0, "net_income_parent": 1.0}, on=on)
    data.add_ltm(None, h, {}, cur)
    assert h.ltm is None and h.years[-1] == 2025
