"""Cash-flow statement analysis (pure functions).

Input: `series` = {line_item_code: {fiscal_year: Point}} where Point is a dict with at least `value`
(full currency units) and optionally `source_filing_id`, `concept`, `page`, `method`.
Sign convention of our standardised data: capex, dividends and buybacks are positive amounts (outflows).

Metrics per fiscal year (None when an input is missing, with the reason in `null_reasons`):
  cash_conversion   = operating_cash_flow / net_income
  capex_total       = capex + capex_intangibles (or capex_total when reported/derived)
  fcf               = operating_cash_flow - capex_total
  fcf_margin        = fcf / revenue
  capex_to_da       = capex_total / depreciation & amortisation
  accruals_ratio    = (net_income - operating_cash_flow) / average total assets   (Sloan 1996, cash-flow version)
  operating_nwc     = inventories + trade_receivables + contract_assets - trade_payables - contract_liabilities
  delta_nwc         = operating_nwc(t) - operating_nwc(t-1)
  roic              = EBIT * (1 - tax rate) / average invested capital, invested capital = equity + debt - cash
"""
from __future__ import annotations

from typing import Any

from app.i18n import tl

Series = dict[str, dict[int, dict[str, Any]]]

ACCRUALS_HIGH = 0.10       # Sloan-type warning threshold (share of average assets)
ACCRUALS_WATCH = 0.05
CONVERSION_LOW = 0.80      # OCF below 80% of net income
CAPEX_DA_LOW = 0.80        # capex below 80% of D&A: possible under-investment


def val(series: Series, code: str, year: int) -> float | None:
    p = series.get(code, {}).get(year)
    return None if p is None or p.get("value") is None else float(p["value"])


def src(series: Series, code: str, year: int) -> dict | None:
    p = series.get(code, {}).get(year)
    if p is None:
        return None
    return {k: p.get(k) for k in ("source_filing_id", "concept", "page", "method", "filing_title") if p.get(k) is not None} | {
        "line_item": code, "fiscal_year": year, "value": p.get("value")}


def first(series: Series, codes: list[str], year: int) -> tuple[float | None, str | None]:
    for c in codes:
        v = val(series, c, year)
        if v is not None:
            return v, c
    return None, None


def div(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or b == 0:
        return None
    return a / b


def capex_total(series: Series, year: int) -> tuple[float | None, list[str]]:
    v = val(series, "capex_total", year)
    if v is not None:
        return abs(v), ["capex_total"]
    c, ci = val(series, "capex", year), val(series, "capex_intangibles", year)
    if c is None and ci is None:
        return None, []
    return abs(c or 0.0) + abs(ci or 0.0), [x for x, y in (("capex", c), ("capex_intangibles", ci)) if y is not None]


def d_and_a(series: Series, year: int) -> tuple[float | None, str | None]:
    v, code = first(series, ["cf_depreciation_amortisation", "depreciation_amortisation"], year)
    return (abs(v), code) if v is not None else (None, None)


def operating_nwc(series: Series, year: int) -> float | None:
    inv, rec, ca = val(series, "inventories", year), val(series, "trade_receivables", year), val(series, "contract_assets", year)
    pay, cl = val(series, "trade_payables", year), val(series, "contract_liabilities", year)
    if inv is None and rec is None:
        return None
    return (inv or 0) + (rec or 0) + (ca or 0) - (pay or 0) - (cl or 0)


def effective_tax_rate(series: Series, year: int) -> float | None:
    t = div(val(series, "income_tax", year), val(series, "profit_before_tax", year))
    if t is None or not (0.0 <= t <= 0.6):
        return None
    return t


def invested_capital(series: Series, year: int) -> float | None:
    eq = val(series, "total_equity", year)
    if eq is None:
        return None
    debt, _ = first(series, ["total_debt"], year)
    if debt is None:
        parts = [val(series, c, year) for c in ("noncurrent_borrowings", "current_borrowings", "current_portion_lt_borrowings",
                                                  "noncurrent_lease_liabilities", "current_lease_liabilities")]
        debt = sum(p for p in parts if p is not None) if any(p is not None for p in parts) else 0.0
    cash = val(series, "cash", year) or 0.0
    return eq + debt - cash


def years_available(series: Series) -> list[int]:
    ys = set(series.get("operating_cash_flow", {})) | set(series.get("revenue", {})) | set(series.get("net_income", {}))
    return sorted(ys)


def analyse(series: Series, max_years: int = 10) -> dict:
    """Per-year cash-flow quality metrics, trends and flags. Years ascending (oldest first)."""
    ys = years_available(series)[-max_years:]
    rows: list[dict] = []
    for i, y in enumerate(ys):
        prev = ys[i - 1] if i > 0 and ys[i - 1] == y - 1 else None
        ni = val(series, "net_income", y)
        ocf = val(series, "operating_cash_flow", y)
        rev = val(series, "revenue", y)
        cx, cx_codes = capex_total(series, y)
        da, da_code = d_and_a(series, y)
        fcf = None if ocf is None or cx is None else ocf - cx
        ta, ta_prev = val(series, "total_assets", y), val(series, "total_assets", prev) if prev else None
        avg_assets = (ta + ta_prev) / 2 if ta is not None and ta_prev is not None else ta
        nwc = operating_nwc(series, y)
        nwc_prev = operating_nwc(series, prev) if prev else None
        ebit, ebit_code = first(series, ["ebit", "operating_income"], y)
        tax = effective_tax_rate(series, y)
        ic, ic_prev = invested_capital(series, y), invested_capital(series, prev) if prev else None
        avg_ic = (ic + ic_prev) / 2 if ic is not None and ic_prev is not None else ic
        nopat = ebit * (1 - tax) if ebit is not None and tax is not None else None
        nulls: dict[str, str] = {}
        if ni is None:
            nulls["cash_conversion"] = tl("net income not reported", "Jahresüberschuss nicht berichtet")
        elif ni <= 0:
            nulls["cash_conversion"] = tl("net income not positive", "Jahresüberschuss nicht positiv")
        if cx is None:
            nulls["fcf"] = tl("capital expenditure not reported", "Investitionsauszahlungen nicht berichtet")
        if da is None:
            nulls["capex_to_da"] = tl("depreciation and amortisation not reported", "Abschreibungen nicht berichtet")
        row = {
            "fiscal_year": y,
            "revenue": rev, "net_income": ni, "operating_cash_flow": ocf, "capex_total": cx, "d_and_a": da, "fcf": fcf,
            "cash_conversion": div(ocf, ni) if ni and ni > 0 else None,
            "fcf_margin": div(fcf, rev),
            "capex_to_da": div(cx, da),
            "accruals_ratio": div(None if ni is None or ocf is None else ni - ocf, avg_assets),
            "operating_nwc": nwc,
            "delta_nwc": None if nwc is None or nwc_prev is None else nwc - nwc_prev,
            "tax_rate": tax,
            "roic": div(nopat, avg_ic) if avg_ic and avg_ic > 0 else None,
            "null_reasons": nulls,
            "sources": [s for s in (
                src(series, "net_income", y), src(series, "operating_cash_flow", y), src(series, "revenue", y),
                *[src(series, c, y) for c in cx_codes], src(series, da_code, y) if da_code else None,
                src(series, ebit_code, y) if ebit_code else None, src(series, "total_assets", y),
            ) if s],
        }
        rows.append(row)
    return {"years": [r["fiscal_year"] for r in rows], "rows": rows, "flags": flags(rows), "summary": summary(rows),
            "thresholds": {"accruals_high": ACCRUALS_HIGH, "accruals_watch": ACCRUALS_WATCH,
                           "cash_conversion_low": CONVERSION_LOW, "capex_to_da_low": CAPEX_DA_LOW}}


def cagr(first_v: float | None, last_v: float | None, n: int) -> float | None:
    if first_v is None or last_v is None or n <= 0 or first_v <= 0 or last_v <= 0:
        return None
    return (last_v / first_v) ** (1 / n) - 1


def summary(rows: list[dict]) -> dict:
    def avg(key: str, last: int = 3) -> float | None:
        xs = [r[key] for r in rows[-last:] if r.get(key) is not None]
        return sum(xs) / len(xs) if xs else None
    revs = [(r["fiscal_year"], r["revenue"]) for r in rows if r.get("revenue")]
    g = cagr(revs[0][1], revs[-1][1], revs[-1][0] - revs[0][0]) if len(revs) >= 2 else None
    return {"avg_cash_conversion_3y": avg("cash_conversion"), "avg_fcf_margin_3y": avg("fcf_margin"),
            "avg_capex_to_da_3y": avg("capex_to_da"), "avg_accruals_ratio_3y": avg("accruals_ratio"),
            "avg_roic_3y": avg("roic"), "revenue_cagr": g,
            "cumulative_fcf": sum(r["fcf"] for r in rows if r.get("fcf") is not None) if rows else None}


def flags(rows: list[dict]) -> list[dict]:
    out: list[dict] = []
    low_conv = [r["fiscal_year"] for r in rows if r.get("cash_conversion") is not None and r["cash_conversion"] < CONVERSION_LOW]
    if len(low_conv) >= 2:
        out.append({"code": "low_cash_conversion", "severity": "warning", "years": low_conv,
                    "message": tl(f"Operating cash flow below {CONVERSION_LOW:.0%} of net income in {len(low_conv)} years.",
                                  f"Operativer Cashflow in {len(low_conv)} Jahren unter {CONVERSION_LOW:.0%} des Jahresüberschusses.")})
    hi = [r["fiscal_year"] for r in rows if r.get("accruals_ratio") is not None and r["accruals_ratio"] > ACCRUALS_HIGH]
    if hi:
        out.append({"code": "high_accruals", "severity": "warning", "years": hi,
                    "message": tl(f"Accruals above {ACCRUALS_HIGH:.0%} of average assets: earnings rely on non-cash items.",
                                  f"Periodenabgrenzungen über {ACCRUALS_HIGH:.0%} der durchschnittlichen Bilanzsumme: "
                                  "das Ergebnis beruht auf nicht zahlungswirksamen Posten.")})
    under = [r["fiscal_year"] for r in rows if r.get("capex_to_da") is not None and r["capex_to_da"] < CAPEX_DA_LOW]
    if len(under) >= 2:
        out.append({"code": "capex_below_da", "severity": "info", "years": under,
                    "message": tl("Capital expenditure below depreciation for several years: the asset base may be shrinking.",
                                  "Investitionen über mehrere Jahre unter den Abschreibungen: die Vermögensbasis schrumpft "
                                  "möglicherweise.")})
    neg = [r["fiscal_year"] for r in rows if r.get("fcf") is not None and r["fcf"] < 0 and (r.get("net_income") or 0) > 0]
    if neg:
        out.append({"code": "negative_fcf_positive_profit", "severity": "info", "years": neg,
                    "message": tl("Free cash flow negative although the company reported a profit.",
                                  "Freier Cashflow negativ, obwohl das Unternehmen einen Gewinn ausgewiesen hat.")})
    return out
