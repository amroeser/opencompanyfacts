"""PDF statement coverage for MDAX and SDAX reports: thousands in '000 EUR, parenthesised note references,
held-for-sale lines outside the current subtotal, side headings in labels, curated rejections retried, and the PDF
text layer's pages tried before a rejection. Pure unit tests (no database, no network).

    .venv/bin/python -m pytest tests/api/test_pdf_coverage.py -q
"""
import json

from app import pipeline_de
from app.financials_pdf import pagemaps
from app.financials_pdf.parse import _parse_text, page_scale
from app.financials_pdf.run import held_for_sale_part, infer_bs_total, part_label


def test_thousands_written_as_000_eur():
    assert page_scale("CONSOLIDATED STATEMENT OF PROFIT OR LOSS\nin '000 EUR Note 1.1.-31.12.2025") == 1_000  # ProCredit
    assert page_scale("in EUR '000 2025 2024") == 1_000
    assert page_scale("in € million 2025 2024") == 1_000_000


def test_parenthesised_note_reference_is_a_heading_not_a_value():
    # Bilfinger 2025, right half of the balance sheet: "Equity (23)" heads the section, the unlabelled row is its total
    text = "\n".join([
        "C.3 Consolidated balance sheet", "in € million", "Notes Dec. 31, 2025 Dec. 31, 2024",
        "Equity (23)", "Share capital 132.6 132.6", "Capital reserve 762.5 761.4", "Minority interest 13.0 10.4",
        "1,344.7 1,311.3", "Non-current liabilities", "Financial debt 191.8 317.3",
    ])
    page = _parse_text(text, 139)
    assert not any(r.values[0] == -23 for r in page.rows)
    total = next(r for r in page.rows if r.values == [1344.7, 1311.3])
    assert total.label == "Equity"


def test_side_heading_is_dropped_before_the_sum_test():
    assert part_label("assets non-current assets") == "non-current assets"
    assert part_label("aktiva langfristige vermögenswerte") == "langfristige vermögenswerte"
    assert part_label("assets held for sale") == "assets held for sale"  # not a subtotal: unchanged


def test_held_for_sale_outside_the_current_subtotal():
    # TAG Immobilien 2025 (TEUR): non-current + current + held for sale = the unlabelled total, both years
    parts = {"nca": [6_701_340, 6_269_855], "ca": [2_248_514, 1_422_447]}
    assert infer_bs_total(parts, [8_951_243, 7_750_254]) is None
    parts[held_for_sale_part(parts, "zur veräußerung bestimmtes langfristiges vermögen")] = [1_388, 57_952]
    assert "hfs" in parts
    assert infer_bs_total(parts, [8_951_243, 7_750_254]) == "total_assets"
    assert infer_bs_total(parts, [9_000_000, 7_750_254]) is None  # one year off: no total
    parts.update({"eq": [3_322_045, 3_099_853], "ncl": [3_907_655, 3_294_535], "cl": [1_700_000, 1_355_866]})
    assert held_for_sale_part(parts, "liabilities held for sale") == "hfsl"
    parts["hfsl"] = [21_543, 0]
    assert infer_bs_total(parts, [8_951_243, 7_750_254]) == "total_equity_and_liabilities"
    assert held_for_sale_part(parts, "trade payables") is None


def test_curated_rejection_gives_way_to_a_later_automatic_attempt(tmp_path, monkeypatch):
    base, local = tmp_path / "pages.json", tmp_path / "pages.local.json"
    base.write_text(json.dumps({
        "aaa": {"IS": [1], "BS": [2], "rejected": "checked by hand"},
        "bbb": {"IS": [5], "BS": [6]},
    }))
    local.write_text(json.dumps({
        "aaa": {"IS": [10], "BS": [11], "auto": True, "locator": "v2.7"},
        "bbb": {"IS": [7], "BS": [8], "auto": True, "locator": "v2.7"},
    }))
    monkeypatch.setattr(pagemaps, "BASE", base)
    monkeypatch.setattr(pagemaps, "LOCAL", local)
    pages = pagemaps.load()
    assert pages["aaa"]["IS"] == [10]   # the curated rejection is superseded
    assert pages["bbb"]["IS"] == [5]    # an accepted curated map still wins
    assert not pagemaps.superseded({"IS": [1], "rejected": "x"}, {"IS": [1], "rejected": "x"})  # no locator: not newer


def test_pdf_alternative_offers_the_text_layer_pages(tmp_path, monkeypatch):
    from app.financials_pdf import locate
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "r.pdf").write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(pipeline_de, "OBJECTS", tmp_path)
    found = {"IS": [206], "BS": [208, 209], "CF": [212], "fiscal_year_end": "12-31"}
    monkeypatch.setattr(locate, "locate_pdf", lambda path: found)
    alt = pipeline_de.pdf_alternative("raw/r.pdf", {"IS": [187], "BS": [185], "auto": True})
    assert alt == {**found, "parser": "auto"}
    assert pipeline_de.pdf_alternative("raw/r.pdf", {"IS": [206], "BS": [208, 209]}) is None  # same pages
    assert pipeline_de.pdf_alternative("raw/missing.pdf", {"IS": [1], "BS": [2]}) is None
    monkeypatch.setattr(locate, "locate_pdf", lambda path: {})
    assert pipeline_de.pdf_alternative("raw/r.pdf", {"IS": [187], "BS": [185]}) is None


# ───────── plausibility of the income statement (E.ON, Elmos, Nemetschek; 2026-12-01) ─────────

def test_tsd_euro_is_thousands():
    assert page_scale("Konzern-Gewinn- und Verlustrechnung\nin Tsd. Euro Anhang GJ 2025 GJ 2024") == 1_000  # Elmos
    assert page_scale("in tausend Euro 2025 2024") == 1_000


def test_detached_minus_signs_are_joined_only_when_every_value_has_one():
    from app.financials_pdf.parse import join_detached_signs
    assert join_detached_signs(["–", "45,025", "–", "40,489"], 2) == ["-45,025", "-40,489"]
    assert join_detached_signs(["–", "12.3"], 2) == ["–", "12.3"]           # nil, then a value
    assert join_detached_signs(["5", "–", "12.3"], 2) == ["5", "–", "12.3"]  # note, nil, value
    assert join_detached_signs(["(3.8)", "–", "37.886", "–", "33.038"], 2) == ["(3.8)", "-37.886", "-33.038"]  # Hypoport 2023
    assert join_detached_signs(["(3.10)", "8.463", "–", "2.941"], 2) == ["(3.10)", "8.463", "-2.941"]
    assert join_detached_signs(["–", "–"], 2) == ["–", "–"]
    text = "Statement of comprehensive income\nThousands of € 2025 2024 [Notes]\nRevenues 1,191,232 995,565 [1]\n" \
           "Cost of goods and services – 45,025 – 40,489 [3]\nOther income 12,801 11,753 [2]"
    rows = {r.label: r.values for r in _parse_text(text, 181).rows}
    assert rows["Cost of goods and services"] == [-45025.0, -40489.0]


def test_operating_income_as_a_total_of_income_lines_is_not_the_operating_result():
    from app.financials_pdf.run import income_total
    rev = [1_191_232.0, 995_565.0]
    assert income_total("Operating income", [1_204_033.0, 1_007_318.0], rev)     # Nemetschek: revenue + other income
    assert not income_total("Operating result (EBIT)", [297_963.0, 234_224.0], rev)
    assert not income_total("Operating income", [297_963.0, 234_224.0], rev)
    assert not income_total("Operating income", [1_204_033.0, 1_007_318.0], None)


def test_german_net_income_and_ebit_labels_map():
    from app.financials_pdf.mapping import match
    assert match("IS", "Konzernüberschuss/-fehlbetrag")[0] == "net_income"            # E.ON
    assert match("IS", "Ergebnis aus fortgeführten Aktivitäten vor Zinsergebnis und Steuern")[0] == "operating_income"
    assert match("IS", "Unverwässertes/verwässertes Ergebnis je Aktie")[0] == "eps_basic"  # Elmos


def test_gate_rejects_scale_and_label_errors_a_balance_check_cannot_see():
    from app.pipeline_de import implausible_values
    # Elmos 2025 read in millions instead of thousands: balanced, but 17 billion shares behind EPS of 5.88
    elmos = {2025: {"revenue": 582_632e6, "total_assets": 829_189e6, "net_income": 101_158e6, "eps_basic": 5.88}}
    assert "shares" in implausible_values(elmos)
    elmos_ok = {2025: {"revenue": 582_632e3, "total_assets": 829_189e3, "net_income": 101_158e3, "eps_basic": 5.88}}
    assert implausible_values(elmos_ok) is None
    # Nemetschek: "Operating income" (revenue plus other income) above revenue
    nem = {2025: {"revenue": 1_191_232e3, "operating_income": 1_204_033e3, "total_assets": 2_118_214e3}}
    assert "operating income above revenue" in implausible_values(nem)
    # a holding (Porsche SE style): small revenue, large result from investments, passes
    holding = {2025: {"revenue": 0.1e9, "operating_income": 2e9, "total_assets": 40e9}}
    assert implausible_values(holding) is None
    # one column read in another unit
    mixed = {2025: {"revenue": 78_704e6}, 2024: {"revenue": 80_119e3}}
    assert "times apart" in implausible_values(mixed)
    eon = {2025: {"revenue": 78_704e6, "total_assets": 110_685e6, "net_income": 2_280e6, "net_income_parent": 1_734e6,
                  "eps_basic": 0.66, "operating_income": 4_062e6}}
    assert implausible_values(eon) is None


def test_second_sum_match_is_left_to_the_label_and_lettered_notes_are_dropped():
    from app.financials_pdf.run import infer_side_total, match_label
    # LEG 2025 (EUR m): the liabilities total equals non-current + current + held-for-sale assets as well
    parts = {"nca": [20_012.6, 18_383.2], "ca": [950.7, 1_061.0], "hfs": [67.3, 141.0]}
    assert infer_side_total(parts, [21_030.6, 19_585.2], set()) == "total_assets"
    assert infer_side_total(parts, [21_030.6, 19_585.2], {"total_assets"}) is None
    assert part_label("eigenkapital e.8") == "eigenkapital"
    assert match_label("Sachanlagen E.2") == "Sachanlagen"


def test_units_columns_and_titles_of_the_sdax_reports():
    from app.financials_pdf.locate import score_page
    from app.financials_pdf.parse import opening_columns
    assert page_scale("Konzern-Kapitalflussrechnung\n01.01.2025 01.01.2024 EUR Anhang") == 1        # ATOSS: plain euros
    assert page_scale("Konzern-Bilanz\nin Mio. € Anhang 31.12.2025 31.12.2024") == 1_000_000
    assert page_scale("Bilanz\nin TEUR Anhang 31.12.2025") == 1_000
    # pbb: opening balance as a third column
    assert opening_columns("in Mio. € Note 31.12.2025 31.12.2024 1.1.2024") == {2}
    page = _parse_text("Bilanz\nAktiva\nin Mio. € Note 31.12.2025 31.12.2024 1.1.2024\nBarreserve 9, 50 1.558 2.010 2.728\n"
                       "Forderungen an Kunden 697 633 324", 103)
    assert page.years == [2025, 2024]
    assert [r.values for r in page.rows] == [[1558.0, 2010.0], [697.0, 633.0]]
    # Medios: a "∆ in %" column after the two years
    page = _parse_text("Konzern-Bilanz\nin Tsd. € Anhang 31.12.2025 31.12.2024 ∆ in %\nVorräte 19 93.318 92.448 0,9\n"
                       "Sachanlagen 17 41.024 41.283 -0,6", 157)
    assert [r.values for r in page.rows] == [[93318.0, 92448.0], [41024.0, 41283.0]]
    # AIXTRON: the cash flow statement names balance-sheet items but is not the balance sheet
    cf = "KONZERNABSCHLUSS\nKonzern-Kapitalflussrechnung\nin EUR Tsd. Anhang 2025 2024\n" + "\n".join(
        f"Veränderung Vorräte Eigenkapital Verbindlichkeiten Sachanlagen Zahlungsmittel {i} 1.{i:03d} 2.{i:03d}" for i in range(20))
    assert score_page(cf, "BS") == 0
    assert score_page(cf, "CF") > 0


def test_bare_side_total_under_both_sides():
    from app.financials_pdf.mapping import match
    from app.financials_pdf.run import second_side_total
    assert second_side_total({"total_assets"}) == "total_equity_and_liabilities"     # HUGO BOSS "Total", Medios "Bilanzsumme"
    assert second_side_total(set()) is None
    assert second_side_total({"total_assets", "total_equity_and_liabilities"}) is None
    assert match("BS", "Summe der Aktiva")[0] == "total_assets"                      # pbb
    assert match("BS", "Summe der Passiva")[0] == "total_equity_and_liabilities"
    parts = {"eq": [1_557_676.0], "ncl": [1_020_730.0], "cl": [1_142_763.0]}
    assert infer_bs_total(parts, [3_721_169.0]) == "total_equity_and_liabilities"


def test_wrapped_cash_flow_subtotals_keep_their_last_line():
    """'Cashflow aus der operativen / Geschäftstätigkeit' wrapped in a two-column statement (TeamViewer 2025): the line with the values
    reads only 'Geschäftstätigkeit'. In a cash flow statement that still names the subtotal; elsewhere it names nothing."""
    from app.financials_pdf import mapping as mp
    assert mp.match("CF", "Geschäftstätigkeit")[0] == "operating_cash_flow"
    assert mp.match("CF", "operativen Geschäftstätigkeit")[0] == "operating_cash_flow"
    assert mp.match("CF", "Finanzierungstätigkeit")[0] == "financing_cash_flow"
    assert mp.match("CF", "Investitionstätigkeit")[0] == "investing_cash_flow"
    assert mp.match("IS", "Geschäftstätigkeit") is None
    assert mp.match("CF", "Cashflow aus der Geschäftstätigkeit")[0] == "operating_cash_flow"
