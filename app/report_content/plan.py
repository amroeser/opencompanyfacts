"""Integrated plan: income statement, balance sheet and cash flow that fit together. Pure.

The income statement is the one the valuation uses (app.report_pdf.planning), line for line. The balance sheet and the cash flow
follow from it: fixed assets grow by investment minus depreciation, working capital follows revenue, debt and other items stay
unchanged unless the plan needs money: cash never falls below two percent of revenue (or the cash of the last balance sheet, when that
is less); what is missing then is borrowed and paid back from later surpluses. So the balance sheet has to balance; it is checked, not forced."""
from __future__ import annotations

import re

from app.report_content.metrics import peer_margin, val
from app.report_pdf.lang import L, T, is_en, num

DETAIL = 5
NOTE = ("Fortschreibung nach festen Regeln. Kein Plan des Unternehmens.", "Extrapolation by fixed rules. Not a plan of the company.")


def pc(x: float, n: int = 1) -> str:
    """Percent with n decimals: 12,3% (German; the space comes from spaced) or 12.3% (English)."""
    s = f"{x:.{n}%}"
    return s if is_en() else s.replace(".", ",")


def mio(x: float) -> str:
    """Whole millions with the unit: 1.234 Mio. or 1,234 m."""
    return num(x / 1e6, 0).replace("−", "-") + L(" Mio.", " m")


def spaced(o):
    """German percent: a space before the sign."""
    if isinstance(o, dict):
        return {k: spaced(v) for k, v in o.items()}
    if isinstance(o, list):
        return [spaced(v) for v in o]
    return re.sub(r"(?<=\d)%", " %", o) if isinstance(o, str) else o


def integrated(m: dict) -> dict:
    out = _integrated(m)
    return out if is_en() else spaced(out)


def _integrated(m: dict) -> dict:
    """{available, rows, checks, drivers, segments} or {available: False, why}."""
    if m["type"] == "financial":
        return equity_plan(m)
    if m["type"] != "full" or not m.get("scenarios"):
        return {"available": False, "why": L("Für eine Planung fehlen Angaben.", "Data for a plan are missing.") if m["type"] == "short" else L("Für diese Art von Unternehmen gibt es keine Umsatzplanung.", "There is no revenue plan for this type of company."), "missing": m.get("missing") or []}
    d, sc, base = m["drivers"], m["scenarios"]["items"]["base"], m["base"]
    x, rows = sc["drivers"], sc["rows"]
    own = m.get("plan_v") or {}
    rev0, eq0 = ((own.get(c) or {}).get(base, val(m, c, base)) for c in ("revenue", "equity_parent"))
    ta0 = val(m, "total_assets", base)
    cash0 = sum(abs(val(m, c, base) or 0.0) for c in ("cash", "other_current_financial_assets", "other_noncurrent_financial_assets"))      # securities are spent before debt is taken
    nwc0 = (d["nwc_pct"] * rev0) if d.get("nwc_pct") is not None else 0.0
    parts = [val(m, c, base) for c in ("ppe", "intangible_assets", "right_of_use_assets")]
    fixed0 = sum(p for p in parts if p is not None)
    floor = min(0.02, cash0 / rev0) if rev0 else 0.0
    debt = 0.0                      # borrowed for the plan
    capex_pct = x.get("capex_pct") if x.get("capex_pct") is not None else d.get("capex_pct")
    da_pct = d.get("da_pct")
    both = capex_pct is not None and da_pct is not None
    # what the stored balance sheet does not split: other assets less debt and other liabilities, kept unchanged
    other0 = eq0 - nwc0 - fixed0 - cash0
    nwc, fixed, cash, eq = nwc0, fixed0, cash0, eq0
    out, worst = [], 0.0
    for i, r in enumerate(rows):
        da = da_pct * r["revenue"] if both else None
        capex = capex_pct * r["revenue"] if both else None
        net_invest = capex - da if both else r["growth"] * fixed      # unknown split: fixed assets grow with revenue
        n_nwc = d["nwc_pct"] * r["revenue"] if d.get("nwc_pct") is not None else nwc
        d_nwc = n_nwc - nwc
        ocf = r["net_income"] + (da or 0.0) - d_nwc
        icf = -(capex if both else net_invest)
        owners = r["dividends"] + r["attributed"]
        fcf = -owners - r["minorities"]
        n_cash = cash + ocf + icf + fcf
        want = floor * r["revenue"]
        loan = want - n_cash if n_cash < want else -min(debt, n_cash - want)
        n_cash, debt = n_cash + loan, debt + loan
        nwc, fixed, cash, eq = n_nwc, fixed + net_invest, n_cash, r["equity"]
        diff = nwc + fixed + cash + other0 - debt - eq
        worst = max(worst, abs(diff))
        out.append({"year": r["year"], "phase": "Planung" if i < DETAIL else "Übergang", "growth": r["growth"], "revenue": r["revenue"], "ebit": r["ebit"], "finance": r["finance"], "ebt": r["ebt"], "tax": r["tax"],
                    "net_income": r["net_income"], "minorities": r["minorities"], "earnings": r["earnings"], "da": da, "d_nwc": d_nwc, "ocf": ocf, "capex": capex, "net_invest": net_invest, "icf": icf,
                    "dividends": r["dividends"], "attributed": r["attributed"], "fcf": fcf, "loan": loan, "debt": debt, "d_cash": ocf + icf + fcf + loan, "nwc": nwc, "fixed": fixed, "cash": cash, "other": other0 - debt, "equity": eq, "diff": diff})
    opening = {"year": base, "nwc": nwc0, "fixed": fixed0, "cash": cash0, "other": other0, "equity": eq0, "total_assets": ta0}
    g_text = L(f"startet mit {pc(x['g0'])}, " + ("der Teil über 15 % halbiert sich jedes Jahr, der Rest " if x["g0"] > 0.15 else "") + f"sinkt gleichmäßig auf {pc(d['g_end'])}",
               f"starts at {pc(x['g0'])}, " + ("the part above 15% halves every year, the rest " if x["g0"] > 0.15 else "") + f"falls evenly to {pc(d['g_end'])}")
    flat = d.get("margin0") is None or abs(d["margin0"] - x["margin"]) < 0.0005 or "margin" in (m["scenarios"].get("changed") or {}).get("base", {})
    m_text = L(f"{pc(x['margin'])} vom Umsatz, jedes Jahr gleich", f"{pc(x['margin'])} of revenue, the same every year") if flat else \
        L(f"startet bei {pc(d['margin0'])} (letzte Periode), geht in gleichen Schritten auf {pc(x['margin'])}", f"starts at {pc(d['margin0'])} (last period), moves in equal steps to {pc(x['margin'])}")
    of_rev = L("vom Umsatz", "of revenue")
    drv = [{"line": L("Umsatz", "Revenue"), "driver": L("Wachstum", "Growth"), "text": g_text, "key": "g0", "editable": True},
           {"line": "EBIT", "driver": L("Marge", "Margin"), "text": m_text, "key": "margin", "editable": True},
           {"line": L("Finanzergebnis", "Financial result"), "driver": L("Vorjahr", "Prior year"), "text": L("wächst mit dem Umsatz", "grows with revenue"), "key": None, "editable": False},
           {"line": L("Steuern", "Taxes"), "driver": L("Steuerquote", "Tax rate"), "text": (f"{pc(d['tax'])} " + L("vom Ergebnis vor Steuern", "of profit before tax")) if d.get("tax0") is None or abs(d["tax0"] - d["tax"]) < 0.0005 else
            L(f"startet bei {pc(d['tax0'])} (eigener Schnitt), geht in gleichen Schritten auf {pc(d['tax'])} (gesetzlich)", f"starts at {pc(d['tax0'])} (own average), moves in equal steps to {pc(d['tax'])} (statutory)"), "key": None, "editable": False},
           {"line": L("Investitionen", "Investment"), "driver": L("Anteil am Umsatz", "Share of revenue"), "text": f"{pc(capex_pct)} {of_rev}" if both else L("nicht getrennt bekannt; Anlagen wachsen mit dem Umsatz", "not known separately; fixed assets grow with revenue"),
            "key": "capex_pct", "editable": both},
           {"line": L("Abschreibungen", "Depreciation"), "driver": L("Anteil am Umsatz", "Share of revenue"), "text": f"{pc(da_pct)} {of_rev}" if both else L("nicht getrennt bekannt", "not known separately"), "key": None, "editable": False},
           {"line": L("Umlaufvermögen", "Working capital"), "driver": L("Anteil am Umsatz", "Share of revenue"), "text": f"{pc(d['nwc_pct'])} {of_rev}" if d.get("nwc_pct") is not None else L("nicht bekannt; bleibt gleich", "not known; stays the same"),
            "key": None, "editable": False},
           {"line": L("Dividende", "Dividend"), "driver": L("Ausschüttung", "Payout"), "text": f"{pc(d['payout'], 0)} " + L("vom Gewinn", "of profit") + ("" if "dividends" not in m["limits"] else L(" (Vereinbarung, nicht gespeichert)", " (agreement, not stored)")),
            "key": None, "editable": False},
           {"line": L("Schulden, übrige Posten", "Debt, other items"), "driver": L("unverändert", "unchanged"), "text": L("bleiben auf dem Stand der letzten Bilanz; fehlt Geld, leiht sich der Plan welches", "stay at the level of the last balance sheet; if cash is short, the plan borrows"),
            "key": None, "editable": False}]
    return {"available": True, "kind": "integrated", "note": L("Vom Nutzer vorgegebene Planung.", "Plan set by the user.") if m.get("user_plan") else T(NOTE), "changed": m["scenarios"].get("changed") or {}, "opening": opening, "rows": out, "drivers": drv,
            "checks": checks(m, out, opening, worst, both), "segments": segment_plan(m, out)}


def checks(m: dict, rows: list[dict], opening: dict, worst: float, both: bool) -> list[dict]:
    d, base = m["drivers"], m["base"]
    c = [{"key": "balance", "ok": worst <= 1e-6 * max(abs(opening["equity"]), 1.0), "text": L("Die Bilanz geht in jedem Planjahr auf.", "The balance sheet balances in every plan year.") if worst <= 1e-6 * max(abs(opening["equity"]), 1.0) else L("Die Bilanz geht nicht auf.", "The balance sheet does not balance.")}]
    neg = [r["year"] for r in rows if r["cash"] < 0]
    c.append({"key": "cash", "ok": not neg, "text": L("Die Zahlungsmittel bleiben in allen Jahren über null.", "Cash stays above zero in all years.") if not neg else
              L(f"Die Zahlungsmittel werden ab {neg[0]} negativ. Die Planung bräuchte neue Schulden oder weniger Ausschüttung.", f"Cash turns negative from {neg[0]}. The plan would need new debt or lower payouts.")})
    top = max((r["debt"] for r in rows), default=0.0)
    if top > 0:
        ebitda = min(r["ebit"] + (r["da"] or 0.0) for r in rows)
        ok = ebitda > 0 and top <= 2.0 * ebitda
        c.append({"key": "finance", "ok": ok, "text": L(f"Für das Wachstum leiht sich der Plan bis zu {mio(top)}", f"For growth, the plan borrows up to {mio(top)}.") +
              (L(" Das ist tragbar.", " That is bearable.") if ok else L(" Das ist mehr als das Doppelte eines schwachen Jahresergebnisses vor Abschreibungen.", " That is more than twice the result before depreciation of a weak year."))})
    hist = [val(m, "revenue", y) for y in m["years"]]
    if hist[0] and hist[-1] and len(hist) > 2:
        g = (hist[-1] / hist[0]) ** (1 / (len(hist) - 1)) - 1
        p = (rows[min(DETAIL, len(rows)) - 1]["revenue"] / hist[-1]) ** (1 / min(DETAIL, len(rows))) - 1
        c.append({"key": "growth", "ok": p <= g + 0.02, "text": L(f"Wachstum im Plan {pc(p)} im Jahr, in der Vergangenheit {pc(g)}.", f"Growth in the plan {pc(p)} a year, in the past {pc(g)}.")})
    pm = peer_margin(m)
    if pm:
        mm = m["scenarios"]["items"]["base"]["drivers"]["margin"]
        ok = pm["low"] <= mm <= pm["high"]
        c.append({"key": "margin_peers", "ok": ok, "text": L(f"Marge im Plan {pc(mm)}, mittlere Marge von {pm['n']} Vergleichsunternehmen {pc(pm['median'])}", f"Margin in the plan {pc(mm)}, median margin of {pm['n']} peers {pc(pm['median'])}") +
              (L(" (in deren Spanne).", " (within their range).") if ok else L(" (außerhalb deren Spanne).", " (outside their range)."))})
    if both:
        inv = sum(r["net_invest"] + r["d_nwc"] for r in rows[:DETAIL])
        grow = rows[min(DETAIL, len(rows)) - 1]["revenue"] - val(m, "revenue", base)
        ok = not (grow > 0 and inv < 0)
        c.append({"key": "capital", "ok": ok, "text": (L(f"Für {mio(grow)} mehr Umsatz bindet der Plan {mio(inv)} zusätzliches Vermögen.", f"For {mio(grow)} more revenue, the plan ties up {mio(inv)} of additional assets.") if ok else
                                                                L(f"Der Umsatz wächst um {mio(grow)}, das Vermögen schrumpft um {mio(-inv)} Die Investitionen liegen unter den Abschreibungen. Das geht nicht auf Dauer.",
                                                                  f"Revenue grows by {mio(grow)}, assets shrink by {mio(-inv)}. Investment is below depreciation. That cannot last."))})
        if d.get("capex_pct") and d.get("da_pct"):
            q = d["capex_pct"] / d["da_pct"]
            c.append({"key": "capex_da", "ok": q >= 0.8, "text": L(f"Investitionen sind das {q:.1f}-Fache der Abschreibungen.".replace(".", ",", 1), f"Investment is {q:.1f} times depreciation.")})
    else:
        c.append({"key": "capital", "ok": False, "text": L("Investitionen und Abschreibungen sind nicht vollständig gespeichert. Der Plan kann den Kapitalbedarf nur grob zeigen.", "Investment and depreciation are not fully stored. The plan can show the capital need only roughly.")})
    return c


def segment_plan(m: dict, rows: list[dict]) -> dict | None:
    """Only when revenue by segment is stored: each share of the last year is kept."""
    s = m.get("segments")
    if not s or s["year"] != m["base"] or m.get("basis") == "ttm":
        return None
    tot, rev = sum(v for _, v in s["items"]), val(m, "revenue", m["base"])
    if not rev or not 0.9 <= tot / rev <= 1.1:
        return None
    return {"label": s["label"], "note": L("Anteile des letzten Jahres bleiben gleich. Eine Planung je Segment mit eigener Marge ist nicht möglich: Dafür fehlen Zahlen.", "The shares of the last year stay the same. A plan per segment with its own margin is not possible: the figures are missing."), "filing_id": s["filing_id"], "page": s["page"],
            "items": [{"name": n, "share": v / tot, "values": {r["year"]: r["revenue"] * v / tot for r in rows[:DETAIL]}} for n, v in s["items"]]}


def equity_plan(m: dict) -> dict:
    """Banks, insurers, property, holdings: equity is the business; the plan follows equity and its return."""
    e = m.get("equity_value")
    if not e or e.get("missing"):
        return {"available": False, "why": L("Für eine Planung aus Eigenkapital und Rendite fehlen Angaben.", "Data for a plan from equity and returns are missing."), "missing": (e or {}).get("missing") or []}
    rows = []
    for r in e["rows"]:
        rows.append({"year": m["base"] + r["t"], "phase": "Planung" if r["t"] <= DETAIL else "Übergang", "roe": r["roe"], "equity_open": r["equity_open"], "earnings": r["earnings"], "retained": r["retained"], "to_owners": r["to_owners"],
                     "equity_close": r["equity_open"] + r["retained"], "diff": r["earnings"] - r["retained"] - r["to_owners"]})
    worst = max((abs(r["diff"]) for r in rows), default=0.0)
    links = all(abs(a["equity_close"] - b["equity_open"]) <= 1e-6 * abs(b["equity_open"]) for a, b in zip(rows, rows[1:]))
    ok = worst <= 1e-6 * abs(e["equity"]) and links
    return {"available": True, "kind": "equity", "note": T(NOTE), "opening": {"year": m["base"], "equity": e["equity"]}, "rows": rows, "segments": None, "changed": {},
            "drivers": [{"line": L("Eigenkapital", "Equity"), "driver": L("Wachstum", "Growth"), "text": f"{pc(e['growth'])} " + L("im Jahr", "a year"), "key": None, "editable": False},
                        {"line": L("Gewinn", "Profit"), "driver": L("Eigenkapitalrendite", "Return on equity"), "text": L(f"startet bei {pc(rows[0]['roe'])}", f"starts at {pc(rows[0]['roe'])}") if rows else "", "key": None, "editable": False},
                        {"line": L("Ausschüttung", "Payout"), "driver": L("Rest", "Remainder"), "text": L("Gewinn minus der Teil, der für das Wachstum im Haus bleibt", "profit minus the part kept in the company for growth"), "key": None, "editable": False}],
            "checks": [{"key": "balance", "ok": ok, "text": L("Eigenkapital, Gewinn und Ausschüttung passen in jedem Jahr zusammen.", "Equity, profit and payout fit together in every year.") if ok else
                        L("Eigenkapital, Gewinn und Ausschüttung passen nicht zusammen.", "Equity, profit and payout do not fit together.")},
                       {"key": "detail", "ok": False, "text": L("Eine Bilanz mit Krediten und Einlagen ist nicht geplant: Dafür fehlen Zahlen. Vorgaben der Aufsicht sind nicht geprüft.",
                                                                "A balance sheet with loans and deposits is not planned: the figures are missing. Regulatory requirements are not checked.")}]}
