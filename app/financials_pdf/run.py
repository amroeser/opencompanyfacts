"""Extract consolidated statements from stored PDF annual reports and store them.

    .venv/bin/python -m app.financials_pdf.run            # every PDF listed in pages.json
    .venv/bin/python -m app.financials_pdf.run --ixbrl    # also Mercedes-Benz 2024 inline XBRL (XHTML)
    .venv/bin/python -m app.financials_pdf.run --force    # re-read every PDF, also unchanged ones

Incremental: a filing is read again only when its fingerprint changes (stored PDF, page map, parser code, mapping
version, the template's line items, fiscal year; app.financials_pdf.state) or when a value it printed has no current
value any more (e.g. the XBRL value that prefer_xbrl preferred was withdrawn), so an unchanged report keeps its values
instead of getting a new version of each on every run.

Writes, per filing:
- statement_roles (source='pdf') + statement_lines with the printed labels, order, page and values;
- financial_values (method='pdf_table', source_page, confidence) for every printed line that maps to a
  standardised line item that exists in line_item_definitions (owns that template; re-run after
  it grows and more lines map);
- QC: balance check (total assets = total equity and liabilities, app.qc flag bs_not_balanced on total assets);
  balanced years raise the confidence of the balance-sheet values.
Never invents numbers: unreadable or missing cells stay missing.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pdfplumber
from psycopg.types.json import Jsonb

from app import basis, plausible, qc
from app.db import connect
from app.financials_pdf import pagemaps, state
from app.financials_pdf.locate import wrong_page
from app.financials_pdf import more
from app.financials_pdf.mapping import ABS_CODES, RULES, match
from app.storage import read_text
from app.financials_pdf.parse import SCALE_WORDS, HalfPages, ParsedPage, page_text, parse_page, real_page

ROOT = Path(__file__).resolve().parent.parent.parent
OBJECTS = ROOT / "data" / "objects"
PAGES = pagemaps.load()  # repo pages.json + the pipeline's maps in the data volume
MAPPING_VERSION = "pdf-2026.11-0"
EXTRACTOR = "statements"  # pdf_extract_state.extractor
STATEMENT_TITLES = {"IS": "Consolidated income statement", "CI": "Consolidated statement of comprehensive income",
                    "BS": "Consolidated balance sheet", "CF": "Consolidated statement of cash flows"}


def slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:120] or "unlabelled"


# Unlabelled total rows (the PDF prints only the number under a rule). 2026-11-07: such a row is taken
# as a balance-sheet total only when it equals the sum of the printed subtotals above it (±0.5 % every year),
# so the balance check still compares two independently printed numbers.
BS_PARTS = {
    "nca": r"^(?:total )?non-current assets$|^langfristige vermögenswerte$|^langfristiges vermögen$|^langfristige aktiva$|^summe langfristige(?! (?:schulden|verbindlichkeiten))",
    "ca": r"^(?:total )?current assets$|^kurzfristige vermögenswerte$|^kurzfristiges vermögen$|^kurzfristige aktiva$|^summe kurzfristige vermögenswerte",
    "eq": r"^(?:total )?(?:shareholders'? )?equity$|^eigenkapital$|^summe eigenkapital$|^group equity$|^konzerneigenkapital$|^gesamtes eigenkapital$",
    "ncl": r"^(?:total )?non-current liabilities$|^(?:summe )?langfristige (?:schulden|verbindlichkeiten|passiva)$",
    "cl": r"^(?:total )?current liabilities$|^(?:summe )?kurzfristige (?:schulden|verbindlichkeiten|passiva)$",
}
BS_SIDE_LABELS = {"assets", "total", "equity and liabilities", "liabilities and equity", "aktiva", "passiva", "summe",
                  # German balance sheets print "Bilanzsumme" / "Gesamt" on both sides; the sum test decides the side
                  "gesamt", "bilanzsumme", "summe aktiva", "summe passiva"}


def infer_bs_total(parts: dict, values: list) -> str | None:
    def close(a, b):
        return a is not None and b is not None and abs(a - b) <= 0.005 * max(abs(a), abs(b), 1)

    def matches(keys):
        if not all(k in parts for k in keys) or not any(v is not None for v in values):
            return False
        return all(v is None or close(v, sum((parts[k][i] or 0) for k in keys)) for i, v in enumerate(values))
    # assets and liabilities held for sale may be printed after the current subtotal and outside it (TAG Immobilien)
    if "eq" in parts and (matches(("eq", "ncl", "cl")) or matches(("eq", "ncl", "cl", "hfsl"))):  # liabilities side comes after the assets side
        return "total_equity_and_liabilities"
    if matches(("nca", "ca")) or matches(("nca", "ca", "hfs")):
        return "total_assets"
    return None


def income_total(label: str, values: list, revenue: list | None) -> bool:
    """"Operating income" printed as revenue plus other income (Nemetschek 2025: 1,204,033 above revenue of
    1,191,232; its operating result is the later "Operating result (EBIT)" line). Only a label without a result word
    whose every value is at least revenue."""
    if not revenue or re.search(r"ebit|result|ergebnis|profit|gewinn|earnings|loss", label, re.I):
        return False
    pairs = [(v, r) for v, r in zip(values, revenue) if v is not None and r is not None]
    return bool(pairs) and all(r > 0 and v >= r for v, r in pairs)


def part_label(lab: str) -> str:
    """Drop a side heading joined to the first subtotal's label ("assets non-current assets", Bilfinger 2025) and a
    lettered note reference ("eigenkapital e.8", LEG 2025)."""
    lab = strip_margin(lab)
    lab = re.sub(r"\s+\(\d{1,2}[a-z]\)$", "", lab)  # "(10a)"
    lab = re.sub(r"\s+[a-h]\.\d{1,2}(?:\.\d{1,2})*\.?$", "", lab)
    lab = re.sub(r"^(.+?),\s*gesamt$", r"summe \1", lab)  # "Langfristige Vermögenswerte, gesamt" (PNE 2025)
    lab = re.sub(r"\s+\(\d{1,2}(?:\.\d{1,2})*\)$", "", lab)  # a note reference in brackets ("Eigenkapital (20)", RWE)
    side = re.match(r"^(?:assets|aktiva|equity (?:and|&) liabilities|passiva)\s+(.+)$", lab)
    if side and any(re.search(rx, part_label(side.group(1))) for rx in BS_PARTS.values()):
        return part_label(side.group(1))
    # outline numbering ("a. langfristige vermögenswerte", "b. kurzfristige vermögenswerte", Basler)
    return re.sub(r"^(?:[ivx]{1,4}|\d{1,2}|[a-h])\.\s*(?=[a-zäöü])", "", lab)


def infer_side_total(parts: dict, values: list, taken: set) -> str | None:
    """infer_bs_total, but each side has one total: a second match of a code already read is the other side's total
    (LEG 2025: "Summe Passiva" also equals non-current + current + held-for-sale assets; its label then decides)."""
    code = infer_bs_total(parts, values)
    return None if code in taken else code


def implied_equity_total(parts: dict, values: list, candidates: list[list], taken: set) -> str | None:
    """The equity-and-liabilities total when the equity subtotal is printed without a recognisable label (PNE 2025:
    under "IV. Gewinnrücklagen"): the total less the printed non-current and current liabilities must equal a row
    printed on the same side, so three printed subtotals still add up to the printed total."""
    if "total_equity_and_liabilities" in taken or "total_assets" not in taken or "eq" in parts or not {"ncl", "cl"} <= parts.keys():
        return None
    for cand in candidates:
        if any(v is not None for v in cand) and infer_bs_total({**parts, "eq": cand}, values) == "total_equity_and_liabilities":
            return "total_equity_and_liabilities"
    return None


def closing_total(row, is_last: bool, parts: dict, first_values: dict, taken: set) -> str | None:
    """The last row of the balance sheet, printed without a label after the equity block and equal to the assets total
    in every year, is the equity-and-liabilities total (Basler 2023: liabilities subtotals under headings the parser
    cannot tell apart). The equity subtotal must have been read, so the row is on the other side."""
    ta = first_values.get("total_assets")
    if not is_last or not row.unlabelled or "eq" not in parts or "total_equity_and_liabilities" in taken or not ta:
        return None
    pairs = [(v, a) for v, a in zip(row.values, ta) if v is not None and a is not None]
    if pairs and len(pairs) == sum(v is not None for v in row.values) and all(abs(v - a) <= 0.005 * max(abs(a), 1) for v, a in pairs):
        return "total_equity_and_liabilities"
    return None


def _sums_to(rows: list[list], values: list) -> bool:
    """values equal the column sums of rows (±0.5 % in every year printed; two rows or more)."""
    if len(rows) < 2 or not any(v is not None for v in values):
        return False
    for i, v in enumerate(values):
        if v is None:
            continue
        col = [r[i] for r in rows if i < len(r) and r[i] is not None]
        if not col or abs(sum(col) - v) > 0.005 * max(abs(v), 1):
            return False
    return True


class Blocks:
    """Label-free sum test for balance sheets whose subtotals and totals are printed without labels and whose wrapped
    labels the parser cannot place (Carl Zeiss Meditec 2024): a row equal to the sum of the rows since the last
    subtotal closes a block; an unlabelled row equal to the sum of two or more blocks closes a side."""

    def __init__(self):
        self.rows: list[list] = []
        self.blocks: list[list] = []

    def side_total(self, values: list) -> bool:
        if _sums_to(self.blocks, values):
            self.rows, self.blocks = [], []
            return True
        return False

    def add(self, values: list) -> None:
        if _sums_to(self.rows, values):
            self.blocks.append(values)
            self.rows = []
        elif self.blocks and self.rows and _sums_to([self.blocks[-1], *self.rows], values):
            # a subtotal that adds rows to the block above ("equity of the shareholders" + non-controlling interests =
            # equity, Jungheinrich): it replaces that block
            self.blocks[-1] = values
            self.rows = []
        else:
            self.rows.append(values)


def second_side_total(taken: set) -> str | None:
    """A bare side total ("Total", "Bilanzsumme") after the assets total has been read closes the other side (HUGO BOSS
    and Medios 2025 print the same label under both sides); the balance check then compares the two printed totals."""
    if "total_assets" in taken and "total_equity_and_liabilities" not in taken:
        return "total_equity_and_liabilities"
    return None


HELD_FOR_SALE = r"held for sale|zur veräußerung"


def held_for_sale_part(parts: dict, label: str) -> str | None:
    """The part key of a held-for-sale line: assets before the equity subtotal, liabilities after it."""
    if not re.search(HELD_FOR_SALE, label):
        return None
    return "hfsl" if "eq" in parts else "hfs"


# Banks print a bare "Total" under each side and have no current/non-current subtotals for the sum test.
# A page whose header names exactly one side (Commerzbank: "Assets | €m ...", next page "Liabilities and equity")
# assigns that side's total; the balance check still compares the two printed numbers.
SIDE_HEADS = (("total_assets", r"(?im)^\W*(?:assets|aktiva)\b"),
              ("total_equity_and_liabilities", r"(?im)^\W*(?:liabilities and equity|equity and liabilities|passiva)\b"))


def side_total(head_text: str) -> str | None:
    hits = [code for code, rx in SIDE_HEADS if re.search(rx, head_text or "")]
    return hits[0] if len(hits) == 1 else None


# a cross-reference printed in the margin beside the row and read into its label ("Erläuterungen hierzu",
# "siehe Anhang, insbesondere IV.,", Bechtle 2022)
MARGIN_NOTE = re.compile(r"^(?:erläuterungen\s+hierzu|siehe\s+(?:konzern)?anhang,?(?:\s*insbesondere\s+[ivx]{1,4}\.?,?)?|"
                         r"see\s+(?:the\s+)?notes?,?(?:\s*in particular\s+[ivx]{1,4}\.?,?)?)\s+(?=\S)", re.I)


def strip_margin(label: str) -> str:
    """A label without a margin cross-reference in front and with "Gesamt X" read as "Summe X" ("Gesamt Aktiva",
    "Gesamt langfristige Vermögenswerte", Wacker Neuson)."""
    lab = MARGIN_NOTE.sub("", label.strip())
    return re.sub(r"^gesamt\s+(?=\S{3,})", lambda m: "Summe " if lab[:1].isupper() else "summe ", lab, flags=re.I)


def match_label(label: str) -> str:
    """Normalise printed labels before template matching: split letters from PDF kerning
    ("T otal"), a trailing group name ("Total assets of the Dürr Group") and note references ("Equity 28.)")."""
    lab = re.sub(r"^([A-ZÄÖÜ]) (?=[a-zäöü]{2,})", r"\1", label.strip())  # PDF kerning: "T otal", "S umme Aktiva"
    lab = strip_margin(lab)
    # a menu entry printed on the row's line ("Konzernabschluss Umsatzerlöse", SAF-HOLLAND 2023)
    lab = re.sub(r"^(?:Konzern(?:abschluss|bilanz|anhang|lagebericht)|Konzern-?[A-Za-zäöüÄÖÜ-]*rechnung)\s+(?=[A-ZÄÖÜ])", "", lab)
    lab = re.sub(r"\s+\(\d{1,2}[a-z]\)$", "", lab)  # lettered note references in brackets ("Geschäfts- oder Firmenwert (10a)")
    lab = re.sub(r"\s+of the [\w&.\- ]{2,60}? group$", "", lab, flags=re.I)
    # the group's name after a side total ("Total assets Dürr Group", "Total equity and liabilities Dürr Group")
    lab = re.sub(r"^(total (?:assets|equity and liabilities|liabilities and (?:shareholders['’]? )?equity))\s+[A-ZÄÖÜ][\w&.\- ]{1,40}?\s+(?:group|gruppe|konzern)$",
                 r"\1", lab, flags=re.I)
    lab = re.sub(r"\s+\d{1,2}(?:\.\d{1,2})*\.?\)?$", "", lab)
    lab = re.sub(r"\s+[A-H]\.\d{1,2}(?:\.\d{1,2})*\.?(?:\s*\([A-H]\.\d{1,2}(?:\.\d{1,2})*\))?$", "", lab)  # "C.1 (A.3.2)" (CANCOM)
    lab = re.sub(r"\s+[A-H]\.\d{1,2}(?:\.\d{1,2})*\.?$", "", lab)  # lettered note references ("Sachanlagen E.2", LEG)
    lab = re.sub(r"\s+(?:[IVX]{1,4}\.\d{1,2}\.?(?:/|\s*$))+$", "", lab)  # roman ones ("Umsatzerlöse VI.1.", "V.2./V.12.", PNE)
    # "Aktiva, gesamt" / "Passiva, gesamt" / "Eigenkapital, gesamt" are the German "Summe …" totals;
    # US-style "stockholders'" and TUI's "Total equity, liabilities and provisions" are the usual totals
    lab = re.sub(r"^(?:[IVX]{1,4}|\d{1,2}|[A-H])\.\s*(?=[A-ZÄÖÜ])", "", lab)  # outline numbering ("1. Umsatzerlöse")
    lab = re.sub(r"^[+=–-]\s+(?=[A-Za-zÄÖÜ(])", "", lab)  # bridge signs in front of labels ("+ Income taxes", "= EBIT"; DHL)
    lab = re.sub(r"^\d{1,2}\s+(?=(?:Total|Summe|Gesamt)\b)", "", lab)
    # a word of the navigation bar printed on the row's line ("FURTHER TOTAL ASSETS", Fresenius Medical Care 2025)
    lab = re.sub(r"^[A-ZÄÖÜ’']{3,}\s+(?=(?:TOTAL|SUMME)\b)", "", lab) # note number before a total ("6 Total equity", )
    lab = re.sub(r"^(.+?),\s*gesamt$", r"Summe \1", lab, flags=re.I)
    lab = re.sub(r"^summe (?:der )?vermögenswerte$", "Summe Aktiva", lab, flags=re.I)
    lab = re.sub(r"^summe (?:des )?eigenkapitals? und (?:der )?(?:schulden|verbindlichkeiten)$", "Summe Passiva", lab, flags=re.I)
    lab = re.sub(r"\bstockholders['´’]?", "shareholders'", lab, flags=re.I)
    lab = re.sub(r"^total equity, liabilities and provisions$", "Total equity and liabilities", lab, flags=re.I)
    return lab


# A balance sheet that prints the shareholders' part ("Shareholders' equity", "Konzerneigenkapital") and, after
# non-controlling interests or AT1 capital, a "Total equity" line: that line is total equity (Deutsche Bank, Allianz).
TOTAL_EQUITY = re.compile(r"^(?:total (?:group )?equity|summe (?:des )?(?:konzern)?eigenkapitals?|eigenkapital,? insgesamt|gesamtes eigenkapital|eigenkapital,? gesamt|"
                          r"eigenkapital einschließlich anteilen? ohne beherrschenden einfluss)$", re.I)


# Banks print no revenue line in the income statement; "Total net revenues" stands in the report's own tables. It is taken
# only when it equals net interest income plus total noninterest income as printed in the income statement.
BANK_PARTS = (r"^(?:net interest income|zinsüberschuss)$", r"^(?:total noninterest income|zinsunabhängige erträge insgesamt)$")
BANK_TOTAL = re.compile(r"^(?:\W*)(?:total net revenues|(?:summe )?erträge insgesamt|konsolidierte nettoerträge insgesamt|total revenues)\d?\W", re.I)


def bank_revenue(pages, years: list[int], md: str) -> dict[int, tuple[float, int | None]]:
    """{year: (revenue in printed units, page)} of a bank (see BANK_PARTS); {} when the parts or the total are not printed. Pure."""
    parts = []
    for rx in BANK_PARTS:
        row = next((r for p in pages for r in p.rows if re.search(rx, re.sub(r"\s+\d{1,2}$", "", r.label.strip().lower()))), None)
        if row is None:
            return {}
        parts.append(row.values)
    out: dict[int, tuple[float, int | None]] = {}
    from app.verify_figures import NUM, pages_of, readings
    lines = [(no, x) for no, t in pages_of(md) for x in t.splitlines() if BANK_TOTAL.match(x.strip().strip("|"))]
    for i, y in enumerate(years):
        a, b = (v[i] if i < len(v) else None for v in parts)
        if a is None or b is None:
            continue
        for no, x in lines:
            hit = next((v for n in NUM.findall(x) for v, dec in readings(n) if dec == 0 and abs(v - (a + b)) <= 1.5), None)
            if hit is not None:
                out[y] = (hit, no)
                break
    return out


def side_heading_total(label: str, values: list) -> str | None:
    """The total a side heading prints beside it: "aktiva" is total assets, "passiva" total equity and liabilities. Pure."""
    if label not in ("aktiva", "passiva") or not values or any(v is None or abs(v) < 1 or 1990 <= v <= 2049 for v in values):
        return None
    return "total_assets" if label == "aktiva" else "total_equity_and_liabilities"


def near(part: list, total: list) -> bool:
    """Every amount of part is between a fifth and five times the total's. Pure."""
    pairs = [(a, b) for a, b in zip(part, total) if a is not None and b is not None]
    return bool(pairs) and all(a * b > 0 and 0.2 <= a / b <= 5 for a, b in pairs)


def total_equity_row(pages):
    """The row printed as the total of equity, None if no row is named so (then the only equity line counts)."""
    for p in pages:
        for row in p.rows:
            if not row.unlabelled and any(v is not None for v in row.values) and TOTAL_EQUITY.match(match_label(row.label).strip()):
                return row
    return None


def page_title(pdf: pdfplumber.PDF, page_no: int, statement: str) -> str:
    lines = [l.strip() for l in (pdf.pages[page_no - 1].extract_text() or "").splitlines()[:8] if l.strip()]
    for l in lines:
        if re.search(r"statements? of|balance sheet|income statement|bilanz|rechnung|cash flows", l, re.I) and len(l) < 120:
            return l
    return STATEMENT_TITLES[statement]


def unseen_conflicts(conn, company_id, comparatives: list[tuple]) -> set[int]:
    """Years in which a comparative key figure of the home report differs from the SEC filing's."""
    sec, _ = basis.sec_values(conn, company_id)
    return {y for code, y, _pe, value, _p, _c, _s in comparatives
            if code in basis.KEY and code in sec.get(y, {}) and not basis.agrees(value, sec[y][code][0], 1e6)}


def store_filing(conn, filing: dict, cfg: dict, codes: set[str]) -> dict:
    # closed after each report: an open pdfplumber document keeps every parsed page cached, and the German pipeline
    # reads hundreds of reports in one process (3 GB RSS after 3 h, 2026-12-02)
    raw = pdfplumber.open(OBJECTS / filing["storage_key"])
    try:
        return _store_filing(conn, filing, cfg, codes, raw)
    finally:
        raw.close()


YEARS_BACK, YEARS_AHEAD = 10, 1


def plausible_years(years: list, own_fy: int | None) -> list:
    """A column year a report of fiscal year own_fy cannot carry (a maturity column '2031' or '2035' read as a year:
    Dermapharm 2024) becomes None, and its values are not stored. Pure."""
    if not own_fy:
        return list(years)
    return [y if isinstance(y, int) and own_fy - YEARS_BACK <= y <= own_fy + YEARS_AHEAD else None for y in years]


def _store_filing(conn, filing: dict, cfg: dict, codes: set[str], pdf) -> dict:
    halves = bool(cfg.get("halves"))  # page numbers count half pages of a spread layout (Hypoport)
    if halves:
        pdf = HalfPages(pdf)
    fye = cfg.get("fiscal_year_end", "12-31")
    own_fy = filing["fiscal_year"]
    conn.execute("delete from statement_roles where filing_id = %s and source = 'pdf'", (filing["id"],))
    # values written by an earlier run of this filing are superseded; the share count of app.financials_pdf.shares
    # (its own mapping version, written only where no value exists) stays instead of being read from the PDF again
    conn.execute("""update financial_values set known_to = now() where source_filing_id = %s and method = 'pdf_table'
                    and mapping_version not like 'pdf-shares-%%' and known_to is null""", (filing["id"],))
    stats = {"lines": 0, "values": 0, "mapped": set(), "unmapped_codes": set(), "years": set(), "keys": set()}
    bs_vals: dict[tuple[str, int], tuple[float, int]] = {}
    home_issuer = basis.applies(conn, filing["company_id"])
    revenue_missing = None  # (pages, years) of an income statement without a revenue line
    comparatives: list[tuple] = []  # values beside a current SEC value: prior years, or equal to it
    report_scale: int | None = None  # unit stated on an earlier statement page of this report
    for sort, statement in enumerate(["IS", "CI", "BS", "CF"]):
        if statement not in cfg:
            continue
        if bad := next((w for n in cfg[statement] if (w := wrong_page(page_text(pdf, n)))), None):
            stats.setdefault("skipped", []).append(f"{statement}: {bad}")
            continue
        mode = cfg.get(f"parser_{statement}", cfg.get("parser", "auto"))
        pages: list[ParsedPage] = [parse_page(pdf, n, mode=mode) for n in cfg[statement]]
        if mode != "auto" and not any(p.years for p in pages):
            # a map-wide parser choice (e.g. "columns" for a side-by-side balance sheet) must not cost the
            # other statements their values: fall back to automatic selection for this statement
            pages = [parse_page(pdf, n, mode="auto") for n in cfg[statement]]
        for p in pages:
            p.page = real_page(p.page, halves)  # values cite the PDF page
        # pages without their own unit line (e.g. the equity half of a two-page balance sheet) inherit the
        # report's stated unit instead of the millions default (United Internet, IONOS)
        explicit = [any(rx.search(page_text(pdf, n)[:1500]) for rx, _ in SCALE_WORDS) for n in cfg[statement]]
        if any(explicit):
            report_scale = pages[explicit.index(True)].scale
        if report_scale is not None:
            for p, e in zip(pages, explicit, strict=True):
                if not e:
                    p.scale = report_scale
        years = next((p.years for p in pages if p.years), [])
        if not years:
            continue
        role = conn.execute(
            """insert into statement_roles (filing_id, role_uri, statement, title, sort_order, source, source_pages, scale)
               values (%s,%s,%s,%s,%s,'pdf',%s,%s) returning id""",
            (filing["id"], f"pdf:{statement}", statement, page_title(pdf, cfg[statement][0], statement), sort,
             sorted({real_page(n, halves) for n in cfg[statement]}), pages[0].scale),
        ).fetchone()["id"]
        order, seen_codes, parts, first_values = 0, set(), {}, {}
        side_rows: list[list] = []  # balance-sheet rows printed after the assets total (implied_equity_total)
        blocks = Blocks()
        last_bs_row = next((r for p in reversed(pages) for r in reversed(p.rows) if any(v is not None for v in r.values)), None)
        total_eq = total_equity_row(pages) if statement == "BS" else None
        flat = [r for p in pages for r in p.rows]
        for i in more.note_column_rows([list(r.values) for r in flat]):
            flat[i].values = [None] * len(flat[i].values)      # wrong is worse than missing
        extra = second_reading(statement, pages, years)
        for p in pages:
            pyears = plausible_years(p.years or years, own_fy)
            for row in p.rows:
                order += 1
                m = match(statement if statement != "CI" else "IS_NONE", match_label(row.label), row.section)
                if statement == "BS":
                    lab = row.label.strip().lower()
                    lab = part_label(lab)
                    # unlabelled, capitalised side headings ("ASSETS") or a label bled from the line above
                    # ("Current assets" printed again beside the total): the sum test decides
                    inferred = None
                    # the side's total printed on its heading ("Aktiva 5.400.377 4.540.026", flatexDEGIRO); never a date
                    if not row.unlabelled and (side := side_heading_total(lab, list(row.values))) and side not in seen_codes:
                        inferred = side
                    # an unlabelled row under a section heading may be a side total (PNE 2025); the sum test decides
                    if inferred is None and (not lab or lab in BS_SIDE_LABELS or row.unlabelled or any(re.search(rx, lab) for rx in BS_PARTS.values())):
                        inferred = infer_side_total(parts, list(row.values), seen_codes) or \
                            implied_equity_total(parts, list(row.values), side_rows, seen_codes)
                    if "total_assets" in seen_codes:
                        side_rows.append(list(row.values))
                    if not inferred and lab in ("total", "summe", "gesamt", "bilanzsumme"):
                        inferred = side_total(p.head_text)
                    if inferred in seen_codes or not inferred and lab in BS_SIDE_LABELS:
                        inferred = second_side_total(seen_codes)
                    if not inferred:
                        inferred = closing_total(row, row is last_bs_row, parts, first_values, seen_codes)
                    if not inferred and row.unlabelled and blocks.side_total(list(row.values)):
                        inferred = "total_assets" if "total_assets" not in seen_codes else second_side_total(seen_codes)
                    elif not inferred:
                        blocks.add(list(row.values))
                    if inferred:
                        m = (inferred, False, 0.9)
                    else:
                        for part, rx in BS_PARTS.items():
                            if re.search(rx, lab):
                                parts[part] = list(row.values)
                        if not row.unlabelled and (hfs := held_for_sale_part(parts, lab)):
                            parts[hfs] = list(row.values)
                if m and total_eq is not None and row is not total_eq:
                    if m[0] == "total_equity" and list(row.values) != list(total_eq.values):
                        # "Shareholders' equity" above a printed "Total equity"; a heading whose note numbers were read as
                        # amounts ("Eigenkapital 3, 19", Siemens 2022) is neither
                        m = ("equity_parent", m[1], 0.9) if near(row.values, total_eq.values) else None
                elif m is None and total_eq is not None and row is total_eq:
                    m = ("total_equity", False, 0.95)
                row_values = list(row.values)
                if m is None and id(row) in extra:
                    m = (extra[id(row)][0], False, 0.75)
                    row_values = extra[id(row)][1]
                code = None
                if m and m[0] not in seen_codes:
                    code = m[0]
                if code == "operating_income" and income_total(row.label, list(row.values), first_values.get("revenue")):
                    code = None  # the total of revenue and other income, not the operating result (Nemetschek)
                if code and code not in first_values:
                    first_values[code] = list(row.values)
                per_share = bool(m and m[1])
                vals = {}
                for y, v in zip(pyears, row.values):
                    if v is None or y is None:
                        continue
                    vals[f"{y}-FY"] = v if per_share else v * p.scale
                conn.execute(
                    """insert into statement_lines (role_id, line_order, taxonomy, concept, label, depth, is_total,
                                                    line_item_code, source_page, "values", section)
                       values (%s,%s,'pdf',%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (role, order, slug(row.label), row.label or "(subtotal)", 1 if row.section else 0, row.is_total,
                     code if code in codes else None, p.page, Jsonb(vals), row.section or None),
                )
                stats["lines"] += 1
                if not code:
                    continue
                seen_codes.add(code)
                if statement == "BS":  # QC uses every matched balance-sheet total, mapped to the template or not
                    for y, v in zip(pyears, row.values):
                        if v is not None and y is not None:
                            bs_vals[(code, y)] = (v * p.scale, p.page)
                if code not in codes:
                    stats["unmapped_codes"].add(code)
                    continue
                stats["mapped"].add(code)
                for y, v in zip(pyears, row_values):
                    if v is None or y is None:
                        continue
                    value = v if per_share else v * p.scale
                    if code in ABS_CODES:
                        value = abs(value)
                    period_end = f"{y}-{fye}"
                    stats["keys"].add(f"{code}|{y}")  # printed here, stored here or by another source (state.gaps)
                    existing = conn.execute(
                        f"""select v.id, v.method, v.source_filing_id, v.value::float8 as value, v.currency,
                                  {basis.IS_SEC.format(a="v")} as sec
                           from financial_values v
                           where company_id = %s and line_item_code = %s and fiscal_year = %s and fiscal_period = 'FY'
                             and consolidation = 'consolidated' and known_to is null""",
                        (filing["company_id"], code, y),
                    ).fetchone()
                    if existing:
                        if existing["sec"] and existing["method"] != "pdf_table" and home_issuer:
                            # the home report beats the SEC filing (app.basis); where both agree the tagged value stays.
                            # A comparative may be restated, so it only replaces a value of a year whose bases differ
                            # (decided after the report's own year is written, below)
                            same = existing["currency"] == "EUR" and abs(existing["value"] - value) <= (0.005 if per_share else max(p.scale, 1))
                            if same or y != own_fy:
                                comparatives.append((code, y, period_end, value, p.page, m[2], same))
                                continue
                        elif existing["method"] != "pdf_table" or y != own_fy:
                            continue  # keep XBRL values and values from the year's own report
                        conn.execute("update financial_values set known_to = now() where id = %s", (existing["id"],))
                    conn.execute(
                        """insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_end, value,
                                                         currency, accounting_standard, consolidation, source_filing_id, source_page,
                                                         method, mapping_version, confidence, is_restated)
                           values (%s,%s,%s,'FY',%s,%s,'EUR','ifrs','consolidated',%s,%s,'pdf_table',%s,%s,false)""",
                        (filing["company_id"], code, y, period_end, value, filing["id"], p.page, MAPPING_VERSION, m[2]),
                    )
                    stats["values"] += 1
                    stats["years"].add(y)
        if statement == "IS" and "revenue" not in seen_codes:
            revenue_missing = (pages, years)
    if revenue_missing:  # a bank
        t = conn.execute("select storage_key from filing_texts where filing_id = %s and is_current", (filing["id"],)).fetchone()
        try:
            md = read_text(t["storage_key"]) if t else ""
        except OSError:
            md = ""
        pages, years = revenue_missing
        for y, (v, page) in (bank_revenue(pages, years, md) if md else {}).items():
            stats["keys"].add(f"revenue|{y}")
            cur = conn.execute("""select id, source_filing_id from financial_values where company_id = %s and line_item_code = 'revenue' and fiscal_year = %s
                                  and fiscal_period = 'FY' and consolidation = 'consolidated' and known_to is null""", (filing["company_id"], y)).fetchone()
            sec = cur and conn.execute("select 1 from sec_filing_meta where filing_id = %s", (cur["source_filing_id"],)).fetchone()
            if cur and not (sec and home_issuer) and y != own_fy:
                continue
            if cur:
                conn.execute("update financial_values set known_to = now() where id = %s", (cur["id"],))
            conn.execute(
                """insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_end, value, currency,
                                                 accounting_standard, consolidation, source_filing_id, source_page, method, mapping_version,
                                                 confidence, is_restated)
                   values (%s,'revenue',%s,'FY',%s,%s,'EUR','ifrs','consolidated',%s,%s,'pdf_table',%s,0.9,false)""",
                (filing["company_id"], y, f"{y}-{fye}", v * pages[0].scale, filing["id"], page, MAPPING_VERSION))
            stats["values"] += 1
            stats["years"].add(y)
            stats["mapped"].add("revenue")
    if comparatives:
        d = basis.decision(conn, filing["company_id"])
        home, _, _ = basis.home_values(conn, filing["company_id"])
        owned = {y for y, codes in home.items() if any(c in codes for c in basis.ANCHORS)} | {
            y for code, y, *_ in comparatives if code in basis.ANCHORS}  # years with a statement in the home report
        mixed = (d["conflict"] | d["barred"] | unseen_conflicts(conn, filing["company_id"], comparatives)) & owned
        for code, y, period_end, value, page, conf, _same in comparatives:
            if d["differ"] and y in mixed:
                conn.execute(
                    """update financial_values set known_to = now() where company_id = %s and line_item_code = %s and fiscal_year = %s
                       and fiscal_period = 'FY' and consolidation = 'consolidated' and known_to is null""", (filing["company_id"], code, y))
                conn.execute(
                    """insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_end, value,
                                                     currency, accounting_standard, consolidation, source_filing_id, source_page,
                                                     method, mapping_version, confidence, is_restated)
                       values (%s,%s,%s,'FY',%s,%s,'EUR','ifrs','consolidated',%s,%s,'pdf_table',%s,%s,false)""",
                    (filing["company_id"], code, y, period_end, value, filing["id"], page, MAPPING_VERSION, conf))
                stats["values"] += 1
                stats["years"].add(y)
    if home_issuer:
        basis.apply(conn, filing["company_id"])
    # QC: balance check per year
    stats["balance"] = {}
    for (code, y), (ta, page) in list(bs_vals.items()):
        if code != "total_assets":
            continue
        tel = bs_vals.get(("total_equity_and_liabilities", y))
        if not tel:
            liab, eq = bs_vals.get(("total_liabilities", y)), bs_vals.get(("total_equity", y))
            tel = (liab[0] + eq[0], liab[1]) if liab and eq else None
        if not tel:
            stats["balance"][y] = "not checked"
            continue
        ok = abs(ta - tel[0]) <= 0.005 * abs(ta)
        stats["balance"][y] = "ok" if ok else f"mismatch {ta:,.0f} vs {tel[0]:,.0f}"
        if ok:
            conn.execute(
                """update financial_values set confidence = greatest(coalesce(confidence, 0), 0.95)
                   where source_filing_id = %s and method = 'pdf_table' and known_to is null and fiscal_year = %s
                     and line_item_code in (select code from line_item_definitions where statement = 'BS')""",
                (filing["id"], y),
            )
    # flags through app.qc: the hourly sweep (app.facts) derives the same flag the same way and keeps the others
    qc.run(conn, "f.source_filing_id = %(fid)s and f.method = 'pdf_table'", {"fid": filing["id"]}, flags=("bs_not_balanced",))
    conn.execute("update filings set status_detail = %s where id = %s",
                 (f"statements parsed from PDF pages {sorted({real_page(n, halves) for k in ('IS', 'BS', 'CF') for n in cfg.get(k, [])})}", filing["id"]))
    return stats


def second_reading(statement: str, pages: list, years: list) -> dict[int, tuple[str, list]]:
    """id(row) -> (code, values) for rows the label rules leave without a code (app.financials_pdf.more). Several rows of one borrowing
    code are added up on the first of them."""
    rows, objs = [], []
    for p in pages:
        ys = p.years or years
        k = ys.index(max(ys)) if ys else 0
        for r in p.rows:
            m = match(statement if statement != "CI" else "IS_NONE", match_label(r.label), r.section)
            vals = list(r.values)
            rows.append({"label": "" if r.unlabelled else r.label, "section": r.section or "", "code": m[0] if m else None, "values": [vals[k]] if len(vals) > k else []})
            objs.append(r)
    out: dict[int, tuple[str, list]] = {}
    first: dict[str, int] = {}
    for i, code in sorted(more.classify(statement, rows, {r["code"] for r in rows if r["code"]}).items()):
        vals = list(objs[i].values)
        if code in first:
            a = out[first[code]][1]
            out[first[code]] = (code, [None if x is None and y is None else (x or 0.0) + (y or 0.0) for x, y in zip(a, vals)])
        else:
            first[code] = id(objs[i])
            out[id(objs[i])] = (code, vals)
    return out


def prefer_xbrl(conn) -> int:
    """Where an ESEF/XBRL value exists for the same company, item and period, the PDF table value is retired
: tagged facts beat text positions. Idempotent; called before and after PDF runs."""
    n = conn.execute(
        """update financial_values p set known_to = now()
           where p.method = 'pdf_table' and p.known_to is null and exists (
             select 1 from financial_values x where x.company_id = p.company_id and x.line_item_code = p.line_item_code
               and x.fiscal_year = p.fiscal_year and x.fiscal_period = p.fiscal_period and x.known_to is null
               and x.method like 'xbrl%%'
               -- a SEC filing does not beat the home report of a European issuer (app.basis)
               and not (exists (select 1 from sec_filing_meta sm where sm.filing_id = x.source_filing_id)
                        and exists (select 1 from companies c where c.id = p.company_id and c.country_code = any(%s))))
           returning p.id""", (basis.HOME_COUNTRIES,)).fetchall()
    return len(n)


PARSER_VERSION = state.code_version(Path(__file__), Path(__file__).with_name("parse.py"), Path(__file__).with_name("mapping.py"),
                                    Path(__file__).with_name("more.py"))


# only line items a PDF can map to: the ESEF step adds automatic x_ codes all the time, and each of them used to make
# every PDF count as changed (hundreds of reports read again, one more superseded version of each value)
MAPPED_CODES = {code for _st, code, _rx, _ps in RULES} | more.CODES


def fingerprint(filing: dict, cfg: dict, codes: set[str]) -> str:
    """Everything a filing's values depend on besides other filings' values (see state.gaps for those). The document by
    content: a filing stored twice under two names (same PDF) has one fingerprint."""
    return state.fingerprint(pdf=filing["sha256"], page_map=cfg, parser=PARSER_VERSION,
                             mapping=MAPPING_VERSION, codes=sorted(codes & MAPPED_CODES), fiscal_year=filing["fiscal_year"],
                             company=str(filing["company_id"]))


def main() -> None:
    force = "--force" in sys.argv
    slug = sys.argv[sys.argv.index("--company") + 1] if "--company" in sys.argv else None
    with connect() as conn:
        if (n := prefer_xbrl(conn)):
            print(f"  retired {n} PDF values that have an XBRL value for the same item and period")
        codes = {r["code"] for r in conn.execute("select code from line_item_definitions").fetchall()}
        # Only annual reports give fiscal-year values. A PDF later reclassified (half-year report, ESG deck,
        # presentation) loses the values it produced as 'FY'.
        retired = conn.execute(
            """update financial_values fv set known_to = now()
               from filings f join filing_types t on t.id = f.filing_type_id
               where fv.source_filing_id = f.id and fv.method = 'pdf_table' and fv.known_to is null and t.code <> 'AR'
               returning fv.source_filing_id""").fetchall()
        if retired:
            print(f"  retired {len(retired)} PDF values from {len({r['source_filing_id'] for r in retired})} non-annual filings")
        conn.commit()
        filings = conn.execute(
            """select f.id, f.company_id, f.fiscal_year, f.period_end::text, d.storage_key, d.sha256, c.name
               from filings f join filing_documents d on d.filing_id = f.id and d.role = 'main'
               join filing_types t on t.id = f.filing_type_id
               join companies c on c.id = f.company_id where d.mime_type = 'application/pdf' and t.code = 'AR'
                 and (%s::text is null or c.slug = %s)""", (slug, slug)).fetchall()
        known = state.load(conn, EXTRACTOR)
        gaps = state.gaps(conn, EXTRACTOR)
        conn.commit()
        report, unchanged, done = [], 0, set()
        for f in filings:
            if f["id"] in done:
                continue  # the same filing stored twice (two names, one PDF): read once
            done.add(f["id"])
            key = Path(f["storage_key"]).name[:12]
            cfg = PAGES.get(key)
            if cfg and cfg.get("pending"):
                continue  # found just now: read and checked in one transaction by app.pipeline_de.reject_failed
            if cfg and cfg.get("rejected"):
                print(f"  {f['name']}: page map rejected earlier ({cfg['rejected']}), skipped")
                continue
            if not cfg:
                print(f"  {f['name']}: no page map for {key}, run locate.py first")
                continue
            fp = fingerprint(f, cfg, codes)
            if not force and known.get(str(f["id"])) == fp and str(f["id"]) not in gaps:
                unchanged += 1
                continue
            s = store_filing(conn, f, cfg, codes)
            state.save(conn, f["id"], EXTRACTOR, fp, sorted(s["keys"]))
            conn.commit()
            report.append((f["name"], s))
            print(f"  {f['name']}: {s['lines']} lines, {s['values']} values, mapped {len(s['mapped'])} items "
                  f"(waiting for template: {sorted(s['unmapped_codes'])}), years {sorted(s['years'])}, balance {s['balance']}")
        print(f"  {len(report)} PDFs read, {unchanged} unchanged since their last reading (skipped)")
        if report:  # after every report is read, so that a value is compared with the new values of other years
            for r in plausible.apply(conn, filings[0]["company_id"] if slug else None):
                print(f"  withheld: {r['slug']} {r['fy']} {r['code']} {r['value']:,.0f} ({r['why']}; the report does not confirm it)")
            conn.commit()
        if "--ixbrl" in sys.argv:
            from app.financials_pdf.ixbrl import run as run_ixbrl
            run_ixbrl(conn)
            conn.commit()


if __name__ == "__main__":
    main()
