"""Key figures from report text: only what the page's own arithmetic proves (rows cut from real report pages)."""
from datetime import date

from app.analysis import suitability
from app.analysis.loaders import fill_shares
from app.financials_pdf import ixbrl
from app.financials_pdf import textread as tr
from app.share_units import factor, implied_shares

VOSSLOH_BS = """Aktiva in Mio.€ Anhang 31.12.2025 31.12.2024
Immaterielle Vermögenswerte (9) 757,2 360,4
Sachanlagen (10) 497,1 373,6
Langfristige Vermögenswerte 1.376,6 823,9
Vorräte (16) 251,5 246,9
Kurzfristige Vermögenswerte 750,2 666,9
Vermögenswerte 2.126,8 1.490,8
Passiva in Mio.€ Anhang 31.12.2025 31.12.2024
Gezeichnetes Kapital (22.1) 54,8 54,8
Eigenkapital ohne Anteile anderer Gesellschafter 759,5 726,1
Anteile anderer Gesellschafter (22.6) 56,2 25,8
Eigenkapital 815,7 751,9
Langfristige Schulden 626,4 225,4
Kurzfristige Schulden 684,7 513,5
Eigenkapital und Schulden 2.126,8 1.490,8
"""

JOST_BS = """in TEUR Anhang 31.12.2025 31.12.2024
Sachanlagen (12) 234.962 195.328
839.291 549.593
Vorräte (17) 261.175 180.351
707.712 454.995
Summe Aktiva 1.547.003 1.004.588
Passiva
Eigenkapital
Gezeichnetes Kapital 14.900 14.900
Kapitalrücklage 306.048 344.161
Nicht beherrschende Anteile 1.473 0
328.149 405.450
Langfristige Schulden
Pensionsverpflichtungen (22) 44.609 47.898
691.934 327.681
Kurzfristige Schulden
Sonstige Rückstellungen (23) 34.480 18.687
526.920 271.457
Summa Passiva 1.547.003 1.004.588
"""

STABILUS_IS = """für das am 30. September 2025 endende Geschäftsjahr
IN TAUSEND € Anhang 2025 2024
Umsatzerlöse 5 1.296.135 1.305.926
Umsatzkosten 6 – 943.907 – 963.635
Bruttoergebnis vom Umsatz 352.228 342.291
Ergebnis vor Steuern 41.071 100.355
Ertragsteuern 12 – 16.871 – 28.325
Periodenergebnis 24.200 72.030
davon den nicht beherrschenden Anteilen zuzurechnen 1.111 1.852
davon den Anteilseignern von Stabilus zuzurechnen 23.089 70.178
"""


def bs(text, fy=2025, unit=None):
    return {k: v[0] for k, v in tr.read_pages({1: text}, fy, "BS", unit).items()}


def income(text, fy=2025, unit=None):
    return {k: v[0] for k, v in tr.read_pages({1: text}, fy, "IS", unit).items()}


def near(a, b):
    return a is not None and abs(a - b) < 1e-3 * abs(b)


def test_balance_sheet_with_equity_named_only_by_its_row():
    got = bs(VOSSLOH_BS)
    assert near(got["total_assets"], 2126.8e6) and near(got["total_equity"], 815.7e6)


def test_unlabelled_subtotal_of_the_liabilities_is_never_the_equity():
    got = bs(JOST_BS)
    assert near(got["total_assets"], 1547.003e6) and near(got["total_equity"], 328.149e6)


def test_a_balance_sheet_that_does_not_add_up_gives_no_equity():
    assert "total_equity" not in bs(VOSSLOH_BS.replace("815,7", "915,7"))


def test_income_statement_with_detached_minus_signs():
    got = income(STABILUS_IS)
    assert near(got["revenue"], 1296.135e6) and near(got["net_income"], 24.2e6)


def test_two_rows_of_revenue_are_not_the_first_row():
    got = income("""in €k
Note 2021 2020
Revenue from contracts with customers 5 1,059,990 944,373
Revenue from contracts with related parties 6 43,307 43,908
Cost of sales 7 -535,401 -450,675
Gross profit 567,896 537,606
Pre-tax result 98,141 117,960
Income taxes 16 -36,203 -41,970
Net income 61,938 75,990
""", 2021)
    assert near(got["revenue"], 1_103.297e6) and near(got["net_income"], 61.938e6)  # both rows, never the first one alone


def test_comprehensive_income_is_not_net_income():
    got = income("""in € thousand
2022 2021
Net profit / loss 24,524 16,015
Foreign currency adjustment -1,140 3,323
Total income and expenses reported in the reporting period 23,912 20,372
Thereof equity holders of SÜSS MicroTec SE 23,912 20,372
Thereof non-controlling interests 0 0
""", 2022)
    assert got.get("net_income") != 23.912e6


def test_the_column_header_decides_the_year():
    older_first = VOSSLOH_BS.replace("31.12.2025 31.12.2024", "31.12.2024 31.12.2025")
    assert near(bs(older_first)["total_equity"], 751.9e6)
    assert bs(VOSSLOH_BS, fy=2023) == {}  # filed under another year: nothing is read
    assert tr.current_first("Mio. € Notes\n1 Oct 2022\nto 30 Sep 2023\n1 Oct 2021\nto 30 Sep 2022\nIncome 9 109,577 (98,883)", 2023) is True
    assert tr.current_first("in Mio. € Erläuterungen\n31.12.2022\n(angepasst) 31.12.2023\nKapital 795,8 814,6", 2023) is False
    assert tr.current_first("für die Zeit vom 1. Oktober 2024 bis 30. September 2025\n(in Tsd. Euro) Anhang 2025 2024\nUmsatz 4 986.210 957.091", 2025) is True


def test_units_first_named_on_the_page():
    assert tr.unit_of(["T € Anhang 2025 2024\nUmsatz 1 2\nDas Ergebnis beträgt +474,3 Mio. Euro"]) == 1000


def test_unit_is_not_lent_by_the_next_statement():
    # Alexanderwerk 2024: balance sheet in full euros with "Konzern-anhang" split over two lines, cash flow statement in T€ on the next page
    bs = "Konzernbilanz nach IFRS\nAktiva\nin € Konzern- 31.12.2024 31.12.2023\nanhang\nSumme 42.006.626 44.753.013"
    cf = "Konzern-Kapitalflussrechnung\nin T€ 2024 2023\nCashflow aus der laufenden Geschäftstätigkeit 1 2"
    assert tr.unit_of([bs]) == 1
    assert tr.unit_of(["Passiva\nSumme 42.006.626 44.753.013", cf]) is None
    assert tr.unit_of(["Aktiva\nSumme 1 2", "Passiva\nin T€ 2024 2023\nSumme 1 2"]) == 1000


def test_swapped_columns_are_found_and_right_ones_are_not():
    page = "in Mio. €\n31.12.2022\n(angepasst) 31.12.2023\n" + "\n".join(f"Zeile {w} {a},5 {b},5" for w, a, b in (
        ("eins Kapital", 795, 814), ("zwei Rücklage", 515, 268), ("drei Schulden", 655, 606), ("vier Steuern", 241, 260)))
    def rows(swap):
        out = []
        for w, a, b in (("eins Kapital", 795.5, 814.5), ("zwei Rücklage", 515.5, 268.5), ("drei Schulden", 655.5, 606.5), ("vier Steuern", 241.5, 260.5)):
            out.append({"statement": "BS", "page": 1, "label": f"Zeile {w}", "cur": a if swap else b, "prev": b if swap else a})
        return out
    assert tr.swapped_pages(rows(True), {1: page}, 2023) == [("BS", 1)]
    assert tr.swapped_pages(rows(False), {1: page}, 2023) == []


def test_a_figure_must_fit_its_company():
    years = {2024: {"revenue": 1e9, "total_assets": 2e9}, 2025: {"total_assets": 2e9}}
    assert tr.fits("revenue", 1.1e9, 2025, years)
    assert not tr.fits("revenue", 1.1e6, 2025, years)  # unit
    assert not tr.fits("revenue", 1e9, 2025, years)  # last year's figure
    assert not tr.fits("total_equity", 3e9, 2025, years)
    assert not tr.fits("net_income", 266e9, 2025, years)


def test_share_counts_in_millions():
    assert factor(2102.2, None, [1.9e9, 2.1e9]) == 1e6
    assert factor(2.1e9, None, []) == 1.0
    assert factor(2102.2, None, []) is None  # nothing to compare with: withheld
    assert implied_shares(7.2e9, 11.0) is not None and implied_shares(267e6, -0.01) is None


def test_shares_from_net_income_and_eps_only_where_no_count_exists():
    s = {"eps_basic": {2025: {"value": 10.0}, 2024: {"value": 8.0}}, "net_income_parent": {2025: {"value": 6.1e9}, 2024: {"value": 5.0e9}},
         "shares_outstanding": {2024: {"value": 6.3e8}}}
    out = fill_shares(s)
    assert out["shares_weighted_basic"][2025]["value"] == 6.1e8 and out["shares_weighted_basic"][2025]["method"] == "derived"
    assert 2024 not in out["shares_weighted_basic"]


def test_no_cash_flow_valuation_for_banks_and_insurers_only():
    assert suitability.kind({"oics_code": "FI.BK.BNK.UNV"}) == "a bank"
    assert suitability.kind({"oics_code": "FI.IS.INS.REI"}) == "an insurer"
    assert suitability.kind({"oics_code": "FI.MK.MKI.EXC"}) is None  # an exchange
    assert suitability.kind({"oics_code": "CL.GD.AUT"}, {"x_interest_revenue_expense": 1}) is None  # a carmaker's finance arm
    assert suitability.kind({"oics_code": None}, {"x_insurance_service_result": 1}) == "an insurer"


def test_ixbrl_year_of_the_filing_wins_a_near_tie():
    def f(y, n):
        return [{"dims": False, "start": date(y, 1, 1), "end": date(y, 12, 31), "instant": None}] * n
    assert ixbrl.fiscal_year_end(f(2024, 69) + f(2025, 68), 2025) == date(2025, 12, 31)
    assert ixbrl.fiscal_year_end(f(2024, 69) + f(2025, 68)) == date(2024, 12, 31)


def test_units_and_periods_in_the_table_reader():
    from app.financials_pdf.parse import header_years, page_scale
    assert page_scale("in EUR 000 Note 2025 2024\nRevenue 1 1,215,505 1,001,490") == 1000  # OHB
    assert page_scale("In EUR ’000s Note 2022 2021\nRevenue 4 2,556,714 2,556,320") == 1000  # freenet
    assert page_scale("In Mio. EUR\nUmsatzerlöse 4 2.627,3 2.556,7") == 1_000_000
    assert header_years(["für den Zeitraum vom 1. Oktober 2024 bis 30. September 2025", "(in Tsd. Euro) Anhang 2025 2024"])[0] == [2025, 2024]
    assert header_years(["for the period from 1 October 2021 to 30 September 2022", "€'000 Notes", "1 Oct 2021", "to 30 Sep 2022", "1 Oct 2020", "to 30 Sep 2021"])[0] == [2022, 2021]


def test_a_loss_printed_only_with_a_minus():
    page = "Earnings before taxes 177,260 –36,597\nConsolidated net income 141,386 –79,653"
    assert tr.printed_negative(page, 79653000.0) and not tr.printed_negative(page, 141386000.0)
    assert not tr.printed_negative(page + "\nLoss of the year 79,653", 79653000.0)


def test_period_starts_above_their_ends():
    from app.financials_pdf.parse import header_years
    dbag = ["for the period from 1 October 2021 to 30 September 2022", "1 Oct 2021 1 Oct 2020", "€'000 Notes to 30 Sep 2022 to 30 Sep 2021",
            "Net income from investment activity 9 (98,883) 178,378"]
    assert header_years(dbag) == ([2022, 2021], 2)
    heidel = ["Angaben in Millionen € Textziffer 1.4.2021 1.4.2022", "bis bis", "31.3.2022 31.3.2023", "Umsatzerlöse 8 2.183 2.435"]
    assert header_years(heidel) == ([2022, 2023], 2)
    # an opening balance beside two balance sheet dates is no period
    assert header_years(["Notes 31.12.2025 31.12.2024 1.1.2024", "Goodwill 1 2,025 2,024 2,023"])[0] == [2025, 2024, 2024]


def test_a_note_number_is_no_column_of_amounts():
    page = ("Konzernbilanz\nMio € Anhang 30.09.2023 30.09.2024\nSachanlagen 5 4.100 4.000\nVorräte 8 7.000 6.500\nSumme Aktiva 14 32.603 29.333\n"
            "Gezeichnetes Kapital 1.594 1.594\nKapitalrücklage 6.664 6.664\nEigenkapital 15 12.693 10.358\nVerbindlichkeiten 16 19.910 18.975\nSumme Passiva 17 32.603 29.333\n")
    assert tr.extra_columns(page, 2024) == (0,)
    got = bs(page, 2024, 1_000_000)
    assert got["total_assets"] == 29333e6 and got["total_equity"] == 10358e6
    assert tr.extra_columns("in Mio. € 2025 2024 Veränderung in %\nUmsatz 10,5 9,5 1,0", 2025) == (2, 1, 0)


# ───── last gaps: figures proven by the report's own sums ─────

RTL_BS = """Consolidated statement of financial position
31 December 2025 31 December 2024
Notes €m €m
Non-current assets
Programme and other rights 6.1 269 163
Goodwill 6.2 5,063 5,241
5,332 5,404
Current assets
Programme rights 6.8 1,576 1,567
Receivables 6.9 3,580 2,827
5,156 4,394
Assets held for sale 6.11 – 435
Current liabilities
Loans 6.12 363 366
Payables 6.13 3,236 2,696
3,599 3,062
Liabilities related to assets held for sale 6.11 – 217
Net current assets 1,557 1,550
Non-current liabilities
Loans 6.12 436 713
Payables 6.13 938 1,048
1,374 1,761
Net assets 5,515 5,193
Equity attributable to RTL Group shareholders 4,700 4,306
Equity attributable to non-controlling interests 6.16 815 887
Equity 6.16 5,515 5,193
"""


def test_total_assets_of_a_net_assets_balance_sheet():
    got = tr.read_pages({1: RTL_BS}, 2025, "BS", 1_000_000)
    assert got["total_assets"][0] == 10_488e6 and got["total_equity"][0] == 5_515e6
    assert tr.read_pages({1: RTL_BS}, 2025, "BS", 1_000_000, prior=True)["total_assets"][0] == 10_233e6
    # one liability less, or a block that does not add up: nothing
    assert "total_assets" not in tr.read_pages({1: RTL_BS.replace("1,374 1,761", "1,395 1,761")}, 2025, "BS", 1_000_000)
    assert "total_assets" not in tr.read_pages({1: RTL_BS.replace("Net assets 5,515", "Net assets 5,525")}, 2025, "BS", 1_000_000)


def test_unreadable_separators_and_an_opening_balance():
    a = """Consolidated balance sheet as at 31 December 2023
Assets
Notes 31�12�2023 Prev. year Change 1�1�2022
€m €m €m €m % €m
I. Goodwill (8) 3�184 3�240 –57 –1�7 3�092
II. Other assets (9) 6�900 7�043 –143 –2�0 6�007
10�084 10�284 –200 –1�9 9�099
B. Contracts held (10) 4�014 3�892 121 3�1 3�581
Total assets 14�098 14�176 –78 –0�6 12�680
"""
    b = """Equity and liabilities
Notes 31�12�2023 Prev. year Change 1�1�2022
€m €m €m €m % €m
A. Equity (24)
I. Issued capital and capital reserve 7�424 7�422 2 0�0 7�432
II. Retained earnings 1�216 1�380 –164 –11�9 1�764
III. Other reserves –597 –522 –75 –14�4 220
8�043 8�280 –237 –2�9 9�416
B. Other provisions (29) 2�766 2�661 105 3�9 1�960
C. Other liabilities (30) 3�289 3�235 54 1�7 1�304
Total equity and liabilities 14�098 14�176 –78 –0�6 12�680
"""
    got = tr.read_pages({1: a, 2: b}, 2023, "BS", 1_000_000)
    assert got["total_equity"][0] == 8_043e6
    assert tr.read_pages({1: a, 2: b}, 2023, "BS", 1_000_000, prior=True)["total_equity"][0] == 8_280e6


def test_nil_before_an_amount_in_blank_grouped_tables():
    out = tr.spaced_rows("Verbindlichkeiten aus Veräußerungsgruppen (48) – 730 .\nWertanpassung – 4 840 209 .", 1).splitlines()
    ln = tr.page_lines("\n".join(out), 1, 1)
    assert [(x.cur, x.prev) for x in ln] == [(0.0, 730.0), (-4840.0, 209.0)]


def test_a_hyphen_between_blanks_is_nil_where_minus_signs_are_tight():
    t = "Ergebnis A 36 - 20\nErgebnis B 40 -212 -44\nKosten 41 -249 -224\n"
    assert [(x.cur, x.prev) for x in tr.page_lines(t, 1, 0)][0] == (0.0, 20.0)
    assert [(x.cur, x.prev) for x in tr.page_lines("Ergebnis A - 36 - 20\n", 1, 0)] == [(-36.0, -20.0)]


PBB_IS = """Gewinn- und Verlustrechnung
in Mio. € Note 2023 2022
Zinsergebnis 34 482 489
Darunter: Zinserträge (IAS 1.82a) 1.920 1.296
Provisionsergebnis 35 3 8
Fair-Value-Bewertungsergebnis 36 - 20
Realisationsergebnis 37 85 15
Ergebnis aus Sicherungsbeziehungen 38 1 -
Sonstiges betriebliches Ergebnis 39 32 -1
Ergebnis aus der Wertberichtigung auf finanzielle Vermögenswerte 40 -212 -44
Verwaltungsaufwendungen 41 -249 -224
Ergebnis vor Steuern 142 263
"""


def test_a_lenders_income_printed_elsewhere_in_the_report():
    def md(line):
        return "<!-- page 1 -->\n" + line + "\n\n<!-- page 2 -->\n" + PBB_IS
    lines = tr.page_lines(PBB_IS, 2, 0)
    assert tr.before_provisions(lines, md("Operative Erträge in Mio. € 603 531"))[0].cur == 603
    assert tr.before_provisions(lines, md("Operative Erträge in Mio. € 613 531")) is None
    assert tr.before_provisions(lines, md("Operative Erträge 2023 511 90 2 603")) is None


def test_a_lenders_income_total_before_risk_provision_only():
    t = """EURk Note 2025 2024
Net interest income 405,147 356,737
Profit from service business 4.2 163,242 146,400
Profit from new business 4.3 65,029 61,080
Gains (+) / losses (–) from disposals 4.4 27,417 11,830
Income from operating business 660,835 576,047
Staff costs 4.5 215,226 198,209
"""
    assert tr.lender_income(tr.page_lines(t, 1, 0)[1:])[0].cur == 660_835
    late = t.replace("Profit from new business 4.3 65,029", "Settlement of claims and risk provision 4.3 65,029")
    assert tr.lender_income(tr.page_lines(late, 1, 0)[1:]) is None


def test_insurance_revenue_in_german_needs_the_service_result():
    t = """Mio €
Angabe 2023 2022
Versicherungstechnische Erträge 6.1 91.251 86.985
Versicherungstechnische Aufwendungen 6.2 -77.145 -73.911
Rückversicherungsergebnis 6.3 -2.742 -2.090
Versicherungstechnisches Ergebnis 11.364 10.983
"""
    lines = tr.page_lines(t, 1, 0)
    lines = [x for x in lines if x.label.startswith(("vers", "rück"))]
    assert tr.revenue(lines, True)[0].cur == 91_251
    assert tr.revenue(lines, False) is None
    assert tr.revenue(lines[:3], True) is None


VONOVIA_IS = """in Mio. € Erläuterungen 2021 2022
Umsatzerlöse aus der Vermietung 3.465,0 4.724,6
Andere Umsatzerlöse aus der Immobilienbewirtschaftung 158,9 427,2
Umsatzerlöse aus der Immobilienbewirtschaftung B10 3.623,9 5.151,8
Erlöse aus der Veräußerung von Immobilien 1.122,2 3.242,4
Umsatzerlöse aus der Veräußerung von Immobilienvorräten 519,6 588,4
"""


def test_property_revenue_is_the_segment_total_and_never_the_rents():
    lines = tr.page_lines(VONOVIA_IS, 1, 0, False)
    lines = [x for x in lines if x.label != "in mio. € erläuterungen"]
    seg = "<!-- page 9 -->\nUmsatzerlöse 3.163,4 119,6 27,8 564,1 280,1 1.556,5 28,6 5.740,1\nUmsatzerlöse 2.568,5 67,7 14,0 507,7 68,8 893,2 23,6 4.143,5\n"
    got = tr.property_revenue(lines, seg)
    assert (got[0].cur, got[0].prev) == (5740.1, 4143.5)
    assert tr.property_revenue(lines, seg.replace("5.740,1", "5.840,1")) is None
    assert tr.revenue(lines, True) is None  # rents are one of several revenue rows


def test_amounts_with_thousands_and_decimals_end_the_column_header():
    t = """Consolidated statement of income
in EUR million 2024 2025
Notes 1.1.-31.12. 1.1.-31.12.
Reinsurance revenue (gross) 7.1 26,379.3 26,786.0
Reinsurance service expenses (gross) 21,698.2 21,561.3
"""
    assert tr.current_first(t, 2025) is False
    assert tr.full_years({1: t}, {"IS": [1]}) and not tr.full_years({1: t.replace("1.1.-31.12. 1.1.-31.12.", "")}, {"IS": [1]})
    rows = tr.page_lines(t, 1, 0, False)
    assert tr.revenue(rows, True)[0].cur == 26_786.0 and tr.revenue(rows, True)[0].prev == 26_379.3


def _three_years(last="62.196", assets="1.325.259"):
    return f"""<!-- page 1 -->
Konzern-Eigenkapitalveränderungsrechnung
Stammaktien
Eigenkapital
Insgesamt
Bestand zum 31. Dezember 2020 5.291 49.495 54.786 5.824 1.587 {last}
Bestand zum 31. Dezember 2021 5.291 52.736 58.027 8.305 1.698 68.030
Bestand zum 31. Dezember 2022 5.291 56.668 61.959 8.578 1.791 72.328

<!-- page 2 -->
Segmentberichterstattung
2022
Aktiva2 257.900 676.714 332.524 69.650 1.336.788
2021
Aktiva2 245.716 615.906 310.496 151.875 1.323.993
2020
Aktiva2 237.675 573.536 296.596 217.452 {assets}
"""


def test_the_first_of_three_years():
    known = {2022: {"total_assets": 1_336_788e6, "total_equity": 72_328e6}, 2021: {"total_assets": 1_323_993e6, "total_equity": 68_030e6}}
    got = tr.two_years_back(_three_years(), 2022, known, 1e6)
    assert got["total_equity"][0] == 62_196e6 and got["total_assets"][0] == 1_325_259e6
    assert tr.two_years_back(_three_years(last="63.196"), 2022, known, 1e6) == {}
    assert tr.two_years_back(_three_years(assets="1.425.259"), 2022, known, 1e6) == {}
    known[2021]["total_assets"] += 5e6
    assert tr.two_years_back(_three_years(), 2022, known, 1e6) == {}


def _rows(text, current=True, skip=0):
    return tr.page_lines(text, 1, skip, current)


def test_result_that_belongs_to_the_shareholders_only():
    t = """Ergebnis vor Steuern 350.487 320.500
Steuern vom Einkommen und vom Ertrag 5 99.369 89.054
Ergebnis nach Steuern (den Aktionären der Bechtle AG zustehend) 251.118 231.446
"""
    assert tr.result(_rows(t))[0].cur == 251_118
    assert tr.result(_rows(t.replace("251.118", "252.118"))) is None
    assert tr.result(_rows(t + "davon nicht beherrschende Gesellschafter 900 800\n")) is None


def test_a_thereof_row_between_tax_and_result():
    t = """Earnings before tax -108.4 -1,336.1
Income tax expense (9) 41.9 260.6
– thereof deferred taxes 61.6 274.5
Earnings for the year -66.5 -1,075.5
"""
    assert tr.result(_rows(t, False))[0].cur == -1075.5
    assert tr.result(_rows(t.replace("260.6", "360.6"), False)) is None


def test_result_after_discontinued_operations():
    t = """Pre-tax result 463,690 261,291
Income taxes 15 –96,928 –243,430
Net income (from continued Operations) 366,762 17,861
Net income after taxes from discontinued operations 16 27,924 40,434
Net income (after discontinued operations) 394,687 58,295
thereof attributable to
shareholders of United Internet AG 284,915 –47,583
thereof discontinued operations 17,824 25,809
thereof continued operations 267,091 –73,392
non-controlling interests 109,772 105,878
"""
    assert tr.result(_rows(t))[0].cur == 394_687
    assert tr.result(_rows(t.replace("109,772", "119,772"))) is None


def test_the_continuing_operations_are_the_only_ones():
    t = """Profit / loss from continuing operations before taxes 32,509 22,096
Income taxes −7,985 −6,081
Profit / loss from continuing operations 24,524 16,015
Thereof equity holders of SUSS MicroTec 24,524 16,015
Earnings per share (basic)
Earnings per share in € 1.28 0.84
Net profit / loss 24,524 16,015
"""
    assert tr.result(_rows(t))[0].cur == 24_524
    assert tr.result(_rows(t.replace("Net profit / loss 24,524", "Net profit / loss 24,624"))) is None
    assert tr.result(_rows(t.replace("Net profit", "Profit from discontinued operations 5 4\nNet profit"))) is None


def test_names_on_the_line_above_and_amounts_without_a_blank():
    t = """Ergebnis vor Ertragsteuern
-11.995-20.171
Ertragsteuern
8
-1.771 6.364
Konzernjahresfehlbetrag
-13.766-13.807
"""
    assert (tr.result(_rows(t))[0].cur, tr.result(_rows(t))[0].prev) == (-13_766, -13_807)
    assert tr.result(_rows(t.replace("-1.771", "-2.771"))) is None


def test_a_reit_without_income_tax():
    t = """Ergebnis vor Finanzierungstätigkeit und Steuern (EBIT) 11.646 25.690
Zinsaufwendungen –14.098 –13.017
Zinserträge 1.792 641
Finanzergebnis (8) –12.306 –12.376
Ergebnis der Periode –660 13.314
"""
    assert tr.result(_rows(t))[0].cur == -660
    assert tr.result(_rows(t.replace("–660", "–760"))) is None
    assert tr.result(_rows("Ertragsteuern 5 6\n" + t)) is None  # a company that pays tax


def test_loose_signs_are_never_nil_and_an_amount():
    t = "Ergebnis vor Steuern – 1.583 – 1.196\nSteuern 32 – 403 – 254\nJahresfehlbetrag – 1.986 – 1.450\n"
    assert all(x.cur <= 0 for x in _rows(t, False, 2))
    assert _rows(t, False)[-1].cur == -1450
    head = "thyssenkrupp Geschäftsbericht 2023/2024\nMio €, Anhang-Nr. 2022 / 2023 2023 / 2024\nUmsatzerlöse 24, 26 37.536 35.041\n"
    assert tr.extra_columns(head, 2024) == (0,)


def test_a_footnote_digit_behind_the_amounts():
    t = "1\n Die Vorjahreswerte wurden angepasst\nErgebnis – 19.861 5.2081\nBeteiligungsergebnis – 19.878 5.2081\nErgebnis nach Steuern – 20.017 5.0741\n"
    assert tr.footnote_digits(t).count("5.208\n") == 2 and "5.074\n" in tr.footnote_digits(t)
    assert tr.footnote_digits(t.replace("5.0741", "5.0742")) == t.replace("5.0741", "5.0742")  # two different digits
    assert tr.footnote_digits(t.replace("1\n Die", "Die")) == t.replace("1\n Die", "Die")  # no such footnote


def test_notes_right_of_the_years():
    t = """TEUR
01.07.2025–
30.06.2026
01.07.2024–
30.06.2025 Anhang
1. Umsatzerlöse 1.872.665 1.579.832 3.14/5.1
3. Aktivierte Eigenleistungen 5.830 7.576 5.2
4. Sonstige betriebliche Erträge 16.356 16.910 5.3
6. Personalaufwand –104.768 –106.700 5.5
16. Ergebnis vor Steuern 122.315 –134.764
17. Ertragsteuern –58.393 –3.183 2.3/3.6/5.11
18. Periodenergebnis 63.922 –137.946
Auf Anteilseigner des Mutterunternehmens
entfallendes Periodenergebnis 63.922 –138.011 6.3.3
Ergebnisanteil der nicht beherrschenden Anteilseigner 0 65 6.3.7
"""
    rows = _rows(t)
    assert tr.result(rows)[0].cur == 63_922 and tr.revenue(rows, True)[0].cur == 1_872_665
    assert not tr.right_notes(t.replace("30.06.2025 Anhang", "30.06.2025"))


def test_two_rows_of_revenue():
    t = """Revenue from contracts with customers 5 1,059,990 944,373
Revenue from contracts with related parties 6 43,307 43,908
Cost of sales 7 -535,401 -450,675
Gross profit 567,896 537,606
"""
    assert (tr.revenue(_rows(t), False)[0].cur, tr.revenue(_rows(t), False)[0].prev) == (1_103_297, 988_281)
    assert tr.revenue(_rows(t.replace("567,896", "577,896")), True) is None


def test_a_bank_total_far_down_needs_its_costs():
    rows = [tr.Line(f"provision {i}", f"provision {i}", 10 + i, 9, 1, 0) for i in range(15)]
    end = _rows("""Zinsüberschuss und zinsunabhängige Erträge insgesamt 3.155 2.765
Personalaufwand 17 929 883
Zinsunabhängige Aufwendungen insgesamt 1.831 1.814
Ergebnis vor Steuern 1.324 951
""")
    assert tr.revenue(rows + end, True)[0].cur == 3155
    assert tr.revenue(rows + end[:-1], True) is None


def test_the_column_header_below_the_table():
    t = "Umsatz 3.155 2.765\nErgebnis 928 652\nin Mio € Anhang 2025 2024\n"
    assert tr.header_below(t, 2025) is True and tr.header_below(t.replace("2025 2024", "2024 2025"), 2025) is False
    assert tr.header_below(t, 2024) is None and tr.header_below(t + "in Mio € 2024 2025\n", 2025) is None


def test_a_lender_that_prints_fees_gross_and_net():
    t = """Net interest income 6 264,634 222,020
Fee and commission income 81,214 73,380
Fee and commission expenses 26,483 22,524
Net fee and commission income 7 54,731 50,855
Result from foreign exchange transactions 8 23,886 18,317
Result from derivative financial instruments and hedging relationships 17 3,531 629
Result on derecognition of financial assets
measured at amortised cost -221 1
Net other operating result 9 -6,713 -9,941
Operating income 339,848 281,881
"""
    assert tr.lender_income(_rows(t))[0].cur == 339_848
    assert tr.lender_income(_rows(t.replace("339,848", "349,848"))) is None
    assert tr.lender_income(_rows(t.replace("Net other operating result", "Loss allowance, impairment"))) is None


def test_owners_equity_is_all_of_it_without_minorities():
    t = """Aktiva
Langfristige Vermögenswerte 325.945 223.473
Kurzfristige Vermögenswerte 250.013 300.669
Bilanzsumme 575.958 524.142
Gezeichnetes Kapital 23.806 22.881
Kapitalrücklage 37 377.194 342.567
Kumuliertes Konzernergebnis 47.045 28.716
Auf Anteilseigner des Mutterunternehmens entfallend 448.045 394.164
Langfristige Schulden 45.856 36.212
Kurzfristige Schulden 82.057 93.766
Summe Schulden 127.913 129.978
Bilanzsumme 575.958 524.142
"""
    assert tr.balance(_rows(t))["total_equity"][0].cur == 448_045
    assert "total_equity" not in tr.balance(_rows(t.replace("Langfristige Schulden", "Nicht beherrschende Anteile 50 40\nLangfristige Schulden")))
    assert "total_equity" not in tr.balance(_rows(t.replace("448.045", "449.045")))


def _tag():
    return _rows("""Rental income 462,286 453,866
Impairment losses -5,688 -4,933
Rental expense -175,285 -171,038
Net rental income (18) 281,314 277,895
Revenues from the sale of real estate 749,458 418,830
Expenses on the sale of real estate -674,649 -383,441
Sales result (19) 74,809 35,389
Revenue from Services 118,046 82,206
Impairment losses -997 -920
Expenses from services -84,212 -52,696
Services result (20) 32,837 28,590
""")


def test_property_sales_need_a_segment_total_for_both_years():
    seg = "<!-- page 9 -->\nSegment report\nSegment revenues 2023 453,401 12,958 488,347 375,084 1,329,790\n2022 417,627 2,718 339,359 195,198 954,902\n"
    got = tr.property_total(_tag(), seg, 2023)[0]
    assert (got.cur, got.prev) == (1_329_790, 954_902)
    # the older form leaves recharged costs out
    old = "<!-- page 9 -->\nSegment report\nSegment revenues\n2023 339,238 110,370 764,935 1,214,543\n2022 337,208 77,246 423,335 837,789\n"
    assert tr.property_total(_tag(), old, 2023) is None
    assert tr.property_total(_tag(), seg.replace("954,902", "955,902"), 2023) is None


def test_the_year_of_a_report_that_is_counted_from_its_start():
    md = "zum 30. September 2024 " * 20 + "zum 30. September 2023 " * 10
    assert tr.own_year(md, 2023) == 2024 and tr.own_year(md, 2024) == 2024
    assert tr.own_year(md.replace("30. September", "31. Dezember"), 2023) == 2023


def test_rows_read_from_the_wrong_column():
    every = {"revenue": (263.438e6, 134, ""), "net_income": (16.015e6, 134, "")}
    before = {"revenue": (252.114e6, 134, ""), "net_income": (12.363e6, 134, "")}
    assert tr.settled("net_income", 12.363e6, 16.015e6, every, before, {"revenue": 263.438e6})
    assert not tr.settled("net_income", 12.363e6, 16.015e6, every, before, {"revenue": 252.114e6})
    assert not tr.settled("net_income", 13.0e6, 16.015e6, every, before, {"revenue": 263.438e6})


def test_a_title_below_the_table_and_a_company_without_a_group():
    t = "Note(s) 2021 2020\nRevenue 5 821,613 604,330\nThe accompanying Notes are an integral part.\nConsolidated income statement\nfor the year ended 31 December 2021\n(Thousands of euros)\n"
    assert ("IS", [7]) in tr.candidates({7: t}, None)
    assert not tr.group_statements({1: "Einzelabschluss", 2: "Bilanz"}) and tr.group_statements({2: "Konzernbilanz"})
    head = "2023\nJanuar -\nDezember\n2022\nJanuar -\nDezember\nUmsatzerlöse 1 2\n"
    assert tr.full_years({1: head}, {"IS": [1]}) and not tr.full_years({1: head.replace("Januar", "Juni", 1)}, {"IS": [1]})


def test_a_year_beside_in_the_wrong_unit_does_not_block_the_right_figure():
    years = {2023: {"total_assets": 44_753_013_000.0, "total_equity": 25.1e6}, 2024: {"total_equity": 24.7e6}}
    assert tr.fits("total_assets", 42.0e6, 2024, years)
    assert not tr.fits("total_assets", 42.0e6, 2024, {2023: {"total_assets": 44_753_013_000.0}, 2024: {}})   # nothing proves which is right
    assert not tr.fits("total_assets", 4.2e6, 2024, {2023: {"total_assets": 44.7e6}, 2024: {"total_equity": 24.7e6}})
