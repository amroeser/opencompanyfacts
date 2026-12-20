"""The current base figures and ratios of a company: one place, used by everything that shows "now".

Rule
  earnings (flows)   the last four quarters (company_ttm) when they are newer than the last fiscal year, continue from exactly that
                     year and are not old; else the last fiscal year. Never a mix: a flow that the quarters do not give is left out.
  balance sheet      the quarter's balance sheet when the same quarter gives equity and total assets; else the last fiscal year.
  shares             the quarter's count when stored, else the last fiscal year's.
  dividend           the last fiscal year's dividend per share (quarters do not say what a full year pays).
Every value carries its basis ("ttm", "quarter", "fy") and the period end. Prices are never part of this module's data; ratios() takes one.

Users: app.prices.market_job, /v1/companies/{key}/market, the DCF page's market block, peers and multiples, the sector monitor's last
year, the last point of the multiples history, the report and the presentation content. Other periods on purpose: see OTHER_PERIODS."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from app import ttm
from app.prices.metrics import DERIVED_CODES, PER_SHARE_CODES, derive_inputs, market_metrics

FLOWS = set(ttm.FLOW) | set(ttm.MORE_FLOW) | {"ebitda", "free_cash_flow", "ebit"}
RATIO_CODES = ["net_income_parent", "net_income", "net_income_nci", "equity_parent", "total_equity", "net_debt", "total_debt", "cash", "ebitda", "dividends_per_share",
               "eps_diluted", "eps_basic", "shares_outstanding", "shares_weighted_diluted", "shares_weighted_basic", "free_cash_flow", "operating_cash_flow", "capex",
               "capex_total", "revenue", "nci", "total_assets", "interest_expense", *DERIVED_CODES]
# places that show figures of another period, and why
OTHER_PERIODS = {
    "app.routers.trust.multiples_history (all weeks but the last)": "history: each week uses the annual figures published by then; past quarters are not stored",
    "app.valuation.monitor.historical_multiples": "history at fiscal year ends",
    "app.analysis.dcf / app.valuation.workbench (forecast model)": "the three-statement model opens with a full annual balance sheet and cash flow statement",
    "app.scores, company_metrics, screener figures without mkt_": "growth and quality scores compare complete fiscal years",
    "app.routers.financials": "shows the reported periods themselves",
}


@dataclass
class Current:
    company_id: str
    currency: str | None = None
    fy: int | None = None
    fy_end: date | None = None
    basis: str = "fy"
    period_end: date | None = None
    values: dict[str, float] = field(default_factory=dict)
    on: dict[str, tuple[str, date | None]] = field(default_factory=dict)      # code -> (basis, period end)
    prior: dict[str, float] = field(default_factory=dict)                     # the four quarters one year earlier
    annual: dict[str, float] = field(default_factory=dict)                    # the last fiscal year, for comparison
    shares: float | None = None
    notes: list[str] = field(default_factory=list)
    accession: str | None = None


def latest_year(conn, cid: str) -> int | None:
    """Newest fiscal year with a result or a balance sheet (a lone figure of a later year is not a year)."""
    r = conn.execute("""select max(fiscal_year) as y from financial_values where company_id = %s and known_to is null and fiscal_period = 'FY'
                        and line_item_code in ('net_income', 'net_income_parent', 'total_assets', 'revenue')""", (cid,)).fetchone()
    return r["y"] if r else None


def load(conn, cid: str) -> Current:
    c = Current(cid, fy=latest_year(conn, cid))
    if c.fy is None:
        return c
    ends: dict[date, int] = {}
    curs: dict[str, int] = {}
    f: dict[str, float] = {}
    for r in conn.execute("""select line_item_code as code, value::float8 as v, currency, period_end from financial_values
                             where company_id = %s and fiscal_year = %s and fiscal_period = 'FY' and known_to is null""", (cid, c.fy)).fetchall():
        f[r["code"]] = r["v"]
        cur = (r["currency"] or "").strip()
        if r["code"] not in PER_SHARE_CODES and cur not in ("", "N/A", "pdf"):
            curs[cur] = curs.get(cur, 0) + 1
            if r["period_end"]:
                ends[r["period_end"]] = ends.get(r["period_end"], 0) + 1
    c.currency = max(curs, key=curs.get) if curs else None
    c.fy_end = c.period_end = max(ends, key=ends.get) if ends else None
    f, c.shares, c.notes = derive_inputs(f)
    if f.get("total_debt") is None and any(f.get(x) is not None for x in ("noncurrent_borrowings", "current_borrowings", "current_portion_lt_borrowings")):
        f["total_debt"] = sum(abs(f.get(x) or 0.0) for x in ("noncurrent_borrowings", "current_borrowings", "current_portion_lt_borrowings", "noncurrent_lease_liabilities", "current_lease_liabilities"))
    for k in ("ebit", "operating_income", "ebitda"):      # a misread total, not a result
        if f.get(k) is not None and (f.get("revenue") or 0) > 0 and f[k] >= 0.95 * f["revenue"]:
            f.pop(k)
    if f.get("total_debt") is None and any(f.get(k) is not None for k in ("noncurrent_borrowings", "current_borrowings", "current_portion_lt_borrowings")):
        f["total_debt"] = sum(abs(f.get(k) or 0.0) for k in ("noncurrent_borrowings", "current_borrowings", "current_portion_lt_borrowings", "noncurrent_lease_liabilities", "current_lease_liabilities"))
    c.annual = dict(f)
    c.values, c.on = dict(f), {k: ("fy", c.fy_end) for k in f}
    t = ttm.load(conn, cid, c.currency, c.fy_end)
    v = t.get("values") or {}
    if v.get("eps_diluted") is None or (v.get("net_income_parent") is None and v.get("net_income") is None):
        return c
    end = t["end"]
    c.basis, c.period_end, c.accession = "ttm", end, t.get("accession")
    flows = {k: x for k, x in v.items() if k in FLOWS}
    if flows.get("net_income_parent") is None and not c.annual.get("nci") and not c.annual.get("net_income_nci"):
        flows["net_income_parent"] = flows["net_income"]
    if "operating_income" in flows:
        flows.setdefault("ebit", flows["operating_income"])
    if flows.get("operating_cash_flow") is not None and flows.get("capex") is not None:
        flows["free_cash_flow"] = flows["operating_cash_flow"] - abs(flows["capex"]) - abs(flows.get("capex_intangibles") or 0.0)
    for k in [k for k in c.values if k in FLOWS or k in ("eps_basic", "capex_total")]:
        c.values.pop(k), c.on.pop(k)
    c.values.update(flows)
    c.on.update({k: ("ttm", end) for k in flows})
    bal = {k: x for k, x in v.items() if k in ttm.INSTANT}
    if bal.get("total_assets") and (bal.get("equity_parent") is not None or bal.get("total_equity") is not None):
        for k in [k for k in c.values if k in ttm.BALANCE]:
            c.values.pop(k), c.on.pop(k)
        c.values.update(bal)
        c.on.update({k: ("quarter", end) for k in bal})
    if v.get("shares_outstanding"):
        c.shares = c.values["shares_outstanding"] = v["shares_outstanding"]
        c.on["shares_outstanding"] = ("quarter", end)
    c.prior = {k[:-3]: x for k, x in v.items() if k.endswith("_py")}
    c.notes = [n for n in c.notes if not n.startswith(("P/E uses basic EPS", "Das KGV beruht auf dem unverwässerten", "EBITDA ="))]
    return c


def ratios(c: Current, price: float | None) -> dict[str, dict]:
    """code -> {value, basis, end} of the market ratios at a price in the reporting currency. Pure."""
    out = {}
    need = {"pe": ("eps_diluted", "net_income_parent", "net_income"), "pb": ("equity_parent", "total_equity"), "ev_ebitda": ("ebitda",), "ev": ("total_debt", "net_debt"),
            "dividend_yield": ("dividends_per_share",), "market_cap": ("shares_outstanding",)}
    for m in market_metrics(price, c.shares, c.values):
        first = next((k for k in need.get(m["code"], ()) if c.values.get(k) is not None), None)
        basis, end = c.on.get(first, ("fy", c.fy_end)) if first else ("fy", c.fy_end)
        out[m["code"]] = {**m, "basis": basis, "end": end}
    mc = out["market_cap"]["value"]
    if c.basis == "ttm" and price is not None:
        year = {m["code"]: m for m in market_metrics(price, c.shares, c.annual)}
        # an input the quarters do not give: the whole ratio is the last fiscal year's, never half of each
        if out["ev"]["value"] is None and c.values.get("total_debt") is None and c.values.get("net_debt") is None and year["ev"]["value"] is not None:
            out["ev"] = {**year["ev"], "basis": "fy", "end": c.fy_end}
        if out["ev_ebitda"]["value"] is None and (c.values.get("ebitda") is None or out["ev"]["basis"] == "fy") and not (c.values.get("ebitda") or 1) <= 0 and year["ev_ebitda"]["value"] is not None:
            out["ev_ebitda"] = {**year["ev_ebitda"], "basis": "fy", "end": c.fy_end}
    fcf = c.values.get("free_cash_flow")
    if fcf is None and c.values.get("operating_cash_flow") is not None and (c.values.get("capex_total") or c.values.get("capex")) is not None:
        fcf = c.values["operating_cash_flow"] - abs(c.values.get("capex_total") or c.values["capex"])
    if fcf is None and c.basis == "ttm" and (c.values.get("operating_cash_flow") is None or c.values.get("capex") is None):
        a = c.annual
        fcf = a.get("free_cash_flow")
        if fcf is None and a.get("operating_cash_flow") is not None and (a.get("capex_total") or a.get("capex")) is not None:
            fcf = a["operating_cash_flow"] - abs(a.get("capex_total") or a["capex"])
        if fcf is not None:
            out["fcf_yield"] = {"code": "fcf_yield", "value": fcf / mc if mc else None, "basis": "fy", "end": c.fy_end}
            return out
    b, e = c.on.get("free_cash_flow") or c.on.get("operating_cash_flow") or ("fy", c.fy_end)
    out["fcf_yield"] = {"code": "fcf_yield", "value": fcf / mc if fcf is not None and mc else None, "basis": b, "end": e}
    return out


def implausible(c: Current, price: float | None) -> str | None:
    from app.analysis.prices import implausible_market_cap
    v = c.values
    return implausible_market_cap(price * c.shares if price and c.shares else None, v.get("net_income_parent") or v.get("net_income"), v.get("revenue"),
                                  v.get("equity_parent") or v.get("total_equity"), price, v.get("eps_diluted"))
