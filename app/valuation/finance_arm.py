"""Split of a group with a captive finance business (carmakers, truck and machine makers) from its own report tables.

Such reports print the statements in three columns: group, industrial business, financial services. A table is used only when the
figures prove the columns themselves: industrial + financial services = group in most of its lines. No names of companies here."""
from __future__ import annotations

import re

FS = re.compile(r"financial services|finanzdienst|\bmobility\b|financing business|financial products", re.I)
REV = re.compile(r"^(sales )?revenues?\b|^umsatz", re.I)
PBT = re.compile(r"^(profit|earnings|income|loss)\b.*before.*tax|^ergebnis vor (ertrag)?steuern", re.I)
EBIT = re.compile(r"^ebit\b|^operating (profit|result)|^earnings before interest|^operatives ergebnis", re.I)
EQUITY = re.compile(r"^(total )?equity$|^eigenkapital$", re.I)


def number(s) -> float | None:
    t = str(s or "").strip()
    for a, b in (("−", "-"), ("–", "-"), (" ", ""), ("$", ""), ("€", "")):
        t = t.replace(a, b)
    if t in ("", "-", "."):
        return None
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+", t):       # German thousands
        t = t.replace(".", "")
    t = t.replace(",", "")
    try:
        x = float(t)
    except ValueError:
        return None
    return -x if neg else x


def split_table(rows: list[list]) -> dict | None:
    """rows: [label, numbers...]. Finds lines with six numbers (group, part 1, part 2, two years each) and proves the sums.
    Returns {label: ((group, part1, part2) of the later year, same of the earlier year)} or None. Pure."""
    lines, proven, tested = {}, 0, 0
    for r in rows:
        label = re.sub(r"\s+", " ", str(r[0] or "")).strip() if r else ""
        xs = [x for x in (number(c) for c in r[1:]) if x is not None]
        if not label or len(xs) != 6:
            continue
        g1, g0, a1, a0, f1, f0 = xs
        tested += 1
        if abs(a1 + f1 - g1) <= max(2.0, 0.005 * abs(g1)) and abs(a0 + f0 - g0) <= max(2.0, 0.005 * abs(g0)):
            proven += 1
            lines[label] = ((g1, a1, f1), (g0, a0, f0))
    return lines if proven >= 3 and proven >= 0.7 * tested else None


def _line(lines: dict, pat: re.Pattern):
    return next((v for k, v in lines.items() if pat.search(re.sub(r"[\d¹²³,\s]+$", "", k))), None)


def read(conn, cid: str, base: int) -> dict | None:
    """{years: {year: figures}, equity, sources} of the finance business; None when it is not proven for the base year."""
    rows = conn.execute("""select t.rows, t.header, t.caption, t.heading_path, t.page, t.scale::float as scale, f.fiscal_year as fy, f.id::text as fid from doc_tables t
                           join filings f on f.id = t.filing_id join filing_types ft on ft.id = f.filing_type_id
                           where t.company_id = %s and ft.code = 'AR' and f.fiscal_year between %s and %s and f.withdrawn_at is null order by f.fiscal_year desc, t.page""",
                        (cid, base - 1, base)).fetchall()
    out: dict = {"years": {}, "equity": None, "sources": []}
    for t in rows:
        # the balance sheet often carries no column names in its own header: then it must follow a proven income statement of the same report
        named = bool(FS.search(" ".join(str(x) for x in (t["caption"], t["heading_path"], t["header"]))))
        near = any(s["filing_id"] == t["fid"] and 0 <= (t["page"] or 0) - (s["page"] or 0) <= 25 for s in out["sources"])
        if not t["scale"] or not (named or near):
            continue
        lines = split_table(t["rows"] or [])
        if not lines:
            continue
        sc, fy = t["scale"], t["fy"]
        rev, pbt, ebit, eq = (_line(lines, p) for p in (REV, PBT, EBIT, EQUITY))
        if named and rev and (pbt or ebit) and rev[0][2] < rev[0][1]:      # the finance business is the last column and the smaller part
            for i, y in enumerate((fy, fy - 1)):
                if y in out["years"]:
                    continue
                def part(line, j, i=i, sc=sc):
                    return line[i][j] * sc if line else None
                out["years"][y] = {"group_revenue": part(rev, 0), "revenue": part(rev, 1), "fs_revenue": part(rev, 2), "pbt": part(pbt, 1), "fs_pbt": part(pbt, 2),
                                   "ebit": part(ebit, 1), "fs_ebit": part(ebit, 2)}
            out["sources"].append({"filing_id": t["fid"], "page": t["page"]})
        if eq and fy == base and eq[0][2] > 0 and out["equity"] is None:
            out["equity"] = {"group": eq[0][0] * sc, "industrial": eq[0][1] * sc, "fs": eq[0][2] * sc}
            out["sources"].append({"filing_id": t["fid"], "page": t["page"]})
    y = out["years"].get(base)
    return out if y and out["equity"] and (y["fs_pbt"] is not None or y["fs_ebit"] is not None) else None
