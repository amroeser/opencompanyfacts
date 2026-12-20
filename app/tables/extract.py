"""Table extraction from report documents.

- xhtml_tables(raw): real <table> elements of XHTML / iXBRL / HTML originals (ESEF reports, SEC HTML)
- md_tables(markdown): Markdown pipe tables (converted texts without a structured original)
- text_line_tables (in parse.py): PDF text layers (no table markup)

Each table: header rows, body rows (strings), caption/heading context, unit facts, year columns,
page (when known), a quality score and a hash for de-duplication.
"""
from __future__ import annotations

import hashlib
import json
import re

from lxml import etree, html

from app.tables.parse import clean, decimal_hint_of, detect_unit, is_numeric_cell, text_line_tables, year_columns

MAX_ROWS = 300
MAX_COLS = 30


def _quality(header: list[list[str]], rows: list[list[str]], years: dict) -> float:
    cells = [c for r in rows for c in r[1:]]
    if not cells:
        return 0.0
    numeric = sum(1 for c in cells if is_numeric_cell(c)) / len(cells)
    labelled = sum(1 for r in rows if r and r[0] and not is_numeric_cell(r[0])) / max(1, len(rows))
    return round(0.5 * numeric + 0.3 * labelled + (0.2 if len(years) >= 1 else 0.0), 3)


def _finish(header: list[list[str]], rows: list[list[str]], context: str, page: int | None, method: str,
            offset: int | None = None, heading_path: list[str] | None = None) -> dict | None:
    rows = [r[:MAX_COLS] for r in rows if any(clean(c) for c in r)][:MAX_ROWS]
    header = [h[:MAX_COLS] for h in header]
    if len(rows) < 2:
        return None
    if not any(is_numeric_cell(c) for r in rows for c in r[1:]):
        return None
    years = year_columns(header) or year_columns(rows[:1])
    unit = detect_unit(" ".join([context] + [" ".join(h) for h in header]))
    allcells = [c for r in rows for c in r]
    h = hashlib.sha1(json.dumps([header, rows], ensure_ascii=False).encode()).hexdigest()
    return {
        "header": header, "rows": rows, "caption": clean(context)[:400] or None, "heading_path": heading_path or [],
        "unit_text": unit.get("unit_text"), "scale": unit.get("scale") or unit.get("factor"), "currency": unit.get("currency"),
        "years": {str(y): [i, ex] for y, (i, ex) in years.items()}, "page": page, "offset": offset, "method": method,
        "decimal": decimal_hint_of(allcells), "quality": _quality(header, rows, years), "hash": h,
        "n_rows": len(rows), "n_cols": max(len(r) for r in rows),
    }


def _split_header(grid: list[list[str]]) -> tuple[list[list[str]], list[list[str]]]:
    """Header = leading rows until the first row that has a label and a non-year number."""
    for i, r in enumerate(grid):
        label = next((c for c in r if clean(c) and not is_numeric_cell(c)), None)
        nums = [c for c in r if is_numeric_cell(c) and not re.fullmatch(r"(19|20)\d{2}", clean(c))]
        if label and nums:
            return grid[:i], grid[i:]
    return grid[:1], grid[1:]


def _context_before(el, limit: int = 300) -> str:
    """Nearest preceding text (previous siblings, then the parents' previous siblings)."""
    parts: list[str] = []
    node, depth = el, 0
    while node is not None and depth < 4 and sum(map(len, parts)) < limit:
        sib = node.getprevious()
        steps = 0
        while sib is not None and steps < 6 and sum(map(len, parts)) < limit:
            if not isinstance(sib.tag, str) or sib.tag == "table":
                sib = sib.getprevious()
                steps += 1
                continue
            t = clean(sib.text_content())
            if t and any(ch.isalpha() for ch in t):
                parts.insert(0, t[-200:])
            sib = sib.getprevious()
            steps += 1
        node = node.getparent()
        depth += 1
    return " · ".join(parts)[-limit:]


PAGE_CLASS = re.compile(r"\b(page|pf|pageView)\b", re.I)


def xhtml_tables(raw: bytes) -> list[dict]:
    parser = html.HTMLParser(recover=True, huge_tree=True)
    try:
        root = html.document_fromstring(raw, parser=parser)
    except (etree.ParserError, ValueError):
        return []
    # page numbers: count page containers / page breaks in document order
    page, pages = 0, {}
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        cls = el.get("class") or ""
        style = (el.get("style") or "").replace(" ", "").lower()
        if el.tag in ("div", "section") and PAGE_CLASS.search(cls) or "page-break-before:always" in style or "break-before:page" in style:
            page += 1
        if el.tag == "table":
            pages[el] = page or None
    out = []
    for t in root.xpath("//table[not(ancestor::table)]"):
        grid = []
        for tr in t.xpath(".//tr"):
            cells = [clean(c.text_content()) for c in tr.xpath("./td|./th")]
            # drop pure symbol cells (currency, %) that iXBRL layouts put in their own column
            cells = [c for c in cells if c and c not in {"€", "$", "£", "%", "EUR", "USD", "*"}]
            if cells:
                grid.append(cells)
        if len(grid) < 3:
            continue
        header, body = _split_header(grid)
        tab = _finish(header, body, _context_before(t), pages.get(t), "xhtml_table")
        if tab:
            out.append(tab)
    return out


def md_tables(md: str) -> list[dict]:
    out, block, start, prev = [], [], 0, ""
    pos = 0
    page = None
    for ln in md.splitlines(keepends=True):
        s = ln.strip()
        pm = re.match(r"<!-- page (\d+) -->", s)
        if pm:
            page = int(pm.group(1))
        if s.startswith("|") and s.endswith("|"):
            if not block:
                start = pos
            if not re.fullmatch(r"\|[\s:|-]+\|", s):
                block.append([c.strip() for c in s.strip("|").split("|")])
        else:
            if len(block) >= 3:
                header, body = _split_header(block)
                tab = _finish(header, body, prev, page, "md_table", offset=start)
                if tab:
                    out.append(tab)
            if s and not block:
                prev = s[-250:]
            block = []
        pos += len(ln)
    if len(block) >= 3:
        header, body = _split_header(block)
        tab = _finish(header, body, prev, page, "md_table", offset=start)
        if tab:
            out.append(tab)
    return out


def text_tables(md: str) -> list[dict]:
    out = []
    for t in text_line_tables(md):
        tab = _finish(t["header"], t["rows"], t["caption"], t["page"], "text_lines", offset=t["offset"])
        if tab:
            out.append(tab)
    return out
