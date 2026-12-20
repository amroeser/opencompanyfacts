"""Revenue by segment from segment notes printed as columns (one column per segment), read with character positions.

Most annual reports print the IFRS 8 segment note as a matrix: the segments are column headers ("Crop Science",
"Pharmaceuticals", ..., "Group"), often with two year columns each, and the rows are the measures ("External sales",
"Intersegment sales", "EBITDA", ...). The text layer turns such a table into a header block and number rows without
the names next to the numbers, so app.financials_pdf.segments (row tables) cannot read it. This module reads the page's
characters with their x positions (pdfplumber):

1. the revenue row: a line whose label names external revenue / net sales / Außenumsatz, followed by numbers;
2. the year header above it (a line of years only), when printed: each number column gets the year whose x position is
   nearest, and only the fiscal-year columns are kept; a segment's columns are the run in which the years repeat;
3. the segment names: the header lines above the row (up to a caption or running text that crosses from the row-label
   column into the number columns), each word assigned to the segment column its centre stands over;
4. total, subtotal and reconciliation columns: a column headed "Group"/"Konzern"/"Total" or equal to the sum of the
   columns before it is a total (dropped, it ends the table); a column equal to the sum of the segments since the
   previous subtotal is a subtotal (dropped, its parts kept); consolidation/reconciliation columns count in the sum,
   are not stored as segments.

The same rule as for row tables decides (nothing is guessed): the kept columns must add up to the group's revenue of
the fiscal year (financial_values) within SUM_TOLERANCE at the printed scale or a scale of 1, 1e3, 1e6, 1e9; without a
stored group revenue a printed total column and a printed scale are required. Every segment needs a printed name.
Pure functions over character dicts (text, x0, x1, top, size), tested without PDFs in tests/api/test_segment_columns.py.
"""
from __future__ import annotations

import re

from app.esg.extract import parse_number
from app.financials_pdf.segments import SUM_TOLERANCE, clean_member, printed_scale

REV_ROW = re.compile(
    r"(?i)^(?:total\s+)?(?:net\s+)?(?:external\s+)?(?:revenues?|sales|net\s+sales|sales\s+revenues?|turnover|umsatz|umsatzerlöse|"
    r"außenumsatz(?:erlöse)?|außenumsätze|erlöse)"
    r"(?:\s*\((?:external|extern|third[- ]part(?:y|ies)|with\s+third\s+parties|mit\s+dritten|from\s+external\s+customers|"
    r"inkl\.[^)]{0,40}|incl\.[^)]{0,40})\)|\s+(?:from|with)\s+(?:external\s+customers|third\s+parties|customers)|"
    r"\s+mit\s+(?:externen\s+)?(?:kunden|dritten)|\s+(?:extern|external|von\s+dritten))?\s*\d?\)?$")
TOTAL_COL = re.compile(r"(?i)^(?:total|group|konzern|summe|gesamt|insgesamt)\b|\b(?:group|konzern|gesamt|total)$")
RECON_COL = re.compile(r"(?i)consolidat|reconcil|eliminat|überleitung|konsolidierung|corporate\s*/|überleitungs|"
                       r"intersegment|überleitungsrechnung")
YEAR = re.compile(r"^(?:FY\s*|GJ\s*)?(20\d\d)(?:/\d\d)?[¹²³⁴⁵*]?$")
REGION = re.compile(r"(?i)europ|america|amerika|asia|asien|africa|afrika|ozeanien|oceania|pacific|germany|deutschland|inland|ausland|emea|apac|china|"
                    r"rest of (?:the )?world|middle east|nordic|japan|north|south|übrige welt")
SUBTOTAL_COL = re.compile(r"(?i)reportable\s+segments|total\s+(?:reportable\s+)?segments?|segments?\s+total|summe\s+(?:der\s+)?segmente|"
                          r"segmente\s+gesamt|operating\s+business(?:\s+units)?$")
MAX_HEADER_LINES = 9
# a header name that is a fragment (starts with "&" or a dash, ends hyphenated, repeats a word) or names the table
# rather than a segment: the columns were not separated cleanly, so the table is not used
BAD_LABEL = re.compile(r"(?i)^[&–—/,+-]|-$|\b(\w{3,})\s+\1\b|\breportable\b|^segments?\b|\bsegments?$|\w-\s.*\w-\s|"
                       r"\b(?:are|is|the|to|of)\s+(?:allocated|the|segments)\b|(?:^|\s)[A-Za-z]\s[a-z]{3,}")
WHY: list = []  # where the last revenue rows were rejected (diagnostics only)


def _no(reason) -> None:
    del WHY[:-20]
    WHY.append(reason)
    return None


def lines_of(chars: list[dict], tol: float = 2.0) -> list[list[dict]]:
    """Characters grouped into text lines (same top within tol points), each sorted left to right. Spaces are kept:
    they separate words (words_of)."""
    out: list[list[dict]] = []
    for c in sorted((c for c in chars if c["text"] and c["x0"] >= 0), key=lambda c: (round(c["top"]), c["x0"])):
        if out and abs(out[-1][0]["top"] - c["top"]) <= tol:
            out[-1].append(c)
        else:
            out.append([c])
    return [sorted(ln, key=lambda c: c["x0"]) for ln in out if any(c["text"].strip() for c in ln)]


def words_of(line: list[dict]) -> list[dict]:
    """Words of a line: characters split at a space or at a gap wider than 0.3 of the font size."""
    words: list[dict] = []
    brk = True
    for c in line:
        if not c["text"].strip():
            brk = True
            continue
        gap = c["x0"] - words[-1]["x1"] if words else None
        size = c.get("size") or 8
        kern = (words and not brk and gap is not None and gap <= 0.8 * size and c["text"].islower()
                and len(words[-1]["text"]) == 1 and words[-1]["text"].isalpha())  # "c oncrete", "M editerranean"
        if words and not brk and gap is not None and (gap <= 0.3 * size or kern):
            w = words[-1]
            w["text"] += c["text"]
            w["x1"] = max(w["x1"], c["x1"])
        else:
            words.append({"text": c["text"], "x0": c["x0"], "x1": c["x1"], "top": c["top"]})
        brk = False
    return words


def text_of(line: list[dict]) -> str:
    return " ".join(w["text"] for w in words_of(line))


def _num(t: str) -> float | None:
    if re.fullmatch(r"[–—-]{1,3}", t):
        return 0.0
    if "%" in t:
        return None
    return parse_number(t)


def revenue_row(line: list[dict]) -> tuple[str, float, list[tuple[float, float, float]], int | None] | None:
    """(label, right edge of the label, [(value, x0, x1)], year printed in the row) of a revenue row with at least two
    number columns ("Sales 2025 10,667 9,677 ..." names its year after the label)."""
    words = words_of(line)
    row_year = None
    label: list[dict] = []
    cols: list[tuple[float, float, float]] = []
    for w in words:
        v = _num(w["text"])
        if v is None:
            if cols:
                return None  # text after the numbers: not a plain data row
            label.append(w)
        else:
            if not label:
                return None
            if not cols and re.fullmatch(r"[1-9]", w["text"]) and label and label[-1]["text"]:
                label.append({**w, "text": ""})  # footnote digit after the label
                continue
            if not cols and row_year is None and re.fullmatch(r"20\d\d", w["text"]):
                row_year = int(w["text"])
                label.append({**w, "text": ""})
                continue
            cols.append((v, w["x0"], w["x1"]))
    if not label or len(cols) < 2:
        return None
    lab = re.sub(r"(?<=[A-Za-zäöü)])\d$", "", " ".join(w["text"] for w in label if w["text"])).strip(" :")
    if not REV_ROW.match(lab):
        return None
    return lab, max(w["x1"] for w in label), cols, row_year


def year_row(lines: list[list[dict]], row_i: int, fiscal_year: int, cols: list[tuple[float, float, float]]
             ) -> list[tuple[float, float, float]] | None:
    """The fiscal year's values of a revenue row printed as one line per year with the label on one of them only
    ("Umsatzerlöse" beside "2024", the line "2025 2.572,9 ..." above it without the label; Fraport): the neighbouring
    line that starts with the fiscal year and has a number in each of the row's columns (same right edges)."""
    for j in (row_i - 1, row_i + 1, row_i - 2, row_i + 2):
        if not 0 <= j < len(lines):
            continue
        ws = words_of(lines[j])
        if not ws or not re.fullmatch(r"20\d\d", ws[0]["text"]) or int(ws[0]["text"]) != fiscal_year:
            continue
        nums = [(v, w["x0"], w["x1"]) for w in ws[1:] if (v := _num(w["text"])) is not None]
        if len(nums) != len(ws) - 1 or len(nums) != len(cols):
            continue
        if all(abs(a[2] - b[2]) <= 12 for a, b in zip(nums, cols)):
            return nums
    return None


def _center(a: float, b: float) -> float:
    return (a + b) / 2


def year_columns(header: list[dict], cols: list[tuple[float, float, float]], label_right: float) -> list[int] | None:
    """Year of each number column from a header line whose words over the number columns are years only (the stub may
    hold "€m" or "January 1 to December 31"), nearest x; None if the line is not one."""
    over = [w for w in words_of(header) if _center(w["x0"], w["x1"]) > label_right]
    while over and not YEAR.match(over[0]["text"]):
        over = over[1:]  # the stub's text reaching over ("January 1 to December 31")
    ys = [(int(m.group(1)), _center(w["x0"], w["x1"])) for w in over if (m := YEAR.match(w["text"]))]
    if len(ys) < 2 or len(ys) != len(over):
        return None
    return [min(ys, key=lambda y: abs(y[1] - _center(c[1], c[2])))[0] for c in cols]


def row_numbers(words: list[dict]) -> list[dict]:
    """Number words of a data row, without a footnote digit right after the label ("Revenue from services 1 12,966")."""
    nums = [w for w in words if _num(w["text"]) is not None and not YEAR.match(w["text"])]
    if len(nums) >= 2 and re.fullmatch(r"\d", nums[0]["text"]) and words.index(nums[0]) > 0 \
            and _num(words[words.index(nums[0]) - 1]["text"]) is None:
        nums = nums[1:]
    return nums


def is_numeric_line(line: list[dict]) -> bool:
    ws = words_of(line)
    return sum(_num(w["text"]) is not None and not YEAR.match(w["text"]) for w in ws) >= 2


def column_table(lines: list[list[dict]], row_i: int, fiscal_year: int, group_revenue: float | None,
                 page_text: str) -> dict | None:
    """The segment table whose revenue row is lines[row_i], checked against the group revenue (see module doc)."""
    row = revenue_row(lines[row_i])
    if not row:
        return _no(1)
    label, label_right, cols, row_year = row
    if row_year is not None and row_year != fiscal_year:
        cols = year_row(lines, row_i, fiscal_year, cols)
        if cols is None:
            return _no("row of another year")
    # year header within the lines above (nearest first); header block = lines above that
    # up from the row: other rows of the same table (as many numbers) and lines in the row-label column only (wrapped
    # labels, side navigation) are passed; then the year header, when printed, within the next lines
    years = None
    top_i = row_i
    j = row_i - 1
    while j >= 0 and row_i - j <= 16:
        ln = lines[j]
        nums = row_numbers(words_of(ln))
        stub_only = all(_center(w["x0"], w["x1"]) <= label_right for w in words_of(ln))
        if not (stub_only or len(nums) == len(cols)):
            break
        top_i = j
        j -= 1
    # the row-label column ends after the longest label of this table's rows (header words left of it are stub text)
    for k in range(top_i, min(len(lines), row_i + 25)):
        ws = words_of(lines[k])
        nums = row_numbers(ws)
        if len(nums) == len(cols) and ws[0]["x1"] < cols[0][1]:
            lab_ws = [w for w in ws if w["x1"] <= nums[0]["x0"] and _num(w["text"]) is None]
            if lab_ws:
                label_right = max(label_right, min(max(w["x1"] for w in lab_ws), cols[0][1] - 4))
    for j in range(top_i - 1, max(-1, top_i - 5), -1):
        if is_numeric_line(lines[j]):
            break
        y = year_columns(lines[j], cols, label_right)
        if y:
            years, top_i = y, j
            break
    if years is not None:
        if fiscal_year not in years:
            return _no(2)
        groups: list[list[int]] = []
        for k, yr in enumerate(years):
            if not groups or yr in [years[g] for g in groups[-1]]:
                groups.append([k])
            else:
                groups[-1].append(k)
        sel = [next((k for k in g if years[k] == fiscal_year), None) for g in groups]
        if any(s is None for s in sel):
            return _no(3)
        spans = [(min(cols[k][1] for k in g), max(cols[k][2] for k in g)) for g in groups]
    else:
        sel = list(range(len(cols)))
        spans = [(c[1], c[2]) for c in cols]
    values = [cols[k][0] for k in sel]
    n = len(values)
    if n < 2:
        return _no(4)
    bounds = [label_right] + [(spans[i][1] + spans[i + 1][0]) / 2 for i in range(n - 1)] + [float("inf")]
    # header lines above (above the year header when there is one): stop at a data row, a long text line or a gap
    head: list[list[dict]] = []
    prev_top = lines[top_i][0]["top"]
    for j in range(top_i - 1, max(-1, top_i - 1 - MAX_HEADER_LINES), -1):
        ln = lines[j]
        size = max((c.get("size") or 8) for c in ln)
        # the column headers may stand further above the first row, under a rule (Fraport: 4.3 lines)
        if is_numeric_line(ln) or prev_top - ln[0]["top"] > (6.0 if not head else 3.2) * size:
            break
        if all(_center(w["x0"], w["x1"]) <= label_right for w in words_of(ln)):
            prev_top = ln[0]["top"]
            continue  # stub only ("€ million", a side navigation)
        ws = words_of(ln)
        gaps = [b["x0"] - a["x1"] for a, b in zip(ws, ws[1:])]
        flows = any(_center(a["x0"], a["x1"]) <= label_right < _center(b["x0"], b["x1"]) and b["x0"] - a["x1"] < 1.5 * size
                    for a, b in zip(ws, ws[1:]))  # text running on from the row-label column into the columns
        if (text_of(ln).rstrip().endswith(":") or flows or any(w["x0"] < label_right < w["x1"] - 2 * size for w in ws)
                or (ws[0]["x0"] < label_right and ws[-1]["x1"] > spans[0][0] and len(ws) >= 4 and max(gaps) < 1.5 * size)):
            break  # running text or a caption across the stub and the columns: above the column headers
        head.insert(0, ln)
        prev_top = ln[0]["top"]
    names: list[list[str]] = [[] for _ in range(n)]
    wide = False  # a header line over two or more columns was seen below
    for ln in reversed(head):  # bottom-up
        ws = [w for w in words_of(ln) if not YEAR.match(w["text"])]
        parts: list[list[str]] = [[] for _ in range(n)]
        for w in ws:  # a header word belongs to the column its centre stands over (stub words: none)
            xc = _center(w["x0"], w["x1"])
            for i in range(n):
                if bounds[i] < xc <= bounds[i + 1]:
                    parts[i].append(w["text"])
                    break
        hit = [i for i in range(n) if parts[i]]
        if any(len(p) > 6 for p in parts):
            break  # a sentence over the columns: running text, not a column header
        lone = " ".join(parts[hit[0]]) if len(hit) == 1 else ""
        if wide and lone and n >= 2 and (re.search(r"\d", lone) or lone.isupper()):
            break  # a table number or an upper-case caption over one column above the header ("B 4/2", "BY UNIT")
        wide = wide or len(hit) >= 2
        for i in hit:
            names[i].insert(0, " ".join(parts[i]))
    labels = []
    for ns in names:  # top-down, hyphenated words joined
        s = ""
        for piece in ns:
            s = s[:-1] + piece if s.endswith("-") and piece[:1].islower() else (s + " " + piece).strip()
        labels.append(clean_member(s))
    if any(not lab or not re.search(r"[A-Za-zÄÖÜäöü]{2}", lab) for lab in labels):
        return _no(5)
    if any(BAD_LABEL.search(lab) is not None for lab in labels):
        return _no("label is a fragment")
    # total, subtotal and reconciliation columns
    members: list[tuple[str, float]] = []
    recon: list[float] = []
    since: list[float] = []
    total = None
    for k, (lab, v) in enumerate(zip(labels, values)):
        parts_sum = sum(m for _, m in members) + sum(recon)
        last = k == len(values) - 1
        if members and (TOTAL_COL.search(lab) or (last and len(members) >= 2 and v > 0
                                                  and abs(parts_sum - v) <= SUM_TOLERANCE * v)):
            total = v
            break
        if SUBTOTAL_COL.search(lab) or (len(since) >= 2 and v > 0 and abs(sum(since) - v) <= SUM_TOLERANCE * v
                                        and not RECON_COL.search(lab)):
            since = []
            continue  # subtotal of the segments since the previous one ("Kerngeschäft", "Operating business units")
        if RECON_COL.search(lab):
            recon.append(v)
            since.append(v)
            continue
        if v < 0:
            return _no(6)
        members.append((lab, v))
        since.append(v)
    members = [(m, v) for m, v in members if v != 0]  # a dash column ("Corporate and Other: –") is no segment
    if len(members) < 2:
        return _no(7)
    s = sum(m for _, m in members) + sum(recon)
    if s <= 0:
        return _no(8)
    scale_printed = printed_scale(page_text)
    hit = None
    if group_revenue:
        for scale in ([scale_printed] if scale_printed else [1e6, 1e3, 1e9, 1.0]):
            if abs(s * scale - group_revenue) <= SUM_TOLERANCE * group_revenue:
                hit = (scale, "group_revenue")
                break
    elif total and scale_printed and abs(s - total) <= SUM_TOLERANCE * total:
        hit = (scale_printed, "total_row")
    if not hit:
        return _no(9)
    scale, check = hit
    if len({m for m, _ in members}) < len(members):
        return _no(10)
    geo = sum(bool(REGION.search(m)) for m, _ in members) > len(members) / 2
    evidence = "\n".join(text_of(ln) for ln in head + lines[top_i:row_i + 1])[:1500]
    return {"caption": "Revenue by segment" if not geo else "Revenue by region", "axis_kind": "geographic" if geo else "segment",
            "members": [(m, v * scale) for m, v in members], "column": sel[0], "scale": scale, "check": check,
            "row_label": label, "evidence": evidence}


def page_tables(chars: list[dict], fiscal_year: int, group_revenue: float | None) -> list[dict]:
    """Every column-layout revenue-by-segment table on one page (chars as pdfplumber gives them). Pure."""
    lines = lines_of(chars)
    text = "\n".join(text_of(ln) for ln in lines)
    if not re.search(r"(?i)segment", text):
        return []
    out = []
    for i in range(len(lines)):
        t = column_table(lines, i, fiscal_year, group_revenue, text)
        if t and not any({m for m, _ in t["members"]} == {m for m, _ in o["members"]} for o in out):
            out.append(t)
    return out


def best_tables(tables: list[dict]) -> list[dict]:
    """One table per axis kind: a report repeats its segment revenue (management report, notes; external and total
    revenue). External revenue first, then the table with the most segments, then the shortest names. Pure."""
    best: dict[str, dict] = {}
    for t in tables:
        key = (not re.search(r"(?i)extern|außen|third", t["row_label"]), -len(t["members"]),
               sum(len(m) for m, _ in t["members"]))
        if t["axis_kind"] not in best or key < best[t["axis_kind"]]["_key"]:
            best[t["axis_kind"]] = {**t, "_key": key}
    return [{k: v for k, v in t.items() if k != "_key"} for t in best.values()]


CANDIDATE_ROW = re.compile(REV_ROW.pattern.rstrip("$").replace("^", "^\\s*", 1) + r"(?:\s+[-–—(]?\d[\d.,]*\)?){2,}", re.I | re.M)


def candidate_pages(md: str, limit: int = 8) -> list[int]:
    """Pages of the report text (page markers) that mention segments and have a revenue row with numbers. Pure."""
    pages = []
    for m in re.finditer(r"<!--\s*page\s+(\d+)\s*-->(.*?)(?=<!--\s*page\s+\d+\s*-->|\Z)", md, re.S):
        body = m.group(2)
        if re.search(r"(?i)segment", body) and CANDIDATE_ROW.search(body):
            pages.append(int(m.group(1)))
    return pages[:limit] if len(pages) <= limit else pages[-limit:]  # the segment note sits in the notes, at the back
