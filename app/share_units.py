"""Share counts reported in millions or thousands, corrected once in the data so that every reader gets them right.

    python -m app.share_units            # list what would change
    python -m app.share_units --apply

Some filings tag the weighted average number of shares in millions although the unit says "shares" (Deutsche Bank 20-F
2018 to 2020: 2,102.2). A value per share then comes out a million times too high. A count is corrected only when

- it is below 100,000 shares (no listed company has so few), and
- exactly one of the factors 1,000 and 1,000,000 brings it near (half to double) to what the same company's other figures say:
  net income of the owners / basic EPS of the same year, or the median of its counts of other years.

Otherwise it is withheld. The old row keeps its place with known_to and the flag 'implausible' (so no history uses it); the
corrected row keeps filing, date and source. Idempotent; runs after every ingest.
"""
from __future__ import annotations

import sys
from statistics import median

from app.db import connect

CODES = ("shares_outstanding", "shares_weighted_basic", "shares_weighted_diluted")
MIN_SHARES, MAX_SHARES = 1e5, 3e10
MAPPING_VERSION = "share-units-2026.12"


def implied_shares(net_income: float | None, eps: float | None) -> float | None:
    """Weighted average shares by net income of the owners / basic EPS; None when the EPS is too small to divide by or the
    result is no possible share count. Pure."""
    if not net_income or not eps or abs(eps) < 0.05 or net_income / eps <= 0:
        return None
    n = net_income / eps
    return n if MIN_SHARES <= n <= MAX_SHARES else None


def factor(count: float, implied: float | None, others: list[float]) -> float | None:
    """1 when the count is plausible, 1e3 or 1e6 when it is printed in that unit, None when nothing fits. Pure."""
    if count >= MIN_SHARES:
        return 1.0
    refs = [r for r in (implied, median(others) if others else None) if r]
    hits = {f for f in (1e3, 1e6) for r in refs if 0.5 <= count * f / r <= 2}
    return hits.pop() if len(hits) == 1 and count > 0 else None


def apply(conn, dry: bool = False) -> list[dict]:
    rows = conn.execute(
        """select v.id, v.company_id, c.slug, v.line_item_code as code, v.fiscal_year as fy, v.fiscal_period as fp, v.value::float8 as value
           from financial_values v join companies c on c.id = v.company_id
           where v.known_to is null and v.line_item_code = any(%s) and v.value > 0 and v.value < %s""", (list(CODES), MIN_SHARES)).fetchall()
    out = []
    for r in rows:
        own = {x["code"]: x["v"] for x in conn.execute(
            """select line_item_code as code, value::float8 as v from financial_values where company_id = %s and fiscal_year = %s and fiscal_period = %s
               and known_to is null and line_item_code in ('net_income_parent', 'eps_basic')""", (r["company_id"], r["fy"], r["fp"])).fetchall()}
        others = [x["v"] for x in conn.execute(
            """select value::float8 as v from financial_values where company_id = %s and fiscal_period = 'FY' and known_to is null
               and line_item_code = any(%s) and value >= %s""", (r["company_id"], list(CODES), MIN_SHARES)).fetchall()]
        f = factor(r["value"], implied_shares(own.get("net_income_parent"), own.get("eps_basic")), others)
        out.append({**r, "factor": f})
        if dry:
            continue
        conn.execute("""update financial_values set known_to = now(), qc_flags = array(select distinct x from unnest(qc_flags || 'implausible'::text) x)
                        where id = %s""", (r["id"],))
        if f:
            conn.execute(
                """insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_start, period_end, value, currency, accounting_standard,
                       consolidation, source_filing_id, source_fact_id, source_page, method, mapping_version, is_restated, known_from, confidence)
                   select company_id, line_item_code, fiscal_year, fiscal_period, period_start, period_end, value * %s, currency, accounting_standard,
                       consolidation, source_filing_id, source_fact_id, source_page, method, %s, is_restated, known_from, 0.9
                   from financial_values where id = %s""", (f, MAPPING_VERSION, r["id"]))
    return out


def main(argv: list[str]) -> int:
    with connect() as conn:
        res = apply(conn, "--apply" not in argv)
        for r in res:
            print(f"{r['slug']:40} {r['fy']} {r['fp']} {r['code']:24} {r['value']:>14,.1f} -> " + (f"x {r['factor']:,.0f}" if r["factor"] else "withheld"))
        conn.commit() if "--apply" in argv else conn.rollback()
    print(f"{len(res)} share counts below {MIN_SHARES:,.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
