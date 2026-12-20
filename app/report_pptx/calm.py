"""The standard deck: calm like the deck of 3 December 2026. One statement and one visual per slide, much white space, at most twenty
slides, German or English. Content that does not fit the limits goes to the notes or is left out; nothing is shrunk or packed.

The statements come from structured fields only (model of report_pdf.data.build, shared content object, findings), so both languages
show the same numbers. Quotes stay in the language of the report."""
from __future__ import annotations

import re
from pathlib import Path
from statistics import mean
from xml.sax.saxutils import escape

from lxml import etree
from pptx.enum.chart import XL_LABEL_POSITION
from pptx.util import Pt

from app.report_pptx import package, pictures
from app.report_pptx import template as T
from app.report_pptx.chapters import content, section
from app.report_pptx.deck import NB, THEME, Deck, normal
from app.report_pptx.slides import brief, moved
from app.report_pptx.texts import TEXT, Fmt, Tr

LIMIT = 20
SCN = ("down", "base", "up")
CHART = (T.M, 2.2, 7.1, 3.75)      # the one visual
SIDE = (8.75, 2.45, 3.88, 3.4)     # at most three short points
PARTS = ("p1", "p2", "p3", "p4", "p5", "p6")
CODE = {"de": "de-DE", "en": "en-GB"}


class Calm(Deck):
    def __init__(self, m: dict, pics: list[dict], lang: str = "de"):
        super().__init__(m, pics)
        self.lang, self.f = lang, Fmt(lang, self.cur)
        self.t = Tr(lang, m.get("labels"), self.base)
        self.quoted: dict[str, str] = {}
        if lang == "en":
            T.english(self.prs)

    # ── words ──
    def runs(self, para, text: str, size: float | None = None, colour: str | None = None, english=frozenset()) -> None:
        for j, part in enumerate(text.split("**")):
            if not part:
                continue
            r = para.add_run()
            r.text = part
            bare = re.sub("^[„“]|[“”]$", "", part).replace(NB, " ")
            r._r.get_or_add_rPr().set("lang", self.quoted.get(bare, CODE[self.lang]))
            if size:
                r.font.size = Pt(size)
            if j % 2:
                r.font.bold = True
            if colour:
                r.font.color.theme_color = THEME[colour]

    def source(self, key: str, text: str, url: str = "", page=None) -> str:
        n = next((i for i, s in enumerate(self.sources, 1) if s["key"] == key), 0)
        if not n:
            self.sources.append({"key": key, "text": text, "url": url, "pages": set()})
            n = len(self.sources)
        if page:
            self.sources[n - 1]["pages"].add(int(page))
        ref = f"[{n}]" + (f" S. {page}" if page else "")
        if ref not in self.refs:
            self.refs.append(ref)
        return f"[{n}] {text}" + (", " + self.t("page", p=page) if page else "")

    def filing(self, fid, page=None) -> str:
        f = (self.m.get("filings") or {}).get(fid or "")
        return self.source(fid, self.t("released", t=f["title"], d=self.f.day(f["released"])), f.get("url") or "", page) if f else ""

    def src_of(self, code: str, y: int) -> str:
        d = (self.m.get("src") or {}).get(code) or {}
        q = d.get(y) or d.get(str(y)) or {}
        return self.filing(q.get("filing_id"), q.get("page")) or self.t("derived")

    def book(self, text: str, label: str, source: str = "", value=None, path: str = "", calc: str = "") -> str:
        return super().book(text, label, source or self.t("own"), value, path, calc)

    def fig(self, code: str, y: int, short: bool = True) -> str:
        x = self.v(code, y)
        return self.book(self.f.money(x, short), self.t(f"l_{code}", y=y), self.src_of(code, y), x, f"v.{code}.{y}")

    def calc(self, value, f, label: str, formula: str, source: str = "") -> str:
        return self.book(f(value), label, source, value, "", formula)

    def price(self) -> str:
        p = self.m["price"]
        s = self.source("price", self.t("s_price", s=p["symbol"], p=p["provider"], d=self.f.day(p["date"])))
        return self.at("price.close", self.f.per, self.t("price_on", day=self.f.day(p["date"])), s)

    def at(self, path: str, f, label: str, source: str = "") -> str:
        from app.report_pptx.deck import look
        x = look(self.m, path)
        return self.book(f(x), label, source, x, path)

    # ── slides ──
    def finish(self) -> None:
        s, n = self.s, len(self.items)
        if s is None:
            return
        own = any(x["slide"] == n and x["source"] == self.t("own") for x in self.ledger)
        if any(x[0] == 22 for x in T.LAYOUTS[self.key]["ph"]) and (self.refs or own):
            by: dict[str, list[str]] = {}
            for r in self.refs:
                no, _, pg = r.partition(" S. ")
                by.setdefault(no, [])
                if pg and pg not in by[no]:
                    by[no].append(pg)
            parts = [k + (" " + self.t("page", p=", ".join(sorted(v, key=int))) if v else "") for k, v in sorted(by.items(), key=lambda q: int(q[0][1:-1]))]
            self.put(22, self.t("sources", x="; ".join(parts + ([self.t("own")] if own else []))), floor=9)
        seen = []
        for x in [x for x in self.ledger if x["slide"] == n]:
            t = self.t("n_line", l=x["label"], t=x["text"], s=x["source"]) + (self.t("n_calc", c=x["calc"]) if x["calc"] else "")
            if t not in seen:
                seen.append(t)
        s.notes_slide.notes_text_frame.text = "\n".join([*self.said, "", *([self.t("n_head"), *seen] if seen else [self.t("n_none")]), "", self.t("src_note"), self.t("notice") + "."]).strip()
        for st in list(s.shapes._spTree.iter(f"{{{T.P}}}style")):
            st.getparent().remove(st)
        for ph in list(s.placeholders):
            el = ph._element
            if ph.placeholder_format.idx not in (11, 12) and el.tag.endswith("}sp") and not ph.text_frame.text.strip():
                el.getparent().remove(el)
        if T.LAYOUTS[self.key].get("foot"):
            text = escape(f"{self.name} · {self.f.day(self.m['date'])} · {self.t('notice')}")
            frag = etree.fromstring(f"<r {T.NS}>{T.foot(90, bool(T.LAYOUTS[self.key].get('dark')), text, False)}</r>")
            for el in list(frag):
                for q in el.iter(f"{{{T.A}}}rPr"):
                    q.set("lang", CODE[self.lang])
                s.shapes._spTree.append(el)
        if self.lang == "en":
            for e in s.shapes._spTree.iter(f"{{{T.P}}}cNvPr"):
                e.set("name", {"Tabelle": "Table", "Bild": "Picture", "Abdunkelung": "Veil"}.get(e.get("name"), T.EN.get(e.get("name"), e.get("name"))))
        self.s = None

    def picture(self) -> None:
        de = pictures.credit
        pictures.credit = lambda p: self.t("credit", a=p["author"] if len(p["author"]) <= 26 else p["author"][:25].rstrip() + "…", l=p["licence"])
        try:
            super().picture()
        finally:
            pictures.credit = de
        for e in self.s.shapes._spTree.iter(f"{{{T.P}}}cNvPr"):
            if (e.get("descr") or "").startswith("Symbolbild: "):
                e.set("descr", self.t("symbol", t=e.get("descr")[12:]))
        self.say(self.t("n_pic"))

    def points(self, *paras: str | None) -> None:
        self.put(21, [p for p in paras if p][:3], rect=SIDE)

    def one_chart(self, kind, cats, series, fmt, label, points=None, gap=60) -> None:
        """The one visual. The label of every point is text in the language of the deck: a number format would follow the PC instead."""
        gf = self.chart(kind, cats, series, fmt, label, idx=self.slot("chart"), rect=CHART, points=points, gap=gap, size=14)
        self.box(CHART[0], CHART[1] - .27, CHART[2], .27, label, 13, "accent6", floor=9, name="Einheit" if self.lang == "de" else "Unit")
        digits = len(fmt.split('"')[0].split(".")[1].strip()) if "." in fmt.split('"')[0] else 0
        for ser in gf.chart.plots[0].series:
            for i, v in enumerate(ser.values):
                if v is None:
                    continue
                lab = ser.points[i].data_label
                pos = lab.position
                tf = lab.text_frame
                tf.text = self.f.pct(v / 100, digits) if "%" in fmt else self.f.num(v, digits)
                r = tf.paragraphs[0].runs[0]
                r.font.size = Pt(14)
                r.font.color.theme_color = THEME["tx1"]
                lab.position = pos if pos is not None else XL_LABEL_POSITION.OUTSIDE_END

    def slot(self, kind: str) -> int | None:
        return self.free(kind, 20, 23)


# ── the slides ──

def grown(d: Calm) -> float | None:
    """Change of revenue to twelve months earlier: for the last four quarters the calculation gives it, else year against year."""
    b = d.base
    if not b:
        return None
    if d.t.month(b):
        return d.m.get("growth_now")
    return moved(d.v("revenue", b - 1), d.v("revenue", b))


def yearly(d: Calm, ys: list[int]) -> tuple[int, float] | None:
    """(first year, average growth a year) over full fiscal years only: four quarters overlap with the last year."""
    full = [y for y in ys if not d.t.month(y) and d.v("revenue", y)]
    return (full[0], (d.v("revenue", full[-1]) / d.v("revenue", full[0])) ** (1 / (full[-1] - full[0])) - 1) if len(full) >= 2 else None


def warnings(d: Calm) -> list[str]:
    """What the checks of the report found, in the language of the deck."""
    return list(dict.fromkeys(d.t(f"ck_{x['key']}" if f"ck_{x['key']}" in TEXT else "ck_other") for x in d.m.get("checks") or []))


def picture_slide(d: Calm, key: str, kick: str, head: str, sub: str, group: str) -> None:
    d.new(key, "", group)
    d.picture()
    d.put(14, kick)
    d.title(head)
    d.put(15, sub)
    d.close_up()


def cover(d: Calm) -> None:
    m, b, t = d.m, d.base, d.t
    g = grown(d)
    head = "plain" if g is None or m["type"] == "financial" else "up" if g >= .005 else "flat" if g > -.005 else "down"
    d.new("cover")
    d.picture()
    d.put(14, t(head))
    d.title(d.name)
    if head == "plain":
        d.put(15, t("cover_plain"))
    else:
        x = d.calc(abs(g), d.f.pct, t("l_change", y=b), t("c_yoy"), d.src_of("revenue", b))
        key = ("cover_more" if g >= 0 else "cover_less") + ("_l" if t.month(b) else "")
        d.put(15, t(key, rev=d.fig("revenue", b), g=x, **({"m": t.month(b)} if t.month(b) else {"y": b})) + (t("cover_ask") if m["type"] == "full" else ""))
    d.put(16, [t(f"kind_{m['type']}"), t("cover_foot", day=d.f.day(m["date"]), notice=t("notice"))], floor=10)
    d.close_up()


def agenda(d: Calm) -> None:
    d.new("free")
    d.put(14, d.t("agenda_k"))
    d.title(d.t("agenda_h"))
    d.s = None      # finished by fill_agenda


def fill_agenda(d: Calm) -> None:
    it, real = d.items[1], d.items
    d.s, d.key, d.refs = it["slide"], "free", []
    d.items = real[:2]
    rows = [(i, p, next((n for n, x in enumerate(real, 1) if x["group"] == p), None)) for i, p in enumerate(PARTS, 1)]
    for pos, (i, p, n) in enumerate(rows):
        y = 2.25 + pos * .62
        a = d.box(T.M, y, .6, .4, str(i) if i < 6 else "+", 22, "accent2", head=True, name=f"Seite Teil {i}")
        b = d.box(T.M + .7, y + .03, 6.0, .38, d.t(p), 20, "tx1", floor=14, name=f"Inhalt {i}")
        c = d.box(T.M + 6.9, y + .03, .6, .38, str(n or "–"), 20, "accent6", align="r", name=f"Seite {n}")
        for bx in (a, b, c) if n else ():
            d.link(bx.text_frame.paragraphs[0].runs[0], real[n - 1]["slide"])
    d.said = [d.t("agenda_n")]
    d.finish()
    d.items = real


def key_statement(d: Calm) -> None:
    m, b, t = d.m, d.base, d.t
    d.new("statement", "", "p1")
    d.put(14, t("key_k"))
    cols: list[tuple[str, str, bool]] = []
    foot = t("key_short_t")
    day = d.f.day(m["price"]["date"]) if m["price"] else ""
    if m["type"] == "full":
        it, ks = m["scenarios"]["items"], [k for k in SCN if m["scenarios"]["items"][k]["per_share"] is not None]
        base = it["base"]["per_share"]
        got = sorted((it[k]["per_share"], k) for k in ks)
        lo, hi = (d.at(f"scenarios.items.{got[i][1]}.per_share", lambda q: d.f.per(q, 1), t("l_value", x=t(got[i][1] + "_"))) for i in (0, -1))
        foot = t("key_range", a=lo, b=hi)
        if m.get("gap"):
            dev = base / m["price"]["close"] - 1
            d.title(t("key_below" if dev <= -.2 else "key_above" if dev >= .2 else "key_near"))
            cols = [(d.price(), t("price_on", day=day), False), (d.at("scenarios.items.base.per_share", d.f.per, t("ours")), t("ours"), True),
                    (d.calc(dev, lambda x: ("+" if x > 0 else "") + d.f.pct(x, 0), t("gap_to"), t("c_dev")), t("gap_to"), False)]
        else:
            d.title(t("key_noprice"))
            cols = [(d.at(f"scenarios.items.{k}.per_share", d.f.per, t("l_value", x=t(k + "_"))), t(k + "_"), k == "base") for k in ks]
    elif m["type"] == "financial":
        d.title(t("key_fin"))
        e, rs = m.get("equity_value") or {}, m.get("ratios") or []
        if rs and rs[-1].get("roe") is not None:
            cols.append((d.at(f"ratios.{len(rs) - 1}.roe", d.f.pct, t("roe_y", y=rs[-1]["year"]), d.src_of("equity_parent", rs[-1]["year"])), t("roe_y", y=rs[-1]["year"]), False))
        if m["price"]:
            cols.append((d.price(), t("price_on", day=day), False))
        if e.get("items") and e["items"]["base"].get("idw"):
            cols.append((d.at("equity_value.items.base.idw", d.f.per, t("ours")), t("ours"), True))
        foot = t("key_fin_t")
    else:
        d.title(t("key_short" if b else "key_none"))
        for code, lab in (("revenue", "rev_y"), ("net_income_parent", "ni_y")):
            if b and d.v(code, b) is not None:
                cols.append((d.fig(code, b), t(lab, y=b), False))
        if m["price"]:
            cols.append((d.price(), t("price_on", day=day), False))
    for k, (big, small, gold) in enumerate(cols[:3]):
        d.number(T.M + k * 4.05, 3.2, 3.75, big, small, "accent4" if gold else "bg1", 46, "accent3", 16)
    d.put(21, foot, rect=(T.M, 5.4, 10.4, .8))
    for g in gaps(d):
        d.say(t("gap_note", x=g))


def gaps(d: Calm) -> list[str]:
    m, t = d.m, d.t
    out = [t(f"x_{q}") if f"x_{q}" in TEXT else t("x_other") for q in m.get("missing") or []]
    if m["type"] == "full":
        out += [t("x_net_debt")] if m.get("net_debt") is None else []
        out += [t("x_outlook")] if not m.get("outlook") and not guidance(d, quiet=True) else []
        out += [t("x_non_operating")] if "non_operating" in m["limits"] else []
    return list(dict.fromkeys([*out, t("x_news"), *([] if content(m) else [t("x_content")])]))


def _show(d: Calm, h: dict, x: float) -> str:
    return d.t("times", x=d.f.num(x)) if h["measure"] in ("cash_conversion", "net_debt_ebitda") else d.f.pct(x)


def _line(d: Calm, h: dict) -> str:
    if h.get("threshold") is None or f"h_{h['measure']}" not in TEXT:
        return d.t("h_guidance")
    neg = h["measure"] == "growth" and h["threshold"] < 0
    if h["measure"] == "cash_conversion":
        if abs(h["threshold"] - 1) < .005:
            return d.t("h_cash_full")
        return d.t("h_cash_conversion", x=d.book(d.f.pct(h["threshold"], 0), d.t("m_cash_conversion"), "", h["threshold"]))
    s = _show(d, h, abs(h["threshold"]) if neg else h["threshold"])
    return d.t("h_growth_neg" if neg else f"h_{h['measure']}", x=d.book(s, d.t(f"m_{h['measure']}"), "", h["threshold"]))


def hyps(d: Calm) -> list[dict]:
    """Up to four; the testable ones first, in their own order."""
    hs = (content(d.m) or {}).get("hypotheses") or []
    keep = sorted(hs, key=lambda h: (h["status"] == "not_testable", hs.index(h)))[:4]
    return sorted(keep, key=hs.index)


def hypotheses(d: Calm) -> None:
    hs, t = hyps(d), d.t
    if not hs:
        d.say(t("gap_note", x=t("x_content")))
        return
    d.new("free", "", "p1")
    d.put(14, t("hyp_k"))
    d.title(t("hyp_h4" if len(hs) > 3 else "hyp_h3"))
    for i, h in enumerate(hs):
        y = 2.35 + i * .82
        d.book(h["id"], h["id"])
        d.box(T.M, y, .8, .45, h["id"], 22, "accent2", head=True, floor=14, name=f"Nummer {h['id']}" if d.lang == "de" else f"Number {h['id']}")
        d.box(T.M + .95, y + .02, 8.4, .42, _line(d, h), 20, "tx1", floor=14, name=f"Annahme {h['id']}" if d.lang == "de" else f"Assumption {h['id']}")
        if h.get("threshold") is not None:
            yr = re.findall(r"\d{4}", str(h.get("horizon")))
            last = _show(d, h, h["last"]) if h.get("last") is not None else t("na")
            d.say(t("hyp_note", id=h["id"], m=t(f"m_{h['measure']}"), op=t("op_le" if h.get("op") == "<=" else "op_ge"), x=_show(d, h, h["threshold"]), h=t("until", a=yr[0], b=yr[-1]) if yr else t("na"), last=last))
    d.say(t("hyp_rule"))


SECTIONS = ("earning", "outlook", "market", "strategy", "business", "risks", "swot")


def best_quotes(d: Calm) -> list[tuple[str, dict, str]]:
    """Up to two complete original sentences of 6 to 32 words from different topics, the deck's own language first."""
    c, got = content(d.m), []
    for rank, key in enumerate(SECTIONS):
        for b in (section(c, 2, key) or {}).get("blocks", []) if c else []:
            for q in b.get("items", []) if b["kind"] == "quotes" else []:
                s = re.sub(r"\s+", " ", q["text"]).strip()
                src = next((x for x in c["sources"] for r in (q.get("refs") or [])[:1] if x["id"] == r.get("s")), None)
                if q.get("kind") == "quote" and src and src["key"] in (d.m.get("filings") or {}) and 6 <= len(s.split()) <= 32 and re.match(r"[A-ZÄÖÜ]", s) and re.search(r"[.!]$", s) and not re.search(r"\b(such|these|this|herein|diese[rsm]?|solche)\b", s, re.I):
                    got.append(((q.get("lang") or "en") != d.lang, rank, abs(len(s.split()) - 14), key, q, s))
    out: list[tuple[str, dict, str]] = []
    for *_, key, q, s in sorted(got, key=lambda g: g[:3]):
        if len(out) < 2 and all(key != k and s != x for k, _, x in out):
            out.append((key, q, s))
    return out


def qualitative(d: Calm) -> None:
    qs, t = best_quotes(d), d.t
    picture_slide(d, "divider", t("part2"), t("div2"), t("div2_t" if qs else "div2_no"), "p2")
    if not qs:
        return
    two = len(qs) > 1
    d.new("free", "", "p2")
    d.put(14, t("p2"))
    d.title(t("q_two") if two else t(f"q_{qs[0][0]}"))
    for i, (key, item, s) in enumerate(qs):
        r = item["refs"][0]
        src = next(x for x in content(d.m)["sources"] if x["id"] == r["s"])
        ref = d.filing(src["key"], r.get("p"))
        d.quoted[s] = {"en": "en-US", "de": "de-DE"}.get(item.get("lang") or "en", "en-US")
        d.book(s, t(f"q_{key}"), ref)
        title = d.m["filings"][src["key"]]["title"]
        line = t("q_src", t=title, p=r["p"]) if r.get("p") else t("q_src0", t=title)
        d.book(line, t("src_s"), ref)
        quote = f"„{s}“" if d.lang == "de" else f"“{s}”"
        y = 2.15 + i * 2.1
        if two:
            d.box(T.M, y, 9.8, .34, t(f"q_{key}"), 16, "accent2", bold=True, floor=12)
            d.box(T.M, y + .38, 9.8, 1.2, quote, 22, "accent1", head=True, floor=15)
            d.box(T.M, y + 1.6, 9.8, .3, line, 12, "accent6", floor=9)
        else:
            d.box(T.M, 2.5, 9.6, 2.3, quote, 30, "accent1", head=True, floor=18)
            d.box(T.M, 5.05, 9.6, .35, line, 14, "accent6", floor=10)
    d.say(t("q_note"))


def growth(d: Calm) -> None:
    m, b, t = d.m, d.base, d.t
    ys = [y for y in (m["years"] or [])[-7:] if d.v("revenue", y)] if b else []
    if m["type"] == "financial" or len(ys) < 3:
        return
    r = {y: d.v("revenue", y) for y in ys}
    g = grown(d) or 0.0
    d.new("chart", "", "p3")
    d.put(14, t("growth_k"))
    now = d.fig("revenue", b)
    if abs(g) < .005:
        d.title(t("g_flat", x=now))
    else:
        d.title(t("g_up" if g > 0 else "g_down", g=d.calc(abs(g), d.f.pct, t("l_change", y=b), t("c_yoy")), x=now))
    for y in ys:
        d.fig("revenue", y, False)
    k, u = d.f.unit(max(r.values()))
    d.one_chart("column", [d.t.axis(y) for y in ys], [(f"{t('revenue')}, {u}", [r[y] / k for y in ys], "accent3")], "#,##0", f"{t('revenue')}, {u}", points={len(ys) - 1: "accent1"})
    ups = sum(r[a] < r[c] for a, c in zip(ys, ys[1:]))
    avg = yearly(d, ys) or (ys[0], g)
    d.points(t("g1", g=d.calc(avg[1], d.f.pct, t("l_avg"), t("c_cagr")), y=avg[0]), t("g2", a=d.calc(ups, str, t("l_count"), t("l_count")), b=d.calc(len(ys) - 1, str, t("l_count"), t("l_count"))))
    d.say(f"{t('revenue')}, {u}")


def profit(d: Calm) -> None:
    m, b, t = d.m, d.base, d.t
    if m["type"] == "financial" or not b:
        return
    code = "ebit" if d.v("ebit", b) is not None else "profit_before_tax"
    ys = [y for y in m["years"][-6:] if d.v(code, y) is not None and d.v("revenue", y)]
    if len(ys) < 3 or ys[-1] != b:
        return
    mg = {y: d.v(code, y) / d.v("revenue", y) for y in ys}
    d.new("chart", "", "p3")
    d.put(14, t("profit_k"))
    for y in ys:
        d.calc(mg[y], d.f.pct, t("l_margin", y=y), t("c_div"), d.src_of(code, y))
    key = ("pr_h" if code == "ebit" else "pr_hb") + ("" if mg[b] >= 0 else "0")
    x = d.calc(abs(mg[b]) * 100, lambda q: d.f.per(q, 1), t("l_margin", y=b), t("c_per100"))
    d.title(t(key, c=d.cur, x=x))
    d.one_chart("line", [d.t.axis(y) for y in ys], [(t("margin"), [mg[y] * 100 for y in ys], "accent2")], '0.0" %"' if d.lang == "de" else '0.0"%"', t("margin"))
    low = min(mg, key=mg.get)
    before = [mg[y] for y in ys[:-1]]
    d.points(t("pr1", x=d.calc(mg[low], d.f.pct, t("l_margin", y=low), t("c_div")), y=low), t("pr2", x=d.calc(mean(before), d.f.pct, t("l_avg"), t("l_avg"))))


def cash(d: Calm) -> None:
    m, b, t = d.m, d.base, d.t
    ys = [y for y in (m["years"] or [])[-6:] if d.v("operating_cash_flow", y) is not None] if b else []
    if m["type"] == "financial" or len(ys) < 2 or ys[-1] != b:
        return
    o = d.v("operating_cash_flow", b)
    d.new("chart", "", "p3")
    d.put(14, t("cash_k"))
    d.title(t("c_h" if o >= 0 else "c_h0", x=d.calc(abs(o), d.f.money, t("l_operating_cash_flow", y=b), t("cash"), d.src_of("operating_cash_flow", b)), y=b))
    for y in ys:
        d.fig("operating_cash_flow", y, False)
    k, u = d.f.unit(max(abs(d.v("operating_cash_flow", y)) for y in ys))
    d.one_chart("column", [d.t.axis(y) for y in ys], [(f"{t('cash')}, {u}", [d.v("operating_cash_flow", y) / k for y in ys], "accent3")], "#,##0", f"{t('cash')}, {u}", points={len(ys) - 1: "accent1"})
    cx, dv, eq, ta = (d.v(c, b) for c in ("capex", "dividends_paid", "equity_parent", "total_assets"))
    p = []
    if cx is not None:
        p.append(t("c1" if o >= cx else "c1n", x=d.calc(abs(o - cx), d.f.money, t("l_rest"), t("c_sub"), d.src_of("capex", b))))
    if dv:
        p.append(t("c2", x=d.fig("dividends_paid", b)))
    if eq is not None and ta:
        p.append(t("c3", x=d.calc(eq / ta, lambda q: d.f.pct(q, 0), t("m_equity_ratio"), t("c_eq"), d.src_of("equity_parent", b))))
    d.points(*p)
    d.say(f"{t('cash')}, {u}")


def roe(d: Calm) -> None:
    m, t = d.m, d.t
    rs = [(i, r) for i, r in enumerate(m.get("ratios") or []) if r.get("roe") is not None]
    if m["type"] != "financial" or len(rs) < 2:
        return
    i, last = rs[-1]
    d.new("chart", "", "p3")
    d.put(14, t("roe_k"))
    for j, r in rs:
        d.at(f"ratios.{j}.roe", d.f.pct, t("roe_y", y=r["year"]), d.src_of("net_income_parent", r["year"]))
    d.title(t("roe_h" if last["roe"] >= 0 else "roe_h0", c=d.cur, x=d.calc(abs(last["roe"]) * 100, lambda q: d.f.per(q, 1), t("roe_y", y=last["year"]), t("c_per100"))))
    d.one_chart("column", [d.t.axis(r["year"]) for _, r in rs], [(t("m_roe"), [r["roe"] * 100 for _, r in rs], "accent3")], '0.0" %"' if d.lang == "de" else '0.0"%"', t("m_roe"), points={len(rs) - 1: "accent1"})
    d.points(*[t(k, y=last["year"], x=d.fig(c, last["year"])) for k, c in (("roe1", "net_income_parent"), ("roe2", "equity_parent")) if d.v(c, last["year"]) is not None])


def peers(d: Calm) -> None:
    m, b, t = d.m, d.base, d.t
    pe, where = (m["peers"], "peers") if m.get("peers") else ((m.get("equity_value") or {}).get("peers"), "equity_value.peers")
    rows = [(i, r) for i, r in enumerate((pe or {}).get("rows") or []) if r.get("pe") and 0 < r["pe"] < 150]
    ni = d.v("net_income_parent", b) if b else None
    agg = ((pe or {}).get("agg") or {}).get("pe")
    if len(rows) < 4 or not agg or not m["price"] or not m["shares"] or not ni or ni <= 0:
        return
    own = ((m.get("now") or {}).get("pe") or {}).get("value") if m.get("now") else m["price"]["close"] * m["shares"] / ni
    if not own:
        return
    rows = sorted(rows, key=lambda x: abs(x[1]["pe"] - agg["median"]))[:6]      # the six closest to the middle keep the picture calm
    d.new("chart", "", "p3")
    d.put(14, t("peer_k"))
    src = d.source("peers", t("s_peers"))
    d.price()
    a = d.at("now.pe.value", d.f.num, t("pe"), d.src_of("net_income_parent", b)) if m.get("now") else d.calc(own, d.f.num, t("pe"), t("c_pe"), d.src_of("net_income_parent", b))
    md = d.at(f"{where}.agg.pe.median", d.f.num, t("pe"), src)
    d.title(t("pe_h", a=a, b=md))
    for i, r in rows:
        d.at(f"{where}.rows.{i}.pe", d.f.num, t("l_peer", x=r["name"], y=r["year"]), src)
    bars = sorted([*((brief(r["name"]), r["pe"], False) for _, r in rows), (brief(d.name), own, True)], key=lambda q: q[1])
    d.one_chart("bar", [q[0] for q in bars], [(t("pe"), [q[1] for q in bars], "accent3")], "0.0", t("pe"), points={i: "accent2" for i, q in enumerate(bars) if q[2]}, gap=50)
    d.points(t("pe1", x=md, n=d.at(f"{where}.agg.pe.n", str, t("l_count"), src)), t("pe2"))
    d.say(t("pe"), t("pe_note"))


GUIDE = re.compile(r"(?:revenue|sales|umsatz)\D{0,60}?(?:growth|wachstum|increase|rise|steig)\w*\D{0,40}?(\d+(?:[.,]\d+)?)\s?%\s*(?:and|to|und|bis|-|–)\s*(\d+(?:[.,]\d+)?)\s?%", re.I)


def guidance(d: Calm, quiet: bool = False) -> dict | None:
    """Stated revenue guidance for the first plan year: stored value first, else a sentence of the report that names the year."""
    m, b, c = d.m, d.base, content(d.m)
    o = m.get("outlook")
    if quiet and o:
        return o
    if o and o.get("kind") == "guidance":
        return {"low": o["low"], "high": o["high"], "text": o.get("text") or "", "ref": d.filing(o.get("filing_id"), o.get("page")), "cmp": False}
    for h in (c or {}).get("hypotheses", []):
        for e in h["evidence_for"] + h["evidence_against"]:
            g = GUIDE.search(e["text"])
            if b and g and str((m.get("fy_base") or b) + 1) in e["text"]:
                r = (e.get("refs") or [{}])[0]
                src = next((x for x in c["sources"] if x["id"] == r.get("s")), None)
                lo, hi = (float(x.replace(",", ".")) / 100 for x in g.groups())
                return {"low": lo, "high": hi, "text": e["text"], "ref": d.filing(src["key"], r.get("p")) if src and not quiet else "", "cmp": bool(re.search("comparable|vergleichbar|organic|organisch", e["text"], re.I))}
    return None


def plan(d: Calm) -> None:
    m, b, t = d.m, d.base, d.t
    pl = (content(m) or {}).get("plan") or {}
    if not pl.get("available"):
        return
    rows = [(i, r) for i, r in enumerate(pl["rows"]) if r["phase"] == "Planung"]
    eq = pl["kind"] == "equity"
    code, start = ("equity_close", d.v("equity_parent", b)) if eq else ("revenue", d.v("revenue", b))
    if not rows or start is None or any(r.get(code) is None for _, r in rows):
        return
    d.new("chart", "", "p4")
    d.put(14, t("plan_k"))
    lab, y1 = t("pl_eq" if eq else "pl_rev"), rows[-1][1]["year"]
    d.fig("equity_parent" if eq else "revenue", b, False)
    for i, r in rows:
        d.at(f"content.plan.rows.{i}.{code}", lambda q: d.f.money(q, False), f"{lab} {r['year']}")
    end = rows[-1][1][code]
    d.title(t(("pl_eq_h" if end >= start else "pl_eq_h0") if eq else "pl_up" if end >= start else "pl_down", y=y1, x=d.at(f"content.plan.rows.{rows[-1][0]}.{code}", d.f.money, f"{lab} {y1}")))
    vals = [start, *(r[code] for _, r in rows)]
    k, u = d.f.unit(max(vals))
    d.one_chart("column", [d.t.axis(b), *(d.t.axis(r["year"]) for _, r in rows)], [(f"{lab}, {u}", [v / k for v in vals], "accent3")], "#,##0", f"{lab}, {u}", points={0: "accent1"})
    p = []
    if eq:
        if rows[0][1].get("roe") is not None:
            p.append(t("pl_q", x=d.at(f"content.plan.rows.{rows[0][0]}.roe", d.f.pct, t("m_roe"))))
    else:
        g0 = rows[0][1]["growth"]
        p.append(t("pl1", x=d.at(f"content.plan.rows.{rows[0][0]}.growth", d.f.pct, t("l_driver", x=t("growth_k")))))
        if rows[0][1].get("ebit") is not None:
            p.append(t("pl2", x=d.calc(rows[0][1]["ebit"] / rows[0][1]["revenue"], d.f.pct, t("l_driver", x=t("margin")), t("c_div"))))
        q = guidance(d)
        if q and (g0 < q["low"] - .0025 or g0 > q["high"] + .0025):      # a clash is shown, not hidden
            p.append(t("clash", y=(m.get("fy_base") or b) + 1, a=d.book(d.f.pct(q["low"]), t("l_guid"), q["ref"], q["low"]), b=d.book(d.f.pct(q["high"]), t("l_guid"), q["ref"], q["high"])))
            d.say(t("clash_note", t=q["text"]), *([t("clash_cmp")] if q["cmp"] else []))
    d.points(*p)
    d.say(f"{lab}, {u}", t("plan_note"))


def capital(d: Calm, br: dict, bt: dict, faub: dict | None) -> None:
    k = {"bbk_bund": "s_bbk", "ust_par": "s_ust"}.get(br.get("curve"), "s_curve")
    d.source("curve", d.t(k, d=d.f.day(br["to"]), c=d.cur), br.get("url") or "")
    d.source("beta", d.t("s_beta", n=bt["n"]) if bt.get("source") == "own" else d.t("s_beta2"))
    if faub:
        d.source("faub", d.t("s_faub", d=d.f.day(faub["from"])), faub["url"])


def value(d: Calm) -> None:
    m, t = d.m, d.t
    if m["type"] != "full":
        return
    d.new("table", "", "p4")
    d.put(14, t("val_k"))
    d.title(t("val_h", x=d.at("scenarios.items.base.per_share", d.f.per, t("ours"))))
    capital(d, m["base_rate"], m["beta"], m.get("faub"))
    d.source("idw", t("s_idw"), (m.get("idw_s1") or {}).get("url") or "")
    d.source("tax", t("s_tax"))
    p = "scenarios.items.base."
    rows = [[t(k), d.at(p + path, f, t("l_driver", x=t(k)))] for k, path, f in (("v_g0", "drivers.g0", d.f.pct), ("v_margin", "drivers.margin", d.f.pct), ("v_growth", "drivers.growth", d.f.pct), ("v_k", "k", lambda q: d.f.pct(q, 2)), ("v_eq", "equity_value", d.f.money))]
    d.table([t("val_c1"), t("val_c2")], rows, [4.7, 2.2], rect=(T.M, 2.3, 7.1, 3.3), size=16, strong={4}, pad=.09)
    v = m["value"]
    d.points(t("val1"), t("val2", x=d.at("value.terminal.share_of_value", lambda q: d.f.pct(q, 0), t("l_ratio", x=t("val_c1"))), y=v["rows"][-1]["year"]))
    x = m["scenarios"]["items"]["base"]["drivers"]
    d.say(t("val_note", idw="IDW S 1", a=d.f.pct(x["base_rate"], 2), b=d.f.rate(x["mrp"]), c=d.f.num(x["beta"], 2)))


def scenarios(d: Calm) -> None:
    m, t = d.m, d.t
    e = m.get("equity_value") or {}
    fin = m["type"] == "financial" and bool(e.get("items"))
    if m["type"] != "full" and not fin:
        return
    vals = {k: (e["items"][k].get("idw") if fin else m["scenarios"]["items"][k]["per_share"]) for k in SCN}
    ks = [k for k in SCN if vals[k] is not None]
    if not ks:
        return
    d.new("chart", "", "p4")
    d.put(14, t("sc_kf" if fin else "sc_k"))
    for k in ks:
        d.at(f"equity_value.items.{k}.idw" if fin else f"scenarios.items.{k}.per_share", lambda q: d.f.num(q, 2), t("l_value", x=t(k + "_")))
    xs, cats, pts = [vals[k] for k in ks], [t(k + "_") for k in ks], {ks.index("base"): "accent1"} if "base" in ks else {}
    if fin:
        capital(d, e["base_rate"], e["beta"], e.get("faub"))
    if m["price"]:
        p, pr = m["price"]["close"], d.price()
        d.title(t("sc_below" if max(xs) < p else "sc_above" if min(xs) > p else "sc_mid", x=pr))
        pts[len(xs)] = "accent2"
        xs, cats = [*xs, p], [*cats, t("price_")]
    else:
        d.title(t("sc_no"))
    d.one_chart("column", cats, [(t("per_share", c=d.cur), xs, "accent3")], "#,##0.00", t("per_share", c=d.cur), points=pts, gap=70)
    g, pt = m.get("gap") or {}, []
    if not fin and abs(g.get("deviation") or 0) >= .2:
        if g.get("implied_margin") is not None:
            pt.append(t("sc1", a=d.at("gap.implied_margin", d.f.pct, t("l_need")), b=d.at("scenarios.items.base.drivers.margin", d.f.pct, t("l_driver", x=t("margin")))))
        elif g.get("implied_k") is not None:
            pt.append(t("sc1k", a=d.at("gap.implied_k", d.f.pct, t("l_need")), b=d.at("gap.k", d.f.pct, t("l_driver", x=t("v_k")))))
    if fin:
        pt.append(t("sc_k1", x=d.at("equity_value.k_after", lambda q: d.f.pct(q, 2), t("v_k"))))
    order = [vals[k] for k in ks]
    pt.append(t("sc_odd") if len(ks) < 3 or order != sorted(order) else t("sc2"))
    d.points(*pt)
    for k in ks:
        if fin:
            d.say(t("sc_note_f", n=t(k + "_"), r=d.f.pct(e["items"][k]["roe"])))
        else:
            it = m["scenarios"]["items"][k]
            d.say(t("sc_note", n=t(k + "_"), g=d.f.pct(it["drivers"]["g0"]), m=d.f.pct(it["drivers"]["margin"]), k=d.f.pct(it["k"], 2)))
    d.say(f"{t('per_share', c=d.cur)}")


def scorecard(d: Calm) -> None:
    hs, t = hyps(d), d.t
    if not hs:
        return
    d.new("free", "", "p5")
    d.put(14, t("score_k"))
    n = {s: sum(h["status"] == s for h in hs) for s in ("supported", "open", "not_supported", "not_testable")}
    head = ", ".join(f"{x} {t(s)}" for s, x in n.items() if x)
    d.title(head[:1].upper() + head[1:])
    d.book(" ".join(map(str, n.values())), t("l_count"))
    colour = {"supported": "accent1", "open": "accent6", "not_supported": "accent5", "not_testable": "accent6"}
    mark = {"supported": "✓", "open": "?", "not_supported": "✕", "not_testable": "–"}
    for i, h in enumerate(hs):
        y = 2.35 + i * .82
        d.book(h["id"], h["id"])
        b = d.box(T.M, y, .42, .42, mark[h["status"]], 17, "bg1", bold=True, align="c", anchor="m", name=f"{h['id']} 1")
        b.fill.solid()
        b.fill.fore_color.theme_color = THEME[colour[h["status"]]]
        geo = b._element.spPr.find(f"{{{T.A}}}prstGeom")
        geo.set("prst", "ellipse")
        d.box(T.M + .7, y + .02, 8.2, .42, _line(d, h), 20, "tx1", floor=13, name=f"{h['id']} 2")
        last = d.book(_show(d, h, h["last"]), t(f"m_{h['measure']}"), "", h["last"]) if h.get("last") is not None and f"m_{h['measure']}" in TEXT else t("na")
        d.box(T.M + 9.2, y, 2.6, .46, last, 24, colour[h["status"]], head=True, align="r", floor=14, name=f"{h['id']} 3")
    d.say(t("score_note"))


def _figure(d: Calm, f: dict, x: float) -> str:
    """A compared figure in the same form as in the report."""
    if f["value_text"].endswith("-fach"):
        return d.f.num(x)
    if f["value_text"].endswith("%"):
        return d.f.pct(x, 1 if "," in f["value_text"] else 0)
    return d.f.per(x, 2) if f["key"] == "gap" else d.f.num(x, 2 if f["key"] == "beta" else 1)


def case(d: Calm) -> None:
    from app.report_pdf.findings import by_side
    m, t = d.m, d.t
    if not d.base:
        return
    plus, minus = by_side(m)
    dev = (m.get("gap") or {}).get("deviation")
    if dev is None and m["type"] == "financial" and m["price"] and ((m.get("equity_value") or {}).get("items") or {}).get("base", {}).get("idw"):
        dev = m["equity_value"]["items"]["base"]["idw"] / m["price"]["close"] - 1
    d.new("columns", "", "p5")
    d.put(14, t("case_k"))
    d.title(t("case_plain" if dev is None else "case_below" if dev <= -.2 else "case_above" if dev >= .2 else "case_mid"))
    for idx, hid, side, head in ((21, 25, plus, "for"), (24, 26, minus, "against")):
        out = []
        for f in side:
            key = f"f_{f['key']}_{f['side']}"
            if key not in TEXT or len(out) == 2:
                continue
            src = "; ".join(dict.fromkeys(d.src_of(c, d.base) for c in f["codes"] if d.v(c, d.base) is not None))
            up = "_" + "".join("u" if f[q] >= 0 else "d" for q in ("value", "bench")) if f["key"] == "growth" else ""
            a, b = (d.book(_figure(d, f, abs(f[q]) if up else f[q]), key.split("_")[1], src, f[q], "", t("c_cmp")) for q in ("value", "bench"))
            out.append(t(key + up, a=a, b=b))
        x0 = T.M if idx == 21 else 7.03
        d.put(hid, t(head), rect=(x0, 2.3, 5.2, .45), start=22)
        d.put(idx, out or [t("no_arg")], rect=(x0, 3.0, 5.2, 3.1), start=22, floor=16)
        for p in d.ph(idx).text_frame.paragraphs:
            p.space_after = Pt(14 if len(out) > 1 else 8)
    d.say(t("case_note"), *[t("gap_note", x=g) for g in gaps(d)])


def sources(d: Calm) -> None:
    d.finish()
    if not d.sources:
        d.source("master", d.t("s_ocf"), d.m["company"].get("homepage_url") or "")
    items, t = d.sources, d.t
    per = len(items) if len(items) <= 15 else -(-len(items) // 2)
    for k in range(0, len(items), per):
        d.new("wide", "", "p6")
        d.put(14, t("src_k"))
        d.title(t("src_h"))
        rows, links = [], {}
        for j, s in enumerate(items[k:k + per]):
            rows.append([f"[{k + j + 1}]", s["text"], ", ".join(map(str, sorted(s["pages"]))) or "–"])
            d.book(" ".join(rows[-1]), t("l_src", n=k + j + 1), s["text"])
            if s["url"].startswith("http"):
                links[(j, 1)] = s["url"]
        d.table([t("src_no"), t("src_s"), t("src_p")], rows, [.7, 8.9, 2.3], rect=(T.M, 1.75, T.CW, 4.65), size=12.5, links=links, align=["l"] * 3, floor=10, pad=.02)


def credits(d: Calm) -> None:
    t = d.t
    d.new("wide", "", "p6")
    d.put(14, t("cr_k"))
    merged: list[list] = []
    for p, n in d.used:
        at = next((q for q in merged if q[0].get("title") == p.get("title")), None)
        if at:
            at[1].append(n)
        else:
            merged.append([p, [n]])
    real = any(p.get("kind") != "art" for p, _ in merged)
    d.title(t("cr_h" if real else "cr_h0"))
    rows, links = [], {}
    for j, (p, ns) in enumerate(merged):
        nums = ", ".join(map(str, dict.fromkeys(ns)))
        if p.get("kind") == "art":
            rows.append([nums, t("own_art"), "–", "–"])
        else:
            rows.append([nums, p["title"], p["author"], t("cropped", l=p["licence"])])
            links[(j, 1)] = p["page_url"]
            if p.get("licence_url"):
                links[(j, 3)] = p["licence_url"]
        d.book(" ".join(rows[-1]), t("l_pic"), p.get("page_url") or t("own_art"))
    d.table([t("cr1"), t("cr2"), t("cr3"), t("cr4")], rows, [1.3, 5.6, 2.4, 2.6], rect=(T.M, 2.1, T.CW, 3.4), size=14, links=links, align=["l"] * 4, floor=10)
    d.box(T.M, 5.75, 10, .4, t("fonts"), 12, "accent6", floor=9)


def make(model: dict, pics: list[dict], out: Path, lang: str = "de") -> dict:
    m = normal(model)
    d = Calm(m, pics, lang)
    d.spare = .05
    t, cp = d.t, d.prs.core_properties
    cp.title, cp.author, cp.last_modified_by, cp.subject, cp.comments, cp.language = t("subject", name=d.name), "Open Company Facts", "Open Company Facts", t("notice"), t("made"), CODE[lang]
    valued = m["type"] == "full" or any((x or {}).get("idw") for x in ((m.get("equity_value") or {}).get("items") or {}).values())
    cover(d)
    agenda(d)
    key_statement(d)
    hypotheses(d)
    qualitative(d)
    growth(d)
    profit(d)
    cash(d)
    roe(d)
    peers(d)
    picture_slide(d, "divider", t("part4"), t("div4" if valued else "div4_no"), t("div4_t" if valued else "div4_not"), "p4")
    plan(d)
    value(d)
    scenarios(d)
    scorecard(d)
    case(d)
    sources(d)
    d.used.append((d.pics[d.shown % len(d.pics)] if d.pics else {"kind": "art"}, len(d.items) + 2))
    credits(d)
    d.used = d.used[:-1]
    picture_slide(d, "divider", t("end_k"), t("end_h"), t("end_t" if valued else "end_t0"), "p6")
    d.finish()
    fill_agenda(d)
    d.items = [{**x, "group": t(x["group"]) if x["group"] else t("agenda_k")} for x in d.items]
    d.sections()
    out.parent.mkdir(parents=True, exist_ok=True)
    size = package.save(d.prs, out, m["date"], CODE[lang])
    return {"calm": True, "lang": lang, "slides": len(d.items), "bytes": size, "type": m["type"], "ledger": d.ledger, "sources": [{**s, "pages": sorted(s["pages"])} for s in d.sources]}
