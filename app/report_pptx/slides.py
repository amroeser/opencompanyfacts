"""Which slides a company gets and what they say. Titles are whole statements made from figures by rules; nothing else is claimed."""
from __future__ import annotations

import re
from pathlib import Path

from app.report_pdf import html as H
from app.report_pdf import valuation_html as V
from app.report_pdf.charts import de, pct
from app.report_pptx import chapters as X
from app.report_pptx import layout as L
from app.report_pptx import package
from app.report_pptx import template as T
from app.report_pptx.deck import NOTICE, Deck, normal

P1, P2, P3, P4, P5 = (p for p, _ in X.PARTS)
BEL = "Belege"
GEO = [("Europe", "Europa"), ("C.I.S.", "GUS"), ("CIS", "GUS"), ("Africa", "Afrika"), ("Middle East", "Naher Osten"), ("North America", "Nordamerika"), ("Latin America", "Lateinamerika"), ("South America", "Südamerika"),
       ("Americas", "Amerika"), ("Asia Pacific", "Asien-Pazifik"), ("Asia-Pacific", "Asien-Pazifik"), ("Asia", "Asien"), ("Germany", "Deutschland"), ("United States of America", "USA"), ("United States", "USA"), ("Rest of the world", "Übrige Welt"),
       ("Rest of world", "Übrige Welt"), ("Rest of World", "Übrige Welt"), ("United Kingdom", "Großbritannien"), ("France", "Frankreich"), ("Other countries", "Übrige Länder"), ("Other regions", "Übrige Regionen")]


def part_name(name: str, limit: int = 34) -> str:
    """Name of a region or division: places in German, the rest as reported, shortened at a word."""
    n = re.sub(r"\s*\([A-Z]{2,5}\)$", "", str(name).strip())
    t = n
    for a, b in GEO:
        t = re.sub(rf"\b{re.escape(a)}(?!\w)", b, t)
    if not re.search(r"\b(and|the|of|other|rest|north|south|east|west|middle|near|central|eastern|western|excluding|excl)\b", t, re.I):
        n = t      # all or nothing: a half translated name reads worse than the original
    n = n.replace("*", "")
    return n if len(n) <= limit else n[:limit].rsplit(" ", 1)[0].rstrip(" ,&-") + " …"
SCN = ("down", "base", "up")


def moved(a: float | None, b: float | None) -> float | None:
    return b / a - 1 if a and b is not None and a > 0 else None


def verb(g: float) -> str:
    return "blieb fast gleich" if abs(g) < 0.005 else ("stieg" if g > 0 else "sank")


def eur(d: Deck, digits: int = 2):
    return lambda x: f"{de(x, digits)} {d.cur}"


def cover(d: Deck) -> None:
    d.new("cover")
    d.picture()
    head, _ = H._headline(d.h)
    b = d.base
    kind = {"full": "Investmentpräsentation mit Wertermittlung in Anlehnung an IDW S 1", "financial": "Investmentpräsentation für ein Finanzunternehmen", "short": "Kurzprofil: für eine Bewertung fehlen Angaben"}[d.m["type"]]
    d.put(14, head if d.m["type"] != "financial" else "Ein Unternehmen in Zahlen")
    d.title(d.name)
    if b and d.v("revenue", b) and d.v("revenue", b - 1) and d.m["type"] != "financial":
        g = moved(d.v("revenue", b - 1), d.v("revenue", b))
        d.put(15, f"{d.fig('revenue', b)} Umsatz im Geschäftsjahr {b}, {d.calc(abs(g), pct, f'Umsatzänderung {b}', f'Umsatz {b} / Umsatz {b - 1} − 1', d.src_of('revenue', b - 1))} {'mehr' if g >= 0 else 'weniger'} als im Jahr davor.{' Was ist das Unternehmen wert?' if d.m['type'] != 'short' else ''}")
    else:
        d.put(15, "Was die gespeicherten Berichte zeigen, und was ihnen fehlt.")
    d.put(16, [kind, f"{H.day(d.m['date'])} · {NOTICE} · kein Gutachten"], floor=11)
    d.close_up()
    d.say("Einstieg: Die Präsentation erzählt erst das Geschäft, dann den Wert, dann die offenen Fragen.", "Das Bild ist ein Symbolbild. Es zeigt kein Produkt und keinen Standort des Unternehmens.")


def toc(d: Deck) -> None:
    d.new("free")
    d.put(14, "Inhalt")
    d.title("Fünf Schritte von den Annahmen zum Ergebnis")
    d.band((T.M + 7.85, 1.75, T.CW - 7.85, T.BOTTOM - 1.75))      # now, so that the picture index knows it
    d.s = None      # finished by fill_toc


def fill_toc(d: Deck) -> None:
    """Agenda: the five parts and the sources, each with its first slide. Runs last, when every slide is known."""
    it = d.items[1]
    d.s, d.key, d.refs, d.said = it["slide"], "free", [], []
    real, d.items = d.items, d.items[:2]
    d.top = 1.75
    rows = [(k, g, name, [(n, i) for n, i in enumerate(real, 1) if i["group"] == g]) for k, (g, name) in enumerate([*X.PARTS, (BEL, "Quellen, Bildnachweis, Hinweise")])]
    rows = [r for r in rows if r[3]]
    step, w = (T.BOTTOM - d.top) / len(rows), 7.4
    for pos, (k, g, name, mine) in enumerate(rows):
        y = d.top + pos * step
        first, target = mine[0][0], mine[0][1]["slide"]
        a = d.box(T.M, y, 0.7, step - .15, str(k + 1) if g != BEL else "+", 34, "accent2", head=True, name=f"Seite Teil {k + 1}")
        b = d.box(T.M + 0.8, y, w - 1.6, .42, name, 22, "tx1", floor=14, name=f"Inhalt {k + 1}")
        c = d.box(T.M + w - 0.7, y, 0.7, .42, str(first), 22, "accent2", align="r", name=f"Seite {first}")
        topics = [i["toc"] for _, i in mine if i["toc"]]
        while len(" · ".join(topics)) > 66:
            topics.pop()
        if topics:
            d.box(T.M + 0.8, y + .42, w - 1.6, .28, " · ".join(topics), 14, "accent6", floor=10, name=f"Themen {k + 1}")
        for bx in (a, b, c):
            d.link(bx.text_frame.paragraphs[0].runs[0], target)
    d.say("Ein Klick auf einen Teil springt zu seiner ersten Folie.")
    d.finish()
    d.items = real


def key_statement(d: Deck) -> None:
    m, b = d.m, d.base
    d.new("statement", "Kernaussage", P1)
    d.put(14, "Das Wichtigste")
    cols: list[tuple[str, str]] = []
    if m["type"] == "full":
        it = m["scenarios"]["items"]
        g = m.get("gap")
        base = it["base"]["per_share"]
        if g:
            dev = base / m["price"]["close"] - 1
            d.title("Der Kurs verlangt deutlich mehr, als die bisherigen Zahlen allein tragen" if dev <= -.2 else "Die bisherigen Zahlen tragen mehr, als der Kurs verlangt" if dev >= .2 else "Kurs und Rechnung liegen nahe beieinander")
            cols = [(d.price(), f"Kurs am {H.day(m['price']['date'])}"), (d.at("scenarios.items.base.per_share", eur(d), "Wert je Aktie, Basis"), "unsere Rechnung, Basisfall"),
                    (d.calc(dev, lambda x: ("+" if x > 0 else "") + pct(x, 0), "Abstand Wert zu Kurs", "Wert je Aktie / Kurs − 1"), "Abstand der Rechnung zum Kurs")]
            s = (m.get("market_view") or {}).get("summary")
            other = f" Andere Rechenwege: {d.at('market_view.summary.low', eur(d, 1), 'kleinster Wert der Marktsicht')} bis {d.at('market_view.summary.high', eur(d, 1), 'größter Wert der Marktsicht')}." if s and s["n"] > 1 else ""
            got = sorted((it[k]["per_share"], k) for k in SCN if it[k]["per_share"] is not None)
            span = f"Unsere Szenarien: {d.at(f'scenarios.items.{got[0][1]}.per_share', eur(d, 1), 'kleinster Wert je Aktie')} bis {d.at(f'scenarios.items.{got[-1][1]}.per_share', eur(d, 1), 'größter Wert je Aktie')}." if len(got) > 1 else "Nur ein Szenario ergibt einen Wert."
            d.put(21, f"{span}{other} Das ist kein Urteil über die Aktie. Es zeigt, was der Markt anders sieht.")
        else:
            d.title("Die bisherigen Zahlen ergeben einen Wert, ein Kurs fehlt")
            cols = [(d.at(f"scenarios.items.{k}.per_share", eur(d), f"Wert je Aktie, {H.SC[k]}"), f"Wert je Aktie, {H.SC[k]}") for k in SCN if it[k]["per_share"] is not None]
            d.put(21, H.PRICE_ISSUES.get(m["price_issue"] or "", "Kein nutzbarer Kurs."))
        d.say("Die Rechnung schreibt nur fort, was in den Berichten steht. Anleger zahlen auch für Erwartungen, die noch nicht in den Zahlen stehen.", "Der Wert ist in Anlehnung an IDW S 1 gerechnet und kein Gutachten.")
    elif m["type"] == "financial":
        e = m.get("equity_value") or {}
        d.title("Hier zählt, was das Eigenkapital verdient")
        r = (m.get("ratios") or [None])[-1]
        if r and r.get("roe") is not None:
            i = len(m["ratios"]) - 1
            cols.append((d.at(f"ratios.{i}.roe", pct, f"Eigenkapitalrendite {r['year']}", d.src_of("equity_parent", r["year"])), f"Eigenkapitalrendite {r['year']}"))
        if m["price"]:
            cols.append((d.price(), f"Kurs am {H.day(m['price']['date'])}"))
        if e.get("items") and e["items"]["base"].get("idw"):
            cols.append((d.at("equity_value.items.base.idw", eur(d), "Wert je Aktie, Basis"), "unsere Rechnung, Basisfall"))
        d.put(21, "Bei Banken, Versicherern und Beteiligungen sagen Umsatz und Marge wenig. Wir rechnen deshalb mit Eigenkapital und Rendite.")
        d.say(f"{d.name} ist {H.KIND.get(m['financial'], 'ein Finanzunternehmen')}.")
    else:
        d.title("Zahlen ja, Wert nein: Für eine Bewertung fehlen Angaben" if b else "Für dieses Unternehmen sind noch keine nutzbaren Zahlen gespeichert")
        if b and d.v("revenue", b) is not None:
            cols.append((d.fig("revenue", b), f"Umsatz {b}"))
        if b and d.v("net_income_parent", b) is not None:
            cols.append((d.fig("net_income_parent", b), f"Gewinn der Aktionäre {b}"))
        if m["price"]:
            cols.append((d.price(), f"Kurs am {H.day(m['price']['date'])}"))
        d.put(21, "Was fehlt, steht auf der Folie „Datenlage“. Nichts davon wird geschätzt.")
        d.say("Ohne tragfähige Angaben nennt diese Präsentation keinen Wert.")
    if not cols:      # nothing to show in numbers: say what is missing, large
        d.box(T.M, d.top, 6.6, T.BOTTOM - d.top - 1.2, [f"Es fehlt: {H.MISSING.get(x, x)}." for x in m["missing"][:3]] or ["Es fehlen Zahlen."], 34, "accent4", floor=14, name="Was fehlt")
        d.band((7.7, d.top, 4.93, T.BOTTOM - d.top - 1.2))
        for x in m["missing"]:
            d.book(H.MISSING.get(x, x), "fehlende Angabe", "feste Hinweistexte der Berechnung", None, "", "Regeltext")
    x, y, w, h = T.M, d.top, T.CW, T.BOTTOM - d.top
    foot = d.ph(21).text_frame.text if any(p.placeholder_format.idx == 21 for p in d.s.placeholders) else ""
    hist = ((m.get("price") or {}).get("history") or [])[-260:]
    line = len(hist) >= 60 and bool(cols)
    rx, n = x + 4.8, 0.0
    if foot:      # the sentence stands under the chart, the figures have the whole height
        d.ph(21).text_frame.clear()
        n = 1.35 if cols else .8
        d.put(21, foot, rect=(rx if cols else x, T.BOTTOM - n, w - 4.8 if cols else w, n), start=20)
    each = h / max(1, len(cols[:3]))
    for k, (big, small) in enumerate(cols[:3]):
        d.number(x, y + k * each, 4.5, big, small, "accent4" if "unsere Rechnung" in small or "Basis" in small else "bg1", min(54, each * 72 / 2.3), "accent3", 17)
    if cols and not line:
        d.band((rx, y, w - 4.8, h - n - .25))
    if line:
        pts = hist[::max(1, len(hist) // 60)]
        pts = pts if pts[-1] == hist[-1] else [*pts, hist[-1]]
        for q in pts:
            d.book(de(q[1], 2), f"Kurs am {H.day(q[0])}", "Schlusskurse wie angegeben", q[1], f"price.history.{m['price']['history'].index(q)}.1")
        d.box(rx, y, w - 4.8, .34, f"Kurs seit {H.day(pts[0][0]).split(' ', 1)[1]}, {m['price']['currency'] or ''}", 14, "accent3", bold=True)
        cats = [q[0][:4] for q in pts]
        d.chart("price", cats, [("Kurs", [q[1] for q in pts], "accent4")], "#,##0.00", "Kursverlauf", idx=None, rect=(rx, y + .36, w - 4.8, h - n - .6), labels=False, size=13)


def divider(d: Deck, kick: str, head: str, sub: str, group: str, toc_text: str = "") -> None:
    d.new("divider", toc_text, group)
    d.picture()
    d.put(14, kick)
    d.title(head)
    d.put(15, sub)
    d.close_up()
    d.say(sub, "Symbolbild. Urheber und Lizenz stehen im Bildnachweis.")


def numbers(d: Deck) -> None:
    m, b = d.m, d.base
    if not b:
        return
    tiles: list[tuple[str, str]] = []
    d.new("tiles", "Das Geschäft in Zahlen", P1)
    d.put(14, "Das Geschäft in Zahlen")
    fin = m["type"] == "financial"
    for code, label in ((("equity_parent", "Eigenkapital"), ("total_assets", "Bilanzsumme")) if fin else (("revenue", "Umsatz"),)) + (("net_income_parent", "Gewinn der Aktionäre"), ("operating_cash_flow", "Geld aus dem Geschäft"), ("research_development", "Forschung und Entwicklung")):
        if d.v(code, b) is not None and not (fin and code == "operating_cash_flow"):
            tiles.append((d.fig(code, b), f"{label} {b}"))
    ni = d.v("net_income_parent", b)
    if m["shares"] and ni is not None:
        tiles.append((d.calc(ni / m["shares"], eur(d), f"Gewinn je Aktie {b}", f"Gewinn der Aktionäre {b} / {de(m['shares'] / 1e6, 1)} Mio. Aktien", d.src_of("shares", b)), f"Gewinn je Aktie {b}, berechnet"))
    if m["price"] and m["shares"]:
        mc = m["price"]["close"] * m["shares"]
        d.price()
        tiles.append((d.calc(mc, lambda x: d.money(x, True), "Marktwert", "Kurs mal Aktien"), "Wert an der Börse"))
    blk = None
    if m.get("segments"):
        s = m["segments"]
        tot = sum(x for _, x in s["items"])
        top = max(s["items"], key=lambda x: x[1])
        src = d.filing(s["filing_id"], s["page"])
        kind = "Region" if "region" in s["label"].lower() or "geograph" in s["label"].lower() else "Bereich"
        share = d.calc(top[1] / tot, lambda x: pct(x, 0), f"Anteil {top[0]}", "größter Teil / Summe der Teile", src)
        d.title(f"{part_name(top[0])} ist {'die größte Region' if kind == 'Region' else 'der größte Bereich'} und bringt {share} vom Umsatz")
        ud, uw = (1e9, "Mrd.") if top[1] >= 1e12 else (1e6, "Mio.")
        items = sorted(s["items"], key=lambda x: -x[1])[:7]
        for n, x in items:
            d.book(de(x / 1e6, 0), f"Umsatz {s['year']} {n}", src, x, f"segments.items.{[q[0] for q in s['items']].index(n)}.1")
        blk = L.Chart(("bar", [part_name(n) for n, _ in items], [(f"Umsatz {s['year']}, {uw} {d.cur}", [x / ud for _, x in items], "accent1")], "#,##0", f"Umsatz nach {kind}"), {"points": {0: "accent2"}, "gap": 45}, f"Umsatz nach {kind} {s['year']}, {uw} {d.cur}", 5)
    else:
        d.title(f"{tiles[0][0]} {tiles[0][1]}: das Unternehmen auf einen Blick" if tiles else "Das Unternehmen auf einen Blick")
        ys = [y for y in m["years"][-6:] if ni is not None and d.v("net_income_parent", y) is not None]
        if len(ys) >= 2:
            for y in ys:
                d.fig("net_income_parent", y, False)
            ud, uw = d.unit(["net_income_parent"], ys)
            blk = L.Chart(("column", [str(y) for y in ys], [("Gewinn der Aktionäre", [d.v("net_income_parent", y) / ud for y in ys], "accent3")], "#,##0", "Gewinn der Aktionäre"), {"points": {len(ys) - 1: "accent1"}}, f"Gewinn der Aktionäre, {uw} {d.cur}", len(ys))
    x, y, w, h = d.area()
    show = tiles[:6]
    cols_n = 2 if blk else 3
    rows_n = max(1, -(-len(show) // cols_n))
    fw = 6.4 if blk else w
    if not blk or len(show) < 5:      # few figures: the strip takes the free place
        sw = 4.6 if not blk else 0
        if blk:
            cols_n, rows_n, fw = 1, len(show), 3.6
            if fw + 6.5 < w:
                sw = 2.4
        else:
            cols_n, rows_n, fw = (2 if len(show) > 2 else 1), max(1, -(-len(show) // (2 if len(show) > 2 else 1))), w - sw - .3
        if sw:
            d.band((x + w - sw, y, sw, h))
            w -= sw + .3
    for i, (big, small) in enumerate(show):
        ch, cw = h / rows_n, fw / cols_n
        d.number(x + (i % cols_n) * cw, y + (i // cols_n) * ch, cw - .25, big, small, "accent1" if i else "accent2", min(40 if blk else 60, ch * 72 / 2.1), "accent6", 16)
    if blk:
        blk.draw(d, (x + fw + .25, y, w - fw - .25, h))
    d.say("Die Zahlen stammen aus den Geschäftsberichten. Gewinn je Aktie und Börsenwert sind gerechnet.")


def growth(d: Deck) -> None:
    m, b = d.m, d.base
    ys = [y for y in (m["years"] or [])[-8:] if d.v("revenue", y) is not None]
    if len(ys) < 3 or m["type"] == "financial":
        return
    d.new("chart", "Wachstum", P3)
    d.put(14, "Wachstum")
    r = {y: d.v("revenue", y) for y in ys}
    g = moved(r[ys[-2]], r[ys[-1]])
    ups = sum(r[a] < r[c] for a, c in zip(ys, ys[1:]))
    for y in ys:
        d.fig("revenue", y, False)
    cg = (r[ys[-1]] / r[ys[0]]) ** (1 / (ys[-1] - ys[0])) - 1
    ud, uw = d.unit(["revenue"], ys)
    now = d.fig("revenue", ys[-1])
    d.title(f"Der Umsatz {verb(g)}{' und liegt bei' if abs(g) < .005 else (' um ' + d.calc(abs(g), pct, f'Umsatzänderung {b}', f'Umsatz {b} / Umsatz {b - 1} − 1') + ' auf')} {now}")
    c1 = L.Chart(("column", [str(y) for y in ys], [(f"Umsatz, {uw} {d.cur}", [r[y] / ud for y in ys], "accent3")], "#,##0", f"Umsatz in {uw} {d.cur}"), {"points": {len(ys) - 1: "accent1"}}, f"Umsatz, {uw} {d.cur}", len(ys))
    rates = [(c, moved(r[a], r[c])) for a, c in zip(ys, ys[1:])]
    for y, q in rates:
        d.calc(q, pct, f"Umsatzänderung {y}", f"Umsatz {y} / Umsatz {y - 1} − 1", d.src_of("revenue", y))
    c2 = L.Chart(("column", [str(y) for y, _ in rates], [("Änderung", [q * 100 for _, q in rates], "accent3")], '0.0" %"', "Änderung zum Vorjahr"), {"points": {len(rates) - 1: "accent2"}}, "Änderung zum Vorjahr", len(rates))
    best = max(((c, moved(r[a], r[c])) for a, c in zip(ys, ys[1:])), key=lambda x: x[1])
    L.arrange(d, [c1, c2, L.Text([f"**Im Schnitt {'wuchs' if cg >= 0 else 'schrumpfte'} der Umsatz** seit {ys[0]} um {d.calc(abs(cg), pct, f'Änderung je Jahr {ys[0]} bis {ys[-1]}', 'jährlicher Durchschnitt mit Zinseszins')} im Jahr.",
               f"**In {d.calc(ups, lambda x: str(x), 'Jahre mit Anstieg', 'Zählung')} von {d.calc(len(ys) - 1, lambda x: str(x), 'Zahl der Schritte', 'Zählung')} Jahren** stieg er.",
               f"{'Den größten Sprung brachte' if best[1] > 0 else 'Den kleinsten Rückgang brachte'} {best[0]}: {d.calc(best[1], lambda x: ('+' if x > 0 else '') + pct(x, 0), f'Umsatzänderung {best[0]}', f'Umsatz {best[0]} / Umsatz {best[0] - 1} − 1')}."], cap=22)])
    d.say(f"Alle Werte in {uw} {d.cur}. Ob Zukäufe dabei sind, sagen die gespeicherten Zahlen nicht.")


def profit(d: Deck) -> None:
    m, b = d.m, d.base
    if m["type"] == "financial" or not b:
        return
    code = "ebit" if d.v("ebit", b) is not None else "profit_before_tax"
    ys = [y for y in m["years"][-6:] if d.v(code, y) is not None and d.v("revenue", y)]
    if len(ys) < 3:
        return
    d.new("charts", "Ertragskraft", P3)
    d.put(14, "Ertragskraft")
    mg = {y: d.v(code, y) / d.v("revenue", y) for y in ys}
    for y in ys:
        d.fig(code, y, False)
        d.calc(mg[y], pct, f"Marge {y}", f"Ergebnis {y} / Umsatz {y}", d.src_of("revenue", y))
    last, name = ys[-1], "vor Zinsen und Steuern" if code == "ebit" else "vor Steuern"
    diff = mg[last] - mg[ys[-2]]
    d.title(f"Von 100 {'Euro' if d.cur == 'EUR' else d.cur} Umsatz {'blieben' if mg[last] >= 0 else 'fehlten'} {d.calc(abs(mg[last]) * 100, lambda x: de(x, 1), f'Marge {last} je 100', f'Ergebnis {last} / Umsatz {last} mal 100')} {'Euro' if d.cur == 'EUR' else d.cur} {name}")
    ud, uw = d.unit([code], ys)
    cols = {len(ys) - 1: "accent1"}
    c1 = L.Chart(("column", [str(y) for y in ys], [("Ergebnis", [d.v(code, y) / ud for y in ys], "accent3")], "#,##0", f"Ergebnis {name}"), {"points": cols}, f"Ergebnis {name}, {uw} {d.cur}", len(ys))
    c2 = L.Chart(("line", [str(y) for y in ys], [("Marge", [mg[y] * 100 for y in ys], "accent2")], '0.0" %"', "Marge"), {}, "Marge: Ergebnis geteilt durch Umsatz", len(ys))
    low = min(mg, key=mg.get)
    L.arrange(d, [c1, c2, L.Text([f"Das schwächste Jahr war {low} mit {d.calc(mg[low], pct, f'Marge {low}', 'kleinste Marge der gezeigten Jahre')}. Zum Vorjahr {'ist die Marge fast gleich' if abs(diff) < .0015 else 'ist die Marge gestiegen' if diff > 0 else 'ist die Marge gesunken'}."], cap=22)])
    d.say(f"Marge heißt: Wie viel vom Umsatz bleibt {name} übrig. Warum ein Jahr schwach war, steht nicht in den gespeicherten Zahlen.")


def cash(d: Deck) -> None:
    m, b = d.m, d.base
    if m["type"] == "financial" or not b or d.v("operating_cash_flow", b) is None:
        return
    ys = [y for y in m["years"][-5:] if d.v("operating_cash_flow", y) is not None]
    eq, ta = d.v("equity_parent", b), d.v("total_assets", b)
    if len(ys) < 2 or eq is None or not ta:
        return
    d.new("charts", "Geld und Bilanz", P3)
    d.put(14, "Geld und Bilanz")
    cx = d.v("capex", b)
    o = d.fig("operating_cash_flow", b)
    if cx is not None:
        free = d.v("operating_cash_flow", b) - cx
        d.title(f"{o} kamen aus dem Geschäft herein, {d.calc(free, lambda x: d.money(x, True), f'Rest nach Investitionen {b}', f'Mittelzufluss {b} − Investitionen {b}', d.src_of('capex', b))} blieben nach Investitionen" if d.v("operating_cash_flow", b) > 0 and free > 0 else f"Nach Investitionen fehlten {d.calc(abs(free), lambda x: d.money(x, True), f'Fehlbetrag nach Investitionen {b}', f'Mittelzufluss {b} − Investitionen {b}', d.src_of('capex', b))}")
    else:
        d.title(f"{o} {'kamen aus dem Geschäft herein' if d.v('operating_cash_flow', b) > 0 else 'Geld flossen aus dem Geschäft ab'}")
    ser = [("Geld aus dem Geschäft", "operating_cash_flow", "accent1"), ("Investitionen", "capex", "accent3"), ("Dividenden", "dividends_paid", "accent4")]
    ser = [(n, c, k) for n, c, k in ser if all(d.v(c, y) is not None for y in ys)]
    ys3 = ys[-3:]
    for _, c, _ in ser:
        for y in ys3:
            d.fig(c, y, False)
    ud, uw = d.unit([c for _, c, _ in ser], ys3)
    c1 = L.Chart(("column", [str(y) for y in ys3], [(n, [d.v(c, y) / ud for y in ys3], k) for n, c, k in ser], "#,##0", "Mittelzufluss, Investitionen, Dividenden"), {"legend": True, "gap": 45}, f"Woher Geld kommt, wohin es geht, {uw} {d.cur}", 9)
    ub, wb = d.unit(["total_assets"], [b])
    d.fig("equity_parent", b, False)
    d.fig("total_assets", b, False)
    d.calc(ta - eq, lambda x: d.money(x), "Schulden und Anteile anderer", "Bilanzsumme − Eigenkapital der Aktionäre")
    c2 = L.Chart(("bar", ["Eigenkapital der Aktionäre", "Schulden und Anteile anderer"], [(f"{b}, {wb} {d.cur}", [eq / ub, (ta - eq) / ub], "accent3")], "#,##0", "Eigenkapital und übrige Mittel"), {"points": {0: "accent1"}, "gap": 45}, f"Wie das Vermögen {b} bezahlt ist, {wb} {d.cur}", 4)
    text = [f"Eigenkapitalquote {d.calc(eq / ta, lambda x: pct(x, 0), f'Eigenkapitalquote {b}', 'Eigenkapital / Bilanzsumme')}."]
    gw = d.v("goodwill", b)
    if gw and eq > 0:
        text.append(f"Der Firmenwert aus Zukäufen ({d.fig('goodwill', b)}) ist so groß wie {d.calc(gw / eq, lambda x: pct(x, 0), 'Firmenwert zu Eigenkapital', 'Firmenwert / Eigenkapital')} des Eigenkapitals.")
    if d.v("cash", b) is not None:
        text.append(f"Kasse: {d.fig('cash', b)}.")
    if m.get("net_debt") is None:
        text.append("Die Nettoschuld ist nicht vollständig gespeichert.")
    L.arrange(d, [c1, c2, L.Text([" ".join(text)], cap=20)])
    d.say("Der Mittelzufluss ist das Geld, das im Geschäft wirklich hereinkam, nicht der Buchgewinn.", "Schulden und Anteile anderer: alles auf der Passivseite außer dem Eigenkapital der Aktionäre.")


def roe(d: Deck) -> None:
    m = d.m
    rs = [(i, r) for i, r in enumerate(m.get("ratios") or []) if r.get("roe") is not None]
    if m["type"] != "financial" or len(rs) < 2:
        return
    d.new("chart", "Eigenkapitalrendite", P3)
    d.put(14, "Ertragskraft")
    for i, r in rs:
        d.at(f"ratios.{i}.roe", pct, f"Eigenkapitalrendite {r['year']}", d.src_of("net_income_parent", r["year"]))
    i, last = rs[-1]
    d.title(f"Je 100 {'Euro' if d.cur == 'EUR' else d.cur} Eigenkapital verdiente das Unternehmen {d.calc(last['roe'] * 100, lambda x: de(x, 1), f'Eigenkapitalrendite {last['year']} je 100', 'Gewinn der Aktionäre / mittleres Eigenkapital mal 100')} {'Euro' if d.cur == 'EUR' else d.cur}")
    c1 = L.Chart(("column", [str(r["year"]) for _, r in rs], [("Eigenkapitalrendite", [r["roe"] * 100 for _, r in rs], "accent3")], '0.0" %"', "Eigenkapitalrendite"), {"points": {len(rs) - 1: "accent1"}}, "Eigenkapitalrendite", len(rs))
    eqs = [(r["year"], d.v("equity_parent", r["year"])) for _, r in rs if d.v("equity_parent", r["year"]) is not None]
    c2 = None
    if len(eqs) >= 2:
        ue, we = d.unit(["equity_parent"], [y for y, _ in eqs])
        for y, _ in eqs:
            d.fig("equity_parent", y, False)
        c2 = L.Chart(("column", [str(y) for y, _ in eqs], [("Eigenkapital", [q / ue for _, q in eqs], "accent3")], "#,##0", "Eigenkapital"), {"points": {len(eqs) - 1: "accent2"}}, f"Eigenkapital der Aktionäre, {we} {d.cur}", len(eqs))
    tx = [f"**Gewinn {last['year']}:** {d.fig('net_income_parent', last['year'])}", f"**Eigenkapital {last['year']}:** {d.fig('equity_parent', last['year'])}"]
    if m["price"] and m["shares"] and last.get("equity"):
        d.price()
        tx.append(f"Die Börse zahlt das {d.calc(m['price']['close'] * m['shares'] / last['equity'], lambda x: de(x, 2) + '-Fache', 'Kurs zu Buchwert', 'Kurs mal Aktien / Eigenkapital')} des Eigenkapitals.")
    L.arrange(d, [c1, c2, L.Text(tx, cap=22)])
    d.say("Eigenkapitalrendite: Gewinn der Aktionäre geteilt durch das mittlere Eigenkapital des Jahres.")


def _capital_sources(d: Deck, br: dict, bt: dict, faub: dict | None) -> tuple[str, str, str]:
    a = d.source("curve", f"{br['label']}, Stand {H.day(br['to'])}", br.get("url") or "")
    b = d.source("beta", f"Eigene Regression: {bt['n']} Monatsrenditen {bt['from']} bis {bt['to']} gegen den europäischen Markt (Kenneth R. French Data Library)" if bt.get("source") == "own" and "europe" in str(bt["market"]).lower() else f"Beta: {bt['market']}, eigene Berechnung")
    c = d.source("faub", f"IDW, Fachausschuss FAUB, Empfehlung zur Marktrisikoprämie, gültig ab {H.day(faub['from'])}", faub["url"]) if faub else "Vorgabe"
    return a, b, c


def value(d: Deck) -> None:
    m = d.m
    if m["type"] != "full":
        return
    d.new("table", "Bewertung in Kürze", P4)
    d.put(14, "Bewertung in Kürze, in Anlehnung an IDW S 1")
    v = m["value"]
    sa, sb, sc = _capital_sources(d, m["base_rate"], m["beta"], m.get("faub"))
    idw = (m.get("idw_s1") or {}).get("label") or "IDW S 1"
    d.source("idw", f"{idw}, Grundsätze zur Durchführung von Unternehmensbewertungen (Methode; Text nicht wiedergegeben)", (m.get("idw_s1") or {}).get("url") or "")
    d.source("tax", "Abgeltungsteuer 25 % zuzüglich Solidaritätszuschlag 5,5 % (§ 32d EStG, SolZG); Kursgewinne typisiert mit der Hälfte")
    d.title(f"Unsere Rechnung ergibt {d.at('scenarios.items.base.per_share', eur(d), 'Wert je Aktie, Basis')} je Aktie")
    p = "scenarios.items.base.drivers."
    opn = "EBIT" if (m["drivers"].get("basis") or "ebit") == "ebit" else "Ergebnis vor Steuern"
    rows = [["Umsatz wächst im ersten Planjahr um", d.at(p + "g0", pct, "Umsatzwachstum 1. Planjahr")], [f"Marge ({opn} je Umsatz)", d.at(p + "margin", pct, "Marge der Planung")],
            ["Wachstum auf Dauer", d.at(p + "growth", pct, "Wachstumsabschlag")], ["Zins einer sicheren Anlage (Basiszins)", d.at(p + "base_rate", lambda q: pct(q, 2), "Basiszins", sa)],
            ["Aufschlag für das Risiko von Aktien", d.at(p + "mrp", lambda q: pct(q, 2) if abs(q * 1e4 - round(q * 1e4)) < 1e-6 else pct(q, 3), "Marktrisikoprämie nach Steuern", sc)], ["Schwankung zum Markt (Beta)", d.at(p + "beta", lambda q: de(q, 2), "Beta", sb)],
            ["Geforderte Rendite nach Steuern", d.at("scenarios.items.base.k", lambda q: pct(q, 2), "Kapitalisierungszins")], ["Wert des Eigenkapitals", d.at("scenarios.items.base.equity_value", lambda q: d.money(q, True), "Ertragswert")]]
    L.arrange(d, [L.Table(["Annahme und Ergebnis", "Basisfall"], rows, [5.2, 2.3], {"strong": {6, 7}}), L.Text(["**So entsteht der Wert:** Die Rechnung schreibt Umsatz und Marge fort.", "Sie zieht Zinsen, Steuern und Geld für das Wachstum ab.", "Was den Eigentümern bleibt, wird auf heute umgerechnet.",
               f"{d.at('value.terminal.share_of_value', lambda q: pct(q, 0), 'Anteil der Zeit nach der Planung')} des Werts stammen aus der Zeit nach {d.book(str(v['rows'][-1]['year']), 'letztes Planjahr', 'eigene Berechnung', v['rows'][-1]['year'], f'value.rows.{len(v['rows']) - 1}.year')}."])])
    d.say(f"Methode: {idw}, Ertragswert, vereinfacht. Kein Gutachten eines Wirtschaftsprüfers.", "Die Planung stammt nicht vom Unternehmen. Sie folgt festen Regeln aus den eigenen Zahlen." if not m.get("user_plan") else "Die Planung hat der Nutzer vorgegeben.", f"Stichtag: {H.day(m['date'])}.")


def scenarios(d: Deck) -> None:
    m = d.m
    if m["type"] != "full":
        return
    it = m["scenarios"]["items"]
    ks = [k for k in SCN if it[k]["per_share"] is not None]
    d.new("chart", "Drei Szenarien", P4)
    d.put(14, "Drei Szenarien")
    vals = [it[k]["per_share"] for k in ks]
    cats = [H.SC[k] for k in ks]
    for k in ks:
        d.at(f"scenarios.items.{k}.per_share", lambda q: de(q, 2), f"Wert je Aktie, {H.SC[k]}")
    pts = {ks.index("base"): "accent1"}
    if m["price"]:
        p = m["price"]["close"]
        pr = d.price()
        ab, un = sum(x > p for x in vals), sum(x < p for x in vals)
        d.title(f"Alle Werte liegen unter dem Kurs von {pr}" if un == len(vals) else f"Alle Werte liegen über dem Kurs von {pr}" if ab == len(vals) else f"Der Kurs von {pr} liegt zwischen den Szenarien")
        vals, cats = [*vals, p], [*cats, "Kurs"]
        pts[len(vals) - 1] = "accent2"
    else:
        d.title(f"Je nach Annahme ist eine Aktie {d.at(f'scenarios.items.{ks[0]}.per_share', eur(d, 1), 'kleinster Wert')} bis {d.at(f'scenarios.items.{ks[-1]}.per_share', eur(d, 1), 'größter Wert')} wert")
    c1 = L.Chart(("column", cats, [(f"{d.cur} je Aktie", vals, "accent3")], "#,##0.00", f"Wert je Aktie und Kurs in {d.cur}"), {"points": pts, "gap": 60}, f"Wert je Aktie, {d.cur}", 5)

    def line(k: str) -> str:
        q = f"scenarios.items.{k}."
        return f"**{H.SC[k]}:** Wachstum {d.at(q + 'drivers.g0', pct, f'Wachstum, {H.SC[k]}')}, Marge {d.at(q + 'drivers.margin', pct, f'Marge, {H.SC[k]}')}, Rendite {d.at(q + 'k', pct, f'geforderte Rendite, {H.SC[k]}')}"
    odd = len(ks) < 3 or not it["down"]["per_share"] <= it["base"]["per_share"] <= it["up"]["per_share"]
    L.arrange(d, [c1, L.Text([line(k) for k in ks] + ["**Achtung:** Die Szenarien liegen nicht in der erwarteten Reihenfolge oder sind unvollständig. Die Spanne ist hier nicht belastbar." if odd else "Wie wahrscheinlich ein Fall ist, sagt die Rechnung nicht."])])
    if len(ks) < 3:
        d.say("Für " + ", ".join(H.SC[k] for k in SCN if k not in ks) + " ergibt sich kein positiver Wert.")
    if m["scenarios"].get("weighted") is not None:
        d.say("Mit den Wahrscheinlichkeiten des Nutzers: " + d.at("scenarios.weighted", eur(d), "gewichteter Wert") + " je Aktie.")
    d.say("Die Treiber kommen aus der eigenen Geschichte des Unternehmens: Schnitt der letzten Jahre für die Basis, unteres und oberes Viertel für Vorsicht und Zuversicht.", "Rendite heißt hier: die geforderte Rendite, mit der künftiges Geld auf heute umgerechnet wird.")


DRV = {"margin": "die Marge", "g0": "das Wachstum im ersten Jahr", "beta": "die Schwankung zum Markt (Beta)", "mrp": "der Risikoaufschlag", "base_rate": "der sichere Zins", "growth": "das Wachstum auf Dauer"}
STEP = {"margin": ("2 Punkte", "Marge"), "g0": ("2 Punkte", "Wachstum im 1. Jahr"), "beta": ("0,2", "Beta"), "mrp": ("0,75 Punkte", "Risikoaufschlag"), "base_rate": ("0,5 Punkte", "Basiszins"), "growth": ("0,5 Punkte", "Wachstum auf Dauer")}


def sensitivity(d: Deck) -> None:
    m = d.m
    if m["type"] != "full" or not m.get("sensitivity") or not m.get("tornado"):
        return
    s, base = m["sensitivity"], m["scenarios"]["items"]["base"]
    d.new("table", "Was den Wert bewegt", P4)
    d.put(14, "Sensitivität")
    ti, top = max(enumerate(m["tornado"]), key=lambda x: x[1]["high"] - x[1]["low"])
    st = d.book(STEP[top["key"]][0], "Schrittweite", "Vereinbarung der Rechnung (planning.drivers_of_value)", None, "", "feste Schrittweite")
    d.title(f"Am stärksten zählt {DRV[top['key']]}: ± {st} ergeben {d.at(f'tornado.{ti}.low', lambda q: de(q, 1), 'kleiner Wert')} bis {d.at(f'tornado.{ti}.high', eur(d, 1), 'großer Wert')}")
    flat = [x for r in s["grid"] for x in r if x is not None]
    lo, hi = min(flat), max(flat)
    g_base = base["drivers"]["growth"]
    rows, shade, strong = [], {}, set()
    for i, (dk, r) in enumerate(zip(s["dk"], s["grid"])):
        row = [d.calc(base["k"] + dk, lambda q: pct(q, 2), "Zins der Zeile", "Zins Basis plus Schritt")]
        for j, x in enumerate(r):
            row.append(d.at(f"sensitivity.grid.{i}.{j}", lambda q: de(q, 1), f"Wert je Aktie bei {pct(base['k'] + dk, 2)} und {pct(s['gs'][j])}") if x is not None else "n. v.")
            if x is not None:
                shade[(i, j + 1)] = (x - lo) / (hi - lo) if hi > lo else .5
            if dk == 0 and abs(s["gs"][j] - g_base) < 1e-9:
                strong.add((i, j + 1))
        rows.append(row)
    head = ["Geforderte Rendite"] + [f"Wachstum {d.at(f'sensitivity.gs.{j}', pct, 'Wachstum auf Dauer, Spalte')}" for j in range(len(s["gs"]))]
    tab = L.Table(head, rows, [1.9] + [1.25] * len(s["gs"]), {"shade": shade, "strong_cells": strong, "align": ["l"] + ["c"] * len(s["gs"])}, cap=20)
    tor = sorted(enumerate(m["tornado"]), key=lambda x: -(x[1]["high"] - x[1]["low"]))[:4]
    steps = [(i, t) for i, t in tor]
    for _, t in steps:
        d.book(STEP[t["key"]][0], "Schrittweite", "Vereinbarung der Rechnung", None, "", "feste Schrittweite")
    for i, t in steps:
        d.at(f"tornado.{i}.low", lambda q: de(q, 1), f"ungünstig: {STEP[t['key']][1]}")
        d.at(f"tornado.{i}.high", lambda q: de(q, 1), f"günstig: {STEP[t['key']][1]}")
    L.arrange(d, [tab, L.Chart(("bar", [f"{STEP[t['key']][1]} ± {STEP[t['key']][0]}" for _, t in steps], [("ungünstig", [t["low"] for _, t in steps], "accent2"), ("günstig", [t["high"] for _, t in steps], "accent1")], "#,##0.0", "Wert je Aktie, eine Annahme geändert"), {"legend": True, "gap": 50, "size": 13}, f"Nur eine Annahme ändert sich, {d.cur} je Aktie", 5)])
    d.say(f"Tabelle: {d.cur} je Aktie. Je dunkler, desto höher. Fett: der Basisfall. Die Planung bleibt gleich.", "Lies die Spanne, nicht die zweite Nachkommastelle.")


def why(d: Deck) -> None:
    m, g = d.m, d.m.get("gap")
    if m["type"] != "full" or not g or abs(g["deviation"]) < 0.2:
        return
    d.new("table", "Abstand zum Kurs", P4)
    d.put(14, "Warum Wert und Kurs abweichen")
    if g.get("implied_margin") is not None:
        d.title(f"Für den heutigen Kurs müsste die Marge {d.at('gap.implied_margin', pct, 'nötige Marge')} statt {d.at('scenarios.items.base.drivers.margin', pct, 'Marge im Basisfall')} sein")
    elif g.get("implied_k") is not None:
        d.title(f"Für den heutigen Kurs dürften Anleger nur {d.at('gap.implied_k', pct, 'nötige Rendite')} statt {d.at('gap.k', pct, 'geforderte Rendite')} Rendite fordern")
    else:
        d.title("Keine einzelne Annahme erklärt den Abstand zum Kurs")
    none = "keine Lösung"
    def need(key: str, f=pct) -> str:
        return d.at(f"gap.{key}", f, f"nötig für den Kurs: {key}") if g.get(key) is not None else none
    q = "scenarios.items.base.drivers."
    rows = [["Marge", d.at(q + "margin", pct, "Marge im Basisfall"), need("implied_margin")], ["Umsatzwachstum im 1. Planjahr", d.at(q + "g0", pct, "Wachstum im Basisfall"), need("implied_g0")],
            ["Geforderte Rendite", d.at("gap.k", pct, "geforderte Rendite im Basisfall"), need("implied_k")], ["Wachstum auf Dauer", d.at(q + "growth", pct, "Wachstum auf Dauer im Basisfall"), need("implied_g")]]
    tab = L.Table(["Nur diese eine Annahme ändern", "Basisfall", "nötig für den Kurs"], rows, [4.0, 1.7, 2.2])
    d.price()
    if g["deviation"] < 0:
        tx = ["**Woran es liegen kann:**", "Anleger erwarten mehr oder längeres Wachstum.", "Die Rechnung zieht die Steuern des Anlegers ab. Viele Marktmodelle tun das nicht.", "Die Marge ist ein Wert aus der Vergangenheit. Geplante Verbesserungen fehlen."]
    else:
        tx = ["**Woran es liegen kann:**", "Der Markt erwartet niedrigere Gewinne als bisher.", "Steigende Zinsen oder Investitionen sind nicht eingerechnet.", "Ein Schnitt guter Jahre kann den Wert zu hoch zeigen."]
    L.arrange(d, [tab, L.Text(tx + ["Wer recht hat, kann die Rechnung nicht entscheiden."])])
    d.say("Die Tabelle ändert jeweils eine Annahme so lange, bis der Kurs herauskommt. Alle anderen bleiben gleich.", "„Keine Lösung“ heißt: In einem sinnvollen Bereich ergibt diese Annahme allein den Kurs nicht.")


def equity_value(d: Deck) -> None:
    m, e = d.m, d.m.get("equity_value")
    if m["type"] != "financial" or not e or not e.get("items"):
        return
    it = e["items"]
    ks = [k for k in SCN if it[k].get("idw")]
    if not ks:
        return
    d.new("chart", "Drei Szenarien", P4)
    d.put(14, "Wert aus Eigenkapital und Rendite, in Anlehnung an IDW S 1")
    sa, sb, sc = _capital_sources(d, e["base_rate"], e["beta"], e.get("faub"))
    vals, cats = [it[k]["idw"] for k in ks], [H.SC[k] for k in ks]
    for k in ks:
        d.at(f"equity_value.items.{k}.idw", lambda q: de(q, 2), f"Wert je Aktie, {H.SC[k]}")
    pts = {ks.index("base"): "accent1"} if "base" in ks else {}
    if m["price"]:
        p, pr = m["price"]["close"], d.price()
        un, ab = sum(x < p for x in vals), sum(x > p for x in vals)
        d.title(f"Alle Werte liegen unter dem Kurs von {pr}" if un == len(vals) else f"Alle Werte liegen über dem Kurs von {pr}" if ab == len(vals) else f"Der Kurs von {pr} liegt zwischen den Szenarien")
        vals, cats = [*vals, p], [*cats, "Kurs"]
        pts[len(vals) - 1] = "accent2"
    else:
        d.title("Was das Eigenkapital je Aktie wert ist")
    c1 = L.Chart(("column", cats, [(f"{d.cur} je Aktie", vals, "accent3")], "#,##0.00", f"Wert je Aktie und Kurs in {d.cur}"), {"points": pts, "gap": 60}, f"Wert je Aktie, {d.cur}", 5)
    tx = [f"**{H.SC[k]}:** Eigenkapitalrendite {d.at(f'equity_value.items.{k}.roe', pct, f'Eigenkapitalrendite, {H.SC[k]}', d.src_of('equity_parent', d.base))}" for k in ks]
    if len(ks) < 3:
        tx.append("Für " + ", ".join(H.SC[k] for k in SCN if k not in ks) + " ergibt sich kein positiver Wert.")
    tx.append(f"Geforderte Rendite nach Steuern: {d.at('equity_value.k_after', lambda q: pct(q, 2), 'geforderte Rendite nach Steuern', '; '.join(x for x in (sa, sb, sc) if x))}")
    if e.get("growth") is not None:
        tx.append(f"Das Eigenkapital wächst mit {d.at('equity_value.growth', pct, 'Wachstum des Eigenkapitals')} im Jahr.")
    L.arrange(d, [c1, L.Text(tx + ["Aufsichtsrechtliches Kapital ist nicht gesondert geprüft."])])
    d.say("Start ist das Eigenkapital der Aktionäre. Liegt die Rendite über der geforderten, sinkt sie in zehn Jahren dorthin. Liegt sie darunter, bleibt sie.", "Kein Gutachten eines Wirtschaftsprüfers.")


SHORT_NAME = {" AKTIENGESELLSCHAFT": "", " Aktiengesellschaft": "", " CORP": "", " & CO": "", " INC.": "", ", INC.": "", " CO": "", " Inc.": "", " N.V.": "", " plc": "", " AG": "", " SE": "", " Technologies": "", "Koninklijke ": ""}


SMALL = {"OF": "of", "AND": "and", "THE": "The", "FOR": "for", "AIR": "Air", "ELI": "Eli", "BIO": "Bio", "OIL": "Oil", "GAS": "Gas", "NEW": "New", "ONE": "One", "ICE": "Ice", "ART": "Art", "ALL": "All"}
LEGAL = re.compile(r"(?:[ ,]+(?:INC|PUBLIC LTD|INCORPORATED|CORP|CORPORATION|CO|COMPANY|LTD|LIMITED|PLC|LLC|LP|AG|SE|SA|NV|N\.V|S\.A|S\.P\.A|SPA|AB|ASA|OYJ|KGAA)\.?|\s*\([A-Z]{2}\)|\s*&)$", re.I)


def word(w: str, alone: bool) -> str:
    """One word of a name written in capitals: an abbreviation stays, everything else gets a capital first letter."""
    if w.isupper() and "-" in w:
        return "-".join(SMALL.get(x) or word(x, False) for x in w.split("-"))
    if w.isupper() and w.endswith("'S"):
        return w[:-2].title() + "'s"
    if not w.isupper() or not w.isalpha():
        return w
    if not alone and w in SMALL:
        return SMALL[w]
    if not re.search("[AEIOUY]", w) or len(w) == 4 and re.search("[^AEIOUY]{3}", w) or len(w) <= 3 and (alone or not re.fullmatch("[^AEIOU][AEIOU][^AEIOU]", w)):
        return w
    return w.title()


def brief(name: str) -> str:
    n = re.sub(r"\s*[/\\]\s*[A-Za-z]{2,3}[/\\]?$|/$", "", name).strip()
    while (cut := LEGAL.sub("", n)) != n and len(cut) > 1:
        n = cut
    for a, b in SHORT_NAME.items():
        if a.startswith(" ") and n.endswith(a):
            n = n[: -len(a)].rstrip(", ")
        elif not a.startswith(" "):
            n = n.replace(a, b)
    ws = n.split()
    n = " ".join(word(w, len(ws) == 1) for w in ws)
    return n if len(n) <= 28 else (n[:28].rsplit(" ", 1)[0] if " " in n[:28] else n[:27] + "…")


def peers(d: Deck) -> None:
    m, pe = d.m, (d.m.get("peers") or (d.m.get("equity_value") or {}).get("peers"))
    where = "peers" if d.m.get("peers") else "equity_value.peers"
    rows = [(i, r) for i, r in enumerate((pe or {}).get("rows") or []) if r.get("pe") and 0 < r["pe"] < 150]
    b = d.base
    if len(rows) < 4 or not b or not m["price"] or not m["shares"]:
        return
    label = "Open Company Facts: gespeicherte Abschlüsse und Kurse der Vergleichsunternehmen"
    ni = d.v("net_income_parent", b)
    d.new("chart", "Vergleichsfirmen", P3)
    d.put(14, "Vergleich mit anderen Firmen")
    src = d.source("peers", label)
    agg = (pe.get("agg") or {}).get("pe")
    own = m["price"]["close"] * m["shares"] / ni if ni and ni > 0 else None
    for i, r in rows:
        d.at(f"{where}.rows.{i}.pe", lambda q: de(q, 1), f"Kurs-Gewinn-Verhältnis {r['name']} ({r['year']}, Kurs vom {r.get('price_date') or 'n. v.'})", src)
    cats, vals = [brief(r["name"]) for _, r in sorted(rows, key=lambda x: x[1]["pe"])], sorted(r["pe"] for _, r in rows)
    pts = {}
    if own:
        d.price()
        o = d.calc(own, lambda q: de(q, 1), "Kurs-Gewinn-Verhältnis, eigenes", f"Kurs mal Aktien / Gewinn der Aktionäre {b}", d.src_of("net_income_parent", b))
        j = sum(x < own for x in vals)
        cats.insert(j, brief(d.name))
        vals.insert(j, own)
        pts = {j: "accent2"}
        mid = sorted(r["pe"] for _, r in rows)
        med = agg["median"] if agg else (mid[(len(mid) - 1) // 2] + mid[len(mid) // 2]) / 2
        md = d.at(f"{where}.agg.pe.median", lambda q: de(q, 1), "mittleres Kurs-Gewinn-Verhältnis der Gruppe", src) if agg else d.calc(med, lambda q: de(q, 1), "Median der gezeigten Firmen", "Median")
        d.title(f"Die Börse zahlt das {o}-Fache des Gewinns, bei Vergleichsfirmen im Mittel das {md}-Fache")
    else:
        d.title("Wie viel die Börse bei Vergleichsfirmen für den Gewinn zahlt")
    c1 = L.Chart(("bar", cats, [("Kurs geteilt durch Gewinn je Aktie", vals, "accent3")], "0.0", "Kurs-Gewinn-Verhältnis"), {"points": pts, "gap": 35, "size": 13}, "Kurs geteilt durch Gewinn je Aktie", 9)
    mr = [(i, r) for i, r in enumerate(pe["rows"]) if r.get("margin") is not None]
    c2 = None
    if len(mr) >= 4:
        for i, r in mr:
            d.book(pct(r["margin"]), f"EBIT-Marge {r['name']} ({r['year']})", src, r["margin"], f"{where}.rows.{i}.margin")
        ms = sorted(((brief(r["name"]), r["margin"], "") for _, r in mr), key=lambda q: q[1])
        eb, rv = d.v("ebit", b), d.v("revenue", b)
        if eb is not None and rv and m["type"] != "financial":
            d.calc(eb / rv, pct, f"EBIT-Marge {b}", f"EBIT {b} / Umsatz {b}", d.src_of("ebit", b))
            ms = sorted([*ms, (brief(d.name), eb / rv, "x")], key=lambda q: q[1])
        c2 = L.Chart(("bar", [q[0] for q in ms], [("EBIT-Marge", [q[1] * 100 for q in ms], "accent3")], '0.0" %"', "EBIT-Marge im Vergleich"), {"points": {j: "accent2" for j, q in enumerate(ms) if q[2]}, "gap": 35, "size": 13}, "EBIT-Marge", 9)
    tx = []
    for k, word in (("pe", "Gewinn"), ("pb", "Eigenkapital"), ("ev_ebit", "Ergebnis vor Zinsen und Steuern")):
        a = (pe.get("agg") or {}).get(k)
        if a:
            tx.append(f"**Nach {word}:** ergibt {d.at(f'{where}.agg.{k}.per_share', eur(d, 1), f'Wert je Aktie aus Vergleich, {k}', src)} je Aktie ({d.at(f'{where}.agg.{k}.n', str, 'Zahl der Firmen', src)} Firmen)")
    dcf = (m.get("market_view") or {}).get("dcf")
    if dcf:
        kp = d.source("kpmg", "KPMG, Kapitalkostenstudie 2024 (Erhebung 2023/2024), mittleres nachhaltiges Wachstum")
        tx.append(f"**Marktsicht ohne Steuern des Anlegers:** {d.at('market_view.dcf.per_share', eur(d, 1), 'Wert je Aktie, Marktsicht', kp)}")
    L.arrange(d, [c1, c2, L.Text(tx + ["Vergleiche zeigen Preise, keine Werte. Niemand hat geprüft, ob die Firmen passen."], cap=20, floor=13)])
    d.say(f"Gruppe: {pe.get('basis') or ''}. {V.peer_notes(pe)}".strip(), "Gezeigt ist der Kurs geteilt durch den Gewinn je Aktie. Der Mittelwert ist der Median; stark auseinanderliegende Vielfache nutzt die Rechnung nicht.", "Die Vergleichswerte ändern den Ertragswert nicht.")


def signals(d: Deck) -> None:
    """Strengths and risks: figure, comparison, small chart, reason. The most important three of each side."""
    from app.report_pdf.findings import by_side
    plus, minus = by_side(d.m)
    if not plus and not minus:
        return
    d.new("free", "Stärken und Risiken", P5)
    d.put(14, "Stärken und Risiken, geordnet nach Gewicht")
    a, c = len(plus), len(minus)
    d.book(f"{a} {c}", "Zahl der Punkte", "Zählung")
    d.title(f"{'Kein Vergleich spricht' if not a else 'Ein Vergleich spricht' if a == 1 else f'{a} Vergleiche sprechen'} dafür, {'keiner' if not c else 'einer' if c == 1 else c} dagegen")
    x, y, w, h = d.area()
    cw, n = (w - .5) / 2, max(2, min(3, max(a, c)))
    same = 18      # one type size for all findings of the slide
    while same > 11 and any(L.fit.height([(f["text"], same, True), (f["why"], same, False)], T.BODY, (cw - 2.15) * 72) > ((h - .5) / n - .12) * 72 for f in [*plus[:n], *minus[:n]]):
        same -= 1
    for k, (side, head, colour, none) in enumerate(((plus, "Was dafür spricht", "accent1", "Kein Vergleich fällt deutlich zugunsten des Unternehmens aus."), (minus, "Was dagegen spricht", "accent2", "Kein Vergleich fällt deutlich gegen das Unternehmen aus."))):
        cx = x + k * (cw + .5)
        d.box(cx, y, cw, .4, head, 20, colour, bold=True)
        if not side:
            d.box(cx, y + .5, cw, 1.4, none, 20, "tx1")
            d.band((cx, y + 1.95, cw, h - 1.95))
            continue
        step = (h - .5) / n
        for i, f in enumerate(side[:n]):
            cy = y + .5 + i * step
            src = "; ".join(dict.fromkeys(d.src_of(q, d.base) for q in f["codes"] if d.v(q, d.base) is not None)) or "eigene Berechnung"
            d.book(f"{f['text']} {f['value_text']} {f['bench_text']} {f['label']} {f['bench_label']}", f["title"], src, f["value"], "", "Vergleich nach fester Regel (app.report_pdf.findings)")
            d.book(f["bench_text"], f"Vergleichswert: {f['bench_label']}", "eigene Berechnung", f["bench"])
            mul = 100 if f["value_text"].endswith("%") else 1
            dig = len(f["value_text"].split(",")[1].split(" ")[0].split("-")[0]) if "," in f["value_text"] else 0
            fmt = ("0." + "0" * dig if dig else "0") + ('"%"' if mul == 100 else "")
            d.chart("column", [f["label"], f["bench_label"]], [(f["title"], [f["value"] * mul, f["bench"] * mul], "accent3")], fmt, f["title"], idx=None, rect=(cx, cy, 2.0, step - .12), points={0: colour}, gap=45, size=10)
            d.box(cx + 2.15, cy, cw - 2.15, step - .12, [f"**{f['text']}**", f["why"]], same, "tx1", floor=11, name=f"Befund {k}{i}")
        if len(side) < n:      # the shorter side says so and leaves its place to a strip
            cy = y + .5 + len(side) * step
            d.box(cx, cy, cw, .34, "Weitere deutliche Vergleiche gibt es auf dieser Seite nicht.", 14, "accent6", floor=10)
            d.band((cx, cy + .42, cw, y + h - cy - .42))
    d.say("Jeder Punkt vergleicht zwei Zahlen: mit der eigenen Geschichte, mit Vergleichsfirmen oder mit einer Schwelle. Unter fünf Prozent Abstand steht hier nichts.", "Über Produkte, Kunden und Führung sagen die Zahlen nichts.")
    for f in [*plus[n:], *minus[n:]]:
        d.say(f"Weiterer Punkt ({'dafür' if f['side'] == 'plus' else 'dagegen'}): {f['text']} {f['why']}")


def missing(d: Deck) -> None:
    """Data quality panel: what is there, what is missing, what that does to the value. Rows that other chapters fill are left out."""
    m, c, b = d.m, X.content(d.m), d.base
    ch2 = {s["key"]: s for ch in (c or {}).get("chapters", []) if ch["no"] == 2 for s in ch["sections"]}
    have = {k for k, s in ch2.items() if any(q["kind"] in ("quotes", "list") for q in s["blocks"])}
    ok, part, no = "da", "teilweise", "fehlt"
    yrs = len(m["years"] or [])
    rows: list[tuple[str, str, str]] = []
    rows.append(("Umsatz und Ergebnis", ok if yrs >= 5 else part if yrs >= 2 else no, f"{yrs} Geschäftsjahre gespeichert. " + ("Genug für eine Fortschreibung." if yrs >= 5 else "Kurze Geschichte, die Planung ist unsicher." if yrs >= 2 else "Ohne sie gibt es keine Planung und keinen Wert.")))
    full = m["type"] == "full"
    if m["type"] != "financial":
        got = b and d.v("operating_cash_flow", b) is not None and d.v("capex", b) is not None
        rows.append(("Geldfluss", ok if got else part if b and d.v("operating_cash_flow", b) is not None else no, "Zeigt, ob der Gewinn als Geld ankommt." if got else "Investitionen fehlen. Der Kapitalbedarf ist nur angenähert." if b and d.v("operating_cash_flow", b) is not None else "Ob Gewinn als Geld ankommt, ist nicht prüfbar."))
        rows.append(("Schulden", ok if m.get("net_debt") is not None else no, "Vergleiche mit Unternehmenswert sind möglich." if m.get("net_debt") is not None else "Vergleiche mit Unternehmenswert entfallen. Das Finanzrisiko ist nicht sicher messbar."))
    else:
        rows.append(("Aufsichtsrechtliches Kapital", no, "Stille Reserven und Kapitalregeln sind nicht gesondert geprüft. Der Wert kann zu hoch oder zu niedrig sein."))
    rows.append(("Aktienzahl", ok if m["shares"] else no, "Grundlage für den Wert je Aktie." if m["shares"] else "Ohne sie gibt es keinen Wert je Aktie."))
    rows.append(("Kurs", ok if m["price"] else no, "Wert und Kurs lassen sich vergleichen." if m["price"] else H.PRICE_ISSUES.get(m["price_issue"] or "", "Kein nutzbarer Kurs.")))
    n_peers = len(((m.get("peers") or (m.get("equity_value") or {}).get("peers") or {}).get("rows")) or [])
    rows.append(("Vergleichsfirmen", ok if n_peers >= 6 else part if n_peers >= 4 else no, f"{n_peers} Firmen, automatisch gewählt. Ob sie passen, hat niemand geprüft." if n_peers else "Ohne sie fehlt die Gegenprobe am Markt."))
    rows.append(("Umsatz nach Teilbereichen", ok if m.get("segments") else no, "Ein großer Bereich ist als Risiko sichtbar." if m.get("segments") else "Klumpen im Geschäft bleiben unsichtbar."))
    if full:
        rows.append(("Prognose oder Konsens", ok if m.get("outlook") else no, "Bestimmt das erste Planjahr." if m.get("outlook") else "Das erste Planjahr folgt allein der Vergangenheit."))
        if "non_operating" in m["limits"]:
            rows.append(("Beteiligungen, freie Immobilien", no, "Nicht angesetzt. Der Wert kann dadurch zu niedrig sein."))
    for key, name, eff in (("news", "Nachrichten", "Neues nach dem Bericht ist nicht berücksichtigt."), ("rules", "Regulierung", "Neue Regeln können den Wert ändern, sind aber nicht eingebaut.")):
        if key not in have:
            rows.append((name, no, eff))
    if not have - {"news", "rules", "hypotheses_check"}:
        rows.append(("Texte zu Markt, Strategie, Führung", no, "Das Urteil stützt sich allein auf Zahlen."))
    if not c:
        rows.append(("Hypothesen und Investment Case", no, "Dieser Teil ist noch nicht verfügbar."))
    for q in m["missing"][:3]:
        t = H.MISSING.get(q, q)
        rows.append(("Für die Bewertung", no, f"{t[:1].upper()}{t[1:]}. Deshalb gibt es keinen Wert."))
    rows.append(("Gespräch mit dem Unternehmen", no, "Niemand hat die Planung geprüft."))
    if not any(r[1] != ok for r in rows):
        return
    rows = rows if len(rows) <= 11 else [r for r in rows if r[1] != ok][:11]
    d.new("wide", "Was da ist und was fehlt", P5)
    d.put(14, "Datenlage")
    bad = sum(r[1] == no for r in rows)
    for r in rows:
        d.book(" ".join(r), f"Datenlage: {r[0]}", "Zählung in den gespeicherten Daten (Open Company Facts)")
    d.book(f"{bad} {len(rows)}", "Zahl der Lücken", "Zählung")
    d.title(f"{bad if bad != 1 else 'Eine'} von {len(rows)} Angaben {'fehlen' if bad != 1 else 'fehlt'}, hier steht, was das bewirkt")
    L.arrange(d, [L.Table(["Angabe", "Stand", "Wirkung auf den Wert"], [list(r) for r in rows], [3.2, 1.3, 7.4], {"align": ["l", "l", "l"], "strong_cells": {(i, 1) for i, r in enumerate(rows) if r[1] == no}}, cap=19, limits=[None, None, 150])], band=False)
    for g in (c or {}).get("gaps", []):
        d.say(f"Lücke: {g}")
    d.say("Fehlende Angaben werden genannt und nicht geschätzt.")
    for q in m["limits"]:
        if q in H.LIMITS:
            d.say(H.LIMITS[q])


def source_slides(d: Deck) -> None:
    d.finish()
    items = d.sources
    if not items:
        c = d.m["company"]
        d.source("master", f"Open Company Facts, Stammdaten (Name, Land, Branche). Zu {d.name} ist kein Bericht mit Zahlen gespeichert", c.get("homepage_url") or "")
    per = max(13 if len(items) <= 13 else 15 if d.short and len(items) <= 15 else 9, -(-len(items) // 2) if d.short else 0)
    parts = [items[i:i + per] for i in range(0, len(items), per)] or [[]]
    for k, part in enumerate(parts):
        d.new("wide", "Quellen" if k == 0 else "", BEL)
        d.put(14, "Quellen" if k == 0 else "Quellen, Fortsetzung")
        d.title("Woher die Zahlen stammen")
        rows, links = [], {}
        for j, s in enumerate(part):
            n = k * per + j + 1
            pg = ", ".join(map(str, sorted(s["pages"])))
            rows.append([f"[{n}]", s["text"], pg or "–"])
            d.book(" ".join(rows[-1]), f"Quelle {n}", s["url"] or s["text"])
            if s["url"].startswith("http"):
                links[(j, 1)] = s["url"]
        if rows:
            L.arrange(d, [L.Table(["Nr.", "Quelle", "Seiten"], rows, [0.7, 8.9, 2.3], {"links": links, "align": ["l", "l", "l"]}, cap=18, floor=10)])
        d.say("Seiten sind Seiten der PDF-Datei. Die Titel sind verlinkt.", "Zahlen wurden automatisch aus den Berichten gelesen; einzelne Lesefehler sind möglich. Maßgeblich ist das Original.")


def credits(d: Deck) -> None:
    d.new("wide", "Bildnachweis", BEL)
    d.put(14, "Bildnachweis")
    real = [(p, n) for p, n in d.used if p.get("kind") != "art"]
    d.title("Die Bilder sind frei lizenziert und beschnitten" if real else "Alle Formen sind von PowerPoint gezeichnet")
    rows, links = [], {}
    art = [n for p, n in d.used if p.get("kind") == "art"]
    merged: list[tuple[dict, str]] = []
    for p, n in [x for x in d.used if x[0].get("kind") != "art"]:
        at = next((i for i, (q, _) in enumerate(merged) if q["title"] == p["title"]), None)
        if at is None:
            merged.append((p, str(n)))
        else:
            merged[at] = (p, f"{merged[at][1]}, {n}")
    for j, (p, n) in enumerate(merged + ([({"kind": "art"}, art[0])] if art else [])):
        if p.get("kind") == "art":
            rows.append([", ".join(map(str, dict.fromkeys(art))), "Eigene Formen, keine fremden Rechte", "–", "–"])
        else:
            rows.append([str(n), f"„{p['title']}“", p["author"], f"{p['licence']}, beschnitten"])
            links[(j, 1)] = p["page_url"]
            if p.get("licence_url"):
                links[(j, 3)] = p["licence_url"]
        d.book(" ".join(rows[-1]), f"Bild auf Folie {n}", p.get("page_url") or "eigene Grafik")
    rows.append(["", "Schriften: Cambria und Calibri, Teil von Office, nicht eingebettet", "", ""])
    if real:
        rows.append(["", "Symbolbilder. Sie zeigen weder Produkte noch Standorte des Unternehmens. Bilder unter CC BY-SA bleiben auch beschnitten unter CC BY-SA.", "", ""])
    L.arrange(d, [L.Table(["Folie", "Bild", "Urheber", "Lizenz"], rows, [2.2, 4.9, 2.4, 2.4], {"links": links, "align": ["l"] * 4}, cap=18, floor=10)])
    d.say(*[f"Folie {n}: „{p['title']}“, {p['author']}, {p['licence']} {p.get('licence_url') or ''}, beschnitten auf 16:9 und links abgedunkelt. {p['page_url']}" for p, n in real])


def closing(d: Deck) -> None:
    d.new("divider", "Wichtige Hinweise", BEL)
    d.picture()
    d.put(14, "Wichtige Hinweise")
    d.title("Nur für Forschung und private Nutzung")
    tail = "Die Wertermittlung ist an IDW S 1 angelehnt und kein Gutachten eines Wirtschaftsprüfers." if d.m["type"] != "short" else "Diese Präsentation nennt keinen Unternehmenswert. Sie ist kein Gutachten."
    d.put(15, f"Keine Anlageberatung. Kein Angebot. {tail} Kurse dürfen nicht weitergegeben werden.")
    d.close_up()
    d.say("Wer nach dieser Präsentation handelt, tut das auf eigenes Risiko.", "Kurse stammen aus einer Quelle, die nur private Nutzung erlaubt. Die Präsentation deshalb nicht weiterverbreiten.", "Alle Sätze folgen aus Zahlen und festen Regeln. Kein Sprachmodell schreibt beim Erzeugen mit.")


def growth_profit(d: Deck) -> None:
    """Revenue and margin on one slide."""
    m, b = d.m, d.base
    if m["type"] == "financial" or not b:
        return
    ys = [y for y in (m["years"] or [])[-6:] if d.v("revenue", y)]
    code = "ebit" if d.v("ebit", b) is not None else "profit_before_tax"
    mg = {y: d.v(code, y) / d.v("revenue", y) for y in ys if d.v(code, y) is not None}
    if len(ys) < 3 or len(mg) < 3 or b not in mg:
        growth(d)
        profit(d)
        return
    d.new("free", "Wachstum und Ertragskraft", P3)
    d.put(14, "Wachstum und Ertragskraft")
    g = moved(d.v("revenue", ys[-2]), d.v("revenue", b))
    now = d.fig("revenue", b)
    for y in ys:
        d.fig("revenue", y, False)
    for y, q in mg.items():
        d.calc(q, pct, f"Marge {y}", f"Ergebnis {y} / Umsatz {y}", d.src_of(code, y))
    d.title(f"Der Umsatz {verb(g)}{' bei' if abs(g) < .005 else ' um ' + d.calc(abs(g), pct, f'Umsatzänderung {b}', f'Umsatz {b} / Umsatz {b - 1} − 1') + ' auf'} {now}, die Marge liegt bei {pct(mg[b])}")
    ud, uw = d.unit(["revenue"], ys)
    L.arrange(d, [L.Chart(("column", [str(y) for y in ys], [("Umsatz", [d.v("revenue", y) / ud for y in ys], "accent3")], "#,##0", "Umsatz"), {"points": {len(ys) - 1: "accent1"}}, f"Umsatz, {uw} {d.cur}", len(ys)),
                  L.Chart(("line", [str(y) for y in mg], [("Marge", [q * 100 for q in mg.values()], "accent2")], '0.0" %"', "Marge"), {}, "Ergebnis vor Zinsen und Steuern je Umsatz" if code == "ebit" else "Ergebnis vor Steuern je Umsatz", len(mg))], band=False)
    d.say("Warum ein Jahr stark oder schwach war, steht nicht in den gespeicherten Zahlen.")


LIMIT = 20


def short_deck(d: Deck) -> None:
    """The standard: five parts, only the strongest content of each, at most twenty slides."""
    m = d.m
    has_value = m["type"] == "full" or bool((m.get("equity_value") or {}).get("items"))
    cover(d)
    toc(d)
    key_statement(d)
    if not X.content(m):
        numbers(d)
    X.hypotheses(d, P1)
    divider(d, f"Teil zwei: {X.PARTS[1][1]}", "Was hinter den Zahlen steht", "Geschäft, Markt, Führung und Regeln, soweit Belege gespeichert sind.", P2)
    X.qualitative(d, P2, 1)
    if m["base"]:
        n = len(d.items)
        growth_profit(d)
        cash(d)
        roe(d)
        peers(d)
        if len(d.items) == n:
            numbers(d)
    divider(d, f"Teil vier: {X.PARTS[3][1]}", "Was ist eine Aktie wert?" if has_value else "Plan und Wert", "Ein Plan nach festen Regeln, drei Szenarien und ein Kurs." if has_value else "Ein Wert wird nur genannt, wenn die Angaben dafür reichen.", P4)
    X.plan_tables(d, P4)
    value(d)
    scenarios(d)
    equity_value(d)
    n = len(d.items)
    why(d)
    if len(d.items) == n:
        sensitivity(d)
    X.scorecard(d, P5)
    X.case(d, P5)
    if not X.content(m):
        signals(d)
        missing(d)
    source_slides(d)
    d.used.append((d.pics[d.shown % len(d.pics)] if d.pics else {"kind": "art"}, len(d.items) + 2))
    credits(d)
    d.used = d.used[:-1]
    closing(d)


def make(model: dict, pics: list[dict], out: Path, long: bool = False) -> dict:
    """Build and save. `model` is the dictionary of report_pdf.data.build that the PDF is printed from: both show the same numbers."""
    m = normal(model)
    d = Deck(m, pics)
    d.short = not long
    d.prs.core_properties.title = f"{d.name}: Investmentpräsentation"
    d.prs.core_properties.author = "Open Company Facts"
    d.prs.core_properties.last_modified_by = "Open Company Facts"
    d.prs.core_properties.subject = NOTICE
    d.prs.core_properties.comments = "Erstellt mit Open Company Facts aus gespeicherten Geschäftsberichten und Kursen."
    d.prs.core_properties.language = "de-DE"
    if d.short:
        short_deck(d)
        return close(d, out)
    cover(d)
    toc(d)

    def part(n: int, head: str, sub: str) -> None:
        divider(d, f"Teil {('eins', 'zwei', 'drei', 'vier', 'fünf')[n - 1]}: {X.PARTS[n - 1][1]}", head, sub, X.PARTS[n - 1][0])

    part(1, "Was wir glauben, und wie wir es prüfen", "Das Unternehmen in Zahlen und die Annahmen, an denen sein Wert hängt.")
    key_statement(d)
    numbers(d)
    X.hypotheses(d, P1)
    part(2, "Was hinter den Zahlen steht", "Geschäft, Markt, Führung und Regeln, soweit Belege gespeichert sind.")
    X.qualitative(d, P2)
    X.evidence(d, P2)
    part(3, "Was das Kapital verdient" if m["type"] == "financial" else "Wo das Geld verdient wird", "Wachstum, Gewinn, Geld und Bilanz aus den Berichten.")
    growth(d)
    profit(d)
    cash(d)
    roe(d)
    X.ratios(d, P3)
    peers(d)
    X.check_numbers(d, P3)
    if d.items[-1]["key"] == "divider":
        X.later(d, "Quantitative Analyse", "Geschäftszahlen", ["Es sind keine nutzbaren Geschäftszahlen gespeichert."], P3, "Geschäftszahlen")
    has_value = m["type"] == "full" or bool((m.get("equity_value") or {}).get("items"))
    part(4, "Was ist eine Aktie wert?" if has_value else "Plan und Wert", "Ein Plan nach festen Regeln, drei Szenarien und ein Kurs." if has_value else "Ein Wert wird nur genannt, wenn die Angaben dafür reichen.")
    X.plan_tables(d, P4)
    value(d)
    scenarios(d)
    equity_value(d)
    sensitivity(d)
    why(d)
    part(5, "Was am Ende bleibt", "Was die Annahmen wert waren, was dafür und was dagegen spricht.")
    X.scorecard(d, P5)
    X.case(d, P5)
    signals(d)
    missing(d)
    source_slides(d)
    d.used.append((d.pics[d.shown % len(d.pics)] if d.pics else {"kind": "art"}, len(d.items) + 2))      # the closing slide, announced in the credits
    credits(d)
    d.used = d.used[:-1]
    closing(d)
    return close(d, out)


def close(d: Deck, out: Path) -> dict:
    m = d.m
    d.finish()
    fill_toc(d)
    d.sections()
    out.parent.mkdir(parents=True, exist_ok=True)
    size = package.save(d.prs, out, m["date"])
    return {"long": not d.short, "slides": len(d.items), "bytes": size, "type": m["type"], "ledger": d.ledger, "sources": [{**s, "pages": sorted(s["pages"])} for s in d.sources]}
