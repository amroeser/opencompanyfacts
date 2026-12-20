"""Segment, region and product breakdowns of revenue from the text of PDF annual reports.

    .venv/bin/python -m app.financials_pdf.segments                 # latest annual report text per company (fiscal year >= 2023)
    .venv/bin/python -m app.financials_pdf.segments --company siemens
    .venv/bin/python -m app.financials_pdf.segments --force         # read every report again, also unchanged ones

Incremental: a report is read again only when its fingerprint changes (current text version, stored PDF, the group
revenue and currency it is checked against, fiscal year, parser code; app.financials_pdf.state).

German issuers file no dimensional XBRL that this instance can read, so /v1/companies/{key}/segments was empty for
them. Their reports print the breakdown as text-layer tables ("Net sales by segment", "Revenue by region",
"Umsatz nach Regionen"): a caption, then one line per member with a run of numbers.

Rule (nothing is guessed): a table is kept only when the members' values in one column add up to the group's
reported revenue of the fiscal year (financial_values, line item revenue) within SUM_TOLERANCE, at a scale of
one, a thousand, a million or a billion. That test picks the fiscal-year column and the scale; tables of orders,
of a single quarter or of the parent company do not add up and are left out. Without a stored group revenue a
table's own total row ("Total net sales", "Revenue") is the reference, and the scale must be printed.
Sub-rows ("therein: Germany", "of which") are kept out of the sum. Idempotent: rows of a filing are replaced.
Segment notes printed as columns (a column per segment, the usual IFRS 8 matrix) are read from the stored PDF with
character positions by app.financials_pdf.segment_columns, under the same sum rule, for an axis the row tables lack.
"""
from __future__ import annotations

import argparse
import re
import sys

from pathlib import Path

from app.db import connect
from app.esg.extract import line_row, parse_number
from app.financials_pdf import state
from app.storage import read_text

OBJECTS = Path(__file__).resolve().parents[2] / "data" / "objects"

CAPTION = re.compile(
    r"(?i)^(?:[\d.]+\s+)?(?:net\s+|total\s+|external\s+|consolidated\s+)?(revenues?|sales|net sales|turnover|umsatz(?:erlöse)?|erlöse)"
    r"\s*(?:\((?:location of customer|by location of customers?)\)|(?:by|nach|per)\s+[\w &/-]{3,40})")
NOT_CAPTION = re.compile(r"(?i)growth|change|development|entwicklung|veränderung|share|anteil|organic|organisch|margin|quarter|quartal")
AXIS_REGION = re.compile(r"(?i)region|geograph|countr|location|market|länder|regionen|märkte")
SUB_ROW = re.compile(r"(?i)^(?:therein|thereof|of which|davon|darunter|hiervon|including)\b")
TOTAL_ROW = re.compile(r"(?i)^(?:total|group|konzern|summe|gesamt|insgesamt)\b|^(?:total\s+)?(?:net\s+)?(?:revenues?|sales|umsatz(?:erlöse)?)$")
SCALES = {"million": 1e6, "thousand": 1e3, "billion": 1e9}
SCALE_RX = [(re.compile(r"(?i)\bin\s+(?:€\s*|eur\s*)?millions?|millions\s+of|€\s*(?:in\s+)?millions?|€\s*m(?:illion|n)?\b|\bmio\.?\s*€|eur\s*m(?:illion|n)?\b"), 1e6),
            (re.compile(r"(?i)\bin\s+(?:€\s*)?thousands?|thousands\s+of|t€|teur|€\s*thousands?"), 1e3),
            (re.compile(r"(?i)\bin\s+(?:€\s*)?billions?|€\s*bn|billions\s+of|mrd\.?\s*€"), 1e9)]
AMOUNT = re.compile(r"\d{1,3}[.,]\d{3}|\d{4,}")  # a figure in a line: a data row, not a caption ("Net sales by segment2,3" is one)
SUM_TOLERANCE = 0.015
MAX_ROWS = 25
MIN_MEMBERS = 2


def printed_scale(text: str) -> float | None:
    for rx, mult in SCALE_RX:
        if rx.search(text):
            return mult
    return None


def _rows(lines: list[str], start: int) -> tuple[list[tuple[str, list[str], int]], tuple[str, list[str]] | None, int]:
    """Member rows (label, number tokens, line index) below a caption, the total row if printed, the end line."""
    rows: list[tuple[str, list[str], int]] = []
    total = None
    i = start
    misses = 0
    while i < len(lines) and i < start + MAX_ROWS + 6:
        s = lines[i].strip()
        i += 1
        if not s or s.startswith("<!--"):
            if rows:
                break
            continue
        if rows and CAPTION.search(s) and not AMOUNT.search(s):
            break  # the next table's caption
        # change columns in percent ("(1%)", "+5.3 %") are never member values
        label, tail = line_row(re.sub(r"\s\(?[+–−-]?\d+(?:[.,]\d+)?\s?%\)?(?=\s|$)", " ", s))
        nums = [t for t in tail if parse_number(t) is not None or re.fullmatch(r"[–—-]{1,3}", t)]
        header = all(re.fullmatch(r"(?:FY\s*)?20\d\d", t) for t in nums) or printed_scale(label)
        if not label or not nums or header or not re.search(r"[A-Za-zÄÖÜäöü]{2}", label):
            misses += 1
            if rows and misses > 2:
                break
            continue  # a header line ("(in millions of €) 2025 2024") or a wrapped label
        if TOTAL_ROW.search(label):
            total = (label, tail)
            break
        if not SUB_ROW.search(label):
            rows.append((label, tail, i - 1))
    return rows, total, i


def clean_member(label: str) -> str:
    """Printed member label without footnote marks ("Footwear3,4", "Asia Pacific Japan²", "EMEA1)")."""
    lab = re.sub(r"(?<=[A-Za-zäöüß)])(?:\d(?:,\d)*\)?|[¹²³⁴⁵⁶⁷⁸⁹*]+)$", "", label.strip())
    return re.sub(r"\s+", " ", lab).strip(" :")


def _value(tokens: list[str], col: int) -> float | None:
    if col >= len(tokens) or "%" in tokens[col]:
        return None
    return parse_number(tokens[col])


def segment_tables(md: str, group_revenue: float | None) -> list[dict]:
    """Breakdown tables whose members add up to the group revenue (see module docstring). Pure function."""
    lines = md.split("\n")
    offsets, pos = [], 0
    for ln in lines:
        offsets.append(pos)
        pos += len(ln) + 1
    out: list[dict] = []
    seen: set[frozenset] = set()
    page = None
    pages = []
    for ln in lines:
        m = re.match(r"\s*<!--\s*page\s+(\d+)\s*-->", ln)
        if m:
            page = int(m.group(1))
        pages.append(page)
    for ci, cap in enumerate(lines):
        c = cap.strip()
        if len(c) > 90 or not CAPTION.search(c) or NOT_CAPTION.search(c) or AMOUNT.search(c):
            continue
        rows, total, end = _rows(lines, ci + 1)
        if len(rows) < MIN_MEMBERS:
            continue
        context = " ".join(lines[max(0, ci - 3):min(len(lines), ci + 4)])
        scale_printed = printed_scale(context)
        ncols = min(len(t) for _, t, _ in rows)
        hit = None
        for col in range(ncols):
            vals = [_value(t, col) for _, t, _ in rows]
            if any(v is None or v < 0 for v in vals):
                continue
            # a last row equal to the sum of the others is the total under another name ("Siemens")
            if len(vals) > MIN_MEMBERS and abs(sum(vals[:-1]) - vals[-1]) <= SUM_TOLERANCE * vals[-1]:
                rows, vals = rows[:-1], vals[:-1]
            s = sum(vals)
            if s <= 0:
                continue
            if group_revenue:
                for scale in ([scale_printed] if scale_printed else [1e6, 1e3, 1e9, 1.0]):
                    if abs(s * scale - group_revenue) <= SUM_TOLERANCE * group_revenue:
                        hit = (col, scale, vals, "group_revenue")
                        break
            elif total and scale_printed:
                tv = _value(total[1], col)
                if tv and abs(s - tv) <= SUM_TOLERANCE * tv:
                    hit = (col, scale_printed, vals, "total_row")
            if hit:
                break
        if not hit:
            continue
        col, scale, vals, check = hit
        members = [(clean_member(lab), v * scale) for (lab, _, _), v in zip(rows, vals)]
        key = frozenset(m for m, _ in members)
        if key in seen:
            continue
        seen.add(key)
        caption = re.sub(r"(?<=[a-z])\d(?:,\d)*$", "", c).strip()  # footnote digits glued to the caption
        out.append({"caption": caption, "axis_kind": "geographic" if AXIS_REGION.search(caption) else "segment",
                    "members": members, "column": col, "scale": scale, "check": check, "page": pages[ci],
                    "char": offsets[ci], "evidence": "\n".join(lines[ci:rows[-1][2] + 1])[:1500]})
    return out


def axis_key(caption: str) -> str:
    return "report:" + (re.sub(r"[^a-z0-9]+", "_", caption.lower()).strip("_")[:60] or "breakdown")


TODO = """
select * from (
select distinct on (f.company_id, has_revenue) f.id, f.company_id, ft.storage_key,
       coalesce(f.fiscal_year, extract(year from f.released_at)::int - 1) as fy, has_revenue
from filings f join filing_types t on t.id = f.filing_type_id and t.code = 'AR'
join filing_texts ft on ft.filing_id = f.id and ft.is_current
join companies c on c.id = f.company_id
cross join lateral (select exists (
    select 1 from financial_values v where v.company_id = f.company_id and v.line_item_code = 'revenue'
      and v.fiscal_year = coalesce(f.fiscal_year, extract(year from f.released_at)::int - 1)
      and v.fiscal_period = 'FY' and v.known_to is null) as has_revenue) r
where f.withdrawn_at is null and coalesce(f.fiscal_year, extract(year from f.released_at)::int - 1) >= 2023
  and (%(slug)s::text is null or c.slug = %(slug)s)
order by f.company_id, has_revenue, coalesce(f.fiscal_year, extract(year from f.released_at)::int - 1) desc, ft.char_count desc
) x
-- per company the latest report, then (fallback) the latest report whose year has a group revenue to check the sum
-- against: a report whose statements are not read yet gives no table at all (Kontron, BEFESA 2025)
order by company_id, fy desc
"""


def candidates(todo: list[dict]) -> list[list[dict]]:
    """Reports per company in the order they are tried: the latest first, then the latest with a group revenue when
    that is an older one (an older report without a group revenue is never tried). Pure."""
    by: dict = {}
    for f in todo:
        by.setdefault(f["company_id"], []).append(f)
    out = []
    for fs in by.values():
        fs = sorted(fs, key=lambda f: -f["fy"])
        rev = next((f for f in fs if f["has_revenue"]), None)
        out.append([fs[0]] + ([rev] if rev is not None and rev["id"] != fs[0]["id"] else []))
    return out


def group_revenue(conn, company_id, fy: int) -> tuple[float | None, str | None]:
    r = conn.execute(
        """select value::float8 as value, currency from financial_values
           where company_id = %s and line_item_code = 'revenue' and fiscal_year = %s and fiscal_period = 'FY' and known_to is null
           order by confidence desc nulls last limit 1""", (company_id, fy)).fetchone()
    return (r["value"], r["currency"]) if r else (None, None)


def store(conn, filing: dict, fy: int, currency: str | None, tables: list[dict]) -> int:
    conn.execute("delete from report_segments where filing_id = %s", (filing["id"],))
    n = 0
    for t in tables:
        for order, (label, value) in enumerate(t["members"]):
            conn.execute(
                """insert into report_segments (company_id, filing_id, fiscal_year, axis, axis_label, axis_kind, member,
                       sort_order, metric, value, currency, check_method, source_page, source_char, evidence)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,'revenue',%s,%s,%s,%s,%s,%s) on conflict do nothing""",
                (filing["company_id"], filing["id"], fy, axis_key(t["caption"]), t["caption"], t["axis_kind"], label, order,
                 value, currency, t["check"], t["page"], t["char"], t["evidence"]))
            n += 1
    return n


def column_tables(md: str, pdf_path: Path | None, fy: int, revenue: float | None) -> list[dict]:
    """Segment notes printed as columns (app.financials_pdf.segment_columns), read from the stored PDF's pages that the
    report text names as candidates. One table per axis kind."""
    from app.financials_pdf import segment_columns as SC

    pages = SC.candidate_pages(md)
    if not pages or not pdf_path or not pdf_path.exists():
        return []
    import pdfplumber

    starts = {int(m.group(1)): m.start() for m in re.finditer(r"<!--\s*page\s+(\d+)\s*-->", md)}
    found = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for pg in pages:
                if 0 < pg <= len(pdf.pages):
                    for t in SC.page_tables(pdf.pages[pg - 1].chars, fy, revenue):
                        found.append({**t, "page": pg, "char": starts.get(pg, 0)})
    except Exception as e:  # noqa: BLE001 - a damaged PDF leaves the row tables
        print(f"  column tables: {type(e).__name__}: {e}"[:200])
        return []
    return SC.best_tables(found)


def merge_tables(rows: list[dict], cols: list[dict]) -> list[dict]:
    """Row tables first; a column table only for an axis kind (segment / geographic) the row tables lack. Pure."""
    kinds = {t["axis_kind"] for t in rows}
    return rows + [t for t in cols if t["axis_kind"] not in kinds]


EXTRACTOR = "segments"  # pdf_extract_state.extractor
_HERE = Path(__file__).resolve().parent
PARSER_VERSION = state.code_version(Path(__file__), _HERE / "segment_columns.py", _HERE.parent / "esg" / "extract.py")


def fingerprint(f: dict, pdf_sha: str | None, revenue: float | None, currency: str | None) -> str:
    """Everything a report's breakdown rows depend on: text version, PDF, group revenue (the sum test), year, code."""
    return state.fingerprint(text=f["storage_key"], pdf=pdf_sha, revenue=revenue, currency=currency, fiscal_year=f["fy"],
                             company=str(f["company_id"]), parser=PARSER_VERSION)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.financials_pdf.segments")
    ap.add_argument("--company")
    ap.add_argument("--force", action="store_true", help="read every report again, also unchanged ones")
    a = ap.parse_args(argv)
    with connect() as conn:
        todo = conn.execute(TODO, {"slug": a.company}).fetchall()
        pdfs = {r["filing_id"]: (r["storage_key"], r["sha256"]) for r in conn.execute(
            """select filing_id, storage_key, sha256 from filing_documents
               where role = 'main' and mime_type = 'application/pdf' and filing_id = any(%s)""",
            ([f["id"] for f in todo],)).fetchall()}
        known = state.load(conn, EXTRACTOR)
        conn.commit()
        have = {r["filing_id"] for r in conn.execute(
            "select distinct filing_id from report_segments where filing_id = any(%s)", ([f["id"] for f in todo],)).fetchall()}
        conn.commit()
        files = rows = read = 0
        for fs in candidates(todo):
            for f in fs:
                rev, cur = group_revenue(conn, f["company_id"], f["fy"])
                key, sha = pdfs.get(f["id"], (None, None))
                fp = fingerprint(f, sha, rev, cur)
                if not a.force and known.get(str(f["id"])) == fp:
                    if f["id"] in have:
                        break  # unchanged and has rows: the older report is not needed
                    continue  # unchanged since its last reading: its rows stay
                try:
                    md = read_text(f["storage_key"])
                except FileNotFoundError:
                    continue
                read += 1
                tables = segment_tables(md, rev)
                if {t["axis_kind"] for t in tables} != {"segment", "geographic"}:
                    tables = merge_tables(tables, column_tables(md, OBJECTS / key if key else None, f["fy"], rev))
                rows += store(conn, f, f["fy"], cur, tables)
                state.save(conn, f["id"], EXTRACTOR, fp)
                files += bool(tables)
                conn.commit()  # one short transaction per filing
                if tables:
                    break  # the latest report with a table is enough
        conn.commit()
    print(f"{len(todo)} annual reports (latest and latest with group revenue), {read} read, "
          f"{files} with breakdown tables, {rows} member values stored")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
