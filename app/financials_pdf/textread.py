"""Key figures the table parser missed, read from the stored report text and proven by the page's own arithmetic.

    python -m app.financials_pdf.textread              # list what would be stored
    python -m app.financials_pdf.textread --apply

app.financials_pdf.run reads the statement tables from the PDF. Some rows it reads carry a name it does not know
("Eigenkapital E", "Revenue (1.)", "EAT"), and some pages fail its balance check for one unlabelled total (Vossloh, HELLA) or a
footnote digit stuck to a number (Porsche SE 2023: "58.5451"). This module fills revenue, net income, total assets and
total equity of such a year, and nothing else:

- it only fills a figure that has no current value: it never replaces another reader's; a figure of its own is corrected when the
  page now proves another amount. The year before a report's own is filled last, from the comparative column;
- no PDF is opened: it reads the stored page text (and, where the page text is no use, the rows already stored), so it
  takes minutes, and unchanged reports are not read again;
- a figure is stored only when the page proves it, in the current and the comparative column:
    total assets   the same amounts stand on both sides of the balance sheet;
    total equity   total assets less the printed liabilities, or owners' equity + minorities, or the sum of its parts;
    net income     profit before tax less tax, or owners' share + minorities;
    revenue        revenue less cost of sales is the printed gross profit, or it is the first row of a group income
                   statement whose net income is proven, under a name that means revenue and nothing else;
- the pages are those of the accepted or rejected page map, else the group statements found by their titles; the parent
  company's own statements never count (app.financials_pdf.locate.wrong_page);
- the figure must fit the years beside it (no factor of 20) and must not be the prior year's.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, replace
from datetime import date
from itertools import combinations
from pathlib import Path

from app.db import connect
from app.financials_pdf import pagemaps
from app.financials_pdf.locate import _GROUP_WORD, locate_markdown, multi_year, split_pages, title_line, without_navigation, wrong_page
from app.financials_pdf.parse import DASH, NUM, SCALE_WORDS, detect_decimal_comma, real_page, to_number
from app.storage import read_text

MAPPING_VERSION = "pdf-text-2026.12"
KEY = ("revenue", "net_income", "total_assets", "total_equity")
MAX_RATIO = 20.0  # of a neighbouring year
EURO_M = (re.compile(r"€\s?m\b(?!\s?io)"), 1_000_000)  # "€m" heading the columns (RTL, Munich Re)
INTERIM = re.compile(r"semi-?annual|half-?year(?:ly)? (?:financial )?report|halbjahres(?:finanz)?bericht|quarterly (?:statement|report)|quartalsmitteilung|interim report", re.I)
SHORT_YEAR = re.compile(r"rumpfgeschäftsjahr|short (?:fiscal|financial) year|abbreviated (?:fiscal|financial) year", re.I)
OTHER_CURRENCY = re.compile(r"\b(?:in\s+)?(?:US\$|USD|CHF|GBP|PLN)\s*(?:million|thousand|mn|k|m|mio)?\b")
GROUP_REPORT = re.compile(r"konzern|consolidated|\bgroup\b|gruppe", re.I)
SOLO = re.compile(r"solo accounts|separate financial statements|annual accounts of the company|jahresabschluss (?:der|und lagebericht der) [^\n]{2,60}\b(?:AG|SE)\b|einzelabschluss", re.I)

VAL = tuple[float, "float | None"]


@dataclass
class Line:
    label: str            # as printed, normalised (norm_label)
    full: str             # with the label-only line before it ("den aktionären ... zustehendes" + "eigenkapital")
    cur: float
    prev: float | None
    page: int
    dec: int              # decimals printed
    left: bool = False    # an amount stands left of the two columns read: they may be the prior year and a change


# ───────────────────────── rows of a page ─────────────────────────

def norm_label(label: str) -> str:
    """A printed row name without what is no part of it: note references, outline numbers, change columns of the row
    beside it, symbols of an icon font, footnote marks. Lower case. Pure."""
    s = re.sub(r"[-]", " ", label).strip().replace("’", "'").replace("´", "'")
    s = re.sub(r"^\s*(?:[-–−]?\d{1,3}[.,]\d{1,2}\s+)(?=[A-Za-zÄÖÜ])", "", s)        # "-21,9 Eigenkapital"
    s = re.sub(r"^\s*(?:[a-h]\)|(?:[IVX]{1,5}|\d{1,2}|[A-H])\.)\s*(?=[A-Za-zÄÖÜ])", "", s)    # "22. Net result", "a) Zinsen"
    s = re.sub(r"^\s*(?:EQUITY AND LIABILITIES|ASSETS|AKTIVA|PASSIVA|STATEMENTS?|CONTACTS|FURTHER INFORMATION)\s+(?=[A-ZÄÖÜ][a-zäöü])", "", s)
    s = re.sub(r"\s*\\\d[\d.]*\\", " ", s)                                                   # "\4.1\"
    s = re.sub(r"\s*[\[(]\s*(?:[A-Z]{1,4}[./])?\d{1,2}[a-z]?(?:\.\d{0,2})*\.?(?:\s*[,/+–-]\s*\d{1,2}[a-z]?(?:\.\d{1,2})*\.?)*\s*[\])],?", " ", s)  # "(1.)", "[4], [12]", "(B.01)", "(1+2)"
    s = re.sub(r"\s+(?:[IVX]{1,4}|[A-H])\.?\d{1,2}(?:\.[0-9a-z]{1,2})*\.?$", "", s)          # "V.7.", "C.11"
    s = re.sub(r"\s+\d{1,2}(?:\.\d{1,2})*[.,]?$", "", s)
    s = re.sub(r"(?<=[a-zäöüß)])[¹²³*\d]+\)?$", "", s.strip())
    s = re.sub(r"\s+[A-H]$", "", s)                                                          # "Eigenkapital E" (Vonovia)
    s = re.sub(r"[*¹²³]+", "", s)
    s = re.sub(r"\bsumma\b", "summe", s.lower())
    return re.sub(r"\s+", " ", s).strip(" .:,–-")


_SIGN = re.compile(r"(?<![\w.,)])([–−-])\s+(?=\d)")
_SIGN_DASH = re.compile(r"(?<![\w.,)])([–−])\s+(?=\d)")
_DETACHED = re.compile(r"(?<=\d)�(?=\d)")


def _tail(line: str) -> tuple[str, list[str]]:
    parts = line.split()
    tail: list[str] = []
    while parts and (NUM.match(parts[-1]) or DASH.match(parts[-1])):
        tail.insert(0, parts.pop())
    return " ".join(parts), tail


# "-13.766-13.807": the second amount printed without a blank before its sign (Basler 2024)
_GLUED = re.compile(r"(?<=[.,]\d{3})(?=[–−-]\d{1,3}(?:[.,]\d{3})+(?![\d.,]))")
_RIGHT_NOTE = re.compile(r"(?<=\d)\s+\d{1,2}(?:\.\d{1,2}){1,2}(?:/\d{1,2}(?:\.\d{1,2}){1,2})*/?\s*$")
_WITH_FOOTNOTE = re.compile(r"(?<![\w.,])(\d{1,3}(?:[.,]\d{3})+)([1-9])(?![\d.,])")


def footnote_digits(text: str) -> str:
    """The page without a footnote digit printed right behind amounts ("5.0741" is 5.074 with footnote 1): three amounts or more
    carry the same digit, no other digit stands behind any, and the page explains that footnote (Porsche SE 2024). Pure."""
    found = [m.group(2) for m in _WITH_FOOTNOTE.finditer(text)]
    if len(found) < 3 or len(set(found)) != 1 or not re.search(rf"(?m)^\s*{found[0]}\s*(?:$|[A-ZÄÖÜ])", text):
        return text
    return _WITH_FOOTNOTE.sub(r"\1", text)


def right_notes(text: str) -> bool:
    """The notes stand right of the two years, as numbers like "3.14/5.1" (Verbio 2026). Pure."""
    rows = [x for x in text.splitlines() if re.search(r"\d\s+[–−-]?\d[\d.,]*\s+\S+$", x) and _RIGHT_NOTE.search(x)]
    return len(rows) >= 5 and any("/" in x.split()[-1] for x in rows) and bool(
        re.search(r"(?:19|20)\d\d\s+(?:anhang|notes?)\b", " ".join(header_lines(text)), re.I))


_ONE_LINE = 400  # characters: longer lines with many amounts are a whole table the converter joined
_GLUE_HEAD = re.compile(r"^((?:angepasst|adjusted|restated|bisher|previously reported)\S*(?:\s+(?:19|20)\d\d)?(?:\s+(?:bisher|angepasst\S*|as reported|restated|adjusted))?)\s+(?=[A-ZÄÖÜ])")


def unjoined(text: str) -> str:
    """A table the converter joined into one line, cut again after each run of two or more numbers (Fresenius 2023). Pure."""
    out = []
    for line in text.splitlines():
        if len(line) < _ONE_LINE or len(_AMOUNTS.findall(line)) < 12:
            out.append(line)
            continue
        row: list[str] = []
        run = 0
        for tok in re.sub(r"\bn\.\s?a\.", "–", line).split():
            number = bool(NUM.match(tok) or DASH.match(tok))
            if not number and run >= 2:
                out.append(" ".join(row))
                row = []
            row.append(tok)
            run = run + 1 if number else 0
        out.append(" ".join(row))
    cut: list[str] = []
    for line in out:
        m = _GLUE_HEAD.match(line)  # the rest of the column header in front of the first row
        cut += [m.group(1), line[m.end():]] if m else [line]
    return "\n".join(cut)


def spaced_thousands(text: str) -> bool:
    """The page groups thousands with a blank ("477 438", Commerzbank in German) and never with a point or comma. Pure."""
    return len(re.findall(r"(?<![\d.,])\d{1,3} \d{3}(?![\d.,])", text)) >= 12 and not re.search(r"\d[.,]\d{3}(?!\d)", text)


def regroup(tokens: list[str], n: int) -> list[str] | None:
    """Digit groups of a row joined to exactly n amounts ("1 393 354 ." for n = 3: 1393, 354, dash). None when no reading, or
    more than one that could be meant: amounts of one row lie within a factor of 50 of each other. Pure."""
    readings: list[list[str]] = [[]]
    for t in tokens:
        nxt = []
        for r in readings:
            nxt.append(r + [t])
            if re.fullmatch(r"\d{3}", t) and r and re.fullmatch(r"-?\d+", r[-1]) and not re.fullmatch(r"-?0\d*", r[-1]):
                nxt.append(r[:-1] + [r[-1] + t])
        readings = [r for r in nxt if len(r) <= n]
    readings = [r for r in readings if len(r) == n]

    def ratio(r: list[str]) -> float:
        a, b = (abs(float(x)) if re.fullmatch(r"-?\d+", x) else 0.0 for x in r[:2])
        return max(a, b) / min(a, b) if a and b else 1.0
    near = [r for r in readings if ratio(r) < 50]
    if len(readings) > 1 and len(near) == 1 and all(ratio(r) >= 100 for r in readings if r is not near[0]):
        return near[0]
    return readings[0] if len(readings) == 1 else None


def spaced_rows(text: str, skip_right: int) -> str:
    """The page with the digit groups of each row joined, so that it reads like any other. Rows that can be read in more than
    one way are left out. Pure."""
    out = []
    for raw in text.splitlines():
        line = re.sub(r"\s\(\d{1,2}(?:, ?\d{1,2})*\)(?=\s)", " ", _SIGN.sub("-", raw.strip()))
        parts = line.split()
        tail: list[str] = []
        while parts and (re.fullmatch(r"-?\d{1,3}", parts[-1]) or re.fullmatch(r"-?\d+,\d+", parts[-1]) or DASH.match(parts[-1]) or parts[-1] == "."):
            tail.insert(0, parts.pop())
        if len(tail) < 2 or not parts:
            out.append(raw)
            continue
        got = regroup(["–" if t == "." else t for t in tail], 2 + skip_right)
        if not got and len(tail) < 2 + skip_right and len(p := raw.split()) > len(tail) and "–" in p[-len(tail) - 1:]:
            # "– 730 ." is nil, 730 and no change, not minus 730 (Commerzbank 2022)
            plain: list[str] = []
            while p and (re.fullmatch(r"-?\d{1,3}", p[-1]) or DASH.match(p[-1]) or p[-1] == "."):
                plain.insert(0, p.pop())
            got = regroup(["–" if t == "." else t for t in plain], 2 + skip_right)
            if got:
                parts, got = p, ["0" if x == "–" else x for x in got]  # a dash before an amount would read as its sign
        if got and parts:
            sep = "." if re.search(r"\d,\d{1,2}(?!\d)", text) else ","
            out.append(" ".join(parts + [f"{int(x):,}".replace(",", sep) if re.fullmatch(r"-?\d{4,}", x) else x for x in got]))
    return "\n".join(out)


_NOTE_COLUMN = re.compile(r"(?m)[A-Za-zÄÖÜäöüß)]\s+\d{1,2}\.\d{1,2}(?:\.\d{1,2})?\s+(?:[(–-]\s?)?\d{1,3}(?:,\d{3})*\)?\s+[(–-]?\s?\d[\d,]*\)?\s*$")
_NOTE_REF = re.compile(r"(?<=[A-Za-zÄÖÜäöüß)])\s+\d{1,2}\.\d{1,2}(?:\.\d{1,2})?\s+(?=(?:[(–-]\s?)?\d{1,3}(?:,\d{3})*\)?\s+|–\s)")


def page_lines(text: str, page: int, skip_right: int, current_first: bool = True) -> list[Line]:
    """Rows with two amounts; skip_right: columns right of the two years (change, change in %, opening balance, notes). Pure."""
    text = _GLUED.sub(" ", _DETACHED.sub(".", text))
    if spaced_thousands(text):
        text = spaced_rows(text, skip_right)
    if right_notes(text):
        text = "\n".join(_RIGHT_NOTE.sub("", x) for x in text.splitlines())
    dc = detect_decimal_comma(text)
    if not re.search(r"\d{1,3}[.,]\d{3}\b", text):
        dc = len(re.findall(r"\d,\d{1,2}\b", text)) > len(re.findall(r"\d\.\d{1,2}\b", text))
    out: list[Line] = []
    before = ""
    # the page prints its minus signs tight ("-212"): a hyphen between blanks is nil ("36 - 20", pbb 2023)
    sign = _SIGN_DASH if len(re.findall(r"(?<![\w.,)-])-\d", text)) >= 3 else _SIGN
    # a column of note references ("6.11") in front of whole amounts (RTL)
    noted = len(_NOTE_COLUMN.findall(text)) >= 4 and len(re.findall(r"\d\.\d\s*$", text, re.M)) == 0
    for raw in text.splitlines():
        line = re.sub(r"[|]+", " ", raw).strip()
        if noted and re.search(r"[A-Za-zÄÖÜäöü]{3}", line):
            line = _NOTE_REF.sub(" ", line, count=1)
        if skip_right:
            line = re.sub(r"\s[<>]\s?[–−-]?\d+(?:[.,]\d+)?$", " –", line)  # a change of "> 100" (Südzucker)
            line = re.sub(r"(?<=[\d–-])\s+\.$", " –", line)  # no change worth printing ("562 3 .", Commerzbank)
        if not line:
            continue
        label, tail = _tail(sign.sub("-", line))
        if len(tail) < 2 + skip_right:  # "– 878" is nil and 878, not minus 878
            plain = _tail(line)
            # two loose signs are two amounts with a minus each ("– 1.986 – 1.450", thyssenkrupp 2024), never nil and an amount
            if len(_SIGN_DASH.findall(line)) < 2:
                label, tail = plain
        tail = [t for t in tail if not re.fullmatch(r"\[\d+[a-z]?\]", t)]
        if len(tail) < 2 + skip_right:
            if not tail and re.search(r"[A-Za-zÄÖÜäöü]{3}", label):
                before = label
            elif label:
                before = ""
            continue
        toks = tail[len(tail) - 2 - skip_right: len(tail) - skip_right]
        a, b = (0.0 if DASH.match(t) else to_number(t, dc) for t in toks)
        if not current_first:
            a, b = b, a
        if a is None:
            continue
        tok = toks[0]
        m = re.search(r"[.,](\d{1,2})\)?$", tok)
        lab = norm_label(label)
        lead = tail[: len(tail) - 2 - skip_right]
        out.append(Line(lab, norm_label(f"{before} {label}") if before else lab, a, b, page, len(m.group(1)) if m else 0,
                        any(re.search(r"\d[.,]\d{3}(?!\d)|\d{4}|\d{3}[.,]\d{1,2}$", t) for t in lead)))
        before = ""
    return out


OTHER_STATEMENT = re.compile(r"kapitalfluss|cash\s?flows?\b|eigenkapitalveränderung|eigenkapitalspiegel|changes in (?:shareholders['’] )?equity|segmentbericht|segment report", re.I)


def unit_of(texts: list[str]) -> int | None:
    """The unit the pages state, None when none of them states one or they disagree. A later page that heads another statement does not
    lend its unit to the pages before it (Alexanderwerk 2024: balance sheet in €, cash flow statement in T€ on the next page). Pure."""
    for i, t in enumerate(texts):
        if i and OTHER_STATEMENT.search(t[:600]):
            return None
        # the first unit named on the page: a sentence under the table may name another one (HELLA: "T €", then "Mio. Euro")
        hits = [(m.start(), mult) for rx, mult in (*SCALE_WORDS, EURO_M) if (m := rx.search(t[:1500]))]
        if hits:
            return min(hits)[1]
    return None


def _close(a: float, b: float, n: int, dec: int) -> bool:
    """Equal within the rounding of n printed amounts, and never by more than 2 %."""
    tol = max(0.75 * n, 1.01) * 10.0 ** -dec
    return abs(a - b) <= tol and (abs(a - b) <= 0.02 * max(abs(a), abs(b)) or abs(a - b) < 1e-9)


def _same(target: Line, parts: list[Line], signs: list[int] | None = None) -> bool:
    """target is the sum of parts in both columns."""
    sg = signs or [1] * len(parts)
    ok = _close(target.cur, sum(s * p.cur for s, p in zip(sg, parts)), len(parts), target.dec)
    if target.prev is None or any(p.prev is None for p in parts):
        return ok
    return ok and _close(target.prev, sum(s * p.prev for s, p in zip(sg, parts)), len(parts), target.dec)


def _big(x: Line) -> bool:
    """Three significant digits or more: "3" or "20" prove nothing."""
    return abs(x.cur) * 10 ** x.dec >= 100


# ───────────────────────── balance sheet ─────────────────────────

TOTAL = re.compile(r"^(?:total assets|total|summe|gesamt|(?:konzern-?)?bilanzsumme|summe (?:der )?(?:aktiva|vermögenswerte|vermögens)|(?:aktiva|vermögenswerte),? (?:gesamt|insgesamt)|"
                   r"gesamtvermögen|vermögenswerte|aktiva|assets|balance sheet total|total group assets|)$")
EQ_LABEL = re.compile(r"equity|eigenkapital|net assets|reinvermögen")
EQ_NOT = re.compile(r"liabilit|schulden|verbindlichkeit|passiva|equity[- ]method|equity-methode|at[- ]equity|beteiligung|quote|ratio|investments|components|bestandteil|rücklage|reserve")
OWNERS = re.compile(r"attributable|aktionär|anteilseigner|anteilsinhaber|eigentümer|gesellschafter|shareholders|stockholders|parent|group shares|ohne anteile anderer|vor nicht|excluding|before (?:non|minor)")
NCI = re.compile(r"non-?controlling|minorit|nicht[- ]beherrsch|ohne beherrsch|minderheit|anderer gesellschafter|anderen gesellschaftern|other shareholders|anteile dritter")
TOTAL_EQ = re.compile(r"^(?:total |group |summe |gesamtes |konzern-?)?(?:shareholders'? )?(?:equity|eigenkapital)(?:,? (?:total|gesamt|insgesamt))?$|^total group equity$|"
                      r"^(?:summe des |konzern-)eigenkapitals?$|^eigenkapital der gruppe$")
LIAB = re.compile(r"liabilit|schulden|verbindlichkeit|fremdkapital|rückstellungen und|provisions|^$|total")


def balance(lines: list[Line]) -> dict[str, tuple[Line, str]]:
    """{total_assets, total_equity} with the proof, read from the rows of the balance sheet in print order. Pure."""
    out: dict[str, tuple[Line, str]] = {}
    total = None
    for i, x in enumerate(lines):
        # the largest amounts of the page, printed once under the assets and once under equity and liabilities
        if not _big(x) or x.cur <= 0 or x.prev is None or x.prev <= 0:
            continue
        twins = [j for j in range(i + 1, len(lines)) if lines[j].cur == x.cur and lines[j].prev == x.prev]
        if not twins or x.cur < max(y.cur for y in lines) - 1e-9:
            continue
        between = lines[i + 1: twins[-1]]
        if not any(EQ_LABEL.search(y.full) and not re.search(r"equity[- ]method|equity-methode|at[- ]equity", y.full) for y in between + [lines[twins[-1]]]):
            if not any(_OWNERS_ROW.match(y.label) for y in between):
                continue
        if len(between) < 4:
            continue
        if not 1 / 30 < x.cur / x.prev < 30:
            continue
        # the assets add up to it too, or it carries the name of a total
        if TOTAL.match(x.label) or any(_same(x, list(c)) for k in (2, 3) for c in combinations([y for y in lines[:i] if _big(y)], k) if y_named(c)):
            total = (i, twins[-1], x)
            break
    if total:
        out["total_assets"] = (total[2], "the same amounts close both sides of the balance sheet")
    eq = equity(lines, total)
    if eq:
        out["total_equity"] = eq
    if "total_assets" not in out and (na := net_assets(lines)):
        out["total_assets"] = na
    return out


_SIDE = re.compile(r"^(non-current assets|current assets|non-current liabilities|current liabilities)\b")
_LONE = re.compile(r"^(assets|liabilities)(?: related to assets| (?:directly )?associated with assets)?(?: classified as)? held for sale$|^(liabilities) related to assets held for sale$")


def net_assets(lines: list[Line]) -> tuple[Line, str] | None:
    """Total assets of a balance sheet that closes with net assets and prints no total (RTL): the printed subtotals of the assets,
    taken only when every subtotal is the sum of its rows, and assets less all liabilities are the printed net assets and the
    printed equity, in both columns. Pure."""
    end = next((i for i, x in enumerate(lines) if x.label == "net assets"), None)
    if end is None or lines[end].prev is None:
        return None
    na = lines[end]
    if not any(TOTAL_EQ.match(x.label) and x.cur == na.cur and x.prev == na.prev for x in lines[end + 1:]):
        return None
    side: list[Line] = []
    other: list[Line] = []
    block: list[Line] = []
    kind = ""
    seen: list[str] = []
    for x in lines[:end]:
        if x.prev is None:
            return None
        if not block and (m := _LONE.match(x.full)):
            (side if m.group(1) == "assets" else other).append(x)
        elif not block and x.label == "net current assets":
            continue
        elif x.label:
            if not block:
                m = _SIDE.match(x.full)
                if not m or m.group(1) in seen:
                    return None
                kind = m.group(1)
                seen.append(kind)
            block.append(x)
        else:
            if len(block) < 2 or not _same(x, block):
                return None
            (side if kind.endswith(" assets") else other).append(x)
            block = []
    if block or len(seen) != 4:
        return None
    ta = Line("total assets", "total assets", sum(x.cur for x in side), sum(x.prev for x in side), side[0].page, na.dec)
    if ta.cur <= 0 or not _same(na, side + other, [1] * len(side) + [-1] * len(other)):
        return None
    return ta, "the printed subtotals of the assets; less all liabilities they are the printed net assets and equity"


def y_named(c) -> bool:
    return all(re.search(r"assets|vermögen", y.full) or not y.label for y in c)


def without_parts(rows: list[Line]) -> list[Line]:
    """The rows less those an unlabelled subtotal among them already adds up ("Legal reserve 5, Other 46, (subtotal) 51", PNE). Pure."""
    out: list[Line] = []
    for x in rows:
        if not x.label:
            for n in (2, 3, 4):
                if len(out) >= n and _same(x, out[-n:]) and any(p.cur for p in out[-n:]):
                    del out[-n:]
                    break
        out.append(x)
    return out


# the owners' equity named without the word equity, below a heading of its own (Medios)
_OWNERS_ROW = re.compile(r"^(?:auf (?:die )?(?:anteilseigner|aktionäre|gesellschafter)\b.{0,40}entfallend|attributable to (?:the )?(?:shareholders|owners|equity holders)\b.{0,40})$")


def equity(lines: list[Line], total) -> tuple[Line, str] | None:
    if total:
        i, j, ta = total
        side = [(k, y) for k, y in enumerate(lines) if i < k < j]
        liabs = [y for _k, y in side if LIAB.search(y.label) and not EQ_LABEL.search(y.label)]
        cands = [(k, y) for k, y in side if (EQ_LABEL.search(y.full) and not EQ_NOT.search(y.label)) or not y.label]
        # named rows first; an unlabelled subtotal counts only as the first one after the assets total: the later ones are the
        # liabilities' (JOST, GFT, Fraport: 3 subtotals, any of which fits "assets less the other two")
        first_bare = min((k for k, y in side if not y.label and _big(y)), default=None)
        kapital = any(re.search(r"capital|kapital", y.full) and not re.search(r"fremdkapital", y.full) for k, y in side if first_bare is not None and k < first_bare)
        cands = [(k, y) for k, y in cands if y.label or k == first_bare and kapital]
        for _k, y in sorted(cands, key=lambda ky: (not TOTAL_EQ.match(ky[1].label), not ky[1].label, -ky[1].cur)):
            if not _big(y) or y.cur >= ta.cur or (y.prev is not None and ta.prev is not None and y.prev >= ta.prev):
                continue
            if OWNERS.search(y.full) and any(NCI.search(x.full) for x in lines[_k + 1: j]):
                continue  # the owners' part: minorities follow, however small (Zalando 2021: 2,219.0 of 2,218.8)
            for n in (1, 2, 3):
                for c in combinations([r for r in liabs if r is not y and 0 < r.cur < ta.cur], n):
                    if _same(ta, [y, *c]):
                        return y, "total assets less " + " and ".join(x.label or "the unlabelled subtotal" for x in c)
        if not any(NCI.search(x.full) for x in lines):
            # no minorities anywhere: the owners' part is all of it
            for _k, y in side:
                if _OWNERS_ROW.match(y.label) and _big(y):
                    for n in (1, 2):
                        for c in combinations([r for r in liabs if r is not y and 0 < r.cur < ta.cur], n):
                            if _same(ta, [y, *c]):
                                return y, "total assets less " + " and ".join(x.label or "the unlabelled subtotal" for x in c) + " (no minorities)"
        for k, y in side:
            # a bank prints no subtotal of its liabilities: every row between the two totals' heading and equity
            rows = [x for m, x in side if m < k]
            if len(rows) >= 5 and TOTAL_EQ.match(y.label) and _big(y) and not any(EQ_LABEL.search(x.full) for x in rows) and _same(ta, [y, *rows]):
                return y, "total assets less every liability printed"
    for k, y in enumerate(lines):
        if not _big(y) or EQ_NOT.search(y.label):
            continue
        named = bool(TOTAL_EQ.match(y.label)) or not y.label and bool(EQ_LABEL.search(y.full))
        near = lines[max(0, k - 3): k] + lines[k + 1: k + 3]
        if named or not y.label:
            own = [x for x in near if OWNERS.search(x.full) and EQ_LABEL.search(x.full)]
            nci = [x for x in near if NCI.search(x.full)]
            if any(_same(y, [a, b]) for a in own for b in nci if a is not b):
                return y, "owners' equity and minorities"
        if total and total[0] < k < total[1] and (named or not y.label or OWNERS.search(y.full) and EQ_LABEL.search(y.full)) and not NCI.search(y.label):
            for n in range(3, 12):
                parts = without_parts(lines[max(0, k - n): k])
                if k - n > total[0] and len(parts) >= 3 and _same(y, parts) and re.search(r"capital|kapital", " ".join(p.full for p in parts[:2])):
                    if any(NCI.search(p.full) for p in lines[k + 1: total[1] if OWNERS.search(y.full) else k + 3]):
                        break  # the owners' part: minorities follow
                    return y, f"the sum of its {n} parts"
    return None


# ───────────────────────── income statement ─────────────────────────

PBT = re.compile(r"before (?:income )?tax|before taxes|pre-tax|vor (?:ertrag)?s?steuern|\bebt\b")
NOT_PBT = re.compile(r"ebitda|\bebit\b|zinsen|interest|financial result")
RESULT = re.compile(r"ergebnis|gewinn|überschuss|fehlbetrag|verlust|profit|income|result|loss|earnings|^eat$")
NOT_RESULT = re.compile(r"gesamtergebnis|comprehensive|gesamtperiodenerfolg|before|\bvor\b|operat|betrieb|je aktie|per share|attributable|zurechenbar|zuzurechnen|entfall|fortge|fortzu|"
                        r"continu|financ|finanz|zins|interest|davon|thereof|of which|gross|brutto|rohergebnis|\bebit|anteil|share|other|sonstig|beteiligung|investment|equity|"
                        r"cumulative|retained|distribut|bilanzgewinn|tax expense|tax income|steuern vom|deferred|aktionär|shareholder|total income|income and expense|erträge und aufwend|bereinigt|adjusted")
DISCONTINUED = re.compile(r"aufgegeben|nicht fortgef|discontinued|dekonsolid|deconsolid")
OWN_SHARE = re.compile(r"aktionär|anteilseigner|anteilsinhaber|eigentümer|gesellschafter|shareholders|stockholders|owners|equity holders|parent|mutter")


_YEAR_TAIL = re.compile(r"\s+(?:for|of) the (?:financial|fiscal) (?:year|period)(?:\s+(?:19|20)\d\d)?$")
# the result named by what is not yet taken off it is the whole result (PNE: "Konzernjahresüberschuss vor nicht beherrschenden Anteilen")
_BEFORE_NCI = re.compile(r"\s+(?:before (?:non-?controlling interests?|minority interests?|minorities)|vor (?:nicht[- ]beherrschenden anteilen|minderheiten(?:anteilen)?|"
                         r"anteilen (?:anderer|nicht beherrschender) gesellschafter))$")


# all of it belongs to the shareholders ("Ergebnis nach Steuern (den Aktionären der Bechtle AG zustehend)")
_ALL_OWNERS = re.compile(r"\s*\((?:den|attributable to)[^()]{0,20}(?:aktionären|anteilseignern|shareholders)[^()]*\)$")
_WITH_DISCONTINUED = re.compile(r"\s*\((?:after|including|incl\.?|nach|einschließlich) (?:discontinued operations|aufgegebene[nr]? geschäftsbereiche[n]?)\)$")
_CONTINUING = re.compile(r"\s+(?:from continuing operations|aus fortgeführten (?:geschäftsbereichen|aktivitäten))$")
_FIN_RESULT = re.compile(r"^(?:finanzergebnis|financial result|net finance (?:costs|result))$")


def result_label(y: Line) -> str:
    """The name to judge a result row by: the whole of a wrapped one, without "for the financial year" (its "financ" is no
    financial result, Heidelberg Materials) and without "before non-controlling interests". Pure."""
    lab = y.label
    if not RESULT.search(lab) and y.full != lab and _BEFORE_NCI.search(y.full):
        lab = y.full
    lab = _WITH_DISCONTINUED.sub("", lab)
    return _BEFORE_NCI.sub("", _YEAR_TAIL.sub("", lab))


def result(lines: list[Line]) -> tuple[Line, str] | None:
    """Net income (before minorities) with the proof; rows whose name stands on the line above count when nothing else is proven
    (Basler 2024). Pure."""
    if got := _result(lines):
        return got
    if any(not x.label and x.full for x in lines):
        return _result([replace(x, label=x.label or x.full) for x in lines])
    return None


def _taxed(lines: list[Line], k: int) -> str | None:
    """Profit before tax and tax, in the rows above row k, add up to it. Pure."""
    y = lines[k]
    p = next((i for i in range(k - 1, max(-1, k - 6), -1) if PBT.search(lines[i].label) and not (NOT_PBT.search(lines[i].label) and "ebt" not in lines[i].label)), None)
    if p is None or p == k - 1:
        return None
    # "thereof deferred taxes" is a part of the row above it (K+S 2025)
    for mid in (lines[p + 1: k], [x for x in lines[p + 1: k] if not _OF_WHICH.match(x.full)]):
        if not any(re.search(r"tax|steuer", x.label) for x in mid):
            continue
        if _same(y, [lines[p], *mid]):
            return "profit before tax and tax"
        if len(mid) == 1 and _same(y, [lines[p], mid[0]], [1, -1]):
            return "profit before tax less tax"
    return None


def _result(lines: list[Line]) -> tuple[Line, str] | None:
    nci_rows = any(NCI.search(x.full) for x in lines)
    for k, y in enumerate(lines):
        lab = result_label(y)
        if not nci_rows:
            lab = _ALL_OWNERS.sub("", lab)
        if not RESULT.search(lab) or NOT_RESULT.search(lab) or DISCONTINUED.search(_WITH_DISCONTINUED.sub("", y.full)) or not _big(y):
            continue
        after = lines[k + 1: k + 7]
        own = [x for x in after if OWN_SHARE.search(x.full) and not NCI.search(x.full)]
        nci = [x for x in after if NCI.search(x.full)]
        other = [x for x in after if re.search(r"hybrid", x.full)]
        for a in own:
            for b in nci:
                if a is not b and (_same(y, [a, b]) or other and a not in other and _same(y, [a, b, other[0]])):
                    return y, "owners' share and minorities"
        if own and not any(NCI.search(x.full) for x in lines) and own[0].cur == y.cur and own[0].prev == y.prev:
            return y, "all of it is the owners' share"
        if DISCONTINUED.search(" ".join(x.label for x in lines[: k + 1])):
            continue  # profit before tax less tax is then only the continuing part
        if why := _taxed(lines, k):
            return y, why
        # the whole result has the amounts of the continuing part, and no other part is printed (SUSS 2022)
        if any(_CONTINUING.search(x.label) and RESULT.search(x.label) and not PBT.search(x.label) and (x.cur, x.prev) == (y.cur, y.prev)
               and _taxed(lines, i) for i, x in enumerate(lines[:k])):
            return y, "the result of the continuing operations, the only ones"
        # a company that pays no income tax (REIT): operating result and financial result, no tax row on the page (HAMBORNER 2023)
        if k >= 2 and _FIN_RESULT.match(lines[k - 1].label) and not any(
                re.search(r"tax|steuer", x.label) and not re.search(r"\bebit", x.label) for x in lines):
            if any(re.search(r"\bebit\b", x.label) and _same(y, [x, lines[k - 1]]) for x in lines[max(0, k - 6): k - 1]):
                return y, "operating result and financial result, no income tax"
    return None


REVENUE = re.compile(r"^(?:(?:total|group|net|sales|consolidated) )?(?:revenues?|sales)(?: from contracts with customers)?$|^(?:konzern-?)?(?:umsatzerlöse|umsatz)(?:,? gesamt)?$|"
                     r"^(?:konzern)umsatz$|^net turnover$")
# insurers print insurance revenue (IFRS 17), property companies their rents, as the first line
INSURANCE = re.compile(r"^(?:re)?insurance revenue(?: from insurance contracts issued)?(?: \(gross\))?$|^(?:rück)?versicherungsumsatz(?: \(brutto\))?(?: aus ausgestellten versicherungsverträgen)?$")
# "versicherungstechnische Erträge" is also a name of the older rules: only where less the expenses and the result of reinsurance
# it is the insurance service result printed (Allianz)
INSURANCE_DE = re.compile(r"^versicherungstechnische erträge$")
RELATED = re.compile(r"^(?:revenues?|sales) (?:from|with) (?:contracts with )?related parties$")
RENTS = re.compile(r"^(?:umsatzerlöse|umsätze|erlöse) aus (?:der )?vermietung(?: und verpachtung)?$|^revenue from property letting$")
OTHER_SALES = re.compile(r"^(?:umsatzerlöse|umsätze|erlöse) (?:aus|mit)\b|^(?:revenues?|income) from (?:the )?(?:property|sale|services|rental|letting)", re.I)
BANK = re.compile(r"^zinsüberschuss und zinsunabhängige erträge insgesamt$|^total net interest and noninterest income$|^(?:total )?net interest and noninterest income$")


def rents_are_a_part(lines: list[Line]) -> bool:
    """The statement opens with rents and goes on with other sales (property sales, services: TAG Immobilien): no row is revenue. Pure."""
    rows = [x for x in lines if OTHER_SALES.match(x.full) and x.cur > 0]
    return bool(lines) and any(RENTS.match(x.label) for x in lines[:4]) and any(not RENTS.match(x.label) for x in rows)


def revenue(lines: list[Line], proven: bool) -> tuple[Line, str] | None:
    """Revenue with the proof; proven: the net income of this statement is. Pure."""
    for k, y in enumerate(lines):
        if REVENUE.match(y.label) and _big(y) and y.cur > 0:
            for c in lines[k + 1: k + 5]:
                for g in lines[k + 2: k + 7]:
                    if g is not c and re.search(r"gross|brutto", g.full) and re.search(r"cost|kosten|aufwend", c.full) and (
                            _same(g, [y, c]) or _same(g, [y, c], [1, -1])):
                        return y, "gross profit and cost of sales"
            # two rows of revenue, customers and related parties, no row between them and the cost (IONOS 2021)
            if k + 3 < len(lines) and y.label.endswith("contracts with customers") and RELATED.match(lines[k + 1].label):
                b, c, g = lines[k + 1: k + 4]
                if re.search(r"cost|kosten|aufwend", c.label) and re.search(r"^(?:gross|brutto)", g.label) and b.prev is not None and y.prev is not None and _same(g, [y, b, c]):
                    return replace(y, label="revenue", full="revenue", cur=y.cur + b.cur, prev=y.prev + b.prev), \
                        "revenue with customers and with related parties: less cost of sales they are the gross profit"
    if proven:
        lines = [x for x in lines if not (x.dec == 0 and 1990 <= x.cur <= 2049 and x.prev is not None and abs(x.cur - x.prev) == 1)]  # a column header
        if not lines:
            return None
        y = lines[0]
        if INSURANCE_DE.match(y.label) and _big(y) and y.cur > 0 and any(
                lines[n].label == "versicherungstechnisches ergebnis" and _same(lines[n], lines[:n]) for n in (2, 3, 4) if n < len(lines)):
            return y, "insurance revenue: less expenses and the result of reinsurance it is the insurance service result"
        if lent := lender_income(lines):
            return lent
        for k, y in enumerate(lines[:4]):
            if _big(y) and y.cur > 0:
                if any(re.search(r"^(?:gross|brutto)", z.label) for z in lines[k:]):
                    break  # it prints a gross profit, and this row does not lead to it (IONOS 2021: two rows of revenue)
                if REVENUE.match(y.label) and not any(REVENUE.match(z.label) and abs(z.cur) > y.cur for z in lines[:8]):
                    return y, "first row of the group income statement"
                if k == 0 and (INSURANCE.match(y.label) or RENTS.match(y.label) and not rents_are_a_part(lines)):
                    return y, "first row of the group income statement"
        for k, y in enumerate(lines[:24]):
            if BANK.match(y.label) and _big(y) and y.cur > 0 and (k < 12 or _before_costs(lines, k)):
                return y, "printed total of a bank's income"
    return None


_COST_TOTAL = re.compile(r"^(?:zinsunabhängige aufwendungen insgesamt|total noninterest expenses?)$")


def _before_costs(lines: list[Line], k: int) -> bool:
    """Row k less the printed total of expenses is the profit before tax (DWS). Pure."""
    for c in range(k + 1, min(k + 8, len(lines) - 1)):
        if _COST_TOTAL.match(lines[c].label):
            return bool(PBT.search(lines[c + 1].label)) and _same(lines[c + 1], [lines[k], lines[c]], [1, -1])
    return False


def without_gross(rows: list[Line]) -> list[Line]:
    """The rows less an income and an expense the next row nets (fee income, fee expenses, net fee income: ProCredit). Pure."""
    out: list[Line] = []
    for x in rows:
        if len(out) >= 2 and x.label.startswith(("net ", "provisionsüberschuss")) and (_same(x, out[-2:], [1, -1]) or _same(x, out[-2:])):
            del out[-2:]
        out.append(x)
    return out


NET_INTEREST = re.compile(r"^(?:net interest income|zinsüberschuss|zinsergebnis)$")
_AT_COST = re.compile(r"(?:zu fortgeführten anschaffungskosten|(?:measured )?at amortised costs?)")  # a way to measure, no cost
INCOME_TOTAL = re.compile(r"^(?:total )?(?:operating income|income from operating business)$|^operative erträge(?: insgesamt)?$|^operativer ertrag$")
RISK_OR_COST = re.compile(r"risiko|risk|schadens|claims|credit loss|impairment|wertminderung|wertberichtigung|aufwand|aufwend|expenses|kosten|costs")


def lender_income(lines: list[Line]) -> tuple[Line, str] | None:
    """A lender's income: the printed total that net interest income and the rows after it add up to, before any cost or risk
    provision (grenke 2025). Where the risk provision is taken off first (grenke 2023), the total is no income. Pure."""
    a = next((i for i, x in enumerate(lines[:6]) if NET_INTEREST.match(x.label)), None)
    if a is None:
        return None
    for k in range(a + 2, min(a + 12, len(lines))):
        rows = without_gross(lines[a:k])
        if INCOME_TOTAL.match(lines[k].label) and len(rows) < k - a and _big(lines[k]) and _same(lines[k], rows) and not any(
                RISK_OR_COST.search(_AT_COST.sub("", x.full)) for x in rows):
            return lines[k], "a lender's income: net interest income and the rows after it add up to it"
    for k in range(a + 2, min(a + 10, len(lines))):
        rows = lines[a:k]
        if any(RISK_OR_COST.search(x.full) for x in rows):
            return None
        if INCOME_TOTAL.match(lines[k].label) and _big(lines[k]) and _same(lines[k], rows):
            return lines[k], "a lender's income: net interest income and the rows after it add up to it"
    return None


_RISK_ROW = re.compile(r"risikovorsorge|wertberichtigung auf finanzielle|risk provisioning|allowances on financial assets|impairment on financial assets")
_OF_WHICH = re.compile(r"^(?:darunter|davon|thereof|of which)\b")
_INCOME_LINE = re.compile(r"^\W*(?:operative erträge|operating income)\b", re.I)


def before_provisions(lines: list[Line], md: str) -> tuple[Line, str] | None:
    """A lender's income when its income statement prints no total of it: "Operative Erträge" of the report's own tables, taken only
    when both years' amounts stand beside each other in one row and equal net interest income and the rows after it down to the
    risk provision (pbb). Pure."""
    lines = lines[next((i for i, x in enumerate(lines[:6]) if NET_INTEREST.match(x.label)), len(lines)):]  # page headers read as rows
    end = next((i for i, x in enumerate(lines) if _RISK_ROW.search(x.full)), None)
    if end is None or end < 4:
        return None
    rows = [x for x in lines[:end] if not _OF_WHICH.match(x.full)]
    if len(rows) < 4 or any(x.prev is None for x in rows):
        return None
    cur, prev = sum(x.cur for x in rows), sum(x.prev for x in rows)
    for no, t in split_pages(md).items():
        for raw in t.splitlines():
            if not _INCOME_LINE.match(raw):
                continue
            tail = [to_number(x, True) for x in _tail(_SIGN.sub("-", raw.strip()))[1] if re.fullmatch(r"-?\d{1,3}(?:[.,]\d{3})*", x)]
            if len(tail) == 2 and None not in tail and all(abs(v) >= 100 for v in tail) and abs(tail[0] - cur) <= 1.01 and abs(tail[1] - prev) <= 1.01:
                return Line("operating income", "operating income", tail[0], tail[1], no, 0), \
                    f"operating income printed on page {no}: net interest income and the rows before the risk provision add up to it"
    return None


_SALES_ROW = re.compile(r"^(?:umsatzerlöse|revenues?)(?: (?:aus|from)\b|$)")
_OTHER_ROW = re.compile(r"^(?:andere umsatzerlöse|other revenues?)\b")
_TOTAL_ROW = re.compile(r"^\W*(?:umsatzerlöse|revenues?)\s+(?=[\d–-])", re.I)


def property_revenue(lines: list[Line], md: str) -> tuple[Line, str] | None:
    """Revenue of a property company whose income statement prints rents and other sales but no total of them: the group total of
    the segment report's "Umsatzerlöse", taken only when its segments add up to it and it equals the revenue rows of the income
    statement, in both years (Vonovia). Pure."""
    if len(lines) < 4 or not RENTS.match(lines[0].label) or not _OTHER_ROW.match(lines[1].full):
        return None
    sub = lines[2]
    if not _SALES_ROW.match(sub.label) or not _same(sub, lines[:2]):
        return None
    rows = [sub] + [x for x in lines[3:] if _SALES_ROW.match(x.full) and x.cur > 0]
    if len(rows) < 2 or any(x.prev is None for x in rows):
        return None
    want = (sum(x.cur for x in rows), sum(x.prev for x in rows))
    for no, t in split_pages(md).items():
        totals: list[float] = []
        dc = detect_decimal_comma(t)
        for raw in t.splitlines():
            if not _TOTAL_ROW.match(raw):
                continue
            nums = [0.0 if DASH.match(x) else to_number(x, dc) for x in _tail(raw.strip())[1]]
            if len(nums) >= 4 and None not in nums and abs(sum(nums[:-1]) - nums[-1]) <= 0.51 * len(nums) * 10.0 ** -sub.dec:
                totals.append(nums[-1])
        hit = [next((v for v in totals if _close(v, w, len(rows), sub.dec)), None) for w in want]
        if None not in hit:
            return Line("revenue", "revenue", hit[0], hit[1], no, sub.dec), \
                "group revenue of the segment report: its segments and the revenue rows of the income statement add up to it"
    return None


_SALES_KIND = re.compile(r"^(?:rental income|revenues? from (?:the )?(?:rental|letting|sale of real estate|services)|umsätze aus (?:vermietung|verkauf von immobilien|dienstleistungen))$")
_SEGMENT_SALES = re.compile(r"^\W*(?:segment revenues?|segmentumsatzerlöse)\b\s*", re.I)


def property_total(lines: list[Line], md: str, fy: int) -> tuple[Line, str] | None:
    """Revenue of a property company whose income statement prints its kinds of sales each with a result of its own and no total:
    the sum of these rows, taken only when a segment report whose segments add up prints the same total for both years, to one
    ten-thousandth (TAG: the new form of the segment report; the old one leaves recharged costs out and proves nothing). Pure."""
    lines = [x for x in lines if not (x.dec == 0 and 1990 <= x.cur <= 2049 and x.prev is not None and abs(x.cur - x.prev) == 1)]  # a column header
    rows = []
    for k, x in enumerate(lines[:16]):
        if _SALES_KIND.match(x.label) and x.cur > 0 and x.prev is not None:
            if not any(_same(lines[j], lines[k: j]) and re.search(r"result|income|ergebnis", lines[j].label) for j in (k + 2, k + 3) if j < len(lines)):
                return None  # the row does not open a block that adds up
            rows.append(x)
    if len(rows) != 3 or rows[0] is not lines[0]:
        return None
    cur, prev = sum(x.cur for x in rows), sum(x.prev for x in rows)
    for no, t in split_pages(md).items():
        if not re.search(r"segment", t, re.I):
            continue
        dc = detect_decimal_comma(t)
        got: dict[int, float] = {}
        inside = False
        for raw in t.splitlines():
            head = _SEGMENT_SALES.match(raw)
            line = raw[head.end():] if head else raw
            m = re.match(r"^\s*(20\d\d)\s+(?=[\d–-])", line)
            inside = bool(head) or inside and bool(m)
            if not (inside and m):
                continue
            v = _row_values(line[m.end():], dc)
            if len(v) >= 3 and None not in v and abs(sum(v[:-1]) - v[-1]) <= 0.51 * len(v):
                got.setdefault(int(m.group(1)), v[-1])
        if all(y in got and abs(got[y] - w) <= max(1.01, 1e-4 * w) for y, w in ((fy, cur), (fy - 1, prev))):
            return replace(rows[0], label="revenue", full="revenue", cur=cur, prev=prev), \
                f"group revenue of the segment report on page {no}: the kinds of sales of the income statement add up to it"
    return None


_COSTS = re.compile(r"^(?:operating expenses|verwaltungsaufwendungen)$")
_RISK = re.compile(r"^(?:risk result|risikoergebnis)$")
_BEFORE_RISK = re.compile(r"^\W*(?:income before risk result|erträge vor risikoergebnis)\b", re.I)


def before_risk(lines: list[Line], md: str) -> tuple[Line, str] | None:
    """A bank's income when its income statement prints no total of it: "Income before risk result" of the segment report, taken
    only when it equals profit before tax plus the expenses between (operating expenses to profit before tax) less the risk
    result, in both years (Commerzbank). Pure."""
    c = next((i for i, x in enumerate(lines) if _COSTS.match(x.label)), None)
    risk = next((x for x in lines if _RISK.match(x.label)), None)
    if c is None or risk is None or risk.prev is None:
        return None
    p = next((i for i in range(c + 1, min(c + 8, len(lines))) if PBT.search(lines[i].label)), None)
    if p is None or any(x.prev is None for x in lines[c: p + 1]):
        return None
    cur = lines[p].cur + sum(x.cur for x in lines[c:p]) - risk.cur
    prev = lines[p].prev + sum(x.prev for x in lines[c:p]) - risk.prev
    printed: set[float] = set()
    for raw in _DETACHED.sub(".", md).splitlines():
        if _BEFORE_RISK.match(raw):
            for m in re.finditer(r"(?<![\d.,])\d{1,3}(?:[ .,]\d{3})+(?![\d.,])", raw):
                printed.add(float(re.sub(r"\D", "", m.group(0))))
            # "5 269 4 685 12,5": blank-grouped amounts beside each other
            t = re.findall(r"\d+(?:,\d)?", raw)
            printed |= {float(a + b) for a, b in zip(t, t[1:]) if re.fullmatch(r"\d{1,3}", a) and re.fullmatch(r"\d{3}", b)}
    hit = lambda v: next((x for x in printed if abs(x - v) <= 2), None)  # noqa: E731
    if hit(cur) is None or hit(prev) is None:
        return None
    return Line("income before risk result", "income before risk result", hit(cur), hit(prev), lines[c].page, 0), \
        "income before risk result: profit before tax, expenses and risk result add up to it"


# ───────────────────────── swapped columns ─────────────────────────

def printed_order(text: str, label: str, cur: float, prev: float) -> bool | None:
    """True when the page prints cur directly before prev in a row of that name, False when after it, else None. Pure."""
    text = _DETACHED.sub(".", text)
    dc = detect_decimal_comma(text)
    if not re.search(r"\d{1,3}[.,]\d{3}\b", text):
        dc = len(re.findall(r"\d,\d{1,2}\b", text)) > len(re.findall(r"\d\.\d{1,2}\b", text))
    key = re.sub(r"[^a-zäöüß]", "", label.lower())[-14:]
    if len(key) < 4:
        return None
    same = lambda x, y: abs(x - y) <= 1e-6 * max(1.0, abs(y))  # noqa: E731
    for raw in text.splitlines():
        for v in (_SIGN.sub("-", raw), raw):
            lab, tail = _tail(v)
            if key not in re.sub(r"[^a-zäöüß]", "", lab.lower()):
                continue
            nums = [0.0 if DASH.match(t) else to_number(t, dc) for t in tail]
            for a, b in zip(nums, nums[1:]):
                if a is None or b is None:
                    continue
                if same(a, cur) and same(b, prev):
                    return True
                if same(b, cur) and same(a, prev):
                    return False
    return None


def swapped_pages(rows: list[dict], pages: dict[int, str], fy: int) -> list[tuple[str, int]]:
    """(statement, page) whose stored columns stand under the wrong year: most rows of the page contradict its column header.
    The period in a title ("1 October 2024 to 30 September 2025") read as the header, a header on two lines. rows: statement,
    page, label, cur, prev (printed units). Pure."""
    votes: dict[tuple[str, int], list[bool]] = {}
    order: dict[int, bool | None] = {}
    for r in rows:
        t = pages.get(r["page"])
        if not t or r["cur"] is None or r["prev"] is None or abs(r["cur"]) < 10 or r["cur"] == r["prev"]:
            continue
        if r["page"] not in order:
            order[r["page"]] = current_first(t, fy)
        if order[r["page"]] is None:
            continue
        o = printed_order(t, r["label"], r["cur"], r["prev"])
        if o is not None:
            votes.setdefault((r["statement"], r["page"]), []).append(o == order[r["page"]])
    return [k for k, v in votes.items() if len(v) >= 3 and v.count(False) > 0.8 * len(v)]


def columns_swapped(conn, filing_id) -> str | None:
    """Why a report's stored statements stand under the wrong years, None if they do not."""
    f = conn.execute("""select f.fiscal_year as fy, ft.storage_key from filings f join filing_texts ft on ft.filing_id = f.id and ft.is_current
                        where f.id = %s""", (filing_id,)).fetchone()
    if not f or not f["fy"]:
        return None
    rows = [{**r, "cur": r["cur"] / r["scale"] if r["cur"] is not None else None, "prev": r["prev"] / r["scale"] if r["prev"] is not None else None}
            for r in conn.execute(
        """select r.statement, r.scale::float8 as scale, l.label, l.source_page as page, (l."values" ->> %s)::float8 as cur, (l."values" ->> %s)::float8 as prev
           from statement_lines l join statement_roles r on r.id = l.role_id
           where r.filing_id = %s and r.source = 'pdf' and r.statement in ('IS', 'BS') and r.scale > 0""",
        (f"{f['fy']}-FY", f"{f['fy'] - 1}-FY", filing_id)).fetchall()]
    if not rows:
        return None
    try:
        pages = split_pages(read_text(f["storage_key"]))
    except OSError:
        return None
    bad = swapped_pages(rows, pages, f["fy"])
    return f"columns under the wrong year on {', '.join(f'{st} page {p}' for st, p in bad)}" if bad else None


# ───────────────────────── lost minus signs ─────────────────────────

SIGNED = ("net_income", "net_income_parent", "profit_before_tax", "operating_income")


def parent_accounts(conn, filing_id) -> bool:
    """The document is the parent company's accounts by its own title (Aroundtown 2022: "Solo Accounts")."""
    f = conn.execute("""select ft.storage_key, d.original_name from filings f join filing_texts ft on ft.filing_id = f.id and ft.is_current
                        join filing_documents d on d.filing_id = f.id and d.role = 'main' where f.id = %s limit 1""", (filing_id,)).fetchone()
    if not f:
        return False
    if re.search(r"solo[ _-]?accounts", f["original_name"] or "", re.I):
        return True
    try:
        pages = split_pages(read_text(f["storage_key"]))
    except OSError:
        return False
    head = "\n".join(pages.get(n, "") for n in (1, 2))[:2500]
    # a company without subsidiaries reports its own IFRS accounts (HAMBORNER): no group statements anywhere
    return bool(SOLO.search(head)) and not GROUP_REPORT.search(head) and group_statements(pages)


def printed_negative(text: str, value: float) -> bool:
    """Every print of the amount on the page is negative, and there is at least one. Pure."""
    from app.verify_figures import NUM as ANY, prints

    neg = pos = 0
    for line in _DETACHED.sub(".", text).splitlines():
        for m in ANY.finditer(line):
            tok = m.group(0)
            if len(re.sub(r"\D", "", tok)) < 3 or not prints(tok, value):
                continue
            if re.match(r"\s*[(–−-]", tok) or re.search(r"[–−-]\s?$", line[max(0, m.start() - 2): m.start()]):
                neg += 1
            else:
                pos += 1
    return neg > 0 and pos == 0


def fix_signs(conn, slug: str | None = None, apply: bool = False) -> list[dict]:
    """Profits stored as positive although their page prints them only as a loss (Krones 2020: a thin space or dash the table
    reader dropped). The old row keeps known_to and the flag 'implausible'; the corrected row keeps filing, page and date."""
    rows = conn.execute(
        """select v.id, c.slug, v.line_item_code as code, v.fiscal_year as fy, v.value::float8 as value, v.source_page as page, ft.storage_key
           from financial_values v join companies c on c.id = v.company_id and (%s::text is null or c.slug = %s)
           join filing_texts ft on ft.filing_id = v.source_filing_id and ft.is_current
           where v.known_to is null and v.fiscal_period = 'FY' and v.method = 'pdf_table' and v.value > 0 and v.source_page is not null
             and v.line_item_code = any(%s) order by ft.storage_key""", (slug, slug, list(SIGNED))).fetchall()
    conn.commit()
    out, key, pages = [], None, {}
    for r in rows:
        if r["storage_key"] != key:
            key = r["storage_key"]
            try:
                pages = split_pages(read_text(key))
            except OSError:
                pages = {}
        if not printed_negative(pages.get(r["page"], ""), r["value"]):
            continue
        out.append({**r, "value": -r["value"], "why": "the page prints it only as a loss"})
        if apply:
            conn.execute("""update financial_values set known_to = now(), qc_flags = array(select distinct x from unnest(qc_flags || 'implausible'::text) x)
                            where id = %s""", (r["id"],))
            conn.execute(
                """insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_start, period_end, value, currency, accounting_standard,
                       consolidation, source_filing_id, source_page, method, mapping_version, is_restated, known_from, confidence)
                   select company_id, line_item_code, fiscal_year, fiscal_period, period_start, period_end, -value, currency, accounting_standard,
                       consolidation, source_filing_id, source_page, method, %s, is_restated, known_from, 0.9 from financial_values where id = %s""",
                (MAPPING_VERSION, r["id"]))
    if apply:
        conn.commit()
    return out


# ───────────────────────── reports ─────────────────────────

_PERIOD_START = re.compile(r"\b(?:\d{1,2}\.?\s?(?:[A-Za-zäÄ]{3,9}\.?,?|\d{1,2}\.)|\d{1,2}\s?/\s?\d{1,2}\s?/|[A-Za-z]{3,9}\.?\s\d{1,2},)\s?(?:19|20)\d\d\s*(?:to|bis|until|through|–|-)(?=\s|\d|$)", re.I)
# a subtitle that names one date or period ("zum 31. Dezember 2025", "for the year ended 30 September 2025") heads no column
_SUBTITLE = re.compile(r"^(?:[\w&.,() -]{0,60}\s)?(?:für (?:die zeit|den zeitraum|das)|for the|vom|zum|as (?:at|of)|year ended)\b[^|]{0,80}$", re.I)
_RANGE = re.compile(r"\b(20\d\d)\s?/\s?(?:20)?(\d\d)\b")
_DATE = re.compile(r"\b\d{1,2}\s?[./]\s?\d{1,2}\s?[./]\s?(?=(?:19|20)\d\d)")
_AMOUNTS = re.compile(r"(?<![\w.,])[(–−-]?\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?(?![\w.])|(?<![\w.,])\d+[.,]\d(?![\w.,])")


def header_lines(text: str, last: int = 10) -> list[str]:
    """The last lines above the first row of amounts: the column header, without a subtitle naming one date. Pure."""
    head = []
    for x in _DETACHED.sub(".", text).splitlines():
        x = x.strip()
        if not x:
            continue
        bare = re.sub(r"\b\d{1,2}\.\d{1,2}\.?(?=\s*[–-]|\s*$)", " ", _DATE.sub(" ", _PERIOD_START.sub(" ", x + " ")))
        if len(_AMOUNTS.findall(bare)) >= 2 and len(_tail(_SIGN.sub("-", bare.strip()))[1]) >= 2:
            break  # the first row of values (a sentence with two amounts is none: it does not end in them)
        if _SUBTITLE.match(x) and not re.search(r"\b(?:19|20)\d\d\b.*\b(?:19|20)\d\d\b", _PERIOD_START.sub(" ", x + " ")):
            continue
        head.append(x)
    return head[-last:]  # menus and contents stand above the header


_EXTRA = re.compile(r"change|veränderung|abweichung|%|[∆δ]|\+\s?/\s?[–−-]|angepasst|adjusted|restated", re.I)


def extra_columns(text: str, fy: int) -> tuple[int, ...]:
    """How many columns may stand right of the two years, the likeliest first: more than none only when the header shows a change
    column, a third date, or the notes after the years. The note number left of the amounts is no column of amounts
    (thyssenkrupp 2024: "14 32.603 29.333"). Pure."""
    # "2022 / 2023" is one column, and the year in the report's own name none (thyssenkrupp 2024)
    blob = re.sub(r"(?:geschäftsbericht|annual report)\s+(?:19|20)\d\d(?:\s?/\s?\d{2,4})?", " ", " ".join(header_lines(text)), flags=re.I)
    blob = re.sub(r"\b(20\d\d)\s/\s20\d\d\b", r"\1", blob)
    years = re.findall(r"(?<![\d.,])(?:19|20)\d\d", _PERIOD_START.sub(" ", blob + " "))
    after = re.split(r"(?:19|20)\d\d", blob)[-1]
    if _EXTRA.search(blob) or len(years) >= 3 or re.search(r"anhang|notes?\b|erläuterung|textziffer", after, re.I):
        # change, change in % and an opening balance after the two years (Munich Re 2023)
        return (2, 1, 0, 3) if len(re.findall(r"(?:19|20)\d\d(?!\d)|prev(?:ious|\.) year|vorjahr", blob, re.I)) >= 3 and "%" in blob else (2, 1, 0)
    return (0,)


def current_first(text: str, fy: int, last: int = 10) -> bool | None:
    """The report's own year heads the first value column; None when the column header above the first rows does not name
    the year and the year before it (a report filed under the wrong year: nothing is read). Years count in print order, the
    end of a period counts ("1 Oct 2022 to 30 Sep 2023"). Pure."""
    blob = " ".join(header_lines(text, last))
    blob = _DATE.sub(" ", _PERIOD_START.sub(" ", blob + " "))
    blob = _RANGE.sub(lambda m: f"20{m.group(2)}" if int(m.group(2)) == (int(m.group(1)) + 1) % 100 else m.group(0), blob)
    if re.search(rf"\b{fy}\b.{{0,60}}(?:prev(?:ious|\.) year|vorjahr)", blob, re.I) and not re.search(rf"\b{fy - 1}\b", blob):
        return True
    ys = [int(y) for y in re.findall(r"(?<![\d.,])((?:19|20)\d\d)\d{0,2}(?![\d.,]\d|\d)", blob)]
    pairs = [(a, b) for a, b in zip(ys, ys[1:]) if a != b]
    if not pairs:
        return None
    if len(ys) >= 4 and ys[-4:-2] == ys[-2:] and ys[-1] != ys[-2]:
        pairs = [(ys[-4], ys[-3])]  # the same two years per segment: the group's come first
    if ys[-3:] == [fy - 1, fy - 1, fy]:
        return None  # "2021 2021" above "2022" (Siemens Healthineers): the order in print is not the order of the columns
    a, b = next(((a, b) for a, b in reversed(pairs) if {a, b} == {fy, fy - 1}), (0, 0))
    if not a or max(ys) > fy:
        return None
    return a == fy


_HEADER_ROW = re.compile(r"^(?:in )?(?:(?:mio|tsd|mrd)\.? ?(?:€|eur)|t€|teur|€k|€m|€ ?(?:million|thousand)) (?:(?:anhang|notes?) )?(?:\d\d\.\d\d\.)?(20\d\d) (?:\d\d\.\d\d\.)?(20\d\d)$", re.I)


def header_below(text: str, fy: int) -> bool | None:
    """The column header printed under the table ("in Mio € Anhang 2025 2024" as the last line, DWS 2025): every such line of the
    page names the report's year and the year before it, in the same order. Pure."""
    found = {(int(m.group(1)), int(m.group(2))) for x in text.splitlines() if (m := _HEADER_ROW.match(re.sub(r"\s+", " ", x).strip()))}
    if len(found) != 1:
        return None
    pair = found.pop()
    return pair[0] == fy if set(pair) == {fy, fy - 1} else None


def read_pages(texts: dict[int, str], fy: int, statement: str, unit: int | None, md: str = "", prior: bool = False) -> dict[str, tuple[float, int, str]]:
    """{item: (amount in EUR, page, proof)} of one statement printed on the given pages (in order); prior: the comparative
    column's amount. Pure."""
    texts = {n: footnote_digits(_DETACHED.sub(".", unjoined(t))) for n, t in texts.items()}  # else the parts of "29�772" look like blank-grouped thousands
    if not texts or any(SHORT_YEAR.search(t) or OTHER_CURRENCY.search(t[:600]) for t in texts.values()):
        return {}
    # the unit the accepted table reading found, else the one the pages state
    unit = unit or unit_of(list(texts.values()))
    if not unit:
        return {}
    heads = next(iter(texts.values()))
    if blanks := spaced_thousands(heads):
        heads = re.sub(r"(?<![\d.,])(\d{1,3}) (?=\d{3}(?![\d.,]))", r"\1.", heads)  # so that the first row of amounts ends the header
    first = current_first(heads, fy)
    if first is None:  # dates on lines of their own, long section headings before the first row (PNE 2025)
        first = current_first(heads, fy, 18)
    if first is None:
        first = header_below(heads, fy)
    if first is None:
        return {}
    # columns may follow the two years; with an opening balance two readings can both add up: the leftmost pair is the report's
    extra = extra_columns(heads, fy)
    if blanks:  # digit groups can be joined only when the number of columns is known
        extra = (1,) if len(extra) > 1 else (0,)
    for skip in extra:
        lines = [ln for n, t in texts.items() for ln in page_lines(t, n, skip, first)]
        if statement == "BS":
            got = balance(lines)
        else:
            lines = income_part(lines)
            got = {}
            if ni := result(lines):
                got["net_income"] = ni
            if rev := revenue(lines, "net_income" in got):
                got["revenue"] = rev
            elif rev := before_risk(lines, md):
                got["revenue"] = rev
            elif rev := before_provisions(lines, md) or ("net_income" in got and (property_revenue(lines, md) or property_total(lines, md, fy))):
                got["revenue"] = rev
        got = {k: (ln, why) for k, (ln, why) in got.items() if not ln.left}
        if prior:
            got = {k: (ln, why) for k, (ln, why) in got.items() if ln.prev is not None}
        if got:
            return {k: ((ln.prev if prior else ln.cur) * unit, ln.page, why) for k, (ln, why) in got.items()}
    return {}


def income_part(lines: list[Line]) -> list[Line]:
    """The rows from revenue on when the page prints the statement of comprehensive income first (Vossloh). Pure."""
    for i, y in enumerate(lines):
        if REVENUE.match(y.label) and i and any(re.search(r"gesamtergebnis|comprehensive", x.label) for x in lines[:i]):
            return lines[i:]
    return lines


def candidates(pages: dict[int, str], cfg: dict | None) -> list[tuple[str, list[int]]]:
    """(statement, pages) to try: the page map's, then the titled group statements. Parent-company pages never."""
    out: list[tuple[str, list[int]]] = []
    for st in ("IS", "BS"):
        own = [real_page(n, bool((cfg or {}).get("halves"))) for n in (cfg or {}).get(st, [])]
        tries: list[list[int]] = [own] if own else []
        if own:
            tries.append(own + [own[-1] + 1])
        for n, t in pages.items():
            if multi_year(t) or not (title_line(t, st) or st == "IS" and title_line(t, "CI")):
                continue
            if not any(_GROUP_WORD.search(x) and title_line(x, st if title_line(t, st) else "CI") for x in t.splitlines()[:20]):
                continue  # the title itself names the group: a table of the management report or of the parent does not
            if re.search(r"lagebericht|management report|\bhgb\b", t[:250].lower()) and not re.search(r"konzernabschluss|consolidated financial statements", t[:400].lower()):
                continue
            tries += [[n], [n, n + 1]]
        for n, t in pages.items():
            # a title without the group's name ("Gewinn-und-Verlust-Rechnung", Commerzbank): only where the page prints the minorities
            # only a group has
            if [n] not in tries and title_line(t, st) and not multi_year(t) and NCI.search(t.lower()) and not any(
                    re.search(r"lagebericht|management report|\bhgb\b", x.lower()) for x in t.splitlines()[:12] if len(x) < 60):  # a longer line is a menu
                tries += [[n], [n, n + 1]]
        if st == "IS":
            # the title printed under the table, with the group's name (Befesa 2021, SCHOTT Pharma 2023)
            for n, t in pages.items():
                foot = [x for x in t.strip().splitlines() if x.strip()][-12:]
                if [n] not in tries and not multi_year(t) and any(len(x) < 60 and _GROUP_WORD.search(x) and title_line(x, "IS") for x in foot):
                    tries += [[n]]
        for tr in tries:
            tr = [n for n in dict.fromkeys(tr) if n in pages]
            if tr and (st, tr) not in out and not any(wrong_page(pages[n]) for n in tr):
                out.append((st, tr))
    return out


_FULL_YEAR = re.compile(r"\b0?1\.\s?0?1\.\s?[–-]\s?31\.\s?12\.")


def full_years(pages: dict[int, str], cfg: dict | None) -> bool:
    """Both columns of the mapped income statement are headed by a full calendar year ("1.1.-31.12. 1.1.-31.12.", Hannover Re): a
    short year named elsewhere in the report is a subsidiary's. Pure."""
    halves = bool((cfg or {}).get("halves"))
    for n in (cfg or {}).get("IS", []):
        head = " ".join(pages.get(real_page(n, halves), "").split()[:80])
        if len(re.findall(r"\b(?:january|januar)\s*[–-]\s*(?:december|dezember)\b", head, re.I)) == 2:
            return True  # "2023 Januar - Dezember 2022 Januar - Dezember" (IONOS 2023)
        for x in pages.get(real_page(n, halves), "").splitlines()[:25]:
            if len(_FULL_YEAR.findall(x)) == 2:
                return True
    return False


def group_statements(pages: dict[int, str]) -> bool:
    """The document prints group statements anywhere; a company without subsidiaries has none (HAMBORNER). Pure."""
    return any(re.search(r"konzernbilanz|consolidated (?:balance sheet|statement of financial position)", t[:400], re.I) for t in pages.values())


def read_report(md: str, fy: int, cfg: dict | None, missing: set[str], unit: int | None = None, prior: bool = False, short: bool = False) -> dict[str, tuple[float, int, str]]:
    """The missing key figures of a report's own year, with prior of the year before it. A figure found on several candidate pages with different amounts is
    left out. short: the year before may be a short one (its amounts are only compared, not stored). Pure."""
    raw = split_pages(md)
    pages = without_navigation(raw)  # menus name every statement on every page (Stabilus)
    if SOLO.search("\n".join(pages.get(n, "") for n in (1, 2, 3))[:3000]) and not GROUP_REPORT.search(
            "\n".join(pages.get(n, "") for n in (1, 2, 3))[:3000]) and group_statements(raw):
        return {}
    # units stand on a line of their own on every page and look like a menu (RTL): taken from the page as printed
    if INTERIM.search("\n".join(raw.get(n, "") for n in (1, 2))[:1500]) or prior and not short and SHORT_YEAR.search(md) and not full_years(pages, cfg):
        return {}  # a half-year report filed as an annual one (KWS 2021); a year of seven months beside a full one (HELLA 2022)
    unit = unit or unit_of([raw[n] for st in ("IS", "BS") for n in (cfg or {}).get(st, []) if n in raw])
    found: dict[str, tuple[float, int, str]] = {}
    for st, nums in candidates(pages, cfg):
        want = missing & ({"total_assets", "total_equity"} if st == "BS" else {"revenue", "net_income"})
        if not want - found.keys():
            continue
        for k, v in read_pages({n: pages[n] for n in nums}, fy, st, unit or unit_of([raw[n] for n in nums]), md, prior).items():
            if k in want and k not in found:
                found[k] = v
    return near_statements(found, cfg)


_EQ_CHANGES = re.compile(r"eigenkapitalveränderungsrechnung|eigenkapitalspiegel|changes in (?:shareholders['’] )?equity", re.I)
_TOTAL_COLUMN = re.compile(r"(?:eigenkapital\s+insgesamt|total\s+equity|(?:konzern|gesamt)eigenkapital)\s*\d?\s*$", re.I)
_ASSETS_ROW = re.compile(r"^(?:aktiva|summe der aktiva|bilanzsumme|total assets|assets)\d?$", re.I)


def _row_values(line: str, dc: bool) -> list[float | None]:
    return [0.0 if DASH.match(t) else to_number(t, dc) for t in _tail(line.strip())[1]]


def two_years_back(md: str, fy: int, known: dict[int, dict[str, float]], unit: float) -> dict[str, tuple[float, int, str]]:
    """Total equity and total assets of the year before the comparative one, from a report that prints three years. known: the
    balance sheet figures of fy and fy - 1 in EUR. Pure.

    total equity: the balance at that year's end in the statement of changes in equity (its last column, named as the total), the
    sum of the columns before it, where the statement's balances of fy and fy - 1 are the balance sheet's;
    total assets: the group column of the segment report's assets, the sum of the segments, where the same rows of fy and fy - 1
    close with the balance sheet's total. Both or neither, and equity below assets."""
    pages = split_pages(md)
    y = fy - 2
    ok = lambda v, year, code: code in known.get(year, {}) and abs(v * unit - known[year][code]) <= 1.01 * unit  # noqa: E731
    eq: dict[int, tuple[float, int]] = {}
    ta: dict[int, set[tuple[float, int]]] = {}
    named = False
    for no, t in pages.items():
        if wrong_page(t):
            continue
        dc = detect_decimal_comma(t)
        if _EQ_CHANGES.search(t[:400]):
            head: list[str] = []
            for raw in t.splitlines():
                m = re.match(r"^\s*(?:bestand|stand|balance|eigenkapital)\b.{0,25}?(?:31\.? dezember|december 31,?|31 december) (20\d\d)\s", raw, re.I)
                if not m:
                    head.append(raw)
                    continue
                named = named or bool(_TOTAL_COLUMN.search("\n".join(head[-40:]).split("\nBestand")[0].strip()))
                v = _row_values(raw[m.end():], dc)
                if len(v) < 5 or None in v:
                    continue
                # owners' equity, further parts, total: some run of the last columns before the total adds up to it
                if any(abs(sum(v[-n - 1:-1]) - v[-1]) <= 1.5 for n in (2, 3)):
                    eq.setdefault(int(m.group(1)), (v[-1], no))
        if re.search(r"segment", t[:400], re.I):
            year = None
            for raw in t.splitlines():
                if re.fullmatch(r"\s*20\d\d\s*", raw):
                    year = int(raw)  # the year a table is headed by, on a line of its own
                label, _tl = _tail(raw.strip())
                if year and _ASSETS_ROW.match(label):
                    v = _row_values(raw, dc)
                    if len(v) >= 4 and None not in v and abs(sum(v[:-1]) - v[-1]) <= 0.51 * len(v):
                        ta.setdefault(year, set()).add((v[-1], no))
    if not named or any(x not in eq or not ok(eq[x][0], x, "total_equity") for x in (fy, fy - 1)) or y not in eq:
        return {}
    if any(not ta.get(x) or any(not ok(v, x, "total_assets") for v, _n in ta[x]) for x in (fy, fy - 1)) or len({v for v, _n in ta.get(y, ())}) != 1:
        return {}
    (a, page), e = min(ta[y], key=lambda p: p[1]), eq[y]
    if not 0 < e[0] < a:
        return {}
    return {"total_equity": (e[0] * unit, e[1], f"balance at the end of {y} in the statement of changes in equity"),
            "total_assets": (a * unit, page, f"group assets of {y} in the segment report, the sum of its segments")}


# totals the statement does not print: proven by its rows, read from another page of the report
ELSEWHERE = ("group revenue of the segment report", "operating income printed on page")
MAX_PAGES = 15  # between the income statement and the balance sheet of one report


def near_statements(found: dict[str, tuple[float, int, str]], cfg: dict | None) -> dict[str, tuple[float, int, str]]:
    """Figures read far from the report's statements come from a note (associates of HeidelbergCement 2021) and are left out: the
    mapped balance sheet, else the balance sheet a figure was read from, is the anchor. Pure."""
    halves = bool((cfg or {}).get("halves"))
    anchor = [real_page(n, halves) for n in (cfg or {}).get("BS", [])] or [p for k, (_v, p, _w) in found.items() if k in ("total_assets", "total_equity")]
    if not anchor:
        return found
    return {k: v for k, v in found.items() if min(abs(v[1] - a) for a in anchor) <= MAX_PAGES or v[2].startswith(ELSEWHERE)}


def stored_rows(conn, filing_id, fy: int) -> dict[str, list[Line]]:
    """The rows app.financials_pdf.run stored for the report, per statement, in print order, as Lines in EUR."""
    out: dict[str, list[Line]] = {}
    for r in conn.execute(
            """select r.statement as st, l.label, l.source_page as page, l.section, (l."values" ->> %s)::float8 as cur, (l."values" ->> %s)::float8 as prev, r.scale
               from statement_lines l join statement_roles r on r.id = l.role_id
               where r.filing_id = %s and r.source = 'pdf' and r.statement in ('IS', 'BS') order by r.sort_order, l.line_order""",
            (f"{fy}-FY", f"{fy - 1}-FY", filing_id)).fetchall():
        if r["cur"] is None or not r["scale"]:
            continue
        s = float(r["scale"])
        label = "" if r["label"] in ("(subtotal)", r["section"]) else r["label"]
        dec = 0 if abs(r["cur"] / s - round(r["cur"] / s)) < 1e-6 else 1 if abs(r["cur"] / s * 10 - round(r["cur"] / s * 10)) < 1e-5 else 2
        lab = norm_label(label)
        out.setdefault(r["st"], []).append(Line(lab, norm_label(r["label"]) if not lab else lab, r["cur"] / s, r["prev"] / s if r["prev"] is not None else None, r["page"], dec))
    return out


def read_stored(rows: dict[str, list[Line]], scales: dict[str, float], missing: set[str]) -> dict[str, tuple[float, int, str]]:
    found = {}
    if rows.get("BS"):
        # one decimal setting per statement: the finest printed
        dec = max(x.dec for x in rows["BS"])
        for x in rows["BS"]:
            x.dec = dec
        for k, (ln, why) in balance(rows["BS"]).items():
            found[k] = (ln.cur * scales["BS"], ln.page, why)
    if rows.get("IS"):
        dec = max((x.dec for x in rows["IS"] if abs(x.cur) > 20), default=0)
        for x in rows["IS"]:
            x.dec = min(dec, x.dec) if x.dec > dec else dec
        ni = result(rows["IS"])
        if ni:
            found["net_income"] = (ni[0].cur * scales["IS"], ni[0].page, ni[1])
        if rev := revenue(rows["IS"], bool(ni)):
            found["revenue"] = (rev[0].cur * scales["IS"], rev[0].page, rev[1])
    return {k: v for k, v in found.items() if k in missing}


def unit_slip(a: float, b: float) -> bool:
    """a and b differ by a factor of about a thousand or a million: one of them was read in the wrong unit. Pure."""
    r = abs(a / b) if b else 0.0
    return any(lo < r < hi for f in (1e3, 1e6) for lo, hi in ((f / 1.6, f * 1.6), (1 / (f * 1.6), 1.6 / f)))


def agrees_here(code: str, value: float, here: dict[str, float]) -> bool:
    """Total assets that hold the equity of the same year and are not a hundred times larger. Pure."""
    eq = here.get("total_equity")
    return code == "total_assets" and eq is not None and 0 < eq <= value < 100 * eq


def fits(code: str, value: float, fy: int, years: dict[int, dict[str, float]]) -> bool:
    """The figure fits the company's other figures: the years beside it and its own total assets. Pure."""
    here = years.get(fy, {})
    ta = here.get("total_assets")
    if ta and abs(value) < ta / 1e5 and code != "net_income":
        return False  # the unit of another page
    if code in ("revenue", "total_assets") and value <= 0:
        return False
    if code == "total_equity" and ta and value > ta or code == "net_income" and ta and abs(value) > ta:
        return False
    if code == "total_assets" and here.get("total_equity") and here["total_equity"] > value:
        return False
    for y in (fy - 1, fy + 1):
        n = years.get(y, {}).get(code)
        if n is None or n == 0:
            continue
        if n == value:
            return False  # the other year's column
        if code != "net_income" and code != "total_equity" and not 1 / MAX_RATIO < value / n < MAX_RATIO:
            if unit_slip(value, n) and agrees_here(code, value, here):
                continue  # the year beside it was stored in the wrong unit (Alexanderwerk: € read as T€); this one fits its own year
            return False
        if code == "total_equity" and n > 0 and abs(value) > MAX_RATIO * n:
            return False
    sizes = [v[c] for v in years.values() for c in ("revenue", "total_assets") if v.get(c)]
    if code == "net_income" and sizes and abs(value) > max(sizes):
        return False  # the unit of another page
    return True


TODO = """
select f.id, f.company_id, c.slug, f.fiscal_year as fy, f.period_end, c.fiscal_year_end_mmdd as mmdd, d.storage_key, d.page_count, ft.storage_key as text_key,
       array(select i.code from unnest(%(key)s::text[]) as i(code) where not exists (
         select 1 from financial_values v where v.company_id = f.company_id and v.line_item_code = i.code and v.fiscal_year = f.fiscal_year
           and v.fiscal_period = 'FY' and v.consolidation = 'consolidated' and v.known_to is null)) as missing,
       (select count(distinct v.line_item_code) from financial_values v where v.company_id = f.company_id and v.fiscal_year = f.fiscal_year + 1 and v.fiscal_period = 'FY'
           and v.consolidation = 'consolidated' and v.known_to is null and v.line_item_code = any(%(key)s)) between 1 and 3 as late,
       array(select i.code from unnest(%(key)s::text[]) as i(code) where not exists (
         select 1 from financial_values v where v.company_id = f.company_id and v.line_item_code = i.code and v.fiscal_year = f.fiscal_year - 1
           and v.fiscal_period = 'FY' and v.consolidation = 'consolidated' and v.known_to is null)) as missing_prior,
       array(select v.line_item_code from financial_values v where v.company_id = f.company_id and v.source_filing_id = f.id and v.fiscal_year = f.fiscal_year
           and v.fiscal_period = 'FY' and v.consolidation = 'consolidated' and v.known_to is null and v.line_item_code = any(%(key)s)
           and v.mapping_version = %(mine)s and round(v.confidence::numeric, 2) = 0.85) as mine,
       array(select v.line_item_code from financial_values v where v.company_id = f.company_id and v.source_filing_id = f.id and v.fiscal_year = f.fiscal_year - 1
           and v.fiscal_period = 'FY' and v.consolidation = 'consolidated' and v.known_to is null and v.line_item_code = any(%(key)s)
           and v.mapping_version = %(mine)s and round(v.confidence::numeric, 2) = 0.80) as mine_prior,
       array(select v.line_item_code from financial_values v join filing_texts x on x.filing_id = v.source_filing_id and x.is_current
           where v.company_id = f.company_id and v.fiscal_year = f.fiscal_year and v.fiscal_period = 'FY' and v.consolidation = 'consolidated'
           and v.known_to is null and v.line_item_code = 'revenue' and v.method = 'pdf_table' and exists (
             select 1 from statement_lines l join statement_roles r on r.id = l.role_id where r.filing_id = v.source_filing_id and r.source = 'pdf'
               and r.statement = 'IS' and l.line_item_code = 'revenue'
               and l.label ~* '^(revenue from property letting|(umsatz)?erlöse aus (der )?vermietung)')) as rents
from filings f join companies c on c.id = f.company_id and c.merged_into_id is null
join filing_types t on t.id = f.filing_type_id and t.code = 'AR'
join filing_documents d on d.filing_id = f.id and d.role = 'main' and d.mime_type = 'application/pdf'
join filing_texts ft on ft.filing_id = f.id and ft.is_current
where f.withdrawn_at is null and f.fiscal_year is not null and (%(slug)s::text is null or c.slug = %(slug)s)
order by c.slug, f.fiscal_year desc, ft.char_count desc
"""


def withdraw_rents(conn, slug: str | None = None, apply: bool = False) -> list[dict]:
    """Rents this module stored as revenue although the page goes on with other sales."""
    out = []
    for r in conn.execute(
            """select v.id, c.slug, v.fiscal_year as fy, v.value::float8 as value, v.source_page as page, ft.storage_key from financial_values v
               join companies c on c.id = v.company_id and (%s::text is null or c.slug = %s)
               join filing_texts ft on ft.filing_id = v.source_filing_id and ft.is_current
               where v.known_to is null and v.fiscal_period = 'FY' and v.line_item_code = 'revenue' and v.mapping_version = %s""", (slug, slug, MAPPING_VERSION)).fetchall():
        conn.commit()
        try:
            text = split_pages(read_text(r["storage_key"])).get(r["page"], "")
        except OSError:
            continue
        lines = page_lines(text, r["page"], 0)
        if not rents_are_a_part(lines) or not any(RENTS.match(x.label) and abs(v * u - r["value"]) <= 1e-6 * r["value"]
                                                  for x in lines[:4] for v in (x.cur, x.prev or 0) for u in (1, 1e3, 1e6)):
            continue  # the group total of another table is no rent
        out.append({"slug": r["slug"], "fy": r["fy"], "code": "revenue", "value": r["value"], "page": r["page"], "why": "withdrawn: rents, one of several revenue rows"})
        if apply:
            conn.execute("""update financial_values set known_to = now(), qc_flags = array(select distinct x from unnest(qc_flags || 'implausible'::text) x)
                            where id = %s""", (r["id"],))
    if apply:
        conn.commit()
    return out


def confirmed(md: str, code: str, value: float) -> bool:
    """The same test app.plausible makes."""
    from app import verify_figures

    got = verify_figures.check(md, code, value)
    return got["result"] == "confirmed" and got.get("where") != "outside the statement"


def report_end(md: str) -> str | None:
    from app.financials_pdf.report_year import year_end

    end = year_end(md)
    return end[1] if end else None


def own_year(md: str, fy: int) -> int:
    """The year the report's figures are stored under: its year end's. Sources count a report of "2023/24" from its start (Carl Zeiss
    Meditec, Südzucker), the figures are those of 2024. Pure."""
    from app.financials_pdf.report_year import year_end

    end = year_end(md)
    return fy + 1 if end and end[1] != "12-31" and end[0] == fy + 1 else fy


def agrees(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-6 * max(abs(a), abs(b), 1.0)


def settled(code: str, stored: float, own: float, every: dict, before: dict, here: dict[str, float]) -> bool:
    """The stored rows give the year before's amount as the own one, and the page, whose column header names both years, proves both:
    the rows were read from the wrong column (SUSS 2021). Another figure of the page must be stored as the page has it. Pure."""
    return (not agrees(stored, own) and code in before and agrees(stored, before[code][0])
            and any(k != code and k in here and v[1] == every[code][1] and agrees(v[0], here[k]) for k, v in every.items()))


def missing_codes(conn, company_id, fy: int) -> list[str]:
    have = {r["c"] for r in conn.execute(
        """select line_item_code as c from financial_values where company_id = %s and fiscal_year = %s and fiscal_period = 'FY'
           and consolidation = 'consolidated' and known_to is null and line_item_code = any(%s)""", (company_id, fy, list(KEY))).fetchall()}
    return [k for k in KEY if k not in have]


def stored_wrong(conn, f: dict, fy: int, every: dict, before: dict) -> list[str]:
    """Figures another reader stored from this very report, for its own year, that are the year before's amount on the page that
    proves both years (Porsche SE 2024: 5,074 of 2023 for a loss of 20,017)."""
    return [r["c"] for r in conn.execute(
        """select line_item_code as c, value::float8 as v, source_page as p from financial_values where company_id = %s and fiscal_year = %s and fiscal_period = 'FY'
           and consolidation = 'consolidated' and known_to is null and source_filing_id = %s and method = 'pdf_table' and line_item_code = any(%s)""",
        (f["company_id"], fy, f["id"], list(KEY))).fetchall()
        if r["c"] in every and r["c"] in before and r["p"] == every[r["c"]][1] and before[r["c"]][1] == r["p"]
        and not agrees(r["v"], every[r["c"]][0]) and agrees(r["v"], before[r["c"]][0])]


def run(conn, slug: str | None = None, apply: bool = False) -> list[dict]:
    """Two passes: the figures of each report's own year (a figure this module stored earlier is read again and corrected when the
    page now proves another amount), then the year before it, from the comparative column, where it still has none."""
    maps = pagemaps.load()
    out = []
    done: dict[tuple, set[str]] = {}
    for prior in (False, True):
        for f in conn.execute(TODO, {"key": list(KEY), "slug": slug, "mine": MAPPING_VERSION}).fetchall():
            late = f["late"] and f["fy"] + 1 <= date.today().year
            # missing counts in the second pass too: a report counted from its start has that year as its comparative one
            if not (set(f["missing"]) | (set(f["missing_prior"]) | set(f["mine_prior"]) if prior else set(f["mine"])) | set(f["rents"])) and not late:
                continue
            try:
                md = read_text(f["text_key"])
            except OSError:
                continue
            report = own_year(md, f["fy"])
            f = {**f, "fy": report, "shifted": report != f["fy"]}
            if f["shifted"]:  # what the query found is another year's
                f |= {"missing": missing_codes(conn, f["company_id"], report), "missing_prior": missing_codes(conn, f["company_id"], report - 1),
                      "mine": [], "mine_prior": [], "rents": [], "period_end": None, "mmdd": report_end(md)}
            fy = f["fy"] - 1 if prior else f["fy"]
            # what this module stored from the report earlier is read again: a page that now proves another amount corrects it (also the comparative column)
            mine = set(f["mine_prior"]) if prior else set(f["mine"])
            missing = (set(f["missing_prior" if prior else "missing"]) | mine) - done.get((f["company_id"], fy), set())
            if not missing and (prior or not f["rents"]):
                continue
            if parent_accounts(conn, f["id"]) or columns_swapped(conn, f["id"]):
                continue  # its stored rows are wrong; the pipeline's gate decides first
            years: dict[int, dict[str, float]] = {}
            for r in conn.execute(
                    """select fiscal_year as y, line_item_code as c, value::float8 as v from financial_values where company_id = %s and line_item_code = any(%s)
                       and fiscal_period = 'FY' and consolidation = 'consolidated' and known_to is null""", (f["company_id"], list(KEY))).fetchall():
                years.setdefault(r["y"], {})[r["c"]] = r["v"]
            cfg = maps.get(Path(f["storage_key"]).name[:12])
            if not cfg:
                cfg = locate_markdown(md) or None
            conn.commit()  # no transaction stays open while a report is read
            rows = {} if prior else stored_rows(conn, f["id"], fy)
            scales = {r["statement"]: float(r["scale"]) for r in conn.execute(
                "select statement, scale from statement_roles where filing_id = %s and source = 'pdf' and scale is not null", (f["id"],)).fetchall()}
            conn.commit()
            rejected = bool(cfg and cfg.get("rejected"))
            # the stored rows know the year of each column; the text fills what they do not prove
            got = {} if rejected else read_stored(rows, scales, missing)
            units = set(scales.values())
            unit = int(units.pop()) if len(units) == 1 and not rejected else None
            every = read_report(md, f["fy"], cfg, set(KEY), unit, prior)
            before = {} if prior else read_report(md, f["fy"], cfg, set(KEY), unit, True, short=True)
            if f["shifted"] and not any(k in x and agrees(v[0], x[k]) for k, v in every.items() for x in (years.get(fy, {}),)):
                continue  # the stored figures do not show that this report belongs to the later year
            if not prior:
                wrong = set(stored_wrong(conn, f, fy, every, before))
                mine |= wrong
                missing |= wrong
            # rents stored as revenue by another reader, and the report proves the total they are a part of (Vonovia 2025)
            if not prior and "revenue" not in mine and "revenue" in f["rents"]:
                if "revenue" in every and every["revenue"][2].startswith("group revenue") and every["revenue"][0] > years[fy]["revenue"]:
                    mine.add("revenue")
                    missing.add("revenue")
            # another report gives a key figure of this year differently (restated, IFRS 17): the two are not mixed in one year
            if any(k in every and k not in mine and abs(every[k][0] - v) > min(0.01 * abs(v), max(0.001 * abs(v), 1.5e6)) for k, v in years.get(fy, {}).items()):
                continue
            for k, v in every.items():
                if k not in missing:
                    continue
                if k in got and got[k] and settled(k, got[k][0], v[0], every, before, years.get(fy, {})):
                    got[k] = v
                elif k in got and abs(got[k][0] - v[0]) > 1e-3 * abs(v[0]):
                    got[k] = None  # two readings of one report that differ prove nothing (SÜSS MicroTec 2021)
                else:
                    got.setdefault(k, v)
            got = {k: v for k, v in got.items() if v}
            for code in ("total_equity", "total_assets", "revenue", "net_income"):    # equity first: total assets are checked against it
                if code not in got:
                    continue
                value, page, why = got[code]
                old = years.get(fy, {}).get(code) if code in mine else None
                if old is not None and abs(old - value) <= max(1.0, 1e-6 * abs(old)):
                    continue  # unchanged
                if not fits(code, value, fy, years):
                    continue
                # a figure withheld as implausible stays withheld (app.plausible), unless the report's own sum proves the loss or
                # profit and prints it under its name: then app.plausible would not withhold it today (adidas 2023)
                proven = code == "net_income" and why.startswith("owners' share and minorities") and confirmed(md, code, value)
                if not proven and conn.execute("""select 1 from financial_values where company_id = %s and line_item_code = %s and fiscal_year = %s and fiscal_period = 'FY'
                                   and 'implausible' = any(qc_flags) and abs(value - %s) <= greatest(1, abs(%s) * 1e-6) limit 1""",
                                (f["company_id"], code, fy, value, value)).fetchone():
                    continue
                years.setdefault(fy, {})[code] = value
                done.setdefault((f["company_id"], fy), set()).add(code)
                out.append({"slug": f["slug"], "fy": fy, "code": code, "value": value, "page": page,
                            "why": why + (f"; was {old / 1e6:,.3f}m" if old is not None else "") + (f"; comparative column of {f['fy']}" if prior else "")})
                if apply:
                    if old is not None:
                        conn.execute(
                            """update financial_values set known_to = now(), qc_flags = array(select distinct x from unnest(qc_flags || 'implausible'::text) x)
                               where company_id = %s and line_item_code = %s and fiscal_year = %s and fiscal_period = 'FY' and consolidation = 'consolidated'
                                 and known_to is null""", (f["company_id"], code, fy))
                    mmdd = f["mmdd"] or (cfg or {}).get("fiscal_year_end") or "12-31"
                    end = f"{fy}-{mmdd}" if prior else f["period_end"] or f"{fy}-{mmdd}"
                    conn.execute(
                        """insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_end, value, currency, accounting_standard,
                                                         consolidation, source_filing_id, source_page, method, mapping_version, confidence, is_restated)
                           values (%s,%s,%s,'FY',%s,%s,'EUR','ifrs','consolidated',%s,%s,'pdf_table',%s,%s,false)""",
                        (f["company_id"], code, fy, end, value, f["id"], page, MAPPING_VERSION, 0.8 if prior else 0.85))
            if apply:
                conn.commit()
    return out


TWO_BACK = """
select f.id, f.company_id, c.slug, f.fiscal_year as fy, ft.storage_key as text_key, n.period_end, n.currency, n.accounting_standard from filings f
join companies c on c.id = f.company_id and c.merged_into_id is null
join filing_types t on t.id = f.filing_type_id and t.code = 'AR'
join filing_texts ft on ft.filing_id = f.id and ft.is_current
join financial_values n on n.source_filing_id = f.id and n.company_id = f.company_id and n.fiscal_year = f.fiscal_year - 2 and n.fiscal_period = 'FY'
  and n.consolidation = 'consolidated' and n.known_to is null and n.line_item_code = 'net_income' and n.method = 'pdf_table'
where f.withdrawn_at is null and (%(slug)s::text is null or c.slug = %(slug)s) and not exists (
  select 1 from financial_values v where v.company_id = f.company_id and v.fiscal_year = f.fiscal_year - 2 and v.fiscal_period = 'FY'
    and v.consolidation = 'consolidated' and v.known_to is null and v.line_item_code in ('total_assets', 'total_equity'))
order by c.slug, f.fiscal_year
"""


def run_two_back(conn, slug: str | None = None, apply: bool = False) -> list[dict]:
    """Balance sheet figures of the first of three years a report prints, where that year's result is from the same report (one
    basis) and it has no balance sheet figure at all (Deutsche Bank 2020)."""
    out = []
    for f in conn.execute(TWO_BACK, {"slug": slug}).fetchall():
        known: dict[int, dict[str, float]] = {}
        for r in conn.execute(
                """select fiscal_year as y, line_item_code as c, value::float8 as v from financial_values where company_id = %s and source_filing_id = %s
                   and line_item_code in ('total_assets', 'total_equity') and fiscal_period = 'FY' and consolidation = 'consolidated' and known_to is null""",
                (f["company_id"], f["id"])).fetchall():
            known.setdefault(r["y"], {})[r["c"]] = r["v"]
        scales = {float(r["scale"]) for r in conn.execute(
            "select scale from statement_roles where filing_id = %s and source = 'pdf' and statement = 'BS' and scale is not null", (f["id"],)).fetchall()}
        conn.commit()
        if len(scales) != 1 or not {f["fy"], f["fy"] - 1} <= known.keys():
            continue
        try:
            got = two_years_back(read_text(f["text_key"]), f["fy"], known, scales.pop())
        except OSError:
            continue
        for code, (value, page, why) in got.items():
            out.append({"slug": f["slug"], "fy": f["fy"] - 2, "code": code, "value": value, "page": page, "why": why})
            if apply:
                conn.execute(
                    """insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_end, value, currency, accounting_standard,
                                                     consolidation, source_filing_id, source_page, method, mapping_version, confidence, is_restated)
                       values (%s,%s,%s,'FY',%s,%s,%s,%s,'consolidated',%s,%s,'pdf_table',%s,0.8,false)""",
                    (f["company_id"], code, f["fy"] - 2, f["period_end"], value, f["currency"], f["accounting_standard"], f["id"], page, MAPPING_VERSION))
        if apply:
            conn.commit()
    return out


def main(argv: list[str]) -> int:
    slug = argv[argv.index("--slug") + 1] if "--slug" in argv else None
    with connect() as conn:
        if "--apply" in argv:
            # the nightly job and app.pipeline_de both run this: one after the other, never both at once (they would store the same figure twice)
            conn.execute("select pg_advisory_lock(hashtext('app.financials_pdf.textread'))")
            conn.commit()
        res = fix_signs(conn, slug, "--apply" in argv) + withdraw_rents(conn, slug, "--apply" in argv) + run(conn, slug, "--apply" in argv) + run_two_back(conn, slug, "--apply" in argv)
    for r in res:
        print(f"{r['slug']:40} {r['fy']} {r['code']:13} {r['value'] / 1e6:14,.3f}m p{r['page']} ({r['why']})")
    print(f"{len(res)} figures {'stored' if '--apply' in argv else 'found'} in report text")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
