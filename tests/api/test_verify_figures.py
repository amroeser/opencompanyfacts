"""app.verify_figures: figures against the report's text (pure parts)."""
from app.verify_figures import check, prints, readings, rows_for

EN = """<!-- page 5 -->
Consolidated balance sheet
in € m 2025 2024
Goodwill 100 90
Total assets 1,435,067 1,387,177
Total shareholders’ equity 66,933 66,276
Noncontrolling interests 1,562 1,448
Total equity 80,203 79,432
Total liabilities and equity 1,435,067 1,387,177
Deposits and other liabilities 900 800
"""
DE = """<!-- page 7 -->
Konzern-Gewinn- und Verlustrechnung
1. Umsatzerlöse 16 458.834.817,17 406.384.082,96
Steuern vom Einkommen und vom Ertrag -9.148 -15.288
Periodenergebnis 28.518 33.523
Ergebnis je Aktie 0,92 0,99
"""


def test_numbers():
    assert (1234.0, 0) in readings("1,234") and (1.234, 3) in readings("1,234")
    assert (-92.9, 1) in readings("(92,9)")
    assert prints("80,203", 80_203e6) and prints("28.518", 28_518e3) and prints("(92,9)", -92.9e6)
    assert not prints("3", 3e9) and not prints("80,203", 82_285e6)


def test_total_equity_is_not_shareholders_equity():
    assert check(EN, "total_equity", 80_203e6)["result"] == "confirmed"
    bad = check(EN, "total_equity", 66_933e6)
    assert bad["result"] == "mismatch" and "80,203" in bad["line"]
    assert check(EN, "total_assets", 1_435_067e6)["result"] == "confirmed"
    assert check(EN, "total_assets", 1_440_000e6)["result"] == "mismatch"


def test_german_statement():
    assert check(DE, "revenue", 458_834_817.17)["result"] == "confirmed"  # note number before the amount
    assert check(DE, "net_income", 28_518e3)["result"] == "confirmed"
    assert check(DE, "net_income", 3_925_606.5)["result"] == "mismatch"
    assert check(DE, "net_income", None)["result"] == "no value"
    assert check("", "net_income", 1e6)["result"] == "no evidence"


def test_wrapped_label():
    assert rows_for("Total equity\n80,203 79,432", "total equity")[0][1][:1] == ["80,203"]


def test_parent_company_balance_sheet_is_no_evidence_against_the_group():
    md = ("<!-- page 44 -->\nBilanz der Verbio SE nach HGB (Kurzfassung)\nMio. EUR 2024/2025 2023/2024\nAktiva\nImmaterielle Vermögensgegenstände 1,0 1,0\n"
          "Vorräte 342,2 333,5\nForderungen gegen verbundene Unternehmen 264,8 236,4\nRechnungsabgrenzungsposten 0,8 0,5\nEigenkapital 1.058,1 1.159,4\n"
          "Rückstellungen 32,1 42,4\nVerbindlichkeiten 385,5 325,8\n<!-- page 103 -->\nKonzernbilanz\nTEUR 30.06.2025 30.06.2024\nVorräte 10.000 11.000\n"
          "Summe Eigenkapital 746.289 928.216\nSumme langfristige Schulden 228.369 234.466\n")
    assert check(md, "total_equity", 746289000.0)["result"] == "confirmed"
    assert check(md, "total_equity", 1058100000.0)["result"] == "mismatch"


def test_the_prior_years_column_is_a_mismatch():
    md = ("<!-- page 153 -->\nKonzernbilanz\nin Mio. €\n31.12.2022\n(angepasst) 31.12.2023\nGezeichnetes Kapital 795,8 814,6\nEigenkapital 34.438,8 29.944,6\n"
          "Rückstellungen 655,7 606,9\nSchulden 66.950,8 62.051,3\n")
    assert check(md, "total_equity", 29944600000.0, 2023)["result"] == "confirmed"
    assert check(md, "total_equity", 34438800000.0, 2023)["result"] == "mismatch"


def test_a_proven_sum_and_a_footnote_digit():
    from app.verify_figures import check
    ionos = """<!-- page 5 -->
Consolidated statement of comprehensive income
Note 2021 2020
Revenue from contracts with customers 5 1,059,990 944,373
Revenue from contracts with related parties 6 43,307 43,908
Cost of sales 7 -535,401 -450,675
Gross profit 567,896 537,606
Income taxes 16 -36,203 -41,970
Net income 61,938 75,990
attributable to shareholders 60,923 75,513
"""
    assert check(ionos, "revenue", 1_103.297e6, 2021, 5)["result"] == "confirmed"
    assert check(ionos, "revenue", 1_203.297e6, 2021, 5)["result"] != "confirmed"
    pse = """<!-- page 194 -->
1
 Die Vorjahreswerte wurden angepasst.
Konzern-Gewinn- und Verlustrechnung
Mio. € Anhang 2024 2024 2023 2023
Ergebnis aus at Equity bewerteten Anteilen – 19.861 5.2081
Beteiligungsergebnis – 19.878 5.2081
Ergebnis vor Steuern – 20.150 5.1221
Ergebnis nach Steuern – 20.017 5.0741
"""
    assert check(pse, "net_income", -20_017e6, 2024, 194)["result"] == "confirmed"
    assert check(pse, "net_income", 5_074e6, 2024, 194)["result"] != "confirmed"
