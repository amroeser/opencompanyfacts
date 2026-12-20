"""Event -> driver of value. The only hand-over to the valuation: plain dictionaries, no import of calculation code at module level.

transmission(events, rules)   which driver an event may touch, direction, horizon, confidence; amounts only as quoted by the source
what_if(report_data)          value per share after a standard shock, one driver at a time; the base case is never changed
overlay(what_if, effects)     before/after of the drivers the user may switch on (option "events_overlay"); never on by itself"""
from __future__ import annotations

import re
from datetime import date

from app.qualitative import events as E

# type -> (driver, horizon). Direction only when the source's own words say so.
MAP = {"guidance": [("growth", "laufendes und nächstes Geschäftsjahr"), ("margin", "laufendes und nächstes Geschäftsjahr")], "deal": [("growth", "ab Abschluss"), ("investment", "bei Abschluss")],
       "restructuring": [("margin", "ein bis drei Jahre")], "legal": [("risk", "offen"), ("margin", "offen")], "approval": [("growth", "ein bis fünf Jahre")], "invest": [("investment", "ein bis drei Jahre")],
       "contract": [("growth", "über die Laufzeit des Auftrags")], "results": [], "leadership": [], "capital": [], "holding": [], "product": [("growth", "offen")], "auditor": [("risk", "offen")]}
DRIVERS = {"growth": "Wachstum", "margin": "Marge", "investment": "Investitionen", "tax": "Steuern", "risk": "Risiko (Kapitalkosten)"}
REG = {"revenue": "growth", "cost": "margin", "capex": "investment", "tax": "tax", "discount": "risk", "licence": "growth"}
# standard shock per driver: (field, change, text). A shock is a yardstick, not a forecast of the event.
SHOCKS = {"growth": ("g0", 0.01, "Umsatzwachstum im 1. Planjahr um 1 Prozentpunkt"), "margin": ("margin", 0.01, "Marge um 1 Prozentpunkt"),
          "investment": ("capex_pct", 0.005, "Investitionen um 0,5 % vom Umsatz"), "tax": ("tax", 0.01, "Steuerquote um 1 Prozentpunkt"), "risk": ("base_rate", 0.005, "Basiszins um 0,5 Punkte (als Maß für höheres Risiko)")}

# English for the English report, by key; the stored effects keep the German texts
DRIVERS_EN = {"growth": "Growth", "margin": "Margin", "investment": "Investment", "tax": "Taxes", "risk": "Risk (cost of capital)"}
SHOCKS_EN = {"growth": "Revenue growth in plan year 1 by 1 percentage point", "margin": "Margin by 1 percentage point", "investment": "Investment by 0.5% of revenue",
             "tax": "Tax rate by 1 percentage point", "risk": "Base rate by 0.5 points (as a measure of higher risk)"}
DIRECTION_EN = {"offen": "open", "nach oben": "up", "nach unten": "down", "höher": "higher"}
HORIZON_EN = {"laufendes und nächstes Geschäftsjahr": "current and next fiscal year", "ab Abschluss": "from closing", "bei Abschluss": "at closing", "ein bis drei Jahre": "one to three years",
              "offen": "open", "ein bis fünf Jahre": "one to five years", "über die Laufzeit des Auftrags": "over the term of the order"}
CONFIDENCE_EN = {"niedrig": "low", "mittel": "medium", "hoch": "high"}


def horizon_en(text: str) -> str:
    return "from " + text[3:] if text.startswith("ab ") and text not in HORIZON_EN else HORIZON_EN.get(text, text)


def _quoted(amounts: str, en: bool) -> str:
    """The amounts as the source writes them (31.7%, $3.3 billion): in quotes, so they are not read as the report's own figures."""
    o, c = ("“", "”") if en else ("„", "“")
    return "; ".join(f"{o}{a.strip()}{c}" for a in amounts.split(";") if a.strip())


def size_en(text: str) -> str:
    if text == "nicht quantifiziert":
        return "not quantified"
    m = re.fullmatch(r"in der Quelle genannt: (.*) \(nicht in Wert umgerechnet\)", text or "")
    return f"stated in the source: {_quoted(m.group(1), True)} (not converted into value)" if m else text


def size_de(text: str) -> str:
    m = re.fullmatch(r"in der Quelle genannt: (.*) \(nicht in Wert umgerechnet\)", text or "")
    return f"in der Quelle genannt: {_quoted(m.group(1), False)} (nicht in Wert umgerechnet)" if m else text


def transmission(top: list[dict], rules: list[dict]) -> list[dict]:
    out = []
    for e in top:
        up, down = bool(E.UP.search(e["title"])), bool(E.DOWN.search(e["title"]))
        amounts = [m.group(0).strip() for m in E.AMOUNT.finditer(e["title"])][:2] if e["type"] in ("guidance", "deal", "invest", "contract", "legal", "restructuring", "approval") else []
        for d, horizon in MAP.get(e["type"], []):
            sign = "offen"
            if e["type"] == "guidance" and up != down:
                sign = "nach oben" if up else "nach unten"
            elif e["type"] == "contract":
                sign = "nach oben"
            elif d == "investment" and e["type"] == "invest":
                sign = "höher"
            elif e["type"] in ("legal", "auditor") and d == "risk":
                sign = "höher"
            out.append({"ref": e["id"], "what": e["title"], "date": e["date"], "driver": d, "driver_name": DRIVERS[d], "direction": sign, "horizon": horizon, "source": e["source"], "url": e["url"],
                        "confidence": "mittel" if e["match"] == "sicher" and sign != "offen" and e["type"] == "guidance" else "niedrig",
                        "size": f"in der Quelle genannt: {'; '.join(amounts)} (nicht in Wert umgerechnet)" if amounts else "nicht quantifiziert"})
    for i, r in enumerate(rules, 1):
        for t in dict.fromkeys(REG[x] for x in r["drivers"]):
            it = r["items"][0]
            out.append({"ref": f"R{i}", "what": r["name"], "date": it["date"], "driver": t, "driver_name": DRIVERS[t], "direction": "offen", "horizon": f"ab {it['effective']}" if it["effective"] else "offen",
                        "source": it["source"], "url": it["url"], "confidence": "niedrig", "size": "nicht quantifiziert"})
    return out


def what_if(m: dict) -> list[dict] | None:
    """Value per share after the standard shock of each driver (both directions). Uses the report's own planning; changes nothing."""
    if m.get("type") != "full" or m.get("user_plan"):
        return None
    from app.report_pdf import planning as P
    try:
        h = P.Hist(list(m["years"]), {k: {int(y): x for y, x in v.items()} for k, v in m["v"].items()})
        p = P.Params(**{k: (date.fromisoformat(x) if k in ("fy_end", "valuation_date") and isinstance(x, str) else x) for k, x in m["params"].items()})
        it = m["scenarios"]["items"]["base"]
        d = {**m["drivers"], **{k: x for k, x in it["drivers"].items() if k in ("g0", "margin", "capex_pct")}}
        base = it["per_share"]
        check = P.value(P.plan(h, d), p)["per_share"]
        if abs(check / base - 1) > 0.002:
            return None         # the report was calculated another way: no shock is better than a wrong one
    except (TypeError, KeyError, ValueError, ZeroDivisionError):
        return None
    out = []
    for k, (f, x, text) in SHOCKS.items():
        got = {}
        for name, s in (("minus", -x), ("plus", x)):
            try:
                if f == "base_rate":
                    got[name] = P.value(P.plan(h, d), P.Params(**{**p.__dict__, f: p.base_rate + s}))["per_share"]
                elif d.get(f) is not None:
                    got[name] = P.value(P.plan(h, {**d, f: d[f] + s}), p)["per_share"]
            except ValueError:
                pass
        if len(got) == 2 and abs(got["plus"] - got["minus"]) > 0.0005 * abs(base):     # without any effect in this model: not shown
            out.append({"driver": k, "driver_name": DRIVERS[k], "shock": text, "field": f, "step": x, "before": base, "minus": got["minus"], "plus": got["plus"]})
    return out or None


def overlay(wi: list[dict] | None, effects: list[dict], on: date) -> list[dict]:
    """Before/after per driver that has an event with a stated direction, known by the valuation date. One standard shock, labelled."""
    out = []
    for w in wi or []:
        signs = {e["direction"] for e in effects if e["driver"] == w["driver"] and e["direction"] != "offen" and e["date"] <= on}
        if len(signs) != 1:
            continue        # no stated direction, or contradicting ones
        after = w["plus"] if signs & {"nach oben", "höher"} else w["minus"]
        out.append({"driver": w["driver"], "driver_name": w["driver_name"], "direction": signs.pop(), "before": w["before"], "after": after, "shock": w["shock"],
                    "refs": sorted({e["ref"] for e in effects if e["driver"] == w["driver"] and e["direction"] != "offen"})})
    return out
