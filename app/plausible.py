"""Figures that look wrong and that the report does not confirm are not shown.

    python -m app.plausible            # list what would be withheld
    python -m app.plausible --apply

A PDF value of a key figure is withheld only when both hold:
1. it is implausible next to the company's other figures (a year-on-year jump, equity above total assets, a result or
   revenue that looks like a percentage, ...), see implausible();
2. the text of the report it was read from does not print it under its name on the statement (app.verify_figures.check).
A big but printed change (a merger, a spin-off) therefore stays. Together with the figure every other value of the same
statement, year and report is withheld: a wrong column or page is wrong for all of them. Withheld values keep their row
(known_to set, qc flag IMPLAUSIBLE); empty is better than wrong.
"""
from __future__ import annotations

import re
import sys

from app import verify_figures
from app.db import connect
from app.financials_pdf.locate import wrong_page
from app.storage import read_text

IMPLAUSIBLE = "implausible"  # qc flag of a withheld value
KEY = ("revenue", "net_income", "total_assets", "total_equity")
STATEMENTS = {"revenue": ("IS", "CI"), "net_income": ("IS", "CI"), "total_assets": ("BS",), "total_equity": ("BS",)}
JUMP = 3.0


def implausible(years: dict[int, dict[str, float]], year: int, code: str) -> str | None:
    """Why a key figure looks wrong, None if it does not. years: {fiscal year: {code: value}}. Pure."""
    v = years[year].get(code)
    if v is None:
        return None
    row = years[year]
    ta, rev = row.get("total_assets"), row.get("revenue")
    if code in ("revenue", "total_assets"):
        if v <= 0:
            return "not positive"
        if v in (100.0, 100e3, 100e6):
            return "exactly 100: a share-of-total column"
    if code == "total_equity" and ta and v > ta:
        return "equity above total assets"
    if code == "net_income" and ta and abs(v) > abs(ta):
        return "result above total assets"
    if code == "revenue" and ta and ta > 0 and v > 20 * ta:
        return "revenue above 20 times total assets"
    near = [years[y][code] for y in (year - 1, year + 1) if y in years and years[y].get(code)]
    if code == "net_income":
        if rev and abs(v) < 0.002 * abs(rev) and near and all(abs(n) > 20 * abs(v) for n in near):
            return "a twentieth of the years beside it"
        return None
    if near and all(n > 0 for n in near) and (v <= 0 or all(v / n > JUMP or v / n < 1 / JUMP for n in near)):
        return f"more than {JUMP:.0f} times above or below every year beside it"
    return None


def printed_on_page(text: str, page: int | None, code: str, value: float) -> bool:
    """The page the value was read from prints it in a row of that name with three digits or more ("5.6" of a share column
    proves nothing) and is a consolidated statement. Pure."""
    t = dict(verify_figures.pages_of(text)).get(page)
    if not t or wrong_page(t):
        return False
    strict, weak = verify_figures.LABELS[code]
    rows = verify_figures.rows_for(t, strict) or verify_figures.rows_for(t, weak)
    return any(verify_figures.prints(n, value) and len(re.sub(r"\D", "", n).strip("0")) >= 3 for _ln, nums in rows for n in nums[:16])


def review(conn, company_id=None) -> list[dict]:
    """Current PDF key figures that are implausible and not confirmed, with the evidence."""
    rows = conn.execute(
        """select v.id, v.company_id, c.slug, v.fiscal_year as fy, v.line_item_code as code, v.value::float8 as value, v.method,
                  v.source_filing_id as fid, v.source_page as page,
                  (select ft.storage_key from filing_texts ft where ft.filing_id = v.source_filing_id and ft.is_current) as text_key
           from financial_values v join companies c on c.id = v.company_id
           where v.known_to is null and v.fiscal_period = 'FY' and v.consolidation = 'consolidated' and v.line_item_code = any(%s)
             and (%s::uuid is null or v.company_id = %s::uuid)
             and exists (select 1 from financial_values p where p.company_id = v.company_id and p.known_to is null and p.method = 'pdf_table')""",
        (list(KEY), company_id, company_id)).fetchall()
    by: dict = {}
    for r in rows:
        by.setdefault(r["company_id"], {}).setdefault(r["fy"], {})[r["code"]] = r["value"]
    out, texts = [], {}
    for r in rows:
        if r["method"] != "pdf_table":
            continue
        why = implausible(by[r["company_id"]], r["fy"], r["code"])
        if not why:
            continue
        key = r["text_key"]
        if key not in texts:
            texts.clear()  # one report at a time
            try:
                texts[key] = read_text(key) if key else ""
            except OSError:
                texts[key] = ""
        got = verify_figures.check(texts[key], r["code"], r["value"])
        if got["result"] == "confirmed" and got.get("where") != "outside the statement":
            continue
        if printed_on_page(texts[key], r["page"], r["code"], r["value"]):
            continue
        out.append({**r, "why": why, "evidence": got})
    return out


def apply(conn, company_id=None) -> list[dict]:
    """Withhold what review() finds, with the rest of the statement. Idempotent; does not commit."""
    found = review(conn, company_id)
    for r in found:
        conn.execute(
            """update financial_values v set known_to = now(), qc_flags = array(select distinct x from unnest(v.qc_flags || %s::text) x)
               where v.company_id = %s and v.source_filing_id = %s and v.fiscal_year = %s and v.fiscal_period = 'FY' and v.known_to is null
                 and v.method = 'pdf_table' and v.mapping_version not like 'pdf-shares-%%'
                 and v.line_item_code in (select code from line_item_definitions where statement = any(%s))
               returning v.line_item_code""", (IMPLAUSIBLE, r["company_id"], r["fid"], r["fy"], list(STATEMENTS[r["code"]])))
        # no longer a printed value that waits for a current one (app.financials_pdf.state.gaps)
        conn.execute(
            """update pdf_extract_state s set keys = array(select k from unnest(s.keys) k where not (split_part(k, '|', 2) = %s
                   and split_part(k, '|', 1) in (select code from line_item_definitions where statement = any(%s))))
               where s.filing_id = %s and s.extractor = 'statements'""", (str(r["fy"]), list(STATEMENTS[r["code"]]), r["fid"]))
    return found


def main() -> None:
    with connect() as conn:
        for r in apply(conn):
            e = r["evidence"]
            print(f"{r['slug']:34} {r['fy']} {r['code']:13} {r['value'] / 1e6:,.3f}m: {r['why']}; report: {e['result']} p{e.get('page')} {e.get('line', '')}")
        conn.commit() if "--apply" in sys.argv else conn.rollback()


if __name__ == "__main__":
    main()
