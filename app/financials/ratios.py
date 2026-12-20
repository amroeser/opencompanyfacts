"""Financial ratios computed from standardised annual values (current, point-in-time aware via the caller).

Every ratio carries its formula and inputs; a missing input gives value None plus a null_reason, never a guess.
Balance-sheet averages use (current + prior year) / 2 when the prior year exists, else the year-end value
(flagged in null_reason as 'year_end_balance').
"""
from collections.abc import Callable

V = dict[str, float]  # code -> value for one fiscal year


def _avg(cur: V, prev: V | None, code: str) -> tuple[float | None, bool]:
    a = cur.get(code)
    if a is None:
        return None, False
    if prev and prev.get(code) is not None:
        return (a + prev[code]) / 2, True
    return a, False


def _div(a: float | None, b: float | None) -> float | None:
    if a is None or b in (None, 0):
        return None
    return a / b


def _growth(cur: V, prev: V | None, code: str) -> float | None:
    """(current - prior) / |prior|: stays meaningful when the prior value is negative."""
    if not prev or prev.get(code) in (None, 0) or cur.get(code) is None:
        return None
    return (cur[code] - prev[code]) / abs(prev[code])


def _days(cur: V, prev: V | None, balance: str, flow: str) -> tuple[float | None, bool]:
    avg, used = _avg(cur, prev, balance)
    f = cur.get(flow)
    r = _div(avg, abs(f) if f else None)
    return (r * 365 if r is not None else None), used


def _capex(v: V) -> float | None:
    if v.get("capex") is None:
        return None
    return v["capex"] + (v.get("capex_intangibles") or 0)


# code, label, unit, formula text, inputs, fn(cur, prev) -> (value, used_average)
RatioFn = Callable[[V, V | None], tuple[float | None, bool]]
RATIOS: list[tuple[str, str, str, str, list[str], RatioFn]] = [
    ("gross_margin", "Gross margin", "percent", "gross_profit / revenue", ["gross_profit", "revenue"],
     lambda c, p: (_div(c.get("gross_profit"), c.get("revenue")), False)),
    ("operating_margin", "Operating margin", "percent", "operating_income / revenue", ["operating_income", "revenue"],
     lambda c, p: (_div(c.get("operating_income"), c.get("revenue")), False)),
    ("ebitda_margin", "EBITDA margin", "percent", "ebitda / revenue", ["ebitda", "revenue"],
     lambda c, p: (_div(c.get("ebitda"), c.get("revenue")), False)),
    ("pretax_margin", "Pre-tax margin", "percent", "profit_before_tax / revenue", ["profit_before_tax", "revenue"],
     lambda c, p: (_div(c.get("profit_before_tax"), c.get("revenue")), False)),
    ("net_margin", "Net margin", "percent", "net_income / revenue", ["net_income", "revenue"],
     lambda c, p: (_div(c.get("net_income"), c.get("revenue")), False)),
    ("effective_tax_rate", "Effective tax rate", "percent", "income_tax / profit_before_tax", ["income_tax", "profit_before_tax"],
     lambda c, p: (_div(c.get("income_tax"), c.get("profit_before_tax")), False)),
    ("rnd_intensity", "R&D intensity", "percent", "research_development / revenue", ["research_development", "revenue"],
     lambda c, p: (_div(c.get("research_development"), c.get("revenue")), False)),
    ("sga_ratio", "SG&A ratio", "percent", "selling_general_admin / revenue", ["selling_general_admin", "revenue"],
     lambda c, p: (_div(c.get("selling_general_admin"), c.get("revenue")), False)),
    ("roe", "Return on equity", "percent", "net_income_parent / average equity_parent", ["net_income_parent", "equity_parent"],
     lambda c, p: (lambda a: (_div(c.get("net_income_parent", c.get("net_income")), a[0]), a[1]))(_avg(c, p, "equity_parent") if c.get("equity_parent") is not None else _avg(c, p, "total_equity"))),
    ("roa", "Return on assets", "percent", "net_income / average total_assets", ["net_income", "total_assets"],
     lambda c, p: (lambda a: (_div(c.get("net_income"), a[0]), a[1]))(_avg(c, p, "total_assets"))),
    ("roce", "Return on capital employed (approx.)", "percent", "operating_income / (total_assets - total_current_liabilities)",
     ["operating_income", "total_assets", "total_current_liabilities"],
     lambda c, p: (_div(c.get("operating_income"), (c["total_assets"] - c["total_current_liabilities"]) if c.get("total_assets") is not None and c.get("total_current_liabilities") is not None else None), False)),
    ("asset_turnover", "Asset turnover", "times", "revenue / average total_assets", ["revenue", "total_assets"],
     lambda c, p: (lambda a: (_div(c.get("revenue"), a[0]), a[1]))(_avg(c, p, "total_assets"))),
    ("equity_ratio", "Equity ratio", "percent", "total_equity / total_assets", ["total_equity", "total_assets"],
     lambda c, p: (_div(c.get("total_equity"), c.get("total_assets")), False)),
    ("debt_to_equity", "Debt to equity", "times", "total_debt / total_equity", ["total_debt", "total_equity"],
     lambda c, p: (_div(c.get("total_debt"), c.get("total_equity")), False)),
    ("net_debt_to_ebitda", "Net debt / EBITDA", "times", "net_debt / ebitda", ["net_debt", "ebitda"],
     lambda c, p: (_div(c.get("net_debt"), c.get("ebitda")), False)),
    ("gearing", "Gearing", "percent", "net_debt / total_equity", ["net_debt", "total_equity"],
     lambda c, p: (_div(c.get("net_debt"), c.get("total_equity")), False)),
    ("current_ratio", "Current ratio", "times", "total_current_assets / total_current_liabilities", ["total_current_assets", "total_current_liabilities"],
     lambda c, p: (_div(c.get("total_current_assets"), c.get("total_current_liabilities")), False)),
    ("quick_ratio", "Quick ratio", "times", "(total_current_assets - inventories) / total_current_liabilities",
     ["total_current_assets", "inventories", "total_current_liabilities"],
     lambda c, p: (_div((c["total_current_assets"] - (c.get("inventories") or 0)) if c.get("total_current_assets") is not None else None, c.get("total_current_liabilities")), False)),
    ("cash_ratio", "Cash ratio", "times", "cash / total_current_liabilities", ["cash", "total_current_liabilities"],
     lambda c, p: (_div(c.get("cash"), c.get("total_current_liabilities")), False)),
    ("interest_coverage", "Interest coverage", "times", "operating_income / finance_costs", ["operating_income", "finance_costs"],
     lambda c, p: (_div(c.get("operating_income"), abs(c["finance_costs"]) if c.get("finance_costs") else None), False)),
    ("cash_conversion", "Cash conversion", "times", "operating_cash_flow / net_income", ["operating_cash_flow", "net_income"],
     lambda c, p: (_div(c.get("operating_cash_flow"), c.get("net_income")), False)),
    ("fcf_margin", "Free cash flow margin", "percent", "free_cash_flow / revenue", ["free_cash_flow", "revenue"],
     lambda c, p: (_div(c.get("free_cash_flow"), c.get("revenue")), False)),
    ("capex_to_revenue", "Capex / revenue", "percent", "(capex + capex_intangibles) / revenue", ["capex", "capex_intangibles", "revenue"],
     lambda c, p: (_div(_capex(c), c.get("revenue")), False)),
    ("capex_to_ocf", "Capex / operating cash flow", "percent", "(capex + capex_intangibles) / operating_cash_flow", ["capex", "capex_intangibles", "operating_cash_flow"],
     lambda c, p: (_div(_capex(c), c.get("operating_cash_flow")), False)),
    ("inventory_turnover", "Inventory turnover", "times", "cost_of_sales / average inventories", ["cost_of_sales", "inventories"],
     lambda c, p: (lambda a: (_div(abs(c["cost_of_sales"]) if c.get("cost_of_sales") is not None else None, a[0]), a[1]))(_avg(c, p, "inventories"))),
    ("receivable_days", "Receivable days", "days", "average trade_receivables / revenue * 365", ["trade_receivables", "revenue"],
     lambda c, p: _days(c, p, "trade_receivables", "revenue")),
    ("payable_days", "Payable days", "days", "average trade_payables / cost_of_sales * 365", ["trade_payables", "cost_of_sales"],
     lambda c, p: _days(c, p, "trade_payables", "cost_of_sales")),
    ("payout_ratio", "Dividend payout ratio", "percent", "dividends_paid / net_income_parent", ["dividends_paid", "net_income_parent"],
     lambda c, p: (_div(abs(c["dividends_paid"]) if c.get("dividends_paid") is not None else None, c.get("net_income_parent", c.get("net_income"))), False)),
    ("shareholder_return_to_fcf", "Dividends + buybacks / free cash flow", "percent", "(dividends_paid + share_buyback) / free_cash_flow",
     ["dividends_paid", "share_buyback", "free_cash_flow"],
     lambda c, p: (_div((abs(c.get("dividends_paid") or 0) + abs(c.get("share_buyback") or 0)) or None, c.get("free_cash_flow")), False)),
    ("revenue_growth", "Revenue growth", "percent", "revenue / revenue[prior year] - 1", ["revenue"],
     lambda c, p: (_growth(c, p, "revenue"), False)),
    ("operating_income_growth", "Operating profit growth", "percent", "operating_income / prior - 1", ["operating_income"],
     lambda c, p: (_growth(c, p, "operating_income"), False)),
    ("net_income_growth", "Net income growth", "percent", "net_income / prior - 1", ["net_income"],
     lambda c, p: (_growth(c, p, "net_income"), False)),
    ("eps_growth", "EPS growth (basic)", "percent", "eps_basic / prior - 1", ["eps_basic"],
     lambda c, p: (_growth(c, p, "eps_basic"), False)),
    ("book_value_per_share", "Book value per share", "currency_per_share", "equity_parent / shares_outstanding", ["equity_parent", "shares_outstanding"],
     lambda c, p: (_div(c.get("equity_parent"), c.get("shares_outstanding")), False)),
]


def compute(by_year: dict[int, V]) -> list[dict]:
    years = sorted(by_year, reverse=True)
    out = []
    for code, label, unit, formula, inputs, fn in RATIOS:
        values = {}
        for y in years:
            cur, prev = by_year[y], by_year.get(y - 1)
            try:
                v, used_avg = fn(cur, prev)
            except (TypeError, ZeroDivisionError, KeyError):
                v, used_avg = None, False
            missing = [i for i in inputs if cur.get(i) is None]
            entry = {"value": v, "inputs": {i: cur.get(i) for i in inputs}}
            if v is None:
                entry["null_reason"] = "missing_input: " + ", ".join(missing) if missing else ("no_prior_year" if "growth" in code else "zero_denominator")
            elif "average" in formula and not used_avg:
                entry["null_reason"] = "year_end_balance"
            values[str(y)] = entry
        out.append({"code": code, "label": label, "unit": unit, "formula": formula, "values": values})
    return out

# German names of the ratios (resolved per request by label(); compute() stays in English)
LABEL_DE: dict[str, str] = {
    "gross_margin": "Bruttomarge",
    "operating_margin": "Operative Marge",
    "ebitda_margin": "EBITDA-Marge",
    "pretax_margin": "Vorsteuermarge",
    "net_margin": "Nettomarge",
    "effective_tax_rate": "Effektive Steuerquote",
    "rnd_intensity": "F&E-Quote",
    "sga_ratio": "Vertriebs- und Verwaltungskostenquote",
    "roe": "Eigenkapitalrendite",
    "roa": "Gesamtkapitalrendite",
    "roce": "Rendite auf das eingesetzte Kapital (ROCE, Näherung)",
    "asset_turnover": "Kapitalumschlag",
    "equity_ratio": "Eigenkapitalquote",
    "debt_to_equity": "Verschuldungsgrad",
    "net_debt_to_ebitda": "Nettofinanzverschuldung / EBITDA",
    "gearing": "Gearing (Nettoverschuldung / Eigenkapital)",
    "current_ratio": "Liquidität 3. Grades",
    "quick_ratio": "Liquidität 2. Grades",
    "cash_ratio": "Liquidität 1. Grades",
    "interest_coverage": "Zinsdeckungsgrad",
    "cash_conversion": "Cash Conversion (operativer Cashflow / Jahresüberschuss)",
    "fcf_margin": "Free-Cashflow-Marge",
    "capex_to_revenue": "Investitionen / Umsatzerlöse",
    "capex_to_ocf": "Investitionen / operativer Cashflow",
    "inventory_turnover": "Lagerumschlag",
    "receivable_days": "Forderungslaufzeit (Tage)",
    "payable_days": "Verbindlichkeitenlaufzeit (Tage)",
    "payout_ratio": "Ausschüttungsquote",
    "shareholder_return_to_fcf": "Dividenden + Aktienrückkäufe / Freier Cashflow",
    "revenue_growth": "Umsatzwachstum",
    "operating_income_growth": "Wachstum des Betriebsergebnisses",
    "net_income_growth": "Wachstum des Jahresüberschusses",
    "eps_growth": "Wachstum des Ergebnisses je Aktie (unverwässert)",
    "book_value_per_share": "Buchwert je Aktie",
}
assert set(LABEL_DE) == {r[0] for r in RATIOS}


def label(code: str, name: str) -> str:
    """A ratio's name in the request's language (app.i18n)."""
    from app.i18n import pick
    return pick((name, LABEL_DE.get(code, name)))
