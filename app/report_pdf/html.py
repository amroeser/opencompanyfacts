"""The report as one HTML document of fixed A4 pages. Every page is a box of known size, so the table of contents knows its
page numbers without a second print run. Text is written from figures by rules; nothing is stated that is not in the data."""
from __future__ import annotations

import re
from datetime import date
from html import escape as esc
from pathlib import Path

from app.qualitative import pages as qualitative
from app.report_content import content as RC
from app.report_content import pages as RP
from app.report_pdf import charts as C
from app.report_pdf import themes as TH
from app.report_pdf import valuation_html as V
from app.report_pdf.lang import MONTHS as LM
from app.report_pdf.lang import L, T, is_en, million, na
from app.report_pdf.art import art
from app.report_pdf.charts import de, pct
from app.report_pdf.findings import by_side

FONTS = Path(__file__).resolve().parent / "fonts"


class Pair(str):
    """A table text that other modules read as its German string (as before) and this report resolves with tr() to the language of the report."""
    en: str

    def __new__(cls, de_text: str, en_text: str):
        s = super().__new__(cls, de_text)
        s.en = en_text
        return s


def tr(x) -> str:
    """A table value in the report language: a Pair, a (German, English) tuple, or a plain string (a name) as it is."""
    if isinstance(x, Pair):
        return x.en if is_en() else str(x)
    return T(x)


def _pairs(d: dict) -> dict:
    """(German, English) values as Pairs; plain strings (from a module not yet translated) stay as they are."""
    return {k: Pair(*v) if isinstance(v, tuple) else v for k, v in d.items()}


NOTICE = Pair("Nur für Forschung und private Nutzung, keine Anlageberatung", "For research and private use only, not investment advice")
MONTHS = LM["de"]
COUNTRIES = {"DE": ("Deutschland", "Germany"), "US": ("USA", "USA"), "FR": ("Frankreich", "France"), "NL": ("Niederlande", "Netherlands"), "CH": ("Schweiz", "Switzerland"),
             "AT": ("Österreich", "Austria"), "GB": ("Vereinigtes Königreich", "United Kingdom"), "IE": ("Irland", "Ireland"), "LU": ("Luxemburg", "Luxembourg"), "IT": ("Italien", "Italy"),
             "ES": ("Spanien", "Spain"), "SE": ("Schweden", "Sweden"), "DK": ("Dänemark", "Denmark"), "FI": ("Finnland", "Finland"), "BE": ("Belgien", "Belgium")}
SECTORS = {"HC": ("Gesundheit", "Health care"), "TC": ("Technologie", "Technology"), "IN": ("Industrie", "Industrials"), "MA": ("Grundstoffe", "Materials"),
           "CE": ("Konsumgüter des täglichen Bedarfs", "Consumer staples"), "CL": ("Zyklische Konsumgüter", "Consumer discretionary"), "CM": ("Kommunikation", "Communication"),
           "EN": ("Energie", "Energy"), "UT": ("Versorger", "Utilities"), "FI": ("Finanzen", "Financials"), "RE": ("Immobilien", "Real estate")}
MISSING = _pairs({
    "history": ("weniger als drei aufeinanderfolgende Geschäftsjahre mit Umsatz", "fewer than three consecutive fiscal years with revenue"),
    "stale": ("die letzten gespeicherten Zahlen sind älter als zwei Jahre", "the latest stored figures are more than two years old"),
    "revenue": ("Umsatz", "revenue"), "ebit": ("Ergebnis vor Steuern oder EBIT für die letzten drei Jahre", "profit before tax or EBIT for the last three years"),
    "tax": ("nutzbare Steuerquote (mindestens zwei von drei Jahren)", "a usable tax rate (at least two of three years)"),
    "net_income_parent": ("Jahresüberschuss der Aktionäre", "net income to shareholders"), "equity": ("Eigenkapital der Aktionäre", "shareholders' equity"),
    "base_rate": ("Basiszins für die Berichtswährung", "base rate for the reporting currency"),
    "beta": ("statistisch belastbares Beta (mindestens 36 Monate Kurse, t-Wert ab 2)", "a statistically reliable beta (at least 36 months of prices, t-value of 2 or more)"),
    "shares": ("Zahl der Aktien", "number of shares"), "gap_in_years": ("lückenlose letzte drei Jahre", "the last three years without gaps"),
    "mrp": ("Marktrisikoprämie", "market risk premium"),
    "no_value": ("ein positives nachhaltiges Ergebnis (auf Verluste lässt sich kein Ertragswert stützen)", "a positive sustainable result (losses cannot support an earnings value)")})
LIMITS = _pairs({
    "ebit": ("EBIT fehlt für mindestens eines der letzten drei Jahre. Geplant wird deshalb das Ergebnis vor Steuern; das Finanzergebnis steckt darin.",
             "EBIT is missing for at least one of the last three years. The plan therefore uses profit before tax; the financial result is part of it."),
    "capex": ("Investitionen oder Abschreibungen fehlen oder sind erkennbar unvollständig. Die Rechnung unterstellt, dass sich beide ausgleichen. Ein höherer Bedarf würde den Wert senken.",
              "Investment or depreciation is missing or clearly incomplete. The calculation assumes that both cancel out. A higher need would lower the value."),
    "working_capital": ("Forderungen oder Verbindlichkeiten aus Lieferungen fehlen. Im Wachstum gebundenes Umlaufvermögen ist nicht abgezogen. Das hebt den Wert leicht an.",
                        "Trade receivables or trade payables are missing. Working capital tied up by growth is not deducted. This raises the value slightly."),
    "dividends": ("Dividendenzahlungen sind nicht gespeichert. Angesetzt ist die Vereinbarung von 50 % Ausschüttung; den Rest rechnet das Modell den Eigentümern direkt zu.",
                  "Dividend payments are not stored. The model uses its convention of a 50% payout and attributes the rest directly to the owners."),
    "fy_end": ("Das Ende des Geschäftsjahres ist nicht gespeichert. Der Wert ist nicht auf den Bewertungsstichtag aufgezinst.",
               "The end of the fiscal year is not stored. The value is not compounded to the valuation date."),
    "non_operating": ("Nicht betriebsnotwendiges Vermögen (zum Beispiel Beteiligungen oder freie Immobilien) ist nicht gespeichert und nicht angesetzt. Das kann den Wert zu niedrig machen.",
                      "Non-operating assets (for example holdings or unused property) are not stored and not included. This can make the value too low."),
    "shares_weighted": ("Die Aktienzahl ist der gewichtete Durchschnitt des Geschäftsjahres, nicht der Bestand am Stichtag.",
                        "The share count is the weighted average of the fiscal year, not the number on the valuation date.")})
PRICE_ISSUES = _pairs({"no_price": ("Kein Kurs gespeichert.", "No price stored."),
                       "price_unusable": ("Der gespeicherte Kurs passt nicht zur Berichtswährung oder Aktiengattung.", "The stored price does not match the reporting currency or share class."),
                       "price_old": ("Der letzte gespeicherte Kurs ist älter als drei Wochen.", "The latest stored price is more than three weeks old."),
                       "price_implausible": ("Kurs mal Aktienzahl passt nicht zu den Geschäftszahlen; der Kurs wird nicht verwendet.", "Price times share count does not fit the company's figures; the price is not used.")})
DRIVER = {"g0": ("Umsatzwachstum im 1. Planjahr", "Revenue growth in plan year 1"), "margin": ("Marge", "Margin"), "capex_pct": ("Investitionen in % vom Umsatz", "Investment as % of revenue"),
          "beta": ("Beta", "Beta"), "base_rate": ("Basiszins", "Base rate"), "mrp": ("Marktrisikoprämie nach Steuern", "Market risk premium after tax"), "growth": ("Wachstumsabschlag", "Growth deduction")}
SC = _pairs({"down": ("Vorsicht", "Cautious"), "base": ("Basis", "Base"), "up": ("Zuversicht", "Optimistic")})
KIND = {**_pairs({"a bank": ("eine Bank", "a bank"), "an insurer": ("ein Versicherer", "an insurer"), "a securities dealer": ("ein Wertpapierhaus", "a securities dealer")}), **_pairs(V.KIND)}
LIMITS.update(_pairs(V.LIMITS))
MISSING.update(_pairs(V.MISSING))


def _pa() -> str:
    return L("Teil A", "Part A")


def _pb() -> str:
    return L("Teil B", "Part B")


def day(s: str | date | None) -> str:
    if not s:
        return na()
    d = s if isinstance(s, date) else date.fromisoformat(str(s)[:10])
    if is_en():
        return f"{d.day} {LM['en'][d.month - 1]} {d.year}"
    return f"{d.day}. {MONTHS[d.month - 1]} {d.year}"


class Sources:
    """Numbered sources; ref() gives the superscript with the page."""

    def __init__(self, filings: dict):
        self.filings, self.items, self.pages = filings, [], {}

    def _no(self, key: str, text: str, url: str = "") -> int:
        for i, s in enumerate(self.items):
            if s["key"] == key:
                return i + 1
        self.items.append({"key": key, "text": text, "url": url})
        return len(self.items)

    def filing(self, fid: str | None, page=None) -> str:
        f = self.filings.get(fid or "")
        if not f:
            return ""
        f = {**f, "title": re.sub(r"\s+None\b", "", f.get("title") or "")}       # titles stored before the fiscal year was known
        n = self._no(fid, L(f"{f['title']}, veröffentlicht am {day(f['released'])}", f"{f['title']}, published {day(f['released'])}"), f.get("url") or "")
        self.pages.setdefault(n, set())
        if page:
            self.pages[n].add(int(page))
        return f'<sup>[{n}{L(", S. ", ", p. ") + str(page) if page else ""}]</sup>'

    def other(self, key: str, text: str, url: str = "") -> str:
        return f"<sup>[{self._no(key, text, url)}]</sup>"


class Doc:
    def __init__(self, m: dict, pictures: list[dict]):
        self.m, self.pics = m, list(pictures)
        self.pages: list[dict] = []
        self.toc: list[tuple[int, str, int]] = []
        self.used_pics: list[tuple[dict, int]] = []
        self.art_n = 0
        self.c = m["company"]
        self.name = self.c["name"]
        self.src = Sources(m.get("filings") or {})
        self.cur = m["currency"] or ""

    # ── pages ──
    def page(self, body: str, cls: str = "", title: str = "", level: int = 0, part: str = "") -> int:
        self.pages.append({"body": body, "cls": cls, "part": part})
        n = len(self.pages)
        if title:
            self.toc.append((level, title, n))
        return n

    def picture(self) -> str:
        n = len(self.pages) + 1
        if self.pics:
            p = self.pics.pop(0)
            self.used_pics.append((p, n))
            return f'<img class="full" src="{esc(Path(p["file"]).resolve().as_uri())}" alt="">'
        self.art_n += 1
        self.used_pics.append(({"kind": "art"}, n))
        return art(self.c["slug"], self.art_n)

    def opener(self, kicker: str, head: str, text: str) -> None:
        pic = self.picture()
        n = self.page(f'{pic}<div class="veil"></div><div class="opener"><p class="kicker">{esc(kicker)}</p><h1>{esc(head)}</h1><p class="lead">{esc(text)}</p></div>', "bleed")
        self.toc.append((0, f"{kicker}: {head}", n))

    def section(self, title: str, body: str, part: str, kicker: str = "") -> int:
        return self.page(f'<p class="kicker">{esc(kicker or part)}</p><h2>{esc(title)}</h2>{body}', "text", title, 1, part)

    # ── numbers ──
    def money(self, x: float | None, digits: int | None = None) -> str:
        """Millions of the reporting currency; one decimal below a hundred, where a rounded number says too little."""
        digits = digits if digits is not None else 1 if x is not None and abs(x) < 100e6 else 0
        return na() if x is None else f"{de(x / 1e6, digits)} {million(self.cur)}"

    def v(self, code: str, y: int) -> float | None:
        d = self.m["v"].get(code) or {}
        return d.get(y, d.get(str(y)))

    def ref(self, code: str, y: int) -> str:
        d = self.m["src"].get(code) or {}
        s = d.get(y) or d.get(str(y)) or {}
        return self.src.filing(s.get("filing_id"), s.get("page"))

    def series(self, code: str) -> list[tuple[str, float | None]]:
        return [(str(y), self.v(code, y)) for y in self.m["years"]]

    def table(self, rows: list[list[str]], head: list[str], cls: str = "") -> str:
        h = "".join(f"<th>{x}</th>" for x in head)
        return f'<table class="{cls}"><thead><tr>{h}</tr></thead><tbody>' + "".join("<tr>" + "".join(f"<td>{x}</td>" for x in r) + "</tr>" for r in rows) + "</tbody></table>"

    def figure(self, title: str, svg: str, note: str) -> str:
        return f'<figure><figcaption>{esc(title)}</figcaption>{svg}<p class="note">{note}</p></figure>' if svg else ""

    def years_table(self, codes: list[tuple[str, str]], years: list[int]) -> str:
        rows, refs = [], {y: {} for y in years}
        for code, label in codes:
            if not any(self.v(code, y) is not None for y in years):
                continue
            small = max(abs(self.v(code, y)) for y in years if self.v(code, y) is not None) < 100e6
            rows.append([esc(label)] + [de(self.v(code, y) / 1e6, 1 if small else 0) if self.v(code, y) is not None else na() for y in years])
            for y in years:
                d = self.m["src"].get(code) or {}
                q = d.get(y) or d.get(str(y)) or {}
                if self.v(code, y) is not None and self.src.filing(q.get("filing_id"), q.get("page")):
                    n = next(i for i, x in enumerate(self.src.items, 1) if x["key"] == q["filing_id"])
                    refs[y].setdefault(n, set()).update([q["page"]] if q.get("page") else [])
        # one line with the sources instead of a mark in every cell, so the digits stay aligned
        rows.append([f'<span class="note">{L("Quelle, Seite", "Source, page")}</span>'] + ['<span class="note">' + "; ".join(f"[{n}] " + ", ".join(map(str, sorted(pg))) for n, pg in sorted(refs[y].items())) + "</span>" for y in years])
        return self.table(rows, ["in " + esc(million(self.cur))] + [str(y) for y in years], "num small")


def growth_word(g: float | None) -> str:
    if g is None:
        return L("ist nicht berechenbar", "cannot be calculated")
    return L("ist kaum verändert", "is almost unchanged") if abs(g) < 0.005 else (L("ist gewachsen", "has grown") if g > 0 else L("ist gesunken", "has fallen"))


CSS = """
@font-face{font-family:PlexSans;font-weight:300;src:url(FONTS/ibm-plex-sans-latin-300-normal.woff2)}
@font-face{font-family:PlexSans;font-weight:400;src:url(FONTS/ibm-plex-sans-latin-400-normal.woff2)}
@font-face{font-family:PlexSans;font-weight:600;src:url(FONTS/ibm-plex-sans-latin-600-normal.woff2)}
@font-face{font-family:PlexSerif;font-weight:300;src:url(FONTS/ibm-plex-serif-latin-300-normal.woff2)}
@font-face{font-family:PlexSerif;font-weight:400;src:url(FONTS/ibm-plex-serif-latin-400-normal.woff2)}
@font-face{font-family:PlexSerif;font-weight:400;font-style:italic;src:url(FONTS/ibm-plex-serif-latin-400-italic.woff2)}
@page{size:210mm 297mm;margin:0}
*{box-sizing:border-box}html,body{margin:0;padding:0;-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{font:400 10.2pt/1.52 PlexSans,sans-serif;color:#14212b;hyphens:auto}
.page{position:relative;width:210mm;height:297mm;overflow:hidden;break-after:page;background:#fff}
.page:last-child{break-after:auto}
.body{position:absolute;left:24mm;right:24mm;top:24mm;bottom:26mm;overflow:hidden}
.bleed .body{inset:0}
.merged{margin-top:8mm;padding-top:5mm;border-top:.5pt solid #d5dce0}
footer{position:absolute;left:24mm;right:24mm;bottom:11mm;border-top:.5pt solid #d5dce0;padding-top:2.2mm;display:flex;justify-content:space-between;font-size:7.2pt;color:#5f6f7a}
.full,.art{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.veil{position:absolute;inset:0;background:linear-gradient(180deg,rgba(8,20,26,.25) 0%,rgba(8,20,26,.05) 35%,rgba(8,20,26,.82) 100%)}
.opener{position:absolute;left:24mm;right:30mm;bottom:38mm;color:#fff}
.opener .kicker{color:#f3d9b8}
.opener h1{font:300 34pt/1.12 PlexSerif,serif;margin:3mm 0 6mm;text-wrap:balance;hyphens:manual}
.opener .lead{font:400 12pt/1.5 PlexSerif,serif;color:#f1f5f6;max-width:135mm;margin:0}
.kicker{font-size:8pt;font-weight:600;letter-spacing:.06em;color:#c0612f;margin:0 0 2mm}
h2{font:300 23pt/1.18 PlexSerif,serif;margin:0 0 6mm;text-wrap:balance;hyphens:manual}
h3{font:600 10.5pt/1.35 PlexSans,sans-serif;margin:5mm 0 1.6mm}
p{margin:0 0 2.8mm}.lead{font:400 11.6pt/1.5 PlexSerif,serif;color:#22343f;margin-bottom:5mm}
ul{margin:0 0 3mm;padding-left:5mm}li{margin-bottom:1.4mm}
sup{font-size:5.8pt;color:#5f6f7a;line-height:0;margin-left:.5mm;white-space:nowrap}
table{width:100%;border-collapse:collapse;margin:0 0 4mm;font-size:9.2pt;hyphens:manual}
th{text-align:left;font-weight:600;border-bottom:1pt solid #14212b;padding:1.4mm 1.5mm}
td{border-bottom:.4pt solid #d5dce0;padding:1.3mm 1.5mm;vertical-align:top}
.num td:not(:first-child),.num th:not(:first-child){text-align:right;font-variant-numeric:tabular-nums}
.small{font-size:8.4pt}.small td,.small th{padding:1.1mm 1mm}
tr.sum td{font-weight:600;border-top:.8pt solid #14212b}
figure{margin:0 0 4mm}figcaption{font-weight:600;font-size:9pt;margin-bottom:1.5mm}.chart{width:100%;height:auto;display:block;font-family:PlexSans,sans-serif}
.note{font-size:7.6pt;color:#5f6f7a;margin:1mm 0 0}
.tiles{display:grid;grid-template-columns:repeat(3,1fr);gap:4mm;margin:0 0 6mm}
.tile{border-top:1.4pt solid #1b5e6b;padding-top:2mm}.tile b{display:block;font:300 18pt/1.2 PlexSerif,serif;white-space:nowrap}.tile span{font-size:8pt;color:#5f6f7a}
.box{background:#f4efe8;border-left:2.4pt solid #c0612f;padding:3.5mm 4.5mm;margin:0 0 5mm}.box p:last-child{margin:0}.box.info{background:#eef4f5;border-color:#1b5e6b}
.heat td{text-align:center!important;font-variant-numeric:tabular-nums}.heat td:first-child{font-weight:600}
.toc{list-style:none;padding:0;margin:0}.toc li{display:flex;gap:3mm;margin:0;padding:1.45mm 0;border-bottom:.4pt solid #e6eaec}.toc li i{flex:1}.toc .l0{font-weight:600;margin-top:3mm;border-color:#14212b}.toc a{color:inherit;text-decoration:none}.toc .l1{padding-left:5mm}
.cover .wordmark{position:absolute;left:24mm;top:22mm;color:#fff;font-size:9pt;font-weight:600}
.cover .stamp{position:absolute;left:24mm;right:24mm;bottom:15mm;color:#f1f5f6;font-size:8pt;border-top:.5pt solid rgba(255,255,255,.5);padding-top:3mm;display:grid;gap:1mm}
.cover .opener{bottom:46mm}.cover h1{font-size:40pt}
.two{display:grid;grid-template-columns:1fr 1fr;gap:7mm}
.src{font-size:7.8pt;line-height:1.42}.src td:first-child{width:9mm;font-weight:600}.src a{color:#1b5e6b;text-decoration:none;overflow-wrap:anywhere}
.prose p,.prose li{font:400 10.6pt/1.6 PlexSerif,serif}.prose table{margin-top:1mm}
"""


def _headline(doc: Doc) -> tuple[str, str]:
    """Cover line from the figures: mood yes, claims no."""
    b = doc.m["base"]
    rev = doc.v("revenue", b) if b else None
    prev = doc.v("revenue", b - 1) if b else None
    if rev and prev:
        g = rev / prev - 1
        head = L("Ein weiteres Jahr des Wachstums", "Another year of growth") if g >= 0.005 else (L("Ein Jahr der Beständigkeit", "A steady year") if g > -0.005 else L("Ein Jahr der Bewährung", "A year of testing"))
        return head, L(f"Umsatz {b}: {doc.money(rev)}, {pct(abs(g))} {"mehr" if g >= 0 else "weniger"} als {b - 1}. Was dahinter steht, und was es wert sein kann.",
                       f"Revenue {b}: {doc.money(rev)}, {pct(abs(g))} {"more" if g >= 0 else "less"} than {b - 1}. What lies behind it, and what it may be worth.")
    return L("Ein Unternehmen in Zahlen", "A company in figures"), L("Was die gespeicherten Berichte zeigen, und was ihnen fehlt.", "What the stored reports show, and what they lack.")


def cover(doc: Doc) -> None:
    head, sub = _headline(doc)
    kind = {"full": L("Investmentbericht mit Wertermittlung in Anlehnung an IDW S 1", "Investment report with a valuation based on IDW S 1"),
            "financial": L("Unternehmensbericht mit Kennzahlen für Finanzunternehmen", "Company report with ratios for financial companies"),
            "short": L("Kurzprofil: für eine Bewertung fehlen Angaben", "Short profile: data for a valuation are missing")}[doc.m["type"]]
    pic = doc.picture()
    doc.page(f'{pic}<div class="veil"></div><div class="wordmark">Open Company Facts</div><div class="opener"><p class="kicker">{esc(head)}</p><h1>{esc(doc.name)}</h1>'
             f'<p class="lead">{esc(sub)}</p></div><div class="stamp"><span>{esc(kind)}</span><span>{day(doc.m["date"])}</span><span>{tr(NOTICE)}</span></div>', "bleed cover")


def confirmed(n: dict) -> bool:
    """Whether the user confirmed the AI text. A narrative without a recommendation comes from the time when only confirmed reports were printed."""
    r = n.get("recommendation")
    return True if r is None else bool(r.get("confirmed"))


def notice(doc: Doc) -> None:
    m = doc.m
    label = (m.get("idw_s1") or {"label": "IDW S 1 i. d. F. 2026"})["label"]
    idw = (L("<h3>Was die Bewertung ist</h3><p>Kapitel 4 rechnet <b>in Anlehnung an IDW S 1</b> (Grundsätze zur Durchführung von Unternehmensbewertungen, " + label.replace("IDW S 1 i. d. F.", "Fassung") + "). "
             "Er ist <b>kein Gutachten eines Wirtschaftsprüfers</b>, keine Prüfung und keine Bescheinigung. Die Rechnung läuft automatisch. Niemand hat die Geschäftsführung befragt, "
             "Planungen geprüft oder Einsicht in interne Unterlagen genommen.</p>",
             "<h3>What the valuation is</h3><p>Chapter 4 calculates <b>based on IDW S 1</b> (the German standard for company valuations, " + label.replace("IDW S 1 i. d. F.", "version") + "). "
             "It is <b>not an expert opinion by an auditor</b>, not an audit and not a certificate. The calculation runs automatically. Nobody asked the management, "
             "checked plans or looked at internal documents.</p>")
           + (L("<p>Die Planzahlen hat der Nutzer selbst vorgegeben. Ihre Plausibilität wurde nicht geprüft.</p>", "<p>The user set the plan figures. Nobody checked whether they are plausible.</p>") if m.get("user_plan") else
              L("<p>Die Planzahlen sind eine <b>Fortschreibung</b> der veröffentlichten Zahlen nach festen Regeln. Sie stammen nicht vom Unternehmen. Wo eine Prognose des Unternehmens oder "
                "ein gespeicherter Konsens in das erste Planjahr eingeht, steht es dabei.</p>",
                "<p>The plan figures are an <b>extrapolation</b> of the published figures by fixed rules. They do not come from the company. Where company guidance or "
                "a stored consensus goes into the first plan year, the report says so.</p>"))) if m["type"] == "full" else ""
    if m.get("narrative"):
        ai = L("<p>Die Texte der Abschnitte mit dem Hinweis „KI-Entwurf“ hat ein Sprachmodell geschrieben. Jede Zahl darin wurde automatisch gegen die Belege geprüft; der Nutzer hat den Bericht vor dem Druck bestätigt.</p>",
               "<p>A language model wrote the texts of the sections marked “AI draft”. Every figure in them was checked automatically against the evidence; the user confirmed the report before printing.</p>") \
            if confirmed(m["narrative"]) else \
            L("<p>Die Texte der Abschnitte mit dem Hinweis „KI-Entwurf“ hat ein Sprachmodell geschrieben. Jede Zahl darin wurde automatisch gegen die Belege geprüft. Der Nutzer hat den Entwurf noch nicht bestätigt.</p>",
              "<p>A language model wrote the texts of the sections marked “AI draft”. Every figure in them was checked automatically against the evidence. The user has not yet confirmed the draft.</p>")
    elif (m.get("qual") or {}).get("ai"):
        ai = L("<p>Absätze mit dem Hinweis „KI-Text“ hat ein Sprachmodell geschrieben. Ein Programm hat jeden Satz gegen seine Belege geprüft und Unbelegtes gestrichen. Alles andere entstand ohne Sprachmodell.</p>",
               "<p>A language model wrote the paragraphs marked “AI text”. A program checked every sentence against its evidence and removed anything without evidence. Everything else was made without a language model.</p>")
    else:
        ai = L("<p>Dieser Bericht entstand <b>ohne Sprachmodell</b>. Alle Sätze folgen aus Zahlen und festen Regeln. Deshalb ist der Text knapp.</p>",
               "<p>This report was made <b>without a language model</b>. All sentences follow from figures and fixed rules. That is why the text is brief.</p>")
    if not is_en():
        body = (f'<p class="kicker">Vor dem Lesen</p><h2>Wichtige Hinweise</h2><div class="box"><p><b>{NOTICE}.</b> Dieses Dokument ist keine Aufforderung zum Kauf oder Verkauf von Wertpapieren und kein Angebot. '
                'Es berücksichtigt keine persönlichen Verhältnisse. Wer danach handelt, tut das auf eigenes Risiko.</p></div>'
                f'<h3>Fünf Kapitel</h3><p>Überblick und Hypothesen, qualitative Analyse, Zahlen, Planung und Wert, Ergebnis. Die Hypothesen aus Kapitel 1 kehren in jedem Kapitel wieder.</p>{idw}'
                f'<h3>Woher der Text kommt</h3>{ai}<h3>Belege</h3><p>Hochgestellte Nummern verweisen auf das Quellenverzeichnis, mit Seite des Originals, wo sie bekannt ist. „n. v.“ heißt: nicht verfügbar. '
                'Fehlende Angaben werden genannt und nicht geschätzt. Zahlen wurden automatisch aus den Berichten gelesen; einzelne Lesefehler sind möglich. Maßgeblich ist das Original.</p>'
                '<h3>Kurse</h3><p>Kurse stammen aus einer frei zugänglichen Quelle für private Zwecke. Der Bericht darf deshalb nicht weiterverbreitet werden.</p>'
                '<h3>Bilder</h3><p>Die Bilder sind Symbolbilder. Sie zeigen weder Standorte noch Produkte des Unternehmens, wenn das nicht ausdrücklich im Bildnachweis steht.</p>')
    else:
        body = (f'<p class="kicker">Before reading</p><h2>Important notices</h2><div class="box"><p><b>{NOTICE.en}.</b> This document is not a request to buy or sell securities and not an offer. '
                'It does not take personal circumstances into account. Anyone who acts on it does so at their own risk.</p></div>'
                f'<h3>Five chapters</h3><p>Overview and hypotheses, qualitative analysis, figures, plan and value, result. The hypotheses from chapter 1 come back in every chapter.</p>{idw}'
                f'<h3>Where the text comes from</h3>{ai}<h3>Evidence</h3><p>Superscript numbers refer to the list of sources, with the page of the original where it is known. “n/a” means: not available. '
                'Missing data are named, not estimated. Figures were read automatically from the reports; single reading errors are possible. The original is what counts.</p>'
                '<h3>Prices</h3><p>Prices come from a freely available source for private use. The report must therefore not be passed on.</p>'
                '<h3>Pictures</h3><p>The pictures are symbolic. They show neither sites nor products of the company, unless the picture credits say so explicitly.</p>')
    doc.page(body, "text", L("Wichtige Hinweise", "Important notices"), 1)


def glance(doc: Doc) -> None:
    m, b = doc.m, doc.m["base"]
    tiles = []
    def tile(big: str, small: str) -> None:
        tiles.append(f'<div class="tile"><b>{big}</b><span>{small}</span></div>')
    if b:
        if doc.v("revenue", b) is not None:
            tile(de(doc.v("revenue", b) / 1e6, 1 if abs(doc.v("revenue", b)) < 100e6 else 0), L(f"Umsatz {b}, Mio. {esc(doc.cur)}", f"Revenue {b}, {esc(million(doc.cur))}") + doc.ref('revenue', b))
        if doc.v("net_income_parent", b) is not None:
            tile(de(doc.v("net_income_parent", b) / 1e6, 1 if abs(doc.v("net_income_parent", b)) < 100e6 else 0), L(f"Gewinn der Aktionäre {b}, Mio. {esc(doc.cur)}", f"Profit to shareholders {b}, {esc(million(doc.cur))}") + doc.ref('net_income_parent', b))
        if m["shares"] and doc.v("net_income_parent", b) is not None:
            e = ((m.get("now") or {}).get("eps") or {}).get("value")
            tile(de(e if e is not None else doc.v("net_income_parent", b) / m["shares"], 2), L(f"Gewinn je Aktie {b}, {esc(doc.cur)}", f"Earnings per share {b}, {esc(doc.cur)}") + ("" if e is not None else L(" (berechnet)", " (calculated)")))
    if m["price"]:
        tile(de(m["price"]["close"], 2), L(f"Kurs am {day(m['price']['date'])}, ", f"Price on {day(m['price']['date'])}, ") + f"{esc(m['price']['currency'] or '')}{price_ref(doc)}")
    if m["type"] == "full":
        it = m["scenarios"]["items"]
        tile(de(it["base"]["per_share"], 2), L(f"Ertragswert je Aktie, Basis, {esc(doc.cur)}", f"Earnings value per share, base case, {esc(doc.cur)}"))
        tile(f'{de(it["down"]["per_share"], 1)}{L(" bis ", " to ")}{de(it["up"]["per_share"], 1)}', L(f"Spanne der Szenarien, {esc(doc.cur)}", f"Range of the scenarios, {esc(doc.cur)}"))
    base_line = V.base_line(m, day, esc)
    body = base_line + f'<div class="tiles">{"".join(tiles)}</div>'
    if m["type"] == "full":
        body += gap_box(doc) + scenario_chart(doc)
        body += L("<h3>Wie der Wert entsteht</h3><p>Das Modell schreibt Umsatz und Marge fünf Jahre fort, bei schnellem Wachstum zehn, zieht Zinsen, Steuern und nötige Investitionen ab und rechnet die Überschüsse der Eigentümer auf heute um. "
                  "Danach wächst das Ergebnis nur noch mit dem Wachstumsabschlag. Kapitel 4 zeigt jeden Schritt.</p>",
                  "<h3>How the value comes about</h3><p>The model extends revenue and margin for five years, ten when growth is fast, deducts interest, taxes and necessary investment, and discounts the surpluses for the owners to today. "
                  "After that, the result grows only at the growth deduction. Chapter 4 shows every step.</p>")
    elif m["type"] == "financial":
        kind = tr(KIND.get(m["financial"], ("ein Finanzunternehmen", "a financial company")))
        body += L(f'<div class="box info"><p><b>Anderer Rechenweg.</b> {esc(doc.name)} ist {kind}. Dort bestimmt die Bilanz das Geschäft. Umsatz, Marge und Nettoschuld '
                  'sagen deshalb wenig. Der Wert folgt hier aus Eigenkapital und Eigenkapitalrendite. Passende Größen sind Eigenkapital, Eigenkapitalrendite, Kurs-Buchwert-Verhältnis, Kurs-Gewinn-Verhältnis und Ausschüttung.</p></div>',
                  f'<div class="box info"><p><b>A different method.</b> {esc(doc.name)} is {kind}. There the balance sheet drives the business. Revenue, margin and net debt '
                  'therefore say little. Here the value follows from equity and return on equity. Fitting measures are equity, return on equity, price-to-book ratio, price-earnings ratio and payout.</p></div>')
    else:
        body += missing_box(doc)
    doc.page(f'<p class="kicker">{L("Überblick", "Overview")}</p><h2>{L("Auf einen Blick", "At a glance")}</h2>{body}', "text", L("Auf einen Blick", "At a glance"), 1)


def price_ref(doc: Doc) -> str:
    p = doc.m["price"]
    return doc.src.other("price", L(f"Schlusskurse {p['symbol']} ({p['provider']}), gespeichert in Open Company Facts; nur private Nutzung, Stand {day(p['date'])}",
                                    f"Closing prices {p['symbol']} ({p['provider']}), stored in Open Company Facts; private use only, as of {day(p['date'])}")) if p else ""


def missing_box(doc: Doc) -> str:
    m = doc.m
    li = "".join(f"<li>{esc(tr(MISSING.get(x, x)))}</li>" for x in m["missing"])
    return L(f'<div class="box"><p><b>Für eine Bewertung fehlen Angaben.</b> Der Bericht nennt keinen Wert, weil Folgendes nicht gespeichert oder nicht belastbar ist:</p><ul>{li}</ul><p>Nichts davon wird geschätzt.</p></div>',
             f'<div class="box"><p><b>Data for a valuation are missing.</b> The report gives no value because the following is not stored or not reliable:</p><ul>{li}</ul><p>None of it is estimated.</p></div>')


def gap_box(doc: Doc) -> str:
    g = doc.m.get("gap")
    if not g:
        issue = esc(tr(PRICE_ISSUES.get(doc.m["price_issue"] or "", ("Kein nutzbarer Kurs.", "No usable price."))))
        return L(f'<div class="box info"><p>{issue} Ein Vergleich von Wert und Kurs ist deshalb nicht möglich.</p></div>',
                 f'<div class="box info"><p>{issue} A comparison of value and price is therefore not possible.</p></div>')
    dev = g["deviation"]
    word = L("unter", "below") if dev < 0 else L("über", "above")
    if abs(dev) < 0.2:
        return L(f'<div class="box info"><p>Der Basiswert liegt {pct(abs(dev), 0)} {word} dem Kurs. Das ist innerhalb der üblichen Unschärfe solcher Rechnungen.</p></div>',
                 f'<div class="box info"><p>The base value is {pct(abs(dev), 0)} {word} the price. That is within the usual uncertainty of such calculations.</p></div>')
    why = _gap_reason(doc)
    return L(f'<div class="box"><p><b>Achtung: Wert und Kurs liegen weit auseinander.</b> Der Basiswert liegt {pct(abs(dev), 0)} {word} dem Kurs. {why} Das ist kein Urteil über die Aktie. Es zeigt, welche Annahmen der Markt anders sieht.</p></div>',
             f'<div class="box"><p><b>Note: value and price are far apart.</b> The base value is {pct(abs(dev), 0)} {word} the price. {why} This is no verdict on the share. It shows which assumptions the market sees differently.</p></div>')


def _gap_reason(doc: Doc) -> str:
    g, m = doc.m["gap"], doc.m
    parts = []
    if g["implied_k"] is not None:
        parts.append(L(f"einen Kapitalisierungszins von {pct(g['implied_k'])} statt {pct(g['k'])}", f"a capitalisation rate of {pct(g['implied_k'])} instead of {pct(g['k'])}"))
    if g["implied_g"] is not None:
        gb = pct(m['scenarios']['items']['base']['drivers']['growth'])
        parts.append(L(f"ein dauerhaftes Wachstum von {pct(g['implied_g'])} statt {gb}", f"long-term growth of {pct(g['implied_g'])} instead of {gb}"))
    if g["implied_margin"] is not None:
        mb = pct(m['scenarios']['items']['base']['drivers']['margin'])
        parts.append(L(f"eine Marge von {pct(g['implied_margin'])} statt {mb}", f"a margin of {pct(g['implied_margin'])} instead of {mb}"))
    if not parts:
        return L("Keine einzelne Annahme kann den Abstand in einem sinnvollen Bereich erklären; mehrere müssten sich zugleich ändern.",
                 "No single assumption can explain the gap within a sensible range; several would have to change at once.")
    return L("Der Kurs ergäbe sich erst durch ", "The price would only result from ") + (L(" oder ", " or ").join([", ".join(parts[:-1]), parts[-1]]) if len(parts) > 1 else parts[0]) + "."


def scenario_chart(doc: Doc) -> str:
    m = doc.m
    it = m["scenarios"]["items"]
    items = [(tr(SC[k]), it[k]["per_share"]) for k in ("down", "base", "up")]
    if m["price"]:
        items.append((L("Kurs", "Price"), m["price"]["close"]))
    svg = C.bars(items, L("Wert je Aktie in drei Szenarien und Kurs", "Value per share in three scenarios and price"), lambda v: de(v, 1), h=180)
    return doc.figure(L(f"Wert je Aktie in drei Szenarien{' und Kurs' if m['price'] else ''}, in {doc.cur}", f"Value per share in three scenarios{' and price' if m['price'] else ''}, in {doc.cur}"), svg,
                      L("Eigene Berechnung. Die Treiber stehen im Abschnitt „Szenarien“.", "Own calculation. The drivers are in the section “Scenarios”."))


# ── part A ──

def part_a(doc: Doc) -> None:
    m, b = doc.m, doc.m["base"]
    head, _ = _headline(doc)
    c = doc.c
    ident = doc.src.other("ocf", L("Open Company Facts, Stammdaten (Unternehmensname, Sitz, Branche, Indizes)", "Open Company Facts, master data (company name, headquarters, sector, indices)"))
    sector = (c.get("oics_code") or "")[:2]
    facts = [[L("Name", "Name"), esc(doc.name)], [L("Sitz", "Headquarters"), esc(((c.get("description") or "").replace("Headquarters: ", "").rsplit(",", 1)[0]) or na()) + (f", {tr(COUNTRIES.get(c['country_code'], c['country_code'] or ''))}" if c.get("country_code") else "")],
             [L("Branche", "Sector"), tr(SECTORS.get(sector, na())) + (L(f" (Klasse {esc(c['oics_code'])})", f" (class {esc(c['oics_code'])})") if c.get("oics_code") else "")],
             ["ISIN", esc(c.get("isin") or na())], [L("Indizes", "Indices"), esc(", ".join(c["indices"]) or na())], ["Internet", esc(c.get("homepage_url") or na())],
             [L("Berichtswährung", "Reporting currency"), esc(doc.cur or na())], [L("Letzte Zahlen", "Latest figures") if m.get("basis") == "ttm" else L("Letztes Geschäftsjahr", "Latest fiscal year"), str(b or na())]]
    span = (L(f", von {m['years'][0]} bis {b}", f", from {m['years'][0]} to {b}") if m["years"] else "")
    if not is_en():
        body = f'<p class="lead">{esc(doc.name)}{f" gehört zur Branche {tr(SECTORS[sector])}" if sector in SECTORS else ": Die Branche ist nicht gespeichert"}{ident}. Gespeichert sind Zahlen für {len(m["years"])} Geschäftsjahre{span}.</p>'
    else:
        body = f'<p class="lead">{esc(doc.name)}{f" belongs to the sector {tr(SECTORS[sector])}" if sector in SECTORS else ": the sector is not stored"}{ident}. Figures are stored for {len(m["years"])} fiscal years{span}.</p>'
    body += doc.table([[f"<b>{a}</b>", x] for a, x in facts], [L("Stammdaten", "Master data"), ""])
    s = m.get("segments")
    if s:
        tot = sum(v for _, v in s["items"])
        top = max(s["items"], key=lambda x: x[1])
        regional = "region" in (s["label"] or "").lower() or "geograph" in (s["label"] or "").lower()
        body += doc.figure(L(f"Umsatz {s['year']} nach {'Regionen' if regional else 'Geschäftsfeldern'}, in Mio. {doc.cur}", f"Revenue {s['year']} by {'region' if regional else 'business segment'}, in {million(doc.cur)}"),
                           C.hbars([(n, v) for n, v in s["items"]], L("Umsatz nach Segmenten", "Revenue by segment"), lambda v: de(v / 1e6, 0)),
                           L("Originalbezeichnung: ", "Original label: ") + f"{esc(s['label'] or '')}{doc.src.filing(s['filing_id'], s['page'])}")
        body += L(f"<p>Der größte Teil ist „{esc(top[0])}“ mit {pct(top[1] / tot, 0)} der aufgeführten Umsätze.</p>", f"<p>The largest part is “{esc(top[0])}” with {pct(top[1] / tot, 0)} of the listed revenue.</p>")
    doc.section(L("Das Unternehmen", "The company"), body, _pa())


def figures_part(doc: Doc) -> None:
    m, b = doc.m, doc.m["base"]
    if not b:
        return
    ys = m["years"]
    rev, first = doc.v("revenue", b), doc.v("revenue", ys[0])
    g1 = rev / doc.v("revenue", b - 1) - 1 if rev and doc.v("revenue", b - 1) else None
    cagr = (rev / first) ** (1 / (b - ys[0])) - 1 if rev and first and b > ys[0] else None
    if not is_en():
        body = f'<p class="lead">Der Umsatz {growth_word(g1)}: {doc.money(rev)} im Jahr {b}{doc.ref("revenue", b)}{f", {pct(g1)} gegenüber dem Vorjahr" if g1 is not None else ""}.' + (f" Über {b - ys[0]} Jahre sind das im Schnitt {pct(cagr)} pro Jahr.</p>" if cagr is not None else "</p>")
    else:
        body = f'<p class="lead">Revenue {growth_word(g1)}: {doc.money(rev)} in {b}{doc.ref("revenue", b)}{f", {pct(g1)} against the year before" if g1 is not None else ""}.' + (f" Over {b - ys[0]} years that is {pct(cagr)} a year on average.</p>" if cagr is not None else "</p>")
    below = L("Quellen in der Tabelle unten.", "Sources in the table below.")
    body += doc.figure(L(f"Umsatz, in Mio. {doc.cur}", f"Revenue, in {million(doc.cur)}"), C.bars(doc.series("revenue"), L("Umsatz je Geschäftsjahr", "Revenue per fiscal year"), lambda v: de(v / 1e6, 0)), below)
    yoy = [(str(y), doc.v("revenue", y) / doc.v("revenue", y - 1) - 1 if doc.v("revenue", y - 1) and doc.v("revenue", y) else None) for y in ys[1:]]
    body += doc.figure(L("Wachstum gegenüber dem Vorjahr", "Growth against the year before"), C.line(yoy, L("Umsatzwachstum", "Revenue growth")), L("Eigene Berechnung aus den Umsätzen.", "Own calculation from revenue."))
    body += doc.years_table([("revenue", L("Umsatz", "Revenue")), ("gross_profit", L("Bruttogewinn", "Gross profit")), ("research_development", L("Forschung und Entwicklung", "Research and development"))], ys[-4:])
    doc.section(L("Wachstum", "Growth"), body, _pa())
    # profitability
    op = "ebit" if any(doc.v("ebit", y) is not None for y in ys) else "profit_before_tax"
    opn = "EBIT" if op == "ebit" else L("Ergebnis vor Steuern", "Profit before tax")
    marg = [(str(y), doc.v(op, y) / doc.v("revenue", y) if doc.v(op, y) is not None and doc.v("revenue", y) else None) for y in ys]
    known = [x for x in marg if x[1] is not None]
    ni = doc.v("net_income_parent", b)
    if not is_en():
        body = '<p class="lead">' + (f"Von 100 {esc(doc.cur)} Umsatz blieben {known[-1][0]} vor Zinsen und Steuern {de(known[-1][1] * 100, 1)} {esc(doc.cur)} ({opn})." if known and op == "ebit" else f"Von 100 {esc(doc.cur)} Umsatz blieben {known[-1][0]} vor Steuern {de(known[-1][1] * 100, 1)} {esc(doc.cur)}." if known else "Zur Ertragskraft ist wenig gespeichert.")
        if ni is not None:
            body += f" {'Den Aktionären standen' if ni >= 0 else 'Auf die Aktionäre entfiel ein Verlust von'} {doc.money(abs(ni))}{' zu' if ni >= 0 else ''}{doc.ref('net_income_parent', b)}."
    else:
        body = '<p class="lead">' + (f"Of {esc(doc.cur)} 100 in revenue, {de(known[-1][1] * 100, 1)} {esc(doc.cur)} remained before interest and tax in {known[-1][0]} ({opn})." if known and op == "ebit" else f"Of {esc(doc.cur)} 100 in revenue, {de(known[-1][1] * 100, 1)} {esc(doc.cur)} remained before tax in {known[-1][0]}." if known else "Little is stored on profitability.")
        if ni is not None:
            body += f" {'Shareholders were entitled to' if ni >= 0 else 'Shareholders bore a loss of'} {doc.money(abs(ni))}{doc.ref('net_income_parent', b)}."
    body += "</p>"
    body += doc.figure(L(f"{opn}-Marge", f"{opn} margin"), C.line(marg, L("Marge", "Margin"), pct), L("Eigene Berechnung: Ergebnis geteilt durch Umsatz.", "Own calculation: result divided by revenue."))
    body += doc.figure(L(f"Gewinn der Aktionäre, in Mio. {doc.cur}", f"Profit to shareholders, in {million(doc.cur)}"), C.bars(doc.series("net_income_parent"), L("Gewinn der Aktionäre", "Profit to shareholders"), lambda v: de(v / 1e6, 0), h=210), below)
    body += doc.years_table([(op, opn), ("profit_before_tax", L("Ergebnis vor Steuern", "Profit before tax")), ("income_tax", L("Ertragsteuern", "Income taxes")), ("net_income_parent", L("Gewinn der Aktionäre", "Profit to shareholders"))][1 if op == "profit_before_tax" else 0:], ys[-4:])
    doc.section(L("Ertragskraft", "Profitability"), body, _pa())
    # cash, balance sheet
    ocf, cap, div = (doc.v(x, b) for x in ("operating_cash_flow", "capex", "dividends_paid"))
    bits = []
    if ocf is not None:
        bits.append(L(f"Aus dem laufenden Geschäft flossen {doc.money(ocf)}", f"The ongoing business brought in {doc.money(ocf)}") + f"{doc.ref('operating_cash_flow', b)}.")
    if cap is not None and "capex" not in m["limits"]:
        bits.append(L(f"In Sachanlagen und Ähnliches gingen {doc.money(cap)}", f"{doc.money(cap)} went into property, plant and similar assets") + f"{doc.ref('capex', b)}.")
    if div is not None:
        bits.append(L(f"Als Dividende wurden {doc.money(div)} gezahlt", f"{doc.money(div)} was paid as dividends") + f"{doc.ref('dividends_paid', b)}.")
    eq, ta = doc.v("equity_parent", b), doc.v("total_assets", b)
    if eq is not None and ta:
        bits.append(L(f"Das Eigenkapital der Aktionäre deckt {pct(eq / ta, 0)} der Bilanzsumme", f"Shareholders' equity covers {pct(eq / ta, 0)} of total assets") + f"{doc.ref('total_assets', b)}.")
    body = f'<p class="lead">{" ".join(bits) or L("Zu Geldfluss und Bilanz ist wenig gespeichert.", "Little is stored on cash flow and the balance sheet.")}</p>'
    body += doc.figure(L(f"Mittelzufluss aus dem Geschäft, in Mio. {doc.cur}", f"Cash from operations, in {million(doc.cur)}"), C.bars(doc.series("operating_cash_flow"), L("Operativer Cashflow", "Operating cash flow"), lambda v: de(v / 1e6, 0), h=200), below)
    body += doc.figure(L(f"Dividendenzahlungen, in Mio. {doc.cur}", f"Dividend payments, in {million(doc.cur)}"), C.bars(doc.series("dividends_paid"), L("Dividenden", "Dividends"), lambda v: de(v / 1e6, 0), h=170),
                       L("Gezahlt an die Aktionäre im jeweiligen Geschäftsjahr.", "Paid to shareholders in each fiscal year."))
    codes = [("operating_cash_flow", L("Mittelzufluss aus dem Geschäft", "Cash from operations")), ("capex", L("Investitionen", "Investment")), ("d_and_a", L("Abschreibungen", "Depreciation and amortisation")), ("dividends_paid", L("Dividenden", "Dividends")),
             ("cash", L("Zahlungsmittel", "Cash")), ("equity_parent", L("Eigenkapital der Aktionäre", "Shareholders' equity")), ("total_assets", L("Bilanzsumme", "Total assets"))]
    body += doc.years_table([x for x in codes if not (x[0] in ("capex", "d_and_a") and "capex" in m["limits"])], ys[-4:])
    doc.section(L("Geldfluss und Bilanz", "Cash flow and balance sheet"), body, _pa())
    if m["type"] == "financial":
        financial_page(doc)
    market_page(doc)
    signals_page(doc)


def financial_page(doc: Doc) -> None:
    m = doc.m
    rows = [[str(r["year"]), doc.money(r["net_income"]), doc.money(r["equity"]), pct(r["roe"]), pct(r["payout"], 0)] for r in m["ratios"]]
    body = L('<p class="lead">Für Finanzunternehmen zählt, was auf das eingesetzte Eigenkapital verdient wird.</p>', '<p class="lead">For financial companies, what counts is what they earn on the equity they use.</p>')
    body += doc.table(rows, [L("Jahr", "Year"), L("Gewinn der Aktionäre", "Profit to shareholders"), L("Eigenkapital", "Equity"), L("Eigenkapitalrendite", "Return on equity"), L("Ausschüttung", "Payout")], "num")
    body += doc.figure(L("Eigenkapitalrendite", "Return on equity"), C.line([(str(r["year"]), r["roe"]) for r in m["ratios"]], L("Eigenkapitalrendite", "Return on equity")),
                       L("Gewinn der Aktionäre geteilt durch das mittlere Eigenkapital; eigene Berechnung.", "Profit to shareholders divided by average equity; own calculation."))
    r = m["ratios"][-1] if m["ratios"] else {}
    if m["price"] and m["shares"] and r.get("equity"):
        mc = m["price"]["close"] * m["shares"]
        lines = [[L("Marktwert (Kurs mal Aktien)", "Market value (price times shares)"), doc.money(mc)]] + (V.now_rows(m) or [[L("Kurs-Buchwert-Verhältnis", "Price-to-book ratio"), de(mc / r["equity"], 2)]]
                                                                                                    + ([[L("Kurs-Gewinn-Verhältnis", "Price-earnings ratio"), de(mc / r["net_income"], 1)]] if r.get("net_income") and r["net_income"] > 0 else []))
        body += doc.table(lines, [L("Bewertung an der Börse", "Valuation on the stock market"), day(m["price"]["date"])], "num")
        if r.get("roe") is not None:
            body += L(f"<p>Faustregel zum Einordnen: Ein Kurs-Buchwert-Verhältnis über 1 heißt, dass Anleger dauerhaft mehr Rendite erwarten, als sie für das Risiko verlangen. Die letzte Eigenkapitalrendite liegt bei {pct(r['roe'])}.</p>",
                      f"<p>A rule of thumb: a price-to-book ratio above 1 means that investors expect a lasting return above what they require for the risk. The latest return on equity is {pct(r['roe'])}.</p>")
    doc.section(L("Kennzahlen für Finanzunternehmen", "Ratios for financial companies"), body, _pa())


def market_page(doc: Doc) -> None:
    m, p = doc.m, doc.m["price"]
    if not p:
        return
    marks = []
    if m["type"] == "full":
        marks = [(L("Basiswert", "Base value"), m["scenarios"]["items"]["base"]["per_share"], C.ACCENT)]
    svg = C.price(p["history"], marks, L("Kursverlauf", "Share price"))
    if not svg:
        return
    h0, h1 = p["history"][0], p["history"][-1]
    ch = h1[1] / h0[1] - 1
    ref = price_ref(doc)
    body = L(f'<p class="lead">Am {day(p["date"])} kostete eine Aktie {de(p["close"], 2)} {esc(p["currency"] or "")}{ref}. Seit {day(h0[0])} hat sich der Kurs um {pct(ch, 0)} verändert, ohne Dividenden.</p>',
             f'<p class="lead">On {day(p["date"])} a share cost {de(p["close"], 2)} {esc(p["currency"] or "")}{ref}. Since {day(h0[0])} the price has changed by {pct(ch, 0)}, without dividends.</p>')
    body += doc.figure(L(f"Kurs, wöchentlich, in {p['currency'] or ''}", f"Price, weekly, in {p['currency'] or ''}"), svg, L("Schlusskurse, um Aktiensplits bereinigt, soweit die Quelle das tut.", "Closing prices, adjusted for share splits as far as the source does so."))
    b = m["base"]
    rows = [[L("Durchschnitt der letzten drei Monate", "Average of the last three months"), f"{de(p['avg_3m'], 2)} {esc(p['currency'] or '')}"], [L("Tiefster Kurs in 52 Wochen", "Lowest price in 52 weeks"), de(p["low_52w"], 2)],
            [L("Höchster Kurs in 52 Wochen", "Highest price in 52 weeks"), de(p["high_52w"], 2)]]
    if m["shares"]:
        mc = p["close"] * m["shares"]
        rows += [[L("Aktien", "Shares") + doc.ref("shares", b), de(m["shares"] / 1e6, 1) + L(" Mio.", " m")], [L("Marktwert (Kurs mal Aktien)", "Market value (price times shares)"), doc.money(mc)]]
        ni, eq, dv = doc.v("net_income_parent", b), doc.v("equity_parent", b), doc.v("dividends_paid", b)
        rows += V.now_rows(m) or ([[L(f"Kurs-Gewinn-Verhältnis auf {b}", f"Price-earnings ratio on {b}"), de(mc / ni, 1)]] if ni and ni > 0 else []) + ([[L(f"Kurs-Buchwert-Verhältnis auf {b}", f"Price-to-book ratio on {b}"), de(mc / eq, 1)]] if eq and eq > 0 else [])
        if dv:
            rows.append([L(f"Dividendenzahlung {b} zum Marktwert", f"Dividend payment {b} to market value"), pct(dv / mc) if dv / mc >= 0.0005 else L("unter 0,1 %", "below 0.1%")])
    body += doc.table(rows, [L("Börse auf einen Blick", "Stock market at a glance"), ""], "num")
    doc.section(L("An der Börse", "On the stock market"), body, _pa())


def esg_page(doc: Doc) -> None:
    e = doc.m.get("esg") or []
    if len(e) < 3:
        return
    u = {"tCO2e": "t CO₂e"}
    rows = [[esc(x["label"]) + doc.src.filing(x["filing_id"], x["page"]), str(x["fiscal_year"]), f"{de(x['value'], 1 if x['unit'] == '%' else 0)} {esc(u.get(x['unit'] or '', x['unit'] or ''))}"] for x in e[:10]]
    body = L('<p class="lead">Ausgewählte Angaben aus dem Nachhaltigkeitsbericht, wie das Unternehmen sie veröffentlicht hat.</p>', '<p class="lead">Selected data from the sustainability report, as the company published them.</p>')
    body += doc.table(rows, [L("Angabe", "Item"), L("Jahr", "Year"), L("Wert", "Value")], "num")
    body += L("<p>Die Werte wurden automatisch aus Tabellen gelesen. Eine Wertung nimmt der Bericht nicht vor. In die Rechnung von Kapitel 4 gehen sie nicht ein.</p>",
              "<p>The values were read automatically from tables. The report does not judge them. They do not enter the calculation of chapter 4.</p>")
    doc.section(L("Umwelt und Soziales", "Environment and society"), body, _pa())


def themes_page(doc: Doc) -> None:
    """Industry themes (app.report_pdf.themes): rising themes of the sector the company names, with the passage, and those it does not."""
    t = doc.m.get("themes")
    sector = tr(SECTORS[t["scope"]]) if t and t.get("scope") in SECTORS else (t or {}).get("scope_name")
    b = TH.blocks(t, doc.name, sector, TH.web_base(), doc.src.filing)
    if not b:
        return
    if b["named"]:     # the passages take room: the themes it does not name get their own page (the printer joins the two when they fit)
        doc.section(L("Branchenthemen", "Industry themes"), b["lead"] + f"<h3>{TH.named_title()}</h3>" + b["named"], _pa())
        if b["missing"]:
            doc.section(TH.missing_title(), b["missing"], _pa())
    else:
        doc.section(L("Branchenthemen", "Industry themes"), b["lead"] + f"<h3>{TH.missing_title()}</h3>" + b["missing"], _pa())


def signals(doc: Doc) -> tuple[list[str], list[str]]:
    """Strengths and risks (app.report_pdf.findings): each line compares two figures and says why it matters."""
    plus, minus = by_side(doc.m)
    return [f"{f['text']} {f['why']}" for f in plus], [f"{f['text']} {f['why']}" for f in minus]


def signals_page(doc: Doc) -> None:
    plus, minus = signals(doc)
    li = lambda xs: "".join(f"<li>{x}</li>" for x in xs) or L("<li>Kein Befund aus den gespeicherten Zahlen.</li>", "<li>No finding from the stored figures.</li>")  # noqa: E731
    body = L('<p class="lead">Feste Regeln vergleichen Zahlen mit Zahlen. Das ersetzt kein Urteil über Produkte, Kunden, Wettbewerb oder Führung. Dazu sagen die gespeicherten Zahlen nichts.</p>',
             '<p class="lead">Fixed rules compare figures with figures. That does not replace a judgement on products, customers, competition or management. The stored figures say nothing about these.</p>')
    body += f'<div class="two"><div><h3>{L("Was für das Unternehmen spricht", "What speaks for the company")}</h3><ul>{li(plus)}</ul></div><div><h3>{L("Worauf zu achten ist", "What to watch")}</h3><ul>{li(minus)}</ul></div></div>'
    body += L('<div class="box info"><p><b>So entstehen die Punkte.</b> Jede Zahl wird verglichen: mit der eigenen Geschichte, mit Vergleichsfirmen oder mit einer festen Schwelle. Unter fünf Prozent Abstand steht hier nichts. Die wichtigsten Punkte stehen oben.</p></div>',
              '<div class="box info"><p><b>How the points come about.</b> Every figure is compared: with its own history, with peers or with a fixed threshold. A gap below five percent is not listed. The most important points come first.</p></div>')
    doc.section(L("Stärken und Fragezeichen", "Strengths and question marks"), body, _pa())


TITLES = {"executive_summary": ("Zusammenfassung", "Summary"), "company_profile": ("Profil", "Profile"), "management": ("Führung", "Management"), "governance_csr": ("Unternehmensführung", "Governance"),
          "shareholders": ("Aktionäre", "Shareholders"), "market_competition": ("Markt und Wettbewerb", "Market and competition"), "fundamentals_forecast": ("Lage und Ausblick", "Position and outlook"),
          "valuation": ("Einordnung der Bewertung", "Putting the valuation in context"), "swot": ("Stärken, Schwächen, Chancen, Risiken", "Strengths, weaknesses, opportunities, threats")}
CHUNK = 2500


_LI = re.compile(r"^\s*(?:[-*•]|(\d+)[.)])\s+(.*)$")


def md_blocks(text: str) -> list[tuple[str, object]]:
    """The Markdown a language model writes, as blocks: ("h", str), ("p", str), ("ul"/"ol", [items]), ("table", (head, rows)).
    Only what AI drafts use; anything else stays text. Single line breaks inside a paragraph are spaces."""
    out: list[tuple[str, object]] = []
    para: list[str] = []

    def flush():
        if para:
            out.append(("p", " ".join(para)))
            para.clear()

    for line in text.replace("\r", "").split("\n"):
        t = line.strip()
        if not t:
            flush()
            continue
        if re.fullmatch(r"(?:-{3,}|\*{3,}|_{3,})", t):
            flush()                                          # a rule: the page has its own dividers
            continue
        if m := re.match(r"^#{1,6}\s+(.*?)\s*#*$", t):
            flush()
            out.append(("h", m.group(1)))
        elif t.startswith("|") and t.count("|") >= 2:
            flush()
            cells = [c.strip() for c in t.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue                                     # the |---|---| line under the head
            if out and out[-1][0] == "table":
                out[-1][1][1].append(cells)
            else:
                out.append(("table", (cells, [])))
        elif m := _LI.match(line):
            flush()
            kind = "ol" if m.group(1) else "ul"
            if out and out[-1][0] == kind and not para:
                out[-1][1].append(m.group(2).strip())
            else:
                out.append((kind, [m.group(2).strip()]))
        elif line[:1].isspace() and out and out[-1][0] in ("ul", "ol") and not para:
            out[-1][1][-1] += " " + t                         # an item that goes on in the next line
        else:
            para.append(re.sub(r"^>\s*", "", t))
    flush()
    return out


def _cost(b: tuple[str, object]) -> int:
    k, v = b
    if k == "table":
        head, rows = v
        return sum(sum(len(c) for c in r) + 80 for r in [head, *rows])
    if k in ("ul", "ol"):
        return sum(len(x) + 60 for x in v)
    return len(v) + (150 if k == "h" else 120)


def split_blocks(blocks: list[tuple[str, object]], size: int = CHUNK) -> list[list[tuple[str, object]]]:
    """Blocks grouped into pages: a paragraph longer than a page is cut at sentence ends, a long list or table between
    items or rows (the table keeps its head); a heading never ends a page."""
    pieces: list[tuple[str, object]] = []
    for k, v in blocks:
        if k == "p":
            cur = ""
            for sent in re.split(r"(?<=[.!?])\s+", v):
                if cur and len(cur) + len(sent) > size * 0.8:
                    pieces.append(("p", cur))
                    cur = sent
                else:
                    cur = f"{cur} {sent}".strip()
            pieces.append(("p", cur))
        elif k in ("ul", "ol", "table"):
            items = v[1] if k == "table" else v
            chunk: list = []
            for it in items:
                nxt = (v[0], [*chunk, it]) if k == "table" else [*chunk, it]
                if chunk and _cost((k, nxt)) > size * 0.8:
                    pieces.append((k, (v[0], chunk) if k == "table" else chunk))
                    chunk = [it]
                else:
                    chunk.append(it)
            if chunk or k == "table":
                pieces.append((k, (v[0], chunk) if k == "table" else chunk))
        else:
            pieces.append((k, v))
    out: list[list[tuple[str, object]]] = [[]]
    used = 0
    for b in pieces:
        cost = _cost(b)
        if used + cost > size and out[-1]:
            carry = [out[-1].pop()] if out[-1][-1][0] == "h" else []
            out.append(carry)
            used = sum(_cost(x) for x in carry)
        out[-1].append(b)
        used += cost
    return [p for p in out if p]


def split_text(text: str, size: int = CHUNK) -> list[list[str]]:
    """Paragraphs grouped into pages; a paragraph longer than a page is cut at sentence ends."""
    return [[str(v) for _, v in page] for page in split_blocks(md_blocks(text), size)]


def md_inline(x: str, mark=None) -> str:
    """One line of AI text as safe HTML: **bold**, *italic*, `code` become formatting, stray markers go; [F1] marks via mark()."""
    h = esc(x)
    h = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: f"<b>{m.group(1) or m.group(2)}</b>", h)
    h = re.sub(r"(?<![\w*])\*(?=\S)(.+?)(?<=\S)\*(?![\w*])", r"<i>\1</i>", h)
    h = re.sub(r"`([^`]+)`", r"\1", h).replace("**", "")
    return re.sub(r"\[((?:F|P)\d+)\]", mark, h) if mark else h


def md_html(blocks: list[tuple[str, object]], mark=None) -> str:
    f = lambda s: md_inline(s, mark)  # noqa: E731
    out = []
    for k, v in blocks:
        if k == "h":
            out.append(f"<h3>{f(v)}</h3>")
        elif k == "p":
            out.append(f"<p>{f(v)}</p>")
        elif k in ("ul", "ol"):
            out.append(f"<{k}>" + "".join(f"<li>{f(x)}</li>" for x in v) + f"</{k}>")
        elif k == "table":
            head, rows = v
            n = max([len(head), *(len(r) for r in rows)])
            row = lambda r, t, n=n: "<tr>" + "".join(f"<{t}>{f(c)}</{t}>" for c in [*r, *[""] * (n - len(r))]) + "</tr>"  # noqa: E731
            out.append(f'<table class="small"><thead>{row(head, "th")}</thead><tbody>' + "".join(row(r, "td") for r in rows) + "</tbody></table>")
    return "".join(out)


# where each AI section stands: the summary opens the report, the qualitative sections join the analysis of chapter 2, the view
# on position and outlook follows the figures, the view on the valuation follows the calculation, SWOT and recommendation close it
NARRATIVE_CHAPTERS = {1: ("executive_summary",), 2: ("company_profile", "management", "governance_csr", "shareholders", "market_competition"),
                      3: ("fundamentals_forecast",), 4: ("valuation",), 5: ("swot",)}


def narrative_pages(doc: Doc, chapter: int | None = None) -> None:
    """AI text of a research report; its [F1]/[P2] marks become numbered sources. Named as a draft until the user confirms it.
    chapter: only the sections of that chapter (NARRATIVE_CHAPTERS); the recommendation comes with chapter 5. None: all."""
    n = doc.m.get("narrative")
    if not n:
        return
    keys = NARRATIVE_CHAPTERS[chapter] if chapter else tuple(TITLES)
    ok = confirmed(n)
    note = L("KI-Entwurf, automatisch gegen die Belege geprüft, vom Nutzer bestätigt.", "AI draft, checked automatically against the evidence, confirmed by the user.") if ok else \
        L("KI-Entwurf, automatisch gegen die Belege geprüft, vom Nutzer noch nicht bestätigt.", "AI draft, checked automatically against the evidence, not yet confirmed by the user.")
    for key, pair in TITLES.items():
        if key not in keys:
            continue
        title = T(pair)
        text = (n.get("sections") or {}).get(key)
        if key == "valuation" and n.get("valuation_outdated"):
            doc.section(title, L('<p class="note">Dieser KI-Text entstand mit einem älteren Rechenweg, dessen Zinsen und Werte von der Bewertung in Teil B abweichen. '
                                  'Seine Einordnung der Bewertung und alle Sätze mit diesen Zahlen sind deshalb weggelassen. Ein neuer KI-Bericht schreibt sie zu den Zahlen dieses Berichts.</p>',
                                  '<p class="note">This AI text was written with an older calculation whose rates and values differ from the valuation in part B. '
                                  'Its view of the valuation and every sentence with those figures are therefore left out. A new AI report writes them to the figures of this report.</p>'), _pa())
            continue
        if not text:
            continue
        cites = {c["id"]: c for c in (n.get("citations") or {}).get(key) or []}

        def mark(mm, cites=cites):
            c = cites.get(mm.group(1))
            if not c:
                return ""
            if c.get("filing_id"):
                doc.src.filings.setdefault(c["filing_id"], {"title": c.get("filing_title") or L("Bericht", "Report"), "released": None, "url": ""})
                return doc.src.filing(c["filing_id"], c.get("page"))
            return doc.src.other("fact:" + (c.get("label") or ""), f"Open Company Facts: {c.get('label') or L('Daten', 'data')}")

        for i, blocks in enumerate(split_blocks(md_blocks(text))):
            html = md_html(blocks, mark)
            body = f'<div class="prose">{html}</div>' + (f'<p class="note">{note}</p>' if i == 0 else "")
            if i == 0:
                doc.section(title, body, _pa())
            else:
                doc.page(f'<p class="kicker">{_pa()}</p><h2>{esc(title)} {L("(Fortsetzung)", "(continued)")}</h2>{body}', "text", part=_pa())
    if chapter in (None, 5):
        recommendation_page(doc, n.get("recommendation"))


def recommendation_page(doc: Doc, r: dict | None) -> None:
    """The recommendation of the AI text: one short section, named as a draft of a language model until the user confirms it."""
    if not r or not any(r.get(k) for k in ("rating", "rationale", "horizon_months")):
        return
    ok = bool(r.get("confirmed"))
    body = ""
    if r.get("rating"):
        body += f'<p class="lead"><b>{L("Einstufung", "Rating")}:</b> {esc(str(r["rating"]))}</p>'
    if r.get("horizon_months"):
        body += f'<p>{L("Zeithorizont", "Time horizon")}: {int(r["horizon_months"])} {L("Monate", "months")}</p>'
    if r.get("rationale"):
        text = re.sub(r"\s*\[(?:F|P)\d+\]", "", str(r["rationale"]))
        body += '<div class="prose">' + md_html(md_blocks(text)) + "</div>"
    elif r.get("rationale_outdated"):
        body += L('<p class="note">Die Begründung des Entwurfs stützt sich auf Werte eines älteren Rechenwegs, die von der Bewertung in Teil B abweichen. Sie ist deshalb weggelassen.</p>',
                  '<p class="note">The draft\'s rationale rests on values from an older calculation that differ from the valuation in part B. It is therefore left out.</p>')
    elif r.get("rationale_language"):
        body += L('<p class="note">Die Begründung des Entwurfs liegt nur auf Englisch vor. Ein neuer KI-Bericht auf Deutsch schreibt sie in der Sprache des Berichts.</p>',
                  '<p class="note">The draft\'s reasoning exists only in German. A new AI report in English writes it in the language of the report.</p>')
    if ok:
        body += L('<p class="note">Vom Nutzer bestätigt. Keine Anlageberatung.</p>', '<p class="note">Confirmed by the user. Not investment advice.</p>')
    else:
        body = L('<div class="box"><p>Entwurf eines Sprachmodells, vom Nutzer noch nicht bestätigt. Keine Anlageberatung.</p></div>',
                 '<div class="box"><p>Draft by a language model, not yet confirmed by the user. Not investment advice.</p></div>') + body
    doc.section(L("Empfehlung", "Recommendation") if ok else L("Empfehlung (KI-Entwurf)", "Recommendation (AI draft)"), body, _pa())


def web_pages(doc: Doc) -> None:
    w = doc.m.get("web") or []
    for i in range(0, min(len(w), 24), 8):
        rows = "".join(f'<li>{esc(x["claim"])}{doc.src.other(x["url"], (x.get("title") or x["url"]) + ", " + (x.get("date_label") or ""), x["url"])}</li>' for x in w[i:i + 8])
        body = L('<p class="lead">Aussagen aus öffentlichen Seiten, jede mit Link und Datum im Quellenverzeichnis. Sie stammen nicht aus geprüften Berichten.</p>',
                 '<p class="lead">Statements from public web pages, each with link and date in the list of sources. They do not come from audited reports.</p>') + f"<ul>{rows}</ul>"
        if i == 0:
            doc.section(L("Aus dem Netz", "From the web"), body, _pa())
        else:
            doc.page(f'<p class="kicker">{_pa()}</p><h2>{L("Aus dem Netz (Fortsetzung)", "From the web (continued)")}</h2>{body}', "text", part=_pa())


# ── part B ──

def part_b(doc: Doc) -> None:
    m, b, v = doc.m, doc.m["base"], doc.m["value"]
    d, sc = m["drivers"], m["scenarios"]["items"]
    x = sc["base"]["drivers"]
    rows = sc["base"]["rows"]
    p = m["params"]
    opn = "EBIT" if d["basis"] == "ebit" else L("Ergebnis vor Steuern", "Profit before tax")
    idw = doc.src.other("idw", L(f"{m['idw_s1']['label']}, Grundsätze zur Durchführung von Unternehmensbewertungen (Methode; Text nicht wiedergegeben)",
                                 f"{m['idw_s1']['label']}, principles for company valuations (method; text not reproduced)"), m["idw_s1"]["url"] or "")
    faub = doc.src.other("faub", V.faub_label(m["faub"]), m["faub"]["url"])
    tax = doc.src.other("tax", L("Abgeltungsteuer 25 % zuzüglich Solidaritätszuschlag 5,5 % (§ 32d EStG, SolZG); Kursgewinne typisiert mit der Hälfte",
                                 "German flat tax of 25% plus solidarity surcharge of 5.5% (section 32d EStG, SolZG); capital gains typified at half"))
    body = L('<div class="box"><p><b>In Anlehnung an IDW S 1.</b> Kein Gutachten eines Wirtschaftsprüfers. ' + NOTICE + '.</p></div>',
             '<div class="box"><p><b>Based on IDW S 1.</b> Not an expert opinion by an auditor. ' + NOTICE.en + '.</p></div>')
    fy = f"{b}" + ((L(", endete am ", ", ended ") + day(p['fy_end'])) if p["fy_end"] else L(", Ende nicht gespeichert", ", end not stored"))
    if not is_en():
        frame = [["<b>Bewertungsobjekt</b>", f"Eigenkapital von {esc(doc.name)} (Konzern, Anteil der Aktionäre), ISIN {esc(doc.c.get('isin') or 'n. v.')}"],
                 ["<b>Bewertungsanlass</b>", "Private Forschung. Kein gesetzlicher oder vertraglicher Anlass."],
                 ["<b>Bewertungsstichtag</b>", day(m["date"])], ["<b>Letzte vier Quartale</b>" if m.get("basis") == "ttm" else "<b>Letztes Geschäftsjahr</b>", fy],
                 ["<b>Wertkonzept</b>", "Objektivierter Wert nach dem Ertragswertverfahren" + idw + ": der Wert für einen typischen, in Deutschland unbeschränkt steuerpflichtigen Privatanleger, der das Unternehmen im bisherigen Konzept fortführt."],
                 ["<b>Steuern des Anlegers</b>", f"Dividenden {pct(p['tax_dividends'], 3)}, Kursgewinne wirksam {pct(p['tax_gains'], 4)}{tax}"],
                 ["<b>Datenbasis</b>", "Veröffentlichte Berichte, automatisch gelesen. Keine internen Unterlagen, keine Gespräche."]]
        steps = "<h3>So läuft die Rechnung</h3><ul><li>Vergangenheit ansehen und bereinigen, soweit die Daten es erlauben.</li><li>Fünf Jahre planen. Wächst das Unternehmen deutlich schneller als der Wachstumsabschlag, folgen fünf Übergangsjahre. Danach wächst das Ergebnis gleichmäßig.</li><li>Überschüsse der Eigentümer nach Steuern bestimmen.</li><li>Mit dem Kapitalisierungszins auf heute umrechnen.</li><li>Mit Börsenkurs und Vergleichsunternehmen abgleichen.</li></ul>"
    else:
        frame = [["<b>Object of valuation</b>", f"Equity of {esc(doc.name)} (group, shareholders' share), ISIN {esc(doc.c.get('isin') or na())}"],
                 ["<b>Reason for valuation</b>", "Private research. No legal or contractual reason."],
                 ["<b>Valuation date</b>", day(m["date"])], ["<b>Last four quarters</b>" if m.get("basis") == "ttm" else "<b>Latest fiscal year</b>", fy],
                 ["<b>Concept of value</b>", "Objectified value by the earnings value method" + idw + ": the value for a typical private investor with unlimited tax liability in Germany who continues the company in its current concept."],
                 ["<b>Investor taxes</b>", f"Dividends {pct(p['tax_dividends'], 3)}, effective on capital gains {pct(p['tax_gains'], 4)}{tax}"],
                 ["<b>Data basis</b>", "Published reports, read automatically. No internal documents, no interviews."]]
        steps = "<h3>How the calculation runs</h3><ul><li>Look at the past and adjust it as far as the data allow.</li><li>Plan five years. If the company grows much faster than the growth deduction, five transition years follow. After that the result grows steadily.</li><li>Determine the surpluses for the owners after tax.</li><li>Discount them to today with the capitalisation rate.</li><li>Compare with the share price and with peers.</li></ul>"
    body += doc.table(frame, [L("Rahmen", "Framework"), ""]) + steps
    doc.section(L("Gegenstand und Rahmen", "Object and framework"), body, _pb())
    # past
    l3 = m["years"][-3:]
    ys = m["years"][-5:]
    body = L(f'<p class="lead">Grundlage der Planung sind die Jahre {l3[0]} bis {l3[-1]}. Die Zahlen sind wie berichtet übernommen. Bereinigt sind nur Wertminderungen, die weit über dem Üblichen liegen. Andere einmalige Posten sind nicht zuverlässig gespeichert.</p>',
             f'<p class="lead">The plan is based on the years {l3[0]} to {l3[-1]}. The figures are taken as reported. Only impairments far above the usual level are adjusted. Other one-off items are not stored reliably.</p>')
    body += doc.years_table([("revenue", L("Umsatz", "Revenue")), ("ebit", "EBIT"), ("profit_before_tax", L("Ergebnis vor Steuern", "Profit before tax")), ("income_tax", L("Ertragsteuern", "Income taxes")), ("net_income", L("Jahresüberschuss", "Net income")),
                             ("net_income_parent", L("davon Aktionäre", "of which shareholders")), ("dividends_paid", L("Dividenden", "Dividends")), ("equity_parent", L("Eigenkapital der Aktionäre", "Shareholders' equity"))], ys)
    def dv(code: str, y: int, over: str = "revenue"):
        a, c = doc.v(code, y), doc.v(over, y)
        return a / c if a is not None and c else None
    op = d["basis"] if d["basis"] == "ebit" else "profit_before_tax"
    ratio = [[L(f"{opn}-Marge", f"{opn} margin")] + [pct(dv(op, y)) for y in ys], [L("Steuerquote", "Tax rate")] + [pct(dv("income_tax", y, "profit_before_tax")) for y in ys],
             [L("Ausschüttung", "Payout")] + [pct(dv("dividends_paid", y, "net_income_parent"), 0) for y in ys]]
    if "capex" not in m["limits"]:
        ratio += [[L("Investitionen zum Umsatz", "Investment to revenue")] + [pct(dv("capex", y)) for y in ys], [L("Abschreibungen zum Umsatz", "Depreciation to revenue")] + [pct(dv("d_and_a", y)) for y in ys]]
    body += doc.table(ratio, [L("Kennzahl (berechnet)", "Ratio (calculated)")] + [str(y) for y in ys], "num small")
    body += doc.figure(L(f"{opn} je Geschäftsjahr, in Mio. {doc.cur}", f"{opn} per fiscal year, in {million(doc.cur)}"), C.bars([(str(y), doc.v(op, y)) for y in m["years"]], opn, lambda q: de(q / 1e6, 0), h=200), "")
    g0h = pct(d.get('g0_history', d['g0']))
    t0 = d.get("tax0") if d.get("tax0") is not None else d["tax"]
    taxt = pct(d["tax"]) if abs(t0 - d["tax"]) < 0.0005 else L(f"{pct(t0)} (eigener Schnitt), im Plan auf {pct(d['tax'])} (gesetzlich)", f"{pct(t0)} (own average), moving to {pct(d['tax'])} (statutory) in the plan")
    body += L(f"<p>Verwendet werden: Marge {pct(d['margin'])}, Steuerquote {taxt}, Ausschüttung {pct(d['payout'], 0)}. Das angesetzte Umsatzwachstum aus der eigenen Geschichte beträgt {g0h}.</p>",
              f"<p>Used: margin {pct(d['margin'])}, tax rate {taxt}, payout {pct(d['payout'], 0)}. The revenue growth taken from the company's own history is {g0h}.</p>")
    doc.section(L("Analyse der Vergangenheit", "Analysis of the past"), body, _pb())
    # planning
    ol = m.get("outlook")
    if m.get("user_plan"):
        body = L('<p class="lead">Umsatz und Ergebnis hat der Nutzer vorgegeben. Die übrigen Zeilen folgen den Regeln unten.</p>', '<p class="lead">The user set revenue and result. The other lines follow the rules below.</p>')
    else:
        body = L('<p class="lead">Diese Planung ist eine Fortschreibung nach festen Regeln. Sie ist keine Prognose des Unternehmens.</p>', '<p class="lead">This plan is an extrapolation by fixed rules. It is not a forecast by the company.</p>')
    hist = [(str(y), doc.v("revenue", y)) for y in m["years"][-4:]]
    body += doc.figure(L(f"Umsatz: berichtet und geplant, in Mio. {doc.cur}", f"Revenue: reported and planned, in {million(doc.cur)}"),
                       C.bars(hist + [(str(r["year"]), r["revenue"]) for r in rows], L("Umsatz berichtet und geplant", "Revenue reported and planned"), lambda q: de(q / 1e6, 0), split=len(hist), h=200), "")
    def plan_row(label: str, key: str, sign: int = 1) -> list[str]:
        return [label] + [de(sign * r[key] / 1e6, 0) for r in shown]
    shown = rows if len(rows) <= 6 else [*rows[:5], rows[-1]]
    t = [[L("Umsatzwachstum", "Revenue growth")] + [pct(r["growth"]) for r in shown], plan_row(L("Umsatz", "Revenue"), "revenue"), plan_row(opn, "ebit")]
    if d["basis"] == "ebit":
        t += [plan_row(L("Finanzergebnis", "Financial result"), "finance")]
    t += [plan_row(L("Ertragsteuern", "Income taxes"), "tax", -1), plan_row(L("Anteile anderer Gesellschafter", "Minority interests"), "minorities", -1), plan_row(L("Ergebnis der Aktionäre", "Result to shareholders"), "earnings"),
          plan_row(L("davon Ausschüttung", "of which payout"), "dividends"), plan_row(L("davon im Unternehmen gebunden", "of which retained in the company"), "reinvestment"), plan_row(L("davon direkt zugerechnet", "of which attributed directly"), "attributed")]
    body += doc.table(t, ["in " + esc(million(doc.cur))] + [str(r["year"]) for r in shown], "num small")
    if ol:
        srcref = doc.src.filing(ol["filing_id"], ol["page"]) if ol.get("filing_id") and ol["filing_id"] in doc.src.filings else doc.src.other(
            ol["url"] or ol["kind"], (L("Prognose des Unternehmens", "Company guidance") if ol["kind"] == "guidance" else L("Vom Unternehmen zusammengestellte Analystenschätzungen", "Analyst estimates compiled by the company")) + f", {day(ol['on'])}", ol["url"] or "")
        first = L(f"{'der Prognose des Unternehmens' if ol['kind'] == 'guidance' else 'dem gespeicherten Konsens'} vom {day(ol['on'])} ({pct(ol['low'])} bis {pct(ol['high'])}){srcref}",
                  f"{'the company guidance' if ol['kind'] == 'guidance' else 'the stored consensus'} of {day(ol['on'])} ({pct(ol['low'])} to {pct(ol['high'])}){srcref}")
    else:
        first = L(f"dem durchschnittlichen Wachstum seit {d['first']}", f"the average growth since {d['first']}")
    flat = d.get("margin0") is None or abs(d["margin0"] - x["margin"]) < 0.0005 or "margin" in (m["scenarios"]["changed"].get("base") or {})
    if not is_en():
        g0 = x["g0"] or 0.0
        rules = [f"Umsatz: Im ersten Planjahr {'wächst er um' if g0 >= 0 else 'sinkt er um'} {pct(abs(g0))}, nach {first}. Danach nähert sich das Wachstum gleichmäßig dem Wachstumsabschlag von {pct(x['growth'])}.",
                 f"{opn}: Marge {pct(x['margin'])}, gleichbleibend." if flat else f"{opn}: Marge startet bei {pct(d['margin0'])} (letzte Periode) und geht in gleichen Schritten auf {pct(x['margin'])}.",
                 (f"Finanzergebnis: Schnitt der letzten Jahre ({doc.money(d['finance'])}), wächst mit dem Umsatz. Zinsen auf neue Überschüsse werden nicht gerechnet, weil die Überschüsse den Eigentümern zugerechnet sind." if d["basis"] == "ebit" else "Finanzergebnis: in der Marge vor Steuern enthalten."),
                 (f"Steuern: {pct(d['tax'])}." if abs(t0 - d["tax"]) < 0.0005 else f"Steuern: Die eigene Quote von {pct(t0)} liegt weit über dem gesetzlichen Satz von {pct(d['tax'])}. Sie geht in gleichen Schritten auf ihn zu.") + f" Andere Gesellschafter: {pct(d['minority'])} des Jahresüberschusses.",
                 ("Gebundene Mittel: Das Eigenkapital wächst mit dem Umsatz." if d.get("captive") else "Gebundene Mittel: betriebliches Vermögen je Euro Umsatz mal Umsatzzuwachs, soweit mit Eigenkapital finanziert. Mindestens die Investitionen über den Abschreibungen; dieser Teil sinkt mit dem Wachstum." if d.get("assets_pct") is not None else "Gebundene Mittel: Das Eigenkapital ohne Firmenwert wächst mit dem Umsatz."),
                 "Dauerhaftes Ergebnis: Abschreibungen auf Zukäufe, die niemand ersetzt, belasten es nicht. Konzerne ab 750 Mio. Euro Umsatz tragen mindestens 15 % Steuern."]
    else:
        g0 = x["g0"] or 0.0
        rules = [f"Revenue: in the first plan year it {'grows' if g0 >= 0 else 'falls'} by {pct(abs(g0))}, following {first}. After that, growth moves evenly towards the growth deduction of {pct(x['growth'])}.",
                 f"{opn}: margin {pct(x['margin'])}, constant." if flat else f"{opn}: the margin starts at {pct(d['margin0'])} (latest period) and moves in equal steps to {pct(x['margin'])}.",
                 (f"Financial result: average of recent years ({doc.money(d['finance'])}), grows with revenue. No interest is calculated on new surpluses, because the surpluses are attributed to the owners." if d["basis"] == "ebit" else "Financial result: included in the margin before tax."),
                 (f"Taxes: {pct(d['tax'])}." if abs(t0 - d["tax"]) < 0.0005 else f"Taxes: the own rate of {pct(t0)} is far above the statutory rate of {pct(d['tax'])}. It moves towards it in equal steps.") + f" Minority interests: {pct(d['minority'])} of net income.",
                 ("Capital tied up: equity grows with revenue." if d.get("captive") else "Capital tied up: operating assets per euro of revenue times the growth in revenue, as far as financed by equity. At least the investment above depreciation; this part falls with growth." if d.get("assets_pct") is not None else "Capital tied up: equity without goodwill grows with revenue."),
                 "Sustainable result: amortisation of acquisitions that nobody replaces does not burden it. Groups with revenue of EUR 750 m or more pay at least 15% tax."]
    body += f"<h3>{L('Regeln', 'Rules')}</h3><ul>" + "".join(f"<li>{r}</li>" for r in rules) + "</ul>"
    doc.section(L("Planungsrechnung", "Plan"), body, _pb())
    V.bridge_section(doc, esc)
    # capitalisation rate
    br, bt = m["base_rate"], m["beta"]
    brs = doc.src.other("curve", L(f"{br['label']}, Stand {day(br['to'])}", f"{br['label']}, as of {day(br['to'])}"), br["url"])
    if bt["source"] == "own":
        bts = doc.src.other("beta", L(f"Eigene Regression: {bt['n']} Monatsrenditen {bt['from']} bis {bt['to']} gegen {bt['market']} (Kenneth R. French Data Library), Kurse wie angegeben",
                                      f"Own regression: {bt['n']} monthly returns {bt['from']} to {bt['to']} against {bt['market']} (Kenneth R. French Data Library), prices as stated"))
    else:
        bts = doc.src.other("beta", L(f"Beta: {bt['market']}, eigene Berechnung aus gespeicherten Kursen", f"Beta: {bt['market']}, own calculation from stored prices"))
    k = v["k"]
    rf = x["base_rate"] * (1 - p["tax_dividends"])
    body = L(f'<p class="lead">Der Kapitalisierungszins ist die Rendite, die ein Anleger bei gleichem Risiko anderswo erwarten würde: {pct(k, 2)} nach Steuern.</p>',
             f'<p class="lead">The capitalisation rate is the return an investor would expect elsewhere at the same risk: {pct(k, 2)} after tax.</p>')
    body += doc.table([[L("Basiszins vor Steuern", "Base rate before tax") + brs, pct(x["base_rate"], 2)], [L("abzüglich Steuer des Anlegers", "less investor tax") + tax, f"{pct(-x['base_rate'] * p['tax_dividends'], 2)}"],
                       [L("Basiszins nach Steuern", "Base rate after tax"), pct(rf, 2)], [L("Marktrisikoprämie nach Steuern", "Market risk premium after tax") + faub, pct(x["mrp"], 2)], ["Beta" + bts, de(x["beta"], 2)],
                       [L("Risikozuschlag (Prämie mal Beta)", "Risk premium (premium times beta)"), pct(x["mrp"] * x["beta"], 2)], [L("<b>Kapitalisierungszins</b>", "<b>Capitalisation rate</b>"), f"<b>{pct(k, 2)}</b>"],
                       [L("Wachstumsabschlag (nur nach dem Planungszeitraum)", "Growth deduction (only after the plan period)"), pct(x["growth"], 2)]], [L("Baustein", "Component"), L("Wert", "Value")], "num")
    if len(br["points"]) > 1:
        body += doc.figure(L(f"Zinskurve, Mittel {day(br['from'])} bis {day(br['to'])}", f"Yield curve, average {day(br['from'])} to {day(br['to'])}"),
                           C.line([(f"{int(t)} {L('J.', 'y')}", r) for t, r in br["points"]], L("Zinskurve", "Yield curve"), lambda q: pct(q, 2), h=170), f"{esc(br['label'])}")
    cur_note = "" if doc.cur == "EUR" else " " + tr(V.LIMITS["base_rate_substitute"]) if br.get("substitute") else L(
        f" Für {esc(doc.cur)} dient die Kurve der US-Staatsanleihen (Pari-Renditen, keine Nullkuponrenditen); die Prämie bleibt die für Deutschland empfohlene. Das ist eine Vereinfachung.",
        f" For {esc(doc.cur)} the curve of US Treasury bonds is used (par yields, not zero-coupon yields); the premium stays the one recommended for Germany. This is a simplification.")
    if not is_en():
        body += f"<ul><li>Basiszins: ein einheitlicher Satz mit demselben Barwert wie die Zinskurve, Mittel über drei Monate, ab 30 Jahren konstant; {pct(br['raw'], 2)} vor Rundung auf Viertelprozent.{cur_note}</li>" \
                f"<li>Marktrisikoprämie: Mitte der empfohlenen Spanne von {pct(m['mrp_range'][0])} bis {pct(m['mrp_range'][1])}. Sie gilt ab dem {day(m['faub']['from'])}; für andere Stichtage nimmt der Bericht die damals gültige.</li>" \
                + (f"<li>Beta: {de(bt['raw'], 2)} roh, {de(bt['beta'], 2)} nach Anpassung an 1 (Blume). Erklärter Anteil {pct(bt['r2'], 0)}, Standardfehler {de(bt['se'], 2)}. Aktie und Markt in derselben Währung.</li>" if bt["source"] == "own" else f"<li>Beta: {esc(bt['market'])}. {tr(V.LIMITS['beta_' + bt['source']])}</li>") + \
                f"<li>Wachstumsabschlag {pct(x['growth'])}: Vereinbarung des Modells, unter der erwarteten Inflation. Die Wirkung steht bei der Sensitivität.</li></ul>"
    else:
        body += f"<ul><li>Base rate: a single rate with the same present value as the yield curve, average over three months, constant from 30 years; {pct(br['raw'], 2)} before rounding to a quarter percent.{cur_note}</li>" \
                f"<li>Market risk premium: middle of the recommended range of {pct(m['mrp_range'][0])} to {pct(m['mrp_range'][1])}. It applies from {day(m['faub']['from'])}; for other valuation dates the report uses the one valid then.</li>" \
                + (f"<li>Beta: {de(bt['raw'], 2)} raw, {de(bt['beta'], 2)} after adjustment towards 1 (Blume). Explained share {pct(bt['r2'], 0)}, standard error {de(bt['se'], 2)}. Share and market in the same currency.</li>" if bt["source"] == "own" else f"<li>Beta: {esc(bt['market'])}. {tr(V.LIMITS['beta_' + bt['source']])}</li>") + \
                f"<li>Growth deduction {pct(x['growth'])}: a convention of the model, below expected inflation. Its effect is shown under sensitivity.</li></ul>"
    doc.section(L("Kapitalisierungszinssatz", "Capitalisation rate"), body, _pb())
    # value
    tv = v["terminal"]
    vr = [[str(r["year"]), de(r["earnings"] / 1e6, 0), de(r["dividends"] / 1e6, 0), de(r["attributed"] / 1e6, 0), de(r["flow_to_owners"] / 1e6, 0), de(r["discount_factor"], 4), de(r["pv"] / 1e6, 0)] for r in v["rows"]]
    vr.append([L("danach", "after"), de(tv["earnings"] / 1e6, 0), "", "", de(tv["flow_to_owners"] / 1e6, 0), "", de(tv["pv"] / 1e6, 0)])
    body = L(f'<p class="lead">Der Ertragswert des Eigenkapitals beträgt {doc.money(v["equity_value"])}. Das sind {de(v["per_share"], 2)} {esc(doc.cur)} je Aktie.</p>',
             f'<p class="lead">The earnings value of equity is {doc.money(v["equity_value"])}. That is {de(v["per_share"], 2)} {esc(doc.cur)} per share.</p>')
    body += doc.table(vr, [L("Jahr", "Year"), L("Ergebnis", "Result"), L("Ausschüttung", "Payout"), L("zugerechnet", "attributed"), L("an Eigentümer nach Steuern", "to owners after tax"), L("Faktor", "Factor"), L("Barwert", "Present value")], "num small")
    body += L(f'<p class="note">In Mio. {esc(doc.cur)}. „Danach“ steht für alle Jahre nach dem Planungszeitraum.</p>', f'<p class="note">In {esc(million(doc.cur))}. “After” stands for all years after the plan period.</p>')
    st = [[L("Barwert der Planjahre", "Present value of the plan years"), doc.money(v["pv_detailed"])], [L("Barwert der Zeit danach", "Present value of the time after"), f"{doc.money(tv['pv'])} ({pct(tv['share_of_value'], 0)})"],
          [L("Wert zum Ende des letzten Geschäftsjahres", "Value at the end of the latest fiscal year"), doc.money(v["technical_value"])],
          [L(f"Aufzinsung auf den Stichtag ({v['days']} Tage)", f"Compounding to the valuation date ({v['days']} days)"), L("mal ", "times ") + de(v['factor'], 4)], [L("<b>Ertragswert</b>", "<b>Earnings value</b>"), f"<b>{doc.money(v['operating'])}</b>"],
          [L("Nicht betriebsnotwendiges Vermögen", "Non-operating assets"), doc.money(v["non_operating"]) if v["non_operating"] is not None else L("n. v., nicht angesetzt", "n/a, not included")],
          *([[L("Finanzierungsgeschäft (getrennt bewertet)", "Financing business (valued separately)"), doc.money(v["other_parts"])]] if v.get("other_parts") else []),
          [L("Aktien", "Shares") + doc.ref("shares", b), f"{de(m['shares'] / 1e6, 1)}{L(' Mio.', ' m')}"], [L("<b>Wert je Aktie</b>", "<b>Value per share</b>"), f"<b>{de(v['per_share'], 2)} {esc(doc.cur)}</b>"]]
    body += f"<h3>{L('Vom Barwert zum Wert je Aktie', 'From present value to value per share')}</h3>" + doc.table(st, [L("Schritt", "Step"), ""], "num")
    body += L(f"<p>Für die Zeit danach unterstellt das Modell: Das Ergebnis wächst mit {pct(tv['growth'])}. Damit das Eigenkapital mitwächst, bleiben {doc.money(tv['growth_retention'])} im Unternehmen. Vom Rest werden {pct(tv['payout'], 0)} ausgeschüttet und der andere Teil den Eigentümern direkt zugerechnet (Vereinbarung nach der Vergleichsanlage).</p>",
              f"<p>For the time after, the model assumes: the result grows by {pct(tv['growth'])}. So that equity grows along, {doc.money(tv['growth_retention'])} stays in the company. Of the rest, {pct(tv['payout'], 0)} is paid out and the other part is attributed directly to the owners (convention based on the comparable investment).</p>")
    doc.section(L("Ertragswert", "Earnings value"), body, _pb())
    if m.get("finance_arm"):
        doc.section(L("Finanzierungsgeschäft", "Financing business"), V.arm_rows(doc), _pb())
    scenarios_page(doc, opn)
    sensitivity_page(doc)
    plausibility_page(doc)
    V.market_section(doc, esc)
    gap_page(doc)
    limits_page(doc)


def scenarios_page(doc: Doc, opn: str) -> None:
    m = doc.m
    it, ch = m["scenarios"]["items"], m["scenarios"]["changed"]
    ks = ("down", "base", "up")
    def mark(k: str, key: str) -> str:
        return " *" if key in (ch.get(k) or {}) else ""
    rows = []
    for key, f in (("g0", pct), ("margin", pct), ("capex_pct", pct), ("beta", lambda q: de(q, 2)), ("base_rate", lambda q: pct(q, 2)), ("mrp", lambda q: pct(q, 2)), ("growth", pct)):
        label = L(f"{opn}-Marge", f"{opn} margin") if key == "margin" else T(DRIVER[key])
        if all(it[k]["drivers"][key] is None for k in ks):
            continue
        rows.append([label] + [f(it[k]["drivers"][key]) + mark(k, key) for k in ks])
    rows += [[L("Kapitalisierungszins", "Capitalisation rate")] + [pct(it[k]["k"], 2) for k in ks], [L("Ergebnis der Aktionäre im letzten Planjahr", "Result to shareholders in the last plan year")] + [doc.money(it[k]["rows"][-1]["earnings"]) for k in ks],
             [L("<b>Wert je Aktie</b>", "<b>Value per share</b>")] + [f"<b>{de(it[k]['per_share'], 2)} {esc(doc.cur)}</b>" if it[k]["per_share"] is not None else L("kein positiver Wert", "no positive value") for k in ks]]
    if m["price"]:
        rows.append([L("Abstand zum Kurs", "Gap to price")] + [pct(it[k]["per_share"] / m["price"]["close"] - 1, 0) if it[k]["per_share"] is not None else na() for k in ks])
    pr = m["scenarios"]["probabilities"]
    if pr:
        rows.append([L("Wahrscheinlichkeit (vom Nutzer gesetzt)", "Probability (set by the user)")] + [pct(pr[k], 0) for k in ks])
    body = L('<p class="lead">Drei Wege in die Zukunft. Die Treiber folgen festen Regeln aus der eigenen Geschichte des Unternehmens.</p>', '<p class="lead">Three paths into the future. The drivers follow fixed rules from the company\'s own history.</p>')
    body += doc.table(rows, [L("Treiber", "Driver"), *[tr(SC[k]) for k in ks]], "num")
    if ch:
        body += L('<p class="note">* vom Nutzer geändert.</p>', '<p class="note">* changed by the user.</p>')
    if m["scenarios"]["weighted"] is not None:
        w = de(m["scenarios"]["weighted"], 2)
        body += L(f'<div class="box info"><p>Mit den Wahrscheinlichkeiten des Nutzers ergibt sich ein gewichteter Wert von <b>{w} {esc(doc.cur)}</b> je Aktie.</p></div>',
                  f'<div class="box info"><p>With the probabilities of the user, the weighted value is <b>{w} {esc(doc.cur)}</b> per share.</p></div>')
    else:
        body += L('<p class="note">Der Bericht setzt keine Wahrscheinlichkeiten. Nur der Nutzer kann sie vorgeben.</p>', '<p class="note">The report sets no probabilities. Only the user can set them.</p>')
    body += scenario_chart(doc)
    ol = m.get("outlook")
    if not is_en():
        body += "<h3>Regeln der Treiber</h3><ul>" + \
            (f"<li>Wachstum: Spanne {'der Prognose des Unternehmens' if ol['kind'] == 'guidance' else 'der Analystenschätzungen'}; ist sie ein Punktwert, kommt die Breite aus der eigenen Geschichte.</li>" if ol else "<li>Wachstum: Basis ist der Schnitt der letzten Jahre. Vorsicht und Zuversicht sind das untere und obere Viertel der jährlichen Raten, begrenzt auf −10 % bis +15 %; die Zuversicht liegt nie unter der Basis.</li>") + \
            "<li>Marge: Basis ist der Schnitt der letzten drei Jahre. Vorsicht und Zuversicht sind das untere und obere Viertel aller gespeicherten Jahre. Läuft die Marge seit Jahren in eine Richtung, liegen beide höchstens ein Viertel unter bzw. ein Drittel über der Basis, außer die letzten zwölf Monate zeigen mehr.</li><li>Investitionen: entsprechend, mit höherem Bedarf im vorsichtigen Fall.</li><li>Kapitalisierungszins: Beta um einen angepassten Standardfehler höher oder niedriger.</li></ul>"
    else:
        body += "<h3>Rules of the drivers</h3><ul>" + \
            (f"<li>Growth: range of {'the company guidance' if ol['kind'] == 'guidance' else 'the analyst estimates'}; if it is a single value, the width comes from the company's own history.</li>" if ol else "<li>Growth: the base case is the average of recent years. The cautious and optimistic cases are the lower and upper quarter of the annual rates, limited to −10% to +15%; the optimistic case is never below the base case.</li>") + \
            "<li>Margin: the base case is the average of the last three years. The cautious and optimistic cases are the lower and upper quarter of all stored years. If the margin has moved in one direction for years, they lie at most a quarter below and a third above the base, unless the last twelve months show more.</li><li>Investment: the same way, with a higher need in the cautious case.</li><li>Capitalisation rate: beta one adjusted standard error higher or lower.</li></ul>"
    doc.section(L("Szenarien", "Scenarios"), body, _pb())


def sensitivity_page(doc: Doc) -> None:
    m = doc.m
    s = m["sensitivity"]
    base = m["scenarios"]["items"]["base"]
    flat = [x for r in s["grid"] for x in r if x is not None]
    lo, hi = min(flat), max(flat)
    g_base = base["drivers"]["growth"]
    body = L('<p class="lead">Kleine Änderungen am Zins und am Wachstum verschieben den Wert stark. Deshalb ist die Spanne wichtiger als die einzelne Zahl.</p><h3>Wert je Aktie nach Zins und Wachstumsabschlag</h3><table class="num heat"><thead><tr><th>Zins</th>',
             '<p class="lead">Small changes in the rate and in growth move the value a lot. That is why the range matters more than the single figure.</p><h3>Value per share by rate and growth deduction</h3><table class="num heat"><thead><tr><th>Rate</th>') \
        + "".join(f"<th>{L('Wachstum', 'Growth')} {pct(g)}</th>" for g in s["gs"]) + "</tr></thead><tbody>"
    for dk, line in zip(s["dk"], s["grid"]):
        body += f"<tr><td>{pct(base['k'] + dk, 2)}</td>"
        for g, x in zip(s["gs"], line):
            if x is None:
                body += f"<td>{na()}</td>"
                continue
            t = (x - lo) / (hi - lo) if hi > lo else .5
            bold = "font-weight:600;outline:1pt solid #14212b;" if dk == 0 and abs(g - g_base) < 1e-9 else ""
            body += f'<td style="{bold}background:rgba(27,94,107,{0.06 + t * 0.42:.2f})">{de(x, 1)}</td>'
        body += "</tr>"
    body += L(f'</tbody></table><p class="note">In {esc(doc.cur)} je Aktie. Je dunkler, desto höher. Umrandet: der Basiswert, wenn er im Raster liegt. Die Planung bleibt gleich.</p>',
              f'</tbody></table><p class="note">In {esc(doc.cur)} per share. The darker, the higher. Framed: the base value, if it lies in the grid. The plan stays the same.</p>')
    if not is_en():
        name = {"margin": "Marge ± 2 Prozentpunkte", "g0": "Wachstum 1. Planjahr ± 2 Punkte", "beta": "Beta ± 0,2", "mrp": "Risikoprämie ± 0,75 Punkte", "base_rate": "Basiszins ± 0,5 Punkte", "growth": "Wachstumsabschlag ± 0,5 Punkte"}
    else:
        name = {"margin": "Margin ± 2 percentage points", "g0": "Growth in plan year 1 ± 2 points", "beta": "Beta ± 0.2", "mrp": "Risk premium ± 0.75 points", "base_rate": "Base rate ± 0.5 points", "growth": "Growth deduction ± 0.5 points"}
    body += doc.figure(L(f"Welche Annahme bewegt den Wert am meisten? ({doc.cur} je Aktie)", f"Which assumption moves the value most? ({doc.cur} per share)"),
                       C.tornado([(name[o["key"]], o["low"], o["high"]) for o in m["tornado"]], base["per_share"], L("Wirkung einzelner Annahmen", "Effect of single assumptions")),
                       L("Eine Annahme wird verändert, alle anderen bleiben gleich. Orange: ungünstig. Blaugrün: günstig.", "One assumption is changed, all others stay the same. Orange: unfavourable. Teal: favourable."))
    doc.section(L("Sensitivität", "Sensitivity"), body, _pb())


def plausibility_page(doc: Doc) -> None:
    m = doc.m
    it = m["scenarios"]["items"]
    pe = m.get("peers") or {"rows": [], "agg": {}, "basis": ""}
    f = [{"name": L("Ertragswert, Szenarien", "Earnings value, scenarios"), "low": it["down"]["per_share"], "high": it["up"]["per_share"], "mid": it["base"]["per_share"], "colour": C.MAIN}]
    for k, n in (("pe", L("Kurs-Gewinn, Vergleich", "Price-earnings, peers")), ("pb", L("Kurs-Buchwert, Vergleich", "Price-to-book, peers")), ("ev_ebit", L("Unternehmenswert zu EBIT", "Enterprise value to EBIT"))):
        a = pe["agg"].get(k)
        if a:
            f.append({"name": n, "low": a["ps_low"], "high": a["ps_high"], "mid": a["per_share"]})
    if m["price"]:
        f.append({"name": L("Börse, 52 Wochen", "Stock market, 52 weeks"), "low": m["price"]["low_52w"], "high": m["price"]["high_52w"], "mid": m["price"]["close"]})
    body = L('<p class="lead">Ein Wert aus einem Modell braucht einen Abgleich mit dem Markt. Der Abgleich ändert das Ergebnis nicht.</p>', '<p class="lead">A value from a model needs a check against the market. The check does not change the result.</p>')
    body += doc.figure(L(f"Wertspannen im Vergleich, {doc.cur} je Aktie", f"Value ranges compared, {doc.cur} per share"), C.ranges(f, m["price"]["close"] if m["price"] else None, L("Wertspannen im Vergleich", "Value ranges compared")),
                       L("Balken: Spanne. Strich: mittlerer Wert. Vergleichsunternehmen: mittlere Hälfte der Werte.", "Bar: range. Line: middle value. Peers: middle half of the values."))
    if m["price"]:
        a3 = m["price"]["avg_3m"]
        body += L(f"<p>Der Durchschnittskurs der letzten drei Monate beträgt {de(a3, 2)} {esc(m['price']['currency'] or '')}. Bei gesetzlichen Abfindungen gilt der Börsenkurs meist als Untergrenze; ein solcher Fall liegt hier nicht vor.</p>",
                  f"<p>The average price of the last three months is {de(a3, 2)} {esc(m['price']['currency'] or '')}. In statutory compensation cases the share price usually counts as the lower limit; there is no such case here.</p>")
    if pe["rows"]:
        peer_src = doc.src.other("peers", L("Open Company Facts: gespeicherte Abschlüsse und Kurse der Vergleichsunternehmen", "Open Company Facts: stored accounts and prices of the peers"))
        rows = [[esc(r["name"][:34]), esc(r["country"] or ""), str(r["year"] or ""), de(r["pe"], 1), de(r["pb"], 1), pct(r["margin"]), esc(r.get("reason") or "")] for r in pe["rows"][:8]]
        body += f"<h3>{L('Vergleichsunternehmen', 'Peers')}" + peer_src + "</h3>" + doc.table(rows, ["Name", L("Land", "Country"), L("Jahr", "Year"), L("Kurs-Gewinn", "Price-earnings"), L("Kurs-Buchwert", "Price-to-book"), L("EBIT-Marge", "EBIT margin"), L("Warum", "Why")], "small")
        body += L(f"<p class='note'>Automatische Auswahl: Branchenklasse ({esc(pe['basis'])}), Größe, Marge und, wo vorhanden, Ähnlichkeit der Berichtstexte. {esc(tr(V.peer_notes(pe)))} Ein Vielfaches zählt ab vier Unternehmen und nur, wenn sie sich einig sind.</p>",
                  f"<p class='note'>Automatic choice: sector class ({esc(pe['basis'])}), size, margin and, where available, similarity of the report texts. {esc(tr(V.peer_notes(pe)))} A multiple counts from four companies on, and only if they agree.</p>")
    else:
        body += L(f"<p>Keine passenden Vergleichsunternehmen: {esc(pe.get('basis') or '')}. Lieber keine als unpassende.</p>", f"<p>No fitting peers: {esc(pe.get('basis') or '')}. Better none than unfitting ones.</p>")
    doc.section(L("Plausibilisierung", "Plausibility check"), body, _pb())


def gap_page(doc: Doc) -> None:
    m, g = doc.m, doc.m.get("gap")
    if not g or abs(g["deviation"]) < 0.2:
        return
    x = m["scenarios"]["items"]["base"]["drivers"]
    body = gap_box(doc) + L("<p>Die Tabelle stellt jeweils eine Annahme so lange um, bis der Kurs herauskommt. Alle anderen bleiben gleich.</p>", "<p>The table changes one assumption at a time until the price results. All others stay the same.</p>")
    none = L("keine Lösung", "no solution")
    rows = [[L("Kapitalisierungszins nach Steuern", "Capitalisation rate after tax"), pct(g["k"], 2), pct(g["implied_k"], 2) if g["implied_k"] is not None else none],
            [L("Wachstum nach dem Planungszeitraum", "Growth after the plan period"), pct(x["growth"]), pct(g["implied_g"]) if g["implied_g"] is not None else none],
            [L("Marge", "Margin"), pct(x["margin"]), pct(g["implied_margin"]) if g["implied_margin"] is not None else none],
            [L("Umsatzwachstum im 1. Planjahr (danach fallend)", "Revenue growth in plan year 1 (falling after)"), pct(x["g0"]), pct(g["implied_g0"]) if g["implied_g0"] is not None else none]]
    body += doc.table(rows, [L("Annahme", "Assumption"), L("im Basisfall", "in the base case"), L("nötig für den Kurs", "needed for the price")], "num")
    b = m["base"]
    eps = ((m.get("now") or {}).get("eps") or {}).get("value") or doc.v("net_income_parent", b) / m["shares"]
    facts = []
    if eps > 0:
        facts.append(L(f"Am Markt kostet die Aktie das {de(g['price'] / eps, 1)}-Fache des letzten Gewinns. Der Basiswert entspricht dem {de(g['per_share'] / eps, 1)}-Fachen.",
                       f"On the market the share costs {de(g['price'] / eps, 1)} times the latest earnings. The base value equals {de(g['per_share'] / eps, 1)} times."))
    n_rows = len(m['scenarios']['items']['base']['rows'])
    if g["deviation"] < 0 and not is_en():
        facts += [f"Die Planung lässt das Wachstum in {n_rows} Jahren auf {pct(x['growth'])} sinken. Anleger rechnen bei vielen Unternehmen mit längerem oder höherem Wachstum.",
                  "Die Rechnung zieht die Steuern des Anlegers ab und setzt eine Risikoprämie in der Mitte der Empfehlung an. Beides senkt den Wert gegenüber vielen Marktmodellen.",
                  "Die Marge ist ein Schnitt der Vergangenheit, einschließlich schwacher Jahre und einmaliger Lasten. Geplante Verbesserungen sind nicht enthalten.",
                  "Nicht betriebsnotwendiges Vermögen ist nur als überschüssige Kasse angesetzt. Beteiligungen und freie Immobilien fehlen."]
    elif g["deviation"] < 0:
        facts += [f"The plan lets growth fall to {pct(x['growth'])} within {n_rows} years. For many companies, investors expect longer or higher growth.",
                  "The calculation deducts the investor's taxes and uses a risk premium in the middle of the recommendation. Both lower the value compared with many market models.",
                  "The margin is an average of the past, including weak years and one-off charges. Planned improvements are not included.",
                  "Non-operating assets are only included as excess cash. Holdings and unused property are missing."]
    elif not is_en():
        facts += [f"Die Planung hält die Marge der letzten drei Jahre ({pct(x['margin'])}) dauerhaft. Der Markt erwartet offenbar niedrigere Ergebnisse.",
                  "Das Finanzergebnis und der Investitionsbedarf sind aus der Vergangenheit fortgeschrieben. Steigende Lasten sind nicht enthalten.",
                  "Bei Unternehmen mit großem Finanzierungsgeschäft oder zyklischem Geschäft überzeichnet ein Schnitt guter Jahre den Wert."]
    else:
        facts += [f"The plan keeps the margin of the last three years ({pct(x['margin'])}) for good. The market evidently expects lower results.",
                  "The financial result and the investment need are extended from the past. Rising charges are not included.",
                  "For companies with a large financing business or a cyclical business, an average of good years overstates the value."]
    body += f"<h3>{L('Woran es liegen kann', 'Possible reasons')}</h3><ul>" + "".join(f"<li>{f}</li>" for f in facts) + "</ul>"
    body += L("<p>Ob der Markt oder die Fortschreibung näher an der Wirklichkeit liegt, kann diese Rechnung nicht entscheiden.</p>", "<p>This calculation cannot decide whether the market or the extrapolation is closer to reality.</p>")
    doc.section(L("Warum Wert und Kurs abweichen", "Why value and price differ"), body, _pb())


def limits_page(doc: Doc) -> None:
    m = doc.m
    inline = {x for x in m["limits"] if x.startswith("beta_") or x == "base_rate_substitute"}     # explained under the capitalisation rate already
    lim = [tr(LIMITS[x]) for x in m["limits"] if x in LIMITS and x not in inline] + [L("Prüfung: ", "Check: ") + tr(x['text']) for x in m.get("checks") or []]
    if m.get("payout_range"):
        a, z = de(m['payout_range'][0], 2), de(m['payout_range'][1], 2)
        lim.append(L(f"Wirkung der Ausschüttung: Bei 0 % bis 100 % Ausschüttung liegt der Wert je Aktie zwischen {a} und {z} {esc(doc.cur)}.",
                     f"Effect of the payout: with a payout of 0% to 100%, the value per share lies between {a} and {z} {esc(doc.cur)}."))
    body = f"<h3>{L('Fehlende Angaben und ihre Wirkung', 'Missing data and their effect')}</h3><ul>" + ("".join(f"<li>{esc(x)}</li>" for x in lim) or L("<li>Keine.</li>", "<li>None.</li>")) + "</ul>"
    if not is_en():
        simple = ["Bereinigt sind nur auffällige Wertminderungen, keine anderen einmaligen oder periodenfremden Posten.", "Keine Befragung der Unternehmensleitung, keine Prüfung der Planung, kein Abgleich mit internen Unterlagen.",
                  "Ein Beta aus der Vergangenheit für die ganze Zukunft; keine Anpassung an eine künftige Finanzierung.", "Die Steuer auf Kursgewinne ist typisiert: auf direkt zugerechnete Beträge und auf das jährliche Wertwachstum nach der Planung.",
                  "Überschüsse über Dividende und Bindung hinaus gelten als sofort den Eigentümern zugerechnet.", "Kein Liquidationswert: Die Veräußerungswerte einzelner Vermögensteile sind nicht gespeichert.",
                  "Aktienoptionen, Wandelrechte und angekündigte Kapitalmaßnahmen sind nicht berücksichtigt.", "Synergien und geplante, noch nicht begonnene Maßnahmen sind nicht angesetzt, wie es der objektivierte Wert vorsieht.",
                  "Zwischen Geschäftsjahresende und Stichtag gezahlte Dividenden sind nicht gesondert abgezogen."]
    else:
        simple = ["Only conspicuous impairments are adjusted, no other one-off or prior-period items.", "No interviews with management, no check of the plan, no comparison with internal documents.",
                  "One beta from the past for the whole future; no adjustment to future financing.", "The tax on capital gains is typified: on amounts attributed directly and on the annual growth in value after the plan.",
                  "Surpluses beyond dividends and retention count as attributed to the owners at once.", "No liquidation value: the sale values of single assets are not stored.",
                  "Share options, conversion rights and announced capital measures are not considered.", "Synergies and planned measures not yet started are not included, as the objectified value requires.",
                  "Dividends paid between the end of the fiscal year and the valuation date are not deducted separately."]
    body += f"<h3>{L('Vereinfachungen', 'Simplifications')}</h3><ul>" + "".join(f"<li>{x}</li>" for x in simple) + "</ul>"
    body += L(f'<div class="box"><p>Diese Rechnung ist in Anlehnung an IDW S 1 aufgestellt und kein Gutachten eines Wirtschaftsprüfers. {NOTICE}.</p></div>',
              f'<div class="box"><p>This calculation is based on IDW S 1 and is not an expert opinion by an auditor. {NOTICE.en}.</p></div>')
    doc.section(L("Vereinfachungen und fehlende Angaben", "Simplifications and missing data"), body, _pb())


# ── appendix ──

TERMS = [(("Ertragswert", "Earnings value"), ("Heutiger Wert aller künftigen Überschüsse, die den Eigentümern zufließen.", "Today's value of all future surpluses that flow to the owners.")),
         ("EBIT", ("Ergebnis vor Zinsen und Ertragsteuern.", "Earnings before interest and income taxes.")), (("Marge", "Margin"), ("Ergebnis geteilt durch Umsatz.", "Result divided by revenue.")),
         (("Basiszins", "Base rate"), ("Rendite einer sicheren Anlage mit sehr langer Laufzeit.", "Return of a safe investment with a very long term.")),
         (("Marktrisikoprämie", "Market risk premium"), ("Mehrertrag, den Anleger für Aktien gegenüber der sicheren Anlage erwarten.", "Extra return that investors expect from shares over the safe investment.")),
         ("Beta", ("Wie stark eine Aktie mit dem Markt schwankt. 1 heißt: wie der Markt.", "How strongly a share moves with the market. 1 means: like the market.")),
         (("Kapitalisierungszins", "Capitalisation rate"), ("Zins, mit dem künftige Beträge auf heute umgerechnet werden.", "Rate used to discount future amounts to today.")),
         (("Wachstumsabschlag", "Growth deduction"), ("Dauerhaftes Wachstum nach dem Planungszeitraum.", "Lasting growth after the plan period.")),
         (("Barwert", "Present value"), ("Heutiger Gegenwert eines späteren Betrags.", "Today's equivalent of a later amount.")), (("n. v.", "n/a"), ("Nicht verfügbar.", "Not available."))]

def appendix(doc: Doc) -> None:
    m = doc.m
    if m["type"] != "short":
        pic = doc.picture()
        n = doc.page(f'{pic}<div class="veil"></div><div class="opener"><p class="kicker">{L("Anhang", "Appendix")}</p><h1>{L("Belege und Nachweise", "Evidence and credits")}</h1>'
                     f'<p class="lead">{L("Woher jede Zahl und jedes Bild stammt.", "Where every figure and every picture comes from.")}</p></div>', "bleed")
        doc.toc.append((0, L("Anhang: Belege und Nachweise", "Appendix: evidence and credits"), n))
    annex = L("Anhang", "Appendix")
    per = 16
    items = doc.src.items
    for i in range(0, max(1, len(items)), per):
        rows = []
        for j, s in enumerate(items[i:i + per], start=i + 1):
            pages = sorted(doc.src.pages.get(j) or [])
            link = f' <a href="{esc(s["url"])}">{esc(s["url"][:110])}</a>' if s["url"].startswith("http") else ""
            rows.append([str(j), esc(s["text"]) + (L(f" (Seiten {', '.join(map(str, pages))})", f" (pages {', '.join(map(str, pages))})") if pages else "") + link])
        body = doc.table(rows, [L("Nr.", "No."), L("Quelle", "Source")], "src")
        if i == 0:
            doc.section(L("Quellen", "Sources"), body, annex)
        else:
            doc.page(f'<p class="kicker">{annex}</p><h2>{L("Quellen (Fortsetzung)", "Sources (continued)")}</h2>{body}', "text", part=annex)
    if m["type"] != "short":
        doc.section(L("Begriffe", "Terms"), doc.table([[f"<b>{T(a)}</b>", T(x)] for a, x in TERMS], [L("Begriff", "Term"), L("Bedeutung", "Meaning")]), annex)
    rows = []
    for p, n in doc.used_pics:
        if p.get("kind") == "art":
            rows.append([str(n), L("Eigene, vom Programm gezeichnete Grafik. Keine fremden Rechte.", "Own graphic drawn by the program. No third-party rights.")])
        else:
            lic = esc(p["licence"]) + (f' <a href="{esc(p["licence_url"])}">{esc(p["licence_url"])}</a>' if p.get("licence_url") else "")
            rows.append([str(n), L(f'„{esc(p["title"])}“, {esc(p["author"])}, {lic}, beschnitten.', f'“{esc(p["title"])}”, {esc(p["author"])}, {lic}, cropped.') + f' Wikimedia Commons: <a href="{esc(p["page_url"])}">{esc(p["page_url"][:120])}</a>'])
    body = doc.table(rows, [L("Seite", "Page"), L("Bild, Urheber, Lizenz", "Picture, author, licence")], "src")
    body += L("<p>Bilder unter CC BY-SA bleiben auch in der beschnittenen Fassung unter derselben Lizenz. Die Lizenz gilt für das Bild, nicht für diesen Bericht.</p>"
              "<h3>Schriften</h3><p>IBM Plex Sans und IBM Plex Serif, © IBM Corp., SIL Open Font License 1.1.</p><h3>Programm</h3><p>Open Company Facts. Diagramme und Grafiken: eigene.</p>",
              "<p>Pictures under CC BY-SA keep the same licence in the cropped version too. The licence applies to the picture, not to this report.</p>"
              "<h3>Fonts</h3><p>IBM Plex Sans and IBM Plex Serif, © IBM Corp., SIL Open Font License 1.1.</p><h3>Program</h3><p>Open Company Facts. Charts and graphics: own.</p>")
    doc.section(L("Bildnachweis", "Picture credits"), body, annex)


def toc_page(doc: Doc, at: int) -> None:
    items = "".join(f'<li class="l{lv}"><a href="#p{n}">{esc(t)}</a><i></i><span>{n}</span></li>' for lv, t, n in sorted(doc.toc, key=lambda x: (x[2], x[0])) if n != at)
    doc.pages[at - 1]["body"] = f'<p class="kicker">{L("Orientierung", "Orientation")}</p><h2>{L("Inhalt", "Contents")}</h2><ul class="toc{" tight" if len(doc.toc) > 34 else ""}">{items}</ul>'


OPENERS = {1: ("Wer das Unternehmen ist, und welche Annahmen dieser Bericht prüft.", "Who the company is, and which assumptions this report tests."),
           2: ("Was Berichte und Meldungen über Geschäft, Markt, Führung und Risiken sagen.", "What reports and news say about business, market, management and risks."),
           3: ("Was die Zahlen zeigen, und ob sie die Annahmen stützen.", "What the figures show, and whether they support the assumptions."),
           4: ("Wie es weitergehen könnte, wenn die Regeln gelten. Jede Annahme liegt offen.", "How things could go on if the rules hold. Every assumption is open to view."),
           5: ("Was dafür spricht, was dagegen, und was noch fehlt.", "What speaks for it, what against, and what is still missing.")}


def chapters(doc: Doc) -> None:
    """The five chapters in the order of the content object; kicker and headline of every page name the chapter."""
    c = doc.m.get("content")
    short = doc.m["type"] == "short"

    def chapter(no: int, parts: list) -> None:
        start = len(doc.pages)
        if not short:
            doc.opener(L(f"Kapitel {no}", f"Chapter {no}"), RC.chapter_title(no), T(OPENERS[no]))
        for f in parts:
            f()
        for p in doc.pages[start:]:
            for part in ("Teil A", "Teil B", "Part A", "Part B"):
                p["body"] = p["body"].replace(f'<p class="kicker">{part}</p>', f'<p class="kicker">{L(f"Kapitel {no}", f"Chapter {no}")}</p>')

    def part(no: int, keys: set | None = None, skip: frozenset = frozenset()):
        return lambda: RP.sections(doc, c, no, keys, skip) if c else None

    if short:
        return short_chapters(doc, c, chapter)
    chapter(1, [lambda: glance(doc), lambda: narrative_pages(doc, 1), lambda: part_a(doc), part(1, {"hypotheses"})])
    chapter(2, [lambda: qualitative.analysis(doc), lambda: esg_page(doc) if not doc.m.get("qual") else None, lambda: themes_page(doc), lambda: narrative_pages(doc, 2), lambda: web_pages(doc),
                part(2, {"hypotheses_check"})])
    chapter(3, [lambda: figures_part(doc), part(3, skip=frozenset({"figures", "growth"})), lambda: narrative_pages(doc, 3)])
    chapter(4, [part(4, skip=frozenset({"value", "sensitivity", "what_if", "overlay"}) if doc.m["type"] == "full" or doc.m.get("equity_value") else frozenset()),
                lambda: part_b(doc) if doc.m["type"] == "full" else V.equity_section(doc, esc) if doc.m["type"] == "financial" else None, lambda: qualitative.effects(doc),
                lambda: narrative_pages(doc, 4)])
    chapter(5, [part(5), lambda: narrative_pages(doc, 5)])


def period_words(page: str, now: str) -> str:
    """Twelve-month periods in plain words: short where space is short (table heads, drawings), whole in sentences."""
    if is_en():
        return _period_words_en(page, now)

    def whole(x: re.Match) -> str:
        t = f"{MONTHS[int(x.group(1)) - 1]} {x.group(2)}"
        return f"letzte 4 Quartale bis {t}" if x.group(0) == now else f"12 Monate bis {t}"
    short = r"bis \1/\2"
    page = re.sub(r"<th>.*?</th>|<svg.*?</svg>", lambda x: re.sub(r"LTM (\d\d)/(\d{4})", short, x.group(0)), page, flags=re.S)
    page = re.sub(r"bis (?=LTM )", "bis zum Zeitraum ", page)
    page = re.sub(r"LTM (\d\d)/(\d{4})", whole, page)
    return page.replace("Letztes Zeitraum", "Letzter Zeitraum").replace("letztes Zeitraum", "letzter Zeitraum").replace("bis zum Zeitraum letzte 4 Quartale", "bis zu den letzten 4 Quartalen").replace("Zeitraum letzte 4 Quartale", "Zeitraum: letzte 4 Quartale")


def _period_words_en(page: str, now: str) -> str:
    def whole(x: re.Match) -> str:
        t = f"{LM['en'][int(x.group(1)) - 1]} {x.group(2)}"
        return f"last 4 quarters to {t}" if x.group(0) == now else f"12 months to {t}"
    page = re.sub(r"<th>.*?</th>|<svg.*?</svg>", lambda x: re.sub(r"(?:bis |to )?LTM (\d\d)/(\d{4})", r"to \1/\2", x.group(0)), page, flags=re.S)
    page = re.sub(r"\bto (?=LTM )", "to the period ", page)
    page = re.sub(r"LTM (\d\d)/(\d{4})", whole, page)
    return page.replace("to the period last 4 quarters", "to the last 4 quarters")


SHORT_TEXT_PAGES = 2


def short_chapters(doc: Doc, c: dict | None, chapter) -> None:
    """A profile without a value: no picture pages, the texts cut to a few pages, the closing chapters on shared pages."""
    def texts() -> None:
        start, toc = len(doc.pages), len(doc.toc)
        qualitative.analysis(doc)
        if len(doc.pages) - start > SHORT_TEXT_PAGES:
            del doc.pages[start + SHORT_TEXT_PAGES:]
            doc.toc[toc:] = [x for x in doc.toc[toc:] if x[2] <= len(doc.pages)]
            doc.pages[-1]["body"] += L('<p class="note">Weitere Auszüge stehen auf der Seite des Unternehmens.</p>', '<p class="note">More excerpts are on the company page.</p>')

    def figures() -> None:
        start = len(doc.pages)
        figures_part(doc)
        # a page that only holds a heading and one line is no page
        for i in range(len(doc.pages) - 1, start - 1, -1):
            if len(re.sub(r"<[^>]+>", "", doc.pages[i]["body"])) < 160 and "<svg" not in doc.pages[i]["body"]:
                n = i + 1
                del doc.pages[i]
                doc.toc[:] = [(lv, t, p - 1 if p > n else p) for lv, t, p in doc.toc if p != n]
    chapter(1, [lambda: glance(doc), lambda: part_a(doc)])
    chapter(2, [texts, lambda: themes_page(doc)])
    chapter(3, [figures])
    if c:
        chapter(5, [lambda: RP.together(doc, c, [(1, {"hypotheses"}), (3, {"hypotheses_check"}), (4, {"value", "no_plan"}), (5, {"for", "against", "catalysts", "risks", "gaps"})])])


def render(m: dict, pictures: list[dict]) -> tuple[str, dict]:
    """(HTML, info). info: pages, toc, pictures used."""
    doc = Doc(m, pictures)
    cover(doc)
    notice(doc)
    at = 0
    if m["type"] != "short":          # a dozen pages need no list of contents
        doc.page("", "text toc-page")
        at = len(doc.pages)
    chapters(doc)
    appendix(doc)
    if at:
        toc_page(doc, at)
    out = []
    parts = list(dict.fromkeys(p.get("part") or "" for p in doc.pages))      # a number per part: which text pages may share a page
    for i, p in enumerate(doc.pages, start=1):
        foot = "" if "bleed" in p["cls"] else f'<footer><span>{esc(doc.name)} · {day(m["date"])}</span><span>{tr(NOTICE)}</span><span>{i}</span></footer>'
        out.append(f'<section class="page {p["cls"]}" id="p{i}" data-part="{parts.index(p.get("part") or "") if p.get("part") else ""}"><div class="body">{p["body"]}</div>{foot}</section>')
    if is_en():
        out = [re.sub(r"\b[Yy]ear (?=LTM )", "period ", re.sub(r"\b([Ff])iscal year(</\w+>)?(?= ?(?:<[^>]+>)* ?LTM )", lambda x: ("P" if x.group(1) == "F" else "p") + "eriod" + (x.group(2) or ""), re.sub(r"\bto to\b", "to", x))) for x in out]
    else:
        out = [re.sub(r"\bJahr (?=LTM )", "Zeitraum ", re.sub(r"Geschäftsjahr(</\w+>)?(?= ?(?:<[^>]+>)* ?LTM )", r"Zeitraum\1", re.sub(r"\bbis bis\b", "bis", x))) for x in out]
    out = [period_words(x, str(m["base"]) if m.get("base") else "") for x in out]
    css = (CSS + qualitative.CSS + RP.CSS).replace("FONTS/", FONTS.resolve().as_uri() + "/")
    html = f'<!doctype html><html lang="{L("de", "en")}"><head><meta charset="utf-8"><title>{esc(doc.name)}: {L("Investmentbericht", "investment report")}</title><style>{css}</style></head><body>{"".join(out)}</body></html>'
    return html, {"pages": len(doc.pages), "toc": [[lv, t, n] for lv, t, n in doc.toc], "pictures": [{**{k: p.get(k) for k in ("title", "author", "licence", "page_url")}, "page": n} for p, n in doc.used_pics if p.get("kind") != "art"], "art": sum(1 for p, _ in doc.used_pics if p.get("kind") == "art")}
