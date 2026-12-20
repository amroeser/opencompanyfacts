"""Pure parsing helpers for report tables (no I/O; unit-tested in tests/api/test_tables.py).

- parse_number: locale-aware numbers ("1.234,5", "1,234.5", "(1,234)", "−12", "12.3%", "–")
- detect_unit: unit phrase -> scale, currency, unit family ("in € million", "EUR m", "Mio. €", "tCO2e", "MWh" …)
- year_columns: which column holds which fiscal year ("2025", "FY 2025", "GJ 2025", "2024/25")
- text_line_tables: tables from plain report text (PDF text layers): a header line with >= 2 years,
  followed by lines "label  number  number …"
"""
from __future__ import annotations

import re

DASHES = "−–—-"  # minus, en dash, em dash, hyphen
DASH_CLASS = r"\-\u2212\u2013\u2014"  # minus signs and dashes, safe inside a regex character class
NUM_RE = re.compile(r"^\(?[" + DASH_CLASS + r"+]?\s?\d[\d.,'   ]*\)?%?$")
YEAR_RE = re.compile(r"^(?:FY|GJ|Geschäftsjahr|Fiscal year|Financial year|Year)?\s*'?(\d{4})(?:\s*/\s*(\d{2,4}))?\s*(?:\(?restated\)?|\(?angepasst\)?|\*+|¹|²|³|\d\))?$", re.I)
EMPTY = {"", "–", "—", "-", "n/a", "n.a.", "na", "—*", "./.", "k. a.", "n.m.", "nm", "x"}


def clean(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "").replace(" ", " ").replace(" ", " ")).strip()


def parse_number(raw: str | None, decimal_hint: str | None = None) -> float | None:
    """Parse a printed number. decimal_hint: ',' (German) or '.' (English) when known from the table.
    Returns None for empty cells, dashes, text. Parentheses and leading minus/dash mean negative."""
    s = clean(raw)
    if s.lower() in EMPTY or not s:
        return None
    s = re.sub(r"(?<=\d)(?:[¹²³⁴⁵]+|\*+|\s+\d\))$", "", s)  # footnote markers: "123¹", "123*", "123 1)"
    if not NUM_RE.match(s):
        return None
    neg = s.startswith("(") and s.endswith(")") or s[0] in DASHES
    s = s.strip("()%").lstrip(DASHES + "+").replace(" ", "").replace("'", "")
    if not s or not any(c.isdigit() for c in s):
        return None
    dots, commas = s.count("."), s.count(",")
    if dots and commas:  # both present: the right-most one is the decimal separator
        dec = "," if s.rfind(",") > s.rfind(".") else "."
    elif commas > 1:
        dec = "."  # 1,234,567
    elif commas == 1:
        whole, frac = s.split(",")
        dec = "," if len(frac) != 3 or decimal_hint == "," or whole == "0" else "."  # "0,055" is a decimal
    elif dots > 1:
        dec = ","  # 1.234.567
    elif dots == 1:
        dec = "," if len(s.split(".")[-1]) == 3 and decimal_hint == "," else "."
    else:
        dec = "."
    if dec == ",":
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def decimal_hint_of(cells: list[str]) -> str | None:
    """Guess the decimal separator of a table from its numeric cells."""
    de = en = 0
    for c in cells:
        c = clean(c)
        if re.search(r"\d\.\d{3},\d", c) or re.search(r"\d,\d{1,2}$", c) and not re.search(r"\d,\d{3}$", c):
            de += 1
        if re.search(r"\d,\d{3}\.\d", c) or re.search(r"\d\.\d{1,2}$", c) and not re.search(r"\d\.\d{3}$", c):
            en += 1
    if de > en:
        return ","
    if en > de:
        return "."
    return None


# ── units ──────────────────────────────────────────────────────────────────────
SCALES = [
    (r"\b(?:bn|billions?|mrd\.?|milliarden|bio\.)\b", 1e9),
    (r"\b(?:millions?|mio\.?|mn|mill\.?|m)\b", 1e6),
    (r"\b(?:thousands?|tsd\.?|tausend|k|000s|'000|\(000\))\b", 1e3),
]
CURRENCY = [
    (r"€|\beur(?:os?)?\b", "EUR"), (r"\$|\busd\b|\bus dollars?\b", "USD"), (r"£|\bgbp\b|\bpounds? sterling\b", "GBP"),
    (r"\bchf\b|\bswiss francs?\b", "CHF"), (r"\bdkk\b|\bdanish kron", "DKK"), (r"\bsek\b|\bswedish kron", "SEK"),
    (r"\bnok\b|\bnorwegian kron", "NOK"), (r"\bjpy\b|¥", "JPY"),
]
PHYSICAL = [  # (regex, family, base unit, factor to base)
    (r"\b(?:k|thousand|tsd\.?)\s*t\s*co2\s*e?\b|\bktco2e?\b|\bkt\s*co2", "ghg", "tCO2e", 1e3),
    (r"\b(?:m|million|mio\.?|mt)\s*t\s*co2\s*e?\b|\bmtco2e?\b", "ghg", "tCO2e", 1e6),
    (r"\bt\s*co2\s*e?\b|\btonnes? (?:of )?co2", "ghg", "tCO2e", 1),
    (r"\btwh\b", "energy", "MWh", 1e6), (r"\bgwh\b", "energy", "MWh", 1e3), (r"\bmwh\b", "energy", "MWh", 1),
    (r"\bkwh\b", "energy", "MWh", 1e-3), (r"\btj\b", "energy", "MWh", 277.7778), (r"\bgj\b", "energy", "MWh", 0.2777778),
    (r"\b(?:million|mio\.?)\s*m(?:3|³)\b", "water", "m3", 1e6), (r"\b(?:thousand|tsd\.?)\s*m(?:3|³)\b|\bmegalit", "water", "m3", 1e3),
    (r"\bm(?:3|³)\b|\bcubic met", "water", "m3", 1),
    (r"\bkt\b|\b(?:thousands?|tsd\.?)\s*(?:of\s*)?(?:metric )?(?:tonnes?|tons?)\b|\(?1[,.]000 (?:metric )?(?:tonnes?|tons?)\)?", "mass", "t", 1e3), (r"\btonnes?\b|\bmetric tons?\b|\b(?<!co2)t\b", "mass", "t", 1),
    (r"\bfte\b|\bvollzeit", "headcount", "FTE", 1), (r"\bheadcount\b|\bemployees\b|\bmitarbeit", "headcount", "persons", 1),
    (r"%|\bpercent\b|\bprozent\b", "percent", "%", 1),
]


def detect_unit(text: str | None) -> dict:
    """Unit facts found in a caption/header/row label: scale, currency, physical family. Empty dict if none."""
    t = clean(text).lower()
    if not t:
        return {}
    out: dict = {}
    for rx, fam, base, f in PHYSICAL:
        if re.search(rx, t):
            out.update(family=fam, unit=base, factor=f, unit_text=re.search(rx, t).group(0))
            break
    for rx, cur in CURRENCY:
        if re.search(rx, t):
            out["currency"] = cur
            break
    if "family" not in out or out["family"] == "percent":
        for rx, sc in SCALES:
            m = re.search(rx, t)
            # a bare "m" only counts next to a currency ("€m", "EUR m", "in m€")
            if m and (m.group(0) != "m" or out.get("currency") and re.search(r"(€|eur|usd|\$|£)\s*m\b|\bm\s*(€|eur)", t)):
                out["scale"] = sc
                out.setdefault("unit_text", m.group(0))
                break
    if out.get("currency") and "family" not in out:
        out["family"] = "money"
        out.setdefault("scale", 1.0)
    return out


# ── year columns ───────────────────────────────────────────────────────────────
def year_of(cell: str) -> tuple[int | None, bool]:
    """('2025', exact) / ('2024/25' -> 2025, split year). Returns (year, exact)."""
    m = YEAR_RE.match(clean(cell))
    if not m:
        return None, False
    y = int(m.group(1))
    if not 1990 <= y <= 2100:
        return None, False
    if m.group(2):  # 2024/25 -> 2025
        end = m.group(2)
        y2 = int(end) if len(end) == 4 else (y // 100) * 100 + int(end)
        if y2 != y + 1:
            return None, False
        return y2, False
    return y, True


def year_columns(header_rows: list[list[str]]) -> dict[int, tuple[int, bool]]:
    """{year: (column index, exact)} from the header rows (last header row wins for duplicates)."""
    cols: dict[int, tuple[int, bool]] = {}
    for row in header_rows:
        for i, c in enumerate(row):
            y, exact = year_of(c)
            if y is not None and y not in cols:
                cols[y] = (i, exact)
    return cols


def is_numeric_cell(c: str) -> bool:
    return parse_number(c) is not None


# ── tables from plain text lines (PDF text layers) ─────────────────────────────
TOKEN_NUM = r"\(?[" + DASH_CLASS + r"]?\d[\d.,']*\)?%?|[–—-]"
LINE_RE = re.compile(r"^(?P<label>.*?[A-Za-zÄÖÜäöüß%)\]].*?)\s+(?P<nums>(?:" + TOKEN_NUM + r")(?:\s+(?:" + TOKEN_NUM + r"))*)\s*$")
HEADER_YEARS = re.compile(r"(?:^|\s)((?:FY|GJ)?\s?(?:19|20)\d{2}(?:/\d{2})?)(?=\s|$)")


def text_line_tables(text: str, min_rows: int = 3) -> list[dict]:
    """Tables from text: a header line with >= 2 years starts a table; following lines with a label and
    the same number of numeric tokens (±1) are rows; a blank/prose line ends it.
    Returns dicts with header, rows, caption (preceding non-empty line), start offset, page."""
    out: list[dict] = []
    lines = text.splitlines(keepends=True)
    pos = 0
    page = None
    cur = None
    prev_text = ""
    for ln in lines:
        start = pos
        pos += len(ln)
        s = ln.strip()
        pm = re.match(r"<!-- page (\d+) -->", s)
        if pm:
            page = int(pm.group(1))
            continue
        years = HEADER_YEARS.findall(s)
        if len(years) >= 2 and len(s) < 160 and sum(c.isalpha() for c in s) < 60:
            if cur and len(cur["rows"]) >= min_rows:
                out.append(cur)
            head_text = clean(HEADER_YEARS.sub(" ", s))  # e.g. "(shares in thousands; earnings per share in €)"
            cur = {"header": [[head_text] + [y.strip() for y in years]], "rows": [], "caption": prev_text[:200],
                   "offset": start, "page": page, "ncols": len(years)}
            continue
        if cur is not None:
            m = LINE_RE.match(s)
            if m:
                nums = re.findall(TOKEN_NUM, m.group("nums"))
                if abs(len(nums) - cur["ncols"]) <= 1 and len(m.group("label")) <= 140:
                    vals = nums[-cur["ncols"]:] if len(nums) >= cur["ncols"] else nums + [""] * (cur["ncols"] - len(nums))
                    cur["rows"].append([clean(m.group("label"))] + vals)
                    continue
            if not s:
                continue  # blank lines inside tables are common in text layers
            if len(s) > 60 and not any(ch.isdigit() for ch in s[-12:]):
                if len(cur["rows"]) >= min_rows:
                    out.append(cur)
                cur = None
            elif not LINE_RE.match(s) and len(cur["rows"]) == 0:
                cur["header"].append([s])  # sub-header (unit line) right after the year line
        if s:
            prev_text = s
    if cur and len(cur["rows"]) >= min_rows:
        out.append(cur)
    return out
