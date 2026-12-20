"""Slides for the five-part structure, read from the shared content object (app.report_content, schema 1.x, model["content"]) that also
feeds the PDF: same order, numbers and sources. Nothing is calculated or written here. Where the object or a part of it is missing, the
slide says "noch nicht verfügbar"; no text takes its place. Texts come as printed and are only shortened at a word, marked with "…"."""
from __future__ import annotations

import re

from app.report_pptx import layout as L
from app.report_pptx.deck import Deck

PARTS = [("Überblick", "Unternehmensüberblick und Hypothesen"), ("Qualitativ", "Qualitative Unternehmensanalyse"), ("Quantitativ", "Quantitative Unternehmensanalyse"),
         ("Plan und Wert", "Business-Planung und Unternehmensbewertung"), ("Ergebnis", "Ergebnis und Investment Case")]
PASSAGE = "quote"      # only wording from a report stands in quotation marks; facts of the database do not
LATER = "Noch nicht verfügbar"
WORDS = {3: "Drei", 4: "Vier", 5: "Fünf"}
ORIGIN = {"Regel": "nach festen Regeln gebildet"}


def short(t: str | None, n: int) -> str:
    t = re.sub(r"\s+", " ", t or "").strip()
    if len(t) <= n:
        return t
    cut = t[:n].rsplit(" ", 1)[0].rstrip(" ,;:-–(„")
    return cut + " …"


def content(m: dict) -> dict | None:
    c = m.get("content")
    return c if c and str(c.get("schema", "")).split(".")[0] == "1" else None


def section(c: dict, no: int, key: str) -> dict | None:
    return next((s for ch in c["chapters"] if ch["no"] == no for s in ch["sections"] if s["key"] == key), None)


def block(s: dict | None, kind: str) -> dict | None:
    return next((b for b in (s or {}).get("blocks", []) if b["kind"] == kind), None)


def english(d: Deck, text: str, item: dict) -> None:
    """Remember a quote in English: PowerPoint then checks it as English."""
    if item.get("lang") == "en":
        d.english.add(re.sub(r"\s+", " ", text).strip())


def refs(d: Deck, rs: list | None) -> str:
    """Source numbers of the deck for references of the content object."""
    by = {s["id"]: s for s in content(d.m)["sources"]}
    out = []
    for r in rs or []:
        s = by.get(r.get("s"))
        if s:
            out.append(d.source(s["key"], s["text"], s.get("url") or "", r.get("p")))
    return "; ".join(out)


def say(d: Deck, text: str, label: str, rs: list | None = None) -> str:
    """Text of the content object, booked so that its numbers count as sourced."""
    return d.book(text, label, refs(d, rs) or "gemeinsamer Inhalt von Bericht und Präsentation (app.report_content), eigene Berechnung", text, "", "")


def table(d: Deck, head: list[str], rows: list[list[str]], widths: list[float], cap: list[int | None] | None = None, band: bool | None = None, extra: list | None = None, **kw) -> None:
    """A table on the whole area; text columns are shortened step by step, then the last rows go."""
    kw.pop("size", None), kw.pop("pad", None)
    floor = kw.pop("floor", 12)
    for n in range(len(rows), 0, -1):
        try:
            L.arrange(d, [L.Table(head, rows[:n], widths, kw, limits=cap, floor=floor, cap=22), *(extra or [])], band)
            return
        except OverflowError:
            continue


def columns(d: Deck, left: tuple[str, list[str]], right: tuple[str, list[str]]) -> None:
    """Two lists side by side, as large as they fit; a strip joins when they are short. An empty side gives its place to the other."""
    L.arrange(d, [L.Text(list(p), head=h, colour=c, floor=13) for (h, p), c in ((left, "accent1"), (right, "accent2")) if p])


def later(d: Deck, kick: str, what: str, why: list[str], group: str, toc: str) -> None:
    """A part without content: the message goes onto the part's own picture slide instead of an empty slide."""
    last = d.items[-1]
    if last["key"] == "divider" and last["group"] == group:
        d.s, d.key = last["slide"], "divider"
        ph = d.ph(15)
        ph.text_frame.clear()
        text = f"{what}: noch nicht verfügbar. " + " ".join(short(x, 150) for x in why[:1])
        d.book(text, "Hinweistext", "gemeinsamer Inhalt, Lücken", None, "", "Regeltext")
        d.put(15, text, floor=12)
        d.say("Dieser Teil ist für dieses Unternehmen noch nicht gefüllt. Es steht kein erfundener Text an seiner Stelle.")
        return
    d.said.append(f"{what}: noch nicht verfügbar. {' '.join(why)}")


def hypotheses(d: Deck, group: str) -> None:
    c = content(d.m)
    hs = (c or {}).get("hypotheses") or []
    if not hs:
        later(d, "Hypothesen", "Prüfbare Annahmen", ["Die Hypothesen kommen aus dem gemeinsamen Inhalt von Bericht und Präsentation."], group, "Hypothesen")
        return
    d.new("wide", "Hypothesen", group)
    ai = any("KI" in h["origin"] for h in hs)
    d.put(14, "Hypothesen, " + ("KI-Text, an Belege gebunden und geprüft" if ai else "nach festen Regeln gebildet"))
    d.title(f"{WORDS.get(len(hs), str(len(hs)))} Annahmen entscheiden, was das Unternehmen wert ist")
    rows = []
    for h in hs:
        for x, lab in ((h["id"], "Nummer"), (h["statement"], "Annahme"), (h["driver_text"], "Hebel"), (f"{h['measure_text']} {h['threshold_text']}", "Prüfung"), (h["horizon"], "Zeitraum"), (h["refuted_text"], "widerlegt")):
            say(d, f"{x}", f"{h['id']} {lab}", h.get("refs"))
        say(d, h["why"], f"{h['id']} Begründung")
        rows.append([h["id"], h["statement"], h["why"], f"{h['measure_text']}: {h['threshold_text']}", h["refuted_text"], h["horizon"]])
        d.say(f"{h['id']}: {h['statement']} Warum das zählt: {h['why']} Rechnung: {h.get('formula') or 'keine'}. Herkunft: {h['origin']}.")
    if d.short:
        table(d, ["", "Annahme", "gestützt, wenn"], [[r[0], r[1], r[3]] for r in rows], [.7, 6.6, 3.6], [None, 120, 60], align=["l"] * 3, floor=14)
        return
    table(d, ["Nr.", "Annahme", "Warum das für den Wert zählt", "gestützt, wenn", "widerlegt, wenn", "Zeitraum"], rows, [.65, 3.4, 3.2, 2.1, 1.75, 1.05], [None, 150, 130, 60, 60, 24], size=15, align=["l"] * 6, pad=.07)


def evidence(d: Deck, group: str) -> None:
    c = content(d.m)
    hs = (c or {}).get("hypotheses") or []
    if not any(h["evidence_for"] or h["evidence_against"] for h in hs):
        return
    d.new("wide", "Belege zu den Hypothesen", group)
    d.put(14, "Was die Texte zu den Hypothesen sagen")
    d.title("Die Berichte liefern Hinweise, der Status folgt allein aus Zahlen")
    rows = []
    for h in hs:
        cells = []
        for side in ("evidence_for", "evidence_against"):
            e = (h[side] or [None])[0]
            if e:
                r = refs(d, e["refs"][:1])
                no = re.match(r"\[\d+\]", r)
                english(d, e["text"], e)
                t = short(say(d, e["text"], f"{h['id']} Auszug", e["refs"][:1]), 150)
                cells.append(f"{f'„{t}“' if e.get('kind') == PASSAGE else t} {no.group(0) if no else ''}".strip())
                say(d, no.group(0) if no else "", "Quelle", e["refs"][:1])
            else:
                cells.append("kein Auszug gespeichert")
        say(d, h["id"], "Nummer")
        say(d, h["statement"], "Annahme")
        rows.append([h["id"], h["statement"], *cells])
    table(d, ["Nr.", "Annahme", "Thema spricht dafür", "Thema spricht dagegen"], rows, [.6, 3.0, 4.1, 4.1], [None, 90, 165, 165], size=13, align=["l"] * 4, pad=.06)
    d.say("Die Auszüge sind nach Thema zugeordnet, nicht nach Urteil. Auszüge stehen in der Sprache des Berichts.")


def qualitative(d: Deck, group: str, limit: int = 3) -> None:
    c = content(d.m)
    ch = next((x for x in (c or {}).get("chapters", []) if x["no"] == 2), None)
    got = []
    for s in (ch or {}).get("sections", []):
        if s["key"] == "hypotheses_check":
            continue
        lines = []
        for b in s["blocks"]:
            if b["kind"] == "text" and b.get("tag") != "gap":
                lines.append((b["text"], b.get("refs"), b.get("tag") or "", False))
            elif b["kind"] == "list":
                lines += [(i["text"], i.get("refs"), "", False) for i in b["items"][:2]]
            elif b["kind"] == "quotes":
                for i in b["items"][:1]:
                    english(d, i["text"], i)
                lines += [(i["text"], i.get("refs"), "laut Unternehmen" if i.get("claim") else "", i.get("kind") == PASSAGE) for i in b["items"][:1]]
        if lines:
            got.append((s["title"], lines[:3]))
    if not got:
        why = list((ch or {}).get("gaps") or []) or ["Die qualitative Analyse ist für dieses Unternehmen noch nicht erstellt."]
        later(d, "Qualitative Analyse", "Markt, Strategie, Führung und Regeln", why, group, "Qualitative Analyse")
        return
    if d.short:      # what says most about the value first; one finding each, at most three topics
        order = ["Ausblick", "Markt", "Regeln", "Womit", "Geschäftsmodell", "Strategie", "Chancen", "Stärken", "Regulierung", "Was ist neu", "Vorstand", "Umwelt"]
        got.sort(key=lambda g: next((i for i, w in enumerate(order) if g[0].startswith(w)), 99))
        got, limit = [(t, lines[:1]) for t, lines in got[:3]], 1
    size = [sum(min(len(x[0]), 260) for x in lines) + 60 for _, lines in got]
    groups: list[list[int]] = []
    for i, n in enumerate(size):      # topics are gathered until a slide is full: thin topics share one
        if groups and len(groups[-1]) < 4 and sum(size[q] for q in groups[-1]) + n <= 1300:
            groups[-1].append(i)
        else:
            groups.append([i])
    if len(groups) > 1 and len(groups[-1]) == 1 and len(groups[-2]) < 4:
        groups[-2] += groups.pop()
    for grp in groups[:limit]:
        names = [got[i][0] for i in grp]
        d.new("columns", short(names[0], 26), group)
        d.put(14, "Qualitative Analyse")
        for t in names:
            say(d, t, "Thema")
        ts = [short(t, 46) for t in names]
        d.title(" · ".join(ts) if len(ts) < 3 else f"Was Berichte und Register belegen: {len(ts)} Themen", 20)
        d.book(str(len(ts)), "Zahl der Themen", "Zählung")
        blocks = []
        for n, i in enumerate(grp):
            t, lines = got[i]
            paras = []
            for x, rs, tag, quote in lines:
                r = re.match(r"\[\d+\]", refs(d, rs[:1]) if rs else "")
                say(d, x, t, rs)
                if r:
                    say(d, r.group(0), "Quelle", rs[:1])
                x = short(x, 190 if d.short else 260)
                paras.append((f"„{x}“" if quote else x) + (f" ({tag})" if tag else "") + (f" {r.group(0)}" if r else ""))
            blocks.append(L.Text(paras, head=short(t, 44), colour="accent1" if n % 2 == 0 else "accent2", floor=12))
        L.arrange(d, blocks, False if d.short and len(blocks) > 1 else None)
        d.say("Auszüge im Wortlaut des Berichts, gekürzt mit „…“. Was der Bericht nicht sagt, steht hier nicht.")
    rest = [got[i][0] for g in groups[limit:] for i in g]
    if rest:
        d.say(f"Weitere Themen im Bericht: {', '.join(rest)}.")


def ratios(d: Deck, group: str) -> None:
    c = content(d.m)
    if not c:
        return
    rows, head, rs = [], None, []
    for key in ("margins", "returns", "cash", "balance"):
        s = section(c, 3, key)
        b = block(s, "table")
        if b:
            head = b["columns"]
            for r in b["rows"]:
                for x in r[1:]:
                    say(d, x["text"], f"{r[0]}", b.get("refs"))
                rows.append([r[0], *[x["text"] for x in r[1:]]])
            rs.append(b.get("note") or "")
    if len(rows) < 2:
        d.ledger = [x for x in d.ledger if x["slide"] != len(d.items) or x["label"] not in {r[0] for r in rows}]
        return
    stash = [x for x in d.ledger if x["slide"] == len(d.items) and x["label"] in {r[0] for r in rows}]
    d.ledger = [x for x in d.ledger if x not in stash]
    d.new("wide", "Rendite, Geld, Schulden", group)
    for x in stash:
        d.ledger.append({**x, "slide": len(d.items)})
    d.put(14, "Rendite, Geldzufluss, Schulden, gebundenes Kapital")
    base = c.get("base_year")
    d.title(f"Wie gut das Geschäft ist: {len(rows)} Kennzahlen bis {base}")
    d.book(str(len(rows)), "Zahl der Kennzahlen", "Zählung")
    for code in ("revenue", "ebit", "equity_parent", "operating_cash_flow", "total_assets"):
        if base and d.v(code, base) is not None:
            d.src_of(code, base)
    table(d, head, rows[:11], [3.6] + [1.2] * (len(head) - 2) + [1.4], size=15, pad=.04, floor=11)
    d.say(*[x for x in rs if x], "„Schnitt davor“: Mittel von bis zu fünf Jahren vor dem letzten Jahr. „n. v.“: Eine Zahl dafür fehlt.")


def history(c: dict, label: str) -> list[tuple[str, float, str]]:
    """Years of a ratio from the tables of chapter 3."""
    for key in ("growth", "margins", "returns", "cash", "balance"):
        b = block(section(c, 3, key), "table")
        for r in (b or {}).get("rows", []):
            if r[0] == label:
                return [(y, x["value"], x["text"]) for y, x in zip(b["columns"][1:-1], r[1:-1]) if x.get("value") is not None]
    return []


def check_numbers(d: Deck, group: str) -> None:
    c = content(d.m)
    hs = (c or {}).get("hypotheses") or []
    testable = [(h, history(c, h["measure_text"])) for h in hs]
    if not any(len(q) >= 2 and h.get("threshold") is not None for h, q in testable):
        return
    d.new("free", "Hypothesen im Zahlentest", group)
    d.put(14, "Was die Zahlen zu den Hypothesen sagen")
    ok = sum(h["status"] == "supported" for h in hs)
    d.title(f"{ok} von {len(hs)} Annahmen bestehen den Zahlentest")
    d.book(f"{ok} {len(hs)}", "Zahl der Annahmen", "Zählung")
    r = d.area()
    open_ = [h for h, q in testable if len(q) < 2 or h.get("threshold") is None]
    testable = [(h, q) for h, q in testable if h not in open_]
    if open_:      # not testable: named in one column, with a strip below; the charts take the rest
        r, side = L.split(r, [r[2] - 3.2, 2.8])
        for h in open_:
            for t in (h["id"], h["measure_text"], h["status_text"]):
                say(d, t, f"{h['id']} Zahlentest")
        t = L.Text([f"**{h['id']}** {short(h['measure_text'], 40)}" for h in open_], head="Nicht prüfbar, es fehlen Zahlen", colour="accent6", cap=18, floor=11)
        hh = min(side[3] - 1.2, .7 + .62 * len(open_))
        t.draw(d, (side[0], side[1], side[2], hh))
        d.band((side[0], side[1] + hh + .15, side[2], side[3] - hh - .15))
    n = len(testable)
    cells = [r] if n == 1 else L.split(r, [1, 1], n == 2 and bool(open_), .3) if n == 2 else L.split(r, [1, 1, 1]) if n == 3 else L.ways(n, r)[0][1]
    if n == 2:
        cells = L.split(r, [1, 1])
    colour = {"supported": "accent1", "open": "accent6", "not_supported": "accent5", "not_testable": "accent6"}
    for (h, q), (x, y, w, hh) in zip(testable, cells):
        for t in (h["id"], h["measure_text"], h["last_text"], h["threshold_text"], h["status_text"]):
            say(d, t, f"{h['id']} Zahlentest", h.get("refs"))
        d.box(x, y, w, .34, f"{h['id']} {short(h['measure_text'], 40)}", 17, "tx1", bold=True, floor=10, name=f"Annahme {h['id']}")
        d.box(x, y + .34, w, .36, f"**{h['status_text']}**, Schwelle {short(h['threshold_text'], 34)}, zuletzt {h['last_text']}", 14, colour[h["status"]], floor=9, name=f"Schwelle {h['id']}")
        if len(q) >= 2 and h.get("threshold") is not None:
            mul, fmt = (100, '0.0" %"') if "%" in q[-1][2] else (1, "0.0")
            for yr, v, t in q:
                d.book(t, f"{h['measure_text']} {yr}", refs(d, h.get("refs")) or "eigene Berechnung", v)
            d.chart("column", [yr for yr, _, _ in q], [(h["measure_text"], [v * mul for _, v, _ in q], "accent3")], fmt, f"{h['id']} {h['measure_text']}", idx=None, rect=(x, y + .72, w, hh - .75),
                    points={i: "accent1" if (v >= h["threshold"]) == (h.get("op") != "<=") else "accent2" for i, (_, v, _) in enumerate(q)}, gap=50, size=12)
        else:
            d.box(x, y + .8, w, .8, short("Nicht prüfbar, es fehlen Zahlen.", 80), 18, "accent6")
    d.say("Blaugrün: Das Jahr erfüllt die Schwelle. Die andere Farbe: Das Jahr verfehlt sie.", "Gestützt: Das letzte Jahr und die Mehrheit der letzten drei Jahre passen. Nicht gestützt: beides nicht. Sonst offen.")


def plan_tables(d: Deck, group: str) -> None:
    c = content(d.m)
    pl = (c or {}).get("plan")
    if not pl or not pl.get("available"):
        later(d, "Business-Planung", "Business-Planung", [(pl or {}).get("why") or "Die Planung kommt aus dem gemeinsamen Inhalt von Bericht und Präsentation."], group, "Business-Planung")
        return
    s = section(c, 4, "drivers")
    b = block(s, "table")
    if b and d.short:
        d_notes = [f"{r[0]}: {r[1]['text']}, {r[2]['text']}" for r in b["rows"]]
    elif b:
        d.new("wide", "Planung: Treiber", group)
        d.put(14, "Business-Planung: Treiber")
        d.title("Der Plan schreibt die Zahlen fort, er stammt nicht vom Unternehmen" if not pl.get("changed") else "Der Plan enthält Vorgaben des Nutzers, er stammt nicht vom Unternehmen")
        rows = [[r[0], r[1]["text"], r[2]["text"]] for r in b["rows"]]
        for r in rows:
            for x in r:
                say(d, x, "Treiber der Planung", b.get("refs"))
        table(d, b["columns"], rows, [2.6, 4.4, 4.9], [40, 90, 110], size=15, align=["l"] * 3, pad=.05)
        d.say(pl.get("note") or "", "Die Treiber kann der Nutzer im Programm ändern. Report und Präsentation rechnen dann mit seinen Werten.")
    for key, name in (("pnl", "Gewinn im Plan"), ("cashflow", "Geldfluss im Plan"), ("balance", "Bilanz im Plan"), ("equity_plan", "Eigenkapital im Plan"), ("segments", "Segmente im Plan")):
        b = block(section(c, 4, key), "table")
        if not b or d.short and key not in ("pnl", "equity_plan"):
            continue
        d.new("wide", name, group)
        d.put(14, f"Business-Planung: {b['title']}")
        say(d, b["title"], "Tabelle")
        first, last = pl["rows"][0], [r for r in pl["rows"] if r["phase"] == "Planung"][-1]
        rows = [[r[0], *[x["text"] for x in r[1:]]] for r in b["rows"]]
        if d.short:      # four lines, the base year and three planning years
            keep = [i for i, r in enumerate(rows) if r[0] in ("Umsatz", "EBIT", "Gewinn der Aktionäre", "Eigenkapital am Anfang", "Gewinn", "Eigenkapital am Ende")][:4] or list(range(min(4, len(rows))))
            cols = [0, 1, *range(2, len(b["columns"]))]
            pick = [0, 1, 2, len(cols) // 2 + 1, len(cols) - 1] if len(cols) > 5 else cols
            b = {**b, "columns": [b["columns"][i] for i in pick], "rows": [[b["rows"][i][j] for j in pick] for i in keep]}
            rows = [[r[0], *[x["text"] for x in r[1:]]] for r in b["rows"]]
        if key == "pnl":
            say(d, rows[0][-1], "Umsatz im letzten Planjahr")
            d.title(f"Der Umsatz {'steigt' if last['revenue'] > first['revenue'] else 'sinkt'} im Plan bis {last['year']} auf {rows[0][-1]} Mio. {d.cur}")
        elif key == "cashflow":
            t = sum(r["ocf"] for r in pl["rows"] if r["phase"] == "Planung" and r.get("ocf") is not None)
            d.title(f"Bis {last['year']} fließen im Plan {d.calc(t, lambda x: d.money(x, True), 'Summe Mittelzufluss der Planjahre', 'Summe der Zeile Mittelzufluss aus dem Geschäft')} aus dem Geschäft zu")
        elif key == "balance":
            bal = next((k for k in pl["checks"] if k["key"] == "balance"), None)
            d.title("Die geplante Bilanz geht in jedem Jahr auf" if bal and bal["ok"] else "So sähe die Bilanz im Plan aus")
        else:
            d.title({"equity_plan": "So wächst das Eigenkapital im Plan", "segments": "So verteilt sich der geplante Umsatz auf die Teile"}[key])
        for r in rows:
            for x in r[1:]:
                say(d, x, f"Plan, {r[0]}", b.get("refs"))
        for x in b["columns"]:
            say(d, x, "Spalte")
        ws = [3.4] + [1.4] * (len(b["columns"]) - 1)
        extra = None
        if key == "pnl" and len(rows) <= 8:
            xs = [x for x in b["rows"][0][1:] if x.get("value") is not None]
            lab = [q.split(" ")[0] for q, x in zip(b["columns"][1:], b["rows"][0][1:]) if x.get("value") is not None]
            uu, uw = (1e9, "Mrd.") if max(abs(x["value"]) for x in xs) >= 1e12 else (1e6, "Mio.")
            for q, x in zip(lab, xs):
                d.book(x["text"], f"Umsatz {q}", refs(d, b.get("refs")) or "eigene Berechnung", x["value"])
            extra = [L.Chart(("column", lab, [("Umsatz", [x["value"] / uu for x in xs], "accent3")], "#,##0", "Umsatz im Plan"), {"points": {0: "accent1"}}, f"Umsatz im Plan, {uw} {d.cur}", len(xs))]
        table(d, b["columns"], rows[:9], ws, [44] + [None] * (len(ws) - 1), extra=extra, strong={i for i, r in enumerate(rows[:9]) if r[0].startswith(("=", "Gewinn der Akt", "Umsatz", "Eigenkapital"))})
        d.say("Fortschreibung nach festen Regeln, kein Plan des Unternehmens.", b.get("note") or "")
        if d.short:
            block_b = block(s, "table")
            d.say("Treiber: " + "; ".join(d_notes if block_b else []), "Prüfungen: " + " ".join(("Passt: " if k["ok"] else "Prüfen: ") + k["text"] for k in pl.get("checks") or []))
    ck = pl.get("checks") or []
    if ck and not d.short:
        d.new("wide", "Prüfung des Plans", group)
        bad = sum(not k["ok"] for k in ck)
        d.put(14, "Ist die Planung plausibel?")
        d.book(f"{bad} {len(ck)}", "Zahl der Prüfungen", "Zählung")
        d.title("Der Plan besteht alle Prüfungen" if not bad else f"{len(ck) - bad} von {len(ck)} Prüfungen passen, {'eine' if bad == 1 else bad} {'braucht' if bad == 1 else 'brauchen'} einen zweiten Blick")
        d.book(f"{len(ck) - bad}", "Zahl der bestandenen Prüfungen", "Zählung")
        rows = []
        for k in ck:
            say(d, k["text"], "Prüfung der Planung")
            rows.append(["passt" if k["ok"] else "prüfen", k["text"]])
        table(d, ["Ergebnis", "Prüfung"], rows, [1.4, 10.5], [None, 220], size=15, align=["l", "l"], pad=.07, strong_cells={(i, 0) for i, k in enumerate(ck) if not k["ok"]})


def scorecard(d: Deck, group: str) -> None:
    c = content(d.m)
    hs = (c or {}).get("hypotheses") or []
    if not hs:
        later(d, "Ergebnis", "Bilanz der Hypothesen", ["Ohne Hypothesen gibt es keine Bilanz."], group, "Bilanz der Hypothesen")
        return
    d.new("free", "Bilanz der Hypothesen", group)
    d.put(14, "Was aus den Hypothesen wurde")
    n = {s: sum(h["status"] == s for h in hs) for s in ("supported", "open", "not_supported", "not_testable")}
    d.title(", ".join(f"{n[s]} {w}" for s, w in (("supported", "gestützt"), ("open", "offen"), ("not_supported", "nicht gestützt"), ("not_testable", "nicht prüfbar")) if n[s]))
    d.book(" ".join(str(x) for x in n.values()), "Zahl der Annahmen je Status", "Zählung")
    colour = {"supported": "accent1", "open": "accent6", "not_supported": "accent5", "not_testable": "accent6"}
    x, top, w, hh = d.area()
    bw = 4.4 if len(hs) < 4 else 3.1
    wide = w - bw - .3
    h_row = hh / len(hs)
    for i, h in enumerate(hs):
        y = top + i * h_row
        o = d.s.shapes.add_shape(9, *(int(v * 914400) for v in (.7, y + .04, .5, .5)))
        o.name = f"Status {h['id']}"
        o.fill.solid()
        from app.report_pptx.deck import THEME
        o.fill.fore_color.theme_color = THEME[colour[h["status"]]]
        o.line.fill.background()
        d.box(.7, y + .04, .5, .5, {"supported": "✓", "open": "?", "not_supported": "✕", "not_testable": "–"}[h["status"]], 18, "bg1", bold=True, align="c", anchor="m", name=f"Zeichen {h['id']}")
        say(d, f"{h['id']} {h['statement']} {h['measure_text']} {h['last_text']} {h['threshold_text']}", f"{h['id']} Ergebnis", h.get("refs"))
        d.box(1.45, y, wide - 2.5, h_row - .08, [f"**{h['id']}** {short(h['statement'], 150)}", f"Zuletzt {h['last_text']}, Schwelle {h['threshold_text']}."], 22, "tx1", floor=11, name=f"Annahme {h['id']}")
        d.box(x + wide - 1.65, y + .06, 1.65, .7, h["status_text"], 20, colour[h["status"]], bold=True, floor=12, name=f"Ergebnis {h['id']}")
    d.band((x + wide + .3, top, bw, hh))
    d.say("Der Status folgt allein aus Zahlen: letzte drei Jahre gegen die Schwelle.")


def case(d: Deck, group: str) -> None:
    c = content(d.m)
    ic = (c or {}).get("investment_case")
    if not ic:
        later(d, "Investment Case", "Investment Case", ["Er kommt aus dem gemeinsamen Inhalt von Bericht und Präsentation."], group, "Investment Case")
        return
    if d.short:
        short_case(d, group, ic, c)
        return
    d.new("statement", "Investment Case", group)
    d.put(14, "Das Ergebnis in einem Satz")
    say(d, ic["thesis"], "These")
    d.title(short(ic["thesis"], 260), 20)
    v = ic["values"]
    cols = []
    for k, lab in (("down", "Vorsicht"), ("base", "Basis"), ("up", "Zuversicht"), ("price", "Kurs")):
        if v.get(k) is not None:
            from app.report_pdf.charts import de
            cols.append((d.at(f"content.investment_case.values.{k}", lambda x: de(x, 2), f"Wert je Aktie, {lab}"), f"{lab}, {d.cur}"))
    note = ic["recommendation_note"] if not ic.get("recommendation") else f"Vom Nutzer bestätigte Empfehlung: {ic['recommendation'].get('rating')}."
    d.put(21, say(d, note, "Empfehlung"), rect=(.7, 5.95, 11.9, .45))
    y, h = d.top, 5.75 - d.top
    if len(cols) >= 2:
        d.chart("column", [s.split(",")[0] for _, s in cols], [(f"{d.cur} je Aktie", [v[k] for k in ("down", "base", "up", "price") if v.get(k) is not None], "accent3")], "#,##0.00", "Wert je Aktie und Kurs", idx=None, rect=(.7, y, 7.4 if v.get("deviation") is not None else 11.9, h),
                points={i: "accent4" if s.startswith("Basis") else "accent2" for i, (_, s) in enumerate(cols) if s.startswith(("Basis", "Kurs"))}, gap=60, size=16)
        if v.get("deviation") is not None:
            from app.report_pdf.charts import pct
            d.number(8.5, y + h / 2 - 1.1, 4.1, d.at("content.investment_case.values.deviation", lambda q: ("+" if q > 0 else "") + pct(q, 0), "Abstand Basis zu Kurs"), f"Abstand der Basis zum Kurs, {d.cur} je Aktie", "accent4", 60, "accent3", 18)
    else:
        for i, (big, small) in enumerate(cols):
            d.number(.7 + i * 3.0, y, 2.8, big, small, "bg1", 44, "accent3", 16)
        d.box(.7, y + (1.15 if cols else .1), 5.9, 5.7 - y - (1.15 if cols else .1), "Kein Wert je Aktie berechnet, weil Angaben fehlen.", 40, "accent4", floor=14)
        d.band((6.9, y, 5.7, h))
    sides = {}
    for key in ("for", "against"):
        sides[key] = [x["text"] + (f" ({x['hypothesis']})" if x.get("hypothesis") else "") for x in ic[key]]
    if sides["for"] or sides["against"]:
        d.new("columns", "Dafür und dagegen", group)
        d.put(14, "Argumente aus Hypothesen, Plan, Wert und Belegen")
        a, b = len(sides["for"]), len(sides["against"])
        d.book(f"{a} {b}", "Zahl der Argumente", "Zählung")
        d.title(f"{'Kein belegtes Argument' if not a else 'Ein Argument' if a == 1 else f'{a} Argumente'} dafür, {'keines' if not b else 'eines' if b == 1 else b} dagegen")
        for xs in sides.values():
            for x in xs:
                say(d, x, "Argument")
        none = "Ein belegtes Argument gibt es hier nicht."
        columns(d, ("Was dafür spricht", sides["for"] or [none]), ("Was dagegen spricht", sides["against"] or [none]))
        d.say("Argumente kommen nach Regel aus Hypothesen, Planprüfung, Wert und Belegen. Nichts ist aufgefüllt.")
    cat, risk = block(section(c, 5, "catalysts"), "quotes"), block(section(c, 5, "risks"), "quotes")
    lists = []
    d_new = bool(cat or risk or ic["must_be_true"])
    if d_new:
        d.new("columns", "Was jetzt zählt", group)
        d.put(14, "Termine, Risiken, Bedingungen")
        d.title("Was für den Kurs stimmen müsste, und was die Sicht ändern würde" if ic["must_be_true"] else "Was als Nächstes kommt, und was die Sicht ändern würde")
    else:
        d.new("columns", "Was jetzt zählt", group)
        d.put(14, "Bedingungen")
        d.title("Diese Zahlen würden die Sicht ändern")
    for head, q in (("Was als Nächstes kommt", cat), ("Risiken", risk)):
        ps = []
        for x in (q or {}).get("items", [])[:3]:
            english(d, x["text"], x)
            r = re.match(r"\[\d+\]", refs(d, x["refs"][:1]))
            say(d, x["text"] + (f" {r.group(0)}" if r else ""), "Auszug", x["refs"][:1])
            ps.append((f"„{short(x['text'], 200)}“" if x.get("kind") == PASSAGE else short(x["text"], 200)) + (f" {r.group(0)}" if r else ""))
        if ps:
            lists.append((head, ps))
    for head, xs in (("Damit der Kurs passt", ic["must_be_true"]), ("Das würde die Sicht ändern", ic["change_view"])):
        for x in xs:
            say(d, x, "Bedingung")
        if xs:
            lists.append((head, list(xs)))
    if not lists:
        lists = [("Bedingungen", ["Keine prüfbaren Schwellen gespeichert."])]
    L.arrange(d, [L.Text(p, head=h, colour="accent1" if i % 2 == 0 else "accent2", floor=12) for i, (h, p) in enumerate(lists)])
    if not cat:
        d.say("Termine: nichts Belegtes gespeichert.")
    if not risk:
        d.say("Risiken laut Bericht: nichts Belegtes gespeichert.")
    d.say("Jede Bedingung ändert eine Annahme allein. Alle anderen bleiben gleich.")


def short_case(d: Deck, group: str, ic: dict, c: dict) -> None:
    """The result on one slide: strongest arguments of both sides and what the data do not say. The rest stands in the notes."""
    d.new("columns", "Investment Case", group)
    d.put(14, "Investment Case")
    v = ic["values"]
    far = v.get("deviation")
    d.title("Der Kurs setzt mehr voraus, als die Zahlen bisher zeigen" if far is not None and far <= -.2 else "Die Zahlen tragen mehr, als der Kurs verlangt" if far is not None and far >= .2
            else "Was dafür spricht, was dagegen spricht, was fehlt")
    lists = []
    for key, head in (("for", "Dafür"), ("against", "Dagegen")):
        xs = [x["text"].split(" Stand: ")[0] for x in ic[key][:2]]
        for x in ic[key]:
            say(d, x["text"], "Argument")
            d.say(f"{head}: {x['text']}")
        lists.append((head, [short(x, 125) for x in xs] or ["Kein belegtes Argument."]))
    gaps = [short(f"Zahlen: {g.split(': ', 1)[1]}" if g.startswith("Nicht gespeicherte") else re.split(r": | \(", g)[0].replace("Nicht betriebsnotwendiges Vermögen", "Wert von Beteiligungen und freien Immobilien"), 80) for g in ic["gaps"]]
    for g in ic["gaps"]:
        say(d, g, "Lücke")
        d.say(f"Lücke: {g}")
    lists.append(("Das fehlt", gaps[:3] or ["Keine Lücke bekannt."]))
    L.arrange(d, [L.Text(p, head=h, colour=q, floor=14, cap=20) for (h, p), q in zip(lists, ("accent1", "accent2", "accent6"))])
    say(d, ic["thesis"], "These")
    d.say(ic["thesis"], ic["recommendation_note"], *[f"Damit der Kurs passt: {x}" for x in ic["must_be_true"]], *[f"Das würde die Sicht ändern: {x}" for x in ic["change_view"]])
