"""financial statements parsed from German issuers' PDF annual reports.

Unit tests cover the parser and the label mapping; integration tests check what
`python -m app.financials_pdf.run` stored (they skip when the database is unreachable).
"""
import pytest

from app.financials_pdf.mapping import match
from app.financials_pdf.parse import clean_label, header_years, split_tokens, to_number


# ── parser ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("tok,dc,expected", [
    ("1,234", False, 1234.0),
    ("(1,234)", False, -1234.0),
    ("-45.298", True, -45298.0),
    ("1.234,5", True, 1234.5),
    ("12.25", False, 12.25),
    ("–", False, None),
    ("−3,129", False, -3129.0),
])
def test_to_number(tok, dc, expected):
    assert to_number(tok, dc) == expected


def test_header_years_single_line_and_split_lines():
    assert header_years(["(in millions of €) Note 2025 2024", "Revenue 1 2"]) == ([2025, 2024], 0)
    # BASF prints "2024" above "2025": the split header is ordered latest first
    years, idx = header_years(["Gewinn- und Verlustrechnung", "Erläuterungen 2024", "Millionen € im Anhang 2025 angepassta"])
    assert years == [2025, 2024] and idx == 2


def test_split_tokens_keeps_notes_and_values_in_the_tail():
    label, tail = split_tokens("Inventories 10 2,514 2,570")
    assert label == "Inventories" and tail == ["10", "2,514", "2,570"]


def test_clean_label_removes_footnotes_and_note_refs():
    assert clean_label("Subscribed capital1") == "Subscribed capital"
    assert clean_label("EBIT1") == "EBIT"
    assert clean_label("Equity-method income (loss) [10.1]") == "Equity-method income (loss)"
    assert clean_label("Revenue") == "Revenue"  # no letters lost


# ── mapping ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("statement,label,section,code", [
    ("IS", "Revenue", "", "revenue"),
    ("IS", "Net sales", "", "revenue"),
    ("IS", "Umsatzerlöse", "", "revenue"),
    ("IS", "Ergebnis der Betriebstätigkeit (EBIT)", "", "operating_income"),
    ("IS", "Net income", "", "net_income"),
    ("IS", "Net income", "Basic earnings per share", "eps_basic"),
    ("IS", "Basic earnings per share (in euro) attributable to shareholders of Infineon", "Attributable to:", "eps_basic"),
    ("IS", "Shareholders and hybrid capital investors of Infineon Technologies AG", "Attributable to:", "net_income_parent"),
    ("BS", "Total equity and liabilities", "", "total_equity_and_liabilities"),
    ("BS", "Total liabilities and shareholders’ equity", "", "total_equity_and_liabilities"),
    ("BS", "Total equity", "", "total_equity"),
    ("BS", "Gesamtvermögen", "", "total_assets"),
    ("CF", "Cashflow aus betrieblicher Tätigkeit", "", "operating_cash_flow"),
    ("CF", "Additions to intangible assets and property, plant and equipment", "", "capex"),
])
def test_label_mapping(statement, label, section, code):
    m = match(statement, label, section)
    assert m is not None and m[0] == code


def test_total_equity_does_not_match_total_equity_and_liabilities():
    assert match("BS", "Total equity and liabilities", "")[0] != "total_equity"


# ── stored results (integration) ──────────────────────────────────────────────

@pytest.fixture(scope="module")
def conn():
    from app.db import connect
    try:
        with connect() as c:
            c.execute("select 1")
            yield c
    except Exception as e:  # pragma: no cover - environment without the dev database
        pytest.skip(f"database not reachable: {e}")


def _value(conn, company_like, code, year):
    r = conn.execute(
        """select fv.value, fv.source_page, fv.qc_status from financial_values fv join companies c on c.id = fv.company_id
           where c.name ilike %s and fv.line_item_code = %s and fv.fiscal_year = %s and fv.known_to is null and fv.method = 'pdf_table'""",
        (company_like, code, year),
    ).fetchone()
    return r


@pytest.mark.live  # needs annual reports from issuer websites, which the CI fixture leaves out (not redistributable)
def test_siemens_revenue_with_page(conn):
    r = _value(conn, "Siemens Aktiengesellschaft%", "revenue", 2025)
    assert r and float(r["value"]) == 78_914_000_000 and r["source_page"] == 43


@pytest.mark.live  # needs annual reports from issuer websites, which the CI fixture leaves out (not redistributable)
def test_basf_german_statement(conn):
    r = _value(conn, "BASF%", "revenue", 2025)
    assert r and float(r["value"]) == 59_657_000_000 and r["source_page"] == 2


@pytest.mark.live  # needs annual reports from issuer websites, which the CI fixture leaves out (not redistributable)
def test_balance_check_passes_for_all_pdf_companies(conn):
    rows = conn.execute(
        """select c.name, fv.fiscal_year, fv.value as ta, e.value as tel from financial_values fv
           join companies c on c.id = fv.company_id
           join financial_values e on e.company_id = fv.company_id and e.fiscal_year = fv.fiscal_year
                and e.line_item_code = 'total_equity_and_liabilities' and e.known_to is null and e.method = 'pdf_table'
           where fv.line_item_code = 'total_assets' and fv.known_to is null and fv.method = 'pdf_table'""",
    ).fetchall()
    assert len(rows) >= 10
    for r in rows:
        assert abs(float(r["ta"]) - float(r["tel"])) <= 0.005 * abs(float(r["ta"])), r


@pytest.mark.live  # needs annual reports from issuer websites, which the CI fixture leaves out (not redistributable)
def test_every_pdf_value_cites_a_page_and_has_confidence(conn):
    bad = conn.execute(
        """select count(*) as n from financial_values v where method = 'pdf_table' and known_to is null
           and (confidence is null or (source_page is null and exists (select 1 from filing_documents d where d.filing_id = v.source_filing_id
                                                                         and d.storage_key ilike '%.pdf')))"""
    ).fetchone()["n"]    # an ESEF report (XHTML) has no pages: the share count read from it cites the filing only
    assert bad == 0


@pytest.mark.live  # needs annual reports from issuer websites, which the CI fixture leaves out (not redistributable)
def test_as_reported_lines_stored_for_seven_issuers(conn):
    n = conn.execute(
        "select count(distinct r.filing_id) as n from statement_roles r join statement_lines l on l.role_id = r.id where r.source = 'pdf'"
    ).fetchone()["n"]
    assert n >= 7


@pytest.mark.live  # needs annual reports from issuer websites, which the CI fixture leaves out (not redistributable)
def test_per_share_values_are_not_scaled(conn):
    r = _value(conn, "Infineon%", "eps_basic", 2025)
    assert r and 0 < float(r["value"]) < 100
