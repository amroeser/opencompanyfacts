"""PDF statement coverage, round 3 (pdf2 agent, 2026-12-01): spreads read as half pages (Hypoport), kerned and
German unit words (SGL Carbon), note columns headed by the unit, titles followed by the period. Pure unit tests
(no database, no network).

    .venv/bin/python -m pytest tests/api/test_pdf_coverage3.py -q
"""
from app import pipeline_de
from app.financials_pdf import locate
from app.financials_pdf.locate import score_page, title_line
from app.financials_pdf.parse import SCALE_WORDS, HalfPages, is_spread_layout, page_scale, real_page, spread_marks


# ───────── two report pages on one PDF page (Hypoport 2025) ─────────

class _Page:
    def __init__(self, bbox):
        self.bbox = bbox

    def crop(self, bbox):
        return _Page(bbox)


class _Pdf:
    pages = [_Page((0, 0, 1191, 842)), _Page((0, 0, 1191, 842))]


def test_half_pages_number_left_and_right_halves():
    view = HalfPages(_Pdf())
    assert len(view.pages) == 4
    assert view.pages[0].bbox == (0, 0, 595.5, 842)       # half page 1: left half of PDF page 1
    assert view.pages[1].bbox == (595.5, 0, 1191, 842)    # half page 2: right half of PDF page 1
    assert view.pages[3].bbox == (595.5, 0, 1191, 842)
    assert [real_page(n, True) for n in (69, 70, 71)] == [35, 35, 36]
    assert real_page(70, False) == 70


def test_spread_layout_needs_the_shape_and_the_marks():
    spreads = [(595, 842)] + [(1191, 842)] * 83
    marked = ["Konzernabschluss Konzernabschluss\nGeschäftsbericht 2025\n...\n68 69"] * 5
    assert spread_marks(marked[0])
    assert not spread_marks("Konzernbilanz\nUmsatzerlöse 602.612 560.684\n142")
    assert is_spread_layout(spreads, marked)
    assert not is_spread_layout(spreads, ["Konzernbilanz\n142"] * 5)       # a landscape report with one page number
    assert not is_spread_layout([(595, 842)] * 80, marked)                # portrait pages


def test_halves_alternative_is_tried_before_a_rejection(tmp_path, monkeypatch):
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "r.pdf").write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(pipeline_de, "OBJECTS", tmp_path)
    found = {"IS": [69], "BS": [70], "CF": [72], "fiscal_year_end": "12-31", "halves": True}
    monkeypatch.setattr(locate, "locate_halves", lambda path: found)
    alt = pipeline_de.halves_alternative("raw/r.pdf", {"IS": [35], "BS": [31], "auto": True})
    assert alt == {**found, "parser": "auto"}
    assert pipeline_de.halves_alternative("raw/r.pdf", found) is None          # already read as halves
    variants = pipeline_de.variants(alt)
    assert variants and all(v.get("halves") for v in variants)               # the variants keep the numbering
    monkeypatch.setattr(locate, "locate_halves", lambda path: {})
    assert pipeline_de.halves_alternative("raw/r.pdf", {"IS": [35], "BS": [31]}) is None


HYPOPORT_IS = "\n".join([
    "Konzernabschluss", "Geschäftsbericht der Hypoport SE 2025", "Konzernabschluss",
    "IFRS - Konzern - Gewinn- und Verlustrechnung für die Zeit vom 1. Januar bis 31. Dezember 2025",
    "2025 2024", "Anhang in TEUR in TEUR",
    "Umsatzerlöse (3.1) 602.612 560.684", "Provisionen und Leadkosten (3.2) - 336.178 - 319.234",
    "Rohertrag 266.434 241.450", "Aktivierte Eigenleistungen (3.3) 20.825 22.389", "Sonstige Erträge (3.4) 9.913 8.590",
    "Personalaufwand (3.5) - 181.457 - 171.692", "Sonstige Aufwendungen (3.6) - 49.262 - 48.051",
    "Ergebnis vor Zinsen und Steuern (EBIT) 33.039 17.903", "Finanzerträge (3.9) 1.733 2.261",
    "Ergebnis vor Steuern (EBT) 30.772 15.917", "Ertragsteuern und latente Steuern (3.10) - 4.737 - 2.805",
    "Konzernergebnis 26.035 13.112", "Ergebnis je Aktie in EUR (unverwässert/verwässert) (3.11) 3,87 1,85",
])
HYPOPORT_BS = "\n".join([
    "Konzernabschluss", "Geschäftsbericht der Hypoport SE 2025", "IFRS - Konzernbilanz zum 31. Dezember 2025",
    "31.12.2025 31.12.2024", "Aktiva Anhang in TEUR in TEUR", "Langfristige Vermögenswerte",
    "Immaterielle Vermögenswerte (4.1) 357.944 354.232", "Sachanlagen (4.1) 58.532 68.004",
    "Finanzielle Vermögenswerte (4.2) 534 751", "Latente Steueransprüche (4.8) 17.533 27.144", "446.090 458.623",
    "Kurzfristige Vermögenswerte", "Vorräte (4.4) 652 522", "Zahlungsmittel und Zahlungsmitteläquivalente (4.9) 91.876 86.252",
    "246.230 238.250", "692.320 696.873", "Passiva", "Eigenkapital", "Gezeichnetes Kapital (4.10) 6.872 6.872",
])


def test_title_followed_by_the_period_and_a_note_column_headed_by_the_unit():
    assert title_line(HYPOPORT_IS, "IS")
    assert title_line(HYPOPORT_BS, "BS")
    assert score_page(HYPOPORT_IS, "IS") >= 8   # "Anhang in TEUR" is the note column, not a notes page
    assert score_page(HYPOPORT_BS, "BS") >= 8
    assert score_page("Konzernanhang\nErläuterungen zur Bilanz\n" + "\n".join(HYPOPORT_BS.splitlines()[5:]), "BS") == 0


# ───────── unit words (SGL Carbon 2025: "M io. €" kerned; the plain-euro rule read it as euros) ─────────

def test_kerned_and_german_million_units():
    assert page_scale("Konzern-Gewinn- und Verlustrechnung\nM io. € Anhang 2025 2024") == 1_000_000
    assert page_scale("Mio. EUR 2025 2024") == 1_000_000
    assert page_scale("in EUR Mio. 2025 2024") == 1_000_000
    assert page_scale("in Millionen Euro 2025 2024") == 1_000_000
    assert page_scale("EUR Anhang 2025 2024") == 1          # ATOSS: plain euros
    assert not SCALE_WORDS[0][0].search("Premium €")        # a word ending in "m" before the sign is no unit


# ───────── stacked date headers with spaced slashes and an opening-balance column (SUSS MicroTec 2025) ─────────

from app.financials_pdf.parse import _W, parse_words  # noqa: E402


def _words(rows: list[tuple[float, str]]) -> list[_W]:
    """rows of (top, "text@x0-x1 text@x0-x1 ...")"""
    out = []
    for top, spec in rows:
        for tok in spec.split():
            text, pos = tok.rsplit("@", 1)
            x0, x1 = pos.split("-")
            out.append(_W(text, float(x0), float(x1), top))
    return out


def _date(d: str, x0: float) -> str:
    a, b, y = d.split("/")
    return f"{a}@{x0}-{x0 + 9} /@{x0 + 9}-{x0 + 12} {b}@{x0 + 12}-{x0 + 20} /@{x0 + 20}-{x0 + 23} {y}@{x0 + 23}-{x0 + 42}"


def test_stacked_period_header_with_spaced_slashes():
    # income statement: "01/01/2025–" over "12/31/2025"; the comparative shows only its start date
    words = _words([
        (53, "Consolidated@40-143 Statement@146-228 of@231-247 Income@250-308"),
        (103, _date("01/01/2024", 313)),
        (111, _date("01/01/2025–", 251) + " adjusted@328-353"),
        (118, "in@40-45 €@46-51 thousand@53-80 Note@224-239 " + _date("12/31/2025", 249) + " retroactively@314-350"),
        (137, "Sales@40-56 (4)@231-239 503,180@267-293 446,654@326-353"),
        (151, "Cost@40-53 of@54-60 sales@61-76 −323,810@263-293 −269,825@322-353"),
    ])
    page = parse_words(words, 720.0, "Consolidated Statement of Income\nin € thousand", 183)
    assert page.years == [2025, 2024]
    assert [(r.label, r.values) for r in page.rows] == [("Sales", [503180.0, 446654.0]), ("Cost of sales", [-323810.0, -269825.0])]


def test_side_by_side_balance_sheet_with_an_opening_balance_column_is_read_without_it():
    words = _words([
        (53, "Consolidated@40-143 Balance@146-209 Sheet@212-257"),
        (115, "Assets@40-60 Assets@367-387"),
        (128, _date("01/01/2024–", 309) + " " + _date("01/01/2024–", 637)),
        (135, " ".join([_date("12/31/2024", 254), _date("12/31/2024", 309), _date("12/31/2024", 581), _date("12/31/2024", 637)])),
        (143, "adjusted@269-295 adjusted@326-351 adjusted@597-622 adjusted@654-679"),
        (150, "in@40-45 €@46-51 thousand@53-80 Note@166-181 " + _date("12/31/2025", 193) + " retroactively@259-295 retroactively@313-349 "
              "in@367-372 €@374-379 thousand@380-407 Note@494-509 " + _date("12/31/2025", 520) + " retroactively@586-622 retroactively@640-676"),
        (164, "Current@367-388 tax@390-398 assets@400-418 (18)@497-509 5,828@545-563 67@614-622 123@666-679"),
        (168, "Non-current@40-75 assets@77-96"),
        (178, "Cash@367-382 and@383-394 cash@396-409 equivalents@411-443 (19)@497-509 98,697@540-563 136,239@596-622 38,114@656-679"),
        (182, "Intangible@40-68 assets@69-88 (11)@170-181 3,469@217-235 4,616@277-295 5,499@333-351"),
        (192, "Other@367-383 assets@384-403 (20)@497-509 13,117@540-563 17,037@600-622 10,779@656-679"),
        (196, "Goodwill@40-64 (11)@170-181 18,372@213-235 18,631@272-295 18,494@329-351"),
        (206, "Inventories@367-400 (14)@497-509 171,617@540-563 210,672@596-622 165,685@656-679"),
        (216, "Tangible@40-68 assets@69-88 (12)@170-181 96,142@217-235 33,815@277-295 31,129@333-351"),
        (226, "Trade@367-385 receivables@387-430 (15)@497-509 37,789@540-563 26,991@600-622 28,828@656-679"),
    ])
    page = parse_words(words, 720.0, "Consolidated Balance Sheet\nin € thousand", 185)
    assert page.years == [2025, 2024]
    rows = {r.label: r.values for r in page.rows}
    assert rows["Intangible assets"] == [3469.0, 4616.0]          # the opening balance (5,499) is dropped
    assert rows["Goodwill"] == [18372.0, 18631.0]
    assert rows["Cash and cash equivalents"] == [98697.0, 136239.0]
    assert rows["Inventories"] == [171617.0, 210672.0]


# ───────── both halves of a side-by-side balance sheet with headers on different lines (Energiekontor 2025) ─────────

def test_side_by_side_halves_with_their_headers_on_different_lines():
    words = _words([
        (40, "Konzernbilanz@300-360 (IFRS)@362-385 Anhang@420-450 31.12.2025@480-520 31.12.2024@530-570"),
        (52, "A.@300-308 Eigenkapital@310-360"),
        (60, "1.@300-306 Gezeichnetes@308-360 Kapital@362-390 (12.)@420-435 13.942@500-520 13.982@550-570"),
        (70, "Anhang@120-150 31.12.2025@180-220 31.12.2024@230-270 II.@300-306 Kapitalrücklage@308-370 (14.)@420-435 44.680@500-520 44.319@550-570"),
        (80, "A.@20-28 Langfristige@30-80 Vermögenswerte@82-140 III.@300-310 Gewinnrücklagen@312-380 123.505@495-520 115.924@545-570"),
        (90, "I.@20-26 Sachanlagen@28-80 (1.2.)@120-140 66.003@200-220 69.202@250-270 Summe@300-330 Eigenkapital@332-380 224.736@495-520 186.927@545-570"),
        (100, "Summe@20-50 langfristige@52-100 Vermögenswerte@102-160 413.970@195-220 355.088@245-270"),
        (110, "Zahlungsmittel@20-80 (11.)@120-140 126.110@195-220 92.137@250-270"),
        (120, "Summe@20-50 Vermögen@52-100 1.077.941@190-220 774.104@245-270 Summe@300-330 Eigenkapital@332-380 und@382-395 Schulden@397-440 1.077.941@490-520 774.104@545-570"),
    ])
    page = parse_words(words, 600.0, "Konzernbilanz (IFRS)\nIn T€\n" + " ".join(w.text for w in words), 121)
    assert page.years == [2025, 2024]
    rows = [(r.label, r.values) for r in page.rows]
    assert ("I. Sachanlagen (1.2.)", [66003.0, 69202.0]) in rows
    assert ("Summe Vermögen", [1077941.0, 774104.0]) in rows
    assert ("Summe Eigenkapital und Schulden", [1077941.0, 774104.0]) in rows
    assert ("1. Gezeichnetes Kapital (12.)", [13942.0, 13982.0]) in rows


# ───────── two-digit years and "EUR Tsd." (AIXTRON 2025) ─────────

def test_two_digit_year_dates_and_eur_tsd():
    from app.financials_pdf.parse import _parse_text, header_years
    assert header_years(["Konzern-Bilanz", "in EUR Tsd. Anhang 31.12.25 31.12.24"]) == ([2025, 2024], 1)
    assert page_scale("Konzern-Bilanz\nin EUR Tsd. Anhang 31.12.25 31.12.24") == 1_000
    page = _parse_text("Konzern-Bilanz\nin EUR Tsd. Anhang 31.12.25 31.12.24\nAktiva\nSachanlagen 11 241.873 226.915\n"
                       "Summe Aktiva 1.039.783 1.018.387", 225)
    assert page.years == [2025, 2024]
    assert [(r.label, r.values) for r in page.rows] == [("Sachanlagen", [241873.0, 226915.0]), ("Summe Aktiva", [1039783.0, 1018387.0])]


# ───────── locator: note column named in the title line or the head, data rows are no titles ─────────

ENERGIEKONTOR_BS = "\n".join([
    "Erläuterungs-", "Eigenkapital und Schulden ziffer Konzern-", "Konzernbilanz (IFRS) anhang Teil VI 31.12.2025 31.12.2024",
    "In T€", "A. Eigenkapital (12.–18.)", "1. Gezeichnetes Kapital (Nennkapital) (12.) 13.942 13.982",
    "II. Sachanlagen 123.505 115.924", "1. Grundstücke und Gebäude (1.3.) 66.003 69.202 V. Kumulierte Konzernergebnisse (18.) 34.467 9.883",
    "Summe Eigenkapital 224.736 186.927", "Vorräte 432.186 215.647", "Zahlungsmittel und Zahlungsmitteläquivalente (11.) 126.110 92.137",
    "Summe langfristige Vermögenswerte 413.970 355.088 378.606 349.108", "Verbindlichkeiten 1.873 5.624",
    "Summe Vermögen 1.077.941 774.104 Summe Eigenkapital und Schulden 1.077.941 774.104",
])


def test_title_line_with_the_column_header_and_a_note_column_in_the_head():
    assert title_line(ENERGIEKONTOR_BS, "BS")
    assert score_page(ENERGIEKONTOR_BS, "BS") >= 8
    # a notes page stays excluded
    assert score_page("Anhang zum Konzernabschluss\nErläuterungen zur Bilanz\n" + "\n".join(ENERGIEKONTOR_BS.splitlines()[4:]), "BS") == 0
    aix = "KONZERNABSCHLUSS\nKonzern-Bilanz\nin EUR Tsd. Anhang 31.12.25 31.12.24\n" + "\n".join(ENERGIEKONTOR_BS.splitlines()[4:])
    assert score_page(aix, "BS") >= 8


def test_a_table_row_naming_the_income_statement_is_no_title():
    # Grand City 2025: the EPRA earnings table starts from "Earnings per IFRS income statement 587,612 242,131"
    text = "EPRA Earnings*\nFor the year ended 31 December\n2025 2024\n€'000\nEarnings per IFRS income statement 587,612 242,131"
    assert not title_line(text, "IS")


# ───────── plain euros to the cent, a note column header split over two lines, headings above wrapped labels (GFT) ─────────

GFT_RIGHT = "\n".join([
    "Konzernbilanz", "Passiva", "Anhang-", "in € angabe 31.12.2025 31.12.2024", "Eigenkapital",
    "Gezeichnetes Kapital 4.8 26.325.946,00 26.325.946,00", "Kapitalrücklage 4.8 42.147.782,15 42.147.782,15",
    "Gewinnrücklagen 4.8 226.916.695,19 206.180.950,10", "Übrige Rücklagen 4.8 −17.302.132,92 −3.477.664,47",
    "Eigene Aktien 4.8 −15.044.982,87 0,00", "263.043.307,55 271.177.013,78", "Kurzfristige Schulden",
    "Verbindlichkeiten aus Lieferungen und", "L eistungen 4.11 13.804.851,68 12.980.452,52",
    "Finanzierungsverbindlichkeiten 4.11 66.291.821,27 52.385.748,28", "282.218.901,50 259.491.394,00",
])


def test_plain_euros_to_the_cent_and_headings_above_wrapped_labels():
    from app.financials_pdf.parse import _parse_text
    assert page_scale(GFT_RIGHT) == 1
    assert page_scale("in € angabe 31.12.2025 31.12.2024\nUmsatzerlöse 1.234,5 1.111,1") == 1   # "Anhang-" over "angabe"
    page = _parse_text(GFT_RIGHT, 144)
    rows = [(r.label, r.values, r.section, r.unlabelled) for r in page.rows]
    assert rows[5] == ("Eigenkapital", [263043307.55, 271177013.78], "Eigenkapital", True)   # no header text in the label
    assert rows[6][:3] == ("Verbindlichkeiten aus Lieferungen und L eistungen", [13804851.68, 12980452.52], "Kurzfristige Schulden")
    assert rows[8][:2] == ("Kurzfristige Schulden", [282218901.5, 259491394.0])


def test_a_header_row_of_years_is_no_row_of_values():
    from app.financials_pdf.parse import _parse_text
    # pbb 2025: "Ergebnis je Aktie" / "in € Note 2025 2024" heads the earnings-per-share block
    page = _parse_text("Gewinn- und Verlustrechnung\nin Mio. € Note 2025 2024\nZinsüberschuss 1.234 1.111\nErgebnis nach Steuern -284 90\n"
                       "Ergebnis je Aktie\nin € Note 2025 2024\nUnverwässertes Ergebnis je Aktie 49 -2,30 0,48", 102)
    assert [(r.label, r.values) for r in page.rows][1:] == [("Ergebnis nach Steuern", [-284.0, 90.0]),
                                                         ("Unverwässertes Ergebnis je Aktie", [-2.3, 0.48])]


# ───────── fiscal-year ranges and US dates (KWS SAAT: "2025/2026", "06/30/2026") ─────────

def test_fiscal_year_ranges_name_the_end_year():
    from app.financials_pdf.parse import _parse_text, header_years
    assert header_years(["in € thousand Note no. 2025/2026 2024/2025"]) == ([2026, 2025], 0)
    assert header_years(["in € million 2025/26 2024/25"]) == ([2026, 2025], 0)
    assert header_years(["Bond 2025/2030 2025 2024"])[0] == [2025, 2030, 2025, 2024]     # not a fiscal year range
    page = _parse_text("Consolidated Statement of Comprehensive Income\nin € thousand Note no. 2025/2026 2024/2025\n"
                       "Net sales 6.1 1,626,821 1,676,628", 139)
    assert page.years == [2026, 2025] and page.rows[0].values == [1626821.0, 1676628.0]
    found = locate.locate_pages({1: "Consolidated Income Statement\nin € thousand 2025/2026 2024/2025\n" + "Net sales 1,626,821 1,676,628\n" * 12
                                 + "Cost of sales 631,020 619,198\nIncome taxes 1 2\nEarnings after taxes 160,835 236,346\nEarnings per share 4.87 7.16",
                                 2: "Consolidated Balance Sheet\nin € thousand Note no. 06/30/2026 06/30/2025\n" + "Inventories 1,000 2,000\n" * 12
                                 + "Total assets 2,824,230 2,676,221\nEquity 1,000 2,000\nLiabilities 3,000 4,000"})
    assert found.get("fiscal_year_end") == "06-30"


# ───────── a short comparative period and doubled glyphs (DBAG 2025) ─────────

def test_a_comparative_shorter_than_a_year_is_dropped():
    from app.financials_pdf.parse import _parse_text, clean_text, short_columns
    head = "in Tsd. € Konzernanhang 1.1.2025 bis 31.12.2025 1.10.2024 bis 31.12.2024"
    assert short_columns(head) == {1}
    assert short_columns("in Tsd. € 1.1.2025 bis 31.12.2025 1.1.2024 bis 31.12.2024") == set()
    page = _parse_text("Konzern-Gesamtergebnisrechnung\n" + head + "\n4 Quartale 1 Quartal\nfür den Zeitraum vom 1. Januar 2025\n"
                       "Personalaufwand 11 -31.534 -8.315\nKonzernergebnis 24.698 -35.227", 75)
    assert page.years == [2025]
    assert [(r.label, r.values) for r in page.rows] == [("Personalaufwand", [-31534.0]), ("Konzernergebnis", [24698.0])]
    assert clean_text("in Tsd. € Konzernanhang 3311..1122..22002255 31.12.2024") == "in Tsd. € Konzernanhang 31.12.2025 31.12.2024"
    assert clean_text("Umsatz 11223344 55") == "Umsatz 11223344 55"        # only dates and years are undoubled


# ───────── IFRS statements of a company without subsidiaries, a space glyph mapped to a control character (HAMBORNER) ─────────

def test_single_entity_ifrs_statements_and_backspace_spaces():
    from app.financials_pdf.parse import _parse_text, clean_text
    assert clean_text("SUMME\x08VERMÖGENSWERTE 1.062.477") == "SUMME VERMÖGENSWERTE 1.062.477"
    nav = "IM ÜBERBLICK\nUNTERNEHMEN\nLAGEBERICHT\nEINZELABSCHLUSS\nWEITERE ANGABEN\n"
    is_page = nav + "Gewinn- und Verlustrechnung\nIN T€ ANHANG 2025 2024\n" + "Erlöse aus Mieten und Pachten 90.321 92.987\n" * 10 + \
        "Ertragsteuern 1 2\nErgebnis der Periode 12.488 16.270\nErgebnis je Aktie (in €) 0,15 0,20"
    bs_page = nav + "Bilanz\nIN T€ ANHANG 31.12.2025 31.12.2024\n" + "Sachanlagen 2.621 2.545\n" * 10 + \
        "SUMME VERMÖGENSWERTE 1.062.477 1.133.474\nEigenkapital 384.645 411.166\nVerbindlichkeiten 1 2\nZahlungsmittel 42.505 51.766"
    pages = {2: "Inhalt\nEINZELABSCHLUSS NACH IFRS\nBilanz 60", 59: is_page, 60: bs_page}
    assert score_page(bs_page, "BS") == 0                                     # a parent-company page in a group report
    found = locate.locate_pages(pages)
    assert found["IS"] == [59] and found["BS"] == [60] and found["single_entity"] is True
    assert locate.locate_pages({59: is_page, 60: bs_page}) == {}             # without the IFRS single-entity statement
    page = _parse_text("Bilanz\nIN T€ ANHANG 31.12.2025 31.12.2024\nEigenkapital 384.645 411.166\n"
                       "SUMME EIGENKAPITAL, VERBINDLICHKEITEN\nUND RÜCKSTELLUNGEN 1.062.477 1.133.474", 60)
    assert page.rows[-1].label == "SUMME EIGENKAPITAL, VERBINDLICHKEITEN UND RÜCKSTELLUNGEN"


def test_german_side_totals_map():
    from app.financials_pdf.mapping import match
    assert match("BS", "SUMME VERMÖGENSWERTE")[0] == "total_assets"
    assert match("BS", "Summe Vermögen")[0] == "total_assets"
    assert match("BS", "Summe Eigenkapital und Schulden")[0] == "total_equity_and_liabilities"
    assert match("BS", "SUMME EIGENKAPITAL, VERBINDLICHKEITEN UND RÜCKSTELLUNGEN")[0] == "total_equity_and_liabilities"
    assert match("BS", "Summe Eigenkapital")[0] == "total_equity"
    assert match("IS", "Erlöse aus Mieten und Pachten")[0] == "revenue"                 # a REIT's revenue (HAMBORNER)
    assert match("IS", "Ergebnis der Periode")[0] == "net_income"


# ───────── sentences and notes headings are no titles; one statement of comprehensive income (PNE, DBAG) ─────────

def test_sentences_and_notes_headings_are_no_titles():
    assert not title_line("(Vorjahr: 0,3 Mio. Euro) erfolgswirksam erfasst.\naus dem sonstigen Ergebnis in die Gewinn- und Verlustrechnung umgegliedert.", "IS")
    assert not title_line("Erläuterungen zur\nKonzern-Gesamtergebnisrechnung\nund Konzernbilanz", "CI")
    assert not title_line("Erläuterungen zur\nKonzern-Gesamtergebnisrechnung\nund Konzernbilanz", "BS")
    assert title_line("KONZERNGESAMTERGEBNISRECHNUNG (IFRS)\nder PNE AG, Cuxhaven", "CI")
    assert title_line("IFRS - Konzern - Gewinn- und Verlustrechnung", "IS")


def test_one_statement_of_comprehensive_income_is_the_income_statement():
    ci = "Konzern-Gesamtergebnisrechnung\nin Tsd. € 2025 2024\n" + "Umsatzerlöse 230,2 210,4\n" * 10 + \
        "Steuern vom Einkommen und vom Ertrag 1 2\nKonzernergebnis 24.698 -35.227\nSonstiges Ergebnis 1 2\nGesamtergebnis 3 4\nErgebnis je Aktie 1,39 -1,93"
    bs = "Konzernbilanz\nin Tsd. € 31.12.2025 31.12.2024\n" + "Sachanlagen 12.166 12.769\n" * 10 + \
        "Summe Aktiva 922.974 848.274\nSumme Eigenkapital 1 2\nVerbindlichkeiten 1 2\nFlüssige Mittel 3 4"
    found = locate.locate_pages({75: ci, 77: bs})
    assert found["IS"] == [75] and found["BS"] == [77]


# ───────── unlabelled side totals and ", gesamt" subtotals (PNE 2025) ─────────

def test_unlabelled_total_under_a_heading_is_found_by_the_sum_test():
    from app.financials_pdf.run import part_label
    assert part_label("langfristige vermögenswerte, gesamt") == "summe langfristige vermögenswerte"
    assert part_label("kurzfristige vermögenswerte, gesamt") == "summe kurzfristige vermögenswerte"
    assert part_label("eigenkapital (20)") == "eigenkapital"                         # RWE 2025 (German edition)


def test_german_neuter_subtotals_take_part_in_the_sum_test():
    from app.financials_pdf.run import infer_bs_total, BS_PARTS
    import re
    assert re.search(BS_PARTS["nca"], "langfristiges vermögen") and re.search(BS_PARTS["ca"], "kurzfristiges vermögen")
    parts = {"nca": [67384.0, 63420.0], "ca": [34333.0, 35022.0]}
    assert infer_bs_total(parts, [101717.0, 98442.0]) == "total_assets"


def test_equity_total_without_a_label_is_implied_by_the_printed_subtotals():
    from app.financials_pdf.run import BS_PARTS, implied_equity_total
    import re
    assert re.search(BS_PARTS["ncl"], "summe langfristige schulden") and not re.search(BS_PARTS["nca"], "summe langfristige schulden")
    parts = {"nca": [809.5, 750.5], "ca": [372.1, 511.6], "ncl": [758.5, 852.7], "cl": [268.9, 214.8]}
    side = [[76.6, 76.6], [86.3, 86.3], [154.1, 194.6], [758.5, 852.7], [268.9, 214.8]]   # PNE 2025, equity under "IV. ..."
    assert implied_equity_total(parts, [1181.5, 1262.1], side, {"total_assets"}) == "total_equity_and_liabilities"
    assert implied_equity_total(parts, [1181.5, 1262.1], side[:2], {"total_assets"}) is None          # no printed equity
    assert implied_equity_total(parts, [1181.5, 1262.1], side, set()) is None                         # assets total first
    assert implied_equity_total({**parts, "eq": [154.1, 194.6]}, [1181.5, 1262.1], side, {"total_assets"}) is None


def test_operating_result_above_revenue_is_plausible_when_the_net_income_carries_it():
    # Grand City 2025: property revaluations lift the operating profit (602.7m) above revenue (601.5m); net income 587.6m
    gcp = {2025: {"revenue": 601_457e3, "operating_income": 602_719e3, "net_income": 587_612e3, "total_assets": 11_503_423e3,
                  "eps_basic": 2.67, "net_income_parent": 470_430e3}}
    assert pipeline_de.implausible_values(gcp) is None
    nem = {2025: {"revenue": 1_191_232e3, "operating_income": 1_204_033e3, "net_income": 221_010e3, "total_assets": 2_118_214e3}}
    assert "operating income above revenue" in pipeline_de.implausible_values(nem)


def test_period_starts_above_their_ends_and_untitled_income_pages():
    from app.financials_pdf.parse import header_years
    # Verbio 2024/2025: "01.07.2024– 01.07.2023–" above "TEUR 30.06.2025 30.06.2024 Anhang"
    assert header_years(["Konzerngesamtergebnisrechnung", "01.07.2024– 01.07.2023–", "TEUR 30.06.2025 30.06.2024 Anhang"]) == ([2025, 2024], 2)
    ci = "Konzerngesamtergebnisrechnung\nTEUR 30.06.2025 30.06.2024\n" + "Umsatzerlöse 1.579.832 1.658.034\n" * 10 + \
        "Ertragsteuern –3.183 –40.125\nPeriodenergebnis –137.946 20.145\nErgebnis je Aktie –2,17 0,31\nSonstiges Ergebnis 1 2"
    text = "Konzernlagebericht\nErtragslage 2025 2024\n" + \
        "Umsatzerlöse Materialaufwand Periodenergebnis Ergebnis je Aktie Ertragsteuern 1.234 2.345\n" * 16
    bs = "Konzernbilanz\nTEUR 30.06.2025 30.06.2024\n" + "Sachanlagen 690.144 700.000\n" * 10 + \
        "Summe Aktiva 1.283.070 1.368.763\nEigenkapital 1 2\nVerbindlichkeiten 1 2\nZahlungsmittel 3 4"
    assert score_page(text, "IS") >= 8                       # management report text scores as an untitled candidate
    found = locate.locate_pages({37: text, 100: ci, 102: bs})
    assert found["IS"] == [100] and found["BS"] == [102] and found["fiscal_year_end"] == "06-30"


def test_a_navigation_word_before_a_total_is_dropped():
    from app.financials_pdf.mapping import match
    from app.financials_pdf.run import match_label
    assert match("BS", match_label("FURTHER TOTAL ASSETS"))[0] == "total_assets"      # Fresenius Medical Care 2025
    assert match_label("TOTAL LIABILITIES AND EQUITY") == "TOTAL LIABILITIES AND EQUITY"
    assert match_label("Other total assets") == "Other total assets"                  # only an upper-case word goes


def test_roman_note_references_and_unspaced_outline_numbers():
    from app.financials_pdf.mapping import match
    from app.financials_pdf.run import match_label
    assert match_label("1. Umsatzerlöse VI.1.") == "Umsatzerlöse"                     # PNE 2025
    assert match_label("Anlagevermögens, Sachanlagen und Nutzungsrechte V.2./V.12.") == "Anlagevermögens, Sachanlagen und Nutzungsrechte"
    assert match("IS", match_label("19.Konzernergebnis"))[0] == "net_income"
    assert match_label("Summe Aktiva") == "Summe Aktiva"


def test_hyphenated_german_titles_and_numbered_note_columns():
    assert title_line("Geschäftsbericht 2023\nKonzern-Gewinn-und-Verlust-Rechnung (IFRS) der adidas AG\nin Mio. € 2023 2022", "IS")
    alz = "Konzernabschluss | Geschäftsbericht 2021\nKonzernbilanz\nin TEUR Anhang Nr. 31.12.2020 31.12.2021\n" + \
        "Sachanlagen 21 101.763 101.763\n" * 12 + "Summe Aktiva 1 2\nEigenkapital 1 2\nSchulden 3 4\nVorräte 5 6\nZahlungsmittel 7 8"
    assert score_page(alz, "BS") >= 8                       # Alzchem 2021: "Anhang Nr." heads the note column


def test_outline_letters_and_the_closing_total_of_the_balance_sheet():
    from app.financials_pdf.mapping import match
    from app.financials_pdf.parse import Row
    from app.financials_pdf.run import closing_total, part_label
    assert part_label("aktiva a. langfristige vermögenswerte") == "langfristige vermögenswerte"     # Basler 2023
    assert part_label("b. kurzfristige vermögenswerte") == "kurzfristige vermögenswerte"
    assert part_label("a. eigenkapital") == "eigenkapital"
    last = Row(order=40, label="III. Kurzfristige sonstige finanzielle Schulden", values=[255755.0, 265527.0], raw="", unlabelled=True)
    fv = {"total_assets": [255755.0, 265527.0]}
    eq = {"eq": [139175.0, 141486.0]}
    assert closing_total(last, True, eq, fv, {"total_assets"}) == "total_equity_and_liabilities"
    assert closing_total(last, False, eq, fv, {"total_assets"}) is None              # not the last row
    assert closing_total(last, True, {}, fv, {"total_assets"}) is None               # equity not read: maybe the assets side
    labelled = Row(order=40, label="Sonstige Schulden", values=[255755.0, 265527.0], raw="")
    assert closing_total(labelled, True, eq, fv, {"total_assets"}) is None           # a labelled line keeps its label
    other = Row(order=40, label="x", values=[255755.0, 260000.0], raw="", unlabelled=True)
    assert closing_total(other, True, eq, fv, {"total_assets"}) is None
    assert match("IS", "Konzernjahresfehlbetrag/-überschuss")[0] == "net_income"
    assert match("IS", "Jahresfehlbetrag/-überschuss des Konzerns")[0] == "net_income"
    assert match("IS", "Ergebnis pro Aktie verwässert = unverwässert (Euro)")[0] == "eps_basic"


def test_label_free_sum_test_and_german_side_totals_without_comma():
    from app.financials_pdf.mapping import match
    from app.financials_pdf.run import Blocks
    assert match("BS", "Aktiva gesamt")[0] == "total_assets"                           # Delivery Hero 2024
    assert match("BS", "Passiva gesamt")[0] == "total_equity_and_liabilities"
    b = Blocks()                                                                        # Carl Zeiss Meditec 2024
    for v in ([982505.0, 415783.0], [706850.0, 259489.0], [491362.0, 445925.0], [2180717.0, 1121197.0],
              [536556.0, 520228.0], [675927.0, 1391499.0], [1212483.0, 1911727.0]):
        b.add(v)
    assert b.side_total([3393200.0, 3032924.0])
    assert not Blocks().side_total([3393200.0, 3032924.0])
