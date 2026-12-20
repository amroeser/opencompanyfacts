"""Parse consolidated statement pages of PDF annual reports into rows.

Text-position heuristics on top of pdfplumber's text layer (no OCR, no ML):
- the value columns are announced by the header years (e.g. "2025 2024" or "Dec. 31, 2025 Dec. 31, 2024");
- a "Note(s)" / "Erläuterungen" column sits between label and values; "Change" columns sit after them;
- numbers come in English (1,234.5) or German (1.234,5) notation, negatives as (1,234) or -1,234;
- labels that wrap onto a second line are merged when the first line clearly continues.
Nothing is guessed: a row whose values cannot be read is kept without values.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import pdfplumber

YEAR = re.compile(r"\b(19[89]\d|20[0-4]\d)\b")
DATE_RANGE = re.compile(r"\b(\d{1,2}\.\s?\d{1,2}\.\s?(?:19|20)\d\d)\s*(?:bis|to|–|-)\s*(\d{1,2}\.\s?\d{1,2}\.\s?(?:19|20)\d\d)\b")
_COLUMN_TOKEN = re.compile(r"§[^§]+§|\b\d{1,2}\.\s?\d{1,2}\.\s?(?:19|20)\d\d\b|\b(?:19[89]|20[0-4])\d\b")


# "from 1 October 2024 to 30 September 2025", "vom 1. Juli 2024 bis 30. Juni 2025": one period, named by its end
PERIOD_NAMES = re.compile(r"\b\d{1,2}\.?\s?[A-Za-zäÄ]{3,9}\.?,?\s?(?:19|20)\d\d\s*(?:bis|to|until|–|-)\s*(?:zum\s+)?(\d{1,2}\.?\s?[A-Za-zäÄ]{3,9}\.?,?\s?(?:19|20)\d\d)\b", re.I)


# a date on the first of a month: the start of a period
PERIOD_STARTS = re.compile(r"(?<![\d.])0?1(?:\.\s?\d{1,2}\.\s?|\.?\s[A-Za-zäÄ]{3,9}\.?,?\s)(?:19|20)\d\d\b")


def short_columns(header: str) -> set[int]:
    """Indexes of the columns of a header whose period is shorter than eleven months ("1.10.2024 bis 31.12.2024",
    DBAG 2025 after its change of fiscal year): such a comparative is not a fiscal year and is dropped."""
    out = set()
    marked = DATE_RANGE.sub(lambda r: "§" + r.group(1) + "|" + r.group(2) + "§", header)
    for i, tok in enumerate(_COLUMN_TOKEN.findall(marked)):
        if tok.startswith("§"):
            (d1, m1, y1), (d2, m2, y2) = [[int(x) for x in re.findall(r"\d+", part)] for part in tok.strip("§").split("|")]
            if (y2 - y1) * 12 + (m2 - m1) + (1 if d2 >= 28 else 0) < 11:
                out.add(i)
    return out


FISCAL_RANGE = re.compile(r"\b((?:19|20)\d\d)\s?/\s?((?:19|20)?\d\d)\b(?![./]\d)")


def _range_end(m: re.Match) -> str:
    """The end year of a fiscal-year range ("2025/2026" or "2025/26"); other pairs ("2025/2030") are left alone."""
    start, end = int(m.group(1)), m.group(2)
    end_year = int(end) if len(end) == 4 else 100 * (start // 100) + int(end)
    return str(end_year) if end_year == start + 1 else m.group(0)


SHORT_DATE = re.compile(r"(?<![\d.])\d{1,2}\.\s?\d{1,2}\.\s?([0-4]\d)(?![\d.,])")  # "31.12.25" (AIXTRON 2025)
# a numeric token: optional sign/parens, digits with thousands separators, optional decimals, optional closing paren
NUM = re.compile(r"^\(?[-–−+]?\d{1,3}(?:[.,  ]\d{3})*(?:[.,]\d+)?\)?$|^\(?[-–−+]?\d+(?:[.,]\d+)?\)?$")
DASH = re.compile(r"^[–—-]{1,3}$|^\+{2,3}$|^n\.?a\.?$|^–––$")
NOTE_TOKEN = re.compile(r"^\[\d+[a-z]?\]$|^\d{1,2}[a-z]?,?$|^\d{1,2}(?:,\s?\d{1,2})+$")
NOTE_AFTER = re.compile(r"^\(\d{1,2}[a-z]?\),?$")    # "(21c)", "(9)," in a note column printed after the years (TeamViewer)
# the header names the note column last: "in TEUR 2025 2024 Erläuterung" (TeamViewer 2025)
NOTES_LAST = re.compile(r"(?:19|20)\d\d\s+(?:erläuterung\w*|anhang\w*|notes?|ziffer\w*|tz\.?)\s*$", re.I)
SCALE_WORDS = [
    (re.compile(r"in\s+(?:€\s+)?millions|millions\s+of\s+(?:€|eur)|€\s*(?:in\s+)?millions?|eur\s*(?:mn|m)\b|\bmillionen\s+(?:€|euro?\b)|"
                r"\bm\s?io\.?\s*(?:€|eur)|(?:€|eur)\s*m\s?io\b|€\s*mn|in\s+million\s+(?:euros?|eur|€)", re.I), 1_000_000),  # "M io. €": kerning (SGL Carbon)
    (re.compile(r"in\s+(?:€\s+)?thousands|\b(?:in\s+)?(?:eur|€)\s+1[.,]000\b(?![.,\d])|thousands\s+of\s+(?:€|eur)|tausend\s+(?:€|euro?\b)|\bt\s?€|teur|tsd\.?\s*eur(?:o)?\b|(?:€|eur)\s*thousands?\b|in\s+thousands\s+of\s+euros|tsd\.?\s*€|\bk€|\bkeur\b|€\s?k\b|\beur\s?k\b|(?:€|eur)\s*tsd\b|\(in\s+t\s?eur\)|['’‘]000\s*(?:€|eur)\b|(?:€|eur)\s*(?:['’‘]000|000\b(?![.,]\d))|in\s+thousand\s+(?:euros?|eur|€)", re.I), 1_000),
    # "in €k" (IONOS), "in '000 EUR" / "in ‘000 EUR" (ProCredit), "in thousand euros" (Jenoptik 2025)
    (re.compile(r"in\s+(?:€\s+)?billions|€\s*bn|billions\s+of\s+(?:€|eur)", re.I), 1_000_000_000),
    # plain euros: "EUR" or "€" heading the note column ("EUR Anhang 2025 2024", ATOSS) or alone on a line
    # "in € Konzern- 2024 2023" with "anhang" on the next line (Alexanderwerk)
    # "... BIS ZUM 31. DEZEMBER 2023 in EUR" at the end of a line (SFC Energy), not "in EUR" / "million" on two lines
    (re.compile(r"(?im)\bin\s+(?:eur|€)[ \t]*$(?!\s*(?:million|mio|mn|thousand|tsd|tausend|['’‘]000|k\b))"), 1),
    (re.compile(r"(?im)(?:^|\s)(?:in\s+)?(?:eur|€)\s+(?:konzern-?\s*)?(?:anhang|angabe|notes?)\b|(?:^|\s)in\s+(?:eur|€)\s+konzern-(?=\s)|^[ \t]*(?:in\s+)?(?:eur|€)[ \t]*$"), 1),
]


class _HalfList:
    def __init__(self, pdf: pdfplumber.PDF):
        self.pdf = pdf

    def __len__(self) -> int:
        return 2 * len(self.pdf.pages)

    def __getitem__(self, i: int):
        if i < 0:
            i += len(self)
        page = self.pdf.pages[i // 2]
        x0, top, x1, bottom = (float(c) for c in page.bbox)
        mid = (x0 + x1) / 2
        return page.crop((x0, top, mid, bottom) if i % 2 == 0 else (mid, top, x1, bottom))


class HalfPages:
    """A PDF printed as spreads, two report pages side by side on one PDF page (Hypoport 2025: income statement and
    balance sheet on PDF page 35). Page v of this view is the left (odd v) or right (even v) half of PDF page
    real_page(v); page maps with "halves": true number their pages this way."""

    def __init__(self, pdf: pdfplumber.PDF):
        self.pdf = pdf
        self.pages = _HalfList(pdf)


def real_page(n: int, halves: bool) -> int:
    """The PDF page of page n of a page map (a half-page number when the map has "halves": true)."""
    return (n + 1) // 2 if halves else n


def spread_marks(text: str) -> bool:
    """Two report pages on one PDF page print two page numbers in the footer ("68 69") or the running header twice
    ("Konzernabschluss Konzernabschluss")."""
    lines = [x.strip() for x in text.strip().splitlines() if x.strip()]
    for line in lines[:3] + lines[-3:]:
        for a, b in re.findall(r"(?<![\d.,])(\d{1,3})\s+(\d{1,3})(?![\d.,])", line):
            if int(b) == int(a) + 1:
                return True
        words = line.split()
        if len(words) >= 2 and len(words) % 2 == 0 and words[: len(words) // 2] == words[len(words) // 2:]:
            return True
    return False


def is_spread_layout(sizes: list[tuple[float, float]], texts: list[str]) -> bool:
    """Most pages are at least 1.3 times as wide as high and many show the marks of two report pages side by side
    (a landscape report has the shape but one page number). Only a reason to try half pages; the gate decides."""
    wide = sum(1 for w, h in sizes if h and w / h >= 1.3)
    marked = sum(1 for t in texts if spread_marks(t))
    return bool(sizes) and wide >= 0.8 * len(sizes) and marked >= 0.3 * max(len(texts), 1)


@dataclass
class Row:
    order: int
    label: str
    values: list[float | None]  # aligned with Page.years
    raw: str
    section: str = ""
    is_total: bool = False
    unlabelled: bool = False  # printed without a label (the section heading was taken as its label)


@dataclass
class ParsedPage:
    page: int  # 1-based
    title: str
    years: list[int]
    scale: int
    decimal_comma: bool
    head_text: str = ""
    rows: list[Row] = field(default_factory=list)


def page_text(pdf: pdfplumber.PDF, page_no: int) -> str:
    return clean_text(pdf.pages[page_no - 1].extract_text(x_tolerance=1.5, y_tolerance=3) or "")


def clean_text(text: str) -> str:
    """Some fonts map the space to a backspace control character ("SUMME<BS>VERMÖGENSWERTE", HAMBORNER 2025)."""
    return _DOUBLED.sub(_undouble, text.replace("\x08", " "))


# bold faked by printing each glyph twice doubles every character ("3311..1122..22002255", DBAG 2025)
_DOUBLED = re.compile(r"(?<!\S)\S{8,}(?!\S)")
_DATE_OR_YEAR = re.compile(r"^(?:\d{1,2}[./]\d{1,2}[./])?(?:19[89]|20[0-4])\d$")


def _undouble(m: re.Match) -> str:
    t = m.group(0)
    if len(t) % 2 == 0 and t[::2] == t[1::2] and _DATE_OR_YEAR.match(t[::2]):
        return t[::2]
    return t


def detect_decimal_comma(text: str) -> bool:
    """German notation if '1.234' style thousands dominate over '1,234'."""
    de = len(re.findall(r"\b\d{1,3}\.\d{3}\b", text))
    en = len(re.findall(r"\b\d{1,3},\d{3}\b", text))
    return de > en


# a thousands-grouped number whose last group has four digits: no notation prints that, a footnote digit follows it
FOOTNOTE_GLUED = re.compile(r"\d{1,3}(?:[.,]\d{3})*[.,]\d{4}")
# a thousands group detached from the digits before it ("3 .019.768", Bechtle 2022)
DETACHED_GROUP = re.compile(r"(?<=\d) (?=[.,]\d{3}(?:[.,]\d{3})*(?:,\d+)?(?![\d.,]))")


def to_number(tok: str, decimal_comma: bool) -> float | None:
    t = tok.strip()
    if DASH.match(t):
        return None
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    if t and t[0] in "-–−":
        neg, t = True, t[1:]
    t = t.lstrip("+")
    t = t.replace(" ", "").replace(" ", "")
    if FOOTNOTE_GLUED.fullmatch(t) and t[-5] == ("." if decimal_comma else ","):
        t = t[:-1]  # a footnote digit printed after the value ("605.145¹" read as "605.1451", Bechtle 2022)
    if decimal_comma:
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", "")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v


def header_years(lines: list[str]) -> tuple[list[int], int]:
    """Years that head the value columns; returns (years, index of the last header line)."""
    for i, line in enumerate(lines[:15]):
        starts = re.findall(r"\d{1,2}\.\s?\d{1,2}\.\s?(?:19|20)\d\d\s?([–-]?)(?!\s?\d)", line)
        if starts and all(starts):
            continue  # period starts above their ends ("01.07.2024–" over "30.06.2025", Verbio): the ends name the years
        line = PERIOD_NAMES.sub(lambda m: m.group(1), line)
        line = DATE_RANGE.sub(lambda m: m.group(2), line)  # "1.1.2025 bis 31.12.2025": the period end names the column
        line = FISCAL_RANGE.sub(lambda m: _range_end(m), line)  # "2025/2026" is the fiscal year 2026 (KWS SAAT)
        ys = [int(y) for y in YEAR.findall(line)] or [2000 + int(y) for y in SHORT_DATE.findall(line)]
        # date-style headers ("31.12.2025 31.12.2024", "Dec. 31, 2025") still yield the years in order
        if len(ys) >= 2 and len(set(ys)) >= 2:
            # period starts above their ends ("1 Oct 2021 1 Oct 2020" / "to 30 Sep 2022 to 30 Sep 2021", DBAG; "1.4.2021 1.4.2022" /
            # "bis bis" / "31.3.2022 31.3.2023", Heidelberger Druck): the ends name the years
            if len(PERIOD_STARTS.findall(line)) == len(ys):
                for j in range(i + 1, min(i + 3, len(lines))):
                    ends = [int(y) for y in YEAR.findall(lines[j])]
                    if len(ends) == len(ys) and all(0 <= e - s <= 1 for s, e in zip(ys, ends)) and any(e > s for s, e in zip(ys, ends)):
                        return ends, j
            return ys, i
    # years on consecutive short lines ("… 2025" / "2024" / "adjusted")
    for i in range(min(15, len(lines) - 1)):
        a, b = YEAR.findall(lines[i]), YEAR.findall(lines[i + 1])
        if len(a) == 1 and len(b) == 1 and a != b and len(lines[i + 1]) <= 60:
            # split headers may print the years in either order; statements show the latest year first
            return sorted([int(a[0]), int(b[0])], reverse=True), i + 1
    return [], -1


def page_scale(text: str) -> int:
    for rx, mult in SCALE_WORDS:
        if rx.search(text[:1500]):
            return mult
    # values printed to the cent with two or more thousands separators ("224.536.239,05", GFT 2025) are euros
    if len(re.findall(r"(?<![\d.,])\d{1,3}([.,])\d{3}(?:\1\d{3})+[.,]\d{2}(?![\d.,])", text)) >= 5:
        return 1
    return 1_000_000  # statements in these reports are in millions unless stated (recorded as an assumption)


def split_tokens(line: str) -> tuple[str, list[str]]:
    """Split a line into label and the trailing run of numeric/dash/note tokens."""
    parts = line.split()
    # a trailing change column printed as a percentage ("4.8%", "(3.0%)", "n.a.") is not a value (adidas)
    while parts and re.match(r"^\(?[-+–]?\d+(?:[.,]\d+)?\s?%\)?$|^\(?[-+–]?\d+(?:[.,]\d+)?pp\)?$|^n\.?\s?a\.?$|^%$", parts[-1], re.I):
        parts.pop()
    tail: list[str] = []
    while parts:
        p = parts[-1]
        if NUM.match(p) or DASH.match(p) or NOTE_TOKEN.match(p) or NOTE_AFTER.match(p):
            tail.insert(0, p)
            parts.pop()
        else:
            break
    return " ".join(parts), tail


def clean_label(label: str) -> str:
    label = re.sub(r"\s*\[\d+(?:\.\d+)*[a-z]?\]", "", label)          # note references inside the label ("[10.1]")
    label = re.sub(r"(?<=[A-Za-zäöüß\)])\d{1,2}$", "", label)  # footnote digit glued to a word ("Subscribed capital1", "EBIT1")
    label = re.sub(r"\s+millions of €$", "", label)
    label = re.sub(r"\s+", " ", label).strip(" :")
    return label


def opening_columns(header: str) -> set[int]:
    """Indexes of the year columns of a header that are opening balances ("1.1.2024", "01.01.2024")."""
    toks = re.findall(r"(?:\d{1,2}\.\s?\d{1,2}\.\s?)?\b(?:19[89]\d|20[0-4]\d)\b", header)
    return {i for i, t in enumerate(toks) if re.match(r"0?1\.\s?0?1\.", t)}


NOTE_REF = re.compile(r"^\(\d{1,2}(?:\.\d{1,2}){0,2}\)$")    # "(3.10)": a note number in brackets in front of the values (Hypoport)


def join_detached_signs(tail: list[str], ncol: int) -> list[str]:
    """"– 45,025 – 40,489" (Nemetschek 2025: a space after the minus sign) is two negative values, not four tokens; so is
    "(3.8) – 37.886 – 33.038" after a note number, and "(3.10) 8.463 – 2.941" is 8.463 and −2.941 (Hypoport 2023).
    Joined only when that gives exactly one token per column and the tokens as printed do not, so "– 12.3" (nil, then 12.3)
    stays two values. Pure."""
    dashes = ("–", "-", "−")
    joined: list[str] = []
    i = 0
    while i < len(tail):
        if tail[i] in dashes and i + 1 < len(tail) and NUM.match(tail[i + 1]) and not DASH.match(tail[i + 1]):
            joined.append("-" + tail[i + 1])
            i += 2
        else:
            joined.append(tail[i])
            i += 1
    if joined == tail or ncol < 1:
        return tail

    def values(ts: list[str]) -> int:      # one leading note number does not count
        return len(ts) - (1 if len(ts) > 1 and (NOTE_TOKEN.match(ts[0]) or NOTE_REF.match(ts[0])) else 0)

    return joined if values(joined) == ncol and values(tail) != ncol else tail


def parse_page(pdf: pdfplumber.PDF, page_no: int, title: str = "") -> ParsedPage:
    """Parse one page; pages laid out in two side-by-side statement columns are split at the middle."""
    text = page_text(pdf, page_no)
    ys, _ = header_years([l for l in text.splitlines() if l.strip()])
    if len(ys) >= 4 and len(ys) % 2 == 0 and ys[: len(ys) // 2] == ys[len(ys) // 2:] and not segment_columns_of(ys):
        pg = pdf.pages[page_no - 1]
        x0, top, x1, bottom = (float(c) for c in pg.bbox)  # a half page (HalfPages) keeps the full page's coordinates
        mid = (x0 + x1) / 2
        left = _parse_text(pg.crop((x0, top, mid, bottom)).extract_text(x_tolerance=1.5, y_tolerance=3) or "", page_no, title)
        right_text = pg.crop((mid, top, x1, bottom)).extract_text(x_tolerance=1.5, y_tolerance=3) or ""
        # the right half usually lacks the column header; reuse the left one (years, notes, change columns)
        right = _parse_text(left.head_text + "\n" + right_text, page_no, title, skip_repeated_header=True)
        for r in right.rows:
            r.order += len(left.rows)
        left.rows += right.rows
        return left
    return _parse_text(text, page_no, title)


PCT_COLUMNS = re.compile(r"(?:19|20)\d\d[¹²³*]?\s+(?:in\s+)?%\s+.*(?:19|20)\d\d[¹²³*]?\s+(?:in\s+)?%")


def segment_columns_of(years: list[int]) -> bool:
    """The header repeats one pair of years three times or more: the first pair is the group's. Pure."""
    return len(years) >= 6 and len(years) % 2 == 0 and years[0] != years[1] and years == years[:2] * (len(years) // 2)


def first_pair(tail: list[str], has_notes: bool, columns: int) -> list[str]:
    """The first two values of a row that prints one pair per segment, after the note number; a lone dash directly in
    front of a number is its sign ("9 – 11,296 – 11,025 ..."). Pure."""
    toks = list(tail)
    if has_notes and len(toks) > 2 and re.fullmatch(r"\d{1,2}", toks[0]) and len(toks) > columns // 2:
        toks = toks[1:]
    out: list[str] = []
    i = 0
    while i < len(toks) and len(out) < 2:
        if toks[i] in ("–", "-", "−") and i + 1 < len(toks) and NUM.match(toks[i + 1]) and not DASH.match(toks[i + 1]):
            out.append("-" + toks[i + 1])
            i += 2
        else:
            out.append(toks[i])
            i += 1
    return out


def _parse_text(text: str, page_no: int, title: str = "", skip_repeated_header: bool = False) -> ParsedPage:
    text = clean_text(text)
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    years, hdr = header_years(lines)
    dc = detect_decimal_comma(text)
    head_blob = " ".join(lines[: max(hdr + 1, 4)]).lower()
    has_notes = bool(re.search(r"\bnotes?\b|erläuterungen", head_blob))
    has_change = bool(re.search(r"\bchange\b|veränderung|[∆δ]\s*in\s*%|\+\s*/\s*[–−-]\s*in\s*%", head_blob))
    # only a percentage change column ("Change in %", Commerzbank): one trailing token, not two
    pct_change_only = bool(re.search(r"(?:change|veränderung|[∆δ]|\+\s*/\s*[–−-])\s*in\s+%", head_blob))  # "∆ in %" (Medios)
    # one change column, in per cent, when the header ends in "in %" after the years ("Veränderung" printed on the line
    # above, adidas 2022): one token is dropped, not two
    change_cols = 1 if hdr >= 0 and re.fullmatch(r"\s*(?:in\s*)?%\s*", YEAR.split(lines[hdr])[-1]) else 2
    bracket_notes = bool(re.search(r"\[\d+\]", text))
    notes_last = hdr >= 0 and bool(NOTES_LAST.search(lines[hdr]))
    ncol = len(years)
    # an opening-balance column ("31.12.2025 31.12.2024 1.1.2024", pbb) is read and then dropped
    opening = opening_columns(lines[hdr]) if hdr >= 0 and ncol >= 3 else set()
    if hdr >= 0 and ncol >= 2:
        opening |= short_columns(lines[hdr])  # a comparative of less than a year (DBAG's short fiscal year 2024)
    page = ParsedPage(page=page_no, title=title or (lines[0] if lines else ""), years=years, scale=page_scale(text), decimal_comma=dc,
                      head_text="\n".join(lines[: max(hdr + 1, 4)]))
    if ncol == 0:
        return page
    grouped = segment_columns_of(years)  # the group's two columns, then the same two years per segment (BMW)
    if grouped:
        page.years = years[:2]
        ncol = 2
    # a share-of-total column after every year ("Note 2021 % 2022 % +/-", Henkel)
    interleaved = bool(hdr >= 0 and not grouped and ncol == 2 and PCT_COLUMNS.search(lines[hdr]))
    if opening:
        page.years = [y for i, y in enumerate(years) if i not in opening]
    pending = ""
    parts: list[str] = []  # the label-only lines that make up pending
    section = ""
    order = 0
    for line in lines[hdr + 1:]:
        line = DETACHED_GROUP.sub("", line)
        label, tail = split_tokens(line)
        # split_tokens already dropped a per-cent change printed as "n.a." or "12 %"
        pct_dropped = bool(re.search(r"(?:^|\s)(?:n\.?\s?a\.?|\(?[-+–]?\d+(?:[.,]\d+)?\s?%\)?|%)$", line, re.I))
        years_only = len(tail) >= 2 and all(YEAR.fullmatch(t) for t in tail)  # "in € Note 2025 2024" (pbb)
        if len(set(YEAR.findall(line))) >= 2 and (not tail or years_only or not re.search(r"[a-z]{4,}", label.lower().replace("millions", ""))):
            continue  # a repeated column header (second statement on the same page; "in € Anhangangabe 31.12.2025 31.12.2024")
        if pct_change_only:
            # these pages print negatives as "– 2,234": join a lone dash with the number after it
            merged: list[str] = []
            for tok in tail:
                if merged and merged[-1] in ("–", "-", "−") and NUM.match(tok) and not DASH.match(tok):
                    merged[-1] = "–" + tok
                else:
                    merged.append(tok)
            tail = merged[:-1] if len(merged) >= ncol + 1 else merged  # drop the % change column
        elif has_change and change_cols == 1:
            if not pct_dropped and len(tail) >= ncol + 1:
                tail = tail[:-1]  # drop the % change column
        elif has_change and len(tail) >= ncol + 2:
            tail = tail[:-2]  # drop absolute and % change columns
        if notes_last:      # "(39.552) (17.496) (7)": the note number after the two years is no value
            while len(tail) > ncol and (NOTE_AFTER.match(tail[-1]) or NOTE_TOKEN.match(tail[-1])):
                tail.pop()
        if bracket_notes:
            tail = [x for x in tail if not re.match(r"^\[\d+[a-z]?\]$", x)]
        if grouped:
            tail = first_pair(tail, has_notes, len(years))
        elif interleaved and len(tail) >= 4:
            tail = [tail[-4], tail[-2]]
        tail = join_detached_signs(tail, ncol)
        # leading surplus tokens are note references ("4, 29", "10")
        vals = tail[-ncol:] if len(tail) > ncol else tail
        if label and not vals:
            if re.fullmatch(r"(?:anhang|notes?|erläuterungs?|angabe|ziffer)\S*", label, re.I):
                continue  # the note column's header word on a line of its own ("Anhang-" above "angabe", GFT)
            # a label line without values: a heading or the first half of a wrapped label
            parts = parts + [label] if (pending and not pending[-1:].isupper()) else [label]
            pending = " ".join(parts)
            section = pending
            continue
        if not label and pending:
            label = ""  # unlabeled subtotal under a heading
        full = label
        if pending and label and (label[:1].islower() or pending.endswith((",", "-", "and", "und", "of", "from", "for", "to"))
                                  or re.match(r"(?:und|and|sowie)\s", label, re.I)):  # "SUMME EIGENKAPITAL, ..." / "UND RÜCKSTELLUNGEN"
            if len(parts) > 1:
                # a heading, then the first line of a wrapped label ("Kurzfristige Schulden" / "Verbindlichkeiten aus
                # Lieferungen und" / "Leistungen 13.804.851,68", GFT 2025): the heading stays the section
                full = f"{parts[-1]} {label}"
                section = " ".join(parts[:-1])
            else:
                full = f"{pending} {label}"
        pending = ""
        parts = []
        if len(vals) < ncol:
            # values partially missing (e.g. "–" for not reported): left-pad is ambiguous, so keep row without values
            if not vals:
                continue
            nums = [to_number(v, dc) for v in vals] + [None] * (ncol - len(vals))
        else:
            nums = [to_number(v, dc) for v in vals]
        if opening:
            nums = [v for i, v in enumerate(nums) if i not in opening]
        if vals and all(YEAR.fullmatch(v) for v in vals) and all(v is None or v in page.years for v in nums):
            continue  # a subtitle ending in the year ("bis zum 31. Dezember 2025", DBAG), not a row of values
        lab = clean_label(full) if full else ""
        known = [v for v in nums if v is not None]
        if ncol >= 2 and len(vals) == 1 and len(known) == 1 and float(known[0]).is_integer() and (
                0 <= known[0] < 1000 or re.fullmatch(r"\(\d{1,3}\)", vals[0])):
            # a heading carrying only a note reference ("Basic earnings per share 28", "Equity 20", "Equity (23)" in
            # Bilfinger's parenthesised note column) or a page number
            if lab and not re.search(r"information|statements", lab.lower()):
                section = lab
            continue
        if re.search(r"annual report|bericht|geschäftsbericht|\|", lab.lower()) and sum(v is not None for v in nums) <= 1:
            continue  # running header/footer with a page number
        unlabelled = not lab
        if not lab and section:
            lab = section  # an unlabeled subtotal closes the section it sits under ("Equity" ... 26,063)
        order += 1
        page.rows.append(Row(order=order, label=lab, values=nums, raw=line, section=section, unlabelled=unlabelled,
                             is_total=bool(re.match(r"^(total|summe|net|bilanzsumme)\b", lab.lower())) or not lab))
    return page


# ───────────────────────── column parser ─────────────────────────
# Word positions instead of text lines: the header years fix the value columns by x position, so note columns,
# percentage/change columns, side-by-side balance sheets (assets left, equity and liabilities right) and a
# navigation sidebar left of the table no longer shift values. Used when it reads more rows than the line parser.

YEAR_TOKEN = re.compile(r"^(?:FY|GJ)?(?:\d{1,2}[./]\d{1,2}[./])?((?:19[89]|20[0-4])\d)(?:[¹²³⁴⁵*]|\d|\))?[,:;]?$")
MONTH = re.compile(r"(?:jan|feb|mar|mär|apr|may|mai|jun|jul|aug|sep|oct|okt|nov|dec|dez)[a-zä]*\.?,?", re.I)
DATE_PART = re.compile(r"^(?:\d{1,2}\.?|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|dez|mär|mai|okt)[a-zä]*\.?,?|as|at|of|per|zum|am)$", re.I)
NOTE_HEAD = re.compile(r"^(?:notes?|note|anhang|erläuterungen?|ziffer|tz\.?|anm\.?|ref\.?)$", re.I)
IGNORE_HEAD = re.compile(r"^(?:%|in\s?%|\+/-|\+/–|change|veränderung|delta|abs\.?|rel\.?|share|anteil)$", re.I)


@dataclass
class _W:
    text: str
    x0: float
    x1: float
    top: float


def _lines(words: list[_W]) -> list[list[_W]]:
    out: list[list[_W]] = []
    for w in sorted(words, key=lambda w: (round(w.top), w.x0)):
        if out and abs(out[-1][0].top - w.top) <= 2.5:
            out[-1].append(w)
        else:
            out.append([w])
    for line in out:
        line.sort(key=lambda w: w.x0)
    return out


def _merge_numbers(line: list[_W]) -> list[_W]:
    """Join tokens split by a space thousands separator ("1 354") or a detached sign ("- 1,234")."""
    out: list[_W] = []
    for w in line:
        if out:
            p = out[-1]
            gap = w.x0 - p.x1
            if gap < 3.5 and re.fullmatch(r"\(?[-–−]?\d{1,3}(?: \d{3})*", p.text) and re.fullmatch(r"\d{3}(?:[.,]\d+)?\)?", w.text):
                out[-1] = _W(p.text + " " + w.text, p.x0, w.x1, p.top)
                continue
            if gap < 6 and p.text in ("-", "–", "−") and re.match(r"^\d", w.text):
                out[-1] = _W("-" + w.text, p.x0, w.x1, p.top)
                continue
        out.append(w)
    return out


DATE_TOKEN = re.compile(r"^(\d{1,2})[./](\d{1,2})[./]((?:19[89]|20[0-4])\d)([–-])?$")
_DATE_PARTS = (re.compile(r"\d{1,2}"), re.compile(r"/"), re.compile(r"\d{1,2}"), re.compile(r"/"), re.compile(r"(?:19[89]|20[0-4])\d[–-]?"))


def _merge_dates(line: list[_W]) -> list[_W]:
    """Join dates printed with spaced slashes ("12 / 31 / 2025", SUSS MicroTec 2025) into one word."""
    out: list[_W] = []
    i = 0
    while i < len(line):
        ws = line[i:i + 5]
        if len(ws) == 5 and all(rx.fullmatch(w.text) for rx, w in zip(_DATE_PARTS, ws)) and all(b.x0 - a.x1 < 4 for a, b in zip(ws, ws[1:])):
            out.append(_W("".join(w.text for w in ws), ws[0].x0, ws[-1].x1, ws[0].top))
            i += 5
            continue
        out.append(line[i])
        i += 1
    return out


def _stacked_header(lines: list[list[_W]]) -> tuple[int, int, list[_W]] | None:
    """A column header whose dates are stacked over several lines ("01/01/2025–" above "12/31/2025", an "adjusted"
    comparative and an opening-balance column beside them; SUSS MicroTec 2025). Dates are grouped into columns by
    their right edge; a column is named by its end date. A column with only a start date is the start of a period when
    other columns show periods, else an opening balance; a column repeating its left neighbour's year (the opening
    balance printed as "01/01/2024–12/31/2024") is ignored like an opening balance. Returns (first line, last line,
    merged header line) for the column parser."""
    def is_date(w: _W) -> bool:
        return bool(DATE_TOKEN.match(w.text) or YEAR_TOKEN.match(w.text))

    for i in range(min(len(lines), 40)):
        if not any(DATE_TOKEN.match(w.text) for w in lines[i]):
            continue
        j = i
        while j + 1 < len(lines) and j - i < 5 and not any(
                _is_value(w.text) and not is_date(w) and not re.fullmatch(r"\d", w.text) for w in lines[j + 1]):
            j += 1
        dates = sorted(((k, w) for k in range(i, j + 1) for w in lines[k] if is_date(w) or DATE_TOKEN.match(w.text)),
                       key=lambda kw: kw[1].x1)
        clusters: list[list[tuple[int, _W]]] = []
        for k, w in dates:
            if clusters and w.x1 - clusters[-1][-1][1].x1 <= 10:
                clusters[-1].append((k, w))
            else:
                clusters.append([(k, w)])
        if len(clusters) < 2:
            continue
        cols = []
        for c in clusters:
            starts, ends = [], []
            for _k, w in sorted(c, key=lambda kw: kw[0]):
                m = DATE_TOKEN.match(w.text)
                start = bool(m and (m.group(4) or (int(m.group(1)) == 1 and int(m.group(2)) == 1)))
                year = int(m.group(3)) if m else int(YEAR_TOKEN.match(w.text).group(1))
                (starts if start else ends).append(year)
            cols.append({"x0": min(w.x0 for _, w in c), "x1": max(w.x1 for _, w in c), "top": lines[j][0].top,
                         "end": ends[-1] if ends else None, "start": starts[-1] if starts else None})
        periods = any(c["end"] is not None and c["start"] is not None for c in cols)
        header: list[_W] = []
        prev = None
        for c in cols:
            year = c["end"] if c["end"] is not None else (c["start"] if periods else None)
            if year is None or year == prev:
                header.append(_W(f"01/01/{c['start'] or year}", c["x0"], c["x1"], c["top"]))  # ignored column
                continue
            header.append(_W(str(year), c["x0"], c["x1"], c["top"]))
            prev = year
        merged = sorted([w for w in lines[j] if not is_date(w) and not DATE_TOKEN.match(w.text)] + header, key=lambda w: w.x0)
        if _header(merged):
            return i, j, merged
    return None


def _decimal_comma(text: str) -> bool:
    """Like detect_decimal_comma, but also counts one- or two-digit decimals ("-69,8" vs "69.8"), so pages
    without four-digit numbers (statement of comprehensive income) are read in the right notation."""
    # thousands separators count three times: note references ("3.14/5.1") look like English decimals
    de = 3 * len(re.findall(r"\b\d{1,3}\.\d{3}\b", text)) + len(re.findall(r"\d,\d{1,2}\b(?![.,]\d)", text))
    en = 3 * len(re.findall(r"\b\d{1,3},\d{3}\b", text)) + len(re.findall(r"\d\.\d{1,2}\b(?![.,/]\d)", text))
    return de > en


def _is_value(t: str) -> bool:
    return bool(NUM.match(t) or DASH.match(t))


OPENING = re.compile(r"^(?:0?1\.0?1\.|0?1/0?1/)")


def _header(line: list[_W]) -> list[tuple[int, _W]] | None:
    years = []
    for i, w in enumerate(line):
        if OPENING.match(w.text):
            continue  # opening balance sheet column (restatement): not a fiscal-year column
        if (fr := FISCAL_RANGE.fullmatch(w.text)) and _range_end(fr) != w.text:
            years.append((int(_range_end(fr)), w))  # "2025/2026" (KWS SAAT)
        elif m := YEAR_TOKEN.match(w.text):
            years.append((int(m.group(1)), w))
        elif m := re.fullmatch(r"\d{1,2}\.\d{1,2}\.([0-4]\d)", w.text):
            years.append((2000 + int(m.group(1)), w))  # "31.12.25" (AIXTRON 2025)
        elif re.fullmatch(r"[1-4]\d", w.text) and i and MONTH.fullmatch(line[i - 1].text):
            years.append((2000 + int(w.text), w))  # "31. Dez 25"
    if len(years) == 1:
        # "2025 Prev. year" / "2025 Vorjahr": the comparative column is labelled in words (insurers)
        y0, w0 = years[0]
        for i, w in enumerate(line):
            prev2 = f"{line[i - 1].text} {w.text}".lower() if i else ""
            if w.x0 > w0.x1 and (re.fullmatch(r"vorjahr|vj\.?", w.text, re.I) or re.fullmatch(r"prev(?:\.|ious)? year", prev2)):
                years.append((y0 - 1, w))
                break
    if len(years) < 2 or len({y for y, _ in years}) < 2:
        return None
    year_words = [x for _, x in years]
    other_nums = [w for w in line if _is_value(w.text) and not YEAR_TOKEN.match(w.text) and w not in year_words]
    if len(other_nums) > 2:  # a data row that happens to contain years (e.g. "Bond 2025/2030")
        return None
    # a sentence between the years is a subtitle ("for the period from 1 July 2025 to 30 June 2026"), not a header
    lo, hi = years[0][1].x0, years[-1][1].x1
    between = [w for w in line if lo < w.x0 and w.x1 < hi and w not in [x for _, x in years]]
    if len(years) == 2 and any(re.fullmatch(r"(?:bis|to|until|through)", w.text, re.I) for w in between):
        return None
    return years


def _groups(years: list[tuple[int, _W]], lines: list[list[_W]]) -> list[list[tuple[int, _W]]]:
    """Split repeated year columns. Two groups with row labels printed between them are a side-by-side statement
    (assets left, equity and liabilities right); otherwise the first group is the group total and later groups are
    segment or entity columns ("Group | Automotive | Motorcycles ..."), which are dropped."""
    ys = [y for y, _ in years]
    n = len(ys)
    for size in range(2, n // 2 + 1):  # the smallest repeating unit: "2025 2024" repeated per segment
        k = n // size
        if n % size or ys[:size] * k != ys:
            continue
        groups = [years[i * size:(i + 1) * size] for i in range(k)]
        if k == 2:
            gap_lo, gap_hi = max(w.x1 for _, w in groups[0]) + 4, min(w.x0 for _, w in groups[1]) - 4
            labelled = sum(1 for line in lines if any(gap_lo < w.x0 and w.x1 < gap_hi and re.search(r"[A-Za-zÄÖÜäöü]{3}", w.text)
                                                      for w in line))
            if labelled >= 5:
                return groups
        return [groups[0]]
    return [years]


def parse_page_columns(pdf: pdfplumber.PDF, page_no: int, title: str = "") -> ParsedPage:
    pg = pdf.pages[page_no - 1]
    text = pg.extract_text(x_tolerance=1.5, y_tolerance=3) or ""
    words = [_W(w["text"], float(w["x0"]), float(w["x1"]), float(w["top"]))
             for w in pg.extract_words(x_tolerance=1.5, y_tolerance=3, keep_blank_chars=False)]
    return parse_words(words, float(pg.bbox[2]), text, page_no, title)  # right edge, also of a half page


def parse_words(words: list[_W], width: float, text: str, page_no: int = 1, title: str = "") -> ParsedPage:
    """Core of the column parser on positioned words (tests feed word fixtures cut from real pages)."""
    # some fonts map the thousands point and the outline dot to an unknown glyph ("1�456", "I� Sachanlagen")
    text = clean_text(text.replace("\ufffd", "."))
    words = [_W(clean_text(w.text.replace("\ufffd", ".")), w.x0, w.x1, w.top) for w in words]
    lines = [_merge_numbers(_merge_dates(line)) for line in _lines(words)]
    dc = _decimal_comma(text)
    first_line = " ".join(w.text for w in lines[0]) if lines else ""
    page = ParsedPage(page=page_no, title=title or first_line, years=[], scale=page_scale(text), decimal_comma=dc)
    hdr_idx = next((i for i, line in enumerate(lines) if _header(line)), None)
    if hdr_idx is None:
        # a header split over two lines ("Stand am 31.12.2024 01.01.2024" above "Anhang 31.12.2025 angepasst*")
        for i in range(min(len(lines) - 1, 40)):
            merged = sorted(lines[i] + lines[i + 1], key=lambda w: w.x0)
            if any(YEAR_TOKEN.match(w.text) for w in lines[i]) and any(YEAR_TOKEN.match(w.text) for w in lines[i + 1]) and _header(merged):
                lines = lines[:i] + [merged] + lines[i + 2:]
                hdr_idx = i
                break
    if hdr_idx is None and (stacked := _stacked_header(lines)):
        i, j, merged = stacked
        lines = lines[:i] + [merged] + lines[j + 1:]
        hdr_idx = i
    if hdr_idx is None:
        return page
    # a side-by-side balance sheet whose two halves print their column headers on different lines (Energiekontor 2025:
    # the equity-and-liabilities header above the assets header): both headers become one, so both halves are read
    first = _header(lines[hdr_idx])
    for k in range(hdr_idx + 1, min(len(lines), hdr_idx + 25)):
        other = _header(lines[k])
        if not other:
            continue
        if [y for y, _ in other] == [y for y, _ in first]:
            lo1, hi1 = min(w.x0 for _, w in first), max(w.x1 for _, w in first)
            lo2, hi2 = min(w.x0 for _, w in other), max(w.x1 for _, w in other)
            if hi2 < lo1 - 40 or lo2 > hi1 + 40:
                merged = sorted(lines[hdr_idx] + lines[k], key=lambda w: w.x0)
                if not _header(merged):
                    break  # two headers one below the other that do not read as one (Dermapharm, DBAG): the first one stands
                lines = lines[:hdr_idx] + [merged] + lines[hdr_idx + 1:k] + lines[k + 1:]
        break
    # period headers on two lines ("01.07.2025–" over "30.06.2026"): the period end names the fiscal year
    if hdr_idx + 1 < len(lines) and (nxt := _header(lines[hdr_idx + 1])) and len(nxt) == len(_header(lines[hdr_idx])):
        hdr_idx += 1
    page.head_text = "\n".join(" ".join(w.text for w in line) for line in lines[: hdr_idx + 1])
    halves = _groups(_header(lines[hdr_idx]), lines[hdr_idx + 1:])
    page.years = [y for y, _ in halves[0]]

    def layout(hline: list[_W], half: list[tuple[int, _W]], lo: float, hi: float) -> dict:
        cols = [w for _, w in half]
        xs = sorted(c.x1 for c in cols)
        gap = min((b - a for a, b in zip(xs, xs[1:])), default=60.0)
        first_x0 = min(c.x0 for c in cols)
        # anchors: every header word right of the label area; only year anchors carry values
        anchors = [(i, c) for i, c in enumerate(cols)]
        ignore = [w for w in hline if lo <= w.x0 < hi and w not in cols and (IGNORE_HEAD.match(w.text) or NOTE_HEAD.match(w.text) or OPENING.match(w.text))]
        label_words = [w for w in hline0 if lo <= w.x0 and w.x1 < first_x0 and not NOTE_HEAD.match(w.text) and not YEAR_TOKEN.match(w.text)
                       and not (DATE_PART.match(w.text) and w.x1 > first_x0 - 45)
                       # words next to the value columns head the note column ("Konzernanhang Teil VI", Energiekontor)
                       and w.x0 < lo + 0.6 * (first_x0 - lo)]
        left = min((w.x0 for w in label_words), default=lo) - 3
        return {"tol": max(25.0, 0.6 * gap), "cols": cols, "anchors": anchors, "ignore": ignore, "left": max(lo, left), "right": hi, "first_x0": first_x0,
                "notes": [w for w in hline if NOTE_HEAD.match(w.text) and lo <= w.x0 < hi]}

    hline = hline0 = lines[hdr_idx]
    # "Notes" / "%" / "Change" are often printed on the line above or below the years
    near = [w for line in lines[max(0, hdr_idx - 2): hdr_idx + 3] for w in line
            if line is hline or not _header(line) and not any(_is_value(x.text) and not YEAR_TOKEN.match(x.text) for x in line)]
    hline = hline + [w for w in near if w not in hline]
    bounds = []
    for k, half in enumerate(halves):
        lo = 0.0 if k == 0 else max(w.x1 for _, w in halves[k - 1]) + 4
        hi = (max(w.x1 for _, w in half) + 4) if k < len(halves) - 1 else width
        if k < len(halves) - 1:
            # an ignored (opening-balance) column right of this half's years still belongs to this half (SUSS MicroTec)
            mid = (max(w.x1 for _, w in half) + min(w.x0 for _, w in halves[k + 1])) / 2
            hi = max([hi] + [w.x1 + 4 for w in hline if OPENING.match(w.text) and hi <= w.x1 < mid])
        bounds.append(layout(hline, half, lo, hi))

    order = 0
    for b in bounds:
        ncol = len(b["cols"])
        pending, section = "", ""
        for line in lines[hdr_idx + 1:]:
            seg = [w for w in line if b["left"] <= w.x0 and w.x1 <= b["right"] + 2]
            if not seg:
                continue
            if _header(seg):
                continue  # a repeated column header (second statement on the page)
            vals: list[str | None] = [None] * ncol
            dist = [99.0] * ncol
            label_parts: list[str] = []
            for w in seg:
                if _is_value(w.text) and w.x1 > b["first_x0"] - min(b["tol"], 30):
                    # nearest anchor by right edge (numbers are right-aligned under their year)
                    cands = [(abs(w.x1 - c.x1), i) for i, c in b["anchors"]] + [(abs(w.x1 - x.x1), -1) for x in b["ignore"]]
                    d, i = min(cands)
                    if i >= 0 and d <= b["tol"] and (vals[i] is None or d < dist[i]):
                        vals[i], dist[i] = w.text, d
                    continue
                if w.x1 <= b["first_x0"] - min(b["tol"], 30) or not _is_value(w.text) and w.x1 <= b["first_x0"] - 2:
                    near_note = any(abs((w.x0 + w.x1) / 2 - (n.x0 + n.x1) / 2) < 14 for n in b["notes"])
                    if near_note and re.fullmatch(r"\(?\[?\d{1,2}(?:\.\d{1,2})?[a-z]?\]?\)?,?(?:\s?\d{1,2})*", w.text):
                        continue  # note reference
                    label_parts.append(w.text)
            label = " ".join(label_parts)
            label, tail = split_tokens(label)  # trailing note references left of the values ("Revenue 5")
            if not any(v is not None for v in vals):
                if label:
                    pending = (pending + " " + label).strip() if (pending and not pending[-1:].isupper() and label[:1].islower()) else label
                    section = pending
                continue
            full = label
            if pending and label and (label[:1].islower() or pending.endswith((",", "-", "and", "und", "of", "from", "for", "to"))
                                  or re.match(r"(?:und|and|sowie)\s", label, re.I)):  # "SUMME EIGENKAPITAL, ..." / "UND RÜCKSTELLUNGEN"
                full = f"{pending} {label}"
            pending = ""
            nums = [to_number(v, dc) if v is not None else None for v in vals]
            lab = clean_label(full) if full else ""
            if re.search(r"annual report|geschäftsbericht|\|", lab.lower()) and sum(v is not None for v in nums) <= 1:
                continue
            if re.match(r"\d\s+\S+\s+\S+\s+\S+", lab) and sum(v is not None for v in nums) <= 1:
                continue  # a footnote above the page number ("1 Previous year values adjusted ... 183", SUSS MicroTec)
            if sum(v is not None for v in nums) == 1 and any(v in page.years for v in nums if v is not None):
                continue  # a running footer ending in the report year ("Energiekontor AG // Geschäftsbericht 2025")
            unlabelled = not lab
            if not lab and section:
                lab = section
            order += 1
            page.rows.append(Row(order=order, label=lab, values=nums, raw=" ".join(w.text for w in seg), section=section,
                                 unlabelled=unlabelled, is_total=bool(re.match(r"^(total|summe|net|bilanzsumme)\b", lab.lower())) or not lab))
    return page


def _valued(p: ParsedPage) -> int:
    return sum(1 for r in p.rows if r.label and any(v is not None for v in r.values)) if p.years else 0


_line_parse_page = parse_page


def parse_page(pdf: pdfplumber.PDF, page_no: int, title: str = "", mode: str = "auto") -> ParsedPage:  # noqa: F811
    """mode "lines": line parser only; "columns": column parser only (set per page map with "parser": "columns");
    "auto": the column parser is used only where the line parser reads no year header or fewer than 5 labelled
    rows, so page maps accepted with the line parser keep their values."""
    if mode == "columns":
        return parse_page_columns(pdf, page_no, title)
    a = _line_parse_page(pdf, page_no, title)
    if mode == "lines" or _valued(a) >= 5:
        return a
    try:
        b = parse_page_columns(pdf, page_no, title)
    except Exception:  # positional parsing is a fallback; never let it break a page the line parser read
        return a
    return b if _valued(b) > _valued(a) else a
