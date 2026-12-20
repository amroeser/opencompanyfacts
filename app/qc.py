"""Plausibility checks on financial_values, shared by every pipeline step that writes values.

Each check is a pure function of the current values (known_to is null): a flag is set on a row exactly when its check
holds, whichever step runs it and in whatever order. A step calls run() for the rows it owns (its scope) and the
flags it owns; it removes and re-derives only those flags on those rows and keeps every other flag (a later hourly
sweep no longer clears the flags of another step, e.g. gross_gt_revenue of app.financials). qc_status follows the
flags: 'flagged' with at least one flag, else 'passed'; 'rejected' rows (a human decision) are never touched.
Only rows whose flags or status change are written.
"""
from __future__ import annotations

from collections.abc import Iterable

YOY_ITEMS = ("revenue", "total_assets", "total_equity")
NEGATIVE_NOT_EXPECTED = ("revenue", "total_assets", "cash", "inventories", "ppe", "goodwill", "shares_outstanding")

# flag -> SQL selecting the ids of in-scope rows (CTE "s") that carry the flag. Comparisons use every current value
# of the company (any source), so the result does not depend on the scope a step passes.
CHECKS: dict[str, str] = {
    # more than 60 % change against the previous fiscal year (same item, period FY, same consolidation)
    "yoy_jump": f"""
        select s.id from s join financial_values p
          on p.company_id = s.company_id and p.line_item_code = s.line_item_code and p.fiscal_period = 'FY'
         and p.consolidation = s.consolidation and p.fiscal_year = s.fiscal_year - 1 and p.known_to is null
        where s.fiscal_period = 'FY' and s.line_item_code in {YOY_ITEMS!r} and p.value <> 0
          and abs(s.value / p.value - 1) > 0.6""",
    # total assets differ from the printed total equity and liabilities by more than 0.5 %; only where no such total
    # exists, from total liabilities + total equity (equity may leave out AT1 capital or minorities where the total is printed)
    "bs_not_balanced": """
        select s.id from s join financial_values t
          on t.company_id = s.company_id and t.fiscal_year = s.fiscal_year and t.fiscal_period = s.fiscal_period
         and t.consolidation = s.consolidation and t.line_item_code = 'total_equity_and_liabilities' and t.known_to is null
        where s.line_item_code = 'total_assets' and abs(s.value - t.value) > 0.005 * abs(s.value)
        union
        select s.id from s
          join financial_values l on l.company_id = s.company_id and l.fiscal_year = s.fiscal_year
           and l.fiscal_period = s.fiscal_period and l.consolidation = s.consolidation
           and l.line_item_code = 'total_liabilities' and l.known_to is null
          join financial_values e on e.company_id = s.company_id and e.fiscal_year = s.fiscal_year
           and e.fiscal_period = s.fiscal_period and e.consolidation = s.consolidation
           and e.line_item_code = 'total_equity' and e.known_to is null
        where s.line_item_code = 'total_assets' and abs(s.value - (l.value + e.value)) > 0.005 * abs(s.value)
          and not exists (select 1 from financial_values t where t.company_id = s.company_id and t.fiscal_year = s.fiscal_year
                            and t.fiscal_period = s.fiscal_period and t.consolidation = s.consolidation
                            and t.line_item_code = 'total_equity_and_liabilities' and t.known_to is null)""",
    # gross profit above revenue (0.1 % rounding)
    "gross_gt_revenue": """
        select s.id from s join financial_values r
          on r.company_id = s.company_id and r.fiscal_year = s.fiscal_year and r.fiscal_period = s.fiscal_period
         and r.consolidation = s.consolidation and r.line_item_code = 'revenue' and r.known_to is null
        where s.line_item_code = 'gross_profit' and s.value > r.value * 1.001""",
    # negative where the item cannot be negative
    "negative_not_expected": f"""
        select s.id from s where s.value < 0 and s.line_item_code in {NEGATIVE_NOT_EXPECTED!r}""",
}
ALL_FLAGS = tuple(CHECKS)


def run(conn, scope: str = "true", params: dict | None = None, flags: Iterable[str] = ALL_FLAGS) -> dict:
    """Re-derive `flags` on the current values matching `scope` (SQL over financial_values alias f, with %(name)s
    parameters from `params`). Other flags on those rows are kept. Returns {"flagged": rows of the scope carrying one of
    the flags, "written": rows changed}. Idempotent; does not commit."""
    flags = tuple(flags)
    unknown = set(flags) - set(CHECKS)
    if unknown:
        raise ValueError(f"unknown QC flags: {sorted(unknown)}")
    hits = "\n        union all\n".join(f"select h.id, '{f}'::text as flag from ({CHECKS[f]}) h" for f in flags)
    sql = f"""
        with s as materialized (
          select f.id, f.company_id, f.line_item_code, f.fiscal_year, f.fiscal_period, f.consolidation, f.value,
                 f.qc_flags, f.qc_status
          from financial_values f where f.known_to is null and f.qc_status <> 'rejected' and ({scope})),
        hit as ({hits}),
        agg as (select id, array_agg(distinct flag) as flags from hit group by id),
        want as (
          select s.id, s.qc_flags as old_flags, s.qc_status as old_status,
                 array(select distinct x from unnest(
                         array(select y from unnest(s.qc_flags) y where y <> all(%(owned)s::text[])) || coalesce(a.flags, '{{}}')) x
                       order by x) as flags
          from s left join agg a on a.id = s.id
          where a.id is not null or s.qc_flags && %(owned)s::text[] or s.qc_status <> 'passed' or s.qc_flags <> '{{}}'),
        upd as (
          update financial_values f set qc_flags = w.flags,
                 qc_status = case when cardinality(w.flags) > 0 then 'flagged' else 'passed' end
          from want w
          where f.id = w.id and (w.flags <> w.old_flags
                                 or w.old_status <> case when cardinality(w.flags) > 0 then 'flagged' else 'passed' end)
          returning f.id)
        select (select count(*) from agg)::int as flagged, (select count(*) from upd)::int as written"""
    r = conn.execute(sql, {**(params or {}), "owned": list(flags)}).fetchone()
    return {"flagged": r["flagged"] if isinstance(r, dict) else r[0], "written": r["written"] if isinstance(r, dict) else r[1]}
