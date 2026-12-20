"""Coverage round coverage3 (2026-12-02): statements, report discovery, LEIs, segment columns, ESG text tables and the
mapping of EPS / owners' share / EBITDA rows. Pure unit tests (no database, no network).

    .venv/bin/python -m pytest tests/api/test_coverage_c3.py -q
"""
import pytest

from app import discover_reports as dr
from app import identifiers
from app.esg.extract import from_lines, line_row
from app.financials_pdf import locate
from app.financials_pdf.mapping import eps_code, match
from app.financials_pdf.parse import _parse_text, page_scale, to_number
from app.financials_pdf.run import Blocks, infer_bs_total, match_label, part_label, BS_PARTS
from app.financials_pdf.segment_columns import BAD_LABEL, REGION, page_tables
from app.financials_pdf.segments import candidates


# ───────── numbers and labels of statement pages ─────────

def test_footnote_digit_after_a_grouped_number_is_dropped():
    assert to_number("605.1451", True) == 605145      # "605.145¹" (Bechtle 2022)
    assert to_number("1.0211", True) == 1021
    assert to_number("605,1451", False) == 605145
    assert to_number("1.2345", False) == 1.2345       # an English decimal stays
    assert to_number("1,2345", True) == 1.2345        # a German decimal stays
    assert to_number("3.447.872", True) == 3447872


BECHTLE = """KONZERN-BILANZ
PASSIVA in Tsd. €
Anhang 31.12.2022 31.12.2021
Kurzfristige Schulden
Verbindlichkeiten aus Lieferungen und Leistungen 20 699.030 605.1451
Kurzfristige Schulden, gesamt 1.444.634 1.167.121
Passiva, gesamt 3.447.872 3 .019.768
"""


def test_detached_thousands_group_and_glued_footnote():
    p = _parse_text(BECHTLE, 165)
    rows = {r.label: r.values for r in p.rows}
    assert p.years == [2022, 2021]
    assert rows["Verbindlichkeiten aus Lieferungen und Leistungen"] == [699030, 605145]
    assert rows["Passiva, gesamt"] == [3447872, 3019768]


ADIDAS = """KONZERNBILANZ (IFRS) DER ADIDAS AG IN MIO. €
Veränderung
Erläuterung 31. Dez. 2022 31. Dez. 2021 in %
Aktiva
Flüssige Mittel 05 798 3.828 –79
Als zur Veräußerung gehalten klassifizierte Vermögenswerte 03 – 2.033 n.a.
Kurzfristige Aktiva 11.732 13.944 –16
Aktiva 20.296 22.137 –8
"""


def test_one_percent_change_column_after_the_years():
    rows = {r.label: r.values for r in _parse_text(ADIDAS, 198).rows}
    assert rows["Flüssige Mittel"] == [798, 3828]
    assert rows["Kurzfristige Aktiva"] == [11732, 13944]
    assert rows["Aktiva"] == [20296, 22137]
    assert rows["Als zur Veräußerung gehalten klassifizierte Vermögenswerte"] == [None, 2033]


def test_margin_notes_group_names_and_gesamt_labels():
    assert match_label("siehe Anhang, insbesondere IV., Aktiva, gesamt") == "Summe Aktiva"
    assert match_label("Erläuterungen hierzu Kurzfristige Vermögenswerte, gesamt") == "Summe Kurzfristige Vermögenswerte"
    assert match_label("Gesamt Passiva") == "Summe Passiva"
    assert match_label("Geschäfts- oder Firmenwert (10a)") == "Geschäfts- oder Firmenwert"
    assert match_label("Total assets Dürr Group") == "Total assets"
    assert match_label("Total equity and liabilities Dürr Group") == "Total equity and liabilities"
    assert match_label("Total assets held for sale") == "Total assets held for sale"
    assert match("BS", match_label("Gesamt Aktiva"))[0] == "total_assets"
    assert part_label("gesamt langfristige vermögenswerte") == "summe langfristige vermögenswerte"


def test_german_side_subtotals_named_aktiva_and_passiva():
    import re
    lab = lambda s, k: bool(re.search(BS_PARTS[k], part_label(s)))  # noqa: E731
    assert lab("kurzfristige aktiva", "ca") and lab("langfristige aktiva", "nca")
    assert lab("kurzfristige passiva", "cl") and lab("langfristige passiva", "ncl") and lab("gesamtes eigenkapital", "eq")
    parts = {"ca": [11732, 13944], "nca": [8563, 8193]}
    assert infer_bs_total(parts, [20296, 22137]) == "total_assets"
    parts.update(eq=[5351, 7837], ncl=[5688, 5334], cl=[9257, 8965])
    assert infer_bs_total(parts, [20296, 22137]) == "total_equity_and_liabilities"


def test_blocks_subtotal_adds_rows_to_the_block_above():
    b = Blocks()
    for v in ([100, 90], [50, 40], [150, 130]):      # two rows and their subtotal: a block
        b.add(v)
    for v in ([70, 60], [30, 20], [100, 80]):        # second block
        b.add(v)
    assert b.side_total([250, 210])
    # equity of the shareholders, non-controlling interests, total equity (Jungheinrich)
    for v in ([10, 10], [5, 5], [15, 15], [1, 1], [16, 16], [4, 4], [6, 6], [10, 10]):
        b.add(v)
    assert b.side_total([26, 26])


def test_unit_t_eur_in_brackets():
    assert page_scale("Konzernbilanz\nAktiva Anhang Passiva Anhang\n(in T EUR) Nr. 31.12.2023 31.12.2022") == 1000


def test_unit_thousand_euros_and_typographic_quote():
    assert page_scale("Consolidated Statement of Profit or Loss\nin thousand euros Note No. 01/01 - 31/12/2025") == 1000  # Jenoptik
    assert page_scale("CONSOLIDATED STATEMENT OF PROFIT OR LOSS\nin \N{LEFT SINGLE QUOTATION MARK}000 EUR Note 1.1.-31.12.2021") == 1000  # ProCredit
    assert page_scale("in million euros 2025 2024") == 1_000_000


# ───────── page location ─────────

def _nums(n=40):
    return "\n".join(f"Position {i} {1000 + i:,} {900 + i:,}".replace(",", ".") for i in range(n))


def test_statement_of_changes_in_equity_titled_eigenkapitalentwicklung_is_no_balance_sheet():
    page = ("Deutsche Börse AG | Konzernabschluss 2023\nKonzern-Eigenkapitalentwicklung\nfür die Zeit vom 1. Januar bis 31. Dezember 2022\n"
            "in Mio. € Gezeichnetes Kapital Summe Eigenkapital\nBilanz zum 31. Dezember 2021 190,0 7.742,3\n" + _nums())
    assert locate.score_page(page, "BS") == 0


def test_comprehensive_income_page_from_revenue_joins_the_income_statement_candidates():
    is_title = ("Konzern-Gewinn- und Verlustrechnung\n2024 2023\nUmsatzerlöse 1.180 1.135\nMaterialaufwand 434 433\n"
                "Ertragsteuern 60 45\nKonzernergebnis 111 60\nErgebnis je Aktie 2,0 1,1\n" + _nums())
    ci = ("Konzern-Gesamtergebnisrechnung für die Geschäftsjahre 2024 und 2023\nT€ Anhang 2024 2023\nUmsatzerlöse 1.180.766 1.135.351\n"
          "Materialaufwendungen –434.096 –434.924\nErtragsteueraufwendungen –60.268 –45.462\nErgebnis der Periode 111.737 60.534\n"
          "Sonstiges Ergebnis 1.000 2.000\nGesamtergebnis 112.737 62.534\n" + _nums())
    bs = ("Konzernbilanz\nT€ Anhang 31. Dezember 2024 31. Dezember 2023\nSachanlagen 315.028 330.770\nVorräte 343.381 320.758\n"
          "Zahlungsmittel und Zahlungsmitteläquivalente 121.309 158.724\nSumme Vermögenswerte 2.080.019 2.160.673\n"
          "Summe Eigenkapital 608.295 545.048\nVerbindlichkeiten 1.000 2.000\n" + _nums())
    pages = {53: is_title, 88: bs, 90: ci}
    found = locate.locate_pages(pages)
    assert found["BS"][0] == 88 and found["IS"][0] == 90


# ───────── mapping: EPS, owners' share, EBIT, EBITDA, depreciation ─────────

@pytest.mark.parametrize("label,code", [
    ("Unverwässertes und verwässertes Ergebnis je Aktie (in EUR)", "eps_basic"),
    ("Basic and diluted earnings per share", "eps_basic"),
    ("Earnings per share (basic and diluted) €", "eps_basic"),
    ("(Un-)verwässertes Ergebnis je Aktie (in EUR)", "eps_basic"),
    ("Ergebnis je 10-€-Aktie in € unverwässert", "eps_basic"),
    ("Net income per share (basic)", "eps_basic"),
    ("Ergebnis je Aktie (verwässert)", "eps_diluted"),
    ("Ergebnis je Aktie, verwässert (€)", "eps_diluted"),
    ("Konzern-Ergebnis", "net_income"),
    ("davon auf die Aktionäre der KION GROUP AG entfallend", "net_income_parent"),
    ("davon Gewinnanteil Gesellschafter der Fraport AG", "net_income_parent"),
    ("Den Aktionären zuzurechnendes Ergebnis", "net_income_parent"),
    ("Ergebnis vor Zinsen und Ertragsteuern", "operating_income"),
    ("Betriebliches Ergebnis", "operating_income"),
    ("EBITDA (= EBIT + Abschreibungen)", "ebitda"),
    ("Abschreibungen", "depreciation_amortisation"),
    ("Umsatzkosten", "cost_of_sales"),
    ("davon Gewinnanteil Nicht beherrschende Anteile", "net_income_nci"),
    ("davon auf nicht-beherrschende Anteile entfallend", "net_income_nci"),
    ("Ergebnisanteil nicht beherrschender Anteilsinhaber", "net_income_nci"),
])
def test_income_statement_wordings(label, code):
    m = match("IS", label, "")
    assert m and m[0] == code
    assert m[1] == code.startswith("eps")  # per-share values are not scaled


@pytest.mark.parametrize("label", [
    "Earnings per share from continuing operations (basic and diluted) €", "je Stammaktie (in €)",
    "Dividend per share (EUR)", "Weighted average number of ordinary shares used to calculate basic and diluted earnings per share",
    "Unverwässert (in €)",  # outside an EPS heading
    "Gesellschafter entfallend",  # the end of a wrapped minority label (Hypoport)
])
def test_rows_that_are_not_mapped(label):
    assert match("IS", label, "") is None


def test_minority_share_is_not_the_owners_share():
    assert match("IS", "Net income attributable to other shareholders", "") is None or \
        match("IS", "Net income attributable to other shareholders", "")[0] != "net_income_parent"
    assert match("IS", "Net income attributable to shareholders of DBAG", "")[0] == "net_income_parent"



def test_eps_parts_under_an_eps_heading():
    assert eps_code("unverwässert (in €)", "ergebnis je aktie") == "eps_basic"
    assert eps_code("verwässert (in €)", "ergebnis je aktie") == "eps_diluted"
    assert eps_code("unverwässert (in €)", "") is None


def test_existing_rules_keep_their_codes():
    assert match("IS", "Konzernergebnis", "")[0] == "net_income"
    assert match("IS", "Earnings per share (in €)", "")[0] == "eps_basic"
    assert match("IS", "Diluted earnings per share", "")[0] == "eps_diluted"


# ───────── report discovery ─────────

def test_report_kept_for_the_year_its_title_names():
    head = (120, "HORNBACH Holding AG & Co. KGaA Geschäftsbericht 2024/2025 Konzernabschluss zum 28. Februar 2025")
    assert dr.judge(*head, 2024) == "the title names 2025"
    assert dr.other_wanted_year(head, 2024, [2025, 2024], {}) == 2025
    assert dr.other_wanted_year(head, 2024, [2024], {}) is None              # 2025 not wanted
    assert dr.other_wanted_year(head, 2024, [2025, 2024], {2025: "x"}) is None  # 2025 already found


def test_documents_without_lei_are_dropped():
    disc = {"documents": [{"lei": None, "name": "Douglas Group AG", "document_url": "https://corporate.safholland.com/a.pdf"},
                          {"lei": "222100QJQLUJHWREL058", "document_url": "https://x/b.pdf"}],
            "misses": {None: {}, "null": {}, "5299": {}}}
    assert dr.drop_unfilable(disc) == 1
    assert [d["lei"] for d in disc["documents"]] == ["222100QJQLUJHWREL058"]
    assert list(disc["misses"]) == ["5299"]


# ───────── LEIs of index members ─────────

def test_legal_form():
    assert identifiers.legal_form("SAF-HOLLAND SE") == "se"
    assert identifiers.legal_form("Accenture plc") == "plc"
    assert identifiers.legal_form("ACCENTURE INC.") == "inc"
    assert identifiers.legal_form("Douglas Group") is None


class _Res:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class _Conn:
    def __init__(self, members):
        self.members, self.updates = members, []

    def execute(self, sql, params=()):
        if sql.lstrip().startswith("select"):
            return _Res(self.members)
        self.updates.append(params)
        return _Res([{"id": params[1]}])

    def commit(self):
        pass


def test_fill_index_leis_by_exact_name_and_legal_form(monkeypatch):
    import app.indices as ix
    answers = {("SAF-Holland SE", "DE"): {"lei": "222100QJQLUJHWREL058", "name": "SAF-HOLLAND SE", "country": "DE"},
               ("Accenture plc", "IE"): {"lei": "X", "name": "ACCENTURE INC.", "country": "US"}}
    monkeypatch.setattr(ix, "gleif_lookup", lambda client, isin, name, country: answers.get((name, country)))
    monkeypatch.setattr(identifiers.time, "sleep", lambda s: None)
    conn = _Conn([{"cid": "1", "name": "SAF-Holland SE", "country_code": "LU", "isins": [], "names": ["SAF-Holland SE"], "regions": ["DE"]},
                  {"cid": "2", "name": "Accenture plc", "country_code": "IE", "isins": [], "names": ["Accenture plc"], "regions": ["DE"]}])
    assert identifiers.fill_index_leis(conn, client=object(), log=lambda *a: None) == 1
    assert conn.updates == [("222100QJQLUJHWREL058", "1", "222100QJQLUJHWREL058")]


# ───────── segment columns ─────────

W = 5.0


def put(text, x, top, size=8.0):
    return [{"text": ch, "x0": x + i * W, "x1": x + (i + 1) * W, "top": top, "size": size} for i, ch in enumerate(text)]


def right(text, x1, top):
    return put(text, x1 - len(text) * W, top)


def fraport_like():
    """Segment matrix with one line per year and the label beside the prior year only; the column headers stand four
    lines above the first row (Fraport 2025, page 198)."""
    ch = put("Segment-Berichterstattung", 40, 90)
    ch += put("in Mio €", 40, 150) + put("Alpha", 315, 150) + put("Beta", 375, 150) + put("Gamma", 435, 150) + put("Konzern", 515, 150)
    ch += put("2025", 270, 182)
    for x, v in zip((345, 405, 465, 550), ("100,0", "250,0", "300,0", "650,0")):
        ch += right(v, x, 182)
    ch += put("Umsatzerlöse", 40, 192) + put("2024", 270, 192)
    for x, v in zip((345, 405, 465, 550), ("90,0", "180,0", "280,0", "550,0")):
        ch += right(v, x, 192)
    return ch


def test_year_rows_without_label_and_a_distant_header():
    t = page_tables(fraport_like(), 2025, 650e6)
    assert len(t) == 1
    assert t[0]["members"] == [("Alpha", 100e6), ("Beta", 250e6), ("Gamma", 300e6)]
    assert page_tables(fraport_like(), 2024, 550e6)[0]["members"] == [("Alpha", 90e6), ("Beta", 180e6), ("Gamma", 280e6)]
    assert page_tables(fraport_like(), 2025, 500e6) == []  # the sum test still decides


def test_german_region_names_and_broken_header_names():
    assert sum(bool(REGION.search(m)) for m in ("Deutschland", "Übriges Europa", "Asien", "Amerika")) == 4
    assert BAD_LABEL.search("Asien- Konsoli- Pazifik dierung")
    assert not BAD_LABEL.search("Asien-Pazifik")
    assert not BAD_LABEL.search("Nord- und Südamerika")


def test_segment_reports_tried_latest_then_latest_with_revenue():
    todo = [{"id": 3, "company_id": "a", "fy": 2025, "has_revenue": False},
            {"id": 2, "company_id": "a", "fy": 2024, "has_revenue": True},
            {"id": 5, "company_id": "b", "fy": 2025, "has_revenue": True},
            {"id": 7, "company_id": "c", "fy": 2025, "has_revenue": False}]
    assert [[f["id"] for f in fs] for fs in candidates(todo)] == [[3, 2], [5], [7]]


# ───────── ESG text tables ─────────

def test_single_year_esrs_tables():
    md = ("THG-Bruttoemissionen der Kategorien Scope 1, 2 und 3 sowie THG-Gesamtemissionen (t CO2e) 2025\n"
          "Scope-1-THG-Emissionen\nTHG-Bruttoemissionen der Kategorie Scope 1 37.358\n")
    found = {x.code: x.value for x in from_lines(md, 2025)}
    assert found.get("ghg_scope1") == 37358
    md2 = "Brutto Scope 1, 2, 3 und Gesamt-THG-Emissionen\nEinheit 2025\nScope-1-THG-Bruttoemissionen t CO2e 8.049\n"
    assert {x.code: x.value for x in from_lines(md2, 2025)}.get("ghg_scope1") == 8049
    assert from_lines(md2, 2024) == []


def test_esrs_template_header_with_base_and_comparative_year():
    md = ("Gesamte Treibhausgasemissionen (THG-Emissionen)\nin t CO2\neq Basisjahr Vergleichsjahr 2025 ∆ %\n"
          "Scope-1-THG-Emissionen\nScope-1-THG-Bruttoemissionen 7.438 – 7.438 –\n")
    assert {x.code: x.value for x in from_lines(md, 2025)}.get("ghg_scope1") == 7438


def test_percent_tokens():
    assert line_row("Gesamtenergieverbrauch MWh 2.291.061 100 %")[1] == ["2.291.061", "100%"]
    assert line_row("Fluktuation der Mitarbeiter weltweit 1 % 8,8 5,8")[1] == ["8,8", "5,8"]
    assert line_row("Anteil erneuerbarer Quellen 9,9 % 46,1 %")[1] == ["9,9%", "46,1%"]


def test_intensities_scope3_parts_and_sector_subtotals_are_not_amounts():
    md = ("Kennzahl 2025 2024\nCO2-Fußabdruck (Scope 1–3) t CO2/MA 1,9 2,6\n"
          "(nicht in Scope 1 oder Scope 2 enthalten) t CO2e 3.113 3.000\n"
          "Total energy consumption from activities in high climate impact sectors (MWh) 94,624 97,000\n"
          "Total water consumption per € million net revenue m3/€ million 50 52\n")
    assert from_lines(md, 2025) == []


# ───────── multiples inputs ─────────

def test_owners_share_from_net_income_less_non_controlling_interests():
    from app.prices.metrics import derive_inputs
    f, shares, notes = derive_inputs({"net_income": 501.9e6, "net_income_nci": 51.3e6, "eps_basic": 4.88})
    assert f["net_income_parent"] == pytest.approx(450.6e6)
    assert shares == pytest.approx(450.6e6 / 4.88)
    assert any("non-controlling" in n for n in notes)
    f, shares, _ = derive_inputs({"net_income": 100.0, "net_income_parent": 90.0, "net_income_nci": 10.0, "eps_basic": 1.0})
    assert f["net_income_parent"] == 90.0 and shares == 90.0  # a printed owners' share is kept


def test_footnote_digits_and_space_separated_thousands_are_not_read_as_columns():
    md = ("THG-Emissionen 2024 2025 Veränderung\nScope-1-THG Bruttoemissionen t CO2e 35.796 1 30.584 -30 %\n"
          "Bruttomarktbezogene Scope 2 THGEmissionen t CO2e 7 929 30 490 -74,0\nGesamtenergieverbrauch GJ 1 574 357 1 965 294\n")
    assert from_lines(md, 2025) == []
    # a report grouping thousands with points: "612 600 12" are three numbers
    md2 = "Mitarbeitende 2025 2024 Veränderung\nTotal employees 612 600 12\nUmsatz 1.234.567 1.111.111\n"
    assert {x.code: x.value for x in from_lines(md2, 2025)}.get("headcount") == 612
