"""Layout engine: measures the parts of a slide, tries many ways to place them and takes the one that fills the grid best.

Rules: no overflow ever; type as large as fits, up to a cap; content first, a picture strip only where content alone stays under the
target; the previous slide's arrangement costs a little, so slides vary. Cover = measured extent of text, charts and tables and the
strip, as a share of the usable area."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.report_pptx import fit
from app.report_pptx import template as T

TARGET = 0.62
GAP = 0.4


@dataclass
class Text:
    paras: list[str]
    cap: float = 22
    floor: float = 14
    head: str = ""
    colour: str = "accent1"
    kind: str = "text"

    def size(self, w: float, h: float) -> float | None:
        k = self.cap
        hh = .5 if self.head else 0
        ps = [p.replace("**", "") for p in self.paras]
        while k >= self.floor:
            if fit.height([(p, k, q.startswith("**")) for p, q in zip(ps, self.paras)], T.BODY, w * 72, 8) <= (h - hh) * 72 and not any(fit.wide_word(p, T.BODY, k, w * 72) for p in ps):
                return k
            k -= 1
        return None

    def cover(self, w: float, h: float) -> float:
        k = self.size(w, h)
        if k is None:
            return -1
        a = 0.0
        for p, q in zip([x.replace("**", "") for x in self.paras], self.paras):
            n = fit.lines(p, T.BODY, k, w * 72, q.startswith("**"))
            a += (w if n > 1 else min(w, fit.width(p, T.BODY, k) / 72)) * (n * k * 1.22 / 72 + .06)
        return a + (.4 * min(w, fit.width(self.head, T.BODY, 20, True) / 72) if self.head else 0)

    def draw(self, d, r: tuple) -> None:
        x, y, w, h = r
        k = self.size(w, h)
        if self.head:
            idx = d.free("body", *((25, 26) if x < 4 else (26, 25)))
            if idx:
                d.put(idx, self.head, rect=(x, y, w, .42), start=20, floor=12)
            else:
                d.box(x, y, w, .42, self.head, 20, self.colour, bold=True, floor=12)
            y, h = y + .5, h - .5
        idx = d.free("body", 21, 24)
        if idx:
            d.put(idx, self.paras, rect=(x, y, w, h), start=k, floor=self.floor)
        else:
            b = d.box(x, y, w, h, self.paras, k, "tx1", floor=self.floor)
            for p in b.text_frame.paragraphs:
                p.space_after = 101600


@dataclass
class Chart:
    args: tuple
    kw: dict = field(default_factory=dict)
    head: str = ""
    bars: int = 6
    kind: str = "chart"

    def ok(self, w: float, h: float) -> bool:
        rows = self.args[0] == "bar"
        return w >= (3.4 if rows else max(2.6, self.bars * .62)) and h >= (max(1.7, self.bars * .3) if rows else 1.6)

    def cover(self, w: float, h: float) -> float:
        if not self.ok(w, h):
            return -1
        wide = max(6.0 if self.args[0] == "bar" else 3.4, self.bars * 2.0)      # few bars in a very wide frame look empty: only the sensible part counts
        return min(w, wide) * h

    def draw(self, d, r: tuple) -> None:
        x, y, w, h = r
        if self.head:
            idx = d.free("body", *((25, 26) if x < 4 else (26, 25)))
            if idx:
                d.put(idx, self.head, rect=(x, y, w, .36), start=15, floor=10)
            else:
                d.box(x, y, w, .36, self.head, 15, "tx1", bold=True, floor=10)
            y, h = y + .4, h - .4
        idx = d.free("chart", 20, 23)
        size = max(11, min(18, round(10 + w * .75)))
        d.chart(*self.args, idx=idx, rect=(x, y, w, h), **{"size": size, **self.kw})


@dataclass
class Table:
    head_row: list[str]
    rows: list[list[str]]
    widths: list[float]
    kw: dict = field(default_factory=dict)
    cap: float = 22
    floor: float = 12
    limits: list[int | None] | None = None
    kind: str = "table"

    def need(self, w: float, k: float, pad: float, rows) -> float:
        ws = [w * q / sum(self.widths) for q in self.widths]
        strong = self.kw.get("strong") or set()
        if any(fit.wide_word(c, T.BODY, k, (cw - .18) * 72, i == 0 or (i - 1) in strong) for i, r in enumerate([self.head_row, *rows]) for c, cw in zip(r, ws)):
            return 99
        return sum(max(fit.lines(c, T.BODY, k, (cw - .18) * 72, i == 0 or (i - 1) in strong) for c, cw in zip(r, ws)) * k * 1.22 / 72 + 2 * pad for i, r in enumerate([self.head_row, *rows]))

    def cut(self, f: float) -> list[list[str]]:
        from app.report_pptx.chapters import short
        return [[short(x, int(n * f)) if n else x for x, n in zip(r, self.limits or [None] * len(r))] for r in self.rows]

    def plan(self, w: float, h: float) -> tuple[float, list[list[str]]] | None:
        for f in (1.0, .8, .62, .48, .36) if self.limits else (1.0,):
            rows, k = self.cut(f), self.cap
            while k >= self.floor:
                if self.need(w, k, .06, rows) <= h:
                    return k, rows
                k -= .5
        return None

    def cover(self, w: float, h: float) -> float:
        p = self.plan(w, h)
        if not p:
            return -1
        k, rows = p
        return w * min(h, self.need(w, k, .06, rows) + .42 * (len(rows) + 1))

    def draw(self, d, r: tuple) -> None:
        k, rows = self.plan(r[2], r[3])
        d.table(self.head_row, rows, self.widths, rect=r, size=k, floor=self.floor, pad=.06, **self.kw)


@dataclass
class Figure:
    """A large key figure with its caption."""
    big: str
    small: str
    colour: str = "accent1"
    kind: str = "figure"

    def size(self, w: float, h: float) -> float | None:
        k = 72
        while k >= 24:
            if fit.width(self.big, T.HEAD, k) <= w * 72 and k * 1.3 / 72 + fit.lines(self.small, T.BODY, 16, w * 72) * 16 * 1.22 / 72 + .05 <= h:
                return k
            k -= 2
        return None

    def cover(self, w: float, h: float) -> float:
        k = self.size(w, h)
        return -1 if k is None else min(w, fit.width(self.big, T.HEAD, k) / 72 + .2) * (k * 1.3 / 72) + .3 * min(w, fit.width(self.small, T.BODY, 16) / 72)

    def draw(self, d, r: tuple) -> None:
        x, y, w, h = r
        k = self.size(w, h)
        d.box(x, y, w, k * 1.3 / 72, self.big, k, self.colour, head=True, floor=20, anchor="b")
        d.box(x, y + k * 1.3 / 72 + .05, w, h - k * 1.3 / 72 - .05, self.small, 16, "accent6", floor=12)


def split(r: tuple, parts: list[float], vertical: bool = False, gap: float = GAP) -> list[tuple]:
    x, y, w, h = r
    n, tot = len(parts), sum(parts)
    out, at = [], 0.0
    room = (h if vertical else w) - gap * (n - 1)
    for p in parts:
        s = room * p / tot
        out.append((x, y + at, w, s) if vertical else (x + at, y, s, h))
        at += s + gap
    return out


def ways(n: int, r: tuple) -> list[tuple[str, list[tuple]]]:
    """Arrangements of n parts in a rectangle."""
    if n == 1:
        return [("full", [r])]
    if n == 2:
        return [(f"cols{a}", split(r, [a, 100 - a])) for a in (50, 58, 64, 70)] + [("cols36", split(r, [36, 64]))] + [(f"rows{a}", split(r, [a, 100 - a], True, .25)) for a in (50, 62, 72)]
    if n == 3:
        out = [("three", split(r, [1, 1, 1]))]
        for a in (40, 50, 60):
            le, ri = split(r, [a, 100 - a])
            out += [(f"one-two{a}", [le, *split(ri, [1, 1], True, .25)]), (f"two-one{a}", [*split(le, [1, 1], True, .25), ri])]
        for a in (30, 62, 72):
            up, lo = split(r, [a, 100 - a], True, .25)
            out.append((f"top-two{a}", [*split(up, [1, 1]), lo]))
            out.append((f"row-two{a}", [up, *split(lo, [1, 1])]))
        return out
    if n == 4:
        a, b = split(r, [1, 1], True, .3)
        le, ri = split(r, [42, 58])
        return [("grid", [*split(a, [1, 1]), *split(b, [1, 1])]), ("figures-one", [*split(le, [1, 1, 1], True, .2), ri])]
    cols = 3
    rows = -(-n // cols)
    out = []
    for q in split(r, [1] * rows, True, .3):
        out += split(q, [1] * cols)
    return [("grid3", out[:n])]


def solve(d, blocks: list, band: bool | None = None) -> tuple[float, str, list[tuple], tuple | None]:
    """Best arrangement: (score, name, rectangles, strip)."""
    r = d.area()
    total = r[2] * r[3]
    strips: list[tuple[str, tuple, tuple | None]] = [("", r, None)]
    if band is not False:
        for s in (2.2, 3.0, 4.0, 5.0, 6.0, 7.0):
            a, b = split(r, [r[2] - s - GAP, s])
            strips.append((f"+right{s}", a, b))
        for s in (1.1, 1.6):
            a, b = split(r, [r[3] - s - .25, s], True, .25)
            strips.append((f"+below{s}", a, b))
    best = None
    for tag, inner, strip in strips:
        for name, rects in ways(len(blocks), inner):
            caps = [(b, b.cap) for b in blocks if b.kind == "text"]
            ts = [b.size(q[2], q[3]) for b, q in zip(blocks, rects) if b.kind == "text"]
            if len(ts) > 1 and None not in ts:      # measured as it will be drawn: one type size, give or take three points
                for b, _ in caps:
                    b.cap = min(b.cap, min(ts) + 3)
            got = [b.cover(q[2], q[3] - (.4 if b.kind == "chart" and b.head else 0)) for b, q in zip(blocks, rects)]
            for b, v in caps:
                b.cap = v
            if any(g < 0 for g in got):
                continue
            own = sum(got) / total
            share = own + (strip[2] * strip[3] / total if strip else 0)
            sizes = [b.size(q[2], q[3]) for b, q in zip(blocks, rects) if b.kind == "text"] + [b.plan(q[2], q[3])[0] for b, q in zip(blocks, rects) if b.kind == "table"]
            texts = [b.size(q[2], q[3]) for b, q in zip(blocks, rects) if b.kind == "text"]
            score = min(share, .9) + .35 * own + .006 * sum(min(s, 20) - 14 for s in sizes) / max(1, len(sizes)) * 5
            if len(texts) > 1:      # one slide, one type size: far apart sizes cost
                score -= .035 * (max(texts) - min(texts))
            if strip and own >= TARGET and not band:
                score -= .5
            if band and strip:
                score += .4
            if share < TARGET:
                score -= 1 - share
            if name + tag == d.last:
                score -= .04
            if best is None or score > best[0] + 1e-9:
                best = (score, name + tag, rects, strip)
    if best is None:
        raise OverflowError(f"slide {len(d.items)}: no arrangement fits")
    return best


def arrange(d, blocks: list, band: bool | None = None) -> None:
    blocks = [b for b in blocks if b is not None]
    while True:
        try:
            _, name, rects, strip = solve(d, blocks, band)
            break
        except OverflowError:      # texts too long for any arrangement: shorten the longest line, then drop the last one and say so
            t = max((b for b in blocks if b.kind == "text"), key=lambda b: sum(map(len, b.paras)), default=None)
            if t is None:
                raise
            from app.report_pptx.chapters import short
            i = max(range(len(t.paras)), key=lambda j: len(t.paras[j]))
            if len(t.paras[i]) > 110:
                t.paras[i] = short(t.paras[i], int(len(t.paras[i]) * .75))
            elif len(t.paras) > 2:
                t.paras = [*t.paras[:-2], "Weitere Punkte stehen im Bericht."] if t.paras[-1].startswith("Weitere") else [*t.paras[:-1], "Weitere Punkte stehen im Bericht."]
            else:
                raise
    texts = [b.size(q[2], q[3]) for b, q in zip(blocks, rects) if b.kind == "text"]
    for b in blocks:
        if b.kind == "text" and len(texts) > 1:
            b.cap = min(b.cap, min(texts) + 3)
    for b, q in zip(blocks, rects):
        b.draw(d, q)
    if strip:
        d.band(strip)
    d.last = name


def measure(prs, key_of: list[str]) -> list[tuple[int, float]]:
    """Cover per content slide, from the finished file: union of the measured extents on a grid of a tenth of an inch."""
    out = []
    for n, (s, key) in enumerate(zip(prs.slides, key_of), 1):
        if key in ("cover", "divider"):
            continue
        t = s.shapes.title
        size = next((r.font.size.pt for p in t.text_frame.paragraphs for r in p.runs if r.font.size), T.spec(key, 0)[6])
        x0, x1 = T.M, T.W - T.M
        y0 = T.spec(key, 0)[3] + fit.lines(t.text_frame.text, T.HEAD, size, T.spec(key, 0)[4] * 72) * size * 1.172 * .92 / 72 + (.3 if T.spec(key, 0)[3] < 1 else .45)
        y1 = T.BOTTOM
        nx, ny = round((x1 - x0) * 10), round((y1 - y0) * 10)
        grid = [[False] * nx for _ in range(ny)]

        def mark(x: float, y: float, w: float, h: float, g=grid, nx=nx, ny=ny, x0=x0, y0=y0) -> None:
            for j in range(max(0, round((y - y0) * 10)), min(ny, round((y + h - y0) * 10))):
                for i in range(max(0, round((x - x0) * 10)), min(nx, round((x + w - x0) * 10))):
                    g[j][i] = True
        for sh in s.shapes:
            idx = sh.placeholder_format.idx if sh.is_placeholder else None
            if idx in (0, 11, 12, 14, 17, 22):
                continue
            x, y, w, h = (v / 914400 for v in (sh.left, sh.top, sh.width, sh.height))
            if sh.has_chart or sh.name == "Bildband":
                mark(x, y, w, h)
            elif sh.has_table:
                mark(x, y, w, sum(r.height for r in sh.table.rows) / 914400)
            elif sh.has_text_frame and sh.text_frame.text.strip():
                cy = y
                for p in sh.text_frame.paragraphs:
                    k = next((r.font.size.pt for r in p.runs if r.font.size), T.spec(key, idx)[6] if idx is not None else 18)
                    font = T.HEAD if any(r.font.name == "+mj-lt" for r in p.runs) else T.BODY
                    bold = any(r.font.bold for r in p.runs)
                    ln = fit.lines(p.text, font, k, w * 72, bold)
                    tw = w if ln > 1 else min(w, fit.width(p.text, font, k, bold) / 72)
                    ph = ln * k * fit.LINE[font] / 72
                    from pptx.enum.text import PP_ALIGN
                    mark(x + w - tw if p.alignment == PP_ALIGN.RIGHT else x, cy, tw + .12, ph + .1)
                    cy += ph + (8 / 72 if idx in (21, 24) or (p.space_after or 0) else 0)
        out.append((n, sum(map(sum, grid)) / (nx * ny) if nx * ny else 1.0))
    return out
