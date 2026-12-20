"""Net-debt bridge, sum-of-the-parts and football field, pure functions.

Net debt (DVFA Leitfaden 5 and 6.1.3): every item is listed with its value, source, reference date and whether it
is included, so the reader sees exactly which assets and liabilities were deducted (gross vs net, book values).
"""
from __future__ import annotations

from app.i18n import pick, tl

# code, label (English, German), sign (+ adds to net debt, - reduces it), included by default, group
NET_DEBT_ITEMS = [
    ("financial_debt", ("Financial debt (borrowings)", "Finanzverbindlichkeiten"), +1, True, "debt"),
    ("lease_liabilities", ("Lease liabilities (IFRS 16)", "Leasingverbindlichkeiten (IFRS 16)"), +1, True, "debt"),
    ("pension_liabilities", ("Pension provisions (unfunded)", "Pensionsrückstellungen (nicht gedeckt)"), +1, True, "debt-like"),
    ("cash", ("Cash and cash equivalents", "Zahlungsmittel und Zahlungsmitteläquivalente"), -1, True, "cash"),
    ("other_financial_assets", ("Other current financial assets", "Sonstige kurzfristige finanzielle Vermögenswerte"), -1, False, "cash-like"),
]
# deducted from EV separately (not net debt): minorities; added: non-operating assets
EQUITY_BRIDGE_ITEMS = [
    ("minorities", ("Non-controlling interests (book value)", "Nicht beherrschende Anteile (Buchwert)"), +1, True),
    ("associates", ("Equity-accounted investments (non-operating asset)", "At-Equity-Beteiligungen (nicht betriebsnotwendiges Vermögen)"), -1, True),
]


def net_debt_bridge(values: dict, include: dict | None = None, as_of: str | None = None,
                    sources: dict | None = None) -> dict:
    """values: code -> amount (positive numbers as reported). include: code -> bool overrides."""
    include = include or {}
    items, nd, known = [], 0.0, False
    for code, label, sign, default, group in NET_DEBT_ITEMS:
        v = values.get(code)
        inc = include.get(code, default) and v is not None
        if inc:
            nd += sign * v
            known = known or code == "financial_debt"
        items.append({"code": code, "label": pick(label), "value": v, "sign": "+" if sign > 0 else "-", "included": bool(inc),
                      "group": group, "source": (sources or {}).get(code)})
    eq_items, eq_adj = [], 0.0
    for code, label, sign, default in EQUITY_BRIDGE_ITEMS:
        v = values.get(code)
        inc = include.get(code, default) and v is not None
        if inc:
            eq_adj += sign * v
        eq_items.append({"code": code, "label": pick(label), "value": v, "sign": "-" if sign > 0 else "+",
                         "included": bool(inc), "source": (sources or {}).get(code)})
    return {"as_of": as_of, "basis": tl("book values from the latest annual report (gross items, netted)",
                                        "Buchwerte aus dem letzten Geschäftsbericht (Bruttoposten, saldiert)"),
            "net_debt": nd if known else None, "items": items,
            "equity_bridge": eq_items, "equity_adjustment": eq_adj,
            "note": None if known else tl("No financial debt reported: net debt unknown, equity values not computed.",
                                          "Keine Finanzverbindlichkeiten berichtet: Nettofinanzverschuldung unbekannt, "
                                          "Eigenkapitalwerte nicht berechnet.")}


def equity_from_ev(ev: float | None, bridge: dict) -> float | None:
    if ev is None or bridge["net_debt"] is None:
        return None
    return ev - bridge["net_debt"] - bridge["equity_adjustment"]


def sum_of_parts(segments: list[dict], net_debt: float | None, equity_adjustment: float = 0.0,
                 holding_discount: float = 0.0, shares: float | None = None) -> dict:
    """segments: [{name, metric, value_of_metric, multiple}] or [{name, enterprise_value}] (DVFA Leitfaden 1:
    publish each part's method and parameters). Holding discount applies to the gross EV."""
    rows, total = [], 0.0
    for s in segments:
        ev = s.get("enterprise_value")
        if ev is None and s.get("multiple") is not None and s.get("value_of_metric") is not None:
            ev = s["multiple"] * s["value_of_metric"]
        rows.append({**s, "enterprise_value": ev})
        total += ev or 0.0
    disc = total * holding_discount
    ev_net = total - disc
    eq = None if net_debt is None else ev_net - net_debt - equity_adjustment
    return {"segments": rows, "gross_ev": total, "holding_discount": disc, "enterprise_value": ev_net,
            "equity_value": eq, "per_share": eq / shares if eq is not None and shares else None}


def football_field(ranges: list[dict], chosen: dict | None = None) -> dict:
    """ranges: [{method, low, high, mid, basis}] in one unit (per share or equity value). DVFA Grundsätze 3.3: values from
    several methods are shown side by side and the chosen value or range is marked with its rationale."""
    clean = [r for r in ranges if r.get("low") is not None and r.get("high") is not None]
    for r in clean:
        if r["low"] > r["high"]:
            r["low"], r["high"] = r["high"], r["low"]
    lo = min((r["low"] for r in clean), default=None)
    hi = max((r["high"] for r in clean), default=None)
    out = {"ranges": clean, "overall_low": lo, "overall_high": hi, "chosen": None, "methods_count": len(clean)}
    if chosen and chosen.get("low") is not None:
        out["chosen"] = {"low": chosen["low"], "high": chosen.get("high", chosen["low"]),
                         "rationale": chosen.get("rationale") or "", "rationale_missing": not chosen.get("rationale")}
    out["dvfa_two_methods"] = len({r["method"].split(":")[0] for r in clean}) >= 2
    return out
