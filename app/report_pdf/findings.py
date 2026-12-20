"""Strengths and risks by rule. Every finding compares a figure with something (own history, peers, a named threshold) and says why it
matters for the value. Inside the neutral band nothing is claimed. Ordered by importance: weight of the topic times size of the gap."""
from __future__ import annotations

from statistics import mean, median

from app.report_pdf.charts import de, pct
from app.report_pdf.lang import L, million

NEUTRAL = 0.05      # closer than five percent of the benchmark: no finding


def _v(m: dict, c: str, y) -> float | None:
    d = m["v"].get(c) or {}
    return d.get(y, d.get(str(y)))


def money(x: float, cur: str) -> str:
    """Millions, as in the report: one decimal below a hundred, where a rounded number says too little."""
    return f"{de(x / 1e6, 1 if abs(x) < 100e6 else 0)} {million(cur)}"


def _add(out: list, key: str, title: str, value: float, bench: float, good_up: bool, fmt, label: str, bench_label: str, text: str, why: str, weight: float, codes: list[str], scale: float | None = None) -> None:
    size = abs(value - bench) / max(abs(scale if scale is not None else bench), 1e-9)
    if size < NEUTRAL:
        return
    plus = (value > bench) == good_up
    if plus and good_up and value < 0:      # a smaller loss or a slower decline is not a strength
        return
    out.append({"key": key, "side": "plus" if plus else "minus", "title": title, "value": value, "bench": bench, "value_text": fmt(value), "bench_text": fmt(bench), "label": label, "bench_label": bench_label,
                "text": text, "why": why, "rank": weight * min(1.0, size / 0.5), "codes": codes})


def findings(m: dict) -> list[dict]:
    b, out = m["base"], []
    if not b:
        return out
    ys, fin = [int(y) for y in m["years"]], m["type"] == "financial"
    before = [y for y in ys if y < b][-5:]

    def hist(f) -> list[float]:
        return [x for y in before if (x := f(y)) is not None]

    def ratio(a: str, c: str):
        return lambda y: _v(m, a, y) / _v(m, c, y) if _v(m, a, y) is not None and _v(m, c, y) else None
    x2 = lambda q: de(q, 1) + L("-fach", "x")  # noqa: E731
    own = L("Schnitt davor", "average before")
    price, shares = (m.get("price") or {}).get("close"), m.get("shares")
    ni, eq = _v(m, "net_income_parent", b), _v(m, "equity_parent", b)
    pe_block = m.get("peers") or (m.get("equity_value") or {}).get("peers") or {}
    g = m.get("gap")
    if g:
        _add(out, "gap", L("Wert gegen Kurs", "Value against price"), g["per_share"], g["price"], True, lambda q: de(q, 1), L("Wert, Basis", "Value, base case"), L("Kurs", "Price"),
             L(f"Unsere Rechnung liegt {pct(abs(g['deviation']), 0)} {'über' if g['deviation'] > 0 else 'unter'} dem Kurs.", f"Our calculation is {pct(abs(g['deviation']), 0)} {'above' if g['deviation'] > 0 else 'below'} the share price."),
             L("Der Kurs enthält Erwartungen. Je größer der Abstand, desto mehr hängt am Eintreffen dieser Erwartungen.", "The share price contains expectations. The larger the gap, the more depends on these expectations coming true."), 1.0, [], g["price"])
    if not fin:
        rev = [(y, _v(m, "revenue", y) / _v(m, "revenue", y - 1) - 1) for y in ys if _v(m, "revenue", y) is not None and _v(m, "revenue", y - 1)]
        if m.get("basis") == "ttm" and rev and rev[-1][0] == b:      # four quarters overlap with the last year: their change to a year before is given
            rev = [*rev[:-1], *([(b, m["growth_now"])] if m.get("growth_now") is not None else [])]
        if len(rev) >= 3 and rev[-1][0] == b:
            bench = median(x for _, x in rev[:-1])
            _add(out, "growth", L("Wachstum", "Growth"), rev[-1][1], bench, True, pct, str(b), L("mittleres Vorjahr", "median year before"),
                 (L(f"Der Umsatz wuchs {b} um {pct(rev[-1][1])}, im mittleren Jahr davor um {pct(bench)}.", f"Revenue grew by {pct(rev[-1][1])} in {b}, in the median year before by {pct(bench)}.") if rev[-1][1] >= 0 else
                  L(f"Der Umsatz sank {b} um {pct(-rev[-1][1])}. Im mittleren Jahr davor lag die Änderung bei {pct(bench)}.", f"Revenue fell by {pct(-rev[-1][1])} in {b}. In the median year before, the change was {pct(bench)}.")),
                 L("Wachstum bestimmt, wie groß die künftigen Überschüsse werden.", "Growth decides how large future surpluses will be."), 0.9, ["revenue"], 0.05)
        op = "ebit" if _v(m, "ebit", b) is not None else "profit_before_tax"
        mg = ratio(op, "revenue")
        h, x, name = hist(mg), mg(b), L("EBIT-Marge", "EBIT margin") if op == "ebit" else L("Marge vor Steuern", "Margin before tax")
        if x is not None and len(h) >= 2:
            _add(out, "margin_own", L(f"{name}, eigene Geschichte", f"{name}, own history"), x, mean(h), True, pct, str(b), own,
                 L(f"Die {name} lag {b} bei {pct(x)}, im Schnitt davor bei {pct(mean(h))}.", f"The {name if op == 'ebit' else name.lower()} was {pct(x)} in {b}, on average before {pct(mean(h))}."),
                 L("Die Marge wirkt auf jeden Euro Umsatz. Sie ist meist der stärkste Hebel auf den Wert.", "The margin acts on every euro of revenue. It is usually the strongest lever on the value."), 0.95, [op, "revenue"], max(abs(mean(h)), .04))
        pm = [p["margin"] for p in pe_block.get("rows") or [] if p.get("margin") is not None]
        if x is not None and op == "ebit" and len(pm) >= 4:
            _add(out, "margin_peers", L(f"{name}, Vergleichsfirmen", f"{name}, peers"), x, median(pm), True, pct, L("Unternehmen", "Company"), L(f"{len(pm)} Firmen, Mitte", f"{len(pm)} companies, median"),
                 L(f"Die EBIT-Marge liegt bei {pct(x)}. Die mittlere der {len(pm)} Vergleichsfirmen liegt bei {pct(median(pm))}.", f"The EBIT margin is {pct(x)}. The median of the {len(pm)} peers is {pct(median(pm))}."),
                 L("Eine höhere Marge als die Konkurrenz spricht für eine stärkere Stellung, eine niedrigere für mehr Druck.", "A higher margin than competitors points to a stronger position, a lower one to more pressure."), 0.9, [op, "revenue"], max(abs(median(pm)), .04))
        ocf, n = _v(m, "operating_cash_flow", b), _v(m, "net_income", b) or ni
        if ocf is not None and n and n > 0:
            _add(out, "cash", L("Geld je Euro Gewinn", "Cash per euro of profit"), ocf / n, 1.0, True, x2, str(b), L("Schwelle", "Threshold"),
                 (L(f"Je Euro Gewinn kamen {de(ocf / n, 2)} Euro an Geld herein.", f"For each euro of profit, {de(ocf / n, 2)} euros of cash came in.") if m["currency"] == "EUR" else
                  L(f"Je Einheit Gewinn kamen {de(ocf / n, 2)} an Geld herein.", f"For each unit of profit, {de(ocf / n, 2)} of cash came in.")),
                 L("Nur Geld kann ausgeschüttet oder investiert werden.", "Only cash can be paid out or invested."), 0.85, ["operating_cash_flow", "net_income_parent"])
        cx, dv = _v(m, "capex", b), _v(m, "dividends_paid", b)
        if ocf is not None and cx is not None and dv and dv > 0:
            f = (ocf - cx) / dv
            if abs(f) < 100:
                _add(out, "dividend", L("Deckung der Dividende", "Dividend cover"), f, 1.0, True, x2, str(b), L("Schwelle", "Threshold"),
                     (L(f"Das Geld nach Investitionen deckt die Dividende {de(f, 1)}-fach.", f"Cash after investment covers the dividend {de(f, 1)} times.") if f >= 0 else
                      L("Nach Investitionen blieb kein Geld für die Dividende.", "After investment, no cash was left for the dividend.")),
                     L("Eine Dividende, die nicht verdient ist, muss aus Kasse oder Schulden kommen.", "A dividend that is not earned has to come from cash or debt."), 0.6, ["operating_cash_flow", "capex", "dividends_paid"])
        er = ratio("equity_parent", "total_assets")
        h, x = hist(er), er(b)
        if x is not None and len(h) >= 2:
            _add(out, "equity_ratio", L("Eigenkapitalquote", "Equity ratio"), x, mean(h), True, lambda q: pct(q, 0), str(b), own,
                 L(f"Die Eigenkapitalquote liegt bei {pct(x, 0)}, im Schnitt davor bei {pct(mean(h), 0)}.", f"The equity ratio is {pct(x, 0)}, on average before {pct(mean(h), 0)}."),
                 L("Mehr Eigenkapital fängt Verluste auf und senkt das Risiko.", "More equity absorbs losses and lowers the risk."), 0.5, ["equity_parent", "total_assets"])
        gw = _v(m, "goodwill", b)
        if gw and eq and eq > 0 and gw / eq > 0.5:
            _add(out, "goodwill", L("Firmenwert zu Eigenkapital", "Goodwill to equity"), gw / eq, 0.5, False, lambda q: pct(q, 0), str(b), L("Schwelle", "Threshold"),
                 L(f"Der Firmenwert aus Zukäufen entspricht {pct(gw / eq, 0)} des Eigenkapitals.", f"Goodwill from acquisitions equals {pct(gw / eq, 0)} of equity."),
                 L("Laufen Zukäufe schlechter als geplant, trifft die Abschreibung direkt das Eigenkapital.", "If acquisitions do worse than planned, the write-down hits equity directly."), 0.65, ["goodwill", "equity_parent"], 1.0)
        debt, cash, da, ebit = (_v(m, c, b) for c in ("total_debt", "cash", "d_and_a", "ebit"))
        if None not in (debt, cash, da, ebit) and debt > 0 and ebit + da > 0:
            q = (debt - cash) / (ebit + da)
            if q >= 0 and (q > 3 or q < 2):
                _add(out, "debt", L("Nettoschuld zu EBITDA", "Net debt to EBITDA"), q, 3.0, False, x2, str(b), L("Schwelle", "Threshold"),
                     L(f"Die Nettoschuld beträgt das {de(q, 1)}-Fache des EBITDA.", f"Net debt is {de(q, 1)} times EBITDA."),
                     L("Hohe Schulden machen das Eigenkapital anfälliger und teurer.", "High debt makes equity more vulnerable and more expensive."), 0.8, ["total_debt", "cash", "ebit", "d_and_a"])
    rates = [(r["year"], r["roe"]) for r in m.get("ratios") or [] if r.get("roe") is not None] if fin else \
        [(y, _v(m, "net_income_parent", y) / mean([_v(m, "equity_parent", y), _v(m, "equity_parent", y - 1)])) for y in ys if _v(m, "net_income_parent", y) is not None and (_v(m, "equity_parent", y) or 0) > 0 and (_v(m, "equity_parent", y - 1) or 0) > 0]
    k = (m.get("equity_value") or {}).get("k_before") if fin else ((m.get("market_view") or {}).get("dcf") or {}).get("k")
    if rates and rates[-1][0] == b:
        x = rates[-1][1]
        if k:
            _add(out, "roe", L("Eigenkapitalrendite", "Return on equity"), x, k, True, pct, str(b), L("gefordert", "required"),
                 L(f"Das Eigenkapital brachte {pct(x)}. Anleger fordern rund {pct(k)}.", f"Equity earned {pct(x)}. Investors require about {pct(k)}."),
                 L("Nur eine Rendite über der geforderten schafft Wert.", "Only a return above the required one creates value."), 1.0 if fin else 0.8, ["net_income_parent", "equity_parent"])
        h = [r for y, r in rates[:-1]][-5:]
        if len(h) >= 2:
            _add(out, "roe_own", L("Eigenkapitalrendite, eigene Geschichte", "Return on equity, own history"), x, mean(h), True, pct, str(b), L("Schnitt davor", "average before"),
                 L(f"Die Eigenkapitalrendite lag {b} bei {pct(x)}, im Schnitt davor bei {pct(mean(h))}.", f"Return on equity was {pct(x)} in {b}, on average before {pct(mean(h))}."),
                 L("Eine steigende Rendite macht jeden Euro Eigenkapital mehr wert.", "A rising return makes every euro of equity worth more."), 0.7 if fin else 0.4, ["net_income_parent", "equity_parent"], max(abs(mean(h)), .03))
    agg = (pe_block.get("agg") or {}).get("pe")
    today = (m.get("now") or {}).get("pe") or {}
    if agg and price and (today.get("value") if m.get("now") else shares and ni and ni > 0):
        q = today["value"] if m.get("now") else price * shares / ni      # the same figure as in the app
        _add(out, "pe", L("Kurs zu Gewinn", "Price to earnings"), q, agg["median"], False, lambda z: de(z, 1), L("Unternehmen", "Company"), L(f"{agg.get('n', '')} Firmen, Mitte", f"{agg.get('n', '')} companies, median").strip(),
             L(f"Die Börse zahlt das {de(q, 1)}-Fache des Gewinns, bei Vergleichsfirmen im Mittel das {de(agg['median'], 1)}-Fache.", f"The market pays {de(q, 1)} times earnings, for peers {de(agg['median'], 1)} times on median."),
             L("Ein niedriger Preis je Euro Gewinn lässt Raum nach oben, kann aber auch Sorgen des Marktes zeigen.", "A low price per euro of profit leaves room to rise, but can also show worries of the market."), 0.55, ["net_income_parent"])
    paid = [(y, _v(m, "dividends_paid", y)) for y in ys if y <= (m.get("fy_base") or b)][-4:]      # full fiscal years only
    if len(paid) == 4 and all(x is not None for _, x in paid):
        old, new = paid[0][1], paid[-1][1]
        old_text, new_text = money(old, m["currency"]), money(new, m["currency"])
        near = old_text == new_text or bool(old) and abs(new / old - 1) < NEUTRAL
        size = abs(new - old) / max(abs(old), 1e-9)
        out.append({"key": "dividend_trend", "side": "plus" if near or new >= old else "minus", "title": L("Dividende, drei Jahre", "Dividend, three years"), "value": new, "bench": old, "value_text": new_text, "bench_text": old_text,
                    "label": str(paid[-1][0]), "bench_label": str(paid[0][0]),
                    "text": L(f"Die Dividendenzahlung ist nach drei Jahren fast gleich: {new_text}.", f"The dividend payment is almost the same after three years: {new_text}.") if near else
                    L(f"Die Dividendenzahlung {'stieg' if new > old else 'sank'} in drei Jahren von {old_text} auf {new_text}.", f"The dividend payment {'rose' if new > old else 'fell'} in three years from {old_text} to {new_text}."),
                    "why": L("Eine Dividende zählt als Teil des Überschusses, der den Eigentümern zufließt.", "A dividend counts as part of the surplus that flows to the owners."), "rank": 0.4 * min(1.0, size / 0.5), "codes": ["dividends_paid"]})
    seg = m.get("segments")
    if seg and len(seg["items"]) >= 2:
        tot = sum(x for _, x in seg["items"])
        _, top = max(seg["items"], key=lambda z: z[1])
        if top / tot > 0.5:      # a big part is a risk above half; below it nothing is claimed
            _add(out, "concentration", L("Größter Teilbereich", "Largest segment"), top / tot, 0.5, False, lambda q: pct(q, 0), L("Anteil", "Share"), L("Schwelle", "Threshold"),
                 L(f"Ein einziger Teilbereich bringt {pct(top / tot, 0)} vom aufgeführten Umsatz.", f"A single segment brings {pct(top / tot, 0)} of the listed revenue."),
                 L("Hängt viel an einem Bereich, trifft dessen Schwäche das ganze Unternehmen.", "If much depends on one segment, its weakness hits the whole company."), 0.6, ["revenue"])
    bt = m.get("beta") or (m.get("equity_value") or {}).get("beta")
    if bt and bt.get("usable", True) and bt.get("source", "own") == "own" and abs(bt["beta"] - 1) >= 0.15:
        _add(out, "beta", L("Schwankung zum Markt", "Swings against the market"), bt["beta"], 1.0, False, lambda q: de(q, 2), "Beta", L("Markt", "Market"),
             L(f"Der Kurs schwankte {'weniger' if bt['beta'] < 1 else 'stärker'} als der Markt (Beta {de(bt['beta'], 2)}).", f"The share price swung {'less' if bt['beta'] < 1 else 'more'} than the market (beta {de(bt['beta'], 2)})."),
             L("Wer mehr schwankt, muss mehr Rendite bringen. Das senkt den Wert.", "A share that swings more has to earn more. That lowers the value."), 0.45, [])
    return sorted(out, key=lambda f: (-f["rank"], f["key"]))


def by_side(m: dict) -> tuple[list[dict], list[dict]]:
    fs = findings(m)
    return [f for f in fs if f["side"] == "plus"], [f for f in fs if f["side"] == "minus"]
