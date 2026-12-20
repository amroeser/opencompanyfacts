"""Pictures for full slides, chosen by the same rule as in the PDF report (report_pdf.images.choose: by sector, the same for a company
every time, from the prepared set; nothing is downloaded). Cut to 16:9 by rule at the resolution that is there, never enlarged."""
from __future__ import annotations

import io
from pathlib import Path

STEPS = 24


def focus(im) -> float:
    """Where the 16:9 part lies, 0 = top or left end: the part with the most structure and colour, flat background avoided. The left
    side counts half because the text stands there. Edges count less, so that a cut-off motif loses against a centred one."""
    from PIL import ImageFilter, ImageStat
    w, h = im.size
    k = 160 / min(w, h)
    small = im.resize((max(1, round(w * k)), max(1, round(h * k))))
    sw, sh = small.size
    cw, ch = (sw, sw * 9 // 16) if sw * 9 <= sh * 16 else (sh * 16 // 9, sh)
    edges, sat = small.convert("L").filter(ImageFilter.FIND_EDGES), small.convert("HSV").split()[1]
    best, at = -1.0, 0.5
    for i in range(STEPS + 1):
        f = i / STEPS
        x, y = round((sw - cw) * f), round((sh - ch) * f)
        s = 0.0
        for q0, q1, weight in ((0, .45, .5), (.45, 1, 1)):
            box = (x + round(cw * q0), y, x + round(cw * q1), y + ch)
            e, c = ImageStat.Stat(edges.crop(box)), ImageStat.Stat(sat.crop(box))
            s += weight * (min(e.mean[0], 60) + .35 * c.mean[0] + .5 * c.stddev[0])
        s *= 1 - .25 * abs(f - .5)
        if s > best + 1e-9:
            best, at = s, f
    return at


def crop(src: Path) -> tuple[bytes, tuple[int, int]]:
    from PIL import Image, ImageOps
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        w, h = im.size
        cw, ch = (w, w * 9 // 16) if w * 9 <= h * 16 else (h * 16 // 9, h)
        f = focus(im)
        x, y = round((w - cw) * f), round((h - ch) * f)
        im = im.crop((x, y, x + cw, y + ch))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=92, optimize=True, subsampling=0)
        return out.getvalue(), im.size


def credit(p: dict) -> str:
    """Author shortened to fit the line on the slide; the index has the whole name."""
    a = p["author"]
    return f"Bild: {a if len(a) <= 26 else a[:25].rstrip() + '…'}, {p['licence']}, beschnitten"
