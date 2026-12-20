"""Parsers for company-compiled consensus documents (PDF, XLSX, HTML).

A third, blocks, has a heading per period, a header line naming the statistics and one row per item (parse_blocks).

Files: PDF (pdfplumber), XLSX (openpyxl) and legacy XLS (BIFF8, read by lines_from_xls without another dependency),
chosen by the file's first bytes. Two layouts cover the documents seen so far:
- rows: one row per line item, numbers grouped by period (Q3 2026, FY2026, ...), each group a fixed sequence of
  statistics. The statistics order is given per source in app/consensus_sources.json ("groups"); rows with fewer
  numbers (an item without a quarterly estimate) are aligned from the right.
- columns: one HTML table per period, metrics as columns and statistics as rows (Average, Median, Minimum,
  Maximum, #Estimates). The period and the as-of date come from the text just before the table.

Every value keeps the issuer's own label. `metric` maps a label to a canonical code only when the label clearly names
a group-level figure; everything else is 'other'.
"""
from __future__ import annotations

import html as htmllib
import io
import re
from html.parser import HTMLParser
from dataclasses import dataclass, field
from datetime import date, datetime

STATS = {"mean", "median", "low", "high", "n", "actual", "skip"}
STAT_WORDS = [
    (re.compile(r"^(average|mean|durchschnitt|mittelwert|consensus|konsens)$", re.I), "mean"),
    (re.compile(r"^median$", re.I), "median"),
    (re.compile(r"^(minimum|min\.?|low|lowest|tief|niedrigste?)$", re.I), "low"),
    (re.compile(r"^(maximum|max\.?|high|highest|hoch|höchste?)$", re.I), "high"),
    (re.compile(r"^(#\s*estimates|# est\.?|number of estimates|no\. of estimates|anzahl|n)$", re.I), "n"),
]
PERIOD_RE = re.compile(r"\b(Q[1-4]|H[12]|[369]M|FY)[ae]?\s*(?:FY\s*)?[/-]?\s*'?((?:20)?\d\d(?:/\d\d)?)?(?=$|[\s)e,;])", re.I)  # Q1a 2024, FYe 2026, Q4 FY26
PERIOD_YEAR_RE = re.compile(PERIOD_RE.pattern + r"|\b(20\d\d)e?(?=$|[\s),;])", re.I)
HEADER_NOISE = re.compile(r"\b(actuals?|estimates?|consensus|prior year|status|mean|median|average|in €m|in eur ?m|ex shl)\b|[()#*]|\d\)", re.I)
YEAR_HEADER_WORDS = re.compile(r"^(20\d\d)e?$|^(actual|actuals|estimates?|consensus|prior|year|status|mean|median|e)$", re.I)
NUM_RE = re.compile(r"^\(?[-–−]?\d[\d.,]*%?\)?$|^(#InvalidPeriod|#N/A|n/a|n\.a\.|–|—)$", re.I)
UNIT_RE = re.compile(r"\((?:in\s+)?([^)]*(?:€|EUR|USD|\$|Euro|million|bn|m\b|%)[^)]*)\)|\[([^\]]+)\]", re.I)
AS_OF_RE = re.compile(r"(?:as (?:at|of)|stand|per)\s*:?\s*([0-9]{1,2}(?:st|nd|rd|th)?[./ ]\s?[0-9A-Za-zä]+[./ ]\s?\d{4}|[A-Z][a-z]+\.? \d{1,2}(?:st|nd|rd|th)?, \d{4}|\d{4}-\d{2}-\d{2})", re.I)
BETWEEN_RE = re.compile(r"between\s+(\d{1,2} \w{3,9} \d{4})\s+and\s+(\d{1,2} \w{3,9} \d{4})", re.I)

METRICS = [  # first match wins; group-level labels only (segment rows carry a "t/o" or a segment prefix)
    ("revenue", re.compile(r"^(total\s+)?(net\s+)?(revenue|revenues|revs|sales|turnover|insurance revenue|umsatz(erlöse)?|umsatzerlöse|versicherungsumsatz|gross revs?)\b", re.I)),
    ("ebitda", re.compile(r"^(adjusted\s+|adj\.\s+)?ebitda\b(?!.*margin)", re.I)),
    ("ebit", re.compile(r"^(adjusted\s+|adj\.\s+|reported\s+)?ebit\b(?!.*margin)(?!da)", re.I)),
    ("ebit_margin", re.compile(r"^(adjusted\s+|adj\.\s+)?ebit\s+margin", re.I)),
    ("net_income", re.compile(r"^(net\s+(income|profit|result)|consolidated (net )?(result|income|profit)|konzernergebnis|group net income|net profit attributable)", re.I)),
    ("eps", re.compile(r"^(adjusted\s+|adj\.\s+|basic\s+|diluted\s+)?(eps|earnings per share|ergebnis je aktie)\b", re.I)),
    ("dps", re.compile(r"^(dps|dividend( per share)?|dividende)\b", re.I)),
    ("fcf", re.compile(r"^(adjusted\s+|adj\.\s+)?(free cash ?flow|fcf)\b", re.I)),
    ("capex", re.compile(r"^(capex|capital expenditure|investitionen)\b", re.I)),
    ("net_debt", re.compile(r"^(net\s+debt|nettofinanzverschuldung|nettoverschuldung)\b", re.I)),
]
TARGET_RE = re.compile(r"(target (share )?price|price target|kursziel)", re.I)
RATING_RE = re.compile(r"^(buy|outperform|overweight|kaufen|hold|neutral|halten|sell|underperform|underweight|verkaufen)\b", re.I)
RATING_MAP = {"buy": "buy", "outperform": "buy", "overweight": "buy", "kaufen": "buy", "hold": "hold", "neutral": "hold",
              "halten": "hold", "sell": "sell", "underperform": "sell", "underweight": "sell", "verkaufen": "sell"}


@dataclass
class Value:
    label: str
    fiscal_year: int
    period: str
    unit: str | None
    metric: str = "other"
    mean: float | None = None
    median: float | None = None
    low: float | None = None
    high: float | None = None
    n: int | None = None


@dataclass
class Parsed:
    values: list[Value] = field(default_factory=list)
    as_of: date | None = None
    n_analysts: int | None = None
    ratings: dict = field(default_factory=dict)
    fill: float = 1.0  # rows layout: share of each row's statistic slots that had a number (1.0 = the layout fits)
    decimal_fit: float = 1.0  # share of unambiguous number tokens (1,5 / 1.50) that agree with the decimal mark used


def to_number(tok: str, decimal: str = ".") -> float | None:
    if re.match(r"^(#InvalidPeriod|#N/A|n/a|n\.a\.|–|—)$", tok.strip(), re.I):
        return None  # placeholder for "no estimate": keeps the column position
    t = tok.strip().replace("−", "-").replace("–", "-").replace(" ", "")
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()").rstrip("%")
    if decimal == ",":
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", "")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v


def parse_date(s: str) -> date | None:
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", s)
    s = re.sub(r"^([A-Za-z]{3,9})\.", r"\1", s.strip())  # "Nov. 20, 2026"
    s = re.sub(r"\s+", " ", s.strip().replace(",", ", ")).replace(" ,", ",")
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y", "%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d", "%d. %B %Y"):
        try:
            return datetime.strptime(s.replace(", ", ", ").strip(), fmt).date()
        except ValueError:
            continue
    return None


GROUP_PREFIX = re.compile(r"^(group|konzern|total group)\s+", re.I)


def metric_of(label: str) -> str:
    """Canonical metric for a label, or 'other'. Segment rows ('t/o', 'of which', 'EMEA: ...') stay 'other'."""
    lab = label.strip()
    if re.match(r"^(t/o|thereof|davon|o/w|of which)\b", lab, re.I) or ":" in lab:
        return "other"
    lab = GROUP_PREFIX.sub("", lab)
    lab = re.sub(r"^(adj\.|adjusted|reported|bereinigte?s?)\s+", "", lab, flags=re.I)
    for code, rx in METRICS:
        if rx.search(lab):
            return code
    return "other"


def _score(label: str) -> int:
    s = 0
    if GROUP_PREFIX.match(label) or re.match(r"^total\b", label, re.I):
        s += 2
    if re.search(r"\$|usd|us gaap|segment|in €\)|tmus", label, re.I):
        s -= 3
    if re.search(r"growth|yoy|margin|%", label, re.I):
        s -= 2
    return s - len(label) // 40


def assign_metrics(values: list[Value]) -> None:
    """At most one label per metric, fiscal year and period carries the canonical code: the most group-level one."""
    best: dict[tuple, Value] = {}
    for v in values:
        code = metric_of(v.label)
        v.metric = "other"
        if code == "other":
            continue
        key = (code, v.fiscal_year, v.period)
        if key not in best or _score(v.label) > _score(best[key].label):
            best[key] = v
    for (code, _, _), v in best.items():
        v.metric = code


def _periods(text: str, default_year: int) -> list[tuple[str, int]]:
    """Ordered period headers found in a header line, e.g. 'Q3/2026 FY2026 FY2027' -> [('Q3', 2026), ('FY', 2026), ...]."""
    out = []
    for m in PERIOD_YEAR_RE.finditer(text):
        p, y, bare = m.group(1), m.group(2), m.group(3)
        if bare:  # a bare year next to period labels: "Q3 25 Q3 26 2025 2026 2027"
            out.append(("FY", int(bare)))
            continue
        if y and "/" in y:  # split fiscal year "25/26": named after the year it ends in
            y = y.split("/")[1]
        year = int(y) + 2000 if y and len(y) == 2 else int(y) if y else None
        out.append((p.upper(), year))
    if out and all(p == "FY" for p, _ in out) and not PERIOD_RE.search(text):
        out = []  # bare years only: handled below with the stricter header test
    if not out:  # a header of bare years: "2026 2027 2028" or "2025 2026e"
        toks = text.split()
        if len(toks) >= 2 and all(YEAR_HEADER_WORDS.match(t) for t in toks):
            out = [("FY", int(t[:4])) for t in toks if re.match(r"^20\d\d", t)]
            if len(out) < 2:
                out = []
    fy = next((y for p, y in out if p == "FY" and y), default_year)
    return [(p, y or fy) for p, y in out]


def _as_of(text: str) -> date | None:
    m = BETWEEN_RE.search(text)
    if m:
        return parse_date(m.group(2))
    m = AS_OF_RE.search(text)
    if not m:
        return None
    d = parse_date(m.group(1))
    us = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", m.group(1).strip())
    if d and us and d > date.today() and int(us.group(2)) <= 12:  # 11/12/2026 read as 11 Dec, in the future: US order
        try:
            d = date(int(us.group(3)), int(us.group(1)), int(us.group(2)))
        except ValueError:
            pass
    return d


def parse_rows(lines: list[str], layout: dict, default_year: int) -> Parsed:
    """Row layout. layout = {"groups": [[stat, ...], ...], "decimal": "." | ",", "header_regex": optional}."""
    decimal = layout.get("decimal", ".")
    groups: list[list[str]] = layout["groups"]
    res = Parsed(as_of=_as_of("\n".join(lines[:15])))
    periods: list[tuple[str, int]] = []
    pending: list[tuple[str, int]] = []  # period headers may be spread over several lines (one per column)
    unit = None
    fills: list[float] = []
    drop = int(layout.get("drop_tail", 0))  # trailing columns that are not estimates (e.g. the company's guidance)
    for line in lines:
        toks = line.split()
        found = _periods(line, default_year)
        if drop and not found and len(toks) > drop:
            toks = toks[:-drop]
        nums = []
        while toks and NUM_RE.match(toks[-1]):
            nums.insert(0, toks.pop())
        label = " ".join(toks).strip(" :")
        stripped = PERIOD_YEAR_RE.sub("", AS_OF_RE.sub("", line))
        rest = re.sub(r"\s+|\b[EA]\b", "", HEADER_NOISE.sub("", stripped))
        loose = [t for t in stripped.split() if NUM_RE.match(t)]
        # a header line: (almost) only period labels; a longer caption is allowed next to three or more periods
        if found and not loose and (len(rest) <= 12 or len(found) >= 3 and len(rest) <= 45):
            pending += found
            continue
        if nums and len(pending) >= 2:
            fy = next((y for p, y in pending if p == "FY"), default_year)
            periods = [(p, y if p == "FY" or y != default_year else fy) for p, y in pending]
            pending = []
        if not nums:
            m = UNIT_RE.search(line)
            if m:
                unit = (m.group(1) or m.group(2)).strip()
            continue
        if not periods or not label or len(label) < 2:
            continue
        # statistics per period: the first group may differ (e.g. an actual column for the quarter); later groups repeat
        seq: list[tuple[int, str]] = []
        for i in range(len(periods)):
            g = groups[i] if i < len(groups) else groups[-1]
            seq += [(i, s) for s in g]
        if len(nums) > len(seq):
            continue
        fills.append(len(nums) / len(seq))
        seq = seq[len(seq) - len(nums):]  # align from the right
        row_unit = None
        m = UNIT_RE.search(label)
        if m:
            row_unit = (m.group(1) or m.group(2)).strip()
        pct = any(n.endswith("%") for n in nums)
        per: dict[int, Value] = {}
        for (i, stat), tok in zip(seq, nums, strict=True):
            if stat == "skip":
                continue
            p, y = periods[i]
            v = per.setdefault(i, Value(label=label, fiscal_year=y, period=p, unit="%" if pct else row_unit or unit))
            x = to_number(tok, decimal)
            if stat == "n":
                v.n = int(x) if x is not None else None
            elif stat in ("mean", "median", "low", "high"):
                setattr(v, stat, x)
        if TARGET_RE.search(label):
            first = per.get(min(per)) if per else None
            if first:
                res.ratings.update(target_price_mean=first.mean, target_price_median=first.median,
                                   target_price_low=first.low, target_price_high=first.high)
            continue
        for v in per.values():
            if any(getattr(v, s) is not None for s in ("mean", "median", "low", "high")):
                res.values.append(v)
    assign_metrics(res.values)
    res.n_analysts = max((v.n for v in res.values if v.n), default=None)
    res.fill = sum(fills) / len(fills) if fills else 0.0
    return res


def _cells(tr: str) -> list[str]:
    return [htmllib.unescape(re.sub(r"<[^>]+>", " ", c)).replace(" ", " ").strip()
            for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S | re.I)]


class _TextLines(HTMLParser):
    """Visible text of an HTML fragment, one line per text node; script and style content is skipped.
    A real parser instead of regular expressions, so unusual end tags (</script >) cannot leak code."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.lines.extend(ln.strip() for ln in data.replace("\xa0", " ").splitlines())


def _text(fragment: str) -> list[str]:
    p = _TextLines()
    p.feed(fragment)
    p.close()
    return [ln for ln in p.lines if ln]


def _stat(word: str) -> str | None:
    w = re.sub(r"\s+", " ", word.strip())
    for rx, s in STAT_WORDS:
        if rx.match(w):
            return s
    return None


def parse_html_columns(page: str, default_year: int, decimal: str = ".") -> Parsed:
    """Column layout: one table per period, statistics as rows."""
    res = Parsed()
    pos = 0
    period: tuple[str, int] | None = None
    for m in re.finditer(r"<table.*?</table>", page, re.S | re.I):
        before = _text(page[pos:m.start()])
        pos = m.end()
        segment = None
        for ln in before:
            found = _periods(AS_OF_RE.sub("", ln), default_year)  # "Consensus FY 2026 as at October 20, 2026"
            if found:
                period = found[-1] if len(found) == 1 else period
                d = _as_of(ln)
                res.as_of = res.as_of or d
        if before and not _periods(before[-1], default_year) and len(before[-1]) <= 40:
            segment = before[-1]
        if not period:
            continue
        rows = [_cells(tr) for tr in re.findall(r"<tr.*?</tr>", m.group(0), re.S | re.I)]
        if len(rows) < 2:
            continue
        header = rows[0]
        stat_rows = [(r[0], r[1:]) for r in rows[1:] if r and _stat(r[0])]
        if not stat_rows:
            continue
        for j, label in enumerate(header[1:]):
            if not label:
                continue
            full = f"{segment}: {label}" if segment else label
            v = Value(label=full, fiscal_year=period[1], period=period[0], unit=None)
            for word, vals in stat_rows:
                if j >= len(vals):
                    continue
                tok = vals[j]
                if tok.endswith("%"):
                    v.unit = "%"
                x = to_number(tok, decimal)
                s = _stat(word)
                if s == "n":
                    v.n = int(x) if x is not None else None
                elif s:
                    setattr(v, s, x)
            if any(getattr(v, s) is not None for s in ("mean", "median", "low", "high")):
                res.values.append(v)
    assign_metrics(res.values)
    res.n_analysts = max((v.n for v in res.values if v.n), default=None)
    return res


def lines_from_pdf(raw: bytes) -> list[str]:
    import pdfplumber

    out: list[str] = []
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        for page in pdf.pages[:6]:
            out += (page.extract_text() or "").splitlines()
    return out


def lines_from_xlsx(raw: bytes) -> list[str]:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    out = []

    def show(cell) -> str:
        c = cell.value
        if c is None:
            return ""
        if isinstance(c, (int, float)) and not isinstance(c, bool) and "%" in (getattr(cell, "number_format", "") or ""):
            return f"{c * 100:.6g}%"  # a percentage cell holds the fraction
        return f"{c:.6g}" if isinstance(c, float) else str(c)

    for ws in wb.worksheets[:3]:
        for r in ws.iter_rows():
            cells = [show(c).strip() for c in r]
            cells = [c.replace(" ", " ") if not NUM_RE.match(c) else c for c in cells if c]
            if cells:
                out.append(" ".join(cells).replace(" ", " "))
    return out


def lines_from_html_rows(page: str) -> list[str]:
    """Rows of the tables that carry a period header (cookie banners and navigation tables are skipped)."""
    out = _text(re.split(r"<table", page, maxsplit=1, flags=re.I)[0])[-10:]
    for table in re.findall(r"<table.*?</table>", page, re.S | re.I):
        rows = [" ".join(c for c in _cells(tr) if c) for tr in re.findall(r"<tr.*?</tr>", table, re.S | re.I)]
        rows = [r for r in rows if r]
        if any(len(_periods(r, 2000)) >= 2 for r in rows[:4]):
            out += rows
    return out


# ── legacy Excel (.xls, BIFF8 in an OLE2 compound file): no extra dependency ─────────────────

OLE_MAGIC = bytes.fromhex("D0CF11E0A1B11AE1")


def _ole_stream(raw: bytes, names: tuple[str, ...] = ("Workbook", "Book")) -> bytes:
    """One stream of an OLE2 compound file (MS-CFB), read through the FAT (and the mini FAT for small streams)."""
    import struct

    if raw[:8] != OLE_MAGIC:
        raise ValueError("not an OLE2 file")
    ssz = 1 << struct.unpack_from("<H", raw, 0x1E)[0]
    mssz = 1 << struct.unpack_from("<H", raw, 0x20)[0]
    dir_start, = struct.unpack_from("<I", raw, 0x30)
    cutoff, mfat_start, n_mfat, dif_start, n_dif = struct.unpack_from("<IIIII", raw, 0x38)
    sector = lambda i: raw[(i + 1) * ssz:(i + 2) * ssz]  # noqa: E731
    difat = list(struct.unpack_from("<109I", raw, 0x4C))
    d = dif_start
    for _ in range(n_dif):
        if d >= 0xFFFFFFFA:
            break
        vals = struct.unpack_from(f"<{ssz // 4}I", sector(d))
        difat += vals[:-1]
        d = vals[-1]
    fat: list[int] = []
    for s in difat:
        if s < 0xFFFFFFFA:
            fat += struct.unpack_from(f"<{ssz // 4}I", sector(s))

    def chain(start: int, table: list[int]) -> list[int]:
        out, s = [], start
        while s < 0xFFFFFFFA and s < len(table) and len(out) <= len(table):
            out.append(s)
            s = table[s]
        return out

    dir_bytes = b"".join(sector(s) for s in chain(dir_start, fat))
    entries = []
    for off in range(0, len(dir_bytes) - 127, 128):
        e = dir_bytes[off:off + 128]
        nlen, = struct.unpack_from("<H", e, 0x40)
        name = e[:max(nlen - 2, 0)].decode("utf-16-le", "replace")
        start, size = struct.unpack_from("<II", e, 0x74)
        entries.append((name, e[0x42], start, size))
    root = next(e for e in entries if e[1] == 5)
    for want in names:
        for name, kind, start, size in entries:
            if kind != 2 or name != want:
                continue
            if size >= cutoff:
                return b"".join(sector(s) for s in chain(start, fat))[:size]
            mini = b"".join(sector(s) for s in chain(root[2], fat))
            mfat: list[int] = []
            for s in chain(mfat_start, fat)[:n_mfat]:
                mfat += struct.unpack_from(f"<{ssz // 4}I", sector(s))
            return b"".join(mini[s * mssz:(s + 1) * mssz] for s in chain(start, mfat))[:size]
    raise ValueError("no workbook stream")


def _rk(v: int) -> float:
    import struct

    x = float(v >> 2) if v & 2 else struct.unpack("<d", struct.pack("<Q", (v & 0xFFFFFFFC) << 32))[0]
    if v & 2 and v & 0x80000000:  # signed 30-bit integer
        x = float((v >> 2) - (1 << 30))
    return x / 100 if v & 1 else x


class _Segments:
    """Bytes of a record and its CONTINUE records; strings that cross a boundary restate their encoding flag there."""

    def __init__(self, parts: list[bytes]) -> None:
        self.parts, self.i, self.o = parts, 0, 0

    def _left(self) -> int:
        return len(self.parts[self.i]) - self.o

    def read(self, n: int) -> bytes:
        out = b""
        while n > 0 and self.i < len(self.parts):
            if self._left() == 0:
                self.i, self.o = self.i + 1, 0
                continue
            k = min(n, self._left())
            out += self.parts[self.i][self.o:self.o + k]
            self.o += k
            n -= k
        return out

    def chars(self, cch: int, high: bool) -> str:
        out = []
        while cch > 0 and self.i < len(self.parts):
            if self._left() == 0:
                self.i, self.o = self.i + 1, 0
                if self.i >= len(self.parts):
                    break
                high = bool(self.read(1)[0] & 1)
                continue
            k = min(cch, self._left() // (2 if high else 1))
            if k == 0:  # a half character at the boundary: should not happen, stop cleanly
                break
            b = self.read(k * (2 if high else 1))
            out.append(b.decode("utf-16-le" if high else "latin-1", "replace"))
            cch -= k
        return "".join(out)


def _xl_string(seg: _Segments, len_bytes: int = 2) -> str:
    import struct

    cch = struct.unpack("<H" if len_bytes == 2 else "<B", seg.read(len_bytes))[0]
    flags = seg.read(1)[0]
    runs = struct.unpack("<H", seg.read(2))[0] if flags & 8 else 0
    ext = struct.unpack("<I", seg.read(4))[0] if flags & 4 else 0
    s = seg.chars(cch, bool(flags & 1))
    seg.read(4 * runs + ext)
    return s


def lines_from_xls(raw: bytes) -> list[str]:
    """Visible cell values of the first three worksheets of a BIFF8 workbook, one line per row (like lines_from_xlsx)."""
    import struct

    wb = _ole_stream(raw)
    recs: list[tuple[int, bytes]] = []
    pos = 0
    while pos + 4 <= len(wb):
        rt, ln = struct.unpack_from("<HH", wb, pos)
        recs.append((rt, wb[pos + 4:pos + 4 + ln]))
        pos += 4 + ln
    sst: list[str] = []
    sheets: list[dict[tuple[int, int], str]] = []
    stack: list[dict | None] = []  # substreams (globals, worksheets, embedded charts) open BOF ... EOF
    cur: dict[tuple[int, int], str] | None = None
    pending_formula: tuple[int, int] | None = None
    for i, (rt, d) in enumerate(recs):
        if rt == 0x0809:  # BOF: a worksheet substream has type 0x10
            sub = struct.unpack_from("<H", d, 2)[0] if len(d) >= 4 else 0
            cur = {} if sub == 0x10 else None
            if cur is not None:
                sheets.append(cur)
            stack.append(cur)
            continue
        if rt == 0x000A:  # EOF
            if stack:
                stack.pop()
            cur = stack[-1] if stack else None
            continue
        if rt == 0x00FC:  # SST (+ CONTINUE)
            parts = [d[8:]]
            j = i + 1
            while j < len(recs) and recs[j][0] == 0x003C:
                parts.append(recs[j][1])
                j += 1
            seg = _Segments(parts)
            for _ in range(struct.unpack_from("<I", d, 4)[0]):
                if seg.i >= len(parts):
                    break
                sst.append(_xl_string(seg))
            continue
        if cur is None:
            continue
        if rt == 0x00FD and len(d) >= 10:  # LABELSST
            r, c, _, k = struct.unpack_from("<HHHI", d)
            cur[(r, c)] = sst[k] if k < len(sst) else ""
        elif rt == 0x0203 and len(d) >= 14:  # NUMBER
            r, c, _, x = struct.unpack_from("<HHHd", d)
            cur[(r, c)] = f"{x:.6g}"
        elif rt == 0x027E and len(d) >= 10:  # RK
            r, c, _, v = struct.unpack_from("<HHHI", d)
            cur[(r, c)] = f"{_rk(v):.6g}"
        elif rt == 0x00BD and len(d) >= 6:  # MULRK
            r, c0 = struct.unpack_from("<HH", d)
            for k in range((len(d) - 6) // 6):
                cur[(r, c0 + k)] = f"{_rk(struct.unpack_from('<I', d, 4 + 6 * k + 2)[0]):.6g}"
        elif rt == 0x0204 and len(d) >= 8:  # LABEL
            r, c = struct.unpack_from("<HH", d)
            cur[(r, c)] = _xl_string(_Segments([d[6:]]))
        elif rt == 0x0006 and len(d) >= 14:  # FORMULA: the cached result
            r, c = struct.unpack_from("<HH", d)
            res = d[6:14]
            if res[6:8] != b"\xff\xff":
                cur[(r, c)] = f"{struct.unpack('<d', res)[0]:.6g}"
            elif res[0] == 0:
                pending_formula = (r, c)
            continue
        elif rt == 0x0207 and pending_formula:  # STRING: a formula's text result
            cur[pending_formula] = _xl_string(_Segments([d]))
        pending_formula = None
    out = []
    for cells in sheets[:3]:
        for r in sorted({r for r, _ in cells}):
            vals = [cells[(r, c)].strip() for c in sorted(c for rr, c in cells if rr == r)]
            vals = [v.replace("\xa0", " ") for v in vals if v.strip()]
            if vals:
                out.append(" ".join(vals))
    return out


def decimal_fit(lines: list[str], decimal: str) -> float:
    """Share of tokens with one or two digits after a single separator ("43,6", "0.48") that use `decimal` as the
    decimal mark; 1.0 when there is no such token. Three digits after the mark ("4.640") are ambiguous and not counted."""
    comma = dot = 0
    for ln in lines:
        for t in ln.split():
            t = t.strip("()%")
            if re.fullmatch(r"[-–−]?\d+,\d{1,2}", t):
                comma += 1
            elif re.fullmatch(r"[-–−]?\d+\.\d{1,2}", t):
                dot += 1
    if not comma + dot:
        return 1.0
    return (comma if decimal == "," else dot) / (comma + dot)


def document_lines(raw: bytes, fmt: str) -> list[str]:
    """Text lines of a document; the format comes from the file's first bytes (a link's extension can be wrong)."""
    if fmt == "html":
        return lines_from_html_rows(raw.decode("utf-8", "replace"))
    if raw[:8] == OLE_MAGIC:  # .xls
        return lines_from_xls(raw)
    if raw[:2] == b"PK":  # .xlsx
        return lines_from_xlsx(raw)
    return lines_from_pdf(raw)


def parse_lines(lines: list[str], layout: dict, default_year: int) -> Parsed:
    kind = layout.get("kind", "rows")
    dec = layout.get("decimal", ".")
    if kind == "statrows":
        p = parse_stat_rows(lines, default_year, dec)
    elif kind == "blocks":
        p = parse_blocks(lines, default_year, dec)
    elif kind == "countblock":
        p = parse_count_block(lines, default_year, dec)
    else:
        p = parse_rows(lines, layout, default_year)
    if p.values:
        p.decimal_fit = decimal_fit(lines, dec)
    return p


def parse_document(raw: bytes, fmt: str, layout: dict, default_year: int, lines: list[str] | None = None) -> Parsed:
    if fmt == "html" and layout.get("kind") == "columns":
        return parse_html_columns(raw.decode("utf-8", "replace"), default_year, layout.get("decimal", "."))
    return parse_lines(document_lines(raw, fmt) if lines is None else lines, layout, default_year)


STAT_TAIL = re.compile(r"^(.*?)\s*[-–]?\s*(number of estimates|#\s*(?:of\s+)?estimates|no\. of estimates|highest|lowest|maximum|minimum"
                       r"|median|consensus(?:\s*\((?:mean|median|average)\))?|mean|average)$", re.I)


def parse_stat_rows(lines: list[str], default_year: int, decimal: str = ".") -> Parsed:
    """Stat-row layout: an item line (label, optionally with the mean) followed by one line per statistic
    ("- Highest", "- Median", "Maximum", "- Number of Estimates" ...). Values are aligned to the period header from
    the right (actual columns carry only the consensus line)."""
    res = Parsed(as_of=_as_of("\n".join(lines[:15])))
    periods: list[tuple[str, int]] = []
    pending: list[tuple[str, int]] = []
    item: dict[int, Value] | None = None
    unit = None
    label = None
    header = " ".join(lines[:3])
    for line in lines:
        toks = line.split()
        nums = []
        while toks and NUM_RE.match(toks[-1]):
            nums.insert(0, toks.pop())
        text = " ".join(toks).strip(" :-–")
        found = _periods(line, default_year)
        stripped = PERIOD_YEAR_RE.sub("", line)
        if found and not [t for t in stripped.split() if NUM_RE.match(t)] and len(re.sub(r"\s+", "", HEADER_NOISE.sub("", stripped))) <= 24:
            pending += found
            header += " " + line
            continue
        if pending and len(pending) >= 2:
            periods, pending = pending, []
        if not periods:
            continue
        words = text.split()
        stat = _stat(text) or {"consensus": "mean"}.get(text.lower())
        m = STAT_TAIL.match(text)
        if not stat and m and m.group(1).strip(" :-–") and nums:  # "Revenue Number of Estimates 11 11 14" (HTML rows)
            pre, word = m.group(1).strip(" :-–"), m.group(2).lower()
            stat = "n" if "estimates" in word else "median" if "median" in word else _stat(word) or "mean"
            if pre != label:
                if item:
                    res.values += [v for v in item.values() if any(getattr(v, a) is not None for a in ("mean", "median", "low", "high"))]
                label, item = pre, {}
                mu = UNIT_RE.search(pre)
                unit = (mu.group(1) or mu.group(2)).strip() if mu else None
        if not stat and 1 < len(words) <= 3 and len({_stat(w) for w in words} - {None}) == 1:
            stat = _stat(words[0]) or _stat(words[-1])  # bilingual labels: "Maximum Maximum", "Minimum Minimum"
        if stat and item is not None and nums:
            vals = nums[-len(periods):]
            for k, tok in enumerate(vals):
                i = len(periods) - len(vals) + k
                p, y = periods[i]
                v = item.setdefault(i, Value(label=label, fiscal_year=y, period=p, unit=unit))
                x = to_number(tok, decimal)
                if tok.endswith("%"):
                    v.unit = "%"
                if stat == "n":
                    v.n = int(x) if x is not None else None
                else:
                    setattr(v, stat, x)
            continue
        if text and not stat:  # a new item
            if item:
                res.values += [v for v in item.values() if any(getattr(v, a) is not None for a in ("mean", "median", "low", "high"))]
            label, item = text, {}
            m = UNIT_RE.search(text)
            unit = (m.group(1) or m.group(2)).strip() if m else None
            if nums:  # the item line carries the mean (one value per period, from the right)
                vals = nums[-len(periods):]
                for k, tok in enumerate(vals):
                    i = len(periods) - len(vals) + k
                    p, y = periods[i]
                    item[i] = Value(label=label, fiscal_year=y, period=p, unit="%" if tok.endswith("%") else unit)
                    # the item line holds the median when the header says so (e.g. "Median (in €m) FY 2026 ...")
                    median_only = re.search(r"median", header, re.I) and not re.search(r"\b(mean|average|durchschnitt)\b", header, re.I)
                    setattr(item[i], "median" if median_only else "mean", to_number(tok, decimal))
            else:
                for v in item.values():
                    v.unit = unit
    if item:
        res.values += [v for v in item.values() if any(getattr(v, a) is not None for a in ("mean", "median", "low", "high"))]
    # an item whose values are all "actuals" (no spread) still counts; keep labels unique
    assign_metrics(res.values)
    res.n_analysts = max((v.n for v in res.values if v.n), default=None)
    return res


STAT_SCAN = re.compile(r"#\s*estimates|# est\.?|number of estimates|no\. of estimates|anzahl|average|mean|durchschnitt"
                       r"|mittelwert|median|minimum|min\.|lowest|low|tief|maximum|max\.|highest|high|hoch", re.I)


def _stat_header(line: str) -> list[str] | None:
    """Statistics named in a column header line ("Million € Average High Low"), in order; None if it is not one."""
    if any(NUM_RE.match(t) and re.search(r"\d", t) for t in line.split()):
        return None
    stats = [_stat(m.group(0)) or ("low" if m.group(0).lower() in ("min.",) else "high" if m.group(0).lower() == "max." else None)
             for m in STAT_SCAN.finditer(line)]
    stats = [s for s in stats if s]
    return stats if len(stats) >= 2 and len(set(stats)) == len(stats) else None


def parse_blocks(lines: list[str], default_year: int, decimal: str = ".") -> Parsed:
    """Block layout: a heading names the period ("Analyst Estimates - FY 2026"), a header line names the statistics
    ("Million € Average High Low"), then one row per item with one number per statistic. A short line without numbers
    inside a block names a segment ("Chemicals"); its rows are labelled "Chemicals: Sales" and stay 'other'."""
    res = Parsed(as_of=_as_of("\n".join(lines[:15])))
    period: tuple[str, int] | None = None
    stats: list[str] | None = None
    unit = None
    segment = None
    fills: list[float] = []
    for line in lines:
        toks = line.split()
        nums = []
        while toks and NUM_RE.match(toks[-1]):
            nums.insert(0, toks.pop())
        label = " ".join(toks).strip(" :-–")
        hdr = _stat_header(line)
        if hdr:
            stats = hdr
            m = re.sub(STAT_SCAN, "", line).strip()
            unit = m or unit
            continue
        plain = AS_OF_RE.sub("", line)
        found = _periods(plain, default_year)
        if len(found) == 1 and not [t for t in PERIOD_YEAR_RE.sub("", plain).split() if NUM_RE.match(t)]:
            period, stats, segment = found[0], None, None  # a heading: "Analyst Estimates - FY 2026"
            continue
        if not nums:
            if label and len(label) <= 40 and period and stats:
                segment = label
            continue
        if not stats or not label:
            continue
        if len(nums) != len(stats):
            fills.append(0.0)
            continue
        fills.append(1.0)
        row_unit = None
        m = UNIT_RE.search(label)
        if m:
            row_unit = (m.group(1) or m.group(2)).strip()
        if TARGET_RE.search(label):
            for s, tok in zip(stats, nums):
                if s in ("mean", "median", "low", "high"):
                    res.ratings[f"target_price_{s}"] = to_number(tok, decimal)
            continue
        if not period:
            continue
        v = Value(label=f"{segment}: {label}" if segment else label, fiscal_year=period[1], period=period[0],
                  unit="%" if any(t.endswith("%") for t in nums) else row_unit or unit)
        for s, tok in zip(stats, nums):
            x = to_number(tok, decimal)
            if s == "n":
                v.n = int(x) if x is not None else None
            elif s in ("mean", "median", "low", "high"):
                setattr(v, s, x)
        if any(getattr(v, s) is not None for s in ("mean", "median", "low", "high")):
            res.values.append(v)
    assign_metrics(res.values)
    res.n_analysts = max((v.n for v in res.values if v.n), default=None)
    res.fill = sum(fills) / len(fills) if fills else 0.0
    return res


COUNT_MARK = re.compile(r"#\s*(of\s+)?estimates|number of estimates|no\. of estimates|anzahl (der )?sch(ä|ae)tzungen", re.I)
UNIT_TOKEN = re.compile(r"^(€m|€bn|€|EURm|EUR m|EUR|USDm|\$m|%|€/share|EUR/share|x|bp)$", re.I)


def parse_count_block(lines: list[str], default_year: int, decimal: str = ".") -> Parsed:
    """Count-block layout: a header of periods followed by "# Estimates", a line marking each period column Actual or
    Estimate, then rows of one value per column and, at the end, the number of estimates per estimate column
    ("Digital Industries €m 5511 5659.08 18377 20124.1 21994.4 19 19 19 0"). Values are means; actual columns are
    skipped. A line without numbers names the section ("Orders"); rows are labelled "Orders: Digital Industries"."""
    res = Parsed(as_of=_as_of("\n".join(lines[:15])))
    periods: list[tuple[str, int]] = []
    est: list[int] = []
    section = None
    fills: list[float] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        m = COUNT_MARK.search(line)
        if m and not periods:
            periods = _periods(line[:m.start()], default_year)
            if len(periods) < 2:
                periods = []
                continue
            flags = re.findall(r"\b(actuals?|estimates?|consensus|forecast)\b", lines[i] if i < len(lines) else "", re.I)
            if flags:
                i += 1
                flags = flags[:len(periods)]
                est = [k for k, f in enumerate(flags) if not f.lower().startswith("actual")]
            else:
                est = list(range(len(periods)))
            continue
        if not periods or not est:
            continue
        toks = line.split()
        nums = []
        while toks and NUM_RE.match(toks[-1]):
            nums.insert(0, toks.pop())
        unit = toks.pop() if len(toks) > 1 and UNIT_TOKEN.match(toks[-1]) else None
        label = " ".join(toks).strip(" :")
        if not nums:
            if label and len(label) <= 60:
                section = label.rstrip(":")
            continue
        if not label or len(nums) <= len(est):
            continue
        counts, vals = nums[-len(est):], nums[:-len(est)]
        if len(vals) > len(periods):
            fills.append(0.0)
            continue
        fills.append(1.0)
        full = label if not section or label.lower().startswith(section.lower()[:12]) else f"{section}: {label}"
        if TARGET_RE.search(label):
            continue
        for k, col in enumerate(est):
            if col >= len(vals):
                continue
            x = to_number(vals[col], decimal)
            n = to_number(counts[k], decimal)
            if x is None or not n:
                continue
            p, y = periods[col]
            res.values.append(Value(label=full, fiscal_year=y, period=p, unit="%" if vals[col].endswith("%") else unit,
                                    mean=x, n=int(n)))
    # one label per period: a repeated period column (e.g. "FY27" and "FY27 ex SHL") keeps the first value
    seen: set[tuple] = set()
    res.values = [v for v in res.values if not ((v.label, v.fiscal_year, v.period) in seen or seen.add((v.label, v.fiscal_year, v.period)))]
    assign_metrics(res.values)
    res.n_analysts = max((v.n for v in res.values if v.n), default=None)
    res.fill = sum(fills) / len(fills) if fills else 0.0
    return res


ROW_LAYOUTS = [  # statistics order per period group, most common first; the first group may differ
    [["mean", "low", "median", "high", "n"]],
    [["actual"], ["mean", "low", "median", "high", "n"]],
    [["mean", "median", "low", "high", "n"]],
    [["median", "n", "high", "low", "mean"]],
    [["mean", "high", "low", "n"]],
    [["mean", "low", "high", "n"]],
    [["n", "mean", "median", "low", "high"]],
    [["n", "mean", "low", "high"]],
    [["mean", "median", "high", "low", "n"]],
    [["mean", "n"]],
    [["mean"]],
    [["median"]],
]


def plausibility(p: Parsed) -> float:
    """Share of values whose statistics are ordered as they must be (low <= mean, median <= high; n a small count)."""
    if not p.values:
        return 0.0
    ok = 0
    for v in p.values:
        good = True
        lo, hi = v.low, v.high
        if lo is not None and hi is not None and lo > hi:  # cost lines: some issuers order low/high by absolute value
            lo, hi = hi, lo
        for x in (v.mean, v.median):
            if x is not None and lo is not None and hi is not None and not (lo - 1e-9 <= x <= hi + 1e-9):
                good = False
        if v.n is not None and not (0 < v.n < 100):
            good = False
        ok += good
    return ok / len(p.values)


def parse_auto(raw: bytes, fmt: str, default_year: int, layout: dict | None = None) -> tuple[Parsed, dict]:
    """Try the configured layout, else every known layout; keep the most plausible result with the most values."""
    tries: list[dict] = []
    if layout:
        tries.append(layout)
    if fmt == "html":
        tries.append({"kind": "columns"})
    for dec in (".", ","):
        tries.append({"kind": "statrows", "decimal": dec})
        tries.append({"kind": "blocks", "decimal": dec})
        tries.append({"kind": "countblock", "decimal": dec})
        tries += [{"kind": "rows", "groups": g, "decimal": dec} for g in ROW_LAYOUTS]
    best: tuple[float, Parsed, dict] | None = None
    try:
        lines = document_lines(raw, fmt)
    except Exception:  # noqa: BLE001 - unreadable file: only the HTML column layout can still be tried
        lines = []
    for lay in tries:
        try:
            p = parse_document(raw, fmt, lay, default_year, lines)
        except Exception:  # noqa: BLE001 - a layout that does not fit the document is skipped
            continue
        # values that carry a spread (two or more of low, high, median, n) show the layout fits; mean-only fits anything
        rich = sum((v.mean is not None or v.median is not None) and sum(x is not None for x in (v.low, v.high, v.n)) >= 1
                   for v in p.values)
        score = plausibility(p) * 1000 + p.fill * 600 + p.decimal_fit * 400 + rich * 3 + min(len(p.values), 500) * 0.1
        if p.values and plausibility(p) >= 0.9 and (best is None or score > best[0]):
            best = (score, p, lay)
    if best is None:
        return Parsed(), {}
    p = best[1]
    p.values = [v for v in p.values if not _looks_actual(v, p.as_of or date.today())]
    assign_metrics(p.values)
    return p, best[2]


def _period_end(v: Value) -> date:
    m = {"Q1": 3, "Q2": 6, "Q3": 9, "Q4": 12, "H1": 6, "H2": 12, "3M": 3, "6M": 6, "9M": 9}.get(v.period, 12)
    return date(v.fiscal_year, m, 28)


def _looks_actual(v: Value, as_of: date) -> bool:
    """A single value for a period that ended before the consensus date is a reported actual, not an estimate."""
    spread = any(x is not None for x in (v.low, v.high, v.median, v.n))
    return not spread and _period_end(v) < as_of


LINK_WORDS = re.compile(r"consensus|konsens|analyst(s|en)?[\s_-]*(estimates|schätzungen|schaetzungen|expectations|erwartungen)"
                        r"|estimates[\s_-]*consensus|market[\s_-]*expectations", re.I)
FILE_LINK_RE = re.compile(r"\.(pdf|xlsx|xls|csv)(\?|$|/)", re.I)
