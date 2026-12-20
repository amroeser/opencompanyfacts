"""The industry trend report: a PDF like the fund report, from the trend radar (app.trends) of one scope (all companies, an
OICS sector or group) and fiscal year.

Chapters: summary, segments, the rising business topics (one page each: share of the same companies now and in the base
year, who started and stopped, how sure, a chart by year, quotes with page links, where it rises most, who names it for
the first time, which large companies do not), reporting and regulation topics, fading topics, the same topics in other
industries, early signals, method and limits, sources. Every sentence follows from the counts by fixed frames; no language
model writes here. Names and one-line summaries may come from trend_names (written once per topic by the instance's AI
model) and are marked so.

    gather(conn, scope, year) -> m           the numbers (database)
    render(m) -> (html, info)                pure on m, in the language set by app.report_pdf.lang.language
    make(conn, printer, scope, options, out_dir) -> {file, pages, ...}     (app.report_pdf.worker for a job with trend_scope)
"""
from __future__ import annotations

import hashlib
import re
import time
from datetime import date
from html import escape as esc
from pathlib import Path
from urllib.parse import quote

from app.report_pdf import charts as C
from app.report_pdf.art import art
from app.report_pdf.lang import L, cut, is_en, na, num

NOTICE = ("Nur für Forschung und private Nutzung, keine Anlageberatung", "For research and private use only, not investment advice")
DETAIL = {"business": 10, "reporting": 5}       # topics with a page of their own, per lens; the rest stand in the overview table
TABLE = 30                                       # rows of an overview table
QUOTES = 3
NAMES = 8                                        # company names listed in one sentence
LARGEST = 10                                     # "of the ten largest companies by market value"
MIN_QUOTE = 70                                   # characters: a shorter snippet is a heading or a table cell, not a sentence
SOURCES_PER_PAGE = 22
PHASE = {"trigger": ("Auslöser", "trigger"), "peak": ("Gipfel der Erwartungen", "peak of expectations"),
         "trough": ("Tal der Enttäuschung", "trough of disillusionment"), "slope": ("Pfad der Erleuchtung", "slope of enlightenment"),
         "plateau": ("Plateau der Produktivität", "plateau of productivity")}


# ───────────────────────── words and numbers (pure) ─────────────────────────

def pc(x: float | None, digits: int = 0) -> str:
    """A fraction as per cent: 0.334 -> '33 %' / '33%'."""
    return na() if x is None else num(x * 100, digits) + ("%" if is_en() else "\u00a0%")


def signed(x: float, digits: int = 0) -> str:
    s = num(x, digits)
    return ("+" + s) if round(x, digits) > 0 else s


def short_pts(x: float | None) -> str:
    """A change in percentage points for a table cell: '+6,0' (the unit stands in the note). Pure."""
    if x is None:
        return na()
    v = x * 100
    return signed(v, 1 if abs(v) < 9.5 else 0)


def pts(x: float | None) -> str:
    """Change of a share (fraction) in percentage points: '+6 Prozentpunkte' / '+6 pts'."""
    if x is None:
        return na()
    v = x * 100
    s = signed(v, 1 if abs(v) < 9.5 else 0)
    return L(f"{s}\u00a0Prozentpunkte", f"{s}\u00a0pts")


def companies(n: int) -> str:
    return L(f"{num(n, 0)} Unternehmen", f"{num(n, 0)} {'company' if n == 1 else 'companies'}")


def listing(items: list[str]) -> str:
    """'A', 'A und B', 'A, B und C' / 'A, B and C'. Pure."""
    items = [x for x in items if x]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + L(" und ", " and ") + items[-1]


def capital(s: str) -> str:
    """First letter upper case (a heading made from a key phrase such as 'control system'). Pure."""
    return s[:1].upper() + s[1:] if s and s[:1].islower() else s


def name(t: dict) -> str:
    """The topic's name: the model's English name in both languages (its German names are not reliable enough), else the
    label from the key phrases. A segment (members) has its own German name."""
    if "members" in t:
        return L(t.get("name_de") or t.get("name_en") or t["label"], t.get("name_en") or t["label"])
    return t.get("name_en") or t["label"]


def summary_of(t: dict) -> str | None:
    return L(t.get("summary_de"), t.get("summary_en")) or None


def share_now(t: dict) -> float | None:
    """Share among the panel now (the same companies as the change); without panel counts, among all reports. Pure."""
    if t.get("panel") and t.get("panel_now") is not None:
        return t["panel_now"] / t["panel"]
    return t["companies"] / t["base"] if t.get("base") else None


def share_before(t: dict) -> float | None:
    if t.get("panel") and t.get("panel_before") is not None:
        return t["panel_before"] / t["panel"]
    return None


def excess(t: dict) -> float:
    """Net change of the panel beyond the companies' general take-up of topics, in companies. Pure."""
    return (t.get("gained") or 0) - (t.get("lost") or 0) - (t.get("expected") or 0)


def net(t: dict) -> float:
    """Net change of the panel as a share of it: (started - stopped) / panel. Pure."""
    return ((t.get("gained") or 0) - (t.get("lost") or 0)) / t["panel"] if t.get("panel") else 0.0


def classify(rows: list[dict], alpha: float, min_net: int) -> tuple[list[dict], list[dict]]:
    """(rising, fading): significant topics (q below alpha, at least min_net companies beyond the expectation), the
    largest net change of the same companies first (a reader's "strongest rise"), then the larger excess. Pure."""
    rising, fading = [], []
    for t in rows:
        if t.get("q_value") is None or t["q_value"] >= alpha or not t.get("panel"):
            continue
        e = excess(t)
        if e >= min_net:
            rising.append(t)
        elif e <= -min_net:
            fading.append(t)
    rising.sort(key=lambda t: (-net(t), -excess(t) / t["panel"], t["q_value"], t["label"]))
    fading.sort(key=lambda t: (net(t), excess(t) / t["panel"], t["q_value"], t["label"]))
    return rising, fading


def watch_list(rows: list[dict], rising: list[dict], min_net: int, n: int = 12) -> list[dict]:
    """Topics with the largest net increase of the same companies (at least min_net) that did not reach significance:
    candidates to watch, never called a trend; a false discovery rate of WATCH_Q or more is noise, not a candidate. Pure."""
    from app.trends import WATCH_Q
    up = {t["id"] for t in rising}
    w = [t for t in rows if t["id"] not in up and t.get("panel") and (t.get("gained") or 0) - (t.get("lost") or 0) >= min_net
         and (t.get("q_value") if t.get("q_value") is not None else 1) < WATCH_Q]
    w.sort(key=lambda t: (-net(t), t.get("q_value") if t.get("q_value") is not None else 1, t["label"]))
    return w[:n]


def by_lens(rising: list[dict], lens: str) -> list[dict]:
    return [t for t in rising if (t.get("lens") or "business") == lens]


def certainty(q: float | None, up: bool = True, held: bool = False) -> str:
    """The false discovery rate in words. held: the change beyond the expectation goes the other way than the plain count
    (it rose against an expected fall, or fell short of an expected rise), so that is what is said. Pure."""
    if q is None:
        return ""
    if held:
        what = L("Dass es sich gegen den erwarteten Rückgang hält,", "That it holds up against the expected fall") if up else \
            L("Dass es hinter der erwarteten Zunahme zurückbleibt,", "That it falls short of the expected rise")
        if q < 0.001:
            return L(f"{what} ist durch Zufall kaum zu erklären (Falscherkennungsrate unter 0,1 %).", f"{what} can hardly be explained by chance (false discovery rate below 0.1%).")
        if q < 0.01:
            return L(f"{what} ist sehr wahrscheinlich kein Zufall (Falscherkennungsrate {pc(q, 1)}).", f"{what} is very likely not chance (false discovery rate {pc(q, 1)}).")
        return L(f"{what} ist statistisch gesichert, aber nicht mit großem Abstand (Falscherkennungsrate {pc(q, 1)}).",
                 f"{what} is statistically significant, though not by a wide margin (false discovery rate {pc(q, 1)}).")
    move = L("Anstieg", "rise") if up else L("Rückgang", "fall")
    if q < 0.001:
        return L(f"Ein so deutlicher {move} ist durch Zufall kaum zu erklären (Falscherkennungsrate unter 0,1 %).",
                 f"A {move} this clear can hardly be explained by chance (false discovery rate below 0.1%).")
    if q < 0.01:
        return L(f"Dass der {move} zufällig ist, ist sehr unwahrscheinlich (Falscherkennungsrate {pc(q, 1)}).",
                 f"That the {move} is chance is very unlikely (false discovery rate {pc(q, 1)}).")
    return L(f"Der {move} ist statistisch gesichert, aber nicht mit großem Abstand (Falscherkennungsrate {pc(q, 1)}).",
             f"The {move} is statistically significant, though not by a wide margin (false discovery rate {pc(q, 1)}).")


def change_sentences(t: dict, year: int) -> list[str]:
    """Share of the same companies now and in the base year, who started and stopped, against the expectation. Pure."""
    out = []
    panel, g, lo = t.get("panel") or 0, t.get("gained") or 0, t.get("lost") or 0
    b = share_before(t)
    by = t.get("base_year") or year - 1
    if t.get("panel_now") is not None and b is not None:
        out.append(L(f"Von den {num(panel, 0)} Unternehmen mit einem Geschäftsbericht für {by} und {year} nennen {num(t['panel_now'], 0)} ({pc(share_now(t))}) das Thema im Bericht {year}, "
                     f"im Bericht {by} waren es {num(t['panel_before'], 0)} ({pc(b)}).",
                     f"Of the {num(panel, 0)} companies with an annual report for both {by} and {year}, {num(t['panel_now'], 0)} ({pc(share_now(t))}) name the topic in {year}, "
                     f"against {num(t['panel_before'], 0)} ({pc(b)}) in {by}."))
    else:
        out.append(L(f"{num(t['companies'], 0)} der {num(t['base'], 0)} Geschäftsberichte {year} nennen das Thema ({pc(share_now(t))}).",
                     f"{num(t['companies'], 0)} of the {num(t['base'], 0)} annual reports {year} name the topic ({pc(share_now(t))})."))
    out.append(L(f"{companies(g)} {'hat' if g == 1 else 'haben'} es neu aufgenommen, {num(lo, 0)} {'hat' if lo == 1 else 'haben'} es nicht mehr genannt.",
                 f"{companies(g)} took it up, {num(lo, 0)} dropped it."))
    if t.get("expected") is not None:
        e, net_ = t["expected"], g - lo
        if abs(e) < 0.5:
            out.append(L(f"Nach der allgemeinen Bewegung aller Themen in diesen Berichten wäre netto keine Veränderung zu erwarten gewesen, tatsächlich waren es {signed(net_)}.",
                         f"From the general movement of all topics in these reports, no net change would have been expected; it was {signed(net_)}."))
        else:
            out.append(L(f"Nach der allgemeinen Bewegung aller Themen in diesen Berichten (Berichte wachsen und nehmen viele Themen zugleich auf) wären netto etwa {signed(e)} zu erwarten gewesen, tatsächlich waren es {signed(net_)}.",
                         f"From the general movement of all topics in these reports (reports grow and take up many topics at once), a net change of about {signed(e)} would have been expected; it was {signed(net_)}."))
    s = certainty(t.get("q_value"), excess(t) > 0, held=(excess(t) > 0) == (g - lo <= 0))
    if s:
        out.append(s)
    return out


def series_points(series: list[dict], min_panel: int) -> list[tuple[str, float]]:
    """Share by year for the chart: each year among the companies with a report in that year and the year before; a year
    without such a panel is left out. The first panel year also gives its year before. A year still being reported (panel
    under half the largest) is marked 'so far'. Pure."""
    from app.trends import LATE_PANEL
    pts_: list[tuple[str, float]] = []
    full = max((s["panel"] for s in series if s.get("panel")), default=0)
    for s in series:
        if not s.get("panel") or s["panel"] < min_panel:
            continue
        if not pts_ and s.get("panel_before") is not None:
            pts_.append((str(s["year"] - 1), s["panel_before"] / s["panel"]))
        v = s["panel_now"] / s["panel"] if s.get("panel_now") is not None else (s["companies"] / s["base"] if s.get("base") else None)
        if v is not None:
            pts_.append((str(s["year"]) + (L(" bisher", " so far") if s["panel"] < LATE_PANEL * full else ""), v))
    return pts_


def quotable(snippet: str | None) -> bool:
    """A passage that reads as a sentence: long enough, mostly letters, not a table row. Pure."""
    s = " ".join((snippet or "").split())
    if len(s) < MIN_QUOTE or s.count("|") >= 2 or len(s.split()) < 8:
        return False
    letters, digits = sum(ch.isalpha() for ch in s), sum(ch.isdigit() for ch in s)
    if re.search(r"(?<![\w.,])\d[\d.,]*\s+\d[\d.,]*(?![\w.,])", s):     # two numbers side by side: a table row
        return False
    if re.search(r"\d[.,]\d{5,}", s):            # a ratio with many places reads as a figure of a table, not as a sentence
        return False
    from app.report_pdf.lang import _DE, _EN
    words = re.findall(r"[^\W\d_][\w'’-]*", s)
    low = [w.lower() for w in words]
    german = sum(w in _DE for w in low) > sum(w in _EN for w in low)
    if sum(w[0].isupper() for w in words) > (0.6 if german else 0.4) * len(words):    # a list of headings (contents, a menu)
        return False
    return letters / len(s) >= 0.7 and digits / len(s) <= 0.06


def quote_text(snippet: str, n: int = 260) -> str:
    """The passage as a quote: Markdown out, at most n characters, '…' where it starts or ends inside a sentence. Pure."""
    from app.report_pdf.themes import plain
    s = cut(plain(snippet), n)
    if s[:1].islower() or s[:1] in ",;:)":
        s = "… " + s.lstrip(",;:) ")
    if not s.endswith(("…", ".", "!", "?", ".“", ".”", '."')):
        s = s.rstrip(",;:- ") + " …"
    return s


def choose_quotes(rows: list[dict], n: int = QUOTES, foreign=lambda s: False) -> list[dict]:
    """Up to n passages from different companies: readable ones, in the report's language first, then by closeness to the
    topic's centre (rows come nearest first). Pure apart from foreign(text)."""
    ok = [r for r in rows if quotable(r.get("snippet"))]
    ok.sort(key=lambda r: (bool(foreign(r["snippet"])), -(r.get("closeness") or 0)))
    out, seen = [], set()
    for r in ok:
        if r["company_id"] in seen:
            continue
        seen.add(r["company_id"])
        out.append(r)
        if len(out) == n:
            break
    return out


def leaders(sub: list[dict], min_panel: int, n: int = 3) -> list[dict]:
    """Sectors or groups with the largest net rise of the topic (share of their panel), at least min_panel companies. Pure."""
    rows = [s for s in sub if (s.get("panel") or 0) >= min_panel and (s.get("gained") or 0) - (s.get("lost") or 0) > 0]
    rows.sort(key=lambda s: (-net(s), s["scope"]))
    return rows[:n]


def by_size(rows: list[dict]) -> list[dict]:
    """Largest market value first; companies without one after, by name. Pure."""
    return sorted(rows, key=lambda r: (r.get("mcap") is None, -(r.get("mcap") or 0), r["name"]))


def rank_megatrends(megas: list[dict], rising_ids: dict[int, dict]) -> list[dict]:
    """Megatrends with at least one rising topic in the scope, most rising topics first (then the larger summed excess). Pure."""
    out = []
    for m in megas:
        ups = [rising_ids[i] for i in m.get("members") or [] if i in rising_ids]
        if ups:
            out.append({**m, "rising": ups, "excess": sum(excess(t) / t["panel"] for t in ups)})
    out.sort(key=lambda m: (-len(m["rising"]), -m["excess"], m["label"]))
    return out


def filing_url(base: str, p: dict, phrase: str | None) -> str:
    q = f"&hl={quote(phrase)}" if phrase else ""
    return f"{base}/filings/{p['filing_id']}?at={p['at']}{q}"


def summary_sentences(m: dict) -> list[str]:
    """The strongest findings in plain sentences, by fixed frames. Pure (in the report language)."""
    out = []
    y = m["year"]
    rb, rr, fad = by_lens(m["rising"], "business"), by_lens(m["rising"], "reporting"), m["fading"]
    if not m["rising"] and not fad:
        out = [L(f"Unter den {num(m['panel'] or 0, 0)} Unternehmen{of_scope(m)} mit einem Geschäftsbericht für {m.get('base_year') or y - 1} und {y} wird kein Thema signifikant häufiger oder seltener genannt.",
                 f"Among the {num(m['panel'] or 0, 0)} companies{of_scope(m)} with an annual report for both {m.get('base_year') or y - 1} and {y}, no topic is named significantly more or less often.")]
        w = (m.get("watch") or [])[:3]
        if w:
            out.append(L("Die größten Zunahmen ohne Signifikanz zeigen " + listing([f"„{esc(name(t))}“ ({pts(net(t))})" for t in w]) + "; sie stehen auf der nächsten Seite.",
                         "The largest increases without significance show " + listing([f"“{esc(name(t))}” ({pts(net(t))})" for t in w]) + "; they are on the next page."))
        return out
    out.append(L(f"Verglichen werden die {num(m['panel'] or 0, 0)} Unternehmen{of_scope(m)} mit einem Geschäftsbericht für {m.get('base_year') or y - 1} und {y}. "
                 f"{num(len(rb), 0)} {'Geschäftsthema wird' if len(rb) == 1 else 'Geschäftsthemen werden'} im Bericht {y} signifikant häufiger genannt, "
                 f"dazu {num(len(rr), 0)} {'Thema' if len(rr) == 1 else 'Themen'} der Berichterstattung und Regulierung; "
                 + (f"{num(len(fad), 0)} {'wird' if len(fad) == 1 else 'werden'} seltener genannt." if fad else "keines wird seltener genannt."),
                 f"The comparison covers the {num(m['panel'] or 0, 0)} companies{of_scope(m)} with an annual report for both {m.get('base_year') or y - 1} and {y}. "
                 f"{num(len(rb), 0)} business {'topic is' if len(rb) == 1 else 'topics are'} named significantly more often in {y}, "
                 f"plus {num(len(rr), 0)} reporting and regulation {'topic' if len(rr) == 1 else 'topics'}; "
                 + (f"{num(len(fad), 0)} {'is' if len(fad) == 1 else 'are'} named less often." if fad else "none is named less often.")))
    up_b, up_r = [t for t in rb if net(t) > 0], [t for t in rr if net(t) > 0]      # "rise" in words only where the count rose
    top = up_b[0] if up_b else (up_r[0] if up_r else None)
    if top:
        b, n_ = share_before(top), share_now(top)
        if b is not None:
            out.append(L(f"Am stärksten steigt „{esc(name(top))}“: Es steht in {pc(n_)} der Berichte, {m['base_year']} in {pc(b)} ({top['gained']} haben es aufgenommen, {top['lost']} fallen gelassen).",
                         f"The strongest rise is “{esc(name(top))}”: it stands in {pc(n_)} of the reports, against {pc(b)} in {m['base_year']} ({top['gained']} took it up, {top['lost']} dropped it)."))
        else:
            out.append(L(f"Am stärksten steigt „{esc(name(top))}“: {top['gained']} Unternehmen haben es aufgenommen, {top['lost']} fallen gelassen.",
                         f"The strongest rise is “{esc(name(top))}”: {top['gained']} companies took it up, {top['lost']} dropped it."))
    nxt = (up_b if top in up_b else up_r)[1:3] if top else []
    if nxt:
        out.append(L("Es folgen " + listing([f"„{esc(name(t))}“ ({pts(net(t))})" for t in nxt]) + ".",
                     "Next come " + listing([f"“{esc(name(t))}” ({pts(net(t))})" for t in nxt]) + "."))
    if len(up_b) >= 3:
        wide = max(up_b, key=lambda t: share_now(t) or 0)
        if wide is not top:
            out.append(L(f"Am weitesten verbreitet unter den steigenden Themen ist „{esc(name(wide))}“ mit {pc(share_now(wide))} der Berichte.",
                         f"The most widely named of the rising topics is “{esc(name(wide))}”, in {pc(share_now(wide))} of the reports."))
    if m.get("megatrends"):
        mt = m["megatrends"][0]
        k = len(mt["rising"])
        out.append(L(f"Die meisten steigenden Themen gehören zum Themenfeld „{esc(name(mt))}“ ({k} {'Thema' if k == 1 else 'Themen'}).",
                     f"Most rising topics belong to the segment “{esc(name(mt))}” ({k} {'topic' if k == 1 else 'topics'}).") if len(m["megatrends"]) > 1 else
                   L(f"{k} der steigenden Themen {'gehört' if k == 1 else 'gehören'} zum Themenfeld „{esc(name(mt))}“.",
                     f"{k} of the rising topics {'belongs' if k == 1 else 'belong'} to the segment “{esc(name(mt))}”."))
    if up_r and top is not up_r[0]:
        r0 = up_r[0]
        out.append(L(f"In Berichterstattung und Regulierung steigt „{esc(name(r0))}“ am stärksten ({pts(net(r0))}).",
                     f"In reporting and regulation, “{esc(name(r0))}” rises most ({pts(net(r0))})."))
    down = [t for t in fad if net(t) < 0]
    if down:
        f0 = down[0]
        b = share_before(f0)
        tail_de = f": von {pc(b)} auf {pc(share_now(f0))} der Berichte." if b is not None else f" ({pts(net(f0))})."
        tail_en = f": from {pc(b)} to {pc(share_now(f0))} of the reports." if b is not None else f" ({pts(net(f0))})."
        out.append(L(f"Am deutlichsten zurück geht „{esc(name(f0))}“" + tail_de, f"The clearest fall is “{esc(name(f0))}”" + tail_en))
    el = [t for t in m["rising"] if m["elsewhere"].get(t["id"])]
    if m["scope"] != "all" and m["rising"]:
        if el:
            out.append(L(f"{num(len(el), 0)} der {num(len(m['rising']), 0)} steigenden Themen {'steigt' if len(el) == 1 else 'steigen'} auch in anderen Branchen signifikant; die übrigen sind Besonderheiten der Unternehmen{of_scope(m)}.",
                         f"{num(len(el), 0)} of the {num(len(m['rising']), 0)} rising topics also {'rises' if len(el) == 1 else 'rise'} significantly in other sectors; the others are particular to the companies{of_scope(m)}."))
        else:
            out.append(L("Keines der steigenden Themen steigt zugleich in einer anderen Branche signifikant.",
                         "Not one of the rising topics rises significantly in another sector at the same time."))
    elif m["scope"] == "all" and el:
        broad = max(el, key=lambda t: len(m["elsewhere"][t["id"]]))
        k = len(m["elsewhere"][broad["id"]])
        if k >= 2:
            out.append(L(f"Am breitesten über die Branchen steigt „{esc(name(broad))}“: in {k} Sektoren signifikant.",
                         f"The broadest rise across industries is “{esc(name(broad))}”: significant in {k} sectors."))
    return out


# ───────────────────────── the document ─────────────────────────

class TrendDoc:
    def __init__(self, m: dict):
        from app.report_pdf.html import Sources
        self.m = m
        self.pages: list[dict] = []
        self.toc: list[tuple[int, str, int]] = []
        self.art_n = 0
        self.src = Sources(m.get("filings") or {})
        self.chapter = 0
        self.noted: set[str] = set()          # chapters whose first topic page explained "not named"

    def page(self, body: str, cls: str = "", title: str = "", level: int = 0, part: str = "") -> int:
        self.pages.append({"body": body, "cls": cls, "part": part})
        if title:
            self.toc.append((level, title, len(self.pages)))
        return len(self.pages)

    def opener(self, head: str, text: str, full: bool = True) -> str:
        """A new chapter: a picture page with its title, or (full=False, a chapter of a page or two) only its entry in the
        contents, pointing at its first text page. Returns the kicker for its pages."""
        self.chapter += 1
        kicker = L(f"Kapitel {self.chapter}", f"Chapter {self.chapter}")
        if not full:
            self.toc.append((0, f"{kicker}: {head}", len(self.pages) + 1))
            return kicker
        self.art_n += 1
        n = self.page(f'{art("trends:" + self.m["scope"], self.art_n)}<div class="veil"></div><div class="opener"><p class="kicker">{esc(kicker)}</p><h1>{esc(head)}</h1>'
                      f'<p class="lead">{esc(text)}</p></div>', "bleed")
        self.toc.append((0, f"{kicker}: {head}", n))
        return kicker

    def section(self, kicker: str, title: str, body: str, part: str) -> int:
        return self.page(f'<p class="kicker">{esc(kicker)}</p><h2>{esc(title)}</h2>{body}', "text", title, 1, part)

    @staticmethod
    def table(rows: list[list[str]], head: list[str], cls: str = "") -> str:
        h = "".join(f"<th>{x}</th>" for x in head)
        return f'<table class="{cls}"><thead><tr>{h}</tr></thead><tbody>' + "".join("<tr>" + "".join(f"<td>{x}</td>" for x in row) + "</tr>" for row in rows) + "</tbody></table>"

    @staticmethod
    def figure(title: str, svg: str, note: str) -> str:
        return f'<figure><figcaption>{esc(title)}</figcaption>{svg}<p class="note">{note}</p></figure>' if svg else ""


def day(s) -> str:
    from app.report_pdf.html import day as d
    return d(s)


def scope_title(m: dict) -> str:
    return L("Alle Unternehmen", "All companies") if m["scope"] == "all" else m["scope_name"]


def where(m: dict) -> str:
    """Where the counting happens, as an adverbial: 'über alle erfassten Unternehmen' / 'in the sector Energy'. Pure."""
    if m["scope"] == "all":
        return L("über alle erfassten Unternehmen", "across all companies covered")
    if m["level"] == "sector":
        return L(f"im Sektor {esc(m['scope_name'])}", f"in the sector {esc(m['scope_name'])}")
    if m["level"] == "country":
        return L(f"in {esc(m['scope_name'])}", f"in {esc(m['scope_name'])}")
    return L(f"in der Gruppe {esc(m['scope_name'])}", f"in the group {esc(m['scope_name'])}")


def of_scope(m: dict) -> str:
    """After 'the companies': '' for all companies, else ' im Sektor Energie' / ' in the sector Energy'. Pure."""
    return "" if m["scope"] == "all" else " " + where(m)


def cover(doc: TrendDoc) -> None:
    m = doc.m
    sub = L(f"Was die Geschäftsberichte {m['year']} häufiger nennen als dieselben Unternehmen {m['base_year']}, und was seltener.",
            f"What the annual reports {m['year']} name more often than the same companies in {m['base_year']}, and what less often.")
    doc.page(f'{art("trends:" + m["scope"], 0)}<div class="veil"></div><div class="wordmark">Open Company Facts</div><div class="opener"><p class="kicker">{L("Trendreport", "Trend report")} {m["year"]}</p>'
             f'<h1>{esc(scope_title(m))}</h1><p class="lead">{sub}</p></div><div class="stamp"><span>{L("Branchentrends aus Geschäftsberichten", "Industry trends from annual reports")}</span>'
             f'<span>{day(m["date"])}</span><span>{L(*NOTICE)}</span></div>', "bleed cover")


def notice(doc: TrendDoc) -> None:
    m = doc.m
    ai = any(t.get("named_by") for t in m["rising"] + m["fading"]) or any(x.get("named_by") for x in m.get("megatrends") or [])
    body = (f'<p class="kicker">{L("Vor dem Lesen", "Before reading")}</p><h2>{L("Wichtige Hinweise", "Important notices")}</h2>'
            f'<div class="box"><p><b>{L(*NOTICE)}.</b> ' + L("Der Bericht zählt, was Unternehmen in ihren Geschäftsberichten schreiben. Er sagt nicht, wie wichtig ein Thema für ihr Geschäft ist, und er bewertet keine Aktie.",
                                                            "The report counts what companies write in their annual reports. It does not say how much a topic matters to their business, and it rates no share.") + "</p></div>"
            + L("<h3>Woher die Zahlen kommen</h3><p>Grundlage sind die Geschäftsberichte, die Open Company Facts gespeichert hat: Lagebericht, Ausblick, Geschäftsbeschreibung und Risikobericht. "
                "Themen entstehen aus der Bedeutung der Textstellen, nicht aus einzelnen Wörtern; eine deutsche und eine englische Stelle zum selben Gegenstand gehören zu einem Thema. "
                "Gezählt wird, wie viele Unternehmen ein Thema nennen. Verglichen werden nur Unternehmen mit einem Bericht in beiden Jahren.</p>",
                "<h3>Where the figures come from</h3><p>The basis is the annual reports stored by Open Company Facts: management report, outlook, business description and risk section. "
                "Topics are formed from the meaning of the passages, not from single words; a German and an English passage on the same subject belong to one topic. "
                "What is counted is how many companies name a topic. Only companies with a report in both years are compared.</p>")
            + (L("<h3>Woher der Text kommt</h3><p>Alle Sätze folgen aus den Zählungen und festen Regeln; <b>kein Sprachmodell</b> hat sie geschrieben. "
                 "Die Namen der Themen und die kursiven Einzeiler darunter hat ein Sprachmodell einmal je Thema aus den Schlüsselbegriffen und zitierten Sätzen formuliert; sie sind als KI-Text markiert. "
                 "Jede Zahl stammt aus den Berichten. „n. v.“ heißt: nicht verfügbar.</p>",
                 "<h3>Where the text comes from</h3><p>All sentences follow from the counts and fixed rules; <b>no language model</b> wrote them. "
                 "The names of the topics and the italic one-liners beneath them were worded once per topic by a language model from the key phrases and quoted sentences; they are marked as AI text. "
                 "Every number comes from the reports. “n/a” means: not available.</p>") if ai else
               L("<h3>Woher der Text kommt</h3><p>Dieser Bericht entstand <b>ohne Sprachmodell</b>. Alle Sätze folgen aus den Zählungen und festen Regeln. "
                 "Die Themen tragen den Namen ihres kennzeichnenden Schlüsselbegriffs. „n. v.“ heißt: nicht verfügbar.</p>",
                 "<h3>Where the text comes from</h3><p>This report was made <b>without a language model</b>. All sentences follow from the counts and fixed rules. "
                 "Each topic carries the name of its distinguishing key phrase. “n/a” means: not available.</p>"))
            + L("<h3>Zitate</h3><p>Zitate stehen in der Sprache des Berichts, aus dem sie stammen. Die hochgestellte Zahl führt zur Quelle im Anhang, mit Seite; der Verweis daneben öffnet die Stelle im Bericht.</p>",
                "<h3>Quotes</h3><p>Quotes stand in the language of the report they come from. The superscript number leads to the source in the appendix, with the page; the link beside it opens the passage in the report.</p>"))
    doc.page(body, "text", L("Wichtige Hinweise", "Important notices"), 1)


def glance(doc: TrendDoc) -> None:
    m = doc.m
    rb, rr = by_lens(m["rising"], "business"), by_lens(m["rising"], "reporting")
    tiles = [(num(m["panel"] or 0, 0), L(f"Unternehmen mit Bericht für {m['base_year']} und {m['year']}", f"companies with a report for {m['base_year']} and {m['year']}")),
             (num(len(rb), 0), L("steigende Geschäftsthemen", "rising business topics")),
             (num(len(rr), 0), L("steigende Themen der Berichterstattung", "rising reporting topics")),
             (num(len(m["fading"]), 0), L("Themen, die seltener genannt werden", "topics named less often"))]
    if m.get("megatrends"):
        tiles.append((num(len(m["megatrends"]), 0), L("Themenfelder mit steigenden Themen", "segments with rising topics")))
    tiles.append((num(m["tested"], 0), L("Themen geprüft", "topics tested")))
    body = '<div class="tiles">' + "".join(f'<div class="tile"><b>{a}</b><span>{b}</span></div>' for a, b in tiles) + "</div>"
    body += '<p class="lead">' + " ".join(summary_sentences(m)) + "</p>"
    top = m["rising"][:8]
    before = any(share_before(t) is not None for t in top)
    if top:
        rows = [[f"<b>{esc(name(t))}</b>" + (' <span class="note">· ' + L("Berichterstattung", "reporting") + "</span>" if t.get("lens") == "reporting" else ""),
                 *([pc(share_before(t))] if before else []), pc(share_now(t)), pts(net(t))] for t in top]
        body += "<h3>" + L("Die stärksten Anstiege", "The strongest rises") + "</h3>" + doc.table(
            rows, [L("Thema", "Topic"), *([str(m["base_year"])] if before else []), str(m["year"]), L("Veränderung", "Change")], "num small")
        body += L('<p class="note">Anteil der Unternehmen, die das Thema nennen, unter denselben Unternehmen in beiden Jahren.</p>',
                  '<p class="note">Share of the companies naming the topic, among the same companies in both years.</p>')
    if any(t.get("named_by") for t in top):
        body += L('<p class="note">Themennamen: KI-Text (Sprachmodell, aus Schlüsselbegriffen und Zitaten); alle Zahlen aus den Berichten.</p>',
                  '<p class="note">Topic names: AI text (language model, from key phrases and quotes); all numbers from the reports.</p>')
    doc.page(f'<p class="kicker">{L("Überblick", "Overview")}</p><h2>{L("Auf einen Blick", "At a glance")}</h2>{body}', "text", L("Auf einen Blick", "At a glance"), 1, "A")


def watch(doc: TrendDoc) -> None:
    """Below the threshold: the largest net increases that are not significant, so a reader sees what may come."""
    m = doc.m
    w = m.get("watch") or []
    if not w:
        return
    before = any(share_before(t) is not None for t in w)
    rows = [[esc(name(t)) + (' <span class="note">· ' + L("Berichterstattung", "reporting") + "</span>" if t.get("lens") == "reporting" else ""),
             *([pc(share_before(t))] if before else []), pc(share_now(t)), short_pts(net(t)), f"{num(t['gained'], 0)} / {num(t['lost'], 0)}",
             pc(t["q_value"], 1 if t["q_value"] < 0.1 else 0) if t.get("q_value") is not None else na()] for t in w]
    body = L(f"<p>Diese Themen werden von mehr Unternehmen{of_scope(m)} neu aufgenommen als fallen gelassen, aber nicht so deutlich, dass Zufall ausgeschlossen werden kann. "
             "Sie sind keine Trends im Sinne dieses Berichts; sie zeigen, wo einer entstehen könnte.</p>",
             f"<p>More companies{of_scope(m)} take these topics up than drop them, but not so clearly that chance can be ruled out. "
             "They are not trends in the sense of this report; they show where one might arise.</p>")
    body += doc.table(rows, [L("Thema", "Topic"), *([str(m["base_year"])] if before else []), str(m["year"]), L("Verän­derung", "Change"), L("neu / nicht mehr", "new / dropped"),
                             L("Falscherkennungsrate", "false discovery rate")], "num small")
    body += L('<p class="note">Anteil unter den Unternehmen mit einem Bericht in beiden Jahren; Veränderung in Prozentpunkten. Ein Thema gilt erst ab einer Falscherkennungsrate unter '
              f'{pc(m["alpha"])} als steigend.</p>',
              '<p class="note">Share among the companies with a report in both years; change in percentage points. A topic counts as rising only with a false discovery rate below '
              f'{pc(m["alpha"])}.</p>')
    doc.page(f'<p class="kicker">{L("Überblick", "Overview")}</p><h2>{L("Unter der Schwelle", "Below the threshold")}</h2>{body}', "text", L("Unter der Schwelle", "Below the threshold"), 1, "A")


def largest(doc: TrendDoc) -> None:
    """The largest companies of the comparison against the topics with a page of their own: who names what."""
    m = doc.m
    big, ids = m.get("largest") or [], m.get("detail_ids") or []
    if len(big) < 5 or not ids:
        return
    ids = ids[:12]
    by_id = {t["id"]: t for t in m["rising"]}
    rows = [[esc(c["name"])] + ["●" if i in c["names"] else '<span class="note">–</span>' for i in ids] + [f"{num(sum(i in c['names'] for i in ids), 0)}"] for c in big]
    body = L(f"<p>Die {len(big)} nach Börsenwert größten Unternehmen{of_scope(m)} mit einem Bericht in beiden Jahren, und welche der steigenden Themen mit eigener Seite sie im Bericht {m['year']} nennen.</p>",
             f"<p>The {len(big)} largest companies{of_scope(m)} by market value with a report in both years, and which of the rising topics with a page of their own they name in their report {m['year']}.</p>")
    body += doc.table(rows, [L("Unternehmen", "Company")] + [str(k) for k in range(1, len(ids) + 1)] + [L("Summe", "Total")], "small grid")
    body += '<p class="note">' + "; ".join(f"{k} {esc(name(by_id[i]))}" for k, i in enumerate(ids, 1) if i in by_id) + ". " + \
        L("● genannt, – nicht genannt. Nicht genannt heißt nur: Die gezählten Abschnitte enthalten keine Textstelle nahe am Thema.",
          "● named, – not named. Not named means only that the counted sections contain no passage close to the topic.") + "</p>"
    doc.page(f'<p class="kicker">{L("Überblick", "Overview")}</p><h2>{L("Die größten Unternehmen", "The largest companies")}</h2>{body}', "text", L("Die größten Unternehmen", "The largest companies"), 1, "A")


def megatrends(doc: TrendDoc) -> None:
    m = doc.m
    megas = (m.get("megatrends") or [])[:8]
    if not megas:
        return
    k = doc.opener(L("Themenfelder", "Segments"), L("Die Felder des Trendradars: worum es bei den steigenden Themen geht.",
                                                    "The segments of the trend radar: what the rising topics are about."), full=len(megas) >= 4)
    body = L(f"<p>Jedes Thema ordnet ein Sprachmodell anhand seiner Textstellen einem Feld zu. Gezeigt sind die Felder mit mindestens einem Thema, das {where(m)} signifikant häufiger genannt wird.</p>",
             f"<p>A language model places each topic in one segment from its passages. Shown are the segments with at least one topic named significantly more often {where(m)}.</p>")
    for mt in megas:
        ups = mt["rising"]
        body += f"<h3>{esc(capital(name(mt)))}</h3>"
        if summary_of(mt):
            body += f'<p><i>{esc(summary_of(mt))}</i> <span class="note">{L("KI-Text", "AI text")}</span></p>'
        elif mt.get("phrases"):
            body += f'<p class="note">{L("Schlüsselbegriffe", "Key phrases")}: {esc(", ".join(mt["phrases"][:6]))}</p>'
        body += "<p>" + L(f"{len(ups)} {'Thema steigt' if len(ups) == 1 else 'Themen steigen'}: ", f"{len(ups)} {'topic rises' if len(ups) == 1 else 'topics rise'}: ") + \
            listing([f"{esc(name(t))} ({pts(net(t))})" for t in ups[:6]]) + \
            (L(f" und {len(ups) - 6} weitere", f" and {len(ups) - 6} more") if len(ups) > 6 else "") + ".</p>"
    doc.section(k, L("Welche Themenfelder zulegen", "Which segments gain"), body, "M")


def overview(doc: TrendDoc, rows_: list[dict], kicker: str, title: str, part: str, fading: bool = False) -> None:
    m = doc.m
    rows = []
    before = any(share_before(t) is not None for t in rows_)
    for i, t in enumerate(rows_[:TABLE], 1):
        rows.append([str(i), esc(name(t))] + ([pc(share_before(t))] if before else []) + [pc(share_now(t)), short_pts(net(t)), short_pts(excess(t) / t["panel"]),
                     f"{num(t['gained'], 0)} / {num(t['lost'], 0)}"])
    head = ["#", L("Thema", "Topic")] + ([str(m["base_year"])] if before else []) + [str(m["year"]), L("Verän­derung", "Change"), L("über Erwartung", "beyond expected"), L("neu / nicht mehr", "new / dropped")]
    body = doc.table(rows, head, "num small rank")
    if len(rows_) > TABLE:
        body += L(f'<p class="note">Dazu {len(rows_) - TABLE} weitere; sie stehen im Trendradar.</p>', f'<p class="note">And {len(rows_) - TABLE} more; they are on the trend radar.</p>')
    body += L(f'<p class="note">Anteil unter den {num(m["panel"] or 0, 0)} Unternehmen mit einem Bericht in beiden Jahren; Veränderung in Prozentpunkten. '
              f'„Über Erwartung“: die Veränderung abzüglich der, die die allgemeine Bewegung aller Themen in diesen Berichten ergäbe. Sie entscheidet, ob ein Thema steigt. '
              f'„Neu“: im Bericht {m["year"]} genannt, {m["base_year"]} nicht; „nicht mehr“: umgekehrt.</p>',
              f'<p class="note">Share among the {num(m["panel"] or 0, 0)} companies with a report in both years; change in percentage points. '
              f'“Beyond expected”: the change less the one the general movement of all topics in these reports would give. It decides whether a topic rises. '
              f'“New”: named in {m["year"]}, not in {m["base_year"]}; “dropped”: the reverse.</p>')
    lead = (L(f"<p>{len(rows_)} {'Thema wird' if len(rows_) == 1 else 'Themen werden'} {where(m)} signifikant seltener genannt als {m['base_year']}. Ein Thema verschwindet damit nicht; es schreiben nur weniger Unternehmen darüber.</p>",
              f"<p>{len(rows_)} {'topic is' if len(rows_) == 1 else 'topics are'} named significantly less often {where(m)} than in {m['base_year']}. That does not make a topic disappear; fewer companies write about it.</p>")
            if fading else
            L(f"<p>{len(rows_)} {'Thema wird' if len(rows_) == 1 else 'Themen werden'} {where(m)} signifikant häufiger genannt, die stärkste Veränderung zuerst. "
              + (f"Die ersten {DETAIL[part_lens(part)]} folgen auf eigenen Seiten.</p>" if len(rows_) > DETAIL[part_lens(part)] else ("Es folgt auf einer eigenen Seite.</p>" if len(rows_) == 1 else "Jedes folgt auf einer eigenen Seite.</p>")),
              f"<p>{len(rows_)} {'topic is' if len(rows_) == 1 else 'topics are'} named significantly more often {where(m)}, the largest change first. "
              + (f"The first {DETAIL[part_lens(part)]} follow on pages of their own.</p>" if len(rows_) > DETAIL[part_lens(part)] else ("It follows on a page of its own.</p>" if len(rows_) == 1 else "Each follows on a page of its own.</p>"))))
    doc.section(kicker, title, lead + body, part)


def part_lens(part: str) -> str:
    return "reporting" if part == "R" else "business"


def topic_page(doc: TrendDoc, t: dict, kicker: str, part: str, extra: str = "") -> None:
    m = doc.m
    d = m["details"].get(t["id"]) or {}
    y = m["year"]
    body = ""
    if summary_of(t):
        body += f'<p class="lead"><i>{esc(summary_of(t))}</i> <span class="note">{L("KI-Text", "AI text")}</span></p>'
    if t.get("phrases"):
        body += f'<p class="note">{L("Schlüsselbegriffe", "Key phrases")}: {esc(", ".join(t["phrases"][:8]))}</p>'
    b = share_before(t)
    tiles = [(pc(share_now(t)), L(f"nennen es {y}", f"name it in {y}"))]
    if b is not None:
        tiles.append((pc(b), L(f"dieselben Unternehmen {t.get('base_year') or y - 1}", f"the same companies in {t.get('base_year') or y - 1}")))
    tiles.append((f"{num(t['gained'], 0)} / {num(t['lost'], 0)}", L("neu aufgenommen / fallen gelassen", "took it up / dropped it")))
    body += '<div class="tiles">' + "".join(f'<div class="tile"><b>{a}</b><span>{x}</span></div>' for a, x in tiles) + "</div>"
    body += "<p>" + " ".join(change_sentences(t, y)) + "</p>"
    if t.get("co_names"):
        body += "<p>" + L("Weitgehend dieselben Unternehmen haben auch aufgenommen: ", "Largely the same companies also took up: ") + \
            listing([f"„{esc(c)}“" if L("de", "en") == "de" else f"“{esc(c)}”" for c in t["co_names"][:5]]) + \
            L(". Das spricht für einen gemeinsamen Anlass, etwa eine neue Berichtspflicht.</p>", ". That points to one common cause, such as a new reporting duty.</p>")
    pts_ = series_points(d.get("series") or [], m["min_panel"])
    if len(pts_) >= 3:
        body += doc.figure(L("Anteil der Unternehmen, die das Thema nennen", "Share of companies naming the topic"), C.line(pts_, name(t), fmt=lambda v: pc(v), h=150),
                           L("je Jahr unter den Unternehmen mit einem Bericht in diesem und dem Vorjahr", "each year among the companies with a report in that year and the year before"))
    qs = d.get("quotes") or []
    if qs:
        body += "<h3>" + L("Wie Unternehmen es formulieren", "How companies put it") + "</h3><ul>"
        for q in qs:
            s = esc(quote_text(q["snippet"]))
            pg = q.get("page")
            link = f' <a href="{esc(filing_url(m["web"], q, q.get("phrase")))}">{L("Stelle öffnen", "open passage")}</a>'
            body += f'<li><b>{esc(q["name"])}</b>: {L(f"„{s}“", f"“{s}”")}{doc.src.filing(q["filing_id"], pg)}{link}</li>'
        body += "</ul>"
    who = []
    ld = d.get("leaders") or []
    if ld:
        lv = L("Sektoren", "sectors") if m["scope"] == "all" else L("Gruppen", "groups")
        who.append(L(f"Am stärksten legt es in diesen {lv} zu: ", f"It gains most in these {lv}: ") +
                   listing([f"{esc(s['name'])} ({pts(net(s))}, {L('jetzt', 'now')} {pc(share_now(s))})" for s in ld]) + ".")
    first = d.get("first") or []
    if first:
        more = d.get("first_n", len(first)) - len(first)
        who.append(L("Im Bericht " + str(y) + " zum ersten Mal genannt, unter anderem von ", f"Named for the first time in the report {y} by, among others, ") +
                   listing([esc(c["name"]) for c in first]) + (L(f" und {more} weiteren", f" and {more} more") if more > 0 else "") + ".")
    big = d.get("largest")
    if big and big["n"] >= 5:
        who.append(largest_sentence(big))
    if who:
        body += "<h3>" + L("Wer es nennt", "Who names it") + "</h3><p>" + " ".join(who) + "</p>"
        if big and big.get("absent") and part not in doc.noted:
            doc.noted.add(part)
            body += L('<p class="note">Nicht genannt heißt nur: Die gezählten Abschnitte des Geschäftsberichts enthalten keine Textstelle nahe an diesem Thema. Das Unternehmen kann es anders gewichten oder an anderer Stelle behandeln.</p>',
                      '<p class="note">Not named means only that the counted sections of the annual report contain no passage close to this topic. The company may weigh it differently or treat it elsewhere.</p>')
    rob = robust_sentence(t)
    if rob:
        body += "<h3>" + L("Wie belastbar das ist", "How robust it is") + "</h3><p>" + rob + "</p>"
    body += extra
    sig = signal_sentence(m["signals"].get(t["id"]))
    if sig:
        body += "<h3>" + L("Frühe Signale", "Early signals") + "</h3><p>" + sig + "</p>"
    doc.section(kicker, capital(name(t)), body, part)


def robust_sentence(t: dict) -> str:
    """The robustness checks of a topic in words: the cluster test, the bootstrap stability, the other windows. Pure."""
    if t.get("stability") is None:
        return ""
    qp, k = t.get("q_perm"), t.get("clusters") or 0
    out = [L(f"Auch wenn man Unternehmen derselben Branchengruppe als voneinander abhängig behandelt (zufällige Vorzeichen je Gruppe, {num(k, 0)} Gruppen), "
             f"{'bleibt die Veränderung signifikant' if qp is not None and qp < 0.05 else 'ist die Veränderung nicht mehr signifikant'} (Falscherkennungsrate {certainty_rate(qp)}).",
             f"Treating companies of one industry group as dependent (random signs per group, {num(k, 0)} groups), the change "
             f"{'stays significant' if qp is not None and qp < 0.05 else 'is no longer significant'} (false discovery rate {certainty_rate(qp)}).")]
    out.append(L(f"In {pc(t['stability'])} von 200 Stichproben aus den Branchengruppen ist es ebenfalls ein Trend.",
                 f"In {pc(t['stability'])} of 200 resamples of the industry groups it is a trend as well."))
    if t.get("windows_tested"):
        out.append(L(f"Über Zeiträume von zwei, drei und vier Jahren ist es in {num(t['windows_agree'] or 0, 0)} von {num(t['windows_tested'], 0)} auswertbaren ein Trend.",
                     f"Over windows of two, three and four years it is a trend in {num(t['windows_agree'] or 0, 0)} of the {num(t['windows_tested'], 0)} that can be evaluated."))
    return " ".join(out)


def certainty_rate(q: float | None) -> str:
    if q is None:
        return L("n. v.", "n/a")
    return L("unter 0,1 %", "below 0.1%") if q < 0.001 else pc(q, 1 if q < 0.1 else 0)


def largest_sentence(big: dict) -> str:
    """How many of the largest companies of the comparison name the topic, and the notable exceptions: the ones that do
    not when most do, the ones that do when few do. big: {n, named, absent: [...], present: [...]}. Pure."""
    n, k = big["n"], big["named"]
    names = lambda xs: listing([esc(c["name"]) for c in xs])  # noqa: E731
    if k == n:
        return L(f"Alle {n} nach Börsenwert größten Unternehmen des Vergleichs nennen es.", f"All {n} largest companies of the comparison by market value name it.")
    if k == 0:
        return L(f"Keines der {n} nach Börsenwert größten Unternehmen des Vergleichs nennt es.", f"Not one of the {n} largest companies of the comparison by market value names it.")
    if k * 2 >= n:
        return L(f"Von den {n} nach Börsenwert größten Unternehmen des Vergleichs nennen es {k}; nicht genannt wird es von {names(big['absent'])}.",
                 f"Of the {n} largest companies of the comparison by market value, {k} name it; it is not named by {names(big['absent'])}.")
    return L(f"Von den {n} nach Börsenwert größten Unternehmen des Vergleichs {'nennt es nur' if k == 1 else 'nennen es nur'} {k}: {names(big['present'])}.",
             f"Of the {n} largest companies of the comparison by market value, only {k} {'names' if k == 1 else 'name'} it: {names(big['present'])}.")


def signal_sentence(s: dict | None) -> str:
    """Research papers, headlines and the hype phase of a topic, stated as an indicator with its sources. Pure."""
    if not s:
        return ""
    r, h = s.get("research_n") or 0, s.get("media_n") or 0
    if r + h < s.get("min_hits", 10):
        return ""
    out = L(f"In den letzten 24 Monaten lagen {num(r, 0)} Forschungsarbeiten aus einer Stichprobe von arXiv und {num(h, 0)} Schlagzeilen aus Wirtschafts- und Technologienachrichten inhaltlich nahe an diesem Thema.",
            f"In the last 24 months, {num(r, 0)} research papers from a sample of arXiv and {num(h, 0)} headlines from business and technology news were close in meaning to this topic.")
    ph = s.get("phase")
    if ph in PHASE:
        out += " " + L(f"Aus diesen Verläufen und den Geschäftsberichten ergibt sich als Phase im Hype-Zyklus: <b>{PHASE[ph][0]}</b>.",
                       f"From these curves and the annual reports, its phase in the hype cycle is: <b>{PHASE[ph][1]}</b>.")
    return out + " " + L("Das ist ein Indikator, keine Messung der Bedeutung.", "This is an indicator, not a measure of importance.")


def topics(doc: TrendDoc, lens: str) -> None:
    m = doc.m
    rows = by_lens(m["rising"], lens)
    if not rows:
        return
    part = "B" if lens == "business" else "R"
    if lens == "business":
        k = doc.opener(L("Steigende Geschäftsthemen", "Rising business topics"), L(f"Was mehr Unternehmen schreiben als {doc.m['base_year']}: Märkte, Produkte, Kosten, Technik.",
                                                                                 f"What more companies write about than in {doc.m['base_year']}: markets, products, costs, technology."), full=len(rows) >= 3)
    else:
        k = doc.opener(L("Berichterstattung und Regulierung", "Reporting and regulation"), L("Themen über Vorschriften und Berichtspflichten statt über das Geschäft.",
                                                                                            "Topics about rules and reporting duties rather than the business."), full=len(rows) >= 3)
    overview(doc, rows, k, L("Übersicht", "Overview"), part)
    for t in rows[:DETAIL[lens]]:
        topic_page(doc, t, k, part)


def fading(doc: TrendDoc) -> None:
    m = doc.m
    if not m["fading"]:
        return
    k = doc.opener(L("Seltener genannt", "Named less often"), L(f"Themen, über die weniger Unternehmen schreiben als {doc.m['base_year']}.", f"Topics fewer companies write about than in {doc.m['base_year']}."), full=False)
    overview(doc, m["fading"], k, L("Themen, die zurückgehen", "Fading topics"), "E", fading=True)


def elsewhere(doc: TrendDoc) -> None:
    m = doc.m
    ups = [t for t in m["rising"] if m["elsewhere"].get(t["id"])]
    if not ups:
        return
    k = doc.opener(L("Andere Branchen", "Other industries"), L("Wo dieselben Themen ebenfalls steigen.", "Where the same topics rise as well."), full=False)
    rows = []
    for t in ups[:TABLE]:
        el = m["elsewhere"][t["id"]]
        rows.append([esc(name(t)), pts(net(t)),
                     "; ".join(f"{esc(s['name'])} {pts(net(s))}" for s in el[:5]) + (L(f"; {len(el) - 5} weitere", f"; {len(el) - 5} more") if len(el) > 5 else "")])
    if m["scope"] == "all":
        lead = L(f"<p>Für jedes steigende Thema die Sektoren, in denen es für sich genommen signifikant steigt. {len(ups)} von {len(m['rising'])} Themen steigen in mindestens einem Sektor signifikant. "
                 "Die übrigen steigen nur im Ganzen: Die einzelnen Sektoren haben zu wenige Unternehmen, um es zu zeigen.</p>",
                 f"<p>For each rising topic, the sectors in which it rises significantly on its own. {len(ups)} of {len(m['rising'])} topics rise significantly in at least one sector. "
                 "The others rise only as a whole: the single sectors have too few companies to show it.</p>")
        head = [L("Thema", "Topic"), L("alle", "all"), L("signifikant steigend in", "rising significantly in")]
    else:
        lead = L(f"<p>{len(ups)} der {len(m['rising'])} Themen, die {where(m)} steigen, steigen auch anderswo signifikant. Die übrigen sind, soweit die Daten es zeigen, Besonderheiten dieser Unternehmen.</p>",
                 f"<p>{len(ups)} of the {len(m['rising'])} topics rising {where(m)} also rise significantly elsewhere. The others are, as far as the data show, particular to these companies.</p>")
        head = [L("Thema", "Topic"), L("hier", "here"), L("auch signifikant steigend in", "also rising significantly in")]
    body = lead + doc.table(rows, head, "small")
    body += L('<p class="note">Veränderung in Prozentpunkten des jeweiligen Vergleichs (Unternehmen mit Bericht in beiden Jahren).</p>',
              '<p class="note">Change in percentage points of each comparison (companies with a report in both years).</p>')
    doc.section(k, L("Dieselben Themen in anderen Branchen", "The same topics in other industries"), body, "E")


def signals_chapter(doc: TrendDoc) -> None:
    m = doc.m
    rows = []
    for t in m["rising"]:
        s = m["signals"].get(t["id"])
        if not s or (s.get("research_n") or 0) + (s.get("media_n") or 0) < s.get("min_hits", 10):
            continue
        ph = s.get("phase")
        rows.append([esc(name(t)), num(s.get("research_n") or 0, 0), num(s.get("media_n") or 0, 0), L(*PHASE[ph]) if ph in PHASE else L("nicht bestimmt", "not determined")])
    if not rows:
        return
    k = doc.opener(L("Frühe Signale", "Early signals"), L("Forschung und Nachrichten als Vorlauf der Geschäftsberichte.", "Research and news as a lead on the annual reports."), full=False)
    body = L("<p>Für die steigenden Themen: wie viele Forschungsarbeiten (eine Stichprobe von arXiv) und Schlagzeilen von Wirtschafts- und Technologienachrichten der letzten 24 Monate inhaltlich nahe am Thema liegen, "
             "und die Phase im Hype-Zyklus, die sich aus diesen Verläufen und den Geschäftsberichten ergibt. Das sind Indikatoren: Die Zuordnung nach Bedeutung trifft auch schwache Treffer, und die Quellen decken nicht alles ab.</p>",
             "<p>For the rising topics: how many research papers (a sample of arXiv) and headlines of business and technology news from the last 24 months lie close in meaning to the topic, "
             "and the phase in the hype cycle that follows from these curves and the annual reports. These are indicators: matching by meaning catches weak matches too, and the sources do not cover everything.</p>")
    body += doc.table(rows[:TABLE], [L("Thema", "Topic"), L("Forschung", "Research"), L("Schlagzeilen", "Headlines"), L("Phase", "Phase")], "num small")
    body += L('<p class="note">Quellen: arXiv (Metadaten unter CC0 1.0; Dank an arXiv für die offene Schnittstelle) und Nachrichten-Feeds (nur Schlagzeile und Anreißer). Die Phasen vergleichen jedes Thema mit allen anderen; ihre Schwellen sind Quantile, keine festen Werte.</p>',
              '<p class="note">Sources: arXiv (metadata under CC0 1.0; thank you to arXiv for use of its open access interoperability) and news feeds (headline and teaser only). The phases compare each topic with all others; their thresholds are quantiles, not fixed values.</p>')
    doc.section(k, L("Forschung, Nachrichten und Hype-Phase", "Research, news and hype phase"), body, "E")


def scheme_svg() -> str:
    """The method as a flow: seven stages in two rows, drawn as boxes and arrows (no numbers, no model, no thresholds). Pure."""
    steps = [L("Geschäftsberichte", "Annual reports"), L("Textstellen", "Passages"), L("Bedeutungsraum", "Semantic space"), L("Themen", "Topics"),
             L("Vergleichskreis Y−3 / Y", "Panel Y−3 / Y"), L("Test gegen die Drift", "Test against drift"), L("Radar und Bericht", "Radar and report")]
    w, h, bw, bh, gap = 640, 150, 132, 40, 30
    out = [f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="{esc(" → ".join(steps))}" xmlns="http://www.w3.org/2000/svg">',
           '<defs><marker id="ar" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0L8,4L0,8z" fill="#5f6f7a"/></marker></defs>']
    pos = [(10 + i * (bw + gap), 14) for i in range(4)] + [(10 + (3 - i) * (bw + gap), 96) for i in range(3)]
    pos = pos[:4] + [(10 + 3 * (bw + gap) - i * (bw + gap) - (bw + gap) // 2, 96) for i in range(3)]
    for i, ((x, y), t) in enumerate(zip(pos, steps)):
        fill = "#1b5e6b" if i in (4, 5) else "#f1efe9"
        ink = "#ffffff" if i in (4, 5) else "#1d2b36"
        out.append(f'<rect x="{x}" y="{y}" width="{bw}" height="{bh}" rx="4" fill="{fill}" stroke="#1b5e6b" stroke-width="1"/>'
                   f'<text x="{x + bw / 2}" y="{y + bh / 2 + 4}" text-anchor="middle" font-size="11" font-family="PlexSans" fill="{ink}">{esc(t)}</text>')
    for i in range(len(steps) - 1):
        (x1, y1), (x2, y2) = pos[i], pos[i + 1]
        if y1 == y2:
            a, b = (x1 + bw, x2) if x2 > x1 else (x1, x2 + bw)
            out.append(f'<line x1="{a + 2}" y1="{y1 + bh / 2}" x2="{b - 3}" y2="{y2 + bh / 2}" stroke="#5f6f7a" stroke-width="1.2" marker-end="url(#ar)"/>')
        else:
            out.append(f'<path d="M{x1 + bw / 2},{y1 + bh} V{(y1 + bh + y2) / 2} H{x2 + bw / 2} V{y2 - 3}" fill="none" stroke="#5f6f7a" stroke-width="1.2" marker-end="url(#ar)"/>')
    return "".join(out) + "</svg>"


SCHEME_CSS = """
.formal{font-family:PlexSerif,serif;font-size:10pt;line-height:1.55;background:#f6f4ef;border-left:2px solid #1b5e6b;padding:2.5mm 4mm;margin:2mm 0 4mm}
.formal div{white-space:nowrap}.formal i{font-style:italic}.formal .c{color:#5f6f7a;font-family:PlexSans,sans-serif;font-size:8pt}
"""


def scheme(doc: TrendDoc) -> str:
    """The method in brief: the flow, and the decision rule in formal notation. States what is decided, not how the topics are
    built (model, grouping, closeness): enough to read every number, not a recipe."""
    c = lambda de, en: f' <span class="c">{L(de, en)}</span>'  # noqa: E731
    rows = [
        f'<i>φ</i> : <i>s</i> ↦ ℝ<sup><i>d</i></sup>{c("Textstelle → Bedeutung", "passage → meaning")}',
        f'<i>Θ</i> = 𝒞(<i>φ</i>(<i>S</i>)),&nbsp; <i>u</i> ⊨<sub><i>t</i></sub> <i>θ</i> ⇔ ∃<i>s</i> ∈ <i>S</i><sub><i>u,t</i></sub> : <i>d</i>(<i>φ</i>(<i>s</i>), <i>θ</i>) ≤ <i>τ</i><sub><i>θ</i></sub>{c("Themen; „u nennt θ im Jahr t“", "topics; “u names θ in year t”")}',
        f'<i>P</i> = &#123; <i>u</i> : <i>S</i><sub><i>u,Y−3</i></sub> ≠ ∅ ∧ <i>S</i><sub><i>u,Y</i></sub> ≠ ∅ &#125;{c("Vergleichskreis", "panel")}',
        f'<i>g</i><sub><i>θ</i></sub> = |&#123; <i>u</i>∈<i>P</i> : <i>u</i> ⊭<sub><i>Y−3</i></sub> <i>θ</i> ∧ <i>u</i> ⊨<sub><i>Y</i></sub> <i>θ</i> &#125;|,&nbsp; <i>l</i><sub><i>θ</i></sub> {L("umgekehrt", "conversely")}',
        f'<i>r</i><sub>0</sub> = Σ<sub><i>θ</i></sub> <i>g</i><sub><i>θ</i></sub> / Σ<sub><i>θ</i></sub> (<i>g</i><sub><i>θ</i></sub> + <i>l</i><sub><i>θ</i></sub>){c("Drift aller Themen", "drift of all topics")}',
        '<i>p</i><sub><i>θ</i></sub> = Pr[ |<i>X</i> − <i>n</i><i>r</i><sub>0</sub>| ≥ |<i>g</i><sub><i>θ</i></sub> − <i>n</i><i>r</i><sub>0</sub>| ],&nbsp; <i>X</i> ~ Bin(<i>n</i>, <i>r</i><sub>0</sub>),&nbsp; <i>n</i> = <i>g</i><sub><i>θ</i></sub> + <i>l</i><sub><i>θ</i></sub>',
        f'<i>T</i><sub><i>θ</i></sub><sup>(<i>w</i>)</sup> = Σ<sub><i>c</i></sub> <i>w</i><sub><i>c</i></sub> <i>A</i><sub><i>cθ</i></sub>,&nbsp; <i>w</i><sub><i>c</i></sub> ∈ &#123;±1&#125;,&nbsp; <i>p</i><sub><i>θ</i></sub><sup>π</sup> = Pr<sub><i>w</i></sub>[ |<i>T</i><sup>(<i>w</i>)</sup>| ≥ |<i>T</i>| ]{c("Cluster-Vorzeichentest, c: Branchengruppe", "cluster sign-flip test, c: industry group")}',
        f'<i>θ</i> {L("steigt", "rises")} ⇔ max(BH(<i>p</i>), BH(<i>p</i><sup>π</sup>))<sub><i>θ</i></sub> &lt; <i>α</i> ∧ <i>g</i><sub><i>θ</i></sub> − <i>l</i><sub><i>θ</i></sub> − E[·] ≥ <i>k</i>{c(f"α = {pc(doc.m['alpha'])}, k = {doc.m['min_net']}", f"α = {pc(doc.m['alpha'])}, k = {doc.m['min_net']}")}',
    ]
    return (doc.figure(L("Das Verfahren im Überblick", "The method at a glance"), scheme_svg(),
                       L("Hervorgehoben: die beiden Schritte, die aus Häufigkeiten einen Trend machen.", "Highlighted: the two steps that turn counts into a trend.")) +
            '<div class="formal">' + "".join(f"<div>{r}</div>" for r in rows) + "</div>")


def method(doc: TrendDoc, kicker: str | None = None) -> None:
    m = doc.m
    k = kicker or doc.opener(L("Methode und Grenzen", "Method and limits"), L("Wie gezählt wird, was die Zahlen sagen, und was nicht.", "How the counting works, what the numbers say, and what not."), full=False)
    a, n_, mp = m["alpha"], m["min_net"], m["min_panel"]
    body = scheme(doc) + L(
        "<h3>Themen</h3><p>Die Textstellen aus Lagebericht, Ausblick, Geschäftsbeschreibung und Risikobericht werden nach ihrer Bedeutung gruppiert (mehrsprachige Einbettungen). "
        "Ein Unternehmen nennt ein Thema, wenn eine seiner Stellen nahe an der Mitte des Themas liegt; eine Stelle am Rand zählt nicht. "
        "Die Schlüsselbegriffe sind die Wendungen, die ein Thema von allen anderen unterscheiden. Kein Wort ist von Hand vorgegeben.</p>"
        f"<h3>Vergleich derselben Unternehmen über drei Jahre</h3><p>Verglichen werden nur Unternehmen mit einem Geschäftsbericht im Berichtsjahr und drei Jahre zuvor (der Vergleichskreis; fehlt dieser, zwei Jahre zuvor). So wird ein Wechsel in der Abdeckung nicht als Trend gelesen, und eine Entwicklung über mehrere Jahre wird sichtbar. "
        f"Ein Jahr wird erst ab {mp} solchen Unternehmen ausgewertet.</p>"
        "<h3>Wann ein Thema steigt</h3><p>Gezählt wird, wer ein Thema neu aufnimmt und wer es fallen lässt. Dagegen steht die allgemeine Bewegung aller Themen in diesem Kreis: Berichte wachsen und nehmen viele Themen zugleich auf, ein Thema muss stärker zulegen als dieser Durchschnitt (exakter Binomialtest). "
        "Eine neue Berichtspflicht wie die Nachhaltigkeitserklärung nach CSRD zählt mit: Sie ist ein echter Trend in den Berichten, und die Themen, die weitgehend dieselben Unternehmen aufnehmen, sind als gemeinsamer Anlass ausgewiesen. "
        f"Ein Thema steigt, wenn mindestens {n_} Unternehmen mehr es aufnehmen als erwartet und die Falscherkennungsrate unter {pc(a)} liegt "
        "(Benjamini-Hochberg über alle in diesem Kreis und Zeitraum geprüften Themen). Von 100 so markierten Themen wären also im Mittel höchstens fünf Fehlalarme.</p>"
        "<h3>Abhängigkeit und Stabilität</h3><p>Der Binomialtest behandelt die Unternehmen als unabhängig; Unternehmen einer Branche reagieren aber auf dieselben Anlässe. "
        "Deshalb muss jedes Thema zusätzlich einen Randomisierungstest bestehen, der jeder Branchengruppe als Ganzes ein zufälliges Vorzeichen gibt (Cluster-Vorzeichentest), "
        "mit eigener Fehlerkontrolle. Die Stabilität ist der Anteil von 200 Stichproben aus den Branchengruppen (mit Zurücklegen), in denen das Thema ebenfalls als Trend gilt; "
        "geprüft wird außerdem, ob es auch über zwei und vier statt drei Jahre ein Trend ist. Alle Zufallsziehungen sind reproduzierbar.</p>"
        "<h3>Themenfelder, Namen und Berichterstattung</h3><p>Name, Kurzbeschreibung und Themenfeld jedes Themas schreibt ein Sprachmodell aus seinen Textstellen; jede Zahl stammt aus den Berichten. Themen über Vorschriften und Berichtspflichten stehen in einem eigenen Kapitel.</p>"
        "<h3>Was „nicht genannt“ heißt</h3><p>Nur, dass die gezählten Abschnitte keine Textstelle nahe am Thema enthalten. Ein Unternehmen kann ein Thema anders benennen, kürzer behandeln oder in anderen Dokumenten.</p>"
        "<h3>Frühe Signale</h3><p>Frühe Signale zählen Forschungsarbeiten (eine Stichprobe von arXiv) und Schlagzeilen, die inhaltlich nahe an einem Thema liegen; sie sind Indikatoren.</p>"
        "<h3>Grenzen</h3><ul><li>Gezählt wird, was geschrieben steht, nicht, was getan wird.</li><li>Die Datenbank enthält nicht alle Unternehmen einer Branche; kleine Branchen zeigen nur große Veränderungen.</li>"
        "<li>Größe nach Börsenwert: letzter gespeicherter Wert, in Euro umgerechnet zum letzten EZB-Kurs.</li></ul>",
        "<h3>Topics</h3><p>The passages from management report, outlook, business description and risk section are grouped by meaning (multilingual embeddings). "
        "A company names a topic when one of its passages lies close to the topic's centre; a passage on the edge does not count. "
        "The key phrases are the phrasings that set a topic apart from all others. No word is set by hand.</p>"
        f"<h3>Comparing the same companies over three years</h3><p>Only companies with an annual report in the report year and three years before are compared (the panel; two years before where that is missing), so a change in coverage is never read as a trend and a development over several years shows. "
        f"A year is evaluated only from {mp} such companies on.</p>"
        "<h3>When a topic rises</h3><p>What is counted is who takes a topic up and who drops it. Against this stands the general movement of all topics in this panel: reports grow and take up many topics at once, so a topic must gain more than that average (exact binomial test). "
        "A new reporting duty such as the CSRD sustainability statement counts: it is a real trend in the reports, and topics that largely the same companies take up are shown as one common cause. "
        f"A topic rises when at least {n_} more companies take it up than expected and the false discovery rate is below {pc(a)} "
        "(Benjamini-Hochberg over all topics tested in this panel and period). Of 100 topics flagged so, at most five would on average be false alarms.</p>"
        "<h3>Dependence and stability</h3><p>The binomial test treats companies as independent; companies of one industry react to the same causes. "
        "So every topic must also pass a randomization test that gives each industry group as a whole a random sign (cluster sign-flip test), "
        "with its own error control. Stability is the share of 200 resamples of the industry groups (with replacement) in which the topic is a trend as well; "
        "it is also checked whether it is a trend over two and four instead of three years. All random draws are reproducible.</p>"
        "<h3>Segments, names and reporting</h3><p>Each topic's name, short description and segment are written by a language model from its passages; every number comes from the reports. Topics about rules and reporting duties have a chapter of their own.</p>"
        "<h3>What “not named” means</h3><p>Only that the counted sections contain no passage close to the topic. A company may name a topic differently, treat it briefly, or in other documents.</p>"
        "<h3>Early signals</h3><p>Early signals count research papers (a sample of arXiv) and headlines that lie close in meaning to a topic; they are indicators.</p>"
        "<h3>Limits</h3><ul><li>What is counted is what is written, not what is done.</li><li>The database does not hold every company of an industry; small industries show only large changes.</li>"
        "<li>Size by market value: latest stored value, converted to euros at the latest ECB rate.</li></ul>")
    body += "<p>" + L(f"Datenstand: Themen berechnet am {day(m['computed_at'])}; Bericht erstellt am {day(m['date'])}.",
                      f"Data as of: topics computed on {day(m['computed_at'])}; report made on {day(m['date'])}.") + "</p>" if m.get("computed_at") else ""
    doc.section(k, L("So entsteht der Bericht", "How the report is made"), body, "X")


def appendix(doc: TrendDoc) -> None:
    items = doc.src.items
    annex = L("Anhang", "Appendix")
    for i in range(0, len(items), SOURCES_PER_PAGE):
        rows = []
        for j, s in enumerate(items[i:i + SOURCES_PER_PAGE], start=i + 1):
            pages = sorted(doc.src.pages.get(j) or [])
            link = f' <a href="{esc(s["url"])}">{esc(s["url"][:110])}</a>' if s["url"].startswith("http") else ""
            rows.append([str(j), esc(s["text"]) + (L(f" (Seiten {', '.join(map(str, pages))})", f" (pages {', '.join(map(str, pages))})") if len(pages) > 1 else
                                                   L(f" (Seite {pages[0]})", f" (page {pages[0]})") if pages else "") + link])
        body = doc.table(rows, [L("Nr.", "No."), L("Quelle", "Source")], "src")
        if i == 0:
            doc.section(annex, L("Quellen", "Sources"), body, "Z")
        else:
            doc.page(f'<p class="kicker">{annex}</p><h2>{L("Quellen (Fortsetzung)", "Sources (continued)")}</h2>{body}', "text", part="Z")
    body = L("<p>Geschäftsberichte der Unternehmen, gespeichert in Open Company Facts. Schriften: IBM Plex Sans und IBM Plex Serif, © IBM Corp., SIL Open Font License 1.1. Grafiken und Diagramme: eigene.</p>",
             "<p>Annual reports of the companies, stored in Open Company Facts. Fonts: IBM Plex Sans and IBM Plex Serif, © IBM Corp., SIL Open Font License 1.1. Graphics and charts: own.</p>")
    doc.section(annex, L("Nachweise", "Credits"), body, "Z")


def profile_cover(doc: TrendDoc) -> None:
    m, t = doc.m, doc.m["theme"]
    state = (L(f"steigt seit {m['base_year']} signifikant", f"rising significantly since {m['base_year']}") if t.get("rising") else
             L(f"geht seit {m['base_year']} signifikant zurück", f"fading significantly since {m['base_year']}") if t.get("fading") else
             L(f"seit {m['base_year']} ohne signifikante Veränderung", f"no significant change since {m['base_year']}"))
    sub = L(f"Wie die Geschäftsberichte {m['year']} {'' if m['scope'] == 'all' else where(m) + ' '}das Thema nennen: {state}.",
            f"How the annual reports {m['year']} {'' if m['scope'] == 'all' else where(m) + ' '}name the topic: {state}.")
    doc.page(f'{art("theme:" + str(t["id"]), 0)}<div class="veil"></div><div class="wordmark">Open Company Facts</div><div class="opener"><p class="kicker">{L("Themensteckbrief", "Topic profile")} · {esc(scope_title(m))} {m["year"]}</p>'
             f'<h1>{esc(capital(name(t)))}</h1><p class="lead">{sub}</p></div><div class="stamp"><span>{L("Themen aus Geschäftsberichten", "Topics from annual reports")}</span>'
             f'<span>{day(m["date"])}</span><span>{L(*NOTICE)}</span></div>', "bleed cover")


def profile_elsewhere(doc: TrendDoc) -> str:
    """For a profile: the other industries (or countries) where the topic rises significantly, as a paragraph. Pure."""
    m, t = doc.m, doc.m["theme"]
    el = m["elsewhere"].get(t["id"]) or []
    if not el:
        return ""
    return ("<h3>" + L("Anderswo", "Elsewhere") + "</h3><p>" + L("Signifikant steigend auch in: ", "Also rising significantly in: ") +
            listing([f"{esc(s['name'])} ({pts(net(s))})" for s in el[:8]]) + (L(f" und {len(el) - 8} weiteren", f" and {len(el) - 8} more") if len(el) > 8 else "") + ".</p>")


def render(m: dict) -> tuple[str, dict]:
    from app.report_pdf import html as H
    doc = TrendDoc(m)
    profile = m.get("theme") is not None
    if profile:
        profile_cover(doc)
        notice(doc)
        topic_page(doc, m["theme"], L("Themensteckbrief", "Topic profile"), "B", extra=profile_elsewhere(doc))
        method(doc, L("Methode", "Method"))
        appendix(doc)
        at = 0
    else:
        cover(doc)
        notice(doc)
        doc.page("", "text toc-page")
        at = len(doc.pages)
        glance(doc)
        largest(doc)
        watch(doc)
        megatrends(doc)
        topics(doc, "business")
        topics(doc, "reporting")
        fading(doc)
        elsewhere(doc)
        signals_chapter(doc)
        method(doc)
        appendix(doc)
    items = "".join(f'<li class="l{lv}"><a href="#p{n}">{esc(t)}</a><i></i><span>{n}</span></li>' for lv, t, n in sorted(doc.toc, key=lambda x: (x[2], x[0])) if n != at)
    if at:
        doc.pages[at - 1]["body"] = f'<p class="kicker">{L("Orientierung", "Orientation")}</p><h2>{L("Inhalt", "Contents")}</h2><ul class="toc{" tight" if len(doc.toc) > 34 else ""}">{items}</ul>'
    parts = list(dict.fromkeys(x.get("part") or "" for x in doc.pages))
    title = (f'{L("Themensteckbrief", "Topic profile")} {scope_title(m)} {m["year"]}' if profile else
             f'{L("Trendreport", "Trend report")} {scope_title(m)} {m["year"]}')
    out = []
    for i, pg in enumerate(doc.pages, start=1):
        foot = "" if "bleed" in pg["cls"] else f'<footer><span>{esc(title)} · {day(m["date"])}</span><span>{L(*NOTICE)}</span><span>{i}</span></footer>'
        out.append(f'<section class="page {pg["cls"]}" id="p{i}" data-part="{parts.index(pg.get("part") or "") if pg.get("part") else ""}"><div class="body">{pg["body"]}</div>{foot}</section>')
    css = (H.CSS + CSS + SCHEME_CSS).replace("FONTS/", H.FONTS.resolve().as_uri() + "/")
    html = f'<!doctype html><html lang="{L("de", "en")}"><head><meta charset="utf-8"><title>{esc(title)}</title><style>{css}</style></head><body>{"".join(out)}</body></html>'
    return html, {"pages": len(doc.pages), "toc": [[lv, t, n] for lv, t, n in doc.toc]}


CSS = """
.toc.tight li{padding:1mm 0}
.grid td:not(:first-child),.grid th:not(:first-child){text-align:center;padding-left:.4mm;padding-right:.4mm}.grid td:last-child{font-weight:600}
.rank td:nth-child(2),.rank th:nth-child(2){text-align:left!important}.rank td:first-child{width:6mm;color:#5f6f7a}
.body li a,.body p a{color:#1b5e6b;text-decoration:none;font-size:8.4pt;white-space:nowrap}
"""


# ───────────────────────── data ─────────────────────────

def scope_name(conn, scope: str) -> tuple[str, str]:
    """(name in the report language, level). Sector names in German come from the company report's own sector words."""
    if scope == "all":
        return L("Alle Unternehmen", "All companies"), "all"
    if scope.startswith("c:"):
        r = conn.execute("select name from countries where alpha_2 = %s", (scope[2:],)).fetchone()
        if not r:
            raise ValueError(f"unknown scope {scope}")
        return r["name"], "country"
    r = conn.execute("select name, level from oics_nodes where code = %s", (scope,)).fetchone()
    if not r:
        raise ValueError(f"unknown scope {scope}")
    from app.report_pdf.html import SECTORS
    from app.report_pdf.lang import T
    nm = T(SECTORS[scope]) if r["level"] == "sector" and scope in SECTORS else r["name"]
    return nm, r["level"]


def latest_year(conn, scope: str) -> int | None:
    from app.trends import latest_year as newest
    return newest(conn, scope)


def _has(conn, table: str, col: str | None = None) -> bool:
    if col is None:
        return bool(conn.execute("select to_regclass(%s) t", (table,)).fetchone()["t"])
    return bool(conn.execute("select 1 from information_schema.columns where table_schema = 'public' and table_name = %s and column_name = %s",
                             (table, col)).fetchone())


def gather(conn, scope: str, year: int | None = None, theme: int | None = None) -> dict:
    """The trend report of a scope and year; with theme, the profile of that one topic (rising or not)."""
    from app.report_pdf.data import filings_list
    from app.report_pdf.lang import foreign
    from app.report_pdf.themes import web_base
    from app.trends import ALPHA, MIN_NET, MIN_PANEL
    from app.trends.window import CATEGORY
    year = year or latest_year(conn, scope)
    if year is None:
        raise ValueError(f"no year with a panel of at least {MIN_PANEL} companies for {scope}")
    sname, level = scope_name(conn, scope)
    names = {r["code"]: r["name"] for r in conn.execute("select code, name from oics_nodes where level in ('sector', 'group')").fetchall()}
    names.update({f"c:{r['alpha_2']}": r["name"] for r in conn.execute("select alpha_2, name from countries").fetchall()})
    from app.report_pdf.html import SECTORS
    from app.report_pdf.lang import T
    nice = lambda code: T(SECTORS[code]) if code in SECTORS else names.get(code, code)  # noqa: E731
    parent = "t.parent" if _has(conn, "trend_themes", "parent") else "null::int"
    rows = [dict(r) for r in conn.execute(
        f"""select t.id, t.label, t.phrases, coalesce(t.lens, 'business') lens, t.signature, {parent} parent, t.computed_at,
                   n.name_en, n.name_de, n.summary_en, n.summary_de, n.model named_by, n.category,
                   s.companies, s.base, w.base_year, w.panel, w.panel_before, w.panel_now, w.gained, w.lost, w.expected, w.p_value,
                   w.q_value, w.co, w.q_binom, w.q_perm, w.clusters, w.stability, w.windows_agree, w.windows_tested, s.risk_share
            from trend_window w join trend_themes t on t.id = w.theme_id left join trend_names n on n.signature = t.signature
                 left join trend_stats s on s.theme_id = w.theme_id and s.scope = w.scope and s.year = w.year
            where w.scope = %s and w.year = %s""", (scope, year)).fetchall()]
    # chapters: rules and reporting duties apart from the rest (the kind or the segment the model gave the topic)
    for r in rows:
        r["lens"] = "reporting" if r["lens"] == "reporting" or r.get("category") == "regulation" else "business"
    label_of_ = {r["id"]: name(r) for r in rows}
    rising, fading_ = classify(rows, ALPHA, MIN_NET)
    up = {t["id"] for t in rising}
    if theme is not None:
        one = next((r for r in rows if r["id"] == theme), None)
        if one is None:
            raise ValueError(f"topic {theme} has no comparison in {scope} {year}")
        one["rising"], one["fading"] = one["id"] in up, any(f["id"] == theme for f in fading_)
        up |= {theme}
    for t in rising + ([one] if theme is not None else []):
        t["co_names"] = [label_of_[c] for c in (t.get("co") or []) if c in up]
    watch = watch_list(rows, rising, MIN_NET)
    panel = conn.execute("""select max(w.panel) p, max(w.base_year) by_,
                                   (select max(base) from trend_stats s where s.scope = %s and s.year = %s) b
                            from trend_window w where w.scope = %s and w.year = %s""", (scope, year, scope, year)).fetchone()
    computed = max((r["computed_at"] for r in rows), default=None)
    prefix = "%" if scope == "all" else scope[2:] if level == "country" else scope + "%"
    col = "coalesce(c.country_code, '')" if level == "country" else "coalesce(c.oics_code, '')"   # which companies are in scope
    m = {"scope": scope, "scope_name": sname, "level": level, "year": year, "base_year": panel["by_"], "panel": panel["p"], "base": panel["b"], "tested": len(rows),
         "rising": rising, "fading": fading_, "watch": watch, "alpha": ALPHA, "min_net": MIN_NET, "min_panel": MIN_PANEL, "date": date.today().isoformat(),
         "computed_at": computed.date().isoformat() if computed else None, "web": web_base(), "details": {}, "signals": {}, "elsewhere": {},
         "theme": one if theme is not None else None}

    # segments (the radar's): every named topic of a segment, the rising ones in this scope
    members: dict[str, list[int]] = {}
    for r in rows:
        if r.get("category"):
            members.setdefault(r["category"], []).append(r["id"])
    segs = [{"id": k, "label": en, "name_en": en, "name_de": de, "phrases": [], "members": members.get(k, []), "size": len(members.get(k, []))}
            for k, (de, en) in CATEGORY.items()]
    m["megatrends"] = rank_megatrends(segs, {t["id"]: t for t in rising})

    detail = [one] if theme is not None else by_lens(rising, "business")[:DETAIL["business"]] + by_lens(rising, "reporting")[:DETAIL["reporting"]]
    ids = [t["id"] for t in detail]
    all_ids = ids if theme is not None else [t["id"] for t in rising]
    if ids:
        series: dict[int, list] = {}
        for r in conn.execute("""select theme_id, year, companies, base, panel, panel_before, panel_now from trend_stats
                                 where theme_id = any(%s) and scope = %s order by year""", (ids, scope)).fetchall():
            series.setdefault(r["theme_id"], []).append(dict(r))
        sub: dict[int, list] = {}
        if level in ("all", "sector"):
            for r in conn.execute("""select w.theme_id, w.scope, s.companies, s.base, w.panel, w.panel_now, w.gained, w.lost, w.expected, w.q_value
                                     from trend_window w left join trend_stats s on s.theme_id = w.theme_id and s.scope = w.scope and s.year = w.year
                                     where w.theme_id = any(%s) and w.year = %s and length(w.scope) = %s and w.scope like %s""",
                                  (ids, year, 2 if scope == "all" else 5, prefix)).fetchall():
                sub.setdefault(r["theme_id"], []).append({**dict(r), "name": nice(r["scope"])})
        quotes: dict[int, list] = {}
        for r in conn.execute(
                """select * from (select m.theme_id, m.company_id::text company_id, c.name, m.filing_id::text filing_id, m.page, m.at, m.phrase,
                                         m.snippet, m.closeness,
                                         row_number() over (partition by m.theme_id order by m.closeness desc nulls last, m.passages desc) k
                                  from trend_mentions m join companies c on c.id = m.company_id
                                  where m.theme_id = any(%s) and m.year = %s and """ + col + """ like %s) q where k <= 40""",
                (ids, year, prefix)).fetchall():
            quotes.setdefault(r["theme_id"], []).append(dict(r))
        # the panel: companies in scope counted in this year and the base year (a company-year in the corpus names at least
        # one topic; this gives the same panel as trend_window)
        pan = {r["id"]: dict(r) for r in conn.execute(
            """with p as (select m.company_id from trend_mentions m where m.year in (%s, %s) group by 1 having count(distinct m.year) = 2)
               select c.id::text id, c.name,
                      mm.value / case when mm.currency = 'EUR' then 1 else (select x.rate::float from fx_rates x where x.base = 'EUR' and x.currency = mm.currency
                                                                             order by x.day desc limit 1) end mcap
               from companies c join p on p.company_id = c.id
               left join market_metrics mm on mm.company_id = c.id and mm.code = 'market_cap' and mm.value > 0
               where """ + col + """ like %s""",
            (year, m["base_year"], prefix)).fetchall()}
        named: dict[tuple[int, int], set] = {}
        for r in conn.execute("""select theme_id, year, company_id::text cid from trend_mentions
                                 where theme_id = any(%s) and year in (%s, %s) and company_id = any(%s::uuid[])""",
                              (ids, year, m["base_year"], list(pan))).fetchall():
            named.setdefault((r["theme_id"], r["year"]), set()).add(r["cid"])
        sized = by_size([c for c in pan.values() if c.get("mcap")])[:LARGEST]
        fids = set()
        for t in detail:
            now, before = named.get((t["id"], year), set()), named.get((t["id"], m["base_year"]), set())
            first = by_size([pan[c] for c in now - before])
            qs = choose_quotes(quotes.get(t["id"], []), QUOTES, foreign)
            fids |= {q["filing_id"] for q in qs}
            big = {"n": len(sized), "named": sum(c["id"] in now for c in sized), "absent": [c for c in sized if c["id"] not in now],
                   "present": [c for c in sized if c["id"] in now]} if len(sized) >= 5 else None
            comparable = sum((s.get("panel") or 0) >= MIN_PANEL for s in sub.get(t["id"], []))
            m["details"][t["id"]] = {"series": series.get(t["id"], []), "quotes": qs, "leaders": leaders(sub.get(t["id"], []), MIN_PANEL) if comparable >= 2 else [],
                                     "first": first[:NAMES], "first_n": len(first), "largest": big}
        m["largest"] = [{"name": c["name"], "mcap": c["mcap"], "names": [t["id"] for t in detail if c["id"] in named.get((t["id"], year), set())]} for c in sized]
        m["detail_ids"] = ids
        m["filings"] = filings_list(conn, "", fids)
        owner = {r["id"]: r["name"] for r in conn.execute(
            "select f.id::text id, c.name from filings f join companies c on c.id = f.company_id where f.id = any(%s::uuid[])", (list(fids),)).fetchall()} if fids else {}
        for fid, f in m["filings"].items():         # the company first: an annual report's title rarely names it
            if owner.get(fid) and owner[fid].lower() not in (f.get("title") or "").lower():
                f["title"] = f"{owner[fid]}: {f.get('title') or ''}"
    # the same topics elsewhere: other sectors (and for a group, its sibling groups) where they rise significantly
    if all_ids:
        if scope == "all":
            cond, args = "length(s.scope) = 2", ()
        elif level == "sector":
            cond, args = "length(s.scope) = 2 and s.scope <> %s", (scope,)
        elif level == "country":
            cond, args = "s.scope like 'c:%%' and s.scope <> %s", (scope,)
        else:
            cond, args = "((length(s.scope) = 2 and s.scope <> %s) or (length(s.scope) = 5 and s.scope like %s and s.scope <> %s))", (scope[:2], scope[:2] + "%", scope)
        for r in conn.execute(
                f"""select s.theme_id, s.scope, s.panel, s.gained, s.lost, s.expected from trend_window s
                    where s.theme_id = any(%s) and s.year = %s and s.panel >= %s and {cond}
                      and s.q_value < %s and s.gained - s.lost - coalesce(s.expected, 0) >= %s""",
                (all_ids, year, MIN_PANEL, *args, ALPHA, MIN_NET)).fetchall():
            m["elsewhere"].setdefault(r["theme_id"], []).append({**dict(r), "name": nice(r["scope"])})
        for v in m["elsewhere"].values():
            v.sort(key=lambda s: (-net(s), s["scope"]))
    m["signals"] = signals(conn, detail if theme is not None else rising)
    return m


def signals(conn, rising: list[dict]) -> dict[int, dict]:
    """Research and media counts and the hype phase per topic (app.trends.signals), when that table is filled. {} otherwise."""
    if not rising or not _has(conn, "trend_signal_phases"):
        return {}
    try:
        from app.trends.signals import MIN_HITS, topic_key
        ph = {r["theme_key"]: r for r in conn.execute("select theme_key, phase, metrics from trend_signal_phases").fetchall()}
    except Exception:  # noqa: BLE001 - another version of the signals tables: the report goes without them
        conn.rollback()
        return {}
    out = {}
    for t in rising:
        r = ph.get(topic_key(t))
        if r:
            mt = r["metrics"] or {}
            out[t["id"]] = {"phase": r["phase"], "research_n": mt.get("research_n"), "media_n": mt.get("media_n"), "min_hits": MIN_HITS}
    return out


def make(conn, printer, scope: str, options: dict, out_dir: Path) -> dict:
    from app.report_pdf import worker
    from app.report_pdf.lang import language
    t0 = time.monotonic()
    with language(options.get("language")):
        m = gather(conn, scope, options.get("year"), options.get("theme"))
        m["language"] = "en" if options.get("language") == "en" else "de"
        conn.rollback()
        doc, info = render(m)
        reading = worker._reading_test(doc, {**m, "company": {"slug": f"trends-{scope}"}})
    h = hashlib.sha256(doc.encode()).hexdigest()[:32]
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{h}.pdf"
    res = {"hash": h, "file": out.name, "type": "theme" if m.get("theme") else "trends", "pages": info["pages"], "scope": scope, "year": m["year"],
           "name": f'{name(m["theme"])} · {m["scope_name"]}' if m.get("theme") else m["scope_name"],
           "reading_test": reading, "data_s": round(time.monotonic() - t0, 2)}
    if out.exists():
        return {**res, "cached": True, "total_s": round(time.monotonic() - t0, 2)}
    pr = printer.print(doc, out)
    pr.pop("page_map", None)
    return {**res, "cached": False, **pr, "total_s": round(time.monotonic() - t0, 2)}

