"""Check a guidance statement against the figures the company reported later.

Only statements that reported figures can settle are checked: group scope, full fiscal year, a metric with a reported
line item, and a reported basis (organic, comparable or constant-currency growth and adjusted measures cannot be
recomputed from reported statements). Every result states the rule it used, so a reader can redo the check.

Outcomes: within (met), above, below, pending (year not reported yet), not_checkable (with the reason).
For metrics where more is better (revenue, profit, margins, EPS, free cash flow, dividend) above reads as "beat" and
below as "missed"; for costs (capex, tax rate, operating expenses) only above/below is reported.
"""
from __future__ import annotations

from app.i18n import lang, tl

HIGHER_IS_BETTER = {"revenue", "revenue_growth", "ebit", "ebitda", "ebit_margin", "ebitda_margin", "eps", "net_income",
                    "free_cash_flow", "dividend_per_share", "gross_margin"}
MONEY_TOL = 0.005      # 0.5 % of the stated value for ranges (rounding of the stated figures)
POINT_TOL_REL = 0.05   # "around EUR 47.4 billion": within 5 %
PCT_TOL = 0.05         # percentage points for stated ranges
POINT_TOL_PP = 0.5     # "about 6 %": within half a percentage point
STABLE_BAND = 0.03     # "on the prior-year level": change within ±3 %
DIRECTION_MIN = 0.01   # "increase": more than +1 %
BASIS_DE = {"organic": "Organisches", "comparable": "Vergleichbares", "constant_currency": "Währungsbereinigtes"}


def _value(conn, company_id, code: str, year: int) -> tuple[float, str | None] | None:
    codes = [code] + (["eps_basic"] if code == "eps_diluted" else []) + (["operating_income"] if code == "ebit" else [])
    for c in codes:
        r = conn.execute(
            """select value, currency from financial_values
               where company_id = %s and line_item_code = %s and fiscal_year = %s and fiscal_period = 'FY'
                 and known_to is null and value is not null
               order by confidence desc nulls last, period_end desc limit 1""", (company_id, c, year)).fetchone()
        if r:
            return float(r["value"]), r["currency"]
    return None


def actual(conn, s: dict) -> tuple[float | None, str | None, str | None]:
    """(actual value in the statement's unit, currency, why not) for the statement's metric and year."""
    cid, fy, m = s["company_id"], s["fiscal_year"], s["metric"]
    if m in ("ebit_margin", "ebitda_margin"):
        num = _value(conn, cid, "ebit" if m == "ebit_margin" else "ebitda", fy)
        rev = _value(conn, cid, "revenue", fy)
        if not num or not rev or not rev[0]:
            return None, None, "pending"
        return num[0] / rev[0] * 100, None, None
    if m == "gross_margin":
        gp, rev = _value(conn, cid, "gross_profit", fy), _value(conn, cid, "revenue", fy)
        if not gp or not rev or not rev[0]:
            return None, None, "pending"
        return gp[0] / rev[0] * 100, None, None
    if m == "revenue_growth":
        cur, prev = _value(conn, cid, "revenue", fy), _value(conn, cid, "revenue", fy - 1)
        if not cur:
            return None, None, "pending"
        if not prev or not prev[0]:
            return None, None, tl("prior-year revenue missing", "Vorjahresumsatz fehlt")
        return (cur[0] / prev[0] - 1) * 100, None, None
    v = _value(conn, cid, s["line_item_code"], fy)
    if not v:
        return None, None, "pending"
    return v[0], v[1], None


def _fmt(v: float | None, pct: bool) -> str:
    """A figure for the rule text, in the request's language (German: decimal comma, Mrd./Mio.)."""
    if v is None:
        return ""
    de = lang() == "de"
    num = (lambda x: f"{x:.4g}".replace(".", ",")) if de else (lambda x: f"{x:.4g}")
    if pct:
        return num(v)
    a = abs(v)
    if a >= 1e9:
        return f"{num(v / 1e9)} {'Mrd.' if de else 'bn'}"
    if a >= 1e6:
        return f"{num(v / 1e6)} {'Mio.' if de else 'm'}"
    return num(v)


def check(conn, s: dict) -> dict:
    if s["fiscal_period"] != "FY" or s["fiscal_year"] is None:
        return {"status": "not_checkable", "reason": tl("not a full fiscal year", "kein volles Geschäftsjahr")}
    if s["scope"] != "group":
        return {"status": "not_checkable", "reason": tl("segment figures are not reported as standardised values", "Segmentzahlen liegen nicht als standardisierte Werte vor")}
    if not s["line_item_code"]:
        return {"status": "not_checkable", "reason": tl("no reported line item for this measure (adjusted or non-GAAP)", "keine berichtete Abschlussposition für diese Größe (bereinigt oder Non-GAAP)")}
    if (s.get("metrics_in_sentence") or 1) > 1 and s["kind"] != "range":
        return {"status": "not_checkable", "reason": tl("several measures in one sentence; only an explicit range is checked", "mehrere Größen in einem Satz; geprüft wird nur eine ausdrückliche Spanne")}
    if s["confidence"] is not None and float(s["confidence"]) < 0.8:
        return {"status": "not_checkable", "reason": tl("extraction confidence below 0.8", "Extraktionssicherheit unter 0,8")}
    if s["basis"] in ("organic", "comparable", "constant_currency"):
        return {"status": "not_checkable", "reason": tl(f"{s['basis'].replace('_', ' ')} growth cannot be recomputed from reported figures",
                                                   f"{BASIS_DE.get(s['basis'], s['basis'])} Wachstum lässt sich aus berichteten Zahlen nicht nachrechnen")}
    a, cur, why = actual(conn, s)
    if a is None:
        return {"status": "pending" if why == "pending" else "not_checkable", "reason": why if why != "pending" else
                tl(f"fiscal {s['fiscal_year']} has not been reported yet", f"Geschäftsjahr {s['fiscal_year']} ist noch nicht berichtet")}
    if s["currency"] and cur and s["currency"] != cur:
        return {"status": "not_checkable", "reason": tl(f"guidance in {s['currency']}, reported figures in {cur}", f"Prognose in {s['currency']}, berichtete Zahlen in {cur}")}
    lo = float(s["low"]) if s["low"] is not None else None
    hi = float(s["high"]) if s["high"] is not None else None
    pct = s["unit"] in ("%", "pp")
    if s["kind"] == "direction":
        prev, _, _ = actual(conn, {**s, "fiscal_year": s["fiscal_year"] - 1})
        if prev is None or prev == 0:
            return {"status": "not_checkable", "reason": tl("prior-year figure missing", "Vorjahreswert fehlt")}
        chg = (a - prev) / abs(prev)
        d = s["direction"]
        ok = (d == "up" and chg > DIRECTION_MIN) or (d == "down" and chg < -DIRECTION_MIN) or (d == "stable" and abs(chg) <= STABLE_BAND)
        if ok:
            status = "within"
        else:
            status = "above" if (d in ("down", "stable") and chg > 0) or (d == "up" and chg > 0) else "below"
        rule = tl(f"direction '{d}': change {chg * 100:+.1f} % vs prior year (up > +{DIRECTION_MIN * 100:.0f} %, "
                  f"stable within ±{STABLE_BAND * 100:.0f} %, down < -{DIRECTION_MIN * 100:.0f} %)",
                  f"Richtung '{d}': Veränderung {chg * 100:+.1f} % gegenüber Vorjahr (steigend > +{DIRECTION_MIN * 100:.0f} %, ".replace(".", ",")
                  + f"stabil innerhalb ±{STABLE_BAND * 100:.0f} %, fallend < -{DIRECTION_MIN * 100:.0f} %)")
        return _result(s, status, a, rule)
    if s["kind"] == "point":
        tol = POINT_TOL_PP if pct else abs(lo) * POINT_TOL_REL
        lo2, hi2 = lo - tol, lo + tol
        rule = tl("point", "Punktwert") + f" {_fmt(lo, pct)}{' %' if pct else ''} ± {_fmt(tol, pct)}{tl(' pp', ' Pp.') if pct else ''}"
    else:
        tol = PCT_TOL if pct else max(abs(lo or 0), abs(hi or 0)) * MONEY_TOL
        lo2 = lo - tol if lo is not None else None
        hi2 = hi + tol if hi is not None else None
        rule = (tl("range", "Spanne") + f" {_fmt(lo, pct)}–{_fmt(hi, pct)}{' %' if pct else ''} ("
                + tl("rounding tolerance", "Rundungstoleranz") + f" {_fmt(tol, pct)})")
    status = "within"
    if lo2 is not None and a < lo2:
        status = "below"
    elif hi2 is not None and a > hi2:
        status = "above"
    return _result(s, status, a, rule)


def _result(s: dict, status: str, a: float, rule: str) -> dict:
    better = s["metric"] in HIGHER_IS_BETTER
    label = {"within": "met", "above": "beat" if better else "above", "below": "missed" if better else "below"}[status]
    return {"status": status, "label": label, "actual": a, "rule": rule}
