"""SVG charts for the report: flat, few colours, direct labels, German number format. Pure functions returning SVG text."""
from __future__ import annotations

import re
from html import escape

from app.report_pdf.lang import L as tr
from app.report_pdf.lang import na

INK, MUTED, LINE, MAIN, SOFT, ACCENT, BAD = "#14212b", "#5f6f7a", "#d5dce0", "#1b5e6b", "#a9c6cb", "#c0612f", "#a3352b"


def de(x: float | None, digits: int = 1) -> str:
    """1234.5 -> 1.234,5 (1,234.5 in an English report); None -> n. v. (n/a)."""
    from app.report_pdf.lang import na, num
    return na() if x is None else num(x, digits)


def pct(x: float | None, digits: int = 1) -> str:
    from app.report_pdf.lang import is_en, na
    return na() if x is None else de(x * 100, digits) + ("%" if is_en() else " %")


def _svg(w: int, h: int, body: str, label: str) -> str:
    return f'<svg class="chart" viewBox="0 0 {w} {h}" role="img" aria-label="{escape(label)}" xmlns="http://www.w3.org/2000/svg">{body}</svg>'


def _t(x: float, y: float, s: str, size: float = 11, anchor: str = "middle", fill: str = INK, weight: int = 400) -> str:
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" fill="{fill}" font-weight="{weight}">{escape(s)}</text>'


def _axis(cx: float, h: float, name: str, bw: float) -> str:
    """Label under a bar: on two lines, and smaller, when the bar is too narrow for it."""
    name = re.sub(r"^LTM (?=\d\d/)", tr("bis ", "to "), name)
    if len(name) * 6 <= bw - 4 or " " not in name:
        return _t(cx, h - 8, name, min(11, max(7, (bw - 4) / max(1, len(name)) / .55)), fill=MUTED)
    a, b = name.rsplit(" ", 1)
    size = min(10, max(7, (bw - 3) / max(len(a), len(b)) / .55))
    return _t(cx, h - 16, a, size, fill=MUTED) + _t(cx, h - 5, b, size, fill=MUTED)


def bars(items: list[tuple[str, float | None]], label: str, fmt=lambda v: de(v, 0), split: int | None = None, w: int = 640, h: int = 230) -> str:
    """Vertical bars with value labels; items from index `split` on are planning figures (lighter)."""
    vals = [v for _, v in items if v is not None]
    if not vals:
        return ""
    top, bottom, left = 26, 30, 6
    hi, lo = max(0.0, *vals), min(0.0, *vals)
    if lo < 0:
        bottom += 14
    span = (hi - lo) or 1.0
    ph = h - top - bottom
    y0 = top + hi / span * ph
    bw = (w - 2 * left) / len(items)
    out = [f'<line x1="{left}" x2="{w - left}" y1="{y0:.1f}" y2="{y0:.1f}" stroke="{LINE}"/>']
    for i, (name, v) in enumerate(items):
        x = left + i * bw
        cx = x + bw / 2
        out.append(_axis(cx, h, name, bw))
        if v is None:
            out.append(_t(cx, y0 - 6, na(), 10, fill=MUTED))
            continue
        bh = abs(v) / span * ph
        y = y0 - bh if v >= 0 else y0
        fill = SOFT if split is not None and i >= split else (BAD if v < 0 else MAIN)
        out.append(f'<rect x="{x + bw * .18:.1f}" y="{y:.1f}" width="{bw * .64:.1f}" height="{max(bh, 1):.1f}" rx="2" fill="{fill}"/>')
        out.append(_t(cx, y - 6 if v >= 0 else y + bh + 13, fmt(v), min(11, max(7, (bw - 2) / max(1, len(fmt(v))) / .6)), weight=600))
    if split is not None and 0 < split < len(items):
        x = left + split * bw
        out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="6" y2="{h - bottom + 4}" stroke="{ACCENT}" stroke-dasharray="3 3"/>')
        out.append(_t(x + 6, 12, tr("Planung", "Plan"), 10, "start", ACCENT, 600))
    return _svg(w, h, "".join(out), label)


def line(items: list[tuple[str, float | None]], label: str, fmt=pct, w: int = 640, h: int = 180) -> str:
    pts = [(i, v) for i, (_, v) in enumerate(items) if v is not None]
    if len(pts) < 2:
        return ""
    lo, hi = min(v for _, v in pts), max(v for _, v in pts)
    pad = (hi - lo) * 0.25 or abs(hi) * 0.1 or 1
    lo, hi = lo - pad, hi + pad
    bw = w / len(items)
    X = lambda i: (i + .5) * bw  # noqa: E731
    Y = lambda v: 22 + (hi - v) / (hi - lo) * (h - 60)  # noqa: E731
    out = [f'<polyline fill="none" stroke="{ACCENT}" stroke-width="2.5" points="{" ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in pts)}"/>']
    for i, (name, _) in enumerate(items):
        out.append(_axis(X(i), h, name, bw))
    for i, v in pts:
        out.append(f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="4" fill="{ACCENT}"/>' + _t(X(i), Y(v) - 10, fmt(v), 11, weight=600))
    return _svg(w, h, "".join(out), label)


def hbars(items: list[tuple[str, float]], label: str, fmt, w: int = 640) -> str:
    items = [x for x in items if x[1] is not None][:8]
    if not items:
        return ""
    hi, rh = max(v for _, v in items) or 1, 34
    h = len(items) * rh + 6
    out = []
    for i, (name, v) in enumerate(items):
        y = i * rh
        out.append(_t(0, y + 12, name[:64], 11, "start", MUTED))
        bw = max(2, v / hi * (w - 130))
        out.append(f'<rect x="0" y="{y + 17}" width="{bw:.1f}" height="11" rx="2" fill="{MAIN}"/>' + _t(bw + 8, y + 27, fmt(v), 11, "start", weight=600))
    return _svg(w, h, "".join(out), label)


def price(points: list[list], marks: list[tuple[str, float, str]], label: str, w: int = 640, h: int = 250) -> str:
    """Weekly closes with horizontal reference lines (name, value, colour)."""
    if len(points) < 10:
        return ""
    ys = [p[1] for p in points] + [v for _, v, _ in marks]
    lo, hi = min(ys) * 0.95, max(ys) * 1.05
    L, R, T, B = 40, 120, 10, 26
    X = lambda i: L + i / (len(points) - 1) * (w - L - R)  # noqa: E731
    Y = lambda v: T + (hi - v) / (hi - lo) * (h - T - B)  # noqa: E731
    out = []
    for k in range(4):
        v = lo + (hi - lo) * k / 3
        out.append(f'<line x1="{L}" x2="{w - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{LINE}" stroke-width=".7"/>' + _t(L - 6, Y(v) + 4, de(v, 0), 10, "end", MUTED))
    seen = set()
    for i, (d, _) in enumerate(points):
        if d[:4] not in seen:
            seen.add(d[:4])
            if len(seen) > 1:
                out.append(_t(X(i), h - 8, d[:4], 10, fill=MUTED))
    out.append(f'<polyline fill="none" stroke="{MAIN}" stroke-width="1.6" points="{" ".join(f"{X(i):.1f},{Y(p[1]):.1f}" for i, p in enumerate(points))}"/>')
    last_y: list[float] = []
    for name, v, colour in sorted(marks, key=lambda m: -m[1]):
        y = Y(v)
        ty = y + 4
        while any(abs(ty - o) < 13 for o in last_y):
            ty += 13
        last_y.append(ty)
        out.append(f'<line x1="{L}" x2="{w - R}" y1="{y:.1f}" y2="{y:.1f}" stroke="{colour}" stroke-dasharray="5 4"/>' + _t(w - R + 6, ty, f"{name} {de(v, 1)}", 10.5, "start", colour, 600))
    return _svg(w, h, "".join(out), label)


def ranges(items: list[dict], ref: float | None, label: str, w: int = 640) -> str:
    """Football field: {name, low, high, mid}; vertical line at the price."""
    items = [i for i in items if i.get("low") is not None and i.get("high") is not None]
    if not items:
        return ""
    lo = min([i["low"] for i in items] + ([ref] if ref is not None else []))
    hi = max([i["high"] for i in items] + ([ref] if ref is not None else []))
    pad = (hi - lo) * 0.08 or 1
    lo, hi = lo - pad, hi + pad
    L, rh = 200, 40
    h = len(items) * rh + 30
    X = lambda v: L + (v - lo) / (hi - lo) * (w - L - 12)  # noqa: E731
    out = []
    for k, i in enumerate(items):
        y = 8 + k * rh
        out.append(_t(L - 12, y + 18, i["name"], 11, "end"))
        x0, x1 = X(i["low"]), X(i["high"])
        out.append(f'<rect x="{x0:.1f}" y="{y + 6}" width="{max(3, x1 - x0):.1f}" height="16" rx="3" fill="{i.get("colour", SOFT)}"/>')
        if i.get("mid") is not None:
            out.append(f'<line x1="{X(i["mid"]):.1f}" x2="{X(i["mid"]):.1f}" y1="{y + 3}" y2="{y + 25}" stroke="{INK}" stroke-width="2"/>')
        out.append(_t(x0, y + 34, de(i["low"], 1), 9.5, "middle", MUTED))
        if x1 - x0 > 34:
            out.append(_t(x1, y + 34, de(i["high"], 1), 9.5, "middle", MUTED))
    if ref is not None:
        out.append(f'<line x1="{X(ref):.1f}" x2="{X(ref):.1f}" y1="4" y2="{h - 22}" stroke="{ACCENT}" stroke-width="1.5" stroke-dasharray="5 4"/>')
        out.append(_t(X(ref), h - 8, f"{tr('Kurs', 'Price')} {de(ref, 2)}", 11, "end" if X(ref) > w - 60 else "middle", ACCENT, 600))
    return _svg(w, h, "".join(out), label)


def tornado(items: list[tuple[str, float, float]], base: float, label: str, w: int = 640) -> str:
    if not items:
        return ""
    lo = min(min(a, b) for _, a, b in items)
    hi = max(max(a, b) for _, a, b in items)
    pad = (hi - lo) * .12 or 1
    lo, hi = lo - pad, hi + pad
    L, rh = 230, 30
    h = len(items) * rh + 26
    X = lambda v: L + (v - lo) / (hi - lo) * (w - L - 12)  # noqa: E731
    out = []
    for k, (name, a, b) in enumerate(items):
        y = k * rh + 4
        out.append(_t(L - 12, y + 15, name, 10.5, "end"))
        for v, colour in ((a, ACCENT), (b, MAIN)):
            x0, x1 = sorted((X(base), X(v)))
            out.append(f'<rect x="{x0:.1f}" y="{y + 3}" width="{max(1, x1 - x0):.1f}" height="16" fill="{colour}"/>')
            out.append(_t(X(v) + (-5 if v < base else 5), y + 15, de(v, 1), 9.5, "end" if v < base else "start", MUTED))
    out.append(f'<line x1="{X(base):.1f}" x2="{X(base):.1f}" y1="0" y2="{h - 22}" stroke="{INK}"/>' + _t(X(base), h - 6, f"{tr('Basiswert', 'Base value')} {de(base, 1)}", 11, weight=600))
    return _svg(w, h, "".join(out), label)
