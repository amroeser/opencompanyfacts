"""Plain findings as the frozen deck of 3 December 2026 printed them."""
from __future__ import annotations

from statistics import mean

from app.report_pdf.charts import de, pct


def signals(doc) -> tuple[list[str], list[str]]:
    """Plain findings from the figures: what speaks for, what needs a look. Every line is a comparison of reported numbers."""
    m, b = doc.m, doc.m["base"]
    plus, minus = [], []
    ys = m["years"]
    r = [doc.v("revenue", y) for y in ys]
    ups = sum(1 for a, c in zip(r, r[1:]) if a and c and c > a)
    (plus if ups >= 0.7 * (len(r) - 1) else minus).append(f"Der Umsatz stieg in {ups} von {len(r) - 1} Jahren.")
    op = "ebit" if doc.v("ebit", b) is not None else "profit_before_tax"
    ms = [(y, doc.v(op, y) / doc.v("revenue", y)) for y in ys if doc.v(op, y) is not None and doc.v("revenue", y)]
    if len(ms) >= 3:
        avg = mean(x for _, x in ms[:-1])
        (plus if ms[-1][1] >= avg else minus).append(f"Die Marge lag {ms[-1][0]} bei {pct(ms[-1][1])}, der Schnitt der Jahre davor bei {pct(avg)}.")
    ni, ocf = doc.v("net_income_parent", b), doc.v("operating_cash_flow", b)
    if ni and ocf is not None and ni > 0:
        (plus if ocf >= ni else minus).append(f"Der Mittelzufluss aus dem Geschäft betrug das {de(ocf / ni, 1)}-Fache des Gewinns.")
    eq, ta = doc.v("equity_parent", b), doc.v("total_assets", b)
    if eq is not None and ta and m["type"] != "financial":
        (plus if eq / ta >= 0.3 else minus).append(f"Die Eigenkapitalquote beträgt {pct(eq / ta, 0)}.")
    dv = [doc.v("dividends_paid", y) for y in ys]
    if all(x is not None for x in dv[-4:]) and len(dv) >= 4:
        (plus if dv[-1] >= dv[-4] else minus).append(f"Die Dividendenzahlung {'stieg' if dv[-1] > dv[-4] else 'sank' if dv[-1] < dv[-4] else 'blieb gleich'} in drei Jahren von {doc.money(dv[-4])} auf {doc.money(dv[-1])}.")
    if m.get("segments"):
        tot = sum(v for _, v in m["segments"]["items"])
        n, top = max(m["segments"]["items"], key=lambda x: x[1])
        (minus if top / tot > 0.5 else plus).append(f"Der größte Teilbereich trägt {pct(top / tot, 0)} zum aufgeführten Umsatz bei.")
    g = m.get("gap")
    if g and abs(g["deviation"]) >= 0.2:
        (plus if g["deviation"] > 0 else minus).append(f"Der Basiswert der Rechnung liegt {pct(abs(g['deviation']), 0)} {'über' if g['deviation'] > 0 else 'unter'} dem Kurs.")
    if m.get("beta") and m["beta"].get("usable"):
        (plus if m["beta"]["beta"] <= 1 else minus).append(f"Der Kurs schwankte {'weniger' if m['beta']['beta'] < 1 else 'stärker'} als der Markt (Beta {de(m['beta']['beta'], 2)}).")
    return plus, minus

