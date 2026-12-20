"""Suggest the consolidated statement pages of a PDF annual report (for pages.json).

    .venv/bin/python -m app.financials_pdf.locate data/objects/raw/ir/<lei>/<file>.pdf

Heuristic: a statement page names the statement in its first lines, says "consolidated"/"Konzern"
(or "Group"), is not a notes or parent-company (HGB) page, and is dense with numbers. The output is a
suggestion to check by hand before adding it to pages.json.
"""
from __future__ import annotations

import json
import re
import sys

import pdfplumber

from app.financials_pdf.parse import clean_text

TITLES = {
    "IS": r"(consolidated )?(income statements?|statements? of (income|profit or loss))|gewinn- und verlustrechnung",
    "CI": r"statements? of comprehensive income|gesamtergebnisrechnung",
    "BS": r"balance sheets?|statements? of financial position|\bbilanz\b",
    "CF": r"statements? of cash flows?|cash flow statement|kapitalflussrechnung",
}
GROUP = r"consolidated|group|konzern|gruppe"
EXCLUDE = r"notes to|anhang|condensed|hgb|annual financial statements of|einzelabschluss|segment"


def locate(path: str) -> dict[str, list[int]]:
    found: dict[str, list[tuple[int, int]]] = {k: [] for k in TITLES}
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            head = " ".join(text.splitlines()[:8]).lower()
            if re.search(EXCLUDE, head) or not re.search(GROUP, head):
                continue
            nums = len(re.findall(r"\(?-?\d{1,3}(?:[.,]\d{3})+\)?", text))
            if nums < 20:
                continue
            for st, rx in TITLES.items():
                if re.search(rx, head):
                    found[st].append((i, nums))
    # the primary statements sit together: keep the densest candidate per statement
    return {st: [max(c, key=lambda x: x[1])[0]] for st, c in found.items() if c}


if __name__ == "__main__":
    print(json.dumps(locate(sys.argv[1]), indent=2))


# ───────────────────────── v2: locate from the stored page-marked text (fast, no PDF parsing) ─────────────────────────
# (2026-11-07). Scores every page per statement: title in the page head, typical line items in the body,
# number density and a year header; excludes notes, segment, multi-year and parent-company pages; picks the
# best IS/BS/CF cluster within a few pages; adds the following page when a statement continues there.

V2_TITLES = {
    "CI": r"statements? of comprehensive income|comprehensive income statement|gesamtergebnisrechnung|"
          r"statements? of profit or loss and other comprehensive income|"
          r"aufstellung der im eigenkapital erfassten ertr(?:ä|ae)ge und aufwendungen",
    "IS": r"income statements?|statements? of income|statements? of (?:profit or loss|operations|earnings)|"
          r"profit and loss (?:statement|account)|gewinn- und verlustrechnung|gewinn-?\s*und\s*-?\s*verlust-?\s*rechnung|guv\b",  # "Gewinn-und-Verlust-Rechnung" (adidas)
    "BS": r"balance sheets?|statements? of financial position|\bbilanz\b|konzernbilanz",
    "CF": r"statements? of cash flows?|cash flows? statements?|kapitalflussrechnung|cashflow-rechnung|cash-flow-rechnung",
}
V2_BODY = {
    "IS": [r"revenue|sales|umsatz", r"cost of (?:sales|goods)|herstellungskosten|materialaufw[ae]nd", r"net (?:income|profit)|profit (?:after|for the)|"
           r"jahresüberschuss|konzernergebnis|periodenergebnis|ergebnis nach steuern|ergebnis der periode", r"earnings per share|ergebnis je aktie",
           r"income tax|ertragsteuer|steuern vom einkommen"],
    "CI": [r"other comprehensive income|sonstiges ergebnis", r"comprehensive income|gesamtergebnis"],
    "BS": [r"total assets|bilanzsumme|summe (?:der )?aktiva|summe vermögenswerte", r"equity|eigenkapital", r"liabilities|schulden|verbindlichkeiten",
           r"property,? plant|sachanlagen", r"inventories|vorräte", r"cash and cash equivalents|zahlungsmittel|flüssige mittel"],
    "CF": [r"operating activities|betrieblicher tätigkeit|laufender geschäftstätigkeit|operativen geschäftstätigkeit",
           r"investing activities|investitionstätigkeit", r"financing activities|finanzierungstätigkeit",
           r"cash and cash equivalents at|zahlungsmittel.{0,40}(?:ende|31\.)|finanzmittelfonds"],
}
V2_EXCLUDE = (r"notes to|anhang|segment|condensed|verkürzt|five-year|ten-year|multi-year|mehrjahres|quarterly|quartals|"
              r"parent company|einzelabschluss|\bhgb\b|key figures|kennzahlen im überblick|at a glance|im überblick|"
              r"changes in equity|eigenkapitalveränderung|eigenkapitalentwicklung|entwicklung des (?:konzern)?eigenkapitals|statement of the executive board|responsibility statement|"
              r"table of contents|inhaltsverzeichnis|contents\b|auditor|bestätigungsvermerk|prüfungsvermerk")
V2_CONT = {
    "BS": r"equity and liabilities|liabilities and (?:shareholders'? )?equity|passiva|summe eigenkapital und|eigenkapital und schulden",
    "CF": r"cash and cash equivalents at (?:the )?end|zahlungsmittel.{0,60}(?:am ende|zum ende|31\.)|finanzmittelfonds am ende|end of (?:the )?(?:period|year)",
    "IS": r"earnings per share|ergebnis je aktie",
}
_NUMTOK = re.compile(r"(?<![\w.])\(?[-–−]?\d{1,3}(?:[.,]\d{3})*(?:[.,]\d+)?\)?(?![\w])")
_YEAR = re.compile(r"\b(20[0-4]\d)\b")


def split_pages(md: str) -> dict[int, str]:
    parts = re.split(r"<!-- page (\d+) -->", md)
    return {int(parts[i]): parts[i + 1] for i in range(1, len(parts) - 1, 2)}


def _head(text: str, n: int = 10) -> str:
    return " ".join(line.strip() for line in text.strip().splitlines()[:n] if line.strip()).lower()


LOCATOR_VERSION = "v2.13"  # (v2.12 also: comprehensive-income pages that start from revenue join the income-statement candidates)  # v2.4: PDF fallback, variant retries; v2.5: contents pages, German CI title; v2.6: note column header;
# v2.7: the PDF text layer's pages tried before a rejection, curated rejections retried, held-for-sale totals, '000 EUR;
# v2.8: one sum-test total per balance-sheet side, lettered note references; v2.9: a page titled as another
# statement scores 0, excerpts in the notes are no titles, plain-euro units, opening-balance and "∆ in %" columns;
# v2.10: a bare side total repeated under equity and liabilities, "Summe der Aktiva/Passiva", "Group equity";
# v2.11: spreads read as half pages, note column headed by the unit, period after the title, sentences and notes
# headings are no titles, IFRS single-entity statements, one statement of comprehensive income as income statement;
# v2.12: statements of changes in equity titled "Eigenkapitalentwicklung" are no balance sheets (Deutsche Börse)
_TITLE_PREFIX = r"(?:[\w&.,\-–—:| ]{0,50}?\b)?(?:(?:the )?(?:consolidated|group|konzern)[- ]?)?"


_PERIOD_TAIL = re.compile(r"\s+(?:für die zeit|für das (?:geschäfts)?jahr|for the (?:fiscal |financial )?(?:year|period)|vom \d|from \d|"
                          r"zum \d|as (?:at|of) \d).*$")


_HEADING_LEAD = re.compile(r"\b(?:erläuterungen|angaben|anmerkungen|notes?|informationen)\s+(?:zur|zum|zu|to(?: the)?|on(?: the)?)$")


def title_line(text: str, statement: str) -> bool:
    """The statement title opens a short line of its own in the page head (not a sentence, not a navigation bar)."""
    lines = [x.strip() for x in text.strip().splitlines()[:20]]
    # titles broken over two lines ("Consolidated Income" / "Statement") are tried joined as well
    cands = [(lines[i - 1] if i else "", x) for i, x in enumerate(lines)]
    cands += [(lines[i - 1] if i else "", f"{a} {b}") for i, (a, b) in enumerate(zip(lines, lines[1:]))]
    for prev, line in cands:
        # the rest of a notes heading ("Erläuterungen zur" / "Konzern-Gesamtergebnisrechnung" / "und Konzernbilanz", DBAG)
        if _HEADING_LEAD.search(prev.lower()) or re.match(r"(?:und|and|sowie)\s", line.strip().lower()):
            continue
        # a period or date after the title ("... für die Zeit vom 1. Januar bis 31. Dezember 2025") is not counted
        low = _PERIOD_TAIL.sub("", line.strip().lower())
        # the column header printed on the title line ("Konzernbilanz (IFRS) Anhang Teil VI 31.12.2025 31.12.2024")
        low = re.sub(r"\s+(?:anhang|notes?|erläuterungs?\S*|ziffer)\b.*\b20[0-4]\d\b.*$", "", low)
        if len(_NUMTOK.findall(low)) >= 2:
            continue  # a table row with values ("Earnings per IFRS income statement 587,612 242,131", Grand City)
        if not low or len(low) > 90 or re.search(r"condensed|verkürzt|notes to|anhang|erläuterungen|disclosures|angaben zu|excerpt|auszug", low):
            continue
        m = re.match("(" + _TITLE_PREFIX + ")(?:" + V2_TITLES[statement] + ")", low)
        if m and low.count("|") < 2 and not _sentence_prefix(line.strip()[: len(m.group(1))]):
            return True
    return False


def _sentence_prefix(prefix: str) -> bool:
    """Words before the title that read as a sentence ("aus dem sonstigen Ergebnis in die Gewinn- und
    Verlustrechnung umgegliedert", PNE 2025 notes): two or more lower-case words other than articles and "of"."""
    words = re.findall(r"\b[a-zäöü][a-zäöüß]+\b", prefix)
    return sum(1 for w in words if w not in ("the", "of", "and", "und", "der", "des", "for")) >= 2


def is_contents_page(text: str) -> bool:
    """A page that names three or more statements in its head is a table of contents or a navigation page
    (E.ON 2025, page 152: "Gewinn- und Verlustrechnung 153 | Aufstellung ... 154 | Bilanz 155 ...")."""
    return sum(title_line(text, st) for st in ("IS", "CI", "BS", "CF")) >= 3


# "Anhang"/"Notes" as the header of the note-reference column ("in Mio € Anhang 2025 2024", E.ON) is not a notes page
# or the unit ("Aktiva Anhang in TEUR in TEUR", Hypoport 2025)
_NOTE_COLUMN = re.compile(r"\b(?:anhang|notes?|erläuterungen?|ziffer)(?:\s+(?:nr|no)\.?)?\s+(?=(?:20[0-4]\d|\d{1,2}\.\s?\d{1,2}\.\s?(?:20)?[0-4]\d)\b|"
                          r"(?:in\s+)?(?:teur|tsd\.?|t€|k€|keur|mio\.?|millionen|€|eur)(?!\w))")


# Words of a single-entity (HGB) statement that IFRS consolidated statements do not print.
HGB_WORDS = (r"vermögensgegenstände", r"rechnungsabgrenzungsposten", r"sonderposten", r"gewinnvortrag", r"bilanzgewinn",
             r"gewinnabführungsvertr", r"aufwendungen aus verlustübernahme", r"kurzfassung\)", r"sonstige steuern",
             r"equity shares and other variable-yield", r"trust assets|treuhandvermögen", r"distributable profit",
             r"unappropriated profit", r"net retained profit", r"(?:profit|loss)(?:es|s)? (?:brought|carried) forward",
             r"receivables from (?:subsidiaries|affiliated)", r"(?:liabilities|payables) to (?:subsidiaries|affiliated)",
             r"registered profit-sharing", r"ergebnis der gewöhnlichen geschäftstätigkeit", r"bestandsveränderungen/aktivierte",
             r"(?:forderungen|verbindlichkeiten) gegen(?:über)? verbundene", r"anteile an verbundenen unternehmen", r"ausleihungen an verbundene", r"transfer to (?:revenue|other|capital|retained)", r"profit transfer agreement", r"other taxes")
# "BMW AG Income Statement", "LPKF SE income statement", "Gewinn- und Verlustrechnung der LPKF SE"
_LEGAL = r"(?:AG(?: & Co\. KGaA)?|SE(?: & Co\. KGaA)?|KGaA|N\.V\.|S\.A\.)"
_PARENT_TITLE = re.compile(
    rf"^[\w&.\- ]{{1,40}}\b{_LEGAL}\s+(?:income statement|balance sheet|statement of (?:income|financial position))(?:\s+(?:at|as|for|\(hgb).*)?$|"
    rf"^(?:gewinn-? ?und verlustrechnung|bilanz|income statement|balance sheet) (?:der|of(?: the)?) [\w&.\- ]{{1,40}}\b{_LEGAL}(?: \((?:hgb|kurzfassung)[^)]*\))?$", re.I)
_GROUP_WORD = re.compile(r"konzern|consolidated|\bgroup\b|gruppe", re.I)
RECONCILIATION = re.compile(r"überleitung(?:srechnung)? (?:der|des|von|vom) |reconciliation of (?:the )?(?:consolidated|group|ifrs)", re.I)


def wrong_page(text: str) -> str | None:
    """Why a page is not a consolidated statement, None if it may be one: the parent company's own statement (BMW AG in the
    management report of the BMW Group, CANCOM 2025, Südzucker 2023) or a reconciliation to adjusted figures (Aurubis). Pure."""
    low = text.lower()
    if RECONCILIATION.search(low[:700]) and re.search(r"operativ|adjust|bereinig", low[:900]):
        return "reconciliation table"
    if any(_PARENT_TITLE.match(x.strip()) and not _GROUP_WORD.search(x) for x in text.splitlines()):
        return "parent-company statement"
    title = re.search(r"konzern-?\s?(?:bilanz|gewinn|gesamt|abschluss\s*\n)|consolidated (?:balance|income|statement)|"
                      r"for (?:the )?group and segments|(?:income statement|balance sheet) (?:for|of) (?:the )?group", low[:700])
    if not title and sum(bool(re.search(w, low)) for w in HGB_WORDS) >= 3:
        return "parent-company statement (HGB)"
    return None


# Rows a primary statement prints, each at the start of a line with two numbers. A page with most of them is the statement
# also where its title is no text of the page (Aurubis, SAF-HOLLAND 2024: titles set as graphics or in the margin).
_ROWS = {
    "IS": (r"(?:net )?(?:revenues?|sales)\b|umsatzerlöse", r"cost of|umsatzkosten|herstellungskosten|materialauf|personalauf|personnel",
           r"gross|rohe|brutto|distribution|selling|vertriebs|abschreibung|depreciation", r"(?:operating|betriebs|betriebliches).{0,20}|ebit\b|.{0,30}\(ebit\)",
           r"(?:income )?tax|(?:ertrag)?steuern|income taxes", r"(?:konzern|perioden|jahres)?(?:ergebnis|überschuss)|(?:net |group )?(?:profit|income|result)\b"),
    "BS": (r"(?:total )?non-?current assets|langfristige vermögenswerte", r"(?:total )?current assets|kurzfristige vermögenswerte",
           r"property, plant|sachanlagen", r"inventories|vorräte", r"trade receivables|forderungen aus lieferungen", r"cash|zahlungsmittel",
           r"intangible|immaterielle|sonstige immaterielle"),
}
_ROW_NUM = r".*\d[\d.,]*\)?\s+[(–−-]?\s?\d"
_EPS = re.compile(r"earnings per share|ergebnis je aktie|attributable to|zurechenbar|zuzurechnen|entfallen", re.I)


def has_statement_rows(text: str, statement: str) -> bool:
    """Most rows of the primary statement, under a header of exactly two different years; never a multi-year table. Pure."""
    if statement not in _ROWS:
        return False
    low = text.lower()
    head_years = set(_YEAR.findall(" ".join(low.splitlines()[:14]))) | {
        str(int(m) + 1) for m in re.findall(r"\b(20[0-4]\d)/\d\d\b", " ".join(low.splitlines()[:14]))}
    if multi_year(text) or len(head_years) > 3:
        return False
    hits = sum(bool(re.search(rf"(?m)^(?:{rx}){_ROW_NUM}", low)) for rx in _ROWS[statement])
    return hits >= 5 and (statement == "BS" or bool(_EPS.search(low)))


def multi_year(text: str) -> bool:
    """A ten-year or five-year overview: four or more different years in one line of the head. Pure."""
    return any(len(set(re.findall(r"\b(20[0-4]\d)(?:/\d\d)?\b", x))) >= 4 for x in text.splitlines()[:14])


def without_navigation(pages: dict[int, str]) -> dict[int, str]:
    """The pages without lines printed on a quarter of them or more: menus and running heads name every statement on every
    page (SAF-HOLLAND: "Konzernbilanz" in the margin of all notes pages)."""
    if len(pages) < 20:
        return pages
    seen: dict[str, int] = {}
    for t in pages.values():
        for x in {x.strip() for x in t.splitlines()}:
            if 0 < len(x) <= 200:
                seen[x] = seen.get(x, 0) + 1
    common = {x for x, n in seen.items() if n >= max(10, 0.25 * len(pages))}
    return {n: "\n".join(x for x in t.splitlines() if x.strip() not in common) for n, t in pages.items()}


def score_page(text: str, statement: str, single_entity: bool = False) -> int:
    """single_entity: the report has IFRS statements of the company alone ("Einzelabschluss nach IFRS", HAMBORNER REIT,
    which has no subsidiaries); its pages say "Einzelabschluss" and are not the parent-company pages of a group."""
    if is_contents_page(text) or (not single_entity and wrong_page(text)) or multi_year(text):
        return 0
    rows = has_statement_rows(text, statement)
    # "Income Statement for Group and Segments" (BMW) is the group's statement, not a segment page
    head = _NOTE_COLUMN.sub("", re.sub(r"for (?:the )?group and segments|group financial statements", "", _head(text)))
    body = text.lower()
    nums = len(_NUMTOK.findall(text))
    if nums < 12:
        return 0
    title_hit = title_line(text, statement)
    # a page titled as another statement is not this one (AIXTRON, Energiekontor, ATOSS 2025: the cash flow statement
    # scored as the balance sheet on its balance-sheet words); an income statement may share its page with CI
    others = {"IS": ("BS", "CF"), "CI": ("BS", "CF"), "BS": ("IS", "CI", "CF"), "CF": ("IS", "CI", "BS")}[statement]
    if not title_hit and not rows and any(title_line(text, o) for o in others):
        return 0
    title_hit = title_hit or rows
    if statement == "IS" and title_line(text, "CI") and not re.search(r"income statement|statements? of income|gewinn-?\s*und\s*-?\s*verlust", head):
        title_hit = False  # a comprehensive-income page is CI, not IS
    if single_entity:
        head = head.replace("einzelabschluss", "")
    if re.search(V2_EXCLUDE, head) and not title_hit:
        return 0
    if re.search(r"notes to|anhang zum|segment|changes in equity|eigenkapitalveränderung|eigenkapitalentwicklung|five-year|mehrjahres|\bhgb\b|einzelabschluss", head):
        return 0
    # "Anhang" alone also heads the note-reference column ("Erläuterungsziffer Konzernanhang", Energiekontor 2025):
    # it excludes the page only when no line of the head carries this statement's title
    if not title_hit and re.search(r"anhang", head):
        return 0
    s = 0
    if title_hit:
        s += 6
        if re.search(r"consolidated|group|konzern", head):
            s += 2
    s += sum(1 for rx in V2_BODY[statement] if re.search(rx, body))
    if nums >= 30:
        s += 2
    if len(set(_YEAR.findall(" ".join(text.strip().splitlines()[:20])))) >= 2:
        s += 2
    return s


def locate_markdown(md: str) -> dict:
    """Return {'IS': [pages], 'BS': [...], 'CF': [...], 'CI': [...], 'fiscal_year_end': 'MM-DD'} or {} when not found."""
    return locate_pages(split_pages(md))


def page_text_once(page) -> str:
    """A page's text, then its parsed layout is dropped: pdfplumber keeps it for every page it has read, which cost
    2.1 GB on the first 300 pages of one report instead of 83 MB (measured 2026-12-02, same text)."""
    try:
        return page.extract_text() or ""
    finally:
        page.close()


def locate_pdf(path) -> dict:
    """Same scoring on the PDF's own text layer. The converted Markdown can lose the numbers of table pages
    (E.ON 2025: statement pages with fewer than 12 numbers after conversion, 40+ in the PDF)."""
    with pdfplumber.open(path) as pdf:
        return locate_pages({i: clean_text(page_text_once(p)) for i, p in enumerate(pdf.pages, start=1)})


def locate_halves(path) -> dict:
    """locate_pdf on half pages for a report printed as spreads (two report pages on one landscape PDF page,
    Hypoport 2025); {} for any other layout. The map then numbers half pages and says so ("halves": true)."""
    from app.financials_pdf.parse import HalfPages, is_spread_layout

    with pdfplumber.open(path) as pdf:
        sizes = [(float(p.width), float(p.height)) for p in pdf.pages]
        sample = [page_text_once(p) for p in pdf.pages[1:60:4]]  # every fourth page after the cover
        if not is_spread_layout(sizes, sample):
            return {}
        view = HalfPages(pdf)
        texts = {}
        for i in range(1, len(view.pages) + 1):
            texts[i] = clean_text(view.pages[i - 1].extract_text() or "")
            if i % 2 == 0:  # both halves of this PDF page are read
                pdf.pages[i // 2 - 1].close()
        found = locate_pages(texts)
    return {**found, "halves": True} if found else {}


SINGLE_ENTITY = re.compile(r"einzelabschluss nach ifrs|ifrs[- ]einzelabschluss|separate financial statements (?:in accordance with|under|according to) ifrs")


def locate_pages(pages: dict[int, str], single_entity: bool = False) -> dict:
    if not pages:
        return {}
    pages = without_navigation(pages)
    scores = {st: {n: score_page(t, st, single_entity) for n, t in pages.items()} for st in ("IS", "BS", "CF", "CI")}
    cand = {st: [(n, s) for n, s in sc.items() if s >= 8] for st, sc in scores.items()}
    # one statement of comprehensive income that starts from revenue (DBAG, Verbio, PNE): it is the income
    # statement as well; untitled pages that only use its words (management report text) do not outrank it
    # three income-statement items, or revenue and one more (the rest may follow on the next page, Verbio)
    def is_like(t: str) -> bool:
        hits = [bool(re.search(rx, t.lower())) for rx in V2_BODY["IS"]]
        return sum(hits) >= 3 or hits[0] and sum(hits) >= 2
    if cand["CI"] and not any(title_line(pages[n], "IS") for n, _ in cand["IS"]):
        cand["IS"] += [(n, s) for n, s in cand["CI"] if is_like(pages[n])]
    elif cand["CI"]:
        # also when another page carries an income-statement title: a condensed income statement in the management
        # report (Dermapharm 2024, page 53) must not keep the statements' own page (90, beside the balance sheet on 88)
        # out of the cluster; the cluster with the best scores near the balance sheet wins
        cand["IS"] += [(n, s) for n, s in cand["CI"] if is_like(pages[n]) and all(n != m for m, _ in cand["IS"])]
    if not cand["IS"] or not cand["BS"]:
        if not single_entity and any(SINGLE_ENTITY.search(t.lower()) for t in pages.values()):
            found = locate_pages(pages, single_entity=True)
            return {**found, "single_entity": True} if found else {}
        return {}
    best, best_total = None, -1
    for ni, si in cand["IS"]:
        for nb, sb in cand["BS"]:
            if abs(nb - ni) > 8 or nb == ni:
                continue
            cf = [(n, s) for n, s in cand["CF"] if abs(n - ni) <= 12 and n not in (ni, nb)]
            nc, sc_ = max(cf, key=lambda x: (x[1], -abs(x[0] - ni))) if cf else (None, 0)
            total = si + sb + sc_ - 0.1 * abs(nb - ni)
            if total > best_total:
                best, best_total = (ni, nb, nc), total
    if not best:
        return {}
    ni, nb, nc = best
    out: dict = {"IS": [ni], "BS": [nb]}
    if nc:
        out["CF"] = [nc]
    ci = [(n, s) for n, s in cand["CI"] if abs(n - ni) <= 4 and n not in (nb, nc)]
    if ci:
        out["CI"] = [max(ci, key=lambda x: x[1])[0]]
    # statements that continue on the next page
    for st in ("BS", "CF", "IS"):
        if st not in out:
            continue
        n = out[st][0]
        cur, nxt = pages.get(n, ""), pages.get(n + 1)
        if not nxt or n + 1 in sum((v for k, v in out.items() if k != st and isinstance(v, list)), []):
            continue
        same_title = bool(re.search(V2_TITLES[st], _head(nxt))) and not re.search(r"notes to|anhang", _head(nxt))
        continues = re.search(V2_CONT[st], nxt.lower()) and not re.search(V2_CONT[st], cur.lower())
        if same_title or continues:
            if len(_NUMTOK.findall(nxt)) >= 12:
                out[st].append(n + 1)
    # fiscal year end from the statement headers
    hdr = " ".join(_head(pages.get(p, ""), 25) for p in out["BS"])
    # numeric dates in US ("06/30/2026", KWS SAAT) or day-first ("30/06/2026") order count as well
    if re.search(r"sept(?:ember)?\.? 30|30\.? sept|30\.09\.|\b0?9/30/|\b30/0?9/", hdr):
        out["fiscal_year_end"] = "09-30"
    elif re.search(r"march 31|31\.? märz|31\.03\.|\b0?3/31/|\b31/0?3/", hdr):
        out["fiscal_year_end"] = "03-31"
    elif re.search(r"june 30|30\.? juni|30\.06\.|\b0?6/30/|\b30/0?6/", hdr):
        out["fiscal_year_end"] = "06-30"
    else:
        out["fiscal_year_end"] = "12-31"
    return out
