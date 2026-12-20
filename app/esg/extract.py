"""Extract ESG KPIs (1) from ESRS XBRL facts, (2) from ESRS tables in the converted report text.

Table rule (conservative, never guesses): a value is taken only when
  - the row is a Markdown pipe table row whose label matches a KPI pattern (and not its exclusions),
  - an earlier row of the same table is a header with an exact year cell equal to the filing's fiscal year
    (e.g. "2025" or "FY2025"; "Base year 2019" / "Target year 2025" do not count),
  - the row has the same number of cells as that header (misaligned rows are skipped),
  - the cell under the fiscal-year column parses as a number, and the unit is known from the row label
    or the table caption (for GHG/energy/water/waste) or is a percentage/count by definition.
Every stored value keeps the source row (`evidence`), the printed number and unit, page and char offset.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.esg.mapping import BY_CODE, KPIS, NORMAL_UNIT, SCALE_PREFIXES, UNIT_FACTORS, Kpi

YEAR_CELL = re.compile(r"^(fy\s*)?(20[1-3]\d)\s*[*¹²³]?$", re.I)
PAGE = re.compile(r"<!--\s*page\s+(\d+)\s*-->")
UNIT_RX = re.compile(
    r"(?:(?:million|mio\.?|mn|thousand|tsd\.?|1[,.]?000)\s+)?"
    r"(tonnes?\s+co2e?|k?t\s?co2[\s-]?e(q)?|m\s?t\s?co2[\s-]?e(q)?|tco2|t\s?co2|tonnes?\s+co2e|metric\s+tons?\s+co2e|thousand\s+t\s?co2e|million\s+t\s?co2e|"
    r"[gmkt]wh|tj|gj|pj|1[,.\s]?000\s*m[3³]|thousand\s+m[3³]|million\s+m[3³]|m3|m³|megalit(er|re)s|\bml\b|thousand\s+tonnes|\bkt\b|tonnes|tons|metric\s+tons|\bt\b)",
    re.I,
)


@dataclass
class Found:
    code: str
    value: float
    unit: str
    reported_value: str
    reported_unit: str | None
    evidence: str
    char: int
    page: int | None
    confidence: float


def parse_number(s: str) -> float | None:
    """'1,876' '1 465' '1.234,5' '25' '(12)' '-3.4' '45%' -> float; '', 'N/A', '–' -> None."""
    s = s.strip().replace(" ", " ").replace("\xa0", " ").rstrip("%").strip()
    s = re.sub(r"[*¹²³⁴⁵]+$|\s*\(\d\)$", "", s).strip()
    if not s or not re.search(r"\d", s) or re.search(r"[a-zA-Z]{2,}", s):
        return None
    neg = s.startswith("(") and s.endswith(")") or s.startswith(("-", "−", "–"))
    s = s.strip("()−–- ")
    if re.fullmatch(r"[1-9]\d{0,2}([ ,.]\d{3})+", s):    # thousands separators only (never "0,055")
        s = re.sub(r"[ ,.]", "", s)
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+,\d+", s):     # 1.234,5
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(,\d{3})+\.\d+", s):     # 1,234.5
        s = s.replace(",", "")
    elif re.fullmatch(r"\d+,\d+", s):                   # 12,5
        s = s.replace(",", ".")
    elif not re.fullmatch(r"\d+(\.\d+)?", s):
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def unit_of(text: str) -> str | None:
    m = UNIT_RX.search(text or "")
    return m.group(0) if m else None


def normalise(kpi: Kpi, value: float, printed_unit: str | None, label: str) -> tuple[float, str] | None:
    """Convert to the KPI's normal unit. Returns None if the unit is required but unknown."""
    unit = NORMAL_UNIT[kpi.kind]
    if kpi.kind in UNIT_FACTORS:
        if not printed_unit:
            return None
        key = re.sub(r"\s|-", "", printed_unit.lower()).replace("co2eq", "co2e").replace("₂", "2")
        key = {"tco2": "tco2e", "ktco2": "ktco2e", "mtco2": "mtco2e"}.get(key, key)
        f = UNIT_FACTORS[kpi.kind].get(key)
        if f is None:
            for word, scale in SCALE_PREFIXES:  # "milliontonnesco2e" -> 1e6 x "tonnesco2e"
                if key.startswith(word) and UNIT_FACTORS[kpi.kind].get(key[len(word):]) is not None:
                    f = scale * UNIT_FACTORS[kpi.kind][key[len(word):]]
                    break
        if f is None:
            return None
        return value * f, unit
    if kpi.kind == "percent":
        return (value * 100 if 0 < abs(value) <= 1 and "%" not in label and "percent" not in label.lower() else value), unit
    return value, unit


def tables(md: str):
    """Yield (start_char, rows, caption) per pipe table; rows = [(char, [cells])]."""
    lines = md.split("\n")
    pos, i = 0, 0
    offsets = []
    for ln in lines:
        offsets.append(pos)
        pos += len(ln) + 1
    while i < len(lines):
        if lines[i].lstrip().startswith("|"):
            j = i
            rows = []
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                cells = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                is_separator = all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c) and any(cells)
                if not is_separator:
                    rows.append((offsets[j], cells))
                j += 1
            k, cap = i - 1, []
            while k >= 0 and len(cap) < 3 and not lines[k].lstrip().startswith("|"):
                if lines[k].strip():
                    cap.append(lines[k].strip())
                k -= 1
            yield offsets[i], rows, " ".join(reversed(cap))
            i = j
        else:
            i += 1


def page_at(md: str, char: int) -> int | None:
    last = None
    for m in PAGE.finditer(md, 0, char + 1):
        last = int(m.group(1))
    return last


INTENSITY = re.compile(r"(?i)/\s*(?:ma\b|fte|employee|mitarbeit|€|eur\b|mio|million|tsd|t\b|tonne|m²|m2\b|unit|prod)|\bper\s+(?:€|eur|employee|fte|million|unit|tonne|m)|"
                       r"\bje\s+(?:€|eur|mitarbeit|mio|million|tonne)|intensit")
NOT_IN_SCOPE = re.compile(r"(?i)nicht in scope|not (?:included )?in scope|outside (?:of )?scope|außerhalb")
SCOPE_HYPHEN = re.compile(r"(?i)\bscope-(\d)\b-?")
SPACED3 = re.compile(r"(?<![\d.,])\d{1,3} \d{3} \d{3}(?![\d.,])")
GROUPED3 = re.compile(r"(?<![\d.,])\d{1,3}[.,]\d{3}[.,]\d{3}(?![\d.,])")


def _match_kpi(out: dict, label: str, raw: str, value: float, row_unit: str | None, last_unit: str | None,
               caption: str) -> Found | None:
    """The first KPI (not yet in `out`) whose row pattern the label matches, with the value in the KPI's normal unit.

    The unit comes from the row label; for GHG/energy/water/waste it may be inherited from an earlier row of the
    same table or from the caption when that names exactly one unit (confidence 0.6 then, else 0.8)."""
    # "(nicht in Scope 1 oder Scope 2 enthalten)": the second line of a Scope 3 category's label (Fielmann)
    if NOT_IN_SCOPE.search(label):
        return None
    # "Scope-1-THG-Bruttoemissionen" (German ESRS tables) is read like "Scope 1 THG-Bruttoemissionen"
    if "-" in label:
        label = SCOPE_HYPHEN.sub(r"Scope \1 ", label)
    # an intensity ("t CO2/MA", "m3/€ million", "per employee") or a percentage is never an amount
    not_amount = "%" in raw or value < 0 or bool(INTENSITY.search(label))
    for kpi in KPIS:
        if kpi.code in out:
            continue
        if not_amount and kpi.kind in ("count", "ghg", "energy", "water", "waste"):
            continue
        if not re.search(kpi.row, label, re.I) or re.search(kpi.exclude, label, re.I):
            continue
        printed, inherited = row_unit, False
        if printed is None and kpi.kind in ("ghg", "energy", "water", "waste"):
            cap_units = {u.group(0).lower().replace(" ", "") for u in UNIT_RX.finditer(caption or "")}
            if last_unit:
                printed, inherited = last_unit, True
            elif len(cap_units) == 1:  # caption unit only if it is unambiguous
                printed, inherited = unit_of(caption), True
        norm = normalise(kpi, value, printed, label + " " + raw)
        if norm is None:
            continue
        v, u = norm
        if kpi.kind == "percent" and not 0 <= v <= 100:
            continue
        if kpi.kind == "rate":  # keep the reported basis; never convert between bases
            lab = label.lower()
            u = ("per 200,000 hours (100 FTE)" if re.search(r"200[ ,.]?000|100\s*fte", lab) else
                 "per million hours" if re.search(r"million|1[ ,.]?000[ ,.]?000", lab) else "rate (basis not stated)")
        return Found(kpi.code, v, u, raw, printed, "", 0, None, 0.6 if inherited else 0.8)
    return None


def from_text(md: str, fiscal_year: int) -> list[Found]:
    """ESRS table rows for the filing's fiscal year (see module docstring for the rules)."""
    out: dict[str, Found] = {}
    for _start, rows, caption in tables(md):
        header: dict[int, int] | None = None
        header_len = 0
        last_unit: str | None = None  # unit stated in an earlier row's topic cell (rowspan) of this table
        for char, cells in rows:
            years = {idx: int(YEAR_CELL.match(c).group(2)) for idx, c in enumerate(cells) if YEAR_CELL.match(c)}
            if len(years) >= 1 and sum(1 for c in cells if c and not YEAR_CELL.match(c) and parse_number(c) is not None) == 0:
                header, header_len = years, len(cells)
                continue
            if not header:
                continue
            # rows may miss up to 2 merged (rowspan) cells on the left; then columns shift left by that amount
            shift = header_len - len(cells)
            if shift < 0 or shift > 2:
                continue
            col = next((idx for idx, y in sorted(header.items()) if y == fiscal_year), None)
            if col is None or col - shift < 1:
                continue
            col -= shift
            label_cells = [c for idx, c in enumerate(cells[:col]) if c and parse_number(c) is None]
            label = " ".join(label_cells)
            if not label:
                continue
            row_unit = unit_of(label)
            if row_unit:
                last_unit = row_unit
            raw = cells[col]
            value = parse_number(raw)
            if value is None:
                continue
            match = _match_kpi(out, label, raw, value, row_unit, last_unit, caption)
            if match:
                out[match.code] = Found(match.code, match.value, match.unit, raw, match.reported_unit,
                                        ("| " + " | ".join(cells) + " |")[:600], char, page_at(md, char),
                                        0.6 if (shift or match.confidence < 0.8) else 0.8)
    for x in from_lines(md, fiscal_year):  # PDF text layers have no table markup
        out.setdefault(x.code, x)
    return list(out.values())


# ── text-layer tables (PDF reports converted to Markdown keep no table markup) ─────────────────────────────────────
# A header line names two or more years and no other number ("2025 2024", "in t CO2e 2025 2024 Change in %");
# a data line is a label followed by a run of numbers. The value is the number in the fiscal year's column.
LINE_YEAR = re.compile(r"(?<![\d.,])(?:FY\s*|GJ\s*)?(20[1-3]\d)(?![\d.,]\d)")
LINE_NUM = re.compile(r"^[a-z]?(?:\([-–−]?\d[\d.,]*\)|[-–−]?\d[\d.,]*)%?$|^[–—-]{1,3}$|^n/?a$", re.I)
LINE_DATE = re.compile(r"(?i)\b\d{1,2}\.?\s*(?:jan|feb|mar|apr|may|mai|jun|jul|aug|sep|oct|okt|nov|dec|dez)[a-zä]*\.?,?"
                       r"|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2},?|\b\d{1,2}\.\d{1,2}\.")
LINE_THOUSANDS = re.compile(r"(?i)\bin\s+(?:thousands|tsd\.?|1[,.]?000)\b|\(thousands?\)|\bthousand\b|in\s+tausend")
LINE_BASE = re.compile(r"(?i)base(?:line)?[ -]?year|basisjahr|baseline|target|ziel")
LINE_REACH = 60          # data lines after a header that still belong to its table
LINE_EXTRA_COLS = 3      # change / target columns allowed after the year columns
# the only year of a table's header, after the unit column's head ("Einheit 2025", CANCOM) or a unit in brackets ending
# the caption ("... THG-Gesamtemissionen (t CO2e) 2025", HelloFresh): the first ESRS year has no comparative
LINE_SINGLE = re.compile(r"(?i)^(?:einheit|unit)\s+(?:FY\s*)?20[1-3]\d$|"
                         r"\((?:in\s+)?(?:t|kt|mt|tonnen|tonnes)\s?co2\s?e?(?:q|ä)?\)\s*(?:FY\s*)?20[1-3]\d$|\((?:in\s+)?[mgkt]wh\)\s*(?:FY\s*)?20[1-3]\d$")
# ESRS E1-6 header of the template: base year, comparative year, the reporting year and a change in per cent
# ("in t CO2 eq Basisjahr Vergleichsjahr 2025 ∆ %", Fielmann); each word names one value column
ESRS_COLS = re.compile(r"(?i)(basisjahr|base\s+year|vergleichsjahr|vergleich|comparative(?:\s+year)?|(?:FY\s*)?20[1-3]\d|[∆Δ]\s*%|%\s*n\s*/\s*n-1)")


def esrs_header(line: str) -> list[int | None] | None:
    """Columns of an ESRS template header (see ESRS_COLS): None for a column that is not a year, the year for the one
    year column; None if the line is not such a header (exactly one year, a base-year column and only these words
    after the first of them)."""
    if len(line) > 120 or ("asisjahr" not in line and "ASISJAHR" not in line and "ase" not in line and "ASE" not in line):
        return None  # (substring tests first: this runs for every line of a report)
    if not re.search(r"(?i)basisjahr|base\s+year", line):
        return None
    first = ESRS_COLS.search(line)
    if not first:
        return None
    rest = line[first.start():]
    toks = ESRS_COLS.findall(rest)
    if ESRS_COLS.sub(" ", rest).strip():
        return None  # other words between the columns
    cols = [int(re.search(r"20[1-3]\d", t).group(0)) if re.search(r"20[1-3]\d", t) else None for t in toks]
    return cols if sum(c is not None for c in cols) == 1 else None


def line_header(line: str) -> list[int] | None:
    """Column years of a text-layer table header, or None (pure)."""
    if len(line) > 160:
        return None
    line = LINE_DATE.sub(" ", line)  # "As of 31 December 2025", "31.12.2025"
    years = [int(m.group(1)) for m in LINE_YEAR.finditer(line)]
    if not years or len(set(years)) != len(years):
        return None  # repeated years: one column group per segment or region, the group total is not the first
    rest = LINE_YEAR.sub(" ", line)
    if len(years) == 1 and LINE_SINGLE.search(line.strip()):
        return years  # "... Scope 1, 2 und 3 sowie THG-Gesamtemissionen (t CO2e) 2025": the caption's numbers are no data
    if len(years) == 1 and not (len(line) <= 60 and re.search(r"(?i)\(in [^)]+\)|fiscal year|geschäftsjahr|\bFY\b", line)):
        return None  # a single year heads a column only next to a unit or "fiscal year" ("(in MWh) 2025")
    if any(LINE_NUM.match(t) and re.search(r"\d", t) for t in rest.split()):
        return None  # other numbers: a data line that mentions years
    return years


def line_row(line: str) -> tuple[str, list[str]]:
    """Label and the trailing run of number tokens of a text-layer data line (pure)."""
    # a footnote marker glued to a grouped number ("6,045,8011)" = 6,045,801 + footnote 1)
    toks = [re.sub(r"^(\d{1,3}(?:[,.]\d{3})+)\d\)$", r"\1", t) if "(" not in t else t for t in line.split()]
    joined: list[str] = []
    for i, t in enumerate(toks if "%" in line else ()):
        # "100 %" at the end of the line or before the next share ("9,9 % 46,1 %"): one share, kept as a percentage
        # (never read as an amount); "weltweit 1 % 8,8 5,8" is a footnote and the unit, left alone
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        if t == "%" and joined and re.search(r"\d$", joined[-1]) and (nxt is None or re.search(r"\d%$", nxt) or
                                                                    nxt == "%" or (i + 2 < len(toks) and toks[i + 2] == "%")):
            joined[-1] += "%"
        else:
            joined.append(t)
    toks = joined if "%" in line else toks
    tail: list[str] = []
    while toks and LINE_NUM.match(toks[-1]):
        tail.insert(0, toks.pop())
    if toks and tail and re.fullmatch(r"(?i)scope|category|kategorie", toks[-1]) and re.fullmatch(r"\d", tail[0]):
        toks.append(tail.pop(0))  # "Scope 1 9,689 10,000": the 1 belongs to the label
    label = " ".join(toks)
    label = re.sub(r"(?<=[a-z\)”\"])\d{1,2}$", "", label)  # footnote digit glued to the label ("(market-based)2")
    return label.strip(" :"), [re.sub(r"^[a-z](?=\(?\d)", "", t, flags=re.I) for t in tail]  # footnote letter ("b16,375")


def from_lines(md: str, fiscal_year: int) -> list[Found]:
    """KPI rows of text-layer tables for the filing's fiscal year (pure; confidence 0.6).

    Conservative: the fiscal year must be a header column and no base-year/target column may come before it;
    a row needs one number per year column (plus at most LINE_EXTRA_COLS change columns); a missing printed
    unit may come only from the header line or the three lines above it, and only when they name exactly one."""
    out: dict[str, Found] = {}
    lines = md.split("\n")
    spaced_cache: list[bool] = []

    def spaced() -> bool:
        """The report groups thousands with spaces ("1 574 357") more often than with points or commas (counted once,
        when a row needs it)."""
        if not spaced_cache:  # a sample of 200,000 characters: one report keeps one style
            sample = md[len(md) // 3: len(md) // 3 + 200_000]
            spaced_cache.append(len(SPACED3.findall(sample)) > len(GROUPED3.findall(sample)))
        return spaced_cache[0]
    pos = 0
    col = None
    ncols = since = 0
    caption = ""
    for i, ln in enumerate(lines):
        char = pos
        pos += len(ln) + 1
        s = ln.strip()
        if PAGE.search(s):
            col = None
            continue
        years = line_header(s)
        esrs = None if years else esrs_header(s)
        if esrs:
            col = None
            if fiscal_year in esrs:
                col, ncols, since = esrs.index(fiscal_year), len(esrs), 0
                caption = " ".join([x.strip() for x in lines[max(0, i - 3):i]] + [s])
            continue
        if years:
            col = None
            if fiscal_year in years:
                k = years.index(fiscal_year)
                plain = LINE_DATE.sub(" ", s)
                before = plain[:[m.start() for m in LINE_YEAR.finditer(plain)][k]]
                if not LINE_BASE.search(before):
                    col, ncols, since = k, len(years), 0
                    caption = " ".join([x.strip() for x in lines[max(0, i - 3):i]] + [s])
            continue
        if col is None:
            continue
        since += 1
        if since > LINE_REACH:
            col = None
            continue
        if not s or len(s) > 200:
            continue
        label, tail = line_row(s)
        if not label or not re.search(r"[A-Za-zÄÖÜäöü]{3}", label) or label.endswith(".") or len(label) > 120:
            continue
        if label[:1].islower() and not re.match(r"(?i)of which|thereof|davon|in\s", label):
            continue  # second line of a wrapped label
        if len(tail) > ncols and re.fullmatch(r"\d", tail[0]):
            tail = tail[1:]  # footnote number printed apart from the label ("Total recordable injury rate (TRIR) 2")
        if not ncols <= len(tail) <= ncols + LINE_EXTRA_COLS:
            continue
        raw = tail[col]
        value = parse_number(raw)
        if value is None:
            continue
        if re.fullmatch(r"[1-9]", raw) and any((parse_number(t) or 0) >= 100 for t in tail):
            continue  # a footnote digit among amounts ("t CO2e 35.796 1 30.584", Drägerwerk): the columns are shifted
        if len(tail) > ncols and re.search(r"(?<![\d.,])\d{1,3} \d{3}(?![\d.,])", " ".join(tail)) and spaced():
            continue  # thousands separated by a space ("7 929 30 490", Allianz): the tokens are not the columns
        m = _match_kpi(out, label, raw, value, unit_of(label), None, caption)
        if m and BY_CODE[m.code].kind == "count" and LINE_THOUSANDS.search(caption + " " + label):
            continue  # headcount printed in thousands: left out rather than rescaled
        if m:
            out[m.code] = Found(m.code, m.value, m.unit, raw, m.reported_unit, s[:600], char, page_at(md, char), 0.6)
    return list(out.values())


def match_xbrl_concept(local_name: str) -> Kpi | None:
    for kpi in KPIS:
        if any(re.search(rx, local_name) for rx in kpi.xbrl):
            return kpi
    return None


__all__ = ["BY_CODE", "Found", "from_lines", "from_text", "line_header", "line_row", "match_xbrl_concept", "normalise", "parse_number", "tables"]
