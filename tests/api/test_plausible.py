"""Second round: implausible figures, page finder, percent and segment columns, bank revenue, anchors, backup."""
from app import values_backup
from app.financials.extract import choose_anchors
from app.financials_pdf import locate, parse, run
from app.financials_pdf.mapping import match
from app.plausible import implausible

M = 1e6


def test_jump_needs_every_neighbour():
    bmw = {2021: {"total_equity": 75132 * M}, 2022: {"total_equity": 91288 * M}, 2023: {"total_equity": 17932 * M},
           2024: {"total_equity": 95003 * M}}
    assert implausible(bmw, 2023, "total_equity")
    assert implausible(bmw, 2022, "total_equity") is None  # one neighbour fits
    assert implausible({2025: {"total_equity": 5 * M}}, 2025, "total_equity") is None  # nothing to compare with


def test_percent_columns_and_impossible_relations():
    henkel = {2021: {"revenue": 20066 * M, "net_income": 1629 * M}, 2022: {"revenue": 22397 * M, "net_income": 5.6 * M},
              2023: {"revenue": 21514 * M, "net_income": 1340 * M}}
    assert implausible(henkel, 2022, "net_income")
    assert implausible({2022: {"revenue": 100 * M}}, 2022, "revenue")
    assert implausible({2022: {"total_assets": 10 * M, "total_equity": 12 * M}}, 2022, "total_equity")
    assert implausible(henkel, 2021, "net_income") is None


def test_share_of_total_columns_are_dropped():
    page = parse._parse_text("CONSOLIDATED STATEMENT OF INCOME\nin million euros Note 2021 % 2022 % +/-\n"
                             "Sales 24 20,066 100.0 22,397 100.0 11.6%\nCost of sales 25 -11,092 -55.3 -13,030 -58.2 17.5%", 1)
    assert [r.values for r in page.rows] == [[20066.0, 22397.0], [-11092.0, -13030.0]]


def test_group_columns_before_segments():
    head = "Income Statement for Group and Segments\nin € million Note " + "2024 2023 " * 6
    page = parse._parse_text(head.strip() + "\nRevenues 7 142,380 155,498 124,917 132,277 3,220 3,214 38,562 36,227 14 11 – 24,333 – 16,231\n"
                             "Cost of sales 8 – 119,485 – 125,809 – 107,729 – 109,920 – 2,721 – 2,656 – 34,183 – 31,548 – – 25,148 18,315\n"
                             "Gross profit 22,895 29,689 17,188 22,357 499 558 4,379 4,679 14 11 815 2,084", 1)
    assert page.years == [2024, 2023]
    assert [r.values for r in page.rows] == [[142380.0, 155498.0], [-119485.0, -125809.0], [22895.0, 29689.0]]


def test_parent_pages_are_no_statements():
    assert locate.wrong_page("75 BMW Group Report\nBMW AG Income Statement\nin € million 2023 2022")
    assert locate.wrong_page("Gewinn- und Verlustrechnung der LPKF SE\nin Mio. EUR 2022 2021")
    assert locate.wrong_page("CONSOLIDATED INCOME STATEMENT\nConsolidated Income Statement of TUI AG for the period") is None
    assert locate.wrong_page("Income Statement for Group and Segments\nOther taxes\nUnappropriated profit\nTransfer to revenue reserves") is None


def test_menu_lines_and_overviews():
    pages = {i: f"Konzernbilanz\nText {i}" for i in range(1, 41)}
    assert locate.without_navigation(pages)[3] == "Text 3"
    assert locate.multi_year("in Mio. € 2024/25 2023/24 2022/23 2021/22 2020/21")
    assert not locate.multi_year("GESCHÄFTSBERICHT 2023/24\n29. Februar 2024 28. Februar 2023")
    assert not locate.multi_year("Note 2024 2023 2024 2023 2024 2023")


def test_statement_rows_without_title():
    t = ("TEUR\nAnhang Q1-Q4/2024 Q1-Q4/2023\nUmsatzerlöse (5.1) 1.876.747 2.106.170\nUmsatzkosten (5.2) –1.459.019 –1.693.411\n"
         "Bruttoergebnis vom Umsatz 417.728 412.759\nBetriebliches Ergebnis 161.179 162.591\nErtragsteuern –30.000 –31.000\n"
         "Periodenergebnis 77.000 80.000\nErgebnis je Aktie 1,70 1,76")
    assert locate.has_statement_rows(t, "IS")
    assert not locate.has_statement_rows(t.replace("Ergebnis je Aktie", "Sonstiges"), "IS")


class _Row:
    def __init__(self, label, values):
        self.label, self.values = label, values


def test_bank_revenue_needs_the_printed_total():
    page = type("P", (), {"rows": [_Row("Net interest income 5", [15691.0, 13065.0]), _Row("Total noninterest income", [16404.0, 17027.0])]})()
    md = "<!-- page 55 -->\nTotal net revenues 7,400 7,506\n<!-- page 754 -->\nTotal net revenues 32,096 30,092 28,879"
    assert run.bank_revenue([page], [2025, 2024], md) == {2025: (32096.0, 754), 2024: (30092.0, 754)}
    assert run.bank_revenue([page], [2025, 2024], "<!-- page 1 -->\nTotal net revenues 7,400") == {}


def test_anchor_choice_does_not_depend_on_row_order():
    rows = [{"filing_id": "f", "narrower": "x:Bonds", "wider": w} for w in ("AaaOther", "NoncurrentBorrowings", "ZzzOther")]
    assert choose_anchors(rows) == choose_anchors(rows[::-1]) == {("f", "x:Bonds"): "NoncurrentBorrowings"}


def test_backup_covers_every_table_the_jobs_rewrite():
    assert {"financial_values", "xbrl_facts", "statement_roles", "statement_lines", "pdf_extract_state", "filings"} <= set(values_backup.TABLES)
    assert set(values_backup.PUT_BACK) <= set(values_backup.TABLES)


def test_side_heading_prints_the_total():
    assert run.side_heading_total("aktiva", [5400377.0, 4540026.0]) == "total_assets"
    assert run.side_heading_total("passiva", [5400377.0, 4540026.0]) == "total_equity_and_liabilities"
    assert run.side_heading_total("aktiva", [2024.0, 2023.0]) is None
    assert run.side_heading_total("assets", [1.0, 2.0]) is None


def test_menu_words_in_front_of_a_label():
    assert run.match_label("Konzernabschluss Umsatzerlöse") == "Umsatzerlöse"
    assert run.match_label("Konzern-Gesamtperiodenerfolgsrechnung Umsatzkosten") == "Umsatzkosten"
    assert run.match_label("Konzernergebnis") == "Konzernergebnis"
    assert match("IS", "Net profit/loss")[0] == "net_income"
