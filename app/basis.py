"""One accounting basis per company and year (home annual report vs. SEC filing).

A European issuer may publish the same year twice: in its home annual report (EU IFRS; ESEF or PDF) and in a 20-F, 40-F
or 10-K. The two can follow different rules (Deutsche Bank: EU hedge accounting carve-out vs. IASB IFRS; QIAGEN: IFRS
vs. US GAAP) and must not be shown side by side. The rule, applied by every writer of financial_values:

1. The home report wins for issuers of HOME_COUNTRIES. Where both give an item, the home value is the current one.
2. SEC values fill a year only where both reports agree on every key figure they share (KEY). Where they differ, the
   SEC values of that year are retired and flagged OTHER_BASIS (the raw facts stay in xbrl_facts).
3. A year without net income and total assets from the home report belongs to the SEC filing; lone home figures of
   such a year (an opening balance of equity) give way when the company's bases differ.
4. "Agree" means within the printed unit or 0.02 %. A value that is the other one rounded ("1,440,000" for 1,435,067, a
   tag on a sentence) is no disagreement, but it never replaces the exact figure.

Companies whose only source is the SEC filing (SAP) are not touched. Evidence for (2) is read from xbrl_facts, so it
does not depend on which values happen to be current.

    python -m app.basis            # list what would change
    python -m app.basis --apply
"""
from __future__ import annotations

import sys

from app.db import connect

HOME_COUNTRIES = ("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE IS LI NO GB CH").split()
KEY = ("net_income", "net_income_parent", "profit_before_tax", "total_assets", "total_equity", "equity_parent")
ANCHORS = ("net_income", "net_income_parent", "total_assets")
ANNUAL_FORMS = ("20-F", "20-F/A", "40-F", "40-F/A", "10-K", "10-K/A")
OTHER_BASIS = "other_basis"  # qc flag of a retired value
IS_SEC = "exists (select 1 from sec_filing_meta sm where sm.filing_id = {a}.source_filing_id)"


def is_rounding_of(rounded: float, exact: float) -> bool:
    """rounded is exact rounded to its own number of significant digits (at most 4; fewer digits than exact has). Pure."""
    if not rounded or not exact or (rounded > 0) != (exact > 0):
        return False
    r, e = abs(rounded), abs(exact)
    if r != int(r):
        return False
    digits = str(int(r)).rstrip("0")
    if len(digits) > 4:
        return False
    unit = 10 ** (len(str(int(r))) - len(digits))
    return unit > 1 and e % unit != 0 and abs(e - r) <= unit / 2


def agrees(home: float, sec: float, scale: float = 0) -> bool:
    return abs(home - sec) <= max(scale or 0, 2e-4 * abs(home)) or is_rounding_of(sec, home) or is_rounding_of(home, sec)


def decide(home: dict[int, dict], sec: dict[int, dict], own: set[tuple[int, str]], standard_differs: bool = False) -> dict:
    """home / sec: {fiscal year: {code: (value, currency, scale)}}; own: (year, code) pairs whose home value was printed in
    that year's own report. Returns {"differ": bool, "barred": years in which SEC
    values must not stand, "strays": years that belong to the SEC filing}. Pure."""
    conflict, shared, proof = set(), set(), False
    for y in home.keys() & sec.keys():
        for code in KEY:
            h, s = home[y].get(code), sec[y].get(code)
            if not h or not s:
                continue
            shared.add(y)
            if h[1] != s[1] or not agrees(h[0], s[0], h[2]):
                conflict.add(y)
                proof = proof or (y, code) in own
    # a comparative may be restated; only a year's own report shows that the two reports follow different rules
    differ = standard_differs or proof
    barred, strays = set(), set()
    for y, codes in home.items():
        if any(c in codes for c in ANCHORS):
            if differ and (y in conflict or y not in shared or standard_differs):
                barred.add(y)
        elif differ and any(c in sec.get(y, {}) for c in ANCHORS):
            strays.add(y)
    return {"differ": differ, "barred": barred, "strays": strays, "conflict": conflict}


def applies(conn, company_id) -> bool:
    return bool(conn.execute(
        """select 1 from companies c where c.id = %s and c.country_code = any(%s)
             and exists (select 1 from filings f join sources s on s.id = f.source_id
                         where f.company_id = c.id and s.key <> 'sec_edgar')
             and exists (select 1 from filings f join sec_filing_meta m on m.filing_id = f.id
                         where f.company_id = c.id and m.form = any(%s))""",
        (company_id, HOME_COUNTRIES, list(ANNUAL_FORMS))).fetchone())


def home_values(conn, company_id) -> tuple[dict, set[tuple[int, str]], set[str]]:
    out: dict[int, dict] = {}
    own, standards = set(), set()
    for r in conn.execute(
            f"""select v.fiscal_year as fy, v.line_item_code as code, v.value::float8 as value, v.currency, v.accounting_standard as std,
                       coalesce(f.fiscal_year, extract(year from f.period_end)::int) as ffy, v.method,
                       (select max(r.scale)::float8 from statement_roles r where r.filing_id = f.id and r.source = 'pdf') as scale
                from financial_values v join filings f on f.id = v.source_filing_id
                where v.company_id = %s and v.known_to is null and v.fiscal_period = 'FY' and v.consolidation = 'consolidated'
                  and v.line_item_code = any(%s) and not {IS_SEC.format(a="v")}""", (company_id, list(KEY))).fetchall():
        out.setdefault(r["fy"], {})[r["code"]] = (r["value"], r["currency"], r["scale"] if r["method"] == "pdf_table" else 0)
        if r["ffy"] == r["fy"]:
            own.add((r["fy"], r["code"]))
        standards.add(r["std"])
    return out, own, standards


def sec_values(conn, company_id) -> tuple[dict, set[str]]:
    """Key figures of the SEC annual reports, from the stored facts."""
    from app.financials.template import CONCEPT_TO_CORE
    from app.financials_us.mapping import CONCEPT_INDEX

    out: dict[int, dict] = {}
    rank: dict[tuple, int] = {}
    standards = set()
    for r in conn.execute(
            """select f.fiscal_year as fy, x.taxonomy, x.concept, x.value::float8 as value, x.unit
               from xbrl_facts x join filings f on f.id = x.filing_id join sec_filing_meta m on m.filing_id = f.id
               where x.company_id = %s and m.form = any(%s) and f.fiscal_year is not null and x.dimensions = '{}'::jsonb
                 and length(x.unit) = 3
                 and (x.period_start is null or x.period_end - x.period_start between 330 and 380)""",
            (company_id, list(ANNUAL_FORMS))).fetchall():
        hits = CONCEPT_INDEX.get(r["concept"], []) if r["taxonomy"] == "us-gaap" else [CONCEPT_TO_CORE.get(r["concept"])]
        for hit in hits:
            if not hit or hit[0] not in KEY:
                continue
            standards.add("us_gaap" if r["taxonomy"] == "us-gaap" else "ifrs")
            k = (r["fy"], hit[0])
            if k not in rank or hit[1] < rank[k]:
                rank[k] = hit[1]
                out.setdefault(r["fy"], {})[hit[0]] = (r["value"], r["unit"].upper(), 0)
    return out, standards


def decision(conn, company_id, sec: dict | None = None, standards: set[str] | None = None) -> dict:
    """decide() for a company as stored; none of it when the rule does not apply to the company."""
    if not applies(conn, company_id):
        return {"differ": False, "barred": set(), "strays": set(), "conflict": set()}
    home, own, home_std = home_values(conn, company_id)
    if sec is None:
        sec, standards = sec_values(conn, company_id)
    differs = "us_gaap" in (standards or set()) and "ifrs" in home_std and "us_gaap" not in home_std
    return decide(home, sec, own, differs)


def apply(conn, company_id) -> dict:
    """Retire current values that mix bases. Idempotent; does not commit."""
    d = decision(conn, company_id)
    sec = stray = 0
    if d["barred"]:
        sec = len(conn.execute(
            f"""update financial_values v set known_to = now(), qc_flags = array(select distinct x from unnest(v.qc_flags || %s::text) x)
                where v.company_id = %s and v.known_to is null and v.fiscal_period in ('FY', 'Q4') and v.fiscal_year = any(%s)
                  and v.consolidation = 'consolidated' and v.mapping_version not like 'pdf-shares-%%' and {IS_SEC.format(a="v")}
                  -- share counts do not depend on the accounting rules
                  and v.line_item_code not in (select code from line_item_definitions where unit_kind = 'shares')
                returning v.id""", (OTHER_BASIS, company_id, sorted(d["barred"]))).fetchall())
    if d["strays"]:
        stray = len(conn.execute(
            f"""update financial_values v set known_to = now(), qc_flags = array(select distinct x from unnest(v.qc_flags || %s::text) x)
                where v.company_id = %s and v.known_to is null and v.fiscal_period = 'FY' and v.fiscal_year = any(%s)
                  and v.currency <> 'N/A' and not {IS_SEC.format(a="v")}
                returning v.id""", (OTHER_BASIS, company_id, sorted(d["strays"]))).fetchall())
    return {**d, "sec_retired": sec, "home_retired": stray}


def yield_to_home(conn, company_id, keys: list[tuple[str, int, str]]) -> int:
    """Retire current values (line item, year, period) that an ESEF value is about to replace: SEC and PDF values alike."""
    n = 0
    for code, fy, fp in keys:
        n += conn.execute(
            """update financial_values set known_to = now() where company_id = %s and line_item_code = %s and fiscal_year = %s
               and fiscal_period = %s and consolidation = 'consolidated' and known_to is null""", (company_id, code, fy, fp)).rowcount
    return n


def apply_all(conn) -> list[dict]:
    out = []
    for r in conn.execute(
            """select c.id, c.slug from companies c where c.merged_into_id is null and c.country_code = any(%s)
                 and exists (select 1 from filings f join sec_filing_meta m on m.filing_id = f.id
                             where f.company_id = c.id and m.form = any(%s))
                 and exists (select 1 from filings f join sources s on s.id = f.source_id
                             where f.company_id = c.id and s.key <> 'sec_edgar')""",
            (HOME_COUNTRIES, list(ANNUAL_FORMS))).fetchall():
        out.append({"slug": r["slug"], **apply(conn, r["id"])})
    return out


def main() -> None:
    with connect() as conn:
        for r in apply_all(conn):
            print(r["slug"], {k: sorted(v) if isinstance(v, set) else v for k, v in r.items() if k != "slug"})
        conn.commit() if "--apply" in sys.argv else conn.rollback()


if __name__ == "__main__":
    main()
