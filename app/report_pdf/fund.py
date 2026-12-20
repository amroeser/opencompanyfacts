"""The fund report: a PDF like the company report, from the stored N-PORT history (app.funds.analysis.gather).

Chapters: at a glance, composition over time, largest holdings and what changed, returns and risk of the returns, costs and
share classes, flows, risk from the portfolio (interest rates, credit, leverage, derivatives, hard-to-value assets), what the
companies held earn and cost, comparable funds by overlap, sources and method. Every sentence follows from figures by rules;
nothing is said that is not in the data, and what is missing is named.

    make(conn, printer, fund_id, options, out_dir) -> {file, pages, ...}       (app.report_pdf.worker for a job with options.fund)
    render(m) -> (html, info)                                                    (pure on the gathered dictionary)"""
from __future__ import annotations

import hashlib
import re
import time
from datetime import date
from html import escape as esc
from pathlib import Path

from app.funds.labels import ASSET, COUNTRY, DERIV, ISSUER
from app.report_pdf import charts as C
from app.report_pdf.art import art
from app.report_pdf.lang import L, is_en, na, num

NOTICE = ("Nur für Forschung und private Nutzung, keine Anlageberatung", "For research and private use only, not investment advice")
STEPS = 8          # columns of a table over time


def p(x: float | None, digits: int = 1) -> str:
    """A value already in per cent: 12.34 -> 12,3 %."""
    return na() if x is None else num(x, digits) + ("%" if is_en() else " %")


def r(x: float | None, digits: int = 1) -> str:
    """A fraction: 0.1234 -> 12,3 %."""
    return na() if x is None else p(x * 100, digits)


def usd(x: float | None) -> str:
    """Amounts in USD: billions from 1 bn on, else millions."""
    if x is None:
        return na()
    if abs(x) >= 1e9:
        return f"{num(x / 1e9, 1)} {L('Mrd. USD', 'bn USD')}"
    return f"{num(x / 1e6, 1 if abs(x) < 100e6 else 0)} {L('Mio. USD', 'm USD')}"


def day(s: str | date | None) -> str:
    from app.report_pdf.lang import MONTHS
    if not s:
        return na()
    d = s if isinstance(s, date) else date.fromisoformat(str(s)[:10])
    return f"{d.day} {MONTHS['en'][d.month - 1]} {d.year}" if is_en() else f"{d.day}. {MONTHS['de'][d.month - 1]} {d.year}"


def month(s: str) -> str:
    from app.report_pdf.lang import MONTHS
    d = date.fromisoformat(s[:10])
    return f"{MONTHS['en' if is_en() else 'de'][d.month - 1][:3]} {d.year}"


def word(words: dict, category: str, code: str) -> str:
    if code == "other":
        return L("Übrige", "Other")
    if code in ("?", "OTHER", "XX"):
        return L("ohne Angabe", "not stated")
    return esc((words.get(category) or {}).get(code) or code)


def steps(items: list, n: int = STEPS) -> list:
    """At most n items, evenly spread, always with the first and the last. Pure."""
    if len(items) <= n:
        return list(items)
    idx = sorted({round(i * (len(items) - 1) / (n - 1)) for i in range(n)})
    return [items[i] for i in idx]


class FundDoc:
    def __init__(self, m: dict):
        self.m, self.f = m, m["fund"]
        self.name = self.f["name"]
        self.pages: list[dict] = []
        self.toc: list[tuple[int, str, int]] = []
        self.art_n = 0
        self.words = m.get("words") or {}

    def page(self, body: str, cls: str = "", title: str = "", level: int = 0, part: str = "") -> int:
        self.pages.append({"body": body, "cls": cls, "part": part})
        if title:
            self.toc.append((level, title, len(self.pages)))
        return len(self.pages)

    def art(self) -> str:
        self.art_n += 1
        return art(self.f.get("series_id") or self.f["id"], self.art_n)

    def opener(self, kicker: str, head: str, text: str) -> None:
        n = self.page(f'{self.art()}<div class="veil"></div><div class="opener"><p class="kicker">{esc(kicker)}</p><h1>{esc(head)}</h1><p class="lead">{esc(text)}</p></div>', "bleed")
        self.toc.append((0, f"{kicker}: {head}", n))

    def section(self, title: str, body: str, part: str) -> int:
        return self.page(f'<p class="kicker">{esc(part)}</p><h2>{esc(title)}</h2>{body}', "text", title, 1, part)

    @staticmethod
    def table(rows: list[list[str]], head: list[str], cls: str = "") -> str:
        h = "".join(f"<th>{x}</th>" for x in head)
        return f'<table class="{cls}"><thead><tr>{h}</tr></thead><tbody>' + "".join("<tr>" + "".join(f"<td>{x}</td>" for x in row) + "</tr>" for row in rows) + "</tbody></table>"

    @staticmethod
    def figure(title: str, svg: str, note: str) -> str:
        return f'<figure><figcaption>{esc(title)}</figcaption>{svg}<p class="note">{note}</p></figure>' if svg else ""


# ---------- the main class and its figures ----------

def main_class(m: dict) -> dict | None:
    return next((c for c in m.get("classes") or [] if c["class_id"] == m.get("main_class")), None)


def class_name(c: dict) -> str:
    parts = [x for x in (c.get("name"), c.get("ticker")) if x]
    return esc(" · ".join(parts) if parts else c["class_id"])


def cheapest(m: dict) -> float | None:
    v = [c["expense_ratio"] for c in m.get("classes") or [] if c.get("expense_ratio") is not None]
    return min(v) if v else None


# ---------- pages ----------

def cover(doc: FundDoc) -> None:
    f = doc.f
    kind = L("Fondsanalyse aus den Pflichtmeldungen an die SEC", "Fund analysis from the mandatory reports to the SEC")
    head = L("Ein börsengehandelter Fonds in Zahlen", "An exchange-traded fund in figures") if f.get("is_etf") else L("Ein Fonds in Zahlen", "A fund in figures")
    sub = L(f"Was {esc(f['registrant'] or 'der Anbieter')} meldet: Bestand, Entwicklung, Kosten und Risiken, Quartal für Quartal.",
            f"What {esc(f['registrant'] or 'the provider')} reports: holdings, performance, costs and risks, quarter by quarter.")
    doc.page(f'{doc.art()}<div class="veil"></div><div class="wordmark">Open Company Facts</div><div class="opener"><p class="kicker">{head}</p><h1>{esc(doc.name)}</h1>'
             f'<p class="lead">{sub}</p></div><div class="stamp"><span>{kind}</span><span>{day(doc.m["date"])}</span><span>{L(*NOTICE)}</span></div>', "bleed cover")


def notice(doc: FundDoc) -> None:
    n = len(doc.m["history"])
    body = (f'<p class="kicker">{L("Vor dem Lesen", "Before reading")}</p><h2>{L("Wichtige Hinweise", "Important notices")}</h2>'
            f'<div class="box"><p><b>{L(*NOTICE)}.</b> ' + L("Dieses Dokument ist keine Aufforderung zum Kauf oder Verkauf von Fondsanteilen und kein Angebot. Es berücksichtigt keine persönlichen Verhältnisse. Wer danach handelt, tut das auf eigenes Risiko.",
                                                            "This document is not a request to buy or sell fund shares and not an offer. It does not take personal circumstances into account. Anyone who acts on it does so at their own risk.") + "</p></div>"
            + L("<h3>Woher die Zahlen kommen</h3><p>US-Fonds melden der Börsenaufsicht SEC jeden Monat ihren vollständigen Bestand auf dem Formular N-PORT. Öffentlich wird jede dritte Meldung, 60 Tage nach dem Stichtag. "
                f"Dieser Bericht beruht auf {n} solchen Meldungen. Renditen und Mittelflüsse stehen für jeden Monat darin, der Bestand für jedes Quartalsende.</p>",
                "<h3>Where the figures come from</h3><p>US funds report their full holdings to the Securities and Exchange Commission every month on Form N-PORT. Every third report becomes public, 60 days after its date. "
                f"This report rests on {n} such reports. Returns and flows are in them for every month, the holdings for every quarter end.</p>")
            + L("<p>Die Kosten stammen aus den Gebührentabellen der Verkaufsprospekte, die die SEC als Datensatz veröffentlicht. Kennzahlen der gehaltenen Unternehmen stammen aus deren eigenen Berichten, "
                "soweit Open Company Facts sie gespeichert hat. Der Bericht nennt jedes Mal, welchen Teil des Fonds sie abdecken.</p>",
                "<p>Costs come from the fee tables of the prospectuses, which the SEC publishes as a data set. Figures of the companies held come from their own reports, "
                "as far as Open Company Facts has stored them. The report states each time which part of the fund they cover.</p>")
            + (L(f"<h3>Woher der Text kommt</h3><p>Ein Kapitel ist von einem <b>Sprachmodell</b> geschrieben ({esc(doc.m['ai_text']['ai'].get('model') or '')}) und als solches markiert: die KI-Einschätzung. "
                 "Das Modell sah nur die Zahlen dieses Berichts. Sätze mit Zahlen, die dort nicht stehen, wurden entfernt. Alle anderen Sätze folgen aus Zahlen und festen Regeln. „n. v.“ heißt: nicht verfügbar.</p>",
                 f"<h3>Where the text comes from</h3><p>One chapter is written by a <b>language model</b> ({esc(doc.m['ai_text']['ai'].get('model') or '')}) and marked as such: the AI assessment. "
                 "The model saw only the figures of this report. Sentences with numbers that are not there were removed. All other sentences follow from figures and fixed rules. “n/a” means: not available.</p>")
               if doc.m.get("ai_text") else
               L("<h3>Woher der Text kommt</h3><p>Dieser Bericht entstand <b>ohne Sprachmodell</b>. Alle Sätze folgen aus Zahlen und festen Regeln. „n. v.“ heißt: nicht verfügbar. Fehlende Angaben werden genannt und nicht geschätzt.</p>",
                 "<h3>Where the text comes from</h3><p>This report was made <b>without a language model</b>. All sentences follow from figures and fixed rules. “n/a” means: not available. Missing data are named, not estimated.</p>"))
            + L("<h3>Was eine Rendite hier ist</h3><p>Die Monatsrenditen meldet der Fonds selbst, je Anteilsklasse und nach Kosten. Vergangene Entwicklung sagt nichts Verlässliches über die Zukunft.</p>",
                "<h3>What a return is here</h3><p>The fund reports its monthly returns itself, per share class and after costs. Past performance says nothing reliable about the future.</p>"))
    doc.page(body, "text", L("Wichtige Hinweise", "Important notices"), 1)


def summary_sentences(m: dict) -> list[str]:
    """The figures at a glance in sentences, by rules."""
    out = []
    h = m["history"]
    last, first = h[-1], h[0]
    c = main_class(m)
    if len(h) > 1 and first["net_assets"] and last["net_assets"]:
        g = last["net_assets"] / first["net_assets"] - 1
        out.append(L(f"Das Fondsvermögen lag am {day(last['date'])} bei {usd(last['net_assets'])}, {r(abs(g), 0)} {'mehr' if g >= 0 else 'weniger'} als am {day(first['date'])}.",
                     f"Net assets were {usd(last['net_assets'])} on {day(last['date'])}, {r(abs(g), 0)} {'more' if g >= 0 else 'less'} than on {day(first['date'])}."))
    if c and c["stats"].get("r_1y") is not None:
        st = c["stats"]
        out.append(L(f"Die Anteilsklasse {class_name(c)} brachte in den zwölf Monaten bis {month(st['last'])} {r(st['r_1y'])} nach Kosten.",
                     f"The share class {class_name(c)} returned {r(st['r_1y'])} after costs in the twelve months to {month(st['last'])}."))
    eq = last["equity_pct"]
    if eq is not None:
        out.append(L(f"{p(eq, 0)} des Vermögens stecken in Aktien.", f"{p(eq, 0)} of the assets are in shares.") if eq >= 50 else
                   L(f"Aktien machen {p(eq, 0)} des Vermögens aus; der Rest liegt vor allem in {word(m['words'], ASSET, max((k for k in last['asset_mix'] if k not in ('EC', 'EP', 'other')), key=lambda k: last['asset_mix'][k], default='other'))}.",
                     f"Shares make up {p(eq, 0)} of the assets; most of the rest is in {word(m['words'], ASSET, max((k for k in last['asset_mix'] if k not in ('EC', 'EP', 'other')), key=lambda k: last['asset_mix'][k], default='other'))}."))
    if last["top10_pct"] is not None:
        out.append(L(f"Die zehn größten Emittenten stehen für {p(last['top10_pct'], 0)}; die Streuung entspricht {num(last['effective_n'] or 0, 0)} gleich großen Positionen.",
                     f"The ten largest issuers account for {p(last['top10_pct'], 0)}; the spread equals {num(last['effective_n'] or 0, 0)} positions of equal size."))
    ch = [x["change_pct"] for x in h[-5:] if x["change_pct"] is not None]
    if ch:
        avg = sum(ch) / len(ch)
        out.append(L(f"Von Quartal zu Quartal wurden im Mittel {p(avg, 0)} des Bestands umgeschichtet.", f"From quarter to quarter, {p(avg, 0)} of the portfolio was exchanged on average."))
    if (e := cheapest(m)) is not None:
        out.append(L(f"Die günstigste Anteilsklasse kostet {p(e, 2)} im Jahr.", f"The cheapest share class costs {p(e, 2)} a year."))
    if (n12 := m["flows"].get("net_12m")) is not None:
        out.append(L(f"In den letzten zwölf gemeldeten Monaten flossen netto {usd(abs(n12))} {'zu' if n12 >= 0 else 'ab'}.",
                     f"In the last twelve reported months, a net {usd(abs(n12))} flowed {'in' if n12 >= 0 else 'out'}."))
    return out


def glance(doc: FundDoc) -> None:
    m = doc.m
    last = m["history"][-1]
    c = main_class(m)
    tiles = [(usd(last["net_assets"]), L(f"Fondsvermögen am {day(last['date'])}", f"Net assets on {day(last['date'])}")),
             (num(last["positions"] or 0, 0), L("Positionen", "Positions"))]
    if c and c["stats"].get("r_1y") is not None:
        tiles.append((r(c["stats"]["r_1y"]), L("Rendite 12 Monate nach Kosten", "Return 12 months after costs")))
    if c and c["stats"].get("vol_ann") is not None:
        tiles.append((r(c["stats"]["vol_ann"]), L("Schwankung pro Jahr", "Volatility per year")))
    if (e := cheapest(m)) is not None:
        tiles.append((p(e, 2), L("laufende Kosten, günstigste Klasse", "ongoing costs, cheapest class")))
    pe = ((m["fundamentals"].get("rows") or {}).get("pe") or {}).get("value")
    if pe:
        tiles.append((num(pe, 1), L("Kurs-Gewinn-Verhältnis der Aktien im Fonds", "Price-earnings ratio of the shares held")))
    body = '<div class="tiles">' + "".join(f'<div class="tile"><b>{a}</b><span>{b}</span></div>' for a, b in tiles) + "</div>"
    body += "<p>" + " ".join(summary_sentences(m)) + "</p>"
    f = doc.f
    facts = [[L("Anbieter", "Provider"), esc(f.get("registrant") or na())], [L("Art", "Type"), L("börsengehandelter Fonds", "exchange-traded fund") if f.get("is_etf") else
                                                                                   L("Investmentfonds mit börsengehandelter Anteilsklasse", "investment fund with an exchange-traded share class")
                                                                                   if any("ETF" in (c.get("name") or "").upper().split() for c in m.get("classes") or []) else L("Investmentfonds", "investment fund")],
             [L("SEC-Serie", "SEC series"), esc(f.get("series_id") or na())]]
    if f.get("index"):
        facts.append([L("Vergleichsindex laut Meldung", "Designated index in the report"), esc(f["index"])])
    facts.append([L("Meldungen im Bericht", "Reports in this report"), f"{len(m['history'])} ({day(m['history'][0]['date'])} {L('bis', 'to')} {day(last['date'])})"])
    body += "<h3>" + L("Steckbrief", "Profile") + "</h3>" + doc.table(facts, [L("Merkmal", "Item"), L("Angabe", "Detail")])
    doc.page(f'<p class="kicker">{L("Überblick", "Overview")}</p><h2>{L("Auf einen Blick", "At a glance")}</h2>{body}', "text", L("Auf einen Blick", "At a glance"), 1, "A")


def mix_table(doc: FundDoc, key: str, category: str, n: int = 9) -> str:
    """Rows: the largest entries of the newest filing (and those that were large earlier), columns: filings over time."""
    h = steps(doc.m["history"])
    last = h[-1][key] or {}
    keys = [k for k, _ in sorted(last.items(), key=lambda x: -abs(x[1])) if k != "other"][:n]
    for x in h:
        for k, v in sorted((x[key] or {}).items(), key=lambda t: -abs(t[1])):
            if k not in keys and k != "other" and abs(v) >= 5 and len(keys) < n + 3:
                keys.append(k)
    rows = []
    for k in keys:
        name = word(doc.words, category, k) if category else esc(k)
        rows.append([name] + [p((x[key] or {}).get(k), 1) if (x[key] or {}).get(k) is not None else "–" for x in h])
    rest = [100 - sum((x[key] or {}).get(k, 0) for k in keys) if x[key] else None for x in h]
    if any(v is not None and abs(v) >= 0.05 for v in rest):
        rows.append([L("Übrige und Kasse", "Other and cash")] + [p(v, 1) if v is not None else "–" for v in rest])
    return doc.table(rows, [L("in % des Vermögens", "in % of net assets")] + [month(x["date"]) for x in h], "num small")


def composition(doc: FundDoc) -> None:
    m, part = doc.m, L("Zusammensetzung", "Composition")
    h = m["history"]
    doc.opener(L("Kapitel 1", "Chapter 1"), L("Was der Fonds hält", "What the fund holds"),
               L("Anlageklassen, Branchen und Länder, und wie sie sich über die Zeit verschoben haben.", "Asset classes, sectors and countries, and how they shifted over time."))
    first, last = h[0], h[-1]
    txt = ""
    if len(h) > 1:
        d_eq = (last["equity_pct"] or 0) - (first["equity_pct"] or 0)
        txt = L(f"<p>Der Aktienanteil lag am {day(first['date'])} bei {p(first['equity_pct'], 0)} und am {day(last['date'])} bei {p(last['equity_pct'], 0)}"
                f"{', also fast unverändert' if abs(d_eq) < 3 else ''}.</p>",
                f"<p>The share of equities was {p(first['equity_pct'], 0)} on {day(first['date'])} and {p(last['equity_pct'], 0)} on {day(last['date'])}"
                f"{', so almost unchanged' if abs(d_eq) < 3 else ''}.</p>")
    body = txt + mix_table(doc, "asset_mix", ASSET)
    body += L("<p class=\"note\">Anlageklassen in den Worten der SEC. Derivate stehen mit ihrem Marktwert, nicht mit ihrem Nennwert, und können negativ sein.</p>",
              "<p class=\"note\">Asset classes in the SEC's words. Derivatives are shown at market value, not notional, and can be negative.</p>")
    body += "<h3>" + L("Emittenten", "Issuers") + "</h3>" + mix_table(doc, "issuer_mix", ISSUER, 6)
    doc.section(L("Anlageklassen im Zeitverlauf", "Asset classes over time"), body, part)

    sec = [x for x in h if x["sectors"]]
    if sec:
        cov = last["matched_pct"] or 0
        eq = last["equity_pct"] or 0
        body = L(f"<p>Branchen kennt der Bericht für die Aktien der Unternehmen, die Open Company Facts führt: zuletzt {p(cov, 0)} des Vermögens"
                 f"{f', also {r(cov / eq, 0)} des Aktienteils' if eq > 0 else ''}. Die Einteilung folgt der offenen Branchensystematik OICS.</p>",
                 f"<p>The report knows sectors for the shares of companies that Open Company Facts holds: lately {p(cov, 0)} of the assets"
                 f"{f', that is {r(cov / eq, 0)} of the equity part' if eq > 0 else ''}. The classification follows the open sector taxonomy OICS.</p>")
        body += mix_table(doc, "sectors", "", 11)
        body += L("<p class=\"note\">Die Summe bleibt unter 100 %, weil nur der abgedeckte Teil eine Branche hat.</p>", "<p class=\"note\">The sum stays below 100% because only the covered part has a sector.</p>")
        doc.section(L("Branchen im Zeitverlauf", "Sectors over time"), body, part)

    body = mix_table(doc, "country_mix", COUNTRY, 10)
    top = sorted(((k, v) for k, v in (last["country_mix"] or {}).items() if k not in ("other", "?")), key=lambda x: -x[1])
    if top:
        body = L(f"<p>Das größte Land ist {word(doc.words, COUNTRY, top[0][0])} mit {p(top[0][1], 0)} des Vermögens.</p>",
                 f"<p>The largest country is {word(doc.words, COUNTRY, top[0][0])} with {p(top[0][1], 0)} of the assets.</p>") + body
    body += L("<p class=\"note\">Land: wo der Emittent seinen Sitz hat, wie der Fonds es meldet; Ländernamen in den Worten der SEC.</p>",
              "<p class=\"note\">Country: where the issuer is organised, as the fund reports it; country names in the SEC's words.</p>")
    doc.section(L("Länder im Zeitverlauf", "Countries over time"), body, part)

    rows = [[day(x["date"]), usd(x["net_assets"]), num(x["positions"] or 0, 0), num(x["issuers"] or 0, 0), p(x["top10_pct"], 1), num(x["effective_n"] or 0, 0),
             p(x["change_pct"], 0) if x["change_pct"] is not None else "–"] for x in steps(h, 12)]
    body = L("<p>Konzentration und Umschichtung je Meldung. „Umgeschichtet“ ist der Teil des Bestands, der gegenüber der vorigen Meldung ausgetauscht wurde: "
             "die halbe Summe der Gewichtsänderungen aller Emittenten. Kursbewegungen zählen mit; ein Indexfonds liegt deshalb selten bei null.</p>",
             "<p>Concentration and turnover per report. “Exchanged” is the part of the portfolio that changed against the previous report: "
             "half the sum of the weight changes of all issuers. Price moves count too, so an index fund is rarely at zero.</p>")
    body += doc.table(rows, [L("Stichtag", "Date"), L("Vermögen", "Net assets"), L("Positionen", "Positions"), L("Emittenten", "Issuers"), L("Top 10", "Top 10"),
                             L("gleich große Positionen", "equal-sized positions"), L("umgeschichtet", "exchanged")], "num small")
    t10 = [(month(x["date"]), x["top10_pct"]) for x in steps(h, 12) if x["top10_pct"] is not None]
    body += doc.figure(L("Anteil der zehn größten Emittenten", "Share of the ten largest issuers"), C.line(t10, L("Top 10", "Top 10"), fmt=lambda v: p(v, 0)), L("in % des Vermögens", "in % of net assets"))
    doc.section(L("Konzentration und Umschichtung", "Concentration and turnover"), body, part)


def holdings(doc: FundDoc) -> None:
    m, part = doc.m, L("Bestand", "Holdings")
    top = m.get("top") or []
    rows = [[str(i), esc(t["name"]), word(doc.words, ASSET, t.get("asset") or "?"), word(doc.words, COUNTRY, t.get("country") or "?"), p(t["pct"], 2)] for i, t in enumerate(top[:20], 1)]
    body = L(f"<p>Die zwanzig größten Emittenten am {day(m['history'][-1]['date'])}. Mehrere Wertpapiere eines Emittenten (Anleihen, Aktiengattungen) zählen zusammen.</p>",
             f"<p>The twenty largest issuers on {day(m['history'][-1]['date'])}. Several securities of one issuer (bonds, share classes) count together.</p>")
    body += doc.table(rows, ["#", L("Emittent", "Issuer"), L("Anlageklasse", "Asset class"), L("Land", "Country"), L("Anteil", "Weight")], "num small")
    doc.section(L("Die größten Positionen", "The largest positions"), body, part)
    ch = m.get("changes") or []
    if ch:
        kind = {"new": L("neu", "new"), "out": L("verkauft oder unter den 25 größten heraus", "sold or out of the largest 25"), "up": L("aufgestockt", "increased"), "down": L("verringert", "reduced")}
        rows = [[esc(x["name"]), p(x["before"], 2) if x["before"] is not None else "–", p(x["after"], 2) if x["after"] is not None else "–", ("+" if x["delta"] > 0 else "") + num(x["delta"], 2), kind[x["kind"]]] for x in ch]
        body = L(f"<p>Die größten Verschiebungen unter den 25 größten Emittenten zwischen dem {day(m['changes_from'])} und dem {day(m['history'][-1]['date'])}, in Prozentpunkten des Vermögens.</p>",
                 f"<p>The largest shifts among the 25 largest issuers between {day(m['changes_from'])} and {day(m['history'][-1]['date'])}, in percentage points of net assets.</p>")
        body += doc.table(rows, [L("Emittent", "Issuer"), L("vorher", "before"), L("nachher", "after"), L("Änderung", "change"), L("Art", "kind")], "num small")
        doc.section(L("Was sich zuletzt geändert hat", "What changed lately"), body, part)


def performance(doc: FundDoc) -> None:
    m, part = doc.m, L("Wertentwicklung", "Performance")
    c = main_class(m)
    doc.opener(L("Kapitel 2", "Chapter 2"), L("Was der Fonds gebracht hat", "What the fund returned"),
               L("Renditen nach Kosten, Schwankung, Verluste, und was die Anteilsklassen kosten.", "Returns after costs, volatility, losses, and what the share classes cost."))
    if not c:
        doc.section(L("Renditen", "Returns"), L("<p>Der Fonds hat keine Monatsrenditen gemeldet.</p>", "<p>The fund reported no monthly returns.</p>"), part)
        return
    st = c["stats"]
    level, pts = 100.0, [[c["series"][0]["month"], 100.0]]
    for x in c["series"]:
        level *= 1 + x["r"]
        pts.append([x["month"], level])
    body = L(f"<p>Gezeigt ist die Anteilsklasse {class_name(c)}, die mit der längsten lückenlosen Reihe ({st['months']} Monate, {month(st['first'])} bis {month(st['last'])}). "
             "Alle Renditen sind nach den Kosten der Klasse und mit wieder angelegten Ausschüttungen.</p>",
             f"<p>Shown is the share class {class_name(c)}, the one with the longest unbroken record ({st['months']} months, {month(st['first'])} to {month(st['last'])}). "
             "All returns are after the class's costs and with distributions reinvested.</p>")
    body += doc.figure(L("Wert von 100 am Anfang der Reihe", "Value of 100 at the start of the record"), C.price(pts, [("100", 100.0, C.MUTED)], L("Wertentwicklung", "Performance")), L("Monatsende, nach Kosten", "month end, after costs"))
    rows = [[L("3 Monate", "3 months"), r(st.get("r_3m"))], [L("6 Monate", "6 months"), r(st.get("r_6m"))], [L("12 Monate", "12 months"), r(st.get("r_1y"))],
            [L("3 Jahre, pro Jahr", "3 years, per year"), r(st.get("r_3y_ann"))], [L("5 Jahre, pro Jahr", "5 years, per year"), r(st.get("r_5y_ann"))],
            [L("ganze Reihe, pro Jahr", "whole record, per year"), r(st.get("r_all_ann"))]]
    body += doc.table(rows, [L("Zeitraum", "Period"), L("Rendite", "Return")], "num small")
    doc.section(L("Renditen", "Returns"), body, part)

    rows = [[L("Schwankung (Standardabweichung pro Jahr)", "Volatility (standard deviation per year)"), r(st.get("vol_ann"))],
            [L("größter Verlust vom Höchststand", "largest fall from a high"), r(st.get("max_drawdown")) + (f" ({month(st['drawdown_from'])} {L('bis', 'to')} {month(st['drawdown_to'])})" if st.get("drawdown_to") else "")],
            [L("bester Monat", "best month"), r(st.get("best"))], [L("schlechtester Monat", "worst month"), r(st.get("worst"))],
            [L("Monate mit Gewinn", "months with a gain"), r(st.get("positive_share"), 0)],
            [L("Sharpe-Quote (Mehrertrag über den sicheren Zins je Schwankung)", "Sharpe ratio (excess over the risk-free rate per volatility)"), num(st["sharpe"], 2) if st.get("sharpe") is not None else na()]]
    if st.get("beta") is not None:
        rows += [[L("Beta zum US-Aktienmarkt", "Beta to the US stock market"), num(st["beta"], 2)], [L("Alpha pro Jahr", "Alpha per year"), r(st.get("alpha_ann"))],
                 [L("Erklärter Anteil (R²)", "Explained share (R²)"), r(st.get("r2"), 0)]]
    body = doc.table(rows, [L("Kennzahl", "Measure"), L("Wert", "Value")], "num small")
    if st.get("beta") is not None:
        b = st["beta"]
        body += L(f"<p>Ein Beta von {num(b, 2)} heißt: Bewegte sich der US-Aktienmarkt um 1 %, bewegte sich der Fonds im Mittel um {num(b, 2)} %. "
                  f"{'Der Markt erklärt die Monatsrenditen fast ganz.' if (st.get('r2') or 0) >= 0.9 else 'Der Markt erklärt die Monatsrenditen nur zum Teil; der Fonds geht eigene Wege.' if (st.get('r2') or 0) < 0.6 else ''}</p>",
                  f"<p>A beta of {num(b, 2)} means: when the US stock market moved by 1%, the fund moved by {num(b, 2)}% on average. "
                  f"{'The market explains the monthly returns almost fully.' if (st.get('r2') or 0) >= 0.9 else 'The market explains the monthly returns only in part; the fund goes its own way.' if (st.get('r2') or 0) < 0.6 else ''}</p>")
    body += L("<p class=\"note\">Sicherer Zins und US-Aktienmarkt: Kenneth R. French Data Library (einmonatige US-Schatzwechsel, Gesamtmarkt).</p>",
              "<p class=\"note\">Risk-free rate and US stock market: Kenneth R. French Data Library (one-month US Treasury bills, total market).</p>")
    doc.section(L("Schwankung und Verluste", "Volatility and losses"), body, part)

    ys = m.get("calendar_years") or []
    if ys:
        mk = {y["year"]: y for y in m.get("market_years") or []}
        rows = [[str(y["year"]) + (L(" (Teiljahr)", " (part year)") if y["partial"] else ""), r(y["return"]), r(mk[y["year"]]["return"]) if y["year"] in mk and mk[y["year"]]["months"] == y["months"] else na()] for y in ys]
        body = doc.table(rows, [L("Jahr", "Year"), L("Fonds", "Fund"), L("US-Aktienmarkt", "US stock market")], "num small")
        body += doc.figure(L("Rendite je Kalenderjahr", "Return per calendar year"), C.bars([(str(y["year"]), y["return"] * 100) for y in ys], L("Jahresrenditen", "Annual returns"), fmt=lambda v: p(v, 1)), L("in %, nach Kosten; ein Teiljahr ist nicht mit einem ganzen vergleichbar", "in %, after costs; a part year is not comparable with a full year"))
        doc.section(L("Kalenderjahre", "Calendar years"), body, part)

    cls = m.get("classes") or []
    rows = [[class_name(k), p(k.get("expense_ratio"), 2), p(k.get("max_sales_load"), 2) if k.get("max_sales_load") else "–", r(k["stats"].get("r_1y")), r(k["stats"].get("r_3y_ann"))] for k in cls[:14]]
    body = L("<p>Jede Anteilsklasse hält dasselbe Portfolio; sie unterscheiden sich in den Kosten, und das zeigt sich in der Rendite. Laufende Kosten nach Gebührenverzicht des Anbieters, "
             "aus dem jüngsten Verkaufsprospekt.</p>",
             "<p>Every share class holds the same portfolio; they differ in their costs, and that shows in the return. Ongoing costs after fee waivers by the provider, "
             "from the latest prospectus.</p>")
    body += doc.table(rows, [L("Anteilsklasse", "Share class"), L("laufende Kosten p. a.", "ongoing costs p.a."), L("Ausgabeaufschlag max.", "max. sales charge"), L("12 Monate", "12 months"), L("3 Jahre p. a.", "3 years p.a.")], "num small")
    if all(k.get("expense_ratio") is None for k in cls):
        body += L("<p>Für diesen Fonds liegt kein Prospekt mit maschinenlesbarer Gebührentabelle vor; die Kosten sind deshalb nicht genannt.</p>",
                  "<p>No prospectus with a machine-readable fee table is available for this fund, so the costs are not stated.</p>")
    doc.section(L("Kosten und Anteilsklassen", "Costs and share classes"), body, part)


def flows(doc: FundDoc) -> None:
    m, part = doc.m, L("Mittelflüsse", "Flows")
    fl = m["flows"]["months"]
    if not fl:
        return
    q: dict[str, float] = {}
    for x in fl:
        d = date.fromisoformat(x["month"])
        q.setdefault(f"Q{(d.month - 1) // 3 + 1} {str(d.year)[2:]}", 0.0)
        q[f"Q{(d.month - 1) // 3 + 1} {str(d.year)[2:]}"] += x["net"]
    items = list(q.items())[-12:]
    n12 = m["flows"].get("net_12m")
    body = L("<p>Mittelflüsse sind Geld, das Anleger in den Fonds einzahlen (Verkauf neuer Anteile und wieder angelegte Ausschüttungen) oder abziehen (Rücknahmen). "
             "Sie zeigen, ob ein Fonds Vertrauen gewinnt oder verliert, unabhängig von der Kursentwicklung.</p>",
             "<p>Flows are money that investors pay into the fund (sales of new shares and reinvested distributions) or take out (redemptions). "
             "They show whether a fund gains or loses trust, independently of its price performance.</p>")
    if n12 is not None:
        body += L(f"<p>In den letzten zwölf gemeldeten Monaten flossen netto {usd(abs(n12))} {'zu' if n12 >= 0 else 'ab'}, "
                  f"{p(abs(m['flows']['net_12m_pct'] or 0), 1)} des Fondsvermögens.</p>",
                  f"<p>In the last twelve reported months, a net {usd(abs(n12))} flowed {'in' if n12 >= 0 else 'out'}, "
                  f"{p(abs(m['flows']['net_12m_pct'] or 0), 1)} of net assets.</p>")
    body += doc.figure(L("Netto-Mittelfluss je Quartal", "Net flow per quarter"), C.bars([(k, v / 1e6) for k, v in items], L("Mittelflüsse", "Flows"), fmt=lambda v: num(v, 0)), L("in Mio. USD", "in m USD"))
    na_pts = [(month(x["date"]), (x["net_assets"] or 0) / 1e9) for x in steps(m["history"], 12) if x["net_assets"]]
    body += doc.figure(L("Fondsvermögen", "Net assets"), C.line(na_pts, L("Fondsvermögen", "Net assets"), fmt=lambda v: num(v, 1)), L("in Mrd. USD; es ändert sich durch Mittelflüsse und Kursbewegungen", "in bn USD; it changes with flows and price moves"))
    doc.section(L("Mittelflüsse und Fondsvermögen", "Flows and net assets"), body, part)


def risk(doc: FundDoc) -> None:
    m, part = doc.m, L("Risiko", "Risk")
    rk, debt = m.get("risk") or {}, m.get("debt")
    last = m["history"][-1]
    nav = last["net_assets"] or 0
    doc.opener(L("Kapitel 3", "Chapter 3"), L("Was im Bestand steckt", "What lies in the portfolio"),
               L("Zinsen, Kredit, Hebel, Derivate und schwer bewertbare Anlagen, und was die gehaltenen Unternehmen verdienen.", "Interest rates, credit, leverage, derivatives and assets that are hard to value, and what the companies held earn."))
    rows = []
    if last.get("leverage"):
        rows.append([L("Bilanzsumme je Dollar Fondsvermögen (Hebel)", "Total assets per dollar of net assets (leverage)"), num(last["leverage"], 2)])
    if rk.get("borrowings"):
        rows.append([L("Kredite des Fonds", "Borrowings of the fund"), usd(rk["borrowings"])])
    rows.append([L("Anlagen ohne Marktpreis (Bewertungsstufe 3)", "Assets without a market price (fair value level 3)"), p(rk.get("level3_pct"), 2)])
    rows.append([L("Wertpapiere mit Verkaufsbeschränkung", "Restricted securities"), p(rk.get("restricted_pct"), 2)])
    if rk.get("lent_usd"):
        rows.append([L("verliehene Wertpapiere", "Securities on loan"), f"{usd(rk['lent_usd'])} ({p(rk['lent_usd'] / nav * 100 if nav else None, 1)})"])
    for k, v in sorted((rk.get("derivatives") or {}).items(), key=lambda x: -x[1]["n"]):
        rows.append([L("Derivate: ", "Derivatives: ") + word(doc.words, DERIV, k), f"{num(v['n'], 0)} {L('Positionen', 'positions')}, {L('Marktwert', 'market value')} {p(v['pct'], 2)}"])
    body = doc.table(rows, [L("Merkmal", "Item"), L("Wert", "Value")], "num small")
    body += L("<p>Stufe 3 heißt: Für die Anlage gibt es keinen beobachtbaren Preis, der Fonds bewertet sie mit einem eigenen Modell. Je höher der Anteil, desto unsicherer ist der ausgewiesene Wert.</p>",
              "<p>Level 3 means: there is no observable price for the asset, the fund values it with its own model. The higher the share, the less certain the reported value.</p>")
    doc.section(L("Hebel, Derivate und Bewertung", "Leverage, derivatives and valuation"), body, part)

    if rk.get("dv100") or debt:
        body = ""
        if debt:
            body += doc.table([[L("Anleihen und Kredite im Bestand", "Bonds and loans held"), p(debt["pct"], 1)],
                               [L("Restlaufzeit im Mittel", "Average time to maturity"), f"{num(debt['maturity_years'], 1)} {L('Jahre', 'years')}" if debt.get("maturity_years") is not None else na()],
                               [L("Kupon im Mittel", "Average coupon"), p(debt.get("coupon"), 2)],
                               [L("mit festem Kupon", "with a fixed coupon"), p(debt.get("fixed_pct"), 1)],
                               [L("in Zahlungsverzug", "in default"), p(debt.get("default_pct"), 2)]], [L("Merkmal", "Item"), L("Wert", "Value")], "num small")
        if rk.get("dv100") and nav:
            tot = sum(sum(v or 0 for v in c.values()) for c in rk["dv100"].values())
            body += L(f"<p>Stiegen alle Zinsen um einen Prozentpunkt, verlöre der Bestand nach Rechnung des Fonds {usd(abs(tot))}, also {p(abs(tot) / nav * 100, 1)} seines Wertes. "
                      "Das entspricht in etwa der Zinsbindungsdauer (Duration) in Jahren.</p>",
                      f"<p>If all interest rates rose by one percentage point, the portfolio would lose {usd(abs(tot))} by the fund's own calculation, that is {p(abs(tot) / nav * 100, 1)} of its value. "
                      "This roughly equals the duration in years.</p>")
            lab = {"3m": L("3 Monate", "3 months"), "1y": L("1 Jahr", "1 year"), "5y": L("5 Jahre", "5 years"), "10y": L("10 Jahre", "10 years"), "30y": L("30 Jahre", "30 years")}
            rows = [[esc(ccy)] + [usd(c.get(k)) if c.get(k) else "–" for k in lab] for ccy, c in sorted(rk["dv100"].items(), key=lambda x: -sum(abs(v or 0) for v in x[1].values()))[:5]]
            body += doc.table(rows, [L("Währung", "Currency")] + list(lab.values()), "num small")
            body += L("<p class=\"note\">Wertänderung bei einem Anstieg der Zinsen um einen Prozentpunkt im jeweiligen Laufzeitbereich, wie der Fonds sie meldet (DV100).</p>",
                      "<p class=\"note\">Change in value for a one percentage point rise of rates in each maturity range, as the fund reports it (DV100).</p>")
        for key, name in (("spread_ig", L("Anleihen guter Bonität", "investment-grade bonds")), ("spread_hy", L("Anleihen schwacher Bonität", "non-investment-grade bonds"))):
            c = rk.get(key)
            if c and nav:
                tot = sum(v or 0 for v in c.values())
                body += L(f"<p>Weitete sich der Risikoaufschlag für {name} um 0,01 Prozentpunkte, änderte sich der Wert um {usd(tot)} ({p(tot / nav * 100, 3)}).</p>",
                          f"<p>If the credit spread of {name} widened by 0.01 percentage points, the value would change by {usd(tot)} ({p(tot / nav * 100, 3)}).</p>")
        doc.section(L("Zinsen und Kredit", "Interest rates and credit"), body, part)

    fu = m["fundamentals"]
    rows_d = fu.get("rows") or {}
    if rows_d:
        names = {"pe": L("Kurs-Gewinn-Verhältnis", "Price-earnings ratio"), "pb": L("Kurs-Buchwert-Verhältnis", "Price-to-book ratio"), "ev_ebitda": L("Unternehmenswert zu EBITDA", "Enterprise value to EBITDA"),
                 "dividend_yield": L("Dividendenrendite", "Dividend yield"), "fcf_yield": L("Rendite des freien Cashflows", "Free cash flow yield"), "roe": L("Eigenkapitalrendite", "Return on equity"),
                 "operating_margin": L("operative Marge", "Operating margin"), "net_margin": L("Nettomarge", "Net margin"), "revenue_growth": L("Umsatzwachstum", "Revenue growth"),
                 "eps_growth": L("Wachstum des Gewinns je Aktie", "Earnings per share growth"), "net_debt_to_ebitda": L("Nettoschulden zu EBITDA", "Net debt to EBITDA"),
                 "equity_ratio": L("Eigenkapitalquote", "Equity ratio"), "quality": L("Qualitätswert (0 bis 100)", "Quality score (0 to 100)"), "piotroski": L("Piotroski-Wert (0 bis 9)", "Piotroski score (0 to 9)"),
                 "altman": L("Altman-Z-Wert", "Altman Z-score")}
        how = {"harmonic": L("gewichtetes harmonisches Mittel", "weighted harmonic mean"), "mean": L("gewichteter Durchschnitt", "weighted average"), "median": L("gewichteter Median", "weighted median")}
        ratio = {"dividend_yield", "fcf_yield", "roe", "operating_margin", "net_margin", "revenue_growth", "eps_growth", "equity_ratio"}
        rows = [[names[k], r(v["value"]) if k in ratio else num(v["value"], 1), p(v["covered_pct"], 0), how[v["method"]]] for k, v in rows_d.items() if k in names]
        eq = last["equity_pct"] or 0
        body = L(f"<p>Was die Aktien im Fonds zusammen kosten und verdienen, gerechnet aus den Berichten der Unternehmen, die Open Company Facts führt ({fu['companies']} Unternehmen). "
                 f"Die Spalte „abgedeckt“ nennt, auf welchem Teil des Fondsvermögens die Zahl beruht; der Aktienteil liegt bei {p(eq, 0)}.</p>",
                 f"<p>What the shares in the fund cost and earn together, calculated from the reports of the companies that Open Company Facts holds ({fu['companies']} companies). "
                 f"The column “covered” states the part of net assets the figure rests on; the equity part is {p(eq, 0)}.</p>")
        body += doc.table(rows, [L("Kennzahl", "Measure"), L("Wert", "Value"), L("abgedeckt", "covered"), L("Rechenweg", "Method")], "num small")
        body += L("<p>Das Kurs-Gewinn-Verhältnis des Fonds ist das harmonische Mittel: der Preis, den der Fonds für einen Dollar Gewinn seiner Unternehmen zahlt. Unternehmen mit Verlust bleiben dabei außen vor. "
                  "Quoten wie die Marge stehen als gewichteter Median, damit einzelne Ausreißer das Bild nicht verzerren.</p>",
                  "<p>The fund's price-earnings ratio is the harmonic mean: the price the fund pays for one dollar of its companies' earnings. Companies with a loss are left out. "
                  "Ratios such as the margin are shown as the weighted median, so that single outliers do not distort the picture.</p>")
        doc.section(L("Was die Unternehmen im Fonds verdienen", "What the companies in the fund earn"), body, part)


def peers(doc: FundDoc) -> None:
    m, part = doc.m, L("Vergleich", "Comparison")
    ps = m.get("peers") or []
    doc.opener(L("Kapitel 4", "Chapter 4"), L("Wer dasselbe hält", "Who holds the same"),
               L("Vergleichsfonds nach Überschneidung der Bestände, nicht nach einer Kategorie.", "Comparable funds by overlap of holdings, not by a category."))
    if not ps:
        doc.section(L("Vergleichsfonds", "Comparable funds"), L("<p>Kein anderer Fonds hält mindestens 5 % desselben Bestands.</p>", "<p>No other fund holds at least 5% of the same portfolio.</p>"), part)
        return
    c = main_class(m)
    rows = [[esc(x["name"]) + (" (ETF)" if x["is_etf"] else ""), p(x["overlap_pct"], 0), usd(x["total_net_assets"]), r(x.get("r_1y")), r(x.get("r_3y_ann")), r(x.get("vol_ann")), p(x.get("cost"), 2) if x.get("cost") is not None else na()] for x in ps]
    if c:
        rows.insert(0, [f"<b>{esc(doc.name)}</b>", "100 %" if not is_en() else "100%", usd(m["history"][-1]["net_assets"]), r(c["stats"].get("r_1y")), r(c["stats"].get("r_3y_ann")), r(c["stats"].get("vol_ann")), p(cheapest(m), 2) if cheapest(m) is not None else na()])
    body = L("<p>Überschneidung: Für jeden gemeinsamen Emittenten zählt das kleinere der beiden Gewichte; die Summe ist der Teil des Vermögens, den beide Fonds gleich halten. "
             "Gesucht wurde unter der jüngsten Meldung jedes US-Fonds. Renditen: Anteilsklasse mit der längsten Reihe; Kosten: günstigste Klasse.</p>",
             "<p>Overlap: for every common issuer the smaller of the two weights counts; the sum is the part of the assets both funds hold alike. "
             "The search covered the latest report of every US fund. Returns: the share class with the longest record; costs: the cheapest class.</p>")
    body += doc.table(rows, [L("Fonds", "Fund"), L("Überschneidung", "Overlap"), L("Vermögen", "Net assets"), L("12 Monate", "12 months"), L("3 Jahre p. a.", "3 years p.a."), L("Schwankung", "Volatility"), L("Kosten", "Costs")], "num small")
    near = [x for x in ps if x["overlap_pct"] >= 90]
    if near:
        body += L(f"<p>{len(near)} {'Fonds hält' if len(near) == 1 else 'Fonds halten'} fast denselben Bestand (90 % und mehr). Das sind oft Schwesterfonds desselben Anbieters oder Fonds auf denselben Index; "
                  "dann entscheiden vor allem die Kosten.</p>",
                  f"<p>{len(near)} {'fund holds' if len(near) == 1 else 'funds hold'} almost the same portfolio (90% or more). These are often sister funds of the same provider or funds on the same index; "
                  "then costs decide above all.</p>")
    doc.section(L("Vergleichsfonds", "Comparable funds"), body, part)


def ai_html(text: str) -> str:
    """The model's text as HTML: '## ' lines become headings, **x** bold; citation marks go (every figure was checked against
    the facts, which are the figures of this report). Pure."""
    out = []
    for block in re.split(r"\n\s*\n", re.sub(r"\s*\[F\d+(?:\s*,\s*F\d+)*\]", "", text.strip())):
        for line in block.split("\n"):
            line = line.strip()
            if not line:
                continue
            h = re.match(r"^#{1,4}\s*(.+)$", line)
            body = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc(h.group(1) if h else re.sub(r"^[-*]\s+", "", line)))
            out.append(f"<h3>{body}</h3>" if h else f"<p>{body}</p>")
    return "".join(out)


def assessment(doc: FundDoc) -> None:
    t = doc.m.get("ai_text")
    if not t:
        return
    removed = len(t["check"].get("removed_sentences") or [])
    note = L(f"Geschrieben von einem Sprachmodell ({esc(t['ai'].get('model') or '')}) am {day(t['created_at'][:10])} aus den Zahlen der Meldung vom {day(t['as_of'])}. "
             f"Jede Zahl wurde mit diesen Zahlen abgeglichen{f'; {removed} Satz ohne Beleg wurde entfernt' if removed == 1 else f'; {removed} Sätze ohne Beleg wurden entfernt' if removed else ''}. Keine Anlageberatung.",
             f"Written by a language model ({esc(t['ai'].get('model') or '')}) on {day(t['created_at'][:10])} from the figures of the report dated {day(t['as_of'])}. "
             f"Every number was checked against those figures{f'; {removed} sentence without support was removed' if removed == 1 else f'; {removed} sentences without support were removed' if removed else ''}. Not investment advice.")
    body = f'<div class="box"><p><b>{L("KI-Text", "AI text")}.</b> {note}</p></div>' + ai_html(t["text"])
    doc.page(f'<p class="kicker">{L("Überblick", "Overview")}</p><h2>{L("KI-Einschätzung", "AI assessment")}</h2>{body}', "text", L("KI-Einschätzung", "AI assessment"), 1, "A")


def appendix(doc: FundDoc) -> None:
    part = L("Anhang", "Appendix")
    f = doc.f
    cik = f.get("filer_cik")
    rows = [[L("Bestand, Renditen, Mittelflüsse, Risiko", "Holdings, returns, flows, risk"), L("U.S. SEC, Form-N-PORT-Datensätze, gemeinfrei", "U.S. SEC, Form N-PORT data sets, public domain") + ' <a href="https://www.sec.gov/data-research/sec-markets-data/form-n-port-data-sets">sec.gov/data-research/sec-markets-data/form-n-port-data-sets</a>'],
            [L("Kosten, Anteilsklassen", "Costs, share classes"), L("U.S. SEC, Datensätze der Risk/Return Summaries der Fondsprospekte, gemeinfrei", "U.S. SEC, Mutual Fund Prospectus Risk/Return Summary data sets, public domain")],
            [L("Bezeichnungen der Codes", "Names of the codes"), L("U.S. SEC, Form N-PORT XML Technical Specification", "U.S. SEC, Form N-PORT XML Technical Specification")],
            [L("Sicherer Zins, US-Aktienmarkt", "Risk-free rate, US stock market"), "Kenneth R. French Data Library"],
            [L("Kennzahlen der Unternehmen", "Company figures"), L("Geschäftsberichte der Unternehmen, gespeichert in Open Company Facts", "Annual reports of the companies, stored in Open Company Facts")]]
    if cik:
        rows.append([L("Meldungen dieses Fonds", "Reports of this fund"), f'<a href="https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&amp;CIK={esc(cik)}&amp;type=NPORT">sec.gov EDGAR, CIK {esc(cik)}</a>'])
    body = doc.table(rows, [L("Was", "What"), L("Quelle", "Source")], "src")
    body += L("<h3>Grenzen</h3><ul><li>Die SEC veröffentlicht nur jede dritte Monatsmeldung, mit 60 Tagen Abstand. Der Bestand kann sich seither geändert haben.</li>"
              "<li>Emittenten werden über LEI, CUSIP oder Namen zusammengeführt. Schreibt ein Fonds denselben Emittenten verschieden, zählt er doppelt.</li>"
              "<li>Branchen und Kennzahlen gibt es nur für Unternehmen, die Open Company Facts führt. Der abgedeckte Teil steht jeweils dabei.</li>"
              "<li>Fonds ohne US-Zulassung (zum Beispiel europäische OGAW) melden nicht an die SEC und fehlen.</li></ul>",
              "<h3>Limits</h3><ul><li>The SEC publishes only every third monthly report, 60 days later. The holdings may have changed since.</li>"
              "<li>Issuers are joined by LEI, CUSIP or name. If a fund writes the same issuer in different ways, it counts twice.</li>"
              "<li>Sectors and company figures exist only for companies that Open Company Facts holds. The covered part is always stated.</li>"
              "<li>Funds without US registration (for example European UCITS) do not report to the SEC and are missing.</li></ul>")
    body += L("<h3>Schriften und Grafik</h3><p>IBM Plex Sans und IBM Plex Serif, © IBM Corp., SIL Open Font License 1.1. Grafiken und Diagramme: eigene.</p>",
              "<h3>Fonts and graphics</h3><p>IBM Plex Sans and IBM Plex Serif, © IBM Corp., SIL Open Font License 1.1. Graphics and charts: own.</p>")
    doc.section(L("Quellen und Grenzen", "Sources and limits"), body, part)


def render(m: dict) -> tuple[str, dict]:
    from app.report_pdf import html as H
    doc = FundDoc(m)
    cover(doc)
    notice(doc)
    doc.page("", "text toc-page")
    at = len(doc.pages)
    glance(doc)
    assessment(doc)
    composition(doc)
    holdings(doc)
    performance(doc)
    flows(doc)
    risk(doc)
    peers(doc)
    appendix(doc)
    items = "".join(f'<li class="l{lv}"><a href="#p{n}">{esc(t)}</a><i></i><span>{n}</span></li>' for lv, t, n in sorted(doc.toc, key=lambda x: (x[2], x[0])) if n != at)
    doc.pages[at - 1]["body"] = f'<p class="kicker">{L("Orientierung", "Orientation")}</p><h2>{L("Inhalt", "Contents")}</h2><ul class="toc">{items}</ul>'
    parts = list(dict.fromkeys(x.get("part") or "" for x in doc.pages))
    out = []
    for i, pg in enumerate(doc.pages, start=1):
        foot = "" if "bleed" in pg["cls"] else f'<footer><span>{esc(doc.name)} · {day(m["date"])}</span><span>{L(*NOTICE)}</span><span>{i}</span></footer>'
        out.append(f'<section class="page {pg["cls"]}" id="p{i}" data-part="{parts.index(pg.get("part") or "") if pg.get("part") else ""}"><div class="body">{pg["body"]}</div>{foot}</section>')
    css = H.CSS.replace("FONTS/", H.FONTS.resolve().as_uri() + "/")
    html = f'<!doctype html><html lang="{L("de", "en")}"><head><meta charset="utf-8"><title>{esc(doc.name)}: {L("Fondsanalyse", "fund analysis")}</title><style>{css}</style></head><body>{"".join(out)}</body></html>'
    return html, {"pages": len(doc.pages), "toc": [[lv, t, n] for lv, t, n in doc.toc]}


def build(conn, fund_id: str) -> dict:
    from app.funds import analysis
    from app.funds.labels import labels
    m = analysis.gather(conn, fund_id)
    if m is None or not m.get("history"):
        raise ValueError("no portfolio stored for this fund")
    m["words"] = labels(conn)
    m["date"] = date.today().isoformat()
    cost = {r["series_id"]: r["c"] for r in conn.execute("""select f.series_id, min(c.expense_ratio) as c from funds f join fund_classes c on c.series_id = f.series_id
                                                             where f.id = any(%s::uuid[]) group by 1""", ([x["id"] for x in m["peers"]],)).fetchall()}
    sid = {r["id"]: r["series_id"] for r in conn.execute("select id::text, series_id from funds where id = any(%s::uuid[])", ([x["id"] for x in m["peers"]],)).fetchall()}
    for x in m["peers"]:
        x["cost"] = cost.get(sid.get(x["id"]))
    return m


def make(conn, printer, fund_id: str, options: dict, out_dir: Path) -> dict:
    from app.report_pdf import worker
    from app.report_pdf.lang import language
    t0 = time.monotonic()
    with language(options.get("language")):
        m = build(conn, fund_id)
        m["language"] = "en" if options.get("language") == "en" else "de"
        if options.get("ai"):
            from app.funds import assess
            m["ai_text"] = assess.stored(conn, fund_id, m["language"])
        conn.rollback()
        doc, info = render(m)
        reading = worker._reading_test(doc, {**m, "company": {"slug": m["fund"].get("series_id")}})
    h = hashlib.sha256(doc.encode()).hexdigest()[:32]
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{h}.pdf"
    res = {"hash": h, "file": out.name, "type": "fund", "pages": info["pages"], "fund_id": fund_id, "name": m["fund"]["name"], "reading_test": reading,
           "data_s": round(time.monotonic() - t0, 2)}
    if out.exists():
        return {**res, "cached": True, "total_s": round(time.monotonic() - t0, 2)}
    pr = printer.print(doc, out)
    pr.pop("page_map", None)
    return {**res, "cached": False, **pr, "total_s": round(time.monotonic() - t0, 2)}
