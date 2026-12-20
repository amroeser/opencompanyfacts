"""Theme B as a second deck class. The builders of theme A run unchanged; what they put on a slide is recorded and then placed here by
this theme's own rules. So both themes carry the same numbers, sources and notes by construction (the ledgers are compared in a test)."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path
from types import SimpleNamespace as NS
from xml.sax.saxutils import escape

from lxml import etree
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION, XL_TICK_MARK
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Pt

from app.report_pdf import html as H
from app.report_pptx import fit, pictures
from app.report_pptx.classic import slides as classic_slides
from app.report_pptx.classic.deck import NOTICE, THEME, Deck, glue
from app.report_pptx.open_design import template as T

CH = "http://schemas.openxmlformats.org/drawingml/2006/chart"
COLOUR = {"accent1": "tx1", "accent2": "accent1", "accent3": "accent3", "accent4": "accent4", "accent5": "accent5", "accent6": "accent6"}      # chart colours of theme A in this theme: black, red, grey
TARGET = .62


class DeckB(Deck):
    def __init__(self, m: dict, pics: list[dict]):
        super().__init__(m, pics)
        self.prs = T.new()
        self.all_pics, self.bands, self.rec, self.band_on = list(pics), 0, None, {}

    # ── recording: what theme A puts on a slide ──
    def new(self, key: str, toc: str = "", group: str = "") -> None:
        self.finish()
        self.s = self.prs.slides.add_slide(T.layout(self.prs, key))
        self.key, self.refs, self.said = key, [], []
        self.rec = NS(text={}, charts=[], tables=[], numbers=[], boxes=[], pic=False)
        self.items.append({"slide": self.s, "key": key, "toc": toc, "group": group, "rec": self.rec})
        for ph in list(self.s.placeholders):
            if ph.placeholder_format.idx in (11, 12):
                ph._element.getparent().remove(ph._element)

    def put(self, idx: int, text, floor=None) -> None:
        self.rec.text[idx] = [glue(t) for t in (text if isinstance(text, list) else [text])]

    def title(self, text: str) -> None:
        self.put(0, text)

    def box(self, x, y, w, h, text, size, *a, **k):
        self.rec.boxes.append([glue(t) for t in (text if isinstance(text, list) else [text])])

    def number(self, x, y, w, big, small, *a, **k) -> None:
        self.rec.numbers.append((glue(big), glue(small)))

    def picture(self) -> None:
        self.rec.pic = True
        self.used.append((self.pics.pop(0) if self.pics else {"kind": "art"}, len(self.items)))

    def close_up(self) -> None:
        pass

    def chart(self, kind, cats, series, fmt, label, idx=20, points=None, legend=False, **k):
        self.rec.charts.append(NS(kind=kind, cats=list(cats), series=series, fmt=fmt, label=label, idx=idx, points=points or {}, legend=legend))

    def table(self, head, rows, widths, idx=20, shade=None, strong=None, strong_cells=None, links=None, align=None, **k):
        self.rec.tables.append(NS(head=[glue(c) for c in head], rows=[[glue(c) for c in r] for r in rows], widths=widths, shade=shade or {}, strong=strong or set(), cells=strong_cells or set(), links=links or {}, align=align))

    # ── placing ──
    def finish(self) -> None:
        s, n = self.s, len(self.items)
        if s is None:
            return
        r = self.rec
        own = any(x["slide"] == n and (x["calc"] or x["path"]) and not x["path"].startswith("v.") for x in self.ledger)
        if any(p[0] == 22 for p in T.LAYOUTS[self.key]["ph"]) and (self.refs or own):
            by: dict[str, list[str]] = {}
            for q in self.refs:
                no, _, pg = q.partition(" S. ")
                by.setdefault(no, [])
                if pg and pg not in by[no]:
                    by[no].append(pg)
            parts = [k + (f" S. {', '.join(sorted(v, key=int))}" if v else "") for k, v in sorted(by.items(), key=lambda q: int(q[0][1:-1]))]
            r.text[22] = ["Quellen: " + "; ".join(parts + (["eigene Berechnung"] if own else []))]
        getattr(self, f"_{self.key}")(r)
        self.notes(n)
        for ph in list(s.placeholders):
            el = ph._element
            if ph.placeholder_format.idx not in (11, 12) and el.tag.endswith("}sp") and not ph.text_frame.text.strip():
                el.getparent().remove(el)
        if T.LAYOUTS[self.key].get("foot"):
            text = escape(f"{self.name} · {H.day(self.m['date'])} · {NOTICE}")
            for el in list(etree.fromstring(f"<r {T.NS}>{T.foot(90, text, False, self.key)}</r>")):
                s.shapes._spTree.append(el)
        self.s = None

    def notes(self, n: int) -> None:
        mine, seen = [x for x in self.ledger if x["slide"] == n], []
        for x in mine:
            t = f"{x['label']}: {x['text']}. Quelle: {x['source']}" + (f". Rechnung: {x['calc']}" if x["calc"] else "")
            if t not in seen:
                seen.append(t)
        self.s.notes_slide.notes_text_frame.text = ("\n".join(self.said) + "\n\nZahlen und Quellen dieser Folie\n" + ("\n".join(f"- {t}" for t in seen) if seen else "Diese Folie nennt keine Zahlen. Quelle: Open Company Facts, eigene Texte.")
                                                    + f"\n\nSeitenzahlen sind Seiten der PDF-Datei des Berichts. {NOTICE}.").strip()

    def size(self, paras: list[str], font: str, w: float, h: float, start: float, floor: float, after: float = 0, bold: bool = False, space: float = 1.0) -> float:
        k, plain = start, [p.replace("**", "") for p in paras]
        while fit.height([(p, k, bold or "**" in q) for p, q in zip(plain, paras)], font, w * 72, after, space) > h * 72 or any(fit.wide_word(p, font, k, w * 72, bold) for p in plain):
            k -= .5
            if k < floor:
                raise OverflowError(f"slide {len(self.items)}: {plain}")
        return k

    def write(self, idx: int, rect: tuple | None = None, start: float | None = None, floor: float = 11) -> float:
        """Recorded text into its placeholder; returns its height."""
        paras = self.rec.text.get(idx)
        if not paras:
            return 0.0
        _, _, x, y, w, h, base, font, _, bold, _ = T.spec(self.key, idx)
        if rect:
            x, y, w, h = rect
        after, space = (9 if idx in (21, 24) else 0), (.95 if idx == 0 else 1.04 if idx in (15, 21, 24) else 1.0)
        k = self.size(paras, font, w, h, start or base, floor, after, bold, space)
        ph = next(p for p in self.s.placeholders if p.placeholder_format.idx == idx)
        if rect:
            ph.left, ph.top, ph.width, ph.height = (T.emu(v) for v in rect)
        for i, t in enumerate(paras):
            p = ph.text_frame.paragraphs[0] if i == 0 else ph.text_frame.add_paragraph()
            self.runs(p, t, k if k != base else None)
        return fit.height([(p.replace("**", ""), k, bold or "**" in p) for p in paras], font, w * 72, after, space) / 72

    def text(self, x, y, w, h, paras, start, colour="tx1", head=True, bold=False, floor=10, align="l", anchor="t", name="", fill=None):
        paras = paras if isinstance(paras, list) else [paras]
        font = T.HEAD if head else T.BODY
        k = self.size(paras, font, w, h, start, floor, 0, bold)
        b = self.s.shapes.add_textbox(T.emu(x), T.emu(y), T.emu(w), T.emu(h))
        if name:
            b.name = name
        tf = b.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
        for i, t in enumerate(paras):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = {"l": PP_ALIGN.LEFT, "r": PP_ALIGN.RIGHT}[align]
            self.runs(p, t, k, colour)
            for r in p.runs:
                r.font.name = T.font_ref(font)
                if bold:
                    r.font.bold = True
        if fill:
            b.fill.solid()
            b.fill.fore_color.theme_color = THEME[fill]
            tf.margin_left = Emu(60000)
        return b

    def line(self, x, y, w, colour="tx1", pt=1.0) -> None:
        c = self.s.shapes.add_connector(1, T.emu(x), T.emu(y), T.emu(x + w), T.emu(y))
        c.name = "Linie"
        c.line.color.theme_color, c.line.width = THEME[colour], Pt(pt)
        st = c._element.find(f"{{{T.P}}}style")
        if st is not None:      # the style would add a shadow
            c._element.remove(st)

    def head(self) -> float:
        """Rubric, headline and sources; returns where the content starts."""
        self.write(14)
        _, _, _, y, w, h, *_ = T.spec(self.key, 0)
        t = self.write(0, (T.M, y, T.CW, h), floor=20)
        self.write(22, floor=8)
        return y + t + .3

    def image(self, rect: tuple, p: dict, name: str) -> None:
        x, y, w, h = rect
        pic = self.s.shapes.add_picture(io.BytesIO(cut(Path(p["file"]), w / h)), T.emu(x), T.emu(y), T.emu(w), T.emu(h))
        pic.name = name
        pic._element.nvPicPr.cNvPr.set("descr", f"Symbolbild: {p['title']}")

    def blocks(self, rect: tuple, seed: str, name: str) -> None:
        """Own artwork of this theme: a square grid in black, red and grey, drawn by PowerPoint."""
        x, y, w, h = rect
        n = max(2, round(w / 1.3))
        rows = max(2, round(h / 1.3))
        b = hashlib.sha256(f"{self.m['company'].get('slug')}:{seed}".encode()).digest() * 8
        for i in range(n):
            for j in range(rows):
                q = b[(i * rows + j) % len(b)]
                o = self.s.shapes.add_shape(1, T.emu(x + w * i / n), T.emu(y + h * j / rows), T.emu(w / n), T.emu(h / rows))
                o.name = f"{name} {i}{j}"
                o.line.fill.background()
                o.fill.solid()
                o.fill.fore_color.theme_color = THEME["accent1" if q < 34 else "tx1" if q < 110 else "accent4" if q < 160 else "accent3" if q < 215 else "bg2"]

    def band(self, rect: tuple) -> None:
        n = len(self.items)
        if self.all_pics:
            i = self.bands % len(self.all_pics)
            p = self.all_pics[i]
            x, y, w, h = rect
            pic = self.s.shapes.add_picture(io.BytesIO(pictures.strip(Path(p["file"]), w / h, self.bands // len(self.all_pics))), T.emu(x), T.emu(y), T.emu(w), T.emu(h))
            pic.name = "Bildband"
            pic._element.nvPicPr.cNvPr.set("descr", f"Symbolbild: {p['title']}")
            self.text(x, y + h - .24, w, .24, pictures.credit(p), 8.5, "bg1", floor=5.5, anchor="m", name="Bildband Nachweis", fill="tx1")
            self.band_on.setdefault(p["title"], []).append(n)
        else:
            self.blocks(rect, f"band{self.bands}", "Form Bildband")
        self.bands += 1

    def drawn_chart(self, c, rect: tuple, size: int = 13, light: bool = False) -> None:
        dig = len(c.fmt.split('"')[0].split(".")[1].strip()) if "." in c.fmt.split('"')[0] else 0
        series = [(n, [None if v is None else float(f"{v:.{dig}f}") for v in xs], k) for n, xs, k in c.series]
        data = CategoryChartData(number_format=c.fmt)
        data.categories = c.cats
        for n, xs, _ in series:
            data.add_series(n, xs)
        typ = {"column": XL_CHART_TYPE.COLUMN_CLUSTERED, "bar": XL_CHART_TYPE.BAR_CLUSTERED, "line": XL_CHART_TYPE.LINE_MARKERS, "stack": XL_CHART_TYPE.COLUMN_STACKED}[c.kind]
        ph = next((p for p in self.s.placeholders if p.placeholder_format.idx == c.idx and p._element.tag.endswith("}sp")), None)
        gf = ph.insert_chart(typ, data) if ph is not None else self.s.shapes.add_chart(typ, 0, 0, 100, 100, data)
        gf.left, gf.top, gf.width, gf.height = (T.emu(v) for v in rect)
        gf.name = c.label
        gf._element.nvGraphicFramePr.cNvPr.set("descr", c.label)
        ch = gf.chart
        ch.has_title = False
        ch.font.size, ch.font.name = Pt(size), "+mj-lt"
        ch.font.color.theme_color = TC.TEXT_1
        ch.has_legend = c.legend and len(series) > 1
        if ch.has_legend:
            ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.TOP, False
        va, ca, vals = ch.value_axis, ch.category_axis, [v for _, xs, _ in series for v in xs if v is not None]
        va.visible, va.has_major_gridlines, ca.has_major_gridlines = False, False, False
        if c.kind == "line":
            sp = (max(vals) - min(vals)) or 1
            va.minimum_scale, va.maximum_scale = min(vals) - sp * .5, max(vals) + sp * .5
        elif min(vals) >= 0:
            va.minimum_scale, va.maximum_scale = 0, max(vals) * (1.25 if c.kind == "bar" else 1.12) or 1
        ca.format.line.color.theme_color, ca.format.line.width = TC.TEXT_1, Pt(1.5)
        ca.major_tick_mark, ca.tick_label_position = XL_TICK_MARK.NONE, XL_TICK_LABEL_POSITION.LOW
        if c.kind == "bar":
            ca.reverse_order = True
            ca.format.line.fill.background()
        pl = ch.plots[0]
        if c.kind != "line":
            pl.gap_width, pl.vary_by_categories = (28 if len(series) == 1 else 40), False
            if len(series) > 1:
                pl.overlap = 0
        pl.has_data_labels = True
        dl = pl.data_labels
        dl.number_format, dl.number_format_is_linked, dl.show_value = c.fmt, False, True
        dl.font.size, dl.font.bold = Pt(size), True
        dl.font.color.theme_color = TC.TEXT_1
        dl.position = XL_LABEL_POSITION.ABOVE if c.kind == "line" else XL_LABEL_POSITION.OUTSIDE_END
        for ser, (_, xs, k) in zip(pl.series, series):
            colour = THEME[COLOUR[k]]
            if c.kind == "line":
                ser.smooth = False
                ser.format.line.color.theme_color, ser.format.line.width = THEME["accent1"], Pt(4)
                from pptx.enum.chart import XL_MARKER_STYLE
                ser.marker.style, ser.marker.size = XL_MARKER_STYLE.SQUARE, 9
                ser.marker.format.fill.solid()
                ser.marker.format.fill.fore_color.theme_color = THEME["accent1"]
                ser.marker.format.line.color.theme_color = THEME["accent1"]
                span = (max(vals) - min(vals)) or 1
                for i, v in enumerate(xs):
                    if v is None:
                        continue
                    a, b = (xs[i - 1] if i else None), (xs[i + 1] if i + 1 < len(xs) else None)
                    up = [q for q in (a, b) if q is not None and (q - v) / span > .3]
                    down = [q for q in (a, b) if q is not None and (v - q) / span > .3]
                    ser.points[i].data_label.position = XL_LABEL_POSITION.BELOW if up and not down else (XL_LABEL_POSITION.RIGHT if a is not None and a > v else XL_LABEL_POSITION.LEFT) if up and down else XL_LABEL_POSITION.ABOVE
                continue
            ser.format.fill.solid()
            ser.format.fill.fore_color.theme_color = colour
            ser.invert_if_negative = False
            for i, q in c.points.items():
                f = ser.points[i].format.fill
                f.solid()
                f.fore_color.theme_color = THEME[COLOUR[q]]
            for dpt in ser._element.findall(f"{{{CH}}}dPt"):
                if dpt.find(f"{{{CH}}}invertIfNegative") is None:
                    e = etree.Element(f"{{{CH}}}invertIfNegative")
                    e.set("val", "0")
                    dpt.insert(1, e)

    def need(self, t, w: float, k: float, pad: float) -> list[float]:
        ws = [w * q / sum(t.widths) for q in t.widths]
        if any(fit.wide_word(c, T.HEAD, k, (cw - .16) * 72, i == 0 or (i - 1) in t.strong) for i, r in enumerate([t.head, *t.rows]) for c, cw in zip(r, ws)):
            return [99.0]
        return [max(fit.lines(c, T.HEAD, k, (cw - .16) * 72, i == 0 or (i - 1) in t.strong) for c, cw in zip(r, ws)) * k * 1.15 / 72 + 2 * pad for i, r in enumerate([t.head, *t.rows])]

    def drawn_table(self, t, rect: tuple, cap: float = 18) -> float:
        """Ledger: heavy rule on top, hairlines between the rows, figures bold on the right. Returns its height."""
        x, y, w, h = rect
        k, pad = cap, .05
        while sum(self.need(t, w, k, pad)) > h:
            k -= .5
            if k < 9:
                raise OverflowError(f"slide {len(self.items)} table {t.head}")
        hs = self.need(t, w, k, pad)
        spare = min(.34, (h - sum(hs)) / len(hs))
        ph = next((p for p in self.s.placeholders if p.placeholder_format.idx == 20 and p._element.tag.endswith("}sp")), None)
        gf = ph.insert_table(len(hs), len(t.head)) if ph is not None else self.s.shapes.add_table(len(hs), len(t.head), 0, 0, 100, 100)
        gf.left, gf.top, gf.width, gf.height = (T.emu(v) for v in (x, y, w, sum(hs) + spare * len(hs)))
        gf.name = "Tabelle"
        tb = gf.table
        pr = tb._tbl.tblPr
        sid = pr.find(f"{{{T.AN}}}tableStyleId")
        if sid is None:
            sid = etree.SubElement(pr, f"{{{T.AN}}}tableStyleId")
        sid.text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
        tb.horz_banding = False
        for c, q in zip(tb.columns, t.widths):
            c.width = T.emu(w * q / sum(t.widths))
        for i, r in enumerate([t.head, *t.rows]):
            tb.rows[i].height = T.emu(hs[i] + spare)
            for j, v in enumerate(r):
                c = tb.cell(i, j)
                c.margin_left = T.emu(0 if j == 0 else .08)
                c.margin_right, c.margin_top, c.margin_bottom = T.emu(.08), T.emu(pad), T.emu(pad)
                c.vertical_anchor = MSO_ANCHOR.MIDDLE
                p = c.text_frame.paragraphs[0]
                p.alignment = {"l": PP_ALIGN.LEFT, "r": PP_ALIGN.RIGHT, "c": PP_ALIGN.CENTER}[(t.align or ["l"] + ["r"] * (len(t.head) - 1))[j]]
                base = (i - 1, j) in t.cells
                self.runs(p, v, k if i else max(9, k - 1), "bg1" if base else "accent6" if i == 0 else "tx1")
                for run in p.runs:
                    run.font.name = "+mj-lt"
                    run.font.bold = (i - 1) in t.strong or base or (i > 0 and j > 0 and not t.align)
                if (i - 1, j) in t.links and p.runs and i:
                    p.runs[0].hyperlink.address = t.links[(i - 1, j)]
                tc = c._tc.get_or_add_tcPr()
                pos = 0
                if i == 0:
                    tc.insert(0, etree.fromstring(f'<a:lnT xmlns:a="{T.AN}" w="28575"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill></a:lnT>'))
                    pos = 1
                tc.insert(pos, etree.fromstring(f'<a:lnB xmlns:a="{T.AN}" w="{19050 if (i - 1) in t.strong else 6350}"><a:solidFill><a:schemeClr val="{"tx1" if (i - 1) in t.strong or i == 0 else "accent3"}"/></a:solidFill></a:lnB>'))
                q = t.shade.get((i - 1, j)) if i else None
                if base:      # the base case, as the pitch-book conventions ask, is marked
                    c.fill.solid()
                    c.fill.fore_color.theme_color = THEME["accent1"]
                elif q is not None:
                    c.fill.solid()
                    c.fill.fore_color.theme_color = THEME["accent3"]
                    etree.SubElement(tc.findall(f"{{{T.AN}}}solidFill")[-1][0], f"{{{T.AN}}}alpha").set("val", str(int(8000 + 72000 * q)))
        return sum(hs) + spare * len(hs)

    # ── the slides ──
    def _cover(self, r) -> None:
        self.full(r, (5.35, 0, 7.983, T.H))
        self.write(14, start=14, floor=9)
        t = self.write(0, floor=20)
        y = 1.75 + t + .3
        self.write(15, (T.M, y, 4.3, max(1.2, 6.15 - y)), start=21)
        self.write(16, floor=9)

    def full(self, r, rect: tuple) -> None:
        ph = next(p for p in self.s.placeholders if p.placeholder_format.idx == 13)
        p, _ = self.used[-1]
        if p.get("kind") == "art":
            ph._element.getparent().remove(ph._element)
            self.blocks(rect, f"full{len(self.items)}", "Form Bild")
            return
        pic = ph.insert_picture(io.BytesIO(cut(Path(p["file"]), rect[2] / rect[3])))
        pic.name = "Bild"
        pic._element.nvPicPr.cNvPr.set("descr", f"Symbolbild: {p['title']}")
        r.text[17] = [pictures.credit(p)]
        self.write(17, floor=6)
        c = next(q for q in self.s.placeholders if q.placeholder_format.idx == 17)
        c.fill.solid()
        c.fill.fore_color.theme_color = THEME["tx1"]
        c.text_frame.margin_left = Emu(70000)
        c.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE

    def _divider(self, r) -> None:
        self.full(r, (0, 0, 8.5, T.H))
        self.write(14)
        t = self.write(0, floor=20)
        y = 1.5 + t + .35
        self.line(9.0, y - .1, 3.75, "bg1", 2.25)
        self.write(15, (9.0, y + .12, 3.8, 7.0 - y), start=22)

    def _statement(self, r) -> None:
        self.write(14)
        self.write(0, (T.M, 1.5, 4.4, 5.2), start=40, floor=20)
        self.write(22, floor=8)
        x, w = 6.0, T.W - T.M - 6.0
        extra = [t for b in r.boxes for t in b]
        foot = 1.35
        ph = fit.height([(p.replace("**", ""), 20, False) for p in r.text.get(21, [])], T.BODY, w * 72, 9, 1.04) / 72
        foot = min(1.9, ph + .25)
        top, h = .85, 6.35 - foot - .6
        if r.numbers:
            step = h / len(r.numbers)
            full, widest = w, max(fit.width(b, T.HEAD, self.size([b], T.HEAD, w, step - .58, 96, 24, 0, True), True) / 72 for b, _ in r.numbers)
            if len(r.numbers) < 3 and full - widest <= 1.2:      # few wide figures: the picture goes below them
                step = min(step, 1.75)
                at = top + step * len(r.numbers) + .1
                self.band((x, at, w, h - (at - top) - .1))
            if full - widest > 1.2:      # room beside the figures: a picture from the same set
                w = widest + .15
                self.band((x + w + .3, top, full - w - .3, h - .3))
            for i, (big, small) in enumerate(r.numbers):
                y = top + i * step
                self.line(x, y, w, "tx1", 2.25 if i == 0 else .75)
                k = self.size([big], T.HEAD, w, step - .58, 96, 24, 0, True)
                self.text(x, y + .1, w, k * 1.16 / 72, big, k, "accent1" if "unsere Rechnung" in small or "Basis" in small else "tx1", bold=True, floor=20)
                self.text(x, y + .1 + k * 1.16 / 72, w, .32, small, 16, "accent6", floor=11)
        elif extra:
            self.text(x, top + .2, w, h * .5, extra, 30, "accent1", bold=True, floor=14)
            self.band((x, top + .4 + h * .5, w, h * .5 - .3))
        self.write(21, (x, 6.5 - foot, T.W - T.M - x, foot), start=20)

    def side(self, y: float, paras: list[str], draw, full: bool = False) -> None:
        """Main exhibit on the left, text column on the right; a picture takes the foot of the column when the text is short."""
        h = T.BOTTOM - y
        tw = 3.55
        x = T.W - T.M - tw
        draw((T.M, y, T.CW - tw - .5, h))
        k = self.size(paras, T.BODY, tw, h, 21, 12, 9, False, 1.04)
        used = fit.height([(p.replace("**", ""), k, "**" in p) for p in paras], T.BODY, tw * 72, 9, 1.04) / 72
        self.line(x, y, tw, "tx1", 2.25)
        free = h - used - .35
        self.rec.text[21] = paras
        self.write(21, (x, y + .18, tw, (used + .05) if free > 1.1 else h - .18), start=k, floor=11)
        if free > 1.1:
            self.band((x, y + used + .4, tw, h - used - .4))

    def _chart(self, r) -> None:
        y = self.head()
        self.side(y, r.text.get(21, []), lambda q: self.drawn_chart(r.charts[0], q, 15))

    def _table(self, r) -> None:
        y = self.head()
        self.side(y, r.text.get(21, []), lambda q: self.drawn_table(r.tables[0], q))

    def _wide(self, r) -> None:
        t = r.tables[0] if r.tables else None
        if t is not None and t.head[0] == "Folie":      # strips of this theme carry pictures too: their slides join the index
            for row in t.rows:
                more = next((v for k, v in self.band_on.items() if f"„{k}“" == row[1]), [])
                if more:
                    row[0] += ", " + ", ".join(str(q) for q in more)
                    self.book(row[0], "Bildband auf Folie", "eigene Zählung")
            t.widths = [2.2, 5.0, 2.4, 2.5]
            for row in t.rows:      # the fonts line of theme A does not hold here
                row[1] = "Schriften: Arial und Georgia, Teil von Windows, macOS und Office, nicht eingebettet" if row[1].startswith("Schriften:") else row[1]
        y = self.head()
        if t is None:
            return
        need = sum(self.need(t, T.CW, 16, .05)) + .34 * (len(t.rows) + 1)
        w = T.CW if need > 3.4 or need < 2.9 else T.CW - (3.9 if need > 2 else 6.2)
        while w < T.CW and (sum(self.need(t, w, 10, .05)) > T.BOTTOM - y or sum(self.need(t, w, 12, .05)) >= 99):
            w = min(T.CW, w + 1.0)
        if T.CW - w < 1.6:
            w = T.CW
        got = self.drawn_table(t, (T.M, y, w, T.BOTTOM - y), 17)
        if w < T.CW:
            self.band((T.M + w + .4, y, T.CW - w - .4, T.BOTTOM - y))
        elif T.BOTTOM - y - got > 1.2:
            self.band((T.M, y + got + .25, T.CW, T.BOTTOM - y - got - .25))

    def _charts(self, r) -> None:
        y = self.head()
        h = T.BOTTOM - y
        txt = r.text.get(21, [])
        th = min(1.3, self.size_h(txt, T.CW - .0, 19))
        a, b = (5.9, 5.7)
        top = h - th - .25
        for i, (c, x, w) in enumerate(zip(r.charts[:2], (T.M, T.M + a + .53), (a, b))):
            self.line(x, y, w, "tx1", 2.25)
            self.write(25 + i, (x, y + .1, w, .34), start=15, floor=10)
            self.drawn_chart(c, (x, y + .48, w, top - .5), 13)
        self.write(21, (T.M, y + top + .15, T.CW, th + .1), start=19)

    def size_h(self, paras: list[str], w: float, k: float) -> float:
        return fit.height([(p.replace("**", ""), k, False) for p in paras], T.BODY, w * 72, 9, 1.04) / 72 + .05

    def _tiles(self, r) -> None:
        y = self.head()
        h, n = T.BOTTOM - y, len(r.numbers)
        wide = 6.6 if r.charts else 6.2
        rows = -(-n // 2)
        for i, (big, small) in enumerate(r.numbers):
            cw, rh = wide / 2, h / max(1, rows)
            x, yy = T.M + (i % 2) * cw, y + (i // 2) * rh
            self.line(x, yy, cw - .25, "tx1", 2.25 if i < 2 else .75)
            k = self.size([big], T.HEAD, cw - .3, rh - .55, 38, 18, 0, True)
            self.text(x, yy + .12, cw - .25, k * 1.16 / 72 + .02, big, k, "accent1" if i == 0 else "tx1", bold=True, floor=16)
            self.text(x, yy + .14 + k * 1.16 / 72, cw - .25, rh - k * 1.16 / 72 - .2, small, 15, "accent6", floor=10)
        x = T.M + wide + .35
        w = T.W - T.M - x
        if r.charts:
            self.line(x, y, w, "tx1", 2.25)
            self.write(25, (x, y + .1, w, .34), start=15, floor=10)
            self.drawn_chart(r.charts[0], (x, y + .48, w, h - .5), 13)
        else:
            self.band((x, y, w, h))

    def _columns(self, r) -> None:
        y = self.head()
        h, gap = T.BOTTOM - y, .55
        def used(k: float, idx: int, w: float) -> float:
            return fit.height([(p.replace("**", ""), k, "**" in p) for p in r.text.get(idx, [])], T.BODY, w * 72, 9, 1.04) / 72
        best = None
        for pic in (0.0, 2.6, 3.4, 4.2, 5.2, 6.2, 7.0):      # the widest text that fills, else a picture column from the edge
            w = (T.CW - gap - (pic + .45 if pic else 0)) / 2
            for k in [q / 2 for q in range(44, 23, -1)]:
                if max(used(k, 21, w), used(k, 24, w)) <= h - .55 and not any(fit.wide_word(p.replace("**", ""), T.BODY, k, w * 72) for i in (21, 24) for p in r.text.get(i, [])):
                    share = ((used(k, 21, w) + used(k, 24, w)) * w * .93 + pic * h) / (T.CW * h)
                    if best is None or (share >= TARGET and (best[0] < TARGET or k > best[3] + 1)) or (best[0] < TARGET and share > best[0]):
                        best = (share, pic, w, k)
                    break
        if best is None:
            raise OverflowError(f"slide {len(self.items)} columns")
        _, pic, w, k = best
        hk = min(self.size(r.text[i], T.HEAD, w, .34, 18, 8, 0, True) for i in (25, 26) if r.text.get(i))
        for i, (hd, tx) in enumerate(((25, 21), (26, 24))):
            x = T.M + i * (w + gap)
            self.line(x, y, w, "accent1" if i else "tx1", 2.25)
            self.write(hd, (x, y + .12, w, .34), start=hk, floor=8)
            self.write(tx, (x, y + .55, w, h - .55), start=k, floor=11)
        if pic:
            self.band((T.W - T.M - pic, y, pic, h))

    def _free(self, r) -> None:
        self.head()

    def agenda(self) -> None:
        """Contents: the parts as headlines with their slides, a tall picture beside them."""
        it = self.items[1]
        self.s, self.key, self.refs, self.said, self.rec = it["slide"], "free", [], [], it["rec"]
        real, self.items = self.items, self.items[:2]
        y = self.head()
        groups = [g for g in (classic_slides.G1, classic_slides.G2, classic_slides.G3, classic_slides.G4) if any(x["group"] == g and x["toc"] for x in real)]
        few = sum(1 for x in real if x["toc"]) < 9
        w, h = (4.9 if few else 6.3), T.BOTTOM - y
        cw, rh = w / 2, h / -(-len(groups) // 2)
        for k, g in enumerate(groups):
            x, yy = T.M + (k % 2) * cw, y + (k // 2) * rh
            self.line(x, yy, cw - .3, "accent1" if k == 0 else "tx1", 2.25)
            self.text(x, yy + .12, cw - .3, .42, g, 22, "tx1", bold=True, floor=14)
            rows = [(n, i) for n, i in enumerate(real, 1) if i["group"] == g and i["toc"]]
            step = min(.42, (rh - .75) / max(1, len(rows)))
            for j, (n, i) in enumerate(rows):
                a = self.text(x, yy + .62 + j * step, .5, step, str(n), 17, "accent1", bold=True, name=f"Seite {n}", floor=8)
                b = self.text(x + .5, yy + .62 + j * step, cw - .85, step, i["toc"], 17, "tx1", head=False, floor=8, name=f"Inhalt {n}")
                for bx in (a, b):
                    self.link(bx.text_frame.paragraphs[0].runs[0], i["slide"])
        self.band((T.M + w + .15, y, T.CW - w - .15, h))
        self.said = ["Ein Klick auf einen Eintrag springt zur Folie."]
        self.notes(2)
        self.items = real
        for ph in list(it["slide"].placeholders):
            if ph._element.tag.endswith("}sp") and not ph.text_frame.text.strip():
                ph._element.getparent().remove(ph._element)
        text = escape(f"{self.name} · {H.day(self.m['date'])} · {NOTICE}")
        for el in list(etree.fromstring(f"<r {T.NS}>{T.foot(90, text, False)}</r>")):
            it["slide"].shapes._spTree.append(el)
        self.s = None


def cut(src: Path, ratio: float) -> bytes:
    """The best part of the picture in the wanted shape, at the resolution that is there."""
    from PIL import Image, ImageFilter, ImageOps, ImageStat
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        w, h = im.size
        cw, ch = (w, round(w / ratio)) if w / h <= ratio else (round(h * ratio), h)
        small = im.resize((max(1, w // 8), max(1, h // 8)))
        e, s = small.convert("L").filter(ImageFilter.FIND_EDGES), small.convert("HSV").split()[1]
        best, at = -1.0, (0, 0)
        for i in range(21):
            x, y = (w - cw) * i // 20, (h - ch) * i // 20
            box = (x // 8, y // 8, (x + cw) // 8, (y + ch) // 8)
            v = (min(ImageStat.Stat(e.crop(box)).mean[0], 60) + .35 * ImageStat.Stat(s.crop(box)).mean[0]) * (1 - .25 * abs(i / 20 - .5))
            if v > best:
                best, at = v, (x, y)
        out = io.BytesIO()
        im.crop((*at, at[0] + cw, at[1] + ch)).save(out, "JPEG", quality=92, optimize=True, subsampling=0)
        return out.getvalue()


def make(model: dict, pics: list[dict], out: Path) -> dict:
    return classic_slides.make(model, pics, out, DeckB)
