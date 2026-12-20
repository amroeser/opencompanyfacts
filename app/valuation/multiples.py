"""Trading multiples valuation (DVFA Leitfaden sections 2-5), pure functions.

Per peer: equity value (market cap) = price x shares; EV = market cap + net debt + minorities.
Multiples: EV/Sales, EV/EBITDA, EV/EBIT, P/E, P/B, P/OCF. Non-positive denominators give "n/m" (not meaningful).
Earnings-type multiples above `cap` (default 50x, as in common sector monitors) are treated as outliers.
Central measure: median | mean | trimmed mean (drops the top and bottom `trim` share) | mean without IQR outliers.
Every excluded peer is named with its reason (DVFA 2: extreme values may be hidden, but must be identified).
Implied value for the target: EV multiples x target metric - net debt - minorities = equity; equity multiples x metric.
"""
from __future__ import annotations

from datetime import date
from statistics import mean, median

from app.i18n import tl

EV_MULTIPLES = {"ev_sales": "revenue", "ev_ebitda": "ebitda", "ev_ebit": "ebit"}
EQUITY_MULTIPLES = {"pe": "net_income", "pb": "book_equity", "pocf": "operating_cash_flow"}
LABELS = {"ev_sales": "EV / Sales", "ev_ebitda": "EV / EBITDA", "ev_ebit": "EV / EBIT", "pe": "P / E", "pb": "P / B",
          "pocf": "P / OCF"}
LABELS_DE = {"ev_sales": "EV / Umsatz", "ev_ebitda": "EV / EBITDA", "ev_ebit": "EV / EBIT", "pe": "KGV", "pb": "KBV", "pocf": "KCV"}
CAPPED = {"ev_ebitda", "ev_ebit", "pe", "pocf"}
# the target's metrics, named for notes
METRIC_DE = {"revenue": "Umsatz", "ebitda": "EBITDA", "ebit": "EBIT", "net_income": "Jahresüberschuss", "book_equity": "Buchwert des Eigenkapitals",
             "operating_cash_flow": "operativer Cashflow"}


def labels() -> dict[str, str]:
    """LABELS in the request's language (the keys stay)."""
    return {k: tl(v, LABELS_DE[k]) for k, v in LABELS.items()}


def _metric(code: str) -> str:
    return tl(code, METRIC_DE.get(code, code))


def forecast_years(valuation_date: date, last_reported_fy: int, fy_end_month: int = 12) -> list[int]:
    """DVFA Leitfaden 3: valuation in Q1/Q2 -> current and next fiscal year; Q3/Q4 -> next and the year after.

    "Current fiscal year" is the fiscal year that contains the valuation date (fiscal years named by their end year).
    """
    fy_current = valuation_date.year if valuation_date.month <= fy_end_month else valuation_date.year + 1
    # quarter of the fiscal year in which the valuation date falls
    months_into_fy = (valuation_date.month - fy_end_month - 1) % 12
    q = months_into_fy // 3 + 1
    first = fy_current if q <= 2 else fy_current + 1
    years = [first, first + 1]
    return [y for y in years if y > last_reported_fy] or [last_reported_fy + 1, last_reported_fy + 2]


def peer_values(p: dict) -> dict:
    """p: {market_cap, net_debt, minorities, revenue, ebitda, ebit, net_income, book_equity, operating_cash_flow}."""
    mc = p.get("market_cap")
    if mc is None or mc <= 0:
        return {k: None for k in LABELS}
    ev = mc + (p.get("net_debt") or 0.0) + (p.get("minorities") or 0.0)
    out = {}
    for k, metric in EV_MULTIPLES.items():
        d = p.get(metric)
        out[k] = ev / d if d and d > 0 else None
    for k, metric in EQUITY_MULTIPLES.items():
        d = p.get(metric)
        out[k] = mc / d if d and d > 0 else None
    for k in ("pe", "pb", "ev_ebitda"):      # the company's own page shows these (app.current); the same number here
        if p.get(k) is not None and p.get("basis"):
            out[k] = p[k]
    out["_ev"] = ev
    return out


def _quantile(xs: list[float], q: float) -> float:
    s = sorted(xs)
    if len(s) == 1:
        return s[0]
    pos = (len(s) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def aggregate(values: dict[str, float | None], method: str = "median", trim: float = 0.1, cap: float | None = 50.0,
              multiple: str = "") -> dict:
    """values: peer name -> multiple. Returns central value, quartiles and the list of excluded peers with reasons."""
    excluded, used = [], {}
    for name, v in values.items():
        if v is None:
            excluded.append({"peer": name, "reason": tl("n/m (non-positive or missing denominator, or no price)",
                                                        "n. a. (Nenner nicht positiv oder fehlend, oder kein Kurs)")})
        elif cap is not None and multiple in CAPPED and v > cap:
            excluded.append({"peer": name, "reason": tl(f"above {cap:.0f}x cap", f"über der Obergrenze von {cap:.0f}x"), "value": v})
        else:
            used[name] = v
    xs = list(used.values())
    if not xs:
        return {"method": method, "value": None, "n": 0, "excluded": excluded, "low": None, "high": None}
    if method == "iqr" and len(xs) >= 4:
        q1, q3 = _quantile(xs, 0.25), _quantile(xs, 0.75)
        lo, hi = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
        for name, v in list(used.items()):
            if not lo <= v <= hi:
                excluded.append({"peer": name, "reason": tl(f"outlier (outside {lo:.1f}x-{hi:.1f}x, 1.5 x IQR)",
                                                            f"Ausreißer (außerhalb {lo:.1f}x-{hi:.1f}x, 1,5 x IQR)".replace(".", ",")),
                                 "value": v})
                del used[name]
        xs = list(used.values())
    if method == "median":
        central = median(xs)
    elif method == "trimmed" and len(xs) >= 3:
        s = sorted(xs)
        k = int(len(s) * trim)
        kept = s[k:len(s) - k] if len(s) - 2 * k > 0 else s
        central = mean(kept)
    else:
        central = mean(xs)
    return {"method": method, "value": central, "n": len(xs), "low": _quantile(xs, 0.25), "high": _quantile(xs, 0.75),
            "min": min(xs), "max": max(xs), "excluded": excluded}


def implied(multiple: str, value: float | None, target: dict, shares: float | None) -> dict:
    """Equity value (and per share) implied by applying `value` to the target's metric."""
    if value is None:
        return {"equity_value": None, "per_share": None, "note": tl("no central multiple", "kein zentraler Multiplikator")}
    if multiple in EV_MULTIPLES:
        metric = target.get(EV_MULTIPLES[multiple])
        if metric is None or metric <= 0:
            return {"equity_value": None, "per_share": None,
                    "note": tl(f"target {EV_MULTIPLES[multiple]} not positive", f"{_metric(EV_MULTIPLES[multiple])} des Zielunternehmens nicht positiv")}
        if target.get("net_debt") is None:
            return {"enterprise_value": value * metric, "equity_value": None, "per_share": None,
                    "note": tl("net debt unknown", "Nettofinanzverschuldung unbekannt")}
        ev = value * metric
        eq = ev - target["net_debt"] - (target.get("minorities") or 0.0)
        return {"enterprise_value": ev, "equity_value": eq, "per_share": eq / shares if shares else None}
    metric = target.get(EQUITY_MULTIPLES[multiple])
    if metric is None or metric <= 0:
        return {"equity_value": None, "per_share": None,
                "note": tl(f"target {EQUITY_MULTIPLES[multiple]} not positive", f"{_metric(EQUITY_MULTIPLES[multiple])} des Zielunternehmens nicht positiv")}
    eq = value * metric
    return {"equity_value": eq, "per_share": eq / shares if shares else None}


def closest_comparable(target: dict, peers: list[dict]) -> dict | None:
    """Peer with the smallest distance on log revenue, EBIT margin and revenue growth (+ bonus for the same OICS code)."""
    import math
    best, best_d = None, None
    for p in peers:
        if not p.get("revenue") or not target.get("revenue") or p["revenue"] <= 0 or target["revenue"] <= 0:
            continue
        d = abs(math.log(p["revenue"] / target["revenue"]))
        if p.get("ebit_margin") is not None and target.get("ebit_margin") is not None:
            d += abs(p["ebit_margin"] - target["ebit_margin"]) * 10
        if p.get("growth") is not None and target.get("growth") is not None:
            d += abs(p["growth"] - target["growth"]) * 5
        if p.get("oics_code") and p.get("oics_code") == target.get("oics_code"):
            d -= 0.5
        if best_d is None or d < best_d:
            best, best_d = p, d
    return {"peer": best["name"], "company_id": best.get("company_id"), "distance": best_d} if best else None


def comparability_note(target: dict, p: dict) -> str:
    """Short, factual comparability statement (DVFA 2 asks for one per peer)."""
    parts = []
    if p.get("oics_code") and target.get("oics_code"):
        if p["oics_code"] == target["oics_code"]:
            parts.append(tl("same OICS industry", "gleiche OICS-Branche"))
        elif p["oics_code"].split(".")[:2] == target["oics_code"].split(".")[:2]:
            parts.append(tl("same OICS industry group", "gleiche OICS-Branchengruppe"))
        elif p["oics_code"][:2] == target["oics_code"][:2]:
            parts.append(tl("same OICS sector", "gleicher OICS-Sektor"))
    if p.get("revenue") and target.get("revenue"):
        r = p["revenue"] / target["revenue"]
        parts.append(tl(f"revenue {r:.1f}x the target", f"Umsatz das {r:.1f}-Fache des Zielunternehmens".replace(".", ",")))
    if p.get("ebit_margin") is not None and target.get("ebit_margin") is not None:
        d = (p["ebit_margin"] - target["ebit_margin"]) * 100
        parts.append(tl(f"EBIT margin {d:+.1f} pp", f"EBIT-Marge {d:+.1f} Pp.".replace(".", ",", 1)))
    if p.get("country_code") and target.get("country_code") and p["country_code"] != target["country_code"]:
        parts.append(tl(f"listed outside the target's country ({p['country_code']})",
                        f"außerhalb des Landes des Zielunternehmens notiert ({p['country_code']})"))
    return "; ".join(parts) or tl("limited comparability data", "wenige Daten zur Vergleichbarkeit")
