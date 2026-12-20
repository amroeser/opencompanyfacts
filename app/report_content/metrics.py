"""Ratios from the reported figures. Pure. A ratio that lacks an input is missing, never estimated."""
from __future__ import annotations

from statistics import mean, median

from app.report_pdf.lang import T

LABEL = {"growth": ("Umsatzwachstum", "Revenue growth"), "gross_margin": ("Bruttomarge", "Gross margin"), "ebit_margin": ("EBIT-Marge", "EBIT margin"), "net_margin": ("Gewinnmarge", "Net margin"),
         "roe": ("Eigenkapitalrendite", "Return on equity"), "roic": ("Rendite auf das eingesetzte Kapital", "Return on capital employed"),
         "cash_conversion": ("Geldzufluss im Verhältnis zum Gewinn", "Cash inflow relative to profit"), "fcf_margin": ("Freier Mittelzufluss zum Umsatz", "Free cash flow to revenue"),
         "capex_da": ("Investitionen zu Abschreibungen", "Investment to depreciation"), "nwc_ratio": ("Gebundenes Umlaufvermögen zum Umsatz", "Working capital to revenue"),
         "net_debt_ebitda": ("Nettoschuld zu EBITDA", "Net debt to EBITDA"), "equity_ratio": ("Eigenkapitalquote", "Equity ratio"), "accruals": ("Gewinn ohne Geldzufluss zur Bilanzsumme", "Profit without cash inflow to total assets"),
         "payout": ("Ausschüttung zum Gewinn", "Payout to profit")}
FORMULA = {"growth": ("Umsatz zum Vorjahr", "revenue against the prior year"), "gross_margin": ("Bruttogewinn durch Umsatz", "gross profit divided by revenue"), "ebit_margin": ("EBIT durch Umsatz", "EBIT divided by revenue"),
           "net_margin": ("Gewinn der Aktionäre durch Umsatz", "profit to shareholders divided by revenue"), "roe": ("Gewinn der Aktionäre durch mittleres Eigenkapital", "profit to shareholders divided by average equity"),
           "roic": ("EBIT nach Steuern durch Eigenkapital plus Schulden minus Zahlungsmittel", "EBIT after tax divided by equity plus debt minus cash"),
           "cash_conversion": ("Mittelzufluss aus dem Geschäft durch Gewinn", "cash from operations divided by profit"), "fcf_margin": ("Mittelzufluss minus Investitionen, durch Umsatz", "cash from operations minus investment, divided by revenue"),
           "capex_da": ("Investitionen durch Abschreibungen", "investment divided by depreciation"),
           "nwc_ratio": ("Forderungen plus Vorräte minus Verbindlichkeiten aus Lieferungen, durch Umsatz", "receivables plus inventories minus trade payables, divided by revenue"),
           "net_debt_ebitda": ("Schulden minus Zahlungsmittel, durch EBIT plus Abschreibungen", "debt minus cash, divided by EBIT plus depreciation"),
           "equity_ratio": ("Eigenkapital durch Bilanzsumme", "equity divided by total assets"), "accruals": ("Gewinn minus Mittelzufluss, durch Bilanzsumme", "profit minus cash from operations, divided by total assets"),
           "payout": ("Dividende durch Gewinn", "dividend divided by profit")}
TIMES = {"cash_conversion", "capex_da", "net_debt_ebitda"}        # printed as a multiple, the rest in percent
GOOD_UP = {"growth", "gross_margin", "ebit_margin", "net_margin", "roe", "roic", "cash_conversion", "fcf_margin", "equity_ratio"}
NEEDS = {"growth": ["revenue"], "gross_margin": ["gross_profit", "revenue"], "ebit_margin": ["ebit", "revenue"], "net_margin": ["net_income_parent", "revenue"], "roe": ["net_income_parent", "equity_parent"],
         "roic": ["ebit", "income_tax", "profit_before_tax", "equity_parent", "total_debt", "cash"], "cash_conversion": ["operating_cash_flow", "net_income"], "fcf_margin": ["operating_cash_flow", "capex", "revenue"],
         "capex_da": ["capex", "d_and_a"], "nwc_ratio": ["trade_receivables", "inventories", "trade_payables", "revenue"], "net_debt_ebitda": ["total_debt", "cash", "ebit", "d_and_a"],
         "equity_ratio": ["equity_parent", "total_assets"], "accruals": ["net_income", "operating_cash_flow", "total_assets"], "payout": ["dividends_paid", "net_income_parent"]}
BANK = ["roe", "equity_ratio", "payout"]


def label(k: str) -> str:
    """Name of a ratio in the report language."""
    return T(LABEL[k])


def formula(k: str) -> str:
    return T(FORMULA[k])


def val(m: dict, code: str, y: int) -> float | None:
    d = m["v"].get(code) or {}
    return d.get(y, d.get(str(y)))


def ratios(m: dict) -> dict[str, dict[int, float]]:
    """{ratio: {year: value}}. Banks and insurers: only what makes sense for them."""
    v = lambda c, y: val(m, c, y)  # noqa: E731
    out: dict[str, dict[int, float]] = {k: {} for k in LABEL}
    skip_capex = "capex" in (m.get("limits") or [])

    def put(k: str, y: int, x: float | None) -> None:
        if x is not None and abs(x) < 1e4:
            out[k][y] = x

    def div(a: float | None, b: float | None) -> float | None:
        return a / b if a is not None and b else None

    for i, y in enumerate(m["years"]):
        prev = m["years"][i - 1] if i and m["years"][i - 1] == y - 1 else None
        rev, ebit, ni, nip, eq = (v(c, y) for c in ("revenue", "ebit", "net_income", "net_income_parent", "equity_parent"))
        ocf, capex, da, ta, cash, debt = (v(c, y) for c in ("operating_cash_flow", "capex", "d_and_a", "total_assets", "cash", "total_debt"))
        if m.get("basis") == "ttm" and y == m["base"]:      # against the four quarters a year before, not against a year that overlaps
            put("growth", y, (m.get("growth_now")))
        elif prev and rev is not None and v("revenue", prev):
            put("growth", y, rev / v("revenue", prev) - 1)
        put("gross_margin", y, div(v("gross_profit", y), rev))
        put("ebit_margin", y, div(ebit, rev))
        put("net_margin", y, div(nip, rev))
        if eq and eq > 0 and nip is not None:
            e0 = v("equity_parent", prev) if prev else None
            put("roe", y, nip / (mean([eq, e0]) if e0 and e0 > 0 else eq))
        tax, pbt = v("income_tax", y), v("profit_before_tax", y)
        if None not in (ebit, tax, pbt, eq, debt, cash) and pbt and pbt > 0 and eq + debt - cash > 0:
            put("roic", y, ebit * (1 - max(0.0, min(0.6, tax / pbt))) / (eq + debt - cash))
        if ni and ni > 0:
            put("cash_conversion", y, div(ocf, ni))
        if not skip_capex:
            if ocf is not None and capex is not None:
                put("fcf_margin", y, div(ocf - capex, rev))
            put("capex_da", y, div(capex, da))
        parts = [v(c, y) for c in ("trade_receivables", "inventories", "trade_payables")]
        if None not in parts:
            put("nwc_ratio", y, div(parts[0] + parts[1] - parts[2], rev))
        if None not in (debt, cash, ebit, da) and ebit + da > 0:
            put("net_debt_ebitda", y, (debt - cash) / (ebit + da))
        if eq is not None:
            put("equity_ratio", y, div(eq, ta))
        if ni is not None and ocf is not None:
            put("accruals", y, div(ni - ocf, ta))
        if nip and nip > 0:
            put("payout", y, div(v("dividends_paid", y), nip))
    if m["type"] == "financial":
        return {k: out[k] for k in BANK}
    return out


def missing(m: dict, r: dict) -> dict[str, list[str]]:
    """Ratio -> the figures that are not stored for the base year."""
    b = m["base"]
    if not b:
        return {}
    return {k: [c for c in NEEDS[k] if val(m, c, b) is None] for k, s in r.items() if b not in s}


def summary(s: dict[int, float], base: int) -> dict | None:
    """Last value, mean of up to five years before, change over three years, direction."""
    if base not in s:
        return None
    before = [s[y] for y in sorted(s) if base - 5 <= y < base]
    avg = mean(before) if len(before) >= 2 else None
    d3 = s[base] - s[base - 3] if base - 3 in s else None
    last3 = [s.get(base - 2), s.get(base - 1), s.get(base)]
    trend = None
    if None not in last3:
        trend = "steigt" if last3[0] < last3[1] < last3[2] else "fällt" if last3[0] > last3[1] > last3[2] else "schwankt"
    return {"last": s[base], "avg": avg, "years": len(before), "change3": d3, "trend": trend}


def peer_margin(m: dict) -> dict | None:
    xs = [p["margin"] for p in (m.get("peers") or {}).get("rows") or [] if p.get("margin") is not None]
    return {"median": median(xs), "n": len(xs), "low": min(xs), "high": max(xs)} if len(xs) >= 4 else None
