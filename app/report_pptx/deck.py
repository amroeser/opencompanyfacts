"""One deck while it is built: slides, the ledger of printed numbers, sources, notes. Text that does not fit is made smaller in
steps down to a floor; below the floor the build fails (a test sees it) instead of printing an overflow."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from lxml import etree
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.util import Emu, Pt

from app.report_pdf import html as H
from app.report_pdf.charts import de
from app.report_pptx import fit, pictures
from app.report_pptx import template as T

FLOOR = {"title": 24, "body": 14, "small": 10, "table": 11}
NOTICE = H.NOTICE
THEME = {"tx1": TC.TEXT_1, "bg1": TC.BACKGROUND_1, "tx2": TC.TEXT_2, "bg2": TC.BACKGROUND_2, **{f"accent{i}": getattr(TC, f"ACCENT_{i}") for i in range(1, 7)}}


def look(model: dict, path: str):
    """Value at a dotted path; years may be int or str keys; list positions are numbers."""
    x = model
    for k in path.split("."):
        if isinstance(x, list):
            x = x[int(k)]
        else:
            x = x[k] if k in x else x[int(k)]
    return x


CH = "http://schemas.openxmlformats.org/drawingml/2006/chart"
NB = chr(160)      # no-break space


def glue(t: str) -> str:
    """A number and its unit stay on one line."""
    t = re.sub(r"(\d) (?=%|Bio[.]|Mrd[.]|Mio[.]|[A-Z]{3}\b|Punkte|Euro\b)", r"\1" + NB, t)
    t = re.sub(r"(Bio[.]|Mrd[.]|Mio[.]) (?=[A-Z]{3}\b)", r"\1" + NB, t)
    return t.replace("IDW S 1", f"IDW{NB}S{NB}1").replace("± ", "±" + NB)


class Deck:
    spare = .42
    short = True      # the standard deck: at most twenty slides

    def __init__(self, m: dict, pics: list[dict]):
        self.m, self.pics, self.shown, self.bands, self.last = m, list(pics), 0, 0, ""
        self.h = H.Doc(m, [])          # figures, sources and rules of the PDF report; its pages are not used
        self.cur = m["currency"] or ""
        self.name, self.base = re.sub(r"\s*/[A-Z]{2,3}/$|/$", "", m["company"]["name"]).strip() or m["company"]["name"], m["base"]
        self.prs = T.new()
        self.english: set[str] = set()      # quotes in English: marked for the spelling check
        self.ledger: list[dict] = []
        self.items: list[dict] = []     # one per slide: slide, key, toc, group
        self.sources: list[dict] = []
        self.used: list[tuple[dict, int]] = []
        self.refs: list[str] = []
        self.said: list[str] = []
        self.s = None
        self.key = ""

    # ── sources and numbers ──
    def source(self, key: str, text: str, url: str = "", page=None) -> str:
        """Number of the source in the list, with page; remembered for the source line of the slide."""
        i = next((n for n, s in enumerate(self.sources, 1) if s["key"] == key), 0)
        if not i:
            self.sources.append({"key": key, "text": text, "url": url, "pages": set()})
            i = len(self.sources)
        if page:
            self.sources[i - 1]["pages"].add(int(page))
        ref = f"[{i}]" + (f" S. {page}" if page else "")
        if ref not in self.refs:
            self.refs.append(ref)
        return f"[{i}] {text}" + (f", S. {page}" if page else "")

    def filing(self, fid, page=None) -> str:
        f = (self.m.get("filings") or {}).get(fid or "")
        return self.source(fid, f"{f['title']}, veröffentlicht am {H.day(f['released'])}", f.get("url") or "", page) if f else ""

    def book(self, text: str, label: str, source: str, value=None, path: str = "", calc: str = "") -> str:
        self.ledger.append({"slide": len(self.items), "text": text, "label": label, "source": source or "eigene Berechnung", "value": value, "path": path, "calc": calc})
        return text

    def money(self, x: float | None, short: bool = False) -> str:
        if x is None:
            return "n. v."
        if short and abs(x) >= 1e12:
            return f"{de(x / 1e12, 1)} Bio. {self.cur}"
        return f"{de(x / 1e9, 1)} Mrd. {self.cur}" if abs(x) >= 1e9 and short else f"{de(x / 1e6, 0)} Mio. {self.cur}"

    def src_of(self, code: str, y: int) -> str:
        d = (self.m.get("src") or {}).get(code) or {}
        q = d.get(y) or d.get(str(y)) or {}
        s = self.filing(q.get("filing_id"), q.get("page"))
        return (s + " (abgeleitet)" if q.get("method") == "derived" else s) or "gespeicherte Zahl, aus anderen Angaben abgeleitet"

    LABEL = {"revenue": "Umsatz", "ebit": "Ergebnis vor Zinsen und Steuern (EBIT)", "profit_before_tax": "Ergebnis vor Steuern", "net_income_parent": "Gewinn der Aktionäre",
             "operating_cash_flow": "Mittelzufluss aus dem Geschäft", "capex": "Investitionen", "dividends_paid": "Dividenden", "equity_parent": "Eigenkapital der Aktionäre", "total_assets": "Bilanzsumme",
             "cash": "Kasse", "goodwill": "Firmenwert", "research_development": "Forschung und Entwicklung", "shares": "Aktien", "net_income": "Jahresüberschuss", "d_and_a": "Abschreibungen"}

    def v(self, code: str, y: int):
        return self.h.v(code, y)

    def fig(self, code: str, y: int, short: bool = True) -> str:
        """A reported figure as text."""
        x = self.v(code, y)
        return self.book(self.money(x, short), f"{self.LABEL.get(code, code)} {y}", self.src_of(code, y), x, f"v.{code}.{y}")

    def at(self, path: str, f, label: str, source: str = "") -> str:
        """A value of the calculation as text."""
        x = look(self.m, path)
        return self.book(f(x), label, source or "eigene Berechnung (app.report_pdf)", x, path)

    def calc(self, value: float | None, f, label: str, formula: str, source: str = "") -> str:
        return self.book(f(value), label, source or "eigene Berechnung", value, "", formula)

    def unit(self, codes: list[str], years: list[int]) -> tuple[float, str]:
        """Divisor and word for charts and tables: millions, or billions when a figure has eight digits or more."""
        top = max((abs(self.v(c, y) or 0) for c in codes for y in years), default=0)
        return (1e9, "Mrd.") if top >= 1e12 else (1e6, "Mio.")

    def price(self) -> str:
        p = self.m["price"]
        s = self.source("price", f"Schlusskurse {p['symbol']} ({p['provider']}), nur private Nutzung, Stand {H.day(p['date'])}")
        return self.at("price.close", lambda x: f"{de(x, 2)} {p['currency'] or ''}".strip(), f"Kurs am {H.day(p['date'])}", s)

    # ── slides ──
    def new(self, key: str, toc: str = "", group: str = "") -> None:
        self.finish()
        self.s = self.prs.slides.add_slide(T.layout(self.prs, key))
        self.key, self.refs, self.said = key, [], []
        self.top = T.TOP
        self.items.append({"slide": self.s, "key": key, "toc": toc, "group": group})
        for ph in list(self.s.placeholders):
            if ph.placeholder_format.type is not None and ph.placeholder_format.idx in (11, 12):
                ph._element.getparent().remove(ph._element)

    def finish(self) -> None:
        """Source line, notes, footer, removal of empty placeholders."""
        s, n = self.s, len(self.items)
        if s is None:
            return
        own = any(x["slide"] == n and (x["calc"] or x["path"] or "app.report_content" in x["source"]) and not x["path"].startswith("v.") for x in self.ledger)
        if any(x[0] == 22 for x in T.LAYOUTS[self.key]["ph"]) and (self.refs or own):
            by: dict[str, list[str]] = {}
            for r in self.refs:
                no, _, pg = r.partition(" S. ")
                by.setdefault(no, [])
                if pg and pg not in by[no]:
                    by[no].append(pg)
            parts = [k + (f" S. {', '.join(sorted(v, key=int))}" if v else "") for k, v in sorted(by.items(), key=lambda q: int(q[0][1:-1]))]
            self.put(22, "Quellen: " + "; ".join(parts + (["eigene Berechnung"] if own else [])), floor=10)
        mine, seen = [x for x in self.ledger if x["slide"] == n], []
        for x in mine:
            t = f"{x['label']}: {x['text']}. Quelle: {x['source']}" + (f". Rechnung: {x['calc']}" if x["calc"] else "")
            if t not in seen:
                seen.append(t)
        notes = "\n".join(self.said)
        notes += "\n\nZahlen und Quellen dieser Folie\n" + ("\n".join(f"- {t}" for t in seen) if seen else "Diese Folie nennt keine Zahlen. Quelle: Open Company Facts, eigene Texte.")
        notes += f"\n\nSeitenzahlen sind Seiten der PDF-Datei des Berichts. {NOTICE}."
        s.notes_slide.notes_text_frame.text = notes.strip()
        for st in list(s.shapes._spTree.iter(f"{{{T.P}}}style")):      # the default shape style would add a shadow
            st.getparent().remove(st)
        for ph in list(s.placeholders):
            el = ph._element
            if ph.placeholder_format.idx not in (11, 12) and el.tag.endswith("}sp") and not ph.text_frame.text.strip():
                el.getparent().remove(el)
        if T.LAYOUTS[self.key].get("foot"):
            from xml.sax.saxutils import escape
            text = escape(f"{self.name} · {H.day(self.m['date'])} · {NOTICE}")
            frag = etree.fromstring(f"<r {T.NS}>{T.foot(90, bool(T.LAYOUTS[self.key].get('dark')), text, False)}</r>")
            for el in list(frag):
                s.shapes._spTree.append(el)
        self.s = None

    def say(self, *paras: str) -> None:
        self.said += paras

    def ph(self, idx: int):
        return next(p for p in self.s.placeholders if p.placeholder_format.idx == idx)

    def put(self, idx: int, text: str | list[str], floor: float | None = None, rect: tuple | None = None, start: float | None = None) -> None:
        """Fill a placeholder; smaller in steps when it does not fit. '**x**' at the start of a paragraph is bold."""
        sp = T.spec(self.key, idx)
        _, typ, _, _, w, h, base, font, *_ = sp
        if rect:
            w, h = rect[2], rect[3]
        size = start or base
        paras = [glue(p) for p in (text if isinstance(text, list) else [text])]
        floor = floor or (FLOOR["title"] if typ == "title" else min(base, FLOOR["body"]))
        after, k = (8 if idx in (21, 24) else 0), size
        bold = sp[9]
        plain = [p.replace("**", "") for p in paras]
        while fit.height([(p, k, bold or q.startswith("**")) for p, q in zip(plain, paras)], font, w * 72, after, .92 if typ == "title" else 1) > h * 72 or any(fit.wide_word(p, font, k, w * 72, bold) for p in plain):
            k -= 1
            if k < floor:
                raise OverflowError(f"slide {len(self.items)} placeholder {idx}: {plain}")
        if rect:
            q = self.ph(idx)
            q.left, q.top, q.width, q.height = (T.emu(v) for v in rect)
        tf = self.ph(idx).text_frame
        for i, p in enumerate(paras):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            self.runs(para, p, k if k != base else None, None, self.english)

    @staticmethod
    def runs(para, text: str, size: float | None = None, colour: str | None = None, english: set[str] = frozenset()) -> None:
        pieces = []
        for j, part in enumerate(text.split("**")):
            for q in re.split("(„[^“]*“)", part):
                if q:
                    pieces.append((j, q))
        for j, part in pieces:
            r = para.add_run()
            r.text = part
            bare = part.strip("„“ …").replace(NB, " ")
            r._r.get_or_add_rPr().set("lang", "en-US" if part.startswith("„") and any(e.startswith(bare) for e in english) else "de-DE")
            if size:
                r.font.size = Pt(size)
            if j % 2:
                r.font.bold = True
            if colour:
                r.font.color.theme_color = THEME[colour]

    def title(self, text: str, floor: float | None = None) -> None:
        """Light slides: the content starts right under the title, one line or two."""
        sp = T.spec(self.key, 0)
        full, w0, font0 = glue(text), sp[4] * 72, sp[7]
        n0 = fit.lines(full, font0, sp[6], w0)
        small = next((q for q in (sp[6] - 1, sp[6] - 2, sp[6] - 3) if fit.lines(full, font0, q, w0) < n0), None) if n0 > 1 else None
        if small is None and " " in full and fit.width(NB.join(full.rsplit(" ", 2)[-2:]), font0, sp[6]) <= w0 * .6:      # no single word on the last line, never a broken word
            full = NB.join(full.rsplit(" ", 1))
        self.put(0, full, floor, start=small)
        _, _, _, y, w, _, size, font, *_ = sp
        runs = [r for p in self.ph(0).text_frame.paragraphs for r in p.runs]
        k = max((r.font.size.pt if r.font.size else size for r in runs), default=size)
        n = fit.lines(self.ph(0).text_frame.text, font, k, w * 72)
        self.top = y + n * k * 1.172 * .92 / 72 + (.3 if y < 1 else .45)

    def area(self) -> tuple[float, float, float, float]:
        return T.M, self.top, T.CW, T.BOTTOM - self.top

    def band(self, rect: tuple) -> None:
        """Picture strip beside the content: the same picture set, or the company's own shapes; credited like every picture."""
        x, y, w, h = rect
        n, s = len(self.items), self.s
        if self.pics:
            p = self.pics[self.bands % len(self.pics)]
            import io
            pic = s.shapes.add_picture(io.BytesIO(pictures.strip(Path(p["file"]), w / h, self.bands // len(self.pics))), T.emu(x), T.emu(y), T.emu(w), T.emu(h))
            pic.name = "Bildband"
            pic._element.nvPicPr.cNvPr.set("descr", f"Symbolbild: {p['title']}")
            v = s.shapes.add_shape(1, T.emu(x), T.emu(y), T.emu(w), T.emu(h))      # the same calm veil as on the picture slides
            v.name = "Bildband Schleier"
            v.line.fill.background()
            v.fill.solid()
            v.fill.fore_color.theme_color = THEME["tx2"]
            etree.SubElement(v._element.spPr.find(f".//{{{T.A}}}schemeClr"), f"{{{T.A}}}alpha").set("val", "38000")
            c = self.box(x, y + h - .24, w, .24, pictures.credit(p), 9, "bg1", floor=6, anchor="m", name="Bildband Nachweis")
            c.fill.solid()
            c.fill.fore_color.theme_color = THEME["tx2"]
            etree.SubElement(c._element.spPr.find(f".//{{{T.A}}}schemeClr"), f"{{{T.A}}}alpha").set("val", "75000")
            c.text_frame.margin_left = Emu(50000)
            self.used.append((p, n))
        else:
            r = s.shapes.add_shape(1, T.emu(x), T.emu(y), T.emu(w), T.emu(h))
            r.name = "Bildband"
            r.line.fill.background()
            r.fill.solid()
            r.fill.fore_color.theme_color = THEME["tx2"]
            seed = hashlib.sha256(f"{self.m['company'].get('slug')}:band:{self.bands}".encode()).digest()
            for i, c in enumerate(("accent1", "accent4", "accent3")):
                dia = min(w, h) * (.85, .6, .4)[i]
                o = s.shapes.add_shape(9, T.emu(x + (w - dia) * seed[i] / 255), T.emu(y + (h - dia) * seed[i + 3] / 255), T.emu(dia), T.emu(dia))
                o.name = f"Form Bildband {i + 1}"
                o.line.fill.background()
                o.fill.solid()
                o.fill.fore_color.theme_color = THEME[c]
                etree.SubElement(o._element.spPr.find(f".//{{{T.A}}}schemeClr"), f"{{{T.A}}}alpha").set("val", "70000")
            self.used.append(({"kind": "art"}, n))
        self.bands += 1

    def free(self, kind: str, *prefer: int) -> int | None:
        """First empty placeholder of a kind on this slide."""
        for idx in prefer:
            if any(p.placeholder_format.idx == idx and p._element.tag.endswith("}sp") and not p.text_frame.text for p in self.s.placeholders) and T.spec(self.key, idx)[1] == kind:
                return idx
        return None

    def box(self, x: float, y: float, w: float, h: float, text: str | list[str], size: float, colour: str = "tx1", head: bool = False, bold: bool = False, align: str = "l", anchor: str = "t", floor: float = 10, name: str = ""):
        """Free text box in theme font and colour."""
        font = T.HEAD if head else T.BODY
        paras, k = [glue(p) for p in (text if isinstance(text, list) else [text])], size
        plain = [p.replace("**", "") for p in paras]
        while fit.height([(p, k, bold or "**" in q) for p, q in zip(plain, paras)], font, w * 72) > h * 72 or any(fit.wide_word(p, font, k, w * 72, bold) for p in plain):
            k -= 1
            if k < floor:
                raise OverflowError(f"slide {len(self.items)} box {plain}")
        b = self.s.shapes.add_textbox(T.emu(x), T.emu(y), T.emu(w), T.emu(h))
        if name:
            b.name = name
        tf = b.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
        for i, p in enumerate(paras):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.alignment = {"l": PP_ALIGN.LEFT, "r": PP_ALIGN.RIGHT, "c": PP_ALIGN.CENTER}[align]
            self.runs(para, p, k, colour, self.english)
            for r in para.runs:
                r.font.name = T.font_ref(font)
                if bold:
                    r.font.bold = True
        return b

    def number(self, x: float, y: float, w: float, big: str, small: str, colour: str = "accent1", size: float = 40, small_colour: str = "accent6", small_size: float = 14) -> None:
        self.box(x, y, w, size * 1.3 / 72, big, size, colour, head=True, floor=20, anchor="b")
        self.box(x, y + size * 1.3 / 72 + 0.04, w, 0.62, small, small_size, small_colour, floor=12)

    def close_up(self) -> None:
        """Dark slides: the line above the title moves down when the title has one line only."""
        _, _, _, y, w, h, size, font, *_ = T.spec(self.key, 0)
        runs = self.ph(0).text_frame.paragraphs[0].runs
        k = max(r.font.size.pt if r.font.size else size for r in runs)
        n = fit.lines(self.ph(0).text_frame.text, font, k, w * 72)
        _, _, kx, _, kw, kh, *_ = T.spec(self.key, 14)
        p = self.ph(14)
        p.left, p.top, p.width, p.height = T.emu(kx), T.emu(y + h - n * k * 1.172 * .92 / 72 - kh - .12), T.emu(kw), T.emu(kh)

    # ── pictures ──
    def picture(self) -> None:
        n, s = len(self.items), self.s
        if self.pics:      # in order; when all have been shown, again with another part of each
            p, again = self.pics[self.shown % len(self.pics)], self.shown >= len(self.pics)
            self.shown += 1
            import io
            blob, _ = pictures.crop(Path(p["file"]), again)
            pic = self.ph(13).insert_picture(io.BytesIO(blob))
            pic._element.nvPicPr.cNvPr.set("descr", f"Symbolbild: {p['title']}")
            pic.name = "Bild"
            self.put(17, pictures.credit(p), floor=8)
            self.ph(17).text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT
            self.used.append((p, n))
        else:      # no picture prepared: three circles in theme colours, size and place from the company, drawn by PowerPoint
            self.ph(13)._element.getparent().remove(self.ph(13)._element)
            seed = hashlib.sha256(f"{self.m['company'].get('slug')}:{n}".encode()).digest()
            cols = ["accent1", "accent4", "accent3", "accent2"]
            cols = cols[seed[0] % 4:] + cols[:seed[0] % 4]
            for i, c in enumerate(cols[:3]):
                dia = (7.0, 5.2, 3.2)[i] * (.85 + seed[i + 1] / 850)
                x, y, d = 7.9 + seed[i + 4] / 80, -1.5 + seed[i + 7] / 45, dia
                d = min(d, T.W - x, 7.5 + 2)
                o = s.shapes.add_shape(9, T.emu(x), T.emu(y), T.emu(d), T.emu(d))
                o.name = f"Form {i + 1}"
                o.line.fill.background()
                o.fill.solid()
                o.fill.fore_color.theme_color = THEME[c]
                c_el = o._element.spPr.find(f".//{{{T.A}}}schemeClr")
                etree.SubElement(c_el, f"{{{T.A}}}alpha").set("val", "55000")
                s.shapes._spTree.remove(o._element)
                s.shapes._spTree.insert(2 + i, o._element)
            self.used.append(({"kind": "art"}, n))
        # dark veil from the left, a native shape between picture and text
        v = s.shapes.add_shape(1, 0, 0, T.emu(T.W), T.emu(T.H))
        v.name = "Abdunkelung"
        v.line.fill.background()
        sp = v._element.spPr
        for old in sp.findall(f"{{{T.A}}}solidFill"):
            sp.remove(old)
        g = etree.fromstring(f'<a:gradFill xmlns:a="{T.A}" rotWithShape="1"><a:gsLst><a:gs pos="0"><a:schemeClr val="tx2"><a:alpha val="94000"/></a:schemeClr></a:gs><a:gs pos="42000"><a:schemeClr val="tx2"><a:alpha val="80000"/></a:schemeClr></a:gs>'
                             '<a:gs pos="78000"><a:schemeClr val="tx2"><a:alpha val="12000"/></a:schemeClr></a:gs><a:gs pos="100000"><a:schemeClr val="tx2"><a:alpha val="0"/></a:schemeClr></a:gs></a:gsLst><a:lin ang="0" scaled="0"/></a:gradFill>')
        sp.insert(list(sp).index(sp.find(f"{{{T.A}}}prstGeom")) + 1, g)
        tree = s.shapes._spTree
        tree.remove(v._element)
        at = next((i for i, e in enumerate(tree) if e.tag.endswith("}pic")), None)
        tree.insert(at + 1 if at is not None else 5, v._element)
        if any(p.placeholder_format.idx == 17 and p.text_frame.text for p in s.placeholders):
            c = self.ph(17)     # the credit sits on a small dark label, readable on every picture
            c.fill.solid()
            c.fill.fore_color.theme_color = THEME["tx2"]
            etree.SubElement(c._element.spPr.find(f".//{{{T.A}}}schemeClr"), f"{{{T.A}}}alpha").set("val", "70000")
            c.text_frame.margin_right = Emu(60000)
            c.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE

    # ── charts ──
    def chart(self, kind: str, cats: list[str], series: list[tuple[str, list[float | None], str]], fmt: str, label: str, idx: int | None = 20, rect: tuple | None = None, points: dict[int, str] | None = None, legend: bool = False, lo=None, gap: int = 55, size: int = 14, labels: bool = True):
        digits = len(fmt.split(".")[1].split('"')[0].strip()) if "." in fmt.split('"')[0] else 0
        series = [(n, [None if x is None else float(f"{x:.{digits}f}") for x in xs], c) for n, xs, c in series]      # rounded here, so text and label agree
        legend = legend and len(series) > 1
        data = CategoryChartData(number_format=fmt)
        data.categories = cats
        for name, vals, _ in series:
            data.add_series(name, vals)
        typ = {"column": XL_CHART_TYPE.COLUMN_CLUSTERED, "bar": XL_CHART_TYPE.BAR_CLUSTERED, "line": XL_CHART_TYPE.LINE_MARKERS, "price": XL_CHART_TYPE.LINE, "stack": XL_CHART_TYPE.COLUMN_STACKED}[kind]
        gf = self.ph(idx).insert_chart(typ, data) if idx is not None else self.s.shapes.add_chart(typ, *(T.emu(v) for v in rect), data)
        if rect:
            gf.left, gf.top, gf.width, gf.height = (T.emu(v) for v in rect)
        gf.name = label
        gf._element.nvGraphicFramePr.cNvPr.set("descr", label)
        ch = gf.chart
        ch.has_title = False
        ch.font.size = Pt(size)
        ink = TC.BACKGROUND_1 if T.LAYOUTS[self.key].get("dark") else TC.TEXT_1
        ch.font.color.theme_color = ink
        ch.has_legend = legend
        if legend:
            ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
        va, ca = ch.value_axis, ch.category_axis
        va.visible = False
        va.has_major_gridlines = False
        if lo is not None:
            va.minimum_scale = lo
        vals = [x for _, xs, _ in series for x in xs if x is not None]
        if kind in ("line", "price") and vals:
            sp = (max(vals) - min(vals)) or abs(max(vals)) or 1
            va.minimum_scale, va.maximum_scale = min(vals) - sp * .6, max(vals) + sp * .5
        elif vals and min(vals) >= 0:
            va.minimum_scale = 0
            va.maximum_scale = max(vals) * (1.5 if kind == "bar" and rect and rect[2] < 4.5 else 1.28 if kind == "bar" else 1.14) or 1       # room for the label at the end
        elif vals and kind in ("column", "bar"):      # room for labels on both ends when values are below zero
            hi, lw = max(0, *vals), min(vals)
            va.minimum_scale, va.maximum_scale = lw - (hi - lw) * .3, hi + (hi - lw) * .22
        ca.format.line.color.theme_color = TC.ACCENT_6
        ca.has_major_gridlines = False
        if kind == "price":      # yearly labels, the value axis is shown because there are no labels on the line
            va.visible = True
            va.minimum_scale, va.maximum_scale = None, None
            va.format.line.fill.background()
            va.tick_labels.number_format, va.tick_labels.number_format_is_linked = "#,##0", False
            for tag, v in (("tickLblSkip", max(1, len(cats) // 5)), ("tickMarkSkip", max(1, len(cats) // 5))):
                e = etree.SubElement(ca._element, f"{{{CH}}}{tag}")
                e.set("val", str(v))
                ca._element.find(f"{{{CH}}}noMultiLvlLbl").addprevious(e)
        from pptx.enum.chart import XL_TICK_LABEL_POSITION, XL_TICK_MARK
        ca.major_tick_mark = XL_TICK_MARK.NONE
        ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
        if kind == "bar":
            ca.reverse_order = True
        pl = ch.plots[0]
        if kind not in ("line", "price"):
            pl.gap_width = gap
            pl.vary_by_categories = False
            if kind == "column" and len(series) > 1:
                pl.overlap = -5
        if labels:
            pl.has_data_labels = True
            dl = pl.data_labels
            dl.number_format, dl.number_format_is_linked, dl.show_value = fmt, False, True
            dl.font.size = Pt(size)
            dl.font.color.theme_color = ink
            if kind == "stack":
                dl.position = XL_LABEL_POSITION.CENTER
                dl.font.color.theme_color = TC.BACKGROUND_1
            else:
                dl.position = XL_LABEL_POSITION.ABOVE if kind == "line" else XL_LABEL_POSITION.OUTSIDE_END
        for ser, (_, _, colour) in zip(pl.series, series):
            if kind == "price":
                ser.smooth = False
                ser.format.line.color.theme_color, ser.format.line.width = THEME[colour], Pt(2.5)
                from pptx.enum.chart import XL_MARKER_STYLE
                ser.marker.style = XL_MARKER_STYLE.NONE
            elif kind == "line":
                ser.smooth = False
                ser.format.line.color.theme_color, ser.format.line.width = THEME[colour], Pt(3)
                ser.marker.format.fill.solid()
                ser.marker.format.fill.fore_color.theme_color = THEME[colour]
                ser.marker.format.line.color.theme_color = THEME[colour]
                ser.marker.size = 8
                xs = list(ser.values)
                span = (max(vals) - min(vals)) or 1
                for i, x in enumerate(xs):      # the label goes where the line is not
                    if not labels or x is None:
                        continue
                    a = xs[i - 1] if i and xs[i - 1] is not None else None
                    c = xs[i + 1] if i + 1 < len(xs) and xs[i + 1] is not None else None
                    up, down = [(q - x) / span > .3 for q in (a, c) if q is not None], [(x - q) / span > .3 for q in (a, c) if q is not None]
                    pos = XL_LABEL_POSITION.ABOVE
                    if any(up) and not any(down):
                        pos = XL_LABEL_POSITION.BELOW
                    elif any(up) and any(down):
                        pos = XL_LABEL_POSITION.RIGHT if a is not None and a > x else XL_LABEL_POSITION.LEFT
                    ser.points[i].data_label.position = pos
            else:
                ser.format.fill.solid()
                ser.format.fill.fore_color.theme_color = THEME[colour]
                ser.invert_if_negative = False
                for i, c in (points or {}).items():
                    f = ser.points[i].format.fill
                    f.solid()
                    f.fore_color.theme_color = THEME[c]
                for dpt in ser._element.findall(f"{{{CH}}}dPt"):      # without this PowerPoint paints negative bars white
                    if dpt.find(f"{{{CH}}}invertIfNegative") is None:
                        e = etree.Element(f"{{{CH}}}invertIfNegative")
                        e.set("val", "0")
                        dpt.insert(1, e)
        return gf

    # ── tables ──
    def table(self, head: list[str], rows: list[list[str]], widths: list[float], idx: int = 20, rect: tuple | None = None, size: float = 15, shade: dict[tuple[int, int], float] | None = None, strong: set[int] | None = None, strong_cells: set[tuple[int, int]] | None = None, links: dict[tuple[int, int], str] | None = None, align: list[str] | None = None, floor: float | None = None, pad: float = 0.06):
        _, _, x, y, w, h, *_ = T.spec(self.key, idx)
        if rect:
            x, y, w, h = rect
        tot = sum(widths)
        ws, k = [w * q / tot for q in widths], size
        allrows = [[glue(c) for c in r] for r in (head, *rows)]
        strong, floor = strong or set(), floor or FLOOR["table"]

        def rh(r: list[str], i: int, kk: float) -> float:
            b = i == 0 or (i - 1) in strong
            return max(fit.lines(c, T.BODY, kk, (cw - .18) * 72, b) for c, cw in zip(r, ws)) * kk * 1.22 / 72 + 2 * pad
        while sum(rh(r, i, k) for i, r in enumerate(allrows)) > h or any(fit.wide_word(c, T.BODY, k, (cw - .18) * 72, i == 0) for i, r in enumerate(allrows) for c, cw in zip(r, ws)):
            k -= .5
            if k < floor:
                raise OverflowError(f"slide {len(self.items)} table {head}")
        gf = self.ph(idx).insert_table(len(allrows), len(head))
        gf.name = "Tabelle"
        if rect:
            gf.left, gf.top, gf.width, gf.height = (T.emu(v) for v in rect)
        t = gf.table
        pr = t._tbl.tblPr
        sid = pr.find(f"{{{T.A}}}tableStyleId")
        if sid is None:
            sid = etree.SubElement(pr, f"{{{T.A}}}tableStyleId")
        sid.text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"      # no style, no grid: lines below are set here
        t.horz_banding = False
        for c, cw in zip(t.columns, ws):
            c.width = T.emu(cw)
        hs = [rh(r, i, k) for i, r in enumerate(allrows)]
        spare = min(self.spare, max(0.0, (h - sum(hs)) / len(hs)))
        for i, r in enumerate(allrows):
            t.rows[i].height = T.emu(hs[i] + spare)
            for j, text in enumerate(r):
                c = t.cell(i, j)
                c.margin_left = c.margin_right = T.emu(.08)
                c.margin_top = c.margin_bottom = T.emu(pad)
                c.vertical_anchor = MSO_ANCHOR.MIDDLE
                p = c.text_frame.paragraphs[0]
                a = (align or ["l"] + ["r"] * (len(head) - 1))[j]
                p.alignment = {"l": PP_ALIGN.LEFT, "r": PP_ALIGN.RIGHT, "c": PP_ALIGN.CENTER}[a]
                self.runs(p, text, k, "tx1", self.english)
                for run in p.runs:
                    run.font.bold = i == 0 or (i - 1) in strong or (i - 1, j) in (strong_cells or set())
                if links and (i - 1, j) in links and p.runs:
                    p.runs[0].hyperlink.address = links[(i - 1, j)]
                tc = c._tc.get_or_add_tcPr()
                q = (shade or {}).get((i - 1, j)) if i else None
                colour, wd = ("tx1", 12700) if i == 0 else ("accent3", 6350)
                tc.insert(0, etree.fromstring(f'<a:lnB xmlns:a="{T.A}" w="{wd}"><a:solidFill><a:schemeClr val="{colour}"/></a:solidFill></a:lnB>'))
                if q is not None:
                    c.fill.solid()
                    c.fill.fore_color.theme_color = TC.ACCENT_1
                    etree.SubElement(tc.findall(f"{{{T.A}}}solidFill")[-1][0], f"{{{T.A}}}alpha").set("val", str(int(6000 + 44000 * q)))
        return gf

    def link(self, run, target) -> None:
        """A click on the run jumps to a slide."""
        s = run.part
        rid = s.relate_to(target.part, RT.SLIDE)
        pr = run._r.get_or_add_rPr()
        h = etree.SubElement(pr, f"{{{T.A}}}hlinkClick")
        h.set(f"{{{T.R}}}id", rid)
        h.set("action", "ppaction://hlinksldjump")

    def sections(self) -> None:
        """Named sections in the slide list of PowerPoint."""
        groups: list[tuple[str, list[int]]] = []
        for it, sld in zip(self.items, self.prs.slides._sldIdLst):
            g = it["group"] or (groups[-1][0] if groups else "Einstieg")
            if not groups or groups[-1][0] != g:
                groups.append((g, []))
            groups[-1][1].append(sld.id)
        ns = "http://schemas.microsoft.com/office/powerpoint/2010/main"
        from xml.sax.saxutils import quoteattr
        body = "".join(f'<p14:section name={quoteattr(g)} id="{{0C0F0000-0000-4000-8000-{i:012d}}}"><p14:sldIdLst>' + "".join(f'<p14:sldId id="{x}"/>' for x in ids) + "</p14:sldIdLst></p14:section>" for i, (g, ids) in enumerate(groups, 1))
        ext = etree.fromstring(f'<p:ext xmlns:p="{T.P}" uri="{{521415D9-36F7-43E2-AB2F-B90AF26B5E84}}"><p14:sectionLst xmlns:p14="{ns}">{body}</p14:sectionLst></p:ext>')
        root = self.prs.part._element
        lst = root.find(f"{{{T.P}}}extLst")
        if lst is None:
            lst = etree.SubElement(root, f"{{{T.P}}}extLst")
        lst.append(ext)


def normal(m: dict) -> dict:
    """The model as JSON: the same deck from the database and from a stored file. The names of periods that are no fiscal years (the last
    four quarters, plan years after them) are kept in `labels`, because JSON only keeps their number."""
    labels: dict[str, str] = dict(m.get("labels") or {})

    def walk(x) -> None:
        if isinstance(x, dict):
            for k, v in x.items():
                walk(k)
                walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)
        elif isinstance(x, int) and hasattr(x, "label"):
            labels[str(int(x))] = x.label
    walk(m)
    return {**json.loads(json.dumps(m, default=str)), "labels": labels}


NUM = re.compile(r"\d[\d.,]*\d|\d")
