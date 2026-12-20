"""The standard deck, on the base of the deck of 3 December 2026 (package classic): its layouts, type sizes and density, in five parts, in
German or English, at most twenty slides. Reads the model of report_pdf.data.build and the shared content object by name, so new numbers
need no change here. A slide that would be emptier than that deck's emptiest one is left out; its content goes to the notes."""
from __future__ import annotations

import re
import sys
from pathlib import Path

from pptx.enum.chart import XL_LABEL_POSITION
from pptx.util import Pt

from app.report_pptx import package
from app.report_pptx import template as T
from app.report_pptx.calm import (CODE, PARTS, SCN, SECTIONS, Calm, _figure, _line, _show, agenda, capital, cover, credits, fill_agenda, gaps, grown, guidance, hyps,
                                  picture_slide, sources, warnings, yearly)
from app.report_pptx.chapters import content, section, short
from app.report_pptx.deck import THEME, normal
from app.report_pptx.slides import brief, moved, part_name
from app.report_pptx.texts import TEXT

__all__ = ["PARTS", "make"]


class Standard(Calm):
    spare = .16
    later: list[str] = []
    without: set[str] = set()

    def finish(self) -> None:
        if self.s is not None:
            self.say(*self.later)
            self.later = []
            m = self.m
            if m.get("basis") == "ttm" and self.t.month(self.base):
                self.say(self.t("base_now", m=self.t.month(self.base)))
            elif self.base and m.get("period_end"):
                self.say(self.t("base_fy", y=self.base, d=self.f.day(m["period_end"])))
            self.say(self.t("ver", d=self.f.day(self.m["date"]), v=self.m.get("template") or ""))
        super().finish()

    def draw(self, kind, cats, series, fmt, label, idx=20, points=None, gap=55, size=14, legend=False, unit=True) -> None:
        """Chart at its place in the layout. Every label is text in the language of the deck: a number format would follow the PC."""
        _, _, x, y, w, h, *_ = T.spec(self.key, idx)
        rect = None
        if unit:
            rect = (x, y + .2, w, h - .2)
            self.box(x, y - .08, w, .27, label, 13, "accent6", floor=9, name="Einheit" if self.lang == "de" else "Unit")
        gf = self.chart(kind, cats, series, fmt, label, idx=idx, rect=rect, points=points, legend=legend, gap=gap, size=size)
        digits = len(fmt.split('"')[0].split(".")[1].strip()) if "." in fmt.split('"')[0] else 0
        for ser in gf.chart.plots[0].series:
            for i, v in enumerate(ser.values):
                if v is None:
                    continue
                lab = ser.points[i].data_label
                pos = lab.position
                lab.text_frame.text = self.f.pct(v / 100, digits) if "%" in fmt else self.f.num(v, digits)
                r = lab.text_frame.paragraphs[0].runs[0]
                r.font.size = Pt(size)
                r.font.color.theme_color = THEME["tx1"]
                lab.position = pos if pos is not None else XL_LABEL_POSITION.OUTSIDE_END

    def keep(self) -> None:
        """Leave the slide just built only if it is at least as full as the emptiest one of the base deck; else its words go to the notes."""
        from app.report_pptx import check
        n, name = len(self.items), sys._getframe(1).f_code.co_name
        _, words, _, area = next(v for v in check.values(self.prs) if v[0] == n)
        if words >= check.BAND["words"][0] and round(area, 2) >= check.BAND["area"][0] and name not in self.without:
            return
        self.without.add(name)
        self.later += [p.text for sh in self.s.shapes if sh.has_text_frame for p in sh.text_frame.paragraphs if p.text.strip()] + self.said
        sld = self.prs.slides._sldIdLst[-1]
        self.prs.part.drop_rel(sld.rId)
        self.prs.slides._sldIdLst.remove(sld)
        self.items.pop()
        self.ledger = [x for x in self.ledger if x["slide"] != n]
        self.s, self.refs, self.said = None, [], []

    def text(self, *paras: str | None) -> None:
        self.put(21, [p for p in paras if p])


PCT = '0.0" %"'


def fill_key(d: Standard, cols: list, instead: list[str], foot: str) -> None:
    """Figures in the size of the base deck; larger in steps while the slide is emptier than that deck's emptiest one."""
    from app.report_pptx import check
    for size, small_size, foot_size in ((50, 16, 18), (58, 18, 20), (66, 20, 22), (74, 22, 24), (84, 24, 24)):
        for sh in [s for s in d.s.shapes if not s.is_placeholder]:
            sh._element.getparent().remove(sh._element)
        w = 12.15 / max(1, len(cols)) if size > 50 else 4.05
        for k, (big, small, gold) in enumerate(cols):
            d.number(T.M + k * w, 3.2, w - .3, big, small, "accent4" if gold else "bg1", size, "accent3", small_size)
        if len(cols) == 1:
            d.box(6.2, 2.9, 6.4, 2.35, instead, 32, "accent3", floor=12)
        if not cols:
            d.box(T.M, 2.85, 11.4, 2.5, instead, size - 18, "accent4", floor=16)
        ph = d.ph(21)
        for p in list(ph.text_frame._txBody.findall(f"{{{T.A}}}p"))[1:]:
            ph.text_frame._txBody.remove(p)
        ph.text_frame.clear()
        d.put(21, foot, rect=(T.M, 5.35, 11.4, 1.05), start=foot_size)
        if next(v for v in check.values(d.prs) if v[0] == len(d.items))[3] >= check.BAND["area"][0] + .01:
            return


def key_statement(d: Standard) -> None:
    m, b, t = d.m, d.base, d.t
    d.new("statement", "", "p1")
    d.put(14, t("key_k"))
    cols: list[tuple[str, str, bool]] = []
    miss = gaps(d)
    day = d.f.day(m["price"]["date"]) if m["price"] else ""
    foot = t("key_missing", x="; ".join(miss[:3]))
    if m["type"] == "full":
        it = m["scenarios"]["items"]
        got = sorted((it[k]["per_share"], k) for k in SCN if it[k]["per_share"] is not None)
        foot = t("key_one")
        if len(got) > 1:
            lo, hi = (d.at(f"scenarios.items.{got[i][1]}.per_share", lambda q: d.f.per(q, 1), t("l_value", x=t(got[i][1] + "_"))) for i in (0, -1))
            foot = t("key_span", a=lo, b=hi)
        s = (m.get("market_view") or {}).get("summary")
        if s and s["n"] > 1:
            foot += t("key_other", a=d.at("market_view.summary.low", lambda q: d.f.per(q, 1), t("pe_note")), b=d.at("market_view.summary.high", lambda q: d.f.per(q, 1), t("pe_note")))
        if m.get("gap"):
            foot += t("key_tail")
            dev = it["base"]["per_share"] / m["price"]["close"] - 1
            d.title(t("key_below" if dev <= -.2 else "key_above" if dev >= .2 else "key_near"))
            cols = [(d.price(), t("price_on", day=day), False), (d.at("scenarios.items.base.per_share", d.f.per, t("ours")), t("ours"), True),
                    (d.calc(dev, lambda x: ("+" if x > 0 else "") + d.f.pct(x, 0), t("gap_to"), t("c_dev")), t("gap_to"), False)]
        else:
            foot += t("key_tail")
            d.title(t("key_noprice"))
            cols = [(d.at(f"scenarios.items.{k}.per_share", d.f.per, t("l_value", x=t(k + "_"))), f"{t('val_c2') if k == 'base' else t(k + '_')}", k == "base") for k in SCN if it[k]["per_share"] is not None]
    elif m["type"] == "financial":
        d.title(t("key_fin"))
        e, rs = m.get("equity_value") or {}, m.get("ratios") or []
        if rs and rs[-1].get("roe") is not None:
            cols.append((d.at(f"ratios.{len(rs) - 1}.roe", d.f.pct, t("roe_y", y=rs[-1]["year"]), d.src_of("equity_parent", rs[-1]["year"])), t("roe_y", y=rs[-1]["year"]), False))
        if m["price"]:
            cols.append((d.price(), t("price_on", day=day), False))
        if e.get("items") and e["items"]["base"].get("idw"):
            cols.append((d.at("equity_value.items.base.idw", d.f.per, t("ours")), t("ours"), True))
        foot = t("key_fin2")
    else:
        d.title(t("key_short" if b else "key_none"))
        for code, lab in (("revenue", "rev_y"), ("net_income_parent", "ni_y")):
            if b and d.v(code, b) is not None:
                cols.append((d.fig(code, b), t(lab, y=b), False))
        if m["price"]:
            cols.append((d.price(), t("price_on", day=day), False))
    if not cols:
        foot = t("key_short_t") + " " + t("src_note")
    elif len(foot.split()) < 18:
        foot += " " + t("ic_miss", x="; ".join(miss[:3]))
    fill_key(d, cols[:3], [x[:1].upper() + x[1:] for x in miss[:4]] + [t("plain_gap")], foot)
    for g in miss:
        d.say(t("gap_note", x=g))
    for x in warnings(d):
        d.say(t("ck_line", x=x))


def _cond(d: Standard, h: dict) -> str:
    if h.get("threshold") is None or f"h_{h['measure']}" not in TEXT:
        return d.t("cond0")
    x = d.book(_show(d, h, h["threshold"]), d.t(f"m_{h['measure']}"), "", h["threshold"])
    return d.t("cond", m=d.t(f"m_{h['measure']}"), op=d.t("op_le" if h.get("op") == "<=" else "op_ge"), x=x)


def hypotheses(d: Standard) -> None:
    hs, t = hyps(d), d.t
    if all(h["status"] == "not_testable" for h in hs):      # nothing to test: no slide
        return
    d.new("table", "", "p1")
    d.put(14, t("hyp_k"))
    d.title(t(f"hyp_h{len(hs)}"))
    rows = []
    for h in hs:
        yr = re.findall(r"\d{4}", str(h.get("horizon")))
        rows.append([d.book(h["id"], h["id"]), _line(d, h), _cond(d, h)])
        d.say(f"{h['id']}: {t('hy3')} {t('until', a=yr[0], b=yr[-1]) if yr else t('na')}")
    d.table(["", t("hy1"), t("hy2")], rows, [.6, 4.0, 3.0], size=17, align=["l"] * 3, pad=.14, floor=14)
    d.text(t("hy_t1"), t("hy_t2"), t("hy_t3"))
    d.say(t("hyp_rule"))
    d.keep()


# a sentence has to say something about products, customers, suppliers, shares or amounts; phrases every company writes are left out
CONCRETE = re.compile(r"\d|majority|largest|leading (?:provider|supplier|maker|manufacturer)|limited number|\bmehrheit|\bgrößte|führende|\bMarktführer|wenige[nr]? Kunden", re.I)
SUBJECT = re.compile(r"\b(customers?|suppliers?|revenues?|sales|products?|services?|segments?|orders?|market shares?|Kunden?|Lieferanten|Umsatz\w*|Produkte?|Dienstleistungen|Auftr\w+|Marktanteil\w*)\b", re.I)
FILLER = re.compile(r"(intensely|highly) competitive|rapid technological change|evolving industry standards|conduct business internationally|going forward|could harm|may (?:negatively|adversely)|we believe that|"
                    r"are also exposed to|subject us to|intensive[mnr]? wettbewerb|wir glauben", re.I)
HEDGED = re.compile(r"\b(could|may|might|can|would|könnte\w*|kann|können|würde\w*)\b|adverse|negativ|nachteilig|risk|risik", re.I)
WHO = [("customers", re.compile(r"\b(customers?|Kunden?)\b", re.I)), ("suppliers", re.compile(r"\b(suppliers?|Lieferanten)\b", re.I))]


def quotes(d: Standard) -> list[tuple[str, dict, str]]:
    """Up to three complete original sentences of 6 to 40 words from different topics: concrete ones first (a number, "largest"...),
    customers first, then products and money; what every company writes is left out. Fewer than two concrete ones: plain statements of
    the business join them, so that part two has its slide."""
    got = _quotes(d, True)
    return got if len(got) >= 2 else _quotes(d, False)


def _quotes(d: Standard, concrete: bool) -> list[tuple[str, dict, str]]:
    c, got = content(d.m), []
    for rank, key in enumerate(SECTIONS):
        for b in (section(c, 2, key) or {}).get("blocks", []) if c else []:
            for q in b.get("items", []) if b["kind"] == "quotes" else []:
                s = re.sub(r"\s+", " ", q["text"]).strip()
                src = next((x for x in c["sources"] for r in (q.get("refs") or [])[:1] if x["id"] == r.get("s")), None)
                if q.get("kind") == "quote" and src and src["key"] in (d.m.get("filings") or {}) and 6 <= len(s.split()) <= (40 if concrete else 30) and re.match(r"[A-ZÄÖÜ]", s) and re.search(r"[.!]$", s) and not re.search(r"\b(such|these|this|herein|diese[rsm]?|solche)\b", s, re.I):
                    if FILLER.search(s) or (concrete or HEDGED.search(s)) and not CONCRETE.search(s) or not (SUBJECT.search(s) or key == "outlook"):
                        continue
                    who = next((k for k, rx in WHO if rx.search(s)), key) if key in ("market", "business", "earning", "swot", "risks") else key
                    got.append(((q.get("lang") or "en") != d.lang, who != "customers", rank, abs(len(s.split()) - 16), who, q, s))
    out: list[tuple[str, dict, str]] = []
    for *_, key, q, s in sorted(got, key=lambda g: g[:4]):
        if len(out) < 3 and all(key != k and s != x for k, _, x in out):
            if len(out) < 2 or sum(len(x.split()) + 19 for *_, x in out) + len(s.split()) + 19 <= (106 if concrete else 98):      # whole sentences only, so a long third one is left out
                out.append((key, q, s))
    if len(out) == 1:      # two sentences about one topic are better than none
        out += [(key, q, s) for *_, key, q, s in sorted(got, key=lambda g: g[:4]) if key == out[0][0] and s != out[0][2] and len(s.split()) + len(out[0][2].split()) + 38 <= 106][:1]
    return out


def now(m: dict, code: str) -> float | None:
    """A ratio of today as the app and the report show it (app.current)."""
    return ((m.get("now") or {}).get(code) or {}).get("value")


def said(f: dict) -> str:
    """Catalogue key of a finding; growth says whether revenue rose or fell."""
    k = f"f_{f['key']}_{f['side']}"
    return k + ("" if f["key"] != "growth" else "_" + "".join("u" if f[q] >= 0 else "d" for q in ("value", "bench")))


def qualitative(d: Standard) -> None:
    qs, t = quotes(d), d.t
    if len(qs) < 2:      # one sentence would be a thin slide
        return
    d.new("free", "", "p2")
    d.put(14, t("p2"))
    d.title(t("q_three"))
    step = 4.3 / len(qs)
    for i, (key, item, s) in enumerate(qs):
        r = item["refs"][0]
        src = next(x for x in content(d.m)["sources"] if x["id"] == r["s"])
        ref, f = d.filing(src["key"], r.get("p")), d.m["filings"][src["key"]]
        d.quoted[s] = {"en": "en-US", "de": "de-DE"}.get(item.get("lang") or "en", "en-US")
        d.book(s, t(f"q_{key}"), ref)
        line = t("q_line", t=f["title"], p=r["p"], d=d.f.day(f["released"])) if r.get("p") else t("q_line0", t=f["title"], d=d.f.day(f["released"]))
        d.book(line, t("src_s"), ref)
        y = T.TOP + i * step
        if i == 0 or qs[i - 1][0] != key:      # two sentences about one topic share one label
            d.box(T.M, y, 3.3, step - .2, t(f"q_{key}"), 18, "accent1" if i % 2 == 0 else "accent2", bold=True, floor=13)
        d.box(T.M + 3.6, y, 8.3, step - .55, f"„{s}“" if d.lang == "de" else f"“{s}”", 20 if len(qs) > 2 else 26, "tx1", head=True, floor=13)
        d.box(T.M + 3.6, y + step - .5, 8.3, .28, line, 12, "accent6", floor=9)
    d.say(t("q_note"))
    d.keep()


def ai_summary(d: Standard) -> None:
    """The checked AI summary of the qualitative analysis, when the user had it written; nothing without it."""
    ai = (d.m.get("qual") or {}).get("ai") or {}
    ss = [x["text"] for x in ((ai.get("summary") or {}).get("sentences") or []) if x.get("text")]
    if len(ss) < 2:
        return
    t = d.t
    d.new("free", "", "p2")
    d.put(14, t("ai_k"))
    d.title(t("ai_h"))
    d.box(T.M, T.TOP, T.CW, 4.2, ss[:6], 20, "tx1", floor=13)
    d.box(T.M, T.TOP + 4.35, T.CW, .3, t("ai_note"), 12, "accent6", floor=9)
    d.say(t("ai_note"))
    d.keep()


def rec_line(d: Standard) -> list[str]:
    """The recommendation of the AI report as one line on the case slide, named a draft until the user confirms it; its reasoning goes
    to the notes. Empty without one."""
    r = (d.m.get("narrative") or {}).get("recommendation") or {}
    if not (r.get("rating") or r.get("rationale")):
        return []
    t, ok = d.t, bool(r.get("confirmed"))
    h = t("rec_hs", x=r["horizon_months"]) if r.get("horizon_months") else ""      # in the notes: a number on the slide needs a source
    d.say(f"{t('rec_note' if ok else 'rec_note_draft')} {t('rec_k' if ok else 'rec_k_draft')}: {r.get('rating') or t('rec_none')}{h}. {r.get('rationale') or ''} {t('rec_what')}".strip())
    return [t("rec_line", k=t("rec_k" if ok else "rec_k_draft"), r=f"**{r.get('rating') or t('rec_none')}**", h="", n=t("rec_s" if ok else "rec_s_draft"))]


def _part(d: Standard, n: str) -> str:
    """Region or division: German names in the German deck, as reported in the English one."""
    return part_name(n) if d.lang == "de" else re.sub(r"\s*\([A-Z]{2,5}\)$", "", str(n)).strip() if len(str(n)) <= 40 else short(str(n), 34)


def numbers(d: Standard) -> None:
    m, b, t = d.m, d.base, d.t
    if not b:
        return
    fin = m["type"] == "financial"
    codes = (["equity_parent", "total_assets"] if fin else ["revenue"]) + ["net_income_parent"] + ([] if fin else ["operating_cash_flow"]) + ["research_development"]
    codes = [c for c in codes if d.v(c, b) is not None]
    ni = d.v("net_income_parent", b)
    ys = [y for y in m["years"][-6:] if d.v("net_income_parent", y) is not None]
    seg = m.get("segments")
    if len(codes) < 2 or not seg and len(ys) < 2:
        return
    d.new("tiles", "", "p3")
    d.put(14, t("num_k"))
    tiles = [(d.fig(c, b), t(f"n_{c}", y=b)) for c in codes]
    if now(m, "eps") is not None:
        tiles.append((d.at("now.eps.value", d.f.per, t("n_eps_l"), d.src_of("net_income_parent", b)), t("n_eps_now", y=b) if m["now"]["eps"]["basis"] == "ttm" else t("n_eps_fy", y=m.get("fy_base") or b)))
    elif not m.get("now") and m["shares"] and ni is not None:
        tiles.append((d.calc(ni / m["shares"], d.f.per, t("n_eps", y=b), t("c_div"), d.src_of("shares", b)), t("n_eps", y=b)))
    if m["price"] and m["shares"]:
        d.price()
        tiles.append((d.at("now.market_cap.value", d.f.money, t("n_mc")) if now(m, "market_cap") else d.calc(m["price"]["close"] * m["shares"], d.f.money, t("n_mc"), t("c_pe")), t("n_mc")))
    for i, (big, small) in enumerate(tiles[:6]):
        d.number(T.M + (i % 2) * 3.3, T.TOP + (i // 2) * 1.45, 3.05, big, small, "accent1", 32)
    if seg:
        tot, top = sum(x for _, x in seg["items"]), max(seg["items"], key=lambda x: x[1])
        src = d.filing(seg["filing_id"], seg["page"])
        region = bool(re.search("region|geograph|countr", seg["label"], re.I))
        share = d.calc(top[1] / tot, lambda x: d.f.pct(x, 0), str(top[0]), t("c_div"), src)
        d.book(_part(d, top[0]), str(top[0]), src)
        d.title(t("seg_region" if region else "seg_part", n=_part(d, top[0]), x=share))
        k, u = d.f.unit(top[1])
        items = sorted(seg["items"], key=lambda x: -x[1])[:6]
        for n, x in items:
            d.book(d.f.money(x, False), str(n), src, x, f"segments.items.{[q[0] for q in seg['items']].index(n)}.1")
        d.put(25, t("seg_r" if region else "seg_p", y=seg["year"], u=u))
        d.draw("bar", [_part(d, n) for n, _ in items], [(u, [x / k for _, x in items], "accent1")], "#,##0", t("seg_r" if region else "seg_p", y=seg["year"], u=u), points={0: "accent2"}, gap=45, unit=False)
    else:
        d.title(t("num_h", x=tiles[0][0], l=tiles[0][1]))
        for y in ys:
            d.fig("net_income_parent", y, False)
        k, u = d.f.unit(max(abs(d.v("net_income_parent", y)) for y in ys))
        lab = f"{t('l_net_income_parent', y='').strip()}, {u}"
        d.put(25, lab)
        d.draw("column", [d.t.axis(y) for y in ys], [(lab, [d.v("net_income_parent", y) / k for y in ys], "accent1")], "#,##0", lab, unit=False)
    d.say(t("num_note"))
    d.keep()


def growth_profit(d: Standard) -> None:
    """Growth and profitability on one slide, in the two-chart layout of the base deck."""
    m, b, t = d.m, d.base, d.t
    if m["type"] == "financial" or not b:
        return
    code = "ebit" if d.v("ebit", b) is not None else "profit_before_tax"
    ys = [y for y in m["years"][-6:] if d.v("revenue", y)]
    mg = {y: d.v(code, y) / d.v("revenue", y) for y in ys if d.v(code, y) is not None}
    if len(ys) < 3 or ys[-1] != b:
        return
    if len(mg) < 3 or b not in mg:
        growth(d, ys)
        return
    g, r = grown(d) or 0.0, {y: d.v("revenue", y) for y in ys}
    d.new("charts", "", "p3")
    d.put(14, t("gp_k"))
    now = d.fig("revenue", b)
    for y in ys:
        d.fig("revenue", y, False)
    for y, q in mg.items():
        d.calc(q, d.f.pct, t("l_margin", y=y), t("c_div"), d.src_of(code, y))
    if abs(g) < .005:
        d.title(t("gp_flat", x=now, m=d.f.pct(mg[b])))
    else:
        v = t("v_up" if g > 0 else "v_down", g=d.calc(abs(g), d.f.pct, t("l_change", y=b), t("c_yoy")))
        d.title(t("gp_h", v=v, x=now, m=d.f.pct(mg[b])))
    k, u = d.f.unit(max(r.values()))
    d.put(25, t("gp_c1", u=u))
    d.put(26, t("gp_c2" if code == "ebit" else "gp_c2b"), floor=11)
    d.draw("column", [d.t.axis(y) for y in ys], [(t("gp_c1", u=u), [r[y] / k for y in ys], "accent3")], "#,##0", t("gp_c1", u=u), points={len(ys) - 1: "accent1"}, unit=False)
    d.draw("line", [d.t.axis(y) for y in mg], [(t("margin"), [q * 100 for q in mg.values()], "accent2")], PCT, t("margin"), idx=23, unit=False)
    low, avg = min(mg, key=mg.get), yearly(d, ys)
    if avg:
        d.text(t("gp_t" if avg[1] >= 0 else "gp_tn", y=avg[0], g=d.calc(abs(avg[1]), d.f.pct, t("l_avg"), t("c_cagr")), z=low, m=d.f.pct(mg[low])))
    else:
        d.text(t("pr1", y=low, x=d.f.pct(mg[low])))
    d.say(t("gp_note"))
    d.keep()


def growth(d: Standard, ys: list[int]) -> None:
    b, t, r = d.base, d.t, {y: d.v("revenue", y) for y in ys}
    g = grown(d) or 0.0
    d.new("chart", "", "p3")
    d.put(14, t("growth_k"))
    now = d.fig("revenue", b)
    d.title(t("g_flat", x=now) if abs(g) < .005 else t("g_up" if g > 0 else "g_down", g=d.calc(abs(g), d.f.pct, t("l_change", y=b), t("c_yoy")), x=now))
    for y in ys:
        d.fig("revenue", y, False)
    k, u = d.f.unit(max(r.values()))
    d.draw("column", [d.t.axis(y) for y in ys], [(u, [r[y] / k for y in ys], "accent3")], "#,##0", t("gp_c1", u=u), points={len(ys) - 1: "accent1"})
    full = [y for y in ys if not t.month(y)] or ys
    ups, avg = sum(r[a] < r[c] for a, c in zip(full, full[1:])), yearly(d, ys) or (ys[0], g)
    best = max([(c, moved(r[a], r[c])) for a, c in zip(full, full[1:])] or [(b, g)], key=lambda x: x[1])
    d.text(t("g1a", g=d.calc(avg[1], d.f.pct, t("l_avg"), t("c_cagr")), y=avg[0]), t("g2", a=d.calc(ups, str, t("l_count"), t("l_count")), b=d.calc(len(full) - 1, str, t("l_count"), t("l_count"))),
           t("g3" if best[1] > 0 else "g3n", y=best[0], x=d.calc(best[1], lambda q: ("+" if q > 0 else "") + d.f.pct(q, 0), t("l_change", y=best[0]), t("c_yoy"))), t("gp_note"))


def cash(d: Standard) -> None:
    m, b, t = d.m, d.base, d.t
    if m["type"] == "financial" or not b:
        return
    ys = [y for y in m["years"][-3:] if d.v("operating_cash_flow", y) is not None]
    eq, ta, o, cx = (d.v(c, b) for c in ("equity_parent", "total_assets", "operating_cash_flow", "capex"))
    if len(ys) < 2 or ys[-1] != b or eq is None or not ta:
        return
    d.new("charts", "", "p3")
    d.put(14, t("ca_k"))
    a = d.calc(abs(o), d.f.money, t("l_operating_cash_flow", y=b), t("cash"), d.src_of("operating_cash_flow", b))
    if cx is not None:
        rest = d.calc(abs(o - cx), d.f.money, t("l_rest"), t("c_sub"), d.src_of("capex", b))
        d.title(t("ca_h", a=a, b=rest) if o > 0 and o > cx else t("ca_h0", b=rest))
    else:
        d.title(t("ca_h1" if o > 0 else "ca_h2", a=a))
    ser = [(n, c, k) for n, c, k in ((t("cash"), "operating_cash_flow", "accent1"), (t("invest"), "capex", "accent3"), (t("divs"), "dividends_paid", "accent4")) if all(d.v(c, y) is not None for y in ys)]
    for _, c, _ in ser:
        for y in ys:
            d.fig(c, y, False)
    k, u = d.f.unit(max(abs(d.v(c, y)) for _, c, _ in ser for y in ys))
    d.put(25, t("ca_c1", u=u))
    d.draw("column", [d.t.axis(y) for y in ys], [(n, [d.v(c, y) / k for y in ys], q) for n, c, q in ser], "#,##0", t("ca_c1", u=u), legend=True, gap=45, size=13, unit=False)
    k, u = d.f.unit(ta)
    d.put(26, t("ca_c2", y=b, u=u))
    d.fig("equity_parent", b, False)
    d.calc(ta - eq, lambda x: d.f.money(x, False), t("debt_o"), t("c_sub"), d.src_of("total_assets", b))
    d.draw("bar", [t("eq_sh"), t("debt_o")], [(u, [eq / k, (ta - eq) / k], "accent3")], "#,##0", t("ca_c2", y=b, u=u), idx=23, points={0: "accent1"}, gap=45, size=13, unit=False)
    p = [t("ca_t1", x=d.calc(eq / ta, lambda q: d.f.pct(q, 0), t("m_equity_ratio"), t("c_eq")))]
    gw = d.v("goodwill", b)
    if gw and eq > 0:
        p.append(t("ca_t2", a=d.fig("goodwill", b), b=d.calc(gw / eq, lambda q: d.f.pct(q, 0), t("l_goodwill", y=b), t("c_div"))))
    if d.v("cash", b) is not None:
        p.append(t("ca_t3", x=d.fig("cash", b)))
    if m.get("net_debt") is None:
        p.append(t("ca_t4"))
    d.text(" ".join(p))
    d.say(t("ca_note"))
    d.keep()


def roe(d: Standard) -> None:
    m, t = d.m, d.t
    rs = [(i, r) for i, r in enumerate(m.get("ratios") or []) if r.get("roe") is not None]
    if m["type"] != "financial" or len(rs) < 2:
        return
    last = rs[-1][1]
    d.new("chart", "", "p3")
    d.put(14, t("roe_k"))
    for j, r in rs:
        d.at(f"ratios.{j}.roe", d.f.pct, t("roe_y", y=r["year"]), d.src_of("net_income_parent", r["year"]))
    d.title(t("roe_h" if last["roe"] >= 0 else "roe_h0", c=d.cur, x=d.calc(abs(last["roe"]) * 100, lambda q: d.f.per(q, 1), t("roe_y", y=last["year"]), t("c_per100"))))
    d.draw("column", [d.t.axis(r["year"]) for _, r in rs], [(t("m_roe"), [r["roe"] * 100 for _, r in rs], "accent3")], PCT, t("m_roe"), points={len(rs) - 1: "accent1"})
    best = min(rs, key=lambda q: q[1]["roe"])[1]
    d.text(*[t(k, y=last["year"], x=d.fig(c, last["year"])) for k, c in (("roe1", "net_income_parent"), ("roe2", "equity_parent")) if d.v(c, last["year"]) is not None], t("pr1", y=best["year"], x=d.f.pct(best["roe"])),
           t("roe3", x=d.at("now.pb.value", lambda q: d.f.num(q, 2), t("pe_note")) if now(m, "pb") else d.calc(m["price"]["close"] * m["shares"] / last["equity"], lambda q: d.f.num(q, 2), t("pe_note"), t("c_pe"))) if m["price"] and m["shares"] and last.get("equity") and (now(m, "pb") or not m.get("now")) else None, t("sc_reg"))
    if m["price"]:
        d.price()


def peers(d: Standard) -> None:
    m, b, t = d.m, d.base, d.t
    pe, where = (m["peers"], "peers") if m.get("peers") else ((m.get("equity_value") or {}).get("peers"), "equity_value.peers")
    rows = sorted(((i, r) for i, r in enumerate((pe or {}).get("rows") or []) if r.get("pe") and 0 < r["pe"] < 150), key=lambda x: x[1]["pe"])
    if len(rows) < 4 or not b or not m["price"] or not m["shares"]:
        return
    ni = d.v("net_income_parent", b)
    d.new("chart", "", "p3")
    d.put(14, t("peer_k"))
    src = d.source("peers", t("s_peers"))
    agg = pe.get("agg") or {}
    for i, r in rows:
        d.at(f"{where}.rows.{i}.pe", d.f.num, t("l_peer", x=r["name"], y=r["year"]), src)
    bars = [(brief(r["name"]), r["pe"], False) for _, r in rows]
    own = now(m, "pe") if m.get("now") else m["price"]["close"] * m["shares"] / ni if ni and ni > 0 else None
    if own:
        d.price()
        a = d.at("now.pe.value", d.f.num, t("pe"), d.src_of("net_income_parent", b)) if m.get("now") else d.calc(own, d.f.num, t("pe"), t("c_pe"), d.src_of("net_income_parent", b))
        bars = sorted([*bars, (brief(d.name), own, True)], key=lambda q: q[1])
        d.title(t("pe_h", a=a, b=d.at(f"{where}.agg.pe.median", d.f.num, t("pe"), src)) if agg.get("pe") else t("pe_h2"))
    else:
        d.title(t("pe_h2"))
    d.draw("bar", [q[0] for q in bars], [(t("pe"), [q[1] for q in bars], "accent3")], "0.0", t("pe"), points={i: "accent2" for i, q in enumerate(bars) if q[2]}, gap=35, size=13)
    p = [t(f"pe_{k}", x=d.at(f"{where}.agg.{k}.per_share", lambda q: d.f.per(q, 1), t("pe_note"), src), n=d.at(f"{where}.agg.{k}.n", str, t("l_count"), src)) for k in ("pe", "pb", "ev_ebit") if agg.get(k)]
    if (m.get("market_view") or {}).get("dcf"):
        p.append(t("pe_dcf", x=d.at("market_view.dcf.per_share", lambda q: d.f.per(q, 1), t("pe_note"), d.source("kpmg", t("s_kpmg")))))
    d.text(*p, t("pe_end"))
    d.keep()


def plan(d: Standard) -> None:
    m, b, t = d.m, d.base, d.t
    pl = (content(m) or {}).get("plan") or {}
    rows = [(i, r) for i, r in enumerate(pl.get("rows") or []) if r["phase"] == "Planung"]
    eq = pl.get("kind") == "equity"
    code, start = ("equity_close", d.v("equity_parent", b)) if eq else ("revenue", d.v("revenue", b) if b else None)
    if not pl.get("available") or not rows or start is None or any(r.get(code) is None for _, r in rows):
        return
    d.new("chart", "", "p4")
    d.put(14, t("plan_k"))
    lab, y1, end = t("pl_eq" if eq else "pl_rev"), rows[-1][1]["year"], rows[-1][1][code]
    d.fig("equity_parent" if eq else "revenue", b, False)
    for i, r in rows:
        d.at(f"content.plan.rows.{i}.{code}", lambda q: d.f.money(q, False), f"{lab} {r['year']}")
    d.title(t(("pl_eq_h" if end >= start else "pl_eq_h0") if eq else "pl_up" if end >= start else "pl_down", y=y1, x=d.at(f"content.plan.rows.{rows[-1][0]}.{code}", d.f.money, f"{lab} {y1}")))
    vals = [start, *(r[code] for _, r in rows)]
    k, u = d.f.unit(max(vals))
    d.draw("column", [d.t.axis(b), *(d.t.axis(r["year"]) for _, r in rows)], [(u, [v / k for v in vals], "accent3")], "#,##0", f"{lab}, {u}", points={0: "accent1"})
    p, i0, r0 = [], *rows[0]
    if eq:
        p.append(t("pl_q", x=d.at(f"content.plan.rows.{i0}.roe", d.f.pct, t("m_roe"))) if r0.get("roe") is not None else None)
    else:
        p.append(t("pl1", x=d.at(f"content.plan.rows.{i0}.growth", d.f.pct, t("l_driver", x=t("growth_k")))))
        p.append(t("pl2", x=d.calc(r0["ebit"] / r0["revenue"], d.f.pct, t("l_driver", x=t("margin")), t("c_div"))) if r0.get("ebit") is not None else None)
        q = guidance(d)
        if q and (r0["growth"] < q["low"] - .0025 or r0["growth"] > q["high"] + .0025):
            p.append(t("clash", y=(m.get("fy_base") or b) + 1, a=d.book(d.f.pct(q["low"]), t("l_guid"), q["ref"], q["low"]), b=d.book(d.f.pct(q["high"]), t("l_guid"), q["ref"], q["high"])))
            d.say(t("clash_note", t=q["text"]), *([t("clash_cmp")] if q["cmp"] else []))
    d.text(*p, t("pl4"))
    d.say(t("plan_note"))
    d.keep()


def value(d: Standard) -> None:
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
    rows = [[t(k), d.at(p + q, f, t("l_driver", x=t(k)))] for k, q, f in (("v1", "drivers.g0", d.f.pct), ("v2", "drivers.margin", d.f.pct), ("v_growth", "drivers.growth", d.f.pct), ("v4", "drivers.base_rate", lambda q: d.f.pct(q, 2)),
            ("v5", "drivers.mrp", d.f.rate), ("v6", "drivers.beta", lambda q: d.f.num(q, 2)), ("v_k", "k", lambda q: d.f.pct(q, 2)), ("v_eq", "equity_value", d.f.money))]
    d.table([t("va1"), t("val_c2")], rows, [5.4, 2.1], strong={6, 7}, size=16)
    v = m["value"]
    d.text(t("vt1"), t("vt2"), t("val1"), t("vt4", x=d.at("value.terminal.share_of_value", lambda q: d.f.pct(q, 0), t("l_ratio", x=t("val_c1"))), y=v["rows"][-1]["year"]))
    d.say(t("cover_foot", day=d.f.day(m["date"]), notice=t("notice")), t("pl4"))


def scenarios(d: Standard) -> None:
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
    d.draw("column", cats, [(t("per_share", c=d.cur), xs, "accent3")], "#,##0.00", t("per_share", c=d.cur), points=pts, gap=60, size=16)
    out = []
    for k in ks:
        if fin:
            out.append(t("sc_lf", n=t(k + "_"), r=d.at(f"equity_value.items.{k}.roe", d.f.pct, t("m_roe"))))
        else:
            q = f"scenarios.items.{k}."
            out.append(t("sc_l", n=t(k + "_"), g=d.at(q + "drivers.g0", d.f.pct, t("growth_k")), m=d.at(q + "drivers.margin", d.f.pct, t("margin")), k=d.at(q + "k", d.f.pct, t("v_k"))))
    if fin:
        out += [t("sc_k1", x=d.at("equity_value.k_after", lambda q: d.f.pct(q, 2), t("v_k")))] + ([t("sc_g", x=d.at("equity_value.growth", d.f.pct, t("v_growth")))] if e.get("growth") is not None else [])
    order = [vals[k] for k in ks]
    d.text(*out, t("sc_odd2") if len(ks) < 3 or order != sorted(order) else t("sc2"))
    for x in m.get("tornado") or []:      # the sensitivity stands in the notes
        d.say(t("se_note", n=t(f"d_{x['key']}"), a=d.f.num(x["low"]), b=d.f.num(x["high"])))


def why(d: Standard) -> None:
    m, g, t = d.m, d.m.get("gap"), d.t
    if m["type"] != "full" or not g or abs(g["deviation"]) < .2:
        return
    d.new("table", "", "p4")
    d.put(14, t("why_k"))
    q = "scenarios.items.base.drivers."
    base = {"margin": d.at(q + "margin", d.f.pct, t("margin")), "g0": d.at(q + "g0", d.f.pct, t("wr1")), "k": d.at("gap.k", d.f.pct, t("wr2")), "g": d.at(q + "growth", d.f.pct, t("v_growth"))}
    need = {k: d.at(f"gap.implied_{k}", d.f.pct, t("l_need")) if g.get(f"implied_{k}") is not None else t("why0") for k in base}
    d.title(t("why_m", a=need["margin"], b=base["margin"]) if g.get("implied_margin") is not None else t("why_r", a=need["k"], b=base["k"]) if g.get("implied_k") is not None else t("why_n"))
    d.table([t("why1"), t("why2"), t("why3")], [[t(n), base[k], need[k]] for k, n in (("margin", "margin_long"), ("g0", "wr1"), ("k", "wr2"), ("g", "v_growth"))], [4.2, 1.6, 2.1], size=18, pad=.1)
    d.price()
    s = "wb" if g["deviation"] < 0 else "wa"
    d.text(t("wt"), t(s + "1"), t(s + "2"), t(s + "3"), t("wend"))


def result(d: Standard) -> None:
    hs, t = hyps(d), d.t
    if all(h["status"] == "not_testable" for h in hs):
        return
    d.new("table", "", "p5")
    d.put(14, t("score_k"))
    ok = sum(h["status"] == "supported" for h in hs)
    d.title(t("sr_h", a=d.calc(ok, str, t("l_count"), t("l_count")), b=d.calc(len(hs), str, t("l_count"), t("l_count"))))
    rows = []
    for h in hs:
        last = d.book(_show(d, h, h["last"]), t(f"m_{h['measure']}"), "", h["last"]) if h.get("last") is not None and f"m_{h['measure']}" in TEXT else t("na")
        rows.append([d.book(h["id"], h["id"]), _line(d, h), last, t(h["status"])])
    d.table(["", t("hy1"), t("sr1"), t("sr2")], rows, [.6, 4.1, 1.3, 1.9], size=17, align=["l", "l", "r", "l"], pad=.14, floor=14, strong_cells={(i, 3) for i in range(len(rows))})
    d.text(t("sr_t1"), t("sr_t2"), t("sr_t3"))
    d.keep()


def case(d: Standard) -> None:
    from app.report_pdf.findings import by_side
    m, t = d.m, d.t
    if not d.base:
        return
    sides = [[f for f in x if f"f_{f['key']}_{f['side']}" in TEXT][:3] for x in by_side(m)]
    room = 66 if (m.get("narrative") or {}).get("recommendation") else 78       # the recommendation line takes the rest
    while sum(max(len(q.split()) for q in TEXT[f"f_{f['key']}_{f['side']}"].values()) + 2 for x in sides for f in x) > room:
        max(sides, key=len).pop()
    if sum(map(len, sides)) < 2:
        return
    dev = (m.get("gap") or {}).get("deviation")
    e = (m.get("equity_value") or {}).get("items") or {}
    if dev is None and m["price"] and (e.get("base") or {}).get("idw"):
        dev = e["base"]["idw"] / m["price"]["close"] - 1
    d.new("columns", "", "p5")
    d.put(14, t("case_k"))
    d.title(t("case_plain" if dev is None else "ic_below" if dev <= -.2 else "case_above" if dev >= .2 else "case_plain"))
    from app.report_pptx import check
    put = []
    for idx, hid, fs, head, x in ((21, 25, sides[0], "for", T.M), (24, 26, sides[1], "against", 7.03)):
        out = []
        for f in fs:
            src = "; ".join(dict.fromkeys(d.src_of(c, d.base) for c in f["codes"] if d.v(c, d.base) is not None))
            a, b = (d.book(_figure(d, f, abs(f[q]) if f["key"] == "growth" else f[q]), t("c_cmp"), src, f[q], "", t("c_cmp")) for q in ("value", "bench"))
            out.append(t(said(f), a=a, b=b))
        d.put(hid, t(head))
        put.append((idx, out or [t("no_arg")], (x, T.TOP + .55, 5.6, 3.35)))
    miss = [*rec_line(d), t("ic_miss", x="; ".join(gaps(d)[:3]))] + [t("ck_line", x=x) for x in warnings(d)[:1]]
    d.box(T.M, 6.05 - .22 * (len(miss) - 1), T.CW, .32 + .22 * (len(miss) - 1), miss, 13, "accent6", floor=9)
    for size in (20, 22, 24, 26, 28):      # larger only while the slide is emptier than the emptiest one of the base deck
        for idx, paras, rect in put:
            body = d.ph(idx).text_frame
            for p in list(body._txBody.findall(f"{{{T.A}}}p"))[1:]:
                body._txBody.remove(p)
            body.clear()
            d.put(idx, paras, rect=rect, start=size, floor=14)
        if next(v for v in check.values(d.prs) if v[0] == len(d.items))[3] >= check.BAND["area"][0] + .01:
            break
    d.say(t("case_note"), *[t("gap_note", x=g) for g in gaps(d)], *[t("ck_line", x=x) for x in warnings(d)])
    d.keep()


def make(model: dict, pics: list[dict], out: Path, lang: str = "de") -> dict:
    """Both languages leave out the same slides: what is too empty in one of them is left out in both."""
    m, without = normal(model), set()
    while True:
        d = {q: build(m, pics, q, set(without)) for q in CODE}
        new = set().union(*(x.without for x in d.values()))
        if new == without:
            break
        without = new
    d = d[lang]
    out.parent.mkdir(parents=True, exist_ok=True)
    size = package.save(d.prs, out, m["date"], CODE[lang])
    return {"standard": True, "lang": lang, "slides": len(d.items), "bytes": size, "type": m["type"], "ledger": d.ledger, "sources": [{**s, "pages": sorted(s["pages"])} for s in d.sources]}


def build(m: dict, pics: list[dict], lang: str, without: set[str]) -> Standard:
    d = Standard(m, pics, lang)
    d.without = without
    t, cp = d.t, d.prs.core_properties
    cp.title, cp.author, cp.last_modified_by, cp.subject, cp.comments, cp.language = t("subject", name=d.name), "Open Company Facts", "Open Company Facts", t("notice"), t("made"), CODE[lang]
    fin, valued = m["type"] == "financial", m["type"] == "full" or any((x or {}).get("idw") for x in ((m.get("equity_value") or {}).get("items") or {}).values())
    cover(d)
    agenda(d)
    key_statement(d)
    hypotheses(d)
    qualitative(d)
    ai_summary(d)
    if m["base"]:
        picture_slide(d, "divider", t("part3"), t("div3f" if fin else "div3"), t("div3_tf" if fin else "div3_t"), "p3")
        numbers(d)
        growth_profit(d)
        cash(d)
        roe(d)
        peers(d)
    if valued:
        picture_slide(d, "divider", t("part4"), t("div4"), t("div4_t"), "p4")
        plan(d)
        value(d)
        scenarios(d)
        why(d)
    result(d)
    case(d)
    sources(d)
    if d.pics:      # own shapes need no credit
        d.used.append((d.pics[d.shown % len(d.pics)], len(d.items) + 2))
        credits(d)
        d.used = d.used[:-1]
    picture_slide(d, "divider", t("end_k"), t("end_h"), t("end_t" if valued else "end_t0"), "p6")
    d.finish()
    fill_agenda(d)
    d.items = [{**x, "group": t(x["group"]) if x["group"] else t("agenda_k")} for x in d.items]
    d.sections()
    return d
