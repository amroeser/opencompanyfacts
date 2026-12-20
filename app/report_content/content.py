"""Assembles the five chapters from the report data. Pure: no database, no AI. See the package docstring for the shape."""
from __future__ import annotations

import re

from app.report_content import case as C
from app.report_content import hypotheses as H
from app.report_content import metrics as M
from app.report_content import plan as PL
from app.report_pdf.lang import L, T, is_en, lang, million, na, num

SCHEMA = "1.0"
CHAPTERS = [(1, "overview", "Unternehmensüberblick und Hypothesen"), (2, "qualitative", "Qualitative Unternehmensanalyse"), (3, "quantitative", "Quantitative Unternehmensanalyse"),
            (4, "plan_value", "Business-Planung und Unternehmensbewertung"), (5, "case", "Ergebnis und Investment Case")]
CHAPTERS_EN = {1: "Company overview and hypotheses", 2: "Qualitative company analysis", 3: "Quantitative company analysis", 4: "Business plan and valuation", 5: "Result and investment case"}
NOTICE = ("Nur für Forschung und private Nutzung, keine Anlageberatung. In Anlehnung an IDW S 1, kein Gutachten.", "For research and private use only, not investment advice. Based on IDW S 1, not an expert opinion.")
COUNTRY_EMPTY = "n. v."


def tr(x) -> str:
    """A table value of another module in the report language: a (German, English) pair, a str with an .en attribute, or a plain string."""
    if isinstance(x, str) and hasattr(x, "en"):
        return x.en if is_en() else str(x)
    return T(x)


def chapter_title(no: int) -> str:
    """Title of a chapter in the report language (CHAPTERS holds the German ones)."""
    return L(next(t for n, _, t in CHAPTERS if n == no), CHAPTERS_EN[no])


def money(x: float | None, cur: str, n: int | None = None) -> str:
    """Millions; one decimal below a hundred, where a rounded number says too little."""
    if x is None:
        return na()
    return f"{bare(x, n)} {million(cur)}"


def bare(x: float | None, n: int | None = None) -> str:
    """Millions without the unit, for tables that name it in the heading."""
    if x is None:
        return na()
    n = n if n is not None else 1 if abs(x) < 100e6 else 0
    return num(x / 1e6, n)


class Src:
    def __init__(self, filings: dict):
        self.filings, self.items, self._by = filings, [], {}

    def add(self, key: str, text: str, url: str | None = None) -> str:
        if key not in self._by:
            self._by[key] = f"S{len(self.items) + 1}"
            self.items.append({"id": self._by[key], "key": key, "text": text, "url": url or None, "pages": []})
        return self._by[key]

    def filing(self, fid: str | None, page=None, title: str | None = None, date: str | None = None, url: str | None = None) -> list[dict]:
        f = self.filings.get(fid or "")
        if not f and not title:
            return []
        f = f or {"title": title, "released": date, "url": url}
        s = self.add(fid or title, L(f"{f['title']}, veröffentlicht {f.get('released') or 'ohne Datum'}", f"{f['title']}, published {f.get('released') or 'undated'}"), f.get("url"))
        it = next(i for i in self.items if i["id"] == s)
        if page and int(page) not in it["pages"]:
            it["pages"].append(int(page))
        return [{"s": s, "p": int(page) if page else None}]

    def evidence(self, e: dict) -> list[dict]:
        s = e["source"]
        if s["type"] == "filing" and s.get("filing_id"):
            return self.filing(s["filing_id"], s.get("page"), s.get("title"), s.get("date"), s.get("url"))
        return [{"s": self.add(s.get("url") or s.get("title") or "ocf", (s.get("title") or "Open Company Facts") + (f", {s['date']}" if s.get("date") else ""), s.get("url")), "p": None}]


def text(x: str, refs: list | None = None, tag: str | None = None) -> dict:
    return {"kind": "text", "text": x, "refs": refs or [], "tag": tag}


def bullets(items: list, title: str | None = None) -> dict:
    return {"kind": "list", "title": title, "items": [i if isinstance(i, dict) else {"text": i, "refs": []} for i in items]}


def table(title: str, columns: list[str], rows: list[list], note: str | None = None, refs: list | None = None) -> dict:
    """Cells: {"value": raw or None, "text": as printed}; the first column is plain text."""
    return {"kind": "table", "title": title, "columns": columns, "rows": rows, "note": note, "refs": refs or []}


def series(title: str, chart: str, labels: list[str], values: list, unit: str, note: str | None = None, refs: list | None = None) -> dict:
    return {"kind": "series", "title": title, "chart": chart, "labels": labels, "values": values, "unit": unit, "note": note, "refs": refs or []}


def cell(v: float | None, t: str) -> dict:
    return {"value": v, "text": t}


def sec(key: str, title: str, blocks: list[dict]) -> dict:
    return {"key": key, "title": title, "blocks": [b for b in blocks if b]}


def fig_refs(m: dict, src: Src, codes: list[str], years: list[int]) -> list[dict]:
    out: list[dict] = []
    for c in codes:
        d = m["src"].get(c) or {}
        for y in years:
            s = d.get(y) or d.get(str(y)) or {}
            for r in src.filing(s.get("filing_id"), s.get("page")):
                if r not in out:
                    out.append(r)
    return out[:12]


def quotes(items: list[str], ev: dict, src: Src, title: str | None = None) -> dict | None:
    got = [{"id": i, "text": ev[i]["text"], "kind": ev[i]["kind"], "lang": ev[i].get("lang"), "claim": bool(ev[i].get("claim")), "refs": src.evidence(ev[i])} for i in items if i in ev]
    return {"kind": "quotes", "title": title, "items": got} if got else None


def build(m: dict) -> dict:
    src, cur, base = Src(m.get("filings") or {}), m["currency"] or "", m["base"]
    q = m.get("qual") or {}
    ev = {e["id"]: e for e in [*q.get("evidence", []), *((q.get("ai") or {}).get("figure_facts") or [])]}
    ratios = M.ratios(m)
    lack = M.missing(m, ratios)
    hyp = H.build(m, ratios)
    plan = PL.integrated(m)
    gaps = all_gaps(m, q, lack, plan)
    inv = C.build(m, hyp, plan, gaps)
    for h in hyp:
        h["missing"] = [fig(c) for c in h["missing"]]
        h["refs"] = fig_refs(m, src, M.NEEDS.get(h["measure"], []), [base] if base else [])
        for side in ("evidence_for", "evidence_against"):
            h[side] = [{"id": i, "text": ev[i]["text"], "lang": ev[i].get("lang"), "kind": ev[i]["kind"], "refs": src.evidence(ev[i])} for i in h[side] if i in ev]
    ch = [chapter1(m, q, ev, src, cur, hyp, inv), chapter2(m, q, ev, src, hyp), chapter3(m, src, cur, ratios, lack, hyp), chapter4(m, src, cur, plan, inv), chapter5(m, ev, src, cur, hyp, inv)]
    return {"schema": SCHEMA, "language": lang(), "company": m["company"], "date": m["date"], "currency": m["currency"], "type": m["type"], "base_year": base, "notice": T(NOTICE), "hypotheses": hyp, "chapters": ch, "plan": plan,
            "investment_case": inv, "gaps": gaps, "sources": src.items, "ai_text": bool((q.get("ai") or {}).get("chapters")), "evidence_hash": q.get("hash")}


FIG = {"revenue": ("Umsatz", "Revenue"), "gross_profit": ("Bruttogewinn", "Gross profit"), "ebit": "EBIT", "profit_before_tax": ("Ergebnis vor Steuern", "Profit before tax"), "income_tax": ("Ertragsteuern", "Income tax"),
       "net_income": ("Gewinn", "Profit"), "net_income_parent": ("Gewinn der Aktionäre", "Profit to shareholders"), "operating_cash_flow": ("Mittelzufluss aus dem Geschäft", "Cash from operations"), "capex": ("Investitionen", "Investment"),
       "d_and_a": ("Abschreibungen", "Depreciation"), "dividends_paid": ("Dividenden", "Dividends"), "total_assets": ("Bilanzsumme", "Total assets"), "equity_parent": ("Eigenkapital", "Equity"), "cash": ("Zahlungsmittel", "Cash"),
       "trade_receivables": ("Forderungen", "Receivables"), "inventories": ("Vorräte", "Inventories"), "trade_payables": ("Verbindlichkeiten aus Lieferungen", "Trade payables"), "total_debt": ("Schulden", "Debt")}


def fig(code: str) -> str:
    """Name of a stored figure in the report language; an unknown code (or a name) as it is."""
    return T(FIG.get(code, code))


def all_gaps(m: dict, q: dict, lack: dict, plan: dict) -> list[str]:
    out = []
    from app.report_pdf.html import LIMITS, MISSING
    out += [L(f"Für den Wert fehlt: {tr(MISSING.get(x, x))}.", f"Missing for the value: {tr(MISSING.get(x, x))}.") for x in m.get("missing") or []]
    lim = [tr(LIMITS[x]) for x in m.get("limits") or [] if x in LIMITS]
    if m["type"] == "full":     # chapter 4 explains each limit in full; here the first sentence and where the rest stands
        lim = [re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ])", x, maxsplit=1)[0] + L(" Mehr in Kapitel 4.", " More in chapter 4.") for x in lim]
    out += lim
    need = sorted({fig(c) for cs in lack.values() for c in cs})
    if need:
        out.append(L("Nicht gespeicherte Zahlen: ", "Figures not stored: ") + ", ".join(need) + ".")
    if not m["base"]:
        out.append(NO_FIGURES())
    if not q:
        out.append(NO_QUAL())
    same: dict[str, list[str]] = {}       # one reason for many chapters is said once, with the chapters it empties
    for c in q.get("chapters", []):
        if not c["blocks"]:
            for g in c["gaps"]:
                same.setdefault(g, []).append(c["title"])
    for g, t in same.items():
        if "kein Berichtstext" in g or "No report text" in g:       # said in chapter 2 already: here only what stays empty
            out.append(L("Ohne Berichtstext der letzten zwei Jahre leer: ", "Empty without report text from the last two years: ") + ", ".join(t) + ".")
        else:
            out.append(f"{t[0]}: {g}" if len(t) == 1 else f"{g.rstrip('.')}. " + L("Deshalb ohne Inhalt: ", "So without content: ") + ", ".join(t) + ".")
    if not plan.get("available"):
        out.append(plan["why"])
    if not (m.get("price") or {}).get("close"):
        out.append(L("Kein nutzbarer Kurs gespeichert.", "No usable share price stored."))
    return list(dict.fromkeys(out))


def NO_FIGURES() -> str:  # noqa: N802
    return L("Es sind keine nutzbaren Geschäftszahlen gespeichert.", "No usable business figures are stored.")


def NO_QUAL() -> str:  # noqa: N802
    return L("Die qualitative Analyse konnte nicht erstellt werden.", "The qualitative analysis could not be made.")


def chapter(no: int, sections: list[dict], gaps: list[str] | None = None) -> dict:
    k = next(k for n, k, _ in CHAPTERS if n == no)
    return {"no": no, "key": k, "title": chapter_title(no), "sections": [s for s in sections if s["blocks"]], "gaps": gaps or []}


def chapter1(m, q, ev, src, cur, hyp, inv) -> dict:
    c, base = m["company"], m["base"]
    facts = [["Name", c["name"]], [L("Land", "Country"), c.get("country_code") or na()], [L("Branche (Klasse)", "Industry (class)"), c.get("oics_code") or na()], ["ISIN", c.get("isin") or na()],
             [L("Indizes", "Indices"), ", ".join(c.get("indices") or []) or na()], [L("Berichtswährung", "Reporting currency"), cur or na()],
             [L("Letzte Zahlen", "Latest figures") if m.get("basis") == "ttm" else L("Letztes Geschäftsjahr", "Last fiscal year"), str(base or na())]]
    s0 = src.add("ocf", L("Open Company Facts, Stammdaten", "Open Company Facts, master data"))
    kp = []
    if base:
        for code in ("revenue", "ebit", "net_income_parent", "equity_parent"):
            x = M.val(m, code, base)
            if x is not None:
                kp.append({"label": f"{fig(code)} {base}", "value": x, "text": money(x, cur), "refs": fig_refs(m, src, [code], [base])})
    if inv["values"]["price"]:
        kp.append({"label": L(f"Kurs am {inv['values']['price_date']}", f"Price on {inv['values']['price_date']}"), "value": inv["values"]["price"], "text": f"{C.n2(inv['values']['price'])} {(m.get('price') or {}).get('currency') or ''}".strip(), "refs": [{"s": src.add("price", L("Schlusskurse, gespeichert in Open Company Facts, nur private Nutzung", "Closing prices, stored in Open Company Facts, private use only")), "p": None}]})
    blocks = {b["key"]: b["items"] for x in q.get("chapters", []) for b in x["blocks"]}
    top = [x for x in (quotes(blocks.get("what", [])[:2], ev, src, L("Was das Unternehmen tut", "What the company does")), quotes(blocks.get("segments", [])[:1], ev, src, L("Aufbau", "Structure"))) if x]
    seg = m.get("segments")
    if seg:
        top.append(series(L(f"Umsatz {seg['year']} nach: {seg['label']}", f"Revenue {seg['year']} by: {seg['label']}"), "bar", [n for n, _ in seg["items"]], [v for _, v in seg["items"]], cur, refs=src.filing(seg["filing_id"], seg["page"])))
    if not top:
        top.append(text(L("Zum Geschäft ist keine belastbare Beschreibung gespeichert.", "No reliable description of the business is stored."), tag="gap"))
    if any(H.is_ai(h) for h in hyp):
        origin = L("aus KI-Text, an Belege gebunden und geprüft", "from AI text, tied to evidence and checked")
    else:
        origin = L("nach festen Regeln aus Zahlen und genannten Zielen gebildet", "formed by fixed rules from figures and stated targets")
    return chapter(1, [sec("profile", L("Das Unternehmen", "The company"), [table(L("Stammdaten", "Master data"), [L("Merkmal", "Item"), L("Angabe", "Value")], [[a, cell(None, b)] for a, b in facts], refs=[{"s": s0, "p": None}]),
                                                                    {"kind": "kpis", "items": kp} if kp else None, *top]),
                       sec("hypotheses", L("Hypothesen", "Hypotheses"), [text(L(f"{len(hyp)} prüfbare Annahmen, {origin}. Kapitel 2 und 3 prüfen sie. Kapitel 5 zieht den Schluss.",
                                                                               f"{len(hyp)} testable assumptions, {origin}. Chapters 2 and 3 test them. Chapter 5 draws the conclusion.")),
                                                                    {"kind": "hypotheses", "view": "intro", "items": [h["id"] for h in hyp]}])])


def chapter2(m, q, ev, src, hyp) -> dict:
    sections, ai = [], (q.get("ai") or {})
    if ai.get("summary"):
        sections.append(sec("summary", L("Das Wichtigste in Kürze", "The key points"), [text(" ".join(s["text"] for s in ai["summary"]["sentences"]), [r for s in ai["summary"]["sentences"] for i in s["ids"] if i in ev for r in src.evidence(ev[i])], T(H.AI))]))
    if q:
        news = [{"text": f"{e['date']}: {e['title']}", "refs": src.evidence(ev[e["evidence"]])} for e in q["events"]]
        sections.append(sec("news", L("Was ist neu", "What is new"), [bullets(news) if news else text(L("Für die letzten 180 Tage ist keine einordenbare Meldung gespeichert.", "No news that can be placed is stored for the last 180 days."), tag="gap")]))
        rules = [{"text": f"{r['name']}: {r['why']}. {r['items'][0]['date']}, {r['items'][0]['stage']}: {r['items'][0]['title']}", "refs": src.evidence(ev[r["items"][0]["evidence"]]) + src.evidence(ev[r["own_id"]])} for r in q["rules_matched"]]
        sections.append(sec("rules", L("Regeln, die zählen", "Rules that matter"), [bullets(rules) if rules else text(L("Keine gespeicherte Veröffentlichung passt belegbar zu diesem Unternehmen.", "No stored publication demonstrably fits this company."), tag="gap")]))
    for c in q.get("chapters", []):
        if c["key"] in ("events", "questions", "catalysts"):
            continue
        bl: list = []
        a = (ai.get("chapters") or {}).get(c["key"])
        if a and a["sentences"]:
            bl.append(text(" ".join(s["text"] + (L(" (laut Unternehmen)", " (as the company says)") if s["claim"] else "") for s in a["sentences"]), [r for s in a["sentences"] for i in s["ids"] if i in ev for r in src.evidence(ev[i])], T(H.AI)))
        bl += [quotes(b["items"], ev, src, b["label"]) for b in c["blocks"]]
        bl += [text(g, tag="gap") for g in c["gaps"]]
        sections.append(sec(c["key"], c["title"], bl))
    sections.append(sec("hypotheses_check", L("Was die Texte zu den Hypothesen sagen", "What the texts say about the hypotheses"),
                        [text(L("Die Auszüge sind nach Thema zugeordnet. Sie ändern den Status nicht; der folgt allein aus Zahlen.", "The passages are sorted by topic. They do not change the status; that follows from figures alone.")),
                         {"kind": "hypotheses", "view": "evidence", "items": [h["id"] for h in hyp]}]))
    return chapter(2, sections, [] if q else [NO_QUAL()])


GROUPS = [("growth", ("Wachstum", "Growth"), ["growth"]), ("margins", ("Margen", "Margins"), ["gross_margin", "ebit_margin", "net_margin"]), ("returns", ("Rendite auf das Kapital", "Return on capital"), ["roic", "roe"]),
          ("cash", ("Geldzufluss und Qualität des Gewinns", "Cash inflow and quality of profit"), ["cash_conversion", "fcf_margin", "accruals"]),
          ("balance", ("Verschuldung und gebundenes Kapital", "Debt and capital tied up"), ["net_debt_ebitda", "equity_ratio", "nwc_ratio", "capex_da", "payout"])]


def chapter3(m, src, cur, ratios, lack, hyp) -> dict:
    base, sections = m["base"], []
    if not base:
        return chapter(3, [sec("none", L("Zahlen", "Figures"), [text(NO_FIGURES(), tag="gap")]), sec("hypotheses_check", NUMBERS_CHECK(), [{"kind": "hypotheses", "view": "numbers", "items": [h["id"] for h in hyp]}])],
                       [L("Geschäftszahlen fehlen.", "Business figures are missing.")])
    ys = m["years"]
    rows = [[fig(c)] + [cell(M.val(m, c, y), bare(M.val(m, c, y))) for y in ys[-5:]] for c in ("revenue", "ebit", "net_income_parent", "operating_cash_flow", "total_assets", "equity_parent") if any(M.val(m, c, y) is not None for y in ys[-5:])]
    sections.append(sec("figures", L("Die wichtigsten Zahlen", "The key figures"), [table(L(f"in Mio. {cur}", f"in {million(cur)}"), [ITEM(), *map(str, ys[-5:])], rows, refs=fig_refs(m, src, ["revenue", "net_income_parent", "equity_parent"], ys[-5:])),
                                                           series(L(f"Umsatz in {cur}", f"Revenue in {cur}"), "bar", [str(y) for y in ys], [M.val(m, "revenue", y) for y in ys], cur, refs=fig_refs(m, src, ["revenue"], ys[-3:])) if M.val(m, "revenue", base) else None]))
    for key, title, names in GROUPS:
        title, bl = T(title), []
        have = [k for k in names if ratios.get(k) and base in ratios[k]]
        if have:
            rows = []
            for k in have:
                s = M.summary(ratios[k], base)
                rows.append([M.label(k)] + [cell(ratios[k].get(y), H.show(k, ratios[k][y]) if y in ratios[k] else na()) for y in ys[-5:]] + [cell(s["avg"], H.show(k, s["avg"]) if s["avg"] is not None else na())])
            bl.append(table(title, [L("Kennzahl", "Ratio"), *map(str, ys[-5:]), L("Schnitt davor", "Average before")], rows, "; ".join(f"{M.label(k)}: {M.formula(k)}" for k in have) + "."))
            bl.append(bullets([x for k in have for x in [sentence(k, ratios[k], base)] if x], L("Befund", "Finding")))
        miss = [k for k in names if k in ratios and k not in have]
        if miss:
            bl.append(text(L("Nicht berechenbar: ", "Cannot be calculated: ") + "; ".join(f"{M.label(k)} ({L('es fehlt', 'missing')}: {', '.join(fig(c) for c in lack.get(k, [])) or L('ein Vorjahr', 'a prior year')})" for k in miss) + ".", tag="gap"))
        sections.append(sec(key, title, bl))
    pe, pm = m.get("peers") or (m.get("equity_value") or {}).get("peers") or {}, M.peer_margin(m)
    bl = []
    if pe.get("rows"):
        rows = [[p["name"]] + [cell(p.get(k), num(p[k], 1).replace("−", "-") if p.get(k) is not None else na()) for k in ("pe", "pb")] + [cell(p.get("margin"), H.p(p["margin"]) if p.get("margin") is not None else na())] for p in pe["rows"][:8]]
        bl.append(table(L("Vergleichsunternehmen", "Peers"), ["Name", L("Kurs-Gewinn", "Price to earnings"), L("Kurs-Buchwert", "Price to book"), L("EBIT-Marge", "EBIT margin")], rows,
                        L(f"Automatisch gewählt ({pe.get('basis') or 'Branche und Größe'}). Ob sie wirklich vergleichbar sind, ist nicht geprüft.", f"Chosen automatically ({pe.get('basis') or 'industry and size'}). Whether they are really comparable is not checked."),
                        [{"s": src.add("peers", L("Open Company Facts: gespeicherte Abschlüsse und Kurse", "Open Company Facts: stored accounts and prices")), "p": None}]))
        own = (ratios.get("ebit_margin") or {}).get(base)
        if pm and own is not None:
            bl.append(text(L(f"Die EBIT-Marge von {H.p(own)} liegt {'über' if own > pm['median'] else 'unter'} der mittleren Marge der {pm['n']} Vergleichsunternehmen ({H.p(pm['median'])}).",
                             f"The EBIT margin of {H.p(own)} is {'above' if own > pm['median'] else 'below'} the median margin of the {pm['n']} peers ({H.p(pm['median'])}).")))
    else:
        bl.append(text(L("Keine Vergleichsunternehmen mit Kurs und Abschluss gespeichert.", "No peers with a price and accounts are stored."), tag="gap"))
    sections.append(sec("peers", L("Vergleich", "Peers"), bl))
    sections.append(sec("hypotheses_check", NUMBERS_CHECK(), [{"kind": "hypotheses", "view": "numbers", "items": [h["id"] for h in hyp]}]))
    return chapter(3, sections)


def NUMBERS_CHECK() -> str:  # noqa: N802
    return L("Was die Zahlen zu den Hypothesen sagen", "What the figures say about the hypotheses")


def ITEM() -> str:  # noqa: N802
    return L("Posten", "Item")


def sentence(k: str, s: dict, base: int) -> str | None:
    x = M.summary(s, base)
    if not x or x["avg"] is None:
        return None
    if k == "accruals":
        return f"{M.label(k)} {base}: {H.show(k, x['last'])}. " + L("Ein dauerhaft positiver Wert heißt: Der Gewinn kommt nicht als Geld an.", "A value that stays positive means: profit does not turn into cash.")
    same = H.show(k, x["last"]) == H.show(k, x["avg"])      # equal as printed
    if is_en():
        word = "exactly at" if same else "above" if x["last"] > x["avg"] else "below"
        tr = f" Over the last three years: {'up' if x['trend'] == 'steigt' else 'down' if x['trend'] == 'fällt' else 'no clear direction'}." if x["trend"] else ""
        return f"{M.label(k)} {base}: {H.show(k, x['last'])}, {word} the average of the {x['years']} years before ({H.show(k, x['avg'])}).{tr}"
    word = "genau auf" if same else "über" if x["last"] > x["avg"] else "unter"
    tr = f" In den letzten drei Jahren {'gestiegen' if x['trend'] == 'steigt' else 'gefallen' if x['trend'] == 'fällt' else 'ohne klare Richtung'}." if x["trend"] else ""
    return f"{M.label(k)} {base}: {H.show(k, x['last'])}, {word} dem Schnitt der {x['years']} Jahre davor ({H.show(k, x['avg'])}).{tr}"


PL_ROWS = [("revenue", ("Umsatz", "Revenue")), ("ebit", "EBIT"), ("finance", ("Finanzergebnis", "Financial result")), ("tax", ("Steuern", "Taxes")), ("net_income", ("Gewinn", "Profit")),
           ("minorities", ("davon andere Gesellschafter", "of which other shareholders")), ("earnings", ("Gewinn der Aktionäre", "Profit to shareholders"))]
CF_ROWS = [("net_income", ("Gewinn", "Profit")), ("da", ("+ Abschreibungen", "+ Depreciation")), ("d_nwc", ("− Aufbau Umlaufvermögen", "− Increase in working capital")), ("ocf", ("= Mittelzufluss aus dem Geschäft", "= Cash from operations")),
           ("icf", ("Investitionen", "Investment")), ("fcf", ("An die Eigentümer", "To the owners")), ("loan", ("Neue Schulden (+) oder Rückzahlung (−)", "New debt (+) or repayment (−)")),
           ("d_cash", ("Veränderung der Zahlungsmittel", "Change in cash"))]
BS_ROWS = [("fixed", ("Anlagen", "Fixed assets")), ("nwc", ("Umlaufvermögen, netto", "Working capital, net")), ("cash", ("Zahlungsmittel und Wertpapiere", "Cash and securities")),
           ("other", ("Übrige Posten und Schulden, netto", "Other items and debt, net")), ("equity", ("Eigenkapital der Aktionäre", "Shareholders' equity"))]
EQ_ROWS = [("equity_open", ("Eigenkapital am Anfang", "Equity at the start")), ("earnings", ("Gewinn", "Profit")), ("retained", ("davon einbehalten", "of which retained")), ("to_owners", ("davon an die Eigentümer", "of which to the owners")),
           ("equity_close", ("Eigenkapital am Ende", "Equity at the end"))]
TORNADO = {"margin": ("Marge ± 2 Punkte", "Margin ± 2 points"), "g0": ("Wachstum 1. Jahr ± 2 Punkte", "Growth in year 1 ± 2 points"), "beta": ("Beta ± 0,2", "Beta ± 0.2"), "mrp": ("Risikoprämie ± 0,75 Punkte", "Risk premium ± 0.75 points"),
           "base_rate": ("Basiszins ± 0,5 Punkte", "Base rate ± 0.5 points"), "growth": ("Wachstumsabschlag ± 0,5 Punkte", "Long-run growth ± 0.5 points")}


def chapter4(m, src, cur, plan, inv) -> dict:
    sections = []
    if plan["available"]:
        det = [r for r in plan["rows"] if r["phase"] == "Planung"]
        yr = [str(r["year"]) for r in det]

        def tab(title: str, spec: list) -> dict:
            first = plan["opening"]
            cols = [ITEM(), L(f"{first['year']} (Ist)", f"{first['year']} (actual)"), *yr]
            return table(L(f"{title}, in Mio. {cur}", f"{title}, in {million(cur)}"), cols,
                         [[T(lab), cell(first.get(k), bare(first.get(k)) if first.get(k) is not None else "")] + [cell(r[k], bare(r[k])) for r in det] for k, lab in spec])
        bl = [text(plan["note"]), table(L("Treiber", "Drivers"), [L("Zeile", "Line"), L("Treiber", "Driver"), L("Annahme", "Assumption")],
                                        [[d["line"], cell(None, d["driver"]), cell(None, d["text"] + (L(" (änderbar)", " (can be changed)") if d["editable"] else ""))] for d in plan["drivers"]])]
        if plan["kind"] == "integrated":
            op = plan["opening"]
            op.update(revenue=M.val(m, "revenue", m["base"]), ebit=M.val(m, "ebit", m["base"]), net_income=M.val(m, "net_income", m["base"]), earnings=M.val(m, "net_income_parent", m["base"]), ocf=M.val(m, "operating_cash_flow", m["base"]))
            sections += [sec("drivers", DRIVERS(), bl), sec("pnl", L("Gewinn- und Verlustrechnung im Plan", "Income statement in the plan"),
                                                           [tab(L("Gewinn und Verlust", "Profit and loss"), PL_ROWS), series(L("Umsatz im Plan", "Planned revenue"), "bar", [str(m["base"]), *yr], [op["revenue"], *(r["revenue"] for r in det)], cur)]),
                         sec("cashflow", L("Geldfluss im Plan", "Cash flow in the plan"), [tab(L("Geldfluss", "Cash flow"), CF_ROWS)]),
                         sec("balance", L("Bilanz im Plan", "Balance sheet in the plan"), [tab(L("Bilanz", "Balance sheet"), BS_ROWS), text(L("Schulden sind nicht einzeln gespeichert. Sie stecken in „Übrige Posten und Schulden“ und bleiben unverändert.",
                                                                                                                         "Debt is not stored separately. It is part of “Other items and debt” and stays unchanged."))])]
        else:
            sections += [sec("drivers", DRIVERS(), bl), sec("equity_plan", L("Planung aus Eigenkapital und Rendite", "Plan from equity and returns"), [tab(L("Eigenkapital", "Equity"), EQ_ROWS)])]
        rest = [r for r in plan["rows"] if r["phase"] == "Übergang"]
        if rest:
            if is_en():
                t = (f"Then follow {len(rest)} transition years ({rest[0]['year']} the first, {rest[-1]['year']} the last). There " if m.get("basis") == "ttm" else f"From {rest[0]['year']} to {rest[-1]['year']} ") + \
                    ("growth keeps falling to the long-run value. The margin keeps moving to the long-run value." if plan["kind"] == "integrated" else "the same rules still apply.")
            else:
                t = (f"Danach folgen {len(rest)} Übergangsjahre ({rest[0]['year']} als erstes, {rest[-1]['year']} als letztes). Dort " if m.get("basis") == "ttm" else f"Von {rest[0]['year']} bis {rest[-1]['year']} ") + \
                    ("sinkt das Wachstum weiter auf den dauerhaften Wert. Die Marge geht weiter zum dauerhaften Wert." if plan["kind"] == "integrated" else "gelten dieselben Regeln weiter.")
            sections.append(sec("transition", L("Übergang nach der Planung", "Transition after the plan"), [text(t)]))
        if plan["segments"]:
            s = plan["segments"]
            sections.append(sec("segments", SEGMENTS(), [table(L(f"Umsatz in Mio. {cur}", f"Revenue in {million(cur)}"), ["Segment", L("Anteil", "Share"), *yr],
                                                               [[i["name"], cell(i["share"], H.p(i["share"], 0))] + [cell(i["values"][r["year"]], bare(i["values"][r["year"]])) for r in det] for i in s["items"]], s["note"], src.filing(s["filing_id"], s["page"]))]))
        else:
            sections.append(sec("segments", SEGMENTS(), [text(L("Keine Segmentplanung: Umsätze je Segment sind nicht vollständig gespeichert.", "No plan by segment: revenue by segment is not fully stored."), tag="gap")]))
        sections.append(sec("checks", L("Ist die Planung plausibel?", "Is the plan plausible?"), [bullets([{"text": (L("Passt: ", "Fits: ") if c["ok"] else L("Prüfen: ", "Check: ")) + c["text"], "refs": [], "ok": c["ok"]} for c in plan["checks"]])]))
    else:
        sections.append(sec("no_plan", L("Planung", "Plan"), [text(plan["why"], tag="gap")]))
    v = inv["values"]
    if v["base"] is not None:
        none = L("kein positiver Wert", "no positive value")
        rows = [[L("Vorsicht", "Cautious"), cell(v["down"], C.n2(v["down"]) if v["down"] else none)], [L("Basis", "Base"), cell(v["base"], C.n2(v["base"]))], [L("Zuversicht", "Optimistic"), cell(v["up"], C.n2(v["up"]) if v["up"] else none)]]
        if v["market_view"]:
            rows.append([L("Marktsicht (vor Steuern des Anlegers, getrennt gerechnet)", "Market view (before the investor's taxes, calculated separately)"), cell(v["market_view"], C.n2(v["market_view"]))])
        if v["price"]:
            rows.append([L(f"Kurs am {v['price_date']}", f"Price on {v['price_date']}"), cell(v["price"], C.n2(v["price"]))])
        sections.append(sec("value", PER_SHARE(), [text(v["method"] + L(". Kein Gutachten.", ". Not an expert opinion.")), table(L(f"{cur} je Aktie", f"{cur} per share"), [L("Szenario", "Scenario"), L("Wert", "Value")], rows)]))
        if m.get("tornado"):
            sections.append(sec("sensitivity", L("Was den Wert am meisten bewegt", "What moves the value most"), [table(L(f"{cur} je Aktie", f"{cur} per share"), [L("Annahme", "Assumption"), L("ungünstig", "unfavourable"), L("günstig", "favourable")],
                                                                                                         [[T(TORNADO[o["key"]]), cell(o["low"], C.n2(o["low"])), cell(o["high"], C.n2(o["high"]))] for o in m["tornado"]])]))
    else:
        from app.report_pdf.html import MISSING
        miss = "; ".join(tr(MISSING.get(x, x)) for x in (m.get("missing") or (m.get("equity_value") or {}).get("missing") or [])) or L("eine nutzbare Grundlage", "a usable basis")
        sections.append(sec("value", PER_SHARE(), [text(L(f"Ein Wert ist nicht berechnet. Es fehlt: {miss}.", f"No value is calculated. Missing: {miss}."), tag="gap")]))
    if m.get("what_if"):
        sections.append(sec("what_if", L("Was wäre, wenn", "What if"), [table(L(f"Wert je Aktie in {cur}", f"Value per share in {cur}"), [L("Eine Annahme ändert sich", "One assumption changes"), L("niedriger", "lower"), L("Basis", "Base"), L("höher", "higher")],
                                                                        [[w["shock"], cell(w["minus"], C.n2(w["minus"])), cell(w["before"], C.n2(w["before"])), cell(w["plus"], C.n2(w["plus"]))] for w in m["what_if"]],
                                                                        L("Gleiche Schritte für alle Unternehmen. Ein Maßstab, keine Schätzung.", "The same steps for all companies. A yardstick, not an estimate."))]))
    if m.get("overlay"):
        sections.append(sec("overlay", L("Vom Nutzer eingeschaltet: Ereignisse als Szenario", "Switched on by the user: events as a scenario"),
                            [table(L(f"Wert je Aktie in {cur}", f"Value per share in {cur}"), [L("Annahme", "Assumption"), L("Richtung", "Direction"), L("vorher", "before"), L("nachher", "after")],
                                   [[o["driver_name"], cell(None, o["direction"]), cell(o["before"], C.n2(o["before"])), cell(o["after"], C.n2(o["after"]))] for o in m["overlay"]], L("Der Wert oben ändert sich dadurch nicht.", "This does not change the value above."))]))
    return chapter(4, sections)


def DRIVERS() -> str:  # noqa: N802
    return L("Planung: Treiber", "Plan: drivers")


def SEGMENTS() -> str:  # noqa: N802
    return L("Planung nach Segmenten", "Plan by segment")


def PER_SHARE() -> str:  # noqa: N802
    return L("Wert je Aktie", "Value per share")


def chapter5(m, ev, src, cur, hyp, inv) -> dict:
    def arg(xs: list[dict], n: int) -> dict:
        items = [{"text": x["text"] + (f" ({x['hypothesis']})" if x["hypothesis"] else ""), "refs": [r for i in x["evidence"] if i in ev for r in src.evidence(ev[i])]} for x in xs]
        if n:
            items.append({"text": L("Dazu ist nichts Belegtes gespeichert.", "Nothing documented is stored on this.") if n == 3 else L(f"Mehr Belegtes gibt es nicht ({3 - n} statt 3 Argumente).", f"There is nothing more documented ({3 - n} instead of 3 arguments)."),
                          "refs": [], "gap": True})
        return bullets(items)
    v = inv["values"]
    val = []
    if v["base"] is not None:
        val.append(table(L(f"{cur} je Aktie", f"{cur} per share"), ["", L("Vorsicht", "Cautious"), L("Basis", "Base"), L("Zuversicht", "Optimistic"), L("Kurs", "Price")],
                         [[L("Wert", "Value")] + [cell(v[k], C.n2(v[k]) if v[k] else na()) for k in ("down", "base", "up", "price")]]))
        if v["deviation"] is not None:
            val.append(text(L(f"Der Basiswert liegt {H.p(abs(v['deviation']), 0)} {'über' if v['deviation'] > 0 else 'unter'} dem Kurs. Das ist kein Urteil über die Aktie.",
                              f"The base value lies {H.p(abs(v['deviation']), 0)} {'above' if v['deviation'] > 0 else 'below'} the price. This is no verdict on the share.")))
    else:
        val.append(text(L("Kein Wert je Aktie berechnet, weil Angaben fehlen.", "No value per share is calculated because data are missing."), tag="gap"))
    q = lambda ids, t: quotes(ids, ev, src, t) or text(L(f"{t}: nichts Belegtes gespeichert.", f"{t}: nothing documented is stored."), tag="gap")  # noqa: E731
    return chapter(5, [sec("thesis", L("Das Ergebnis in einem Satz", "The result in one sentence"), [text(inv["thesis"], tag="thesis"), *val]),
                       sec("hypotheses_result", L("Was aus den Hypothesen wurde", "What became of the hypotheses"), [{"kind": "hypotheses", "view": "result", "items": [h["id"] for h in hyp]}]),
                       sec("for", L("Was dafür spricht", "What speaks for it"), [arg(inv["for"], inv["for_gap"])]), sec("against", L("Was dagegen spricht", "What speaks against it"), [arg(inv["against"], inv["against_gap"])]),
                       sec("catalysts", L("Was als Nächstes kommt", "What comes next"), [q(inv["catalysts"], L("Termine und angekündigte Schritte", "Dates and announced steps"))]),
                       sec("risks", L("Risiken", "Risks"), [q(inv["risks"], L("Risiken laut Bericht", "Risks according to the report"))]),
                       sec("must_be_true", L("Was für den Kurs stimmen müsste", "What would have to be true for the price"), [bullets(inv["must_be_true"]) if inv["must_be_true"] else text(L("Nicht berechenbar: Es fehlt ein Wert oder ein Kurs.", "Cannot be calculated: a value or a price is missing."), tag="gap")]),
                       sec("change_view", L("Was die Sicht ändern würde", "What would change the view"), [bullets(inv["change_view"])]),
                       sec("gaps", L("Was fehlt", "What is missing"), [bullets(inv["gaps"]) if inv["gaps"] else text(L("Keine Lücken bekannt.", "No gaps known."))]),
                       sec("recommendation", L("Empfehlung", "Recommendation"), [text(L(f"Vom Nutzer bestätigt: {inv['recommendation'].get('rating')}.", f"Confirmed by the user: {inv['recommendation'].get('rating')}."))] if inv["recommendation"] else [])])
