"""Report pages of the qualitative analysis. Receives the report document; only text and tables, no new design."""
from __future__ import annotations

import math
import re
from html import escape as esc

from app.qualitative import build as B
from app.qualitative import events as E
from app.qualitative import overlay as O
from app.qualitative import rules as G
from app.qualitative.ai import LEVEL_EN
from app.qualitative.topics import CHAPTERS_EN, LABELS_EN
from app.report_pdf.charts import de
from app.report_pdf.lang import MONTHS, L, T, cite, cut, is_en, na

INTRO = {"business": ("Was das Unternehmen macht, in seinen eigenen Worten.", "What the company does, in its own words."), "earning": ("Woher das Geld kommt und was es kostet.", "Where the money comes from and what it costs."), "strategy": ("Was das Unternehmen vorhat. Ob es gelingt, ist offen.", "What the company plans. Whether it succeeds is open."),
         "market": ("Wer mitbietet, was neue Anbieter abhält, und wie stark Lieferanten und Kunden sind.", "Who else competes, what keeps new suppliers out, and how strong suppliers and customers are."), "swot": ("Stärken nennt das Unternehmen gern selbst. Schwächen stehen im Bericht, Warnzeichen kommen aus festen Regeln.", "Companies like to name their strengths themselves. Weaknesses are in the report, warning signs come from fixed rules."),
         "management": ("Wer führt und wer aufsieht.", "Who leads and who supervises."), "ownership": ("Wem das Unternehmen gehört und nach welchen Regeln es geführt wird.", "Who owns the company and by which rules it is run."), "risks": ("Was das Unternehmen selbst als Chance und Risiko nennt.", "What the company itself names as opportunity and risk."),
         "regulation": ("Gesetze und Behörden, die der Bericht nennt.", "Laws and authorities the report names."), "esg": ("Gemeldete Werte und Ziele. Niemand hat sie hier geprüft.", "Reported values and targets. No one has checked them here."), "outlook": ("Was das Unternehmen erwartet, und ob frühere Ziele eingetroffen sind.", "What the company expects, and whether earlier targets were met."),
         "catalysts": ("Was als Nächstes ansteht, und was dafür stimmen muss.", "What comes next, and what has to be true for it."), "questions": ("Was dieser Bericht nicht beantworten kann.", "What this report cannot answer.")}
NO_TEXT, NO_TEXT_EN = "kein Berichtstext", "No report text"
LINES = 56.0
WIDTH = 98
CSS = """.qa h3{margin:4mm 0 1.2mm}.qa .q{margin:0 0 2mm;padding-left:3.5mm;border-left:1.2pt solid #c9d6da;font-size:9.4pt;line-height:1.45}.qa .q.f{border-color:#1b5e6b}.qa .q.a{border-color:#c0612f}
.qa .tag{font-size:7pt;color:#5f6f7a;white-space:nowrap}.qa .gap{font-size:8.6pt;color:#5f6f7a;margin:2mm 0 0}.qa .small td{vertical-align:top}
.qa ul.cols{columns:2;column-gap:8mm;margin:0 0 2mm}.qa ul.cols li{break-inside:avoid}.toc.tight{font-size:8.2pt;columns:2;column-gap:9mm}.toc.tight li{break-inside:avoid}.toc.tight li{padding:.62mm 0}.toc.tight .l0{margin-top:1.6mm}"""


def lines(text: str, size: float = 1.0) -> float:
    return math.ceil(len(text) / (WIDTH / size)) * size


def _en(table: dict, key, stored: str) -> str:
    """The stored (German) text; in the English report the English one of the same key, else still the stored text."""
    return table.get(key, stored) if is_en() and key is not None else stored


def _source_title(title: str | None) -> str:
    return B.SOURCE_EN.get(title, E.source_en(title)) if is_en() and title else title


def _short(text: str, n: int = 110) -> str:
    """A rule's title for the list of sources: without the stage in brackets, cut at a word with an ellipsis."""
    t = re.sub(r"\s*\([^()]*\)?$", "", text).strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(",;:") + " …"


def _publisher(title: str | None) -> str | None:
    """A regulation source is stored by its key (fisma, esma): the reader gets the authority."""
    from app.regulation.sources import BY_KEY
    return BY_KEY[title].authority if title in BY_KEY else title


def _when(d: str | None) -> str:
    if not d:
        return ""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
        from app.report_pdf.html import day
        return ", " + day(d)
    return f", {d}"


def ref(doc, e: dict) -> str:
    s = e["source"]
    if s["type"] == "filing" and s.get("filing_id"):
        doc.src.filings.setdefault(s["filing_id"], {"title": _source_title(s.get("title")) or L("Bericht", "Report"), "released": s.get("date"), "url": s.get("url") or ""})
        return doc.src.filing(s["filing_id"], s.get("page"))
    title = _publisher(s.get("title")) if e["kind"] == "rule" else s.get("title")
    return doc.src.other(s.get("url") or s.get("title") or "ocf", (f"{cite(_short(e['text']))}, " if e["kind"] == "rule" else "") + (_source_title(title) or "Open Company Facts") + _when(s.get("date")), s.get("url") or "")


def item(doc, e: dict) -> tuple[str, float]:
    tags = []
    if e["kind"] == "quote":
        if e.get("lang") == "en":
            tags.append(L("Zitat, Englisch", "quote, English"))
        elif e.get("lang") == "de" and is_en():
            tags.append("quote, German")
        else:
            tags.append(L("Zitat", "quote"))
        if e.get("claim"):
            tags.append(L("Aussage des Unternehmens", "statement of the company"))
    if e["kind"] == "event":
        tags += [_en(E.NAMES_EN, next((k for k, n in E.NAMES.items() if n == e.get("event_type")), None), e.get("event_type") or ""),
                 L(f"Zuordnung {e.get('match')}", f"match {E.MATCH_EN.get(e.get('match'), e.get('match'))}")]
    if e.get("derived"):
        tags.append(L("daraus abgeleitet", "derived from it"))
    text = B.unbullet(f"„{e['text']}“" if e["kind"] == "quote" else cite(e["text"]) if e["kind"] in ("event", "rule") else e["text"])     # stored documents from before the cleaning too
    lang = f' lang="{e["lang"]}"' if e.get("lang") in ("de", "en") else ""
    body = f'<p class="q{" f" if e["kind"] == "fact" else ""}"><span{lang}>{esc(text)}</span>{ref(doc, e)} <span class="tag">{esc(" · ".join(x for x in tags if x))}</span></p>'
    return body, lines(text + " " * 12 + " · ".join(tags), 0.93) + 0.75


class Flow:
    """Fills fixed pages; a block is never cut off, a heading never stays alone at the foot."""

    def __init__(self, doc, part: str | None = None):
        self.part, self.pending = part or L("Kapitel 2", "Chapter 2"), ""
        self.doc, self.html, self.used, self.first, self.title, self.more, self.next_title, self.section = doc, "", 0.0, True, "", [], "", ""

    def start(self, title: str) -> None:
        """The heading waits for its first block, so it never stays alone at the foot of a page."""
        self.pending = self.section = title

    def open(self, cost: float) -> None:
        t, self.pending = self.pending, ""
        if self.html and self.used + 6.0 + cost <= LINES:       # a short chapter shares the page
            self.html += f'<h2 style="margin-top:9mm">{esc(t)}</h2>'
            self.used += 6.0
            self.more.append(t)
            self.next_title = t
            return
        self.end()
        self.title, self.first, self.html, self.used, self.more, self.next_title = t, True, "", 4.5, [], t

    def end(self) -> None:
        if not self.html:
            return
        body = f'<div class="qa">{self.html}</div>'
        if self.first:
            n = self.doc.section(self.title, body, self.part)
        else:
            n = self.doc.page(f'<p class="kicker">{esc(self.part)}</p><h2>{esc(self.title)} {L("(Fortsetzung)", "(continued)")}</h2>{body}', "text", part=self.part)
        self.doc.toc += [(1, t, n) for t in self.more]
        self.html, self.used, self.first, self.more, self.title = "", 4.5, False, [], self.next_title

    def put(self, html: str, cost: float, keep: float = 0.0) -> None:
        if self.pending:
            # an introduction line is not enough: keep room for what follows it
            self.open(max(cost + keep, 9.0))
        elif self.html and self.used + cost + keep > LINES:
            self.end()
        self.html += html
        self.used += cost


def _title(c: dict) -> str:
    return _en(CHAPTERS_EN, c["key"], c["title"])


def _label(b: dict) -> str:
    return _en({**LABELS_EN, **E.NAMES_EN, **B.EXTRA_EN}, b.get("key"), b["label"])


def _text(key: str | None, text: str, q: dict | None = None) -> str:
    """A gap, check or question of the stored document; English in the English report."""
    if not is_en():
        return text
    names = {r["name"]: G.NAME_EN.get(r.get("key"), r["name"]) for r in (q or {}).get("rules_matched") or []}
    return B.text_en(key or "", text, names, lambda x: _d("-".join(reversed(x.split(".")))))


def chapters(doc, q: dict) -> None:
    ev = {e["id"]: e for e in q["evidence"]}
    ai = (q.get("ai") or {}).get("chapters") or {}
    f = Flow(doc)
    top = (q.get("ai") or {}).get("summary")
    if top:
        f.start(L("Das Wichtigste in Kürze", "The essentials in brief"))
        prose(doc, f, {"sentences": top["sentences"], "theses": []}, ev)
        for g in (q.get("ai") or {}).get("gaps") or []:
            f.put(f'<p class="gap">{esc(g)}</p>', 1.6)
    said: set[str] = set()
    for c in q["chapters"]:
        if c["key"] in ("events",) or c["key"] != "questions" and not c["blocks"]:
            continue
        f.start(_title(c))
        f.put(f'<p class="lead">{esc(T(INTRO.get(c["key"], "")))}</p>', 2.6)
        if c["key"] in ai and ai[c["key"]]["sentences"]:
            prose(doc, f, ai[c["key"]], ev)
        for b in c["blocks"]:
            pieces = [item(doc, ev[i]) for i in b["items"] if i in ev]
            head = f"<h3>{esc(_label(b))}</h3>"
            if pieces:
                f.put(head + pieces[0][0], 1.9 + pieces[0][1])
                for h, n in pieces[1:]:
                    f.put(h, n)
            if b.get("texts"):
                texts = [_text(None, x, q) for x in b["texts"]]
                f.put(head + "<ul>" + "".join(f"<li>{esc(x)}</li>" for x in texts) + "</ul>", 2 + sum(lines(x) + 0.3 for x in texts))
        for g in c["gaps"]:
            g = _text(c["key"], g, q)
            if g in said:       # the second chapter with the same gap points back instead of saying it again
                g = L("Gleiche Lücke wie oben: Es fehlt der Berichtstext.", "Same gap as above: the report text is missing.") if NO_TEXT in g or NO_TEXT_EN in g else L("Gleiche Lücke wie oben.", "Same gap as above.")
            said.add(g)
            f.put(f'<p class="gap">{esc(g)}</p>', lines(g, 0.9) + 0.6)
    empty = [_title(c) for c in q["chapters"] if not c["blocks"]]
    f.start(L("Wie belastbar sind diese Belege?", "How reliable is this evidence?"))
    f.put(L('<p class="lead">Auszüge aus gespeicherten Berichten, nach festen Regeln ausgewählt. Ein Programm hat sie ausgesucht, kein Mensch hat sie bewertet.</p>',
            '<p class="lead">Excerpts from stored reports, selected by fixed rules. A program chose them; no person has assessed them.</p>'), 2.8)
    checks = [_text(x.get("key"), x["text"], q) for x in q["checks"]]
    f.put("<ul>" + "".join(f"<li>{esc(x)}</li>" for x in checks) + "</ul>", 1 + sum(lines(x) + 0.4 for x in checks))
    if q["documents"]:
        rows = [[esc(d["title"][:70]), str(d["fiscal_year"] or na()), esc(_dd(d["released"]) if is_en() and d["released"] else d["released"] or na())] for d in q["documents"]]
        f.put(L("<h3>Gelesene Berichte</h3>", "<h3>Reports read</h3>") + doc.table(rows, [L("Bericht", "Report"), L("Geschäftsjahr", "Fiscal year"), L("veröffentlicht", "published")], "small"), 4 + 1.5 * len(rows))
    if empty:
        items = "".join(f"<li>{esc(x)}</li>" for x in empty)        # a list reads better than a sentence of a dozen names
        f.put(L(f'<h3>Ohne Befund</h3><p>Zu diesen Kapiteln gibt es keine Belege:</p><ul class="cols">{items}</ul>', f'<h3>No findings</h3><p>There is no evidence for these chapters:</p><ul class="cols">{items}</ul>'), 4 + 0.75 * ((len(empty) + 1) // 2))
    f.put(L("<p>Manche Auszüge passen trotz der Regeln nicht genau zum Thema. Wichtige Stellen im Original nachlesen.</p>",
            "<p>Despite the rules, some excerpts do not fit the topic exactly. Read important passages in the original.</p>"), 2)
    f.end()


def prose(doc, f: Flow, a: dict, ev: dict) -> None:
    out, n = [], 0.0
    for s in a["sentences"]:
        mark = "".join(ref(doc, ev[i]) for i in s["ids"] if i in ev)
        mark += (L(" Dagegen spricht", " Against it") + "".join(ref(doc, ev[i]) for i in s["against"] if i in ev)) if s.get("against") else ""
        out.append(esc(s["text"]) + mark + (L(' <span class="tag">laut Unternehmen</span>', ' <span class="tag">according to the company</span>') if s["claim"] else ""))
        n += (len(s["text"]) + 24) / WIDTH
    f.put(f'<p class="q a">{" ".join(out)}</p>' + L('<p class="note">KI-Text. Jeder Satz ist an Belege gebunden und automatisch geprüft.</p>', '<p class="note">AI text. Every sentence is bound to evidence and checked automatically.</p>'), math.ceil(n) + 2)
    for t in a["theses"]:
        pro, con = ("".join(ref(doc, ev[i]) for i in t[k] if i in ev) for k in ("for", "against"))
        f.put(L(f'<p class="q a"><b>These:</b> {esc(t["text"])} Dafür{pro} Dagegen{con} <span class="tag">Sicherheit: {t["confidence"]}</span></p>',
                f'<p class="q a"><b>Thesis:</b> {esc(t["text"])} For{pro} Against{con} <span class="tag">confidence: {esc(LEVEL_EN.get(t["confidence"], t["confidence"]))}</span></p>'), lines(t["text"]) + 1.6)


def _dd(s: str | None) -> str:
    """2026-12-04 -> 4 December 2026 (English only, as the rest of the report)."""
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)", s or "")
    return f"{int(m.group(3))} {MONTHS['en'][int(m.group(2)) - 1]} {m.group(1)}" if m else na()


def _d(s: str | None) -> str:
    if is_en():
        return _dd(s)
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)", s or "")
    return f"{m.group(3)}.{m.group(2)}.{m.group(1)}" if m else "n. v."


def news(doc, q: dict) -> None:
    ev = {e["id"]: e for e in q["evidence"]}
    f = Flow(doc)
    f.start(L("Was ist neu", "What is new"))
    f.put(L(f'<p class="lead">Meldungen der letzten 180 Tage, nach Gewicht ausgewählt. Datenstand: {_d(q["as_of"])}.</p>', f'<p class="lead">News of the last 180 days, selected by weight. Data as of: {_d(q["as_of"])}.</p>'), 2)
    if not q["events"]:
        f.put(L('<div class="box"><p><b>Nichts gefunden.</b> Für die letzten 180 Tage ist keine Meldung gespeichert, die sich einem Thema zuordnen lässt. Das heißt nicht, dass nichts geschehen ist.</p></div>',
                '<div class="box"><p><b>Nothing found.</b> For the last 180 days no news is stored that can be assigned to a topic. That does not mean nothing happened.</p></div>'), 5)
    for e in q["events"]:
        x = ev[e["evidence"]]
        k = len(e.get("also") or [])
        also = L(f" Dazu {k} weitere Quelle{'n' if k > 1 else ''}.", f" Plus {k} more source{'s' if k > 1 else ''}.") if e.get("also") else ""
        t = cite(E.title_en(e) if is_en() else f"{e['title']}")
        tag = L(f"Zuordnung {e['match']}: {e['match_why']}", f"match {E.MATCH_EN.get(e['match'], e['match'])}: {E.why_en(e['match_why'])}")
        f.put(f'<p class="q"><b>{_d(e["date"])} · {esc(_en(E.NAMES_EN, e.get("type"), e["type_name"]))}.</b> {esc(t)}{ref(doc, x)}{also} <span class="tag">{esc(tag)}</span></p>', lines(t + " " * 90, 0.93) + 0.9)
    old = q.get("newest_news")
    f.put(L(f'<p class="gap">Nachrichten zum Unternehmen im letzten Jahr: {q["news_seen"]}, letzte vom {_d(old)}. Davon ohne klares Thema: {q["news_unclassified"]}. {"Keine Nachrichtenquelle liefert zu diesem Unternehmen." if not q["news_seen"] else ""}</p>',
            f'<p class="gap">News about the company in the last year: {q["news_seen"]}, latest from {_d(old)}. Of these without a clear topic: {q["news_unclassified"]}. {"No news source covers this company." if not q["news_seen"] else ""}</p>'), 2.5)
    f.end()
    f.start(L("Regeln, die zählen", "Rules that matter"))
    st = q["regulation_stock"]
    f.put(L('<p class="lead">Regeln stehen hier nur, wenn der Bericht des Unternehmens dasselbe Thema nennt.</p>', '<p class="lead">Rules appear here only when the company\'s report names the same topic.</p>'), 2)
    if not q["rules_matched"]:
        f.put(L('<div class="box"><p><b>Kein Treffer.</b> Keine der gespeicherten Veröffentlichungen passt belegbar zu diesem Unternehmen.</p></div>',
                '<div class="box"><p><b>No match.</b> None of the stored publications demonstrably fits this company.</p></div>'), 5)
    for r in q["rules_matched"]:
        own = ev[r["own_id"]]
        if is_en():
            name, why = G.NAME_EN.get(r.get("key"), r["name"]), G.WHY_EN.get(r.get("key"), r["why"])
            touches = [G.TOUCH_EN.get(k, t) for k, t in zip(r.get("drivers") or [None] * len(r["touches"]), r["touches"], strict=False)]
            f.put(f"<h3>{esc(name)}</h3><p>{esc(why[:1].upper() + why[1:])}. May affect: {esc(', '.join(touches))}.</p>", 3.4, 6)
        else:
            f.put(f"<h3>{esc(r['name'])}</h3><p>{esc(r['why'][:1].upper() + r['why'][1:])}. Kann berühren: {esc(', '.join(r['touches']))}.</p>", 3.4, 6)
        for it in r["items"]:
            x = ev[it["evidence"]]
            f.put(f'<p class="q f"><b>{_d(it["date"])} · {esc(_en(G.STAGE_EN, it["stage"], it["stage"]))}.</b> {esc(cite(it["title"]))}{ref(doc, x)}' + (L(f" Wirksam: {esc(it['effective'])}.", f" Effective: {esc(it['effective'])}.") if it["effective"] else "") + "</p>", lines(it["title"] + " " * 40, 0.93) + 0.9)
        quote = own["text"][:300] + (" […]" if len(own["text"]) > 300 else "")
        f.put(f'<p class="q"><span class="tag">{L("Warum es passt, Satz aus dem Bericht:", "Why it fits, sentence from the report:")}</span> „{esc(quote)}“{ref(doc, own)}</p>', lines(quote + " " * 30, 0.93) + 0.9)
    f.put(L(f'<p class="gap">Gespeichert sind {st["n"]} Veröffentlichungen von {_d(st["from"])} bis {_d(st["to"])}, vor allem zu Finanzaufsicht, Rechnungslegung und Steuern. Fachrecht einzelner Branchen (zum Beispiel Arzneimittel, Energie, Telekom) fehlt weitgehend.</p>',
            f'<p class="gap">{st["n"]} publications from {_d(st["from"])} to {_d(st["to"])} are stored, mainly on financial supervision, accounting and taxes. Sector law of single industries (for example pharmaceuticals, energy, telecoms) is largely missing.</p>'), 3)
    f.end()


def value(doc, q: dict, what_if: list[dict] | None, overlay: list[dict] | None) -> None:
    ev = {e["id"]: e for e in q["evidence"]}
    link = {e["id"]: e["evidence"] for e in q["events"]}
    link.update({f"R{i}": r["items"][0]["evidence"] for i, r in enumerate(q["rules_matched"], 1)})
    titles = {e["id"]: E.title_en(e) for e in q["events"]} | {f"R{i}": G.NAME_EN.get(r.get("key"), r["name"]) for i, r in enumerate(q["rules_matched"], 1)} if is_en() else {}
    f = Flow(doc, L("Kapitel 4", "Chapter 4"))
    f.start(L("Was es für den Wert bedeuten kann", "What it may mean for the value"))
    f.put(L('<div class="box"><p><b>Kein Teil der Bewertung.</b> Diese Seite ändert den Wert in Kapitel 4 nicht. Sie zeigt nur, welche Annahme ein Ereignis berühren kann. Ereignisse nach dem Bewertungsstichtag sind nicht enthalten.</p></div>',
            '<div class="box"><p><b>Not part of the valuation.</b> This page does not change the value in chapter 4. It only shows which assumption an event may touch. Events after the valuation date are not included.</p></div>'), 5.2)
    if q["effects"]:
        if is_en():
            rows = [[f"{esc(cite(cut(titles.get(x['ref'], x['what']), 100)))}{ref(doc, ev[link[x['ref']]]) if x['ref'] in link else ''}", esc(O.DRIVERS_EN.get(x.get("driver"), x["driver_name"])), esc(O.DIRECTION_EN.get(x["direction"], x["direction"])),
                     esc(O.horizon_en(x["horizon"])), esc(O.size_en(x["size"])), esc(O.CONFIDENCE_EN.get(x["confidence"], x["confidence"]))] for x in q["effects"][:14]]
        else:
            rows = [[f"{esc(cite(cut(x['what'], 100)))}{ref(doc, ev[link[x['ref']]]) if x['ref'] in link else ''}", esc(x["driver_name"]), esc(x["direction"]), esc(x["horizon"]), esc(O.size_de(x["size"])), esc(x["confidence"])] for x in q["effects"][:14]]
        cost = [max(lines(x["what"][:100], 1) * 2.3, 2.2) for x in q["effects"][:14]]
        n = 0
        for i in range(0, len(rows), 8):
            f.put(doc.table(rows[i:i + 8], [L("Ereignis oder Regel", "Event or rule"), L("berührt", "touches"), L("Richtung", "direction"), L("wann", "when"), L("Höhe", "size"), L("Sicherheit", "confidence")], "small"), 2 + sum(cost[i:i + 8]))
            n += 1
    else:
        f.put(L("<p>Kein Ereignis und keine Regel ließ sich einer Annahme zuordnen.</p>", "<p>No event and no rule could be assigned to an assumption.</p>"), 2)
    if what_if:
        cur = esc(doc.cur)
        rows = [[esc(_en(O.SHOCKS_EN, w.get("driver"), w["shock"])), de(w["minus"], 2), de(w["before"], 2), de(w["plus"], 2)] for w in what_if]
        f.put(L(f"<h3>Was wäre, wenn: Wert je Aktie in {cur}</h3>", f"<h3>What if: value per share in {cur}</h3>") + doc.table(rows, [L("Eine Annahme ändert sich", "One assumption changes"), L("niedriger", "lower"), L("Basis", "base"), L("höher", "higher")], "num small"), 4 + 1.6 * len(rows))
        f.put(L('<p class="note">Die Schritte sind für alle Unternehmen gleich. Sie sind ein Maßstab, keine Schätzung der Wirkung eines Ereignisses.</p>',
                '<p class="note">The steps are the same for all companies. They are a yardstick, not an estimate of the effect of an event.</p>'), 1.6)
    else:
        f.put(L("<p>Ein Was-wäre-wenn fehlt, weil es für dieses Unternehmen keinen Basiswert gibt.</p>", "<p>A what-if is missing because there is no base value for this company.</p>"), 2)
    if overlay is not None:
        head = L("<h3>Vom Nutzer eingeschaltet: Ereignisse als Szenario</h3>", "<h3>Switched on by the user: events as a scenario</h3>")
        if overlay:
            rows = [[esc(_en(O.DRIVERS_EN, o.get("driver"), o["driver_name"])), esc(_en(O.DIRECTION_EN, o["direction"], o["direction"])), esc(", ".join(o["refs"])), de(o["before"], 2), de(o["after"], 2)] for o in overlay]
            f.put(head + doc.table(rows, [L("Annahme", "Assumption"), L("Richtung", "direction"), L("wegen", "because of"), L("vorher", "before"), L("nachher", "after")], "num small")
                  + L('<p class="note">Ein Standardschritt in die Richtung, die die Quelle nennt. Kein Betrag ist geschätzt. Jede Zeile gilt für sich.</p>',
                      '<p class="note">One standard step in the direction the source names. No amount is estimated. Each row stands on its own.</p>'), 6 + 1.6 * len(rows))
        else:
            f.put(head + L("<p>Keine Quelle nennt eine eindeutige Richtung. Es ändert sich nichts.</p>", "<p>No source names a clear direction. Nothing changes.</p>"), 4)
    f.end()


def analysis(doc) -> None:
    q = doc.m.get("qual")
    if q:
        news(doc, q)
        chapters(doc, q)


def effects(doc) -> None:
    q = doc.m.get("qual")
    if q:
        value(doc, q, doc.m.get("what_if"), doc.m.get("overlay"))


def render(doc) -> None:
    analysis(doc)
    effects(doc)
