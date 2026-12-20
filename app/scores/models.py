"""Score models (pure functions). Inputs: {fiscal_year: {line_item_code: value}} in full currency units.

Sign convention of our standardised data: costs, capex, dividends and buybacks are positive amounts.
Every function returns a dict with value, zone, n_inputs and a `details` trace; missing inputs give
None for that component (never a guess).
"""
from __future__ import annotations

import math
import statistics

V = dict[str, float]


def _g(v: V | None, code: str) -> float | None:
    if not v:
        return None
    x = v.get(code)
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else x


def _div(a: float | None, b: float | None) -> float | None:
    if a is None or b in (None, 0):
        return None
    return a / b


def _gross_margin(v: V) -> float | None:
    gp = _g(v, "gross_profit")
    rev = _g(v, "revenue")
    if gp is None and rev is not None and _g(v, "cost_of_sales") is not None:
        gp = rev - abs(_g(v, "cost_of_sales"))
    return _div(gp, rev)


def _lt_debt(v: V) -> float | None:
    x = _g(v, "noncurrent_borrowings")
    return x if x is not None else _g(v, "total_debt")


def _liabilities(v: V) -> float | None:
    x = _g(v, "total_liabilities")
    if x is None:
        x = _g(v, "liabilities_derived")
    if x is None and _g(v, "total_assets") is not None and _g(v, "total_equity") is not None:
        x = v["total_assets"] - v["total_equity"]
    return x


# ───────────────────────── Piotroski F-Score (2000) ─────────────────────────

def piotroski(cur: V, prev: V | None, prev2: V | None = None) -> dict:
    """9 binary signals. ROA uses beginning-of-year total assets (prior year end) where available."""
    ta_begin = _g(prev, "total_assets") or _g(cur, "total_assets")
    ta_begin_prev = _g(prev2, "total_assets") or _g(prev, "total_assets")
    ni, cfo = _g(cur, "net_income"), _g(cur, "operating_cash_flow")
    roa = _div(ni, ta_begin)
    roa_prev = _div(_g(prev, "net_income"), ta_begin_prev)
    lev = _div(_lt_debt(cur), _g(cur, "total_assets"))
    lev_prev = _div(_lt_debt(prev), _g(prev, "total_assets"))
    cr = _div(_g(cur, "total_current_assets"), _g(cur, "total_current_liabilities"))
    cr_prev = _div(_g(prev, "total_current_assets"), _g(prev, "total_current_liabilities"))
    sh = _g(cur, "shares_weighted_basic") or _g(cur, "shares_outstanding")
    sh_prev = _g(prev, "shares_weighted_basic") or _g(prev, "shares_outstanding")
    gm, gm_prev = _gross_margin(cur), _gross_margin(prev) if prev else None
    at = _div(_g(cur, "revenue"), ta_begin)
    at_prev = _div(_g(prev, "revenue"), ta_begin_prev)

    def sig(name, label, ok, inputs):
        return {"code": name, "label": label, "pass": None if ok is None else bool(ok), "inputs": inputs}

    signals = [
        sig("roa_positive", "Return on assets > 0", None if roa is None else roa > 0, {"roa": roa}),
        sig("cfo_positive", "Operating cash flow > 0", None if cfo is None else cfo > 0, {"operating_cash_flow": cfo}),
        sig("roa_improving", "ROA higher than last year", None if roa is None or roa_prev is None else roa > roa_prev, {"roa": roa, "roa_prev": roa_prev}),
        sig("accruals", "Cash flow from operations > net income (scaled by assets)",
            None if cfo is None or ni is None or not ta_begin else cfo / ta_begin > ni / ta_begin, {"cfo_to_assets": _div(cfo, ta_begin), "roa": roa}),
        sig("leverage_falling", "Long-term debt / assets lower than last year",
            None if lev is None or lev_prev is None else lev < lev_prev or (lev == 0 and lev_prev == 0), {"leverage": lev, "leverage_prev": lev_prev}),
        sig("liquidity_improving", "Current ratio higher than last year", None if cr is None or cr_prev is None else cr > cr_prev, {"current_ratio": cr, "current_ratio_prev": cr_prev}),
        sig("no_dilution", "No increase in shares", None if sh is None or sh_prev is None else sh <= sh_prev * 1.001, {"shares": sh, "shares_prev": sh_prev}),
        sig("margin_improving", "Gross margin higher than last year", None if gm is None or gm_prev is None else gm > gm_prev, {"gross_margin": gm, "gross_margin_prev": gm_prev}),
        sig("turnover_improving", "Asset turnover higher than last year", None if at is None or at_prev is None else at > at_prev, {"asset_turnover": at, "asset_turnover_prev": at_prev}),
    ]
    known = [s for s in signals if s["pass"] is not None]
    score = sum(1 for s in known if s["pass"])
    n = len(known)
    value = float(score) if n >= 7 else None  # need at least 7 of 9 signals for a meaningful score
    zone = None if value is None else ("strong" if score >= 7 else "weak" if score <= 3 else "average")
    return {"value": value, "zone": zone, "n_inputs": n, "model": "piotroski_2000",
            "details": {"signals": signals, "points": score, "computed_signals": n, "note": None if value is not None else "fewer than 7 of 9 signals computable"}}


# ───────────────────────── Altman Z-Score ─────────────────────────

def altman(cur: V, manufacturing: bool) -> dict:
    """No market prices in this instance, so the book-value variants are used:
    Z' (private manufacturing, 1983) = 0.717 X1 + 0.847 X2 + 3.107 X3 + 0.420 X4 + 0.998 X5
        zones: > 2.9 safe, 1.23-2.9 grey, < 1.23 distress
    Z'' (non-manufacturing / emerging, 1995) = 6.56 X1 + 3.26 X2 + 6.72 X3 + 1.05 X4
        zones: > 2.6 safe, 1.1-2.6 grey, < 1.1 distress
    X1 working capital / TA, X2 retained earnings / TA, X3 EBIT / TA, X4 book equity / total liabilities, X5 sales / TA."""
    ta = _g(cur, "total_assets")
    wc = _g(cur, "working_capital")
    if wc is None and _g(cur, "total_current_assets") is not None and _g(cur, "total_current_liabilities") is not None:
        wc = cur["total_current_assets"] - cur["total_current_liabilities"]
    ebit = _g(cur, "ebit") if _g(cur, "ebit") is not None else _g(cur, "operating_income")
    x = {"x1_working_capital_to_assets": _div(wc, ta), "x2_retained_earnings_to_assets": _div(_g(cur, "retained_earnings"), ta),
         "x3_ebit_to_assets": _div(ebit, ta), "x4_book_equity_to_liabilities": _div(_g(cur, "total_equity"), _liabilities(cur)),
         "x5_sales_to_assets": _div(_g(cur, "revenue"), ta)}
    if manufacturing:
        need = ["x1_working_capital_to_assets", "x2_retained_earnings_to_assets", "x3_ebit_to_assets", "x4_book_equity_to_liabilities", "x5_sales_to_assets"]
        w = [0.717, 0.847, 3.107, 0.420, 0.998]
        model, lo, hi = "altman_z_prime_manufacturing", 1.23, 2.9
    else:
        need = ["x1_working_capital_to_assets", "x2_retained_earnings_to_assets", "x3_ebit_to_assets", "x4_book_equity_to_liabilities"]
        w = [6.56, 3.26, 6.72, 1.05]
        model, lo, hi = "altman_z_double_prime_non_manufacturing", 1.1, 2.6
    missing = [k for k in need if x[k] is None]
    if missing:
        return {"value": None, "zone": None, "n_inputs": len(need) - len(missing), "model": model,
                "details": {"variables": x, "weights": dict(zip(need, w)), "missing": missing}}
    z = sum(wi * x[k] for wi, k in zip(w, need))
    zone = "safe" if z > hi else "distress" if z < lo else "grey"
    return {"value": round(z, 4), "zone": zone, "n_inputs": len(need), "model": model,
            "details": {"variables": x, "weights": dict(zip(need, w)), "thresholds": {"distress_below": lo, "safe_above": hi},
                        "note": "book-value variant (no market prices available)"}}


# ───────────────────────── Beneish M-Score (1999, 8 variables) ─────────────────────────

def beneish(cur: V, prev: V | None) -> dict:
    """M = -4.84 + 0.920 DSRI + 0.528 GMI + 0.404 AQI + 0.892 SGI + 0.115 DEPI - 0.172 SGAI + 4.679 TATA - 0.327 LVGI.
    M > -1.78 suggests possible earnings manipulation (screening signal, not proof)."""
    if not prev:
        return {"value": None, "zone": None, "n_inputs": 0, "model": "beneish_8", "details": {"missing": ["prior year"]}}

    def aq(v):
        ta, ca, ppe = _g(v, "total_assets"), _g(v, "total_current_assets"), _g(v, "ppe")
        return None if None in (ta, ca, ppe) or not ta else 1 - (ca + ppe) / ta

    def dep_rate(v):
        d, ppe = _g(v, "depreciation_amortisation"), _g(v, "ppe")
        return None if d is None or ppe is None or (d + ppe) == 0 else d / (d + ppe)

    rec, rec_p = _g(cur, "trade_receivables"), _g(prev, "trade_receivables")
    rev, rev_p = _g(cur, "revenue"), _g(prev, "revenue")
    dsri = _div(_div(rec, rev), _div(rec_p, rev_p))
    gmi = _div(_gross_margin(prev), _gross_margin(cur))
    aqi = _div(aq(cur), aq(prev))
    sgi = _div(rev, rev_p)
    depi = _div(dep_rate(prev), dep_rate(cur))
    sgai = _div(_div(_g(cur, "selling_general_admin"), rev), _div(_g(prev, "selling_general_admin"), rev_p))
    ni, cfo, ta = _g(cur, "net_income"), _g(cur, "operating_cash_flow"), _g(cur, "total_assets")
    tata = None if None in (ni, cfo, ta) or not ta else (ni - cfo) / ta
    lvgi = _div(_div(_liabilities(cur), ta), _div(_liabilities(prev), _g(prev, "total_assets")))
    var = {"dsri": dsri, "gmi": gmi, "aqi": aqi, "sgi": sgi, "depi": depi, "sgai": sgai, "tata": tata, "lvgi": lvgi}
    missing = [k for k, v in var.items() if v is None]
    if missing:
        return {"value": None, "zone": None, "n_inputs": 8 - len(missing), "model": "beneish_8", "details": {"variables": var, "missing": missing}}
    m = (-4.84 + 0.920 * dsri + 0.528 * gmi + 0.404 * aqi + 0.892 * sgi + 0.115 * depi - 0.172 * sgai + 4.679 * tata - 0.327 * lvgi)
    return {"value": round(m, 4), "zone": "possible manipulator" if m > -1.78 else "unlikely manipulator", "n_inputs": 8,
            "model": "beneish_8", "details": {"variables": var, "threshold": -1.78, "note": "screening signal only, not proof"}}


# ───────────────────────── Open Company Facts quality score (0-100) ─────────────────────────

def _clamp(x: float | None, lo: float = 0.0, hi: float = 1.0) -> float | None:
    return None if x is None else max(lo, min(hi, x))


def _mean(xs: list[float | None]) -> float | None:
    v = [x for x in xs if x is not None]
    return sum(v) / len(v) if v else None


def quality(by_year: dict[int, V], year: int) -> dict:
    """Four pillars, 25 points each (formula in docs/methods/scores.md):
    profitability   = mean(clamp(ROE / 20%), clamp(operating margin / 20%))
    stability       = mean(clamp(1 - stdev(operating margin, up to 5y) / 10pp), share of years with positive net income)
    balance sheet   = mean(clamp(equity ratio / 50%), clamp(1 - net debt / EBITDA / 4))   (net cash = 1)
    cash conversion = mean(clamp(operating cash flow / net income), clamp(FCF margin / 15%))
    A pillar with no computable component is left out and the score is rescaled to 100 (flagged)."""
    cur, prev = by_year.get(year, {}), by_year.get(year - 1)
    eq_avg = _mean([_g(cur, "total_equity"), _g(prev, "total_equity")]) if prev else _g(cur, "total_equity")
    roe = _div(_g(cur, "net_income"), eq_avg)
    opm = _div(_g(cur, "operating_income") if _g(cur, "operating_income") is not None else _g(cur, "ebit"), _g(cur, "revenue"))
    hist = [y for y in sorted(by_year) if year - 4 <= y <= year]
    margins = [_div(_g(by_year[y], "operating_income") if _g(by_year[y], "operating_income") is not None else _g(by_year[y], "ebit"), _g(by_year[y], "revenue")) for y in hist]
    margins = [m for m in margins if m is not None]
    ni_years = [_g(by_year[y], "net_income") for y in hist if _g(by_year[y], "net_income") is not None]
    ebitda = _g(cur, "ebitda")
    nd = _g(cur, "net_debt")
    if nd is None and _g(cur, "total_debt") is not None and _g(cur, "cash") is not None:
        nd = cur["total_debt"] - cur["cash"]
    nd_ebitda = None
    if nd is not None:
        nd_ebitda = 0.0 if nd <= 0 else (_div(nd, ebitda) if ebitda and ebitda > 0 else 99.0)
    capex = _g(cur, "capex_total") if _g(cur, "capex_total") is not None else _g(cur, "capex")
    fcf = _g(cur, "free_cash_flow")
    if fcf is None and _g(cur, "operating_cash_flow") is not None and capex is not None:
        fcf = cur["operating_cash_flow"] - capex
    ni = _g(cur, "net_income")
    comp = {
        "profitability": {"roe": _clamp(_div(roe, 0.20)), "operating_margin": _clamp(_div(opm, 0.20))},
        "stability": {"margin_stability": _clamp(1 - statistics.pstdev(margins) / 0.10) if len(margins) >= 3 else None,
                      "positive_earnings_share": (sum(1 for x in ni_years if x > 0) / len(ni_years)) if len(ni_years) >= 3 else None},
        "balance_sheet": {"equity_ratio": _clamp(_div(_g(cur, "total_equity"), _g(cur, "total_assets")) / 0.5 if _div(_g(cur, "total_equity"), _g(cur, "total_assets")) is not None else None),
                          "net_debt_to_ebitda": _clamp(1 - nd_ebitda / 4) if nd_ebitda is not None else None},
        "cash_conversion": {"cfo_to_net_income": _clamp(_div(_g(cur, "operating_cash_flow"), ni)) if ni and ni > 0 else None,
                            "fcf_margin": _clamp(_div(_div(fcf, _g(cur, "revenue")), 0.15))},
    }
    raw = {"roe": roe, "operating_margin": opm, "margin_stdev": statistics.pstdev(margins) if len(margins) >= 3 else None,
           "years_used": hist, "equity_ratio": _div(_g(cur, "total_equity"), _g(cur, "total_assets")), "net_debt_to_ebitda": nd_ebitda,
           "cfo_to_net_income": _div(_g(cur, "operating_cash_flow"), ni), "fcf_margin": _div(fcf, _g(cur, "revenue"))}
    pillars = {k: _mean(list(v.values())) for k, v in comp.items()}
    avail = {k: v for k, v in pillars.items() if v is not None}
    if len(avail) < 2:
        return {"value": None, "zone": None, "n_inputs": len(avail), "model": "opencompanyfacts_quality_v1",
                "details": {"pillars": pillars, "components": comp, "raw": raw, "note": "fewer than 2 pillars computable"}}
    score = 100 * sum(avail.values()) / len(avail)
    zone = "high" if score >= 70 else "low" if score < 40 else "medium"
    return {"value": round(score, 1), "zone": zone, "n_inputs": len(avail), "model": "opencompanyfacts_quality_v1",
            "details": {"pillars": {k: (round(v * 25, 2) if v is not None else None) for k, v in pillars.items()},
                        "components": comp, "raw": raw, "rescaled": len(avail) < 4}}


# ───────────────────────── classification ─────────────────────────

FIN_WORDS = ("bank", "insurance", "insurer", "reinsurance", "financial services", "asset management", "investment", "capital market", "credit")
MANUF_WORDS = ("manufactur", "automotive", "automobile", "chemical", "semiconductor", "pharmaceutical", "steel", "machinery", "machine",
               "aerospace", "electronics", "electrical engineering", "industrial", "materials", "paper", "cement", "food processing",
               "beverage", "tobacco", "textile", "metal", "mining equipment", "medical device", "construction equipment", "packaging")


def classify(industry_label: str | None, scheme: str | None, code: str | None, line_items: set[str]) -> tuple[bool, bool]:
    """(is_financial, is_manufacturing). Financials: SIC 6000-6799, industry words, or bank/insurer line items."""
    label = (industry_label or "").lower()
    is_fin = False
    is_man = False
    if scheme == "sic" and code and code.isdigit():
        sic = int(code)
        is_fin = 6000 <= sic <= 6799 and not 6500 <= sic <= 6599  # real estate keeps Altman
        is_man = 2000 <= sic <= 3999
    else:
        is_fin = any(w in label for w in FIN_WORDS) and "real estate" not in label
        is_man = any(w in label for w in MANUF_WORDS)
    if {"insurance_revenue", "net_interest_income", "loans_to_customers"} & line_items:
        is_fin = True
    return is_fin, is_man


# ───────────────────────── texts in the request's language ─────────────────────────
# The scores are stored with English texts (app.scores.run); an API response shows them in the request's language.
SIGNAL_DE = {
    "roa_positive": "Gesamtkapitalrendite > 0",
    "cfo_positive": "Operativer Cashflow > 0",
    "roa_improving": "Gesamtkapitalrendite höher als im Vorjahr",
    "accruals": "Operativer Cashflow > Jahresüberschuss (jeweils je Bilanzsumme)",
    "leverage_falling": "Langfristige Finanzverbindlichkeiten / Bilanzsumme niedriger als im Vorjahr",
    "liquidity_improving": "Liquidität 3. Grades höher als im Vorjahr",
    "no_dilution": "Keine Zunahme der Aktienanzahl",
    "margin_improving": "Bruttomarge höher als im Vorjahr",
    "turnover_improving": "Kapitalumschlag höher als im Vorjahr",
}
NOTE_DE = {
    "fewer than 7 of 9 signals computable": "weniger als 7 von 9 Signalen berechenbar",
    "book-value variant (no market prices available)": "Buchwert-Variante (keine Marktpreise verfügbar)",
    "screening signal only, not proof": "nur ein Prüfsignal, kein Beweis",
    "fewer than 2 pillars computable": "weniger als 2 Säulen berechenbar",
    "prior year": "Vorjahr",
}
ZONE_DE = {
    "strong": "stark", "average": "durchschnittlich", "weak": "schwach",
    "safe": "sicher", "grey": "Graubereich", "distress": "gefährdet",
    "possible manipulator": "mögliche Bilanzmanipulation", "unlikely manipulator": "Bilanzmanipulation unwahrscheinlich",
    "high": "hoch", "medium": "mittel", "low": "niedrig",
}


def zone_label(zone: str | None) -> str | None:
    """The zone (a key clients compare against) as text in the request's language."""
    from app.i18n import pick
    return None if zone is None else pick((zone, ZONE_DE.get(zone, zone)))


def localize(details: dict | None) -> dict | None:
    """A stored score trace with its signal labels and notes in the request's language (codes and numbers unchanged)."""
    from app.i18n import lang
    if not details or lang() != "de":
        return details
    out = dict(details)
    if isinstance(out.get("signals"), list):
        out["signals"] = [{**s, "label": SIGNAL_DE.get(s.get("code"), s.get("label"))} if isinstance(s, dict) else s for s in out["signals"]]
    if isinstance(out.get("note"), str):
        out["note"] = NOTE_DE.get(out["note"], out["note"])
    if isinstance(out.get("missing"), list):
        out["missing"] = [NOTE_DE.get(m, m) if isinstance(m, str) else m for m in out["missing"]]
    return out
