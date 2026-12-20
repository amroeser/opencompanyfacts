"""Pictures for full slides, chosen by the same rule as in the PDF report (report_pdf.pictures.choose: by sector, the same for a company
every time, from the prepared set; nothing is downloaded). Cut to 16:9 by rule at the resolution that is there, never enlarged."""
from __future__ import annotations

import io
import os
from pathlib import Path

STEPS = 24


def lettering(im):
    """Mask of small white colourless marks (scale bars, labels); None when white belongs to the motif itself."""
    from PIL import ImageChops
    _, s, v = im.convert("HSV").split()
    m = ImageChops.multiply(s.point(lambda q: 255 if q < 22 else 0), v.point(lambda q: 255 if q > 236 else 0))
    n = m.histogram()[255]
    return m if 0 < n < .006 * im.size[0] * im.size[1] and n > 60 else None


def focus(im, avoid: float | None = None) -> float:
    """Where the 16:9 part lies, 0 = top or left end: the part with the most structure and colour, flat background avoided. The left
    side counts half because the text stands there. Edges count less, so that a cut-off motif loses against a centred one."""
    from PIL import ImageFilter, ImageStat
    w, h = im.size
    k = 160 / min(w, h)
    small = im.resize((max(1, round(w * k)), max(1, round(h * k))))
    marks = lettering(im)
    sw, sh = small.size
    cw, ch = (sw, sw * 9 // 16) if sw * 9 <= sh * 16 else (sh * 16 // 9, sh)
    edges, sat = small.convert("L").filter(ImageFilter.FIND_EDGES), small.convert("HSV").split()[1]
    best, at = -1.0, 0.5 if avoid is None or avoid < 0.3 else 0.0
    for i in range(STEPS + 1):
        f = i / STEPS
        if avoid is not None and abs(f - avoid) < 0.3:      # a second look at the same picture shows another part
            continue
        x, y = round((sw - cw) * f), round((sh - ch) * f)
        s = 0.0
        for q0, q1, weight in ((0, .45, .5), (.45, 1, 1)):
            box = (x + round(cw * q0), y, x + round(cw * q1), y + ch)
            e, c = ImageStat.Stat(edges.crop(box)), ImageStat.Stat(sat.crop(box))
            s += weight * (min(e.mean[0], 60) + .35 * c.mean[0] + .5 * c.stddev[0])
        s *= 1 - .25 * abs(f - .5) if avoid is None else 1
        if marks is not None:
            bx, by = round(x / k), round(y / k)
            if marks.crop((bx, by, min(w, bx + round(cw / k)), min(h, by + round(ch / k)))).histogram()[255] > 20:
                s *= .35
        if s > best + 1e-9:
            best, at = s, f
    return at


def accent(src: Path) -> float | None:
    """Hue (0 to 1) of the strongest colour of a picture: pixels counted by saturation; None for a grey picture."""
    from PIL import Image
    with Image.open(src) as im:
        px = list(im.convert("HSV").resize((48, 48)).getdata())
    bins = [0.0] * 24
    for h, s, v in px:
        if v > 50 and s > 60:
            bins[h * 24 // 256] += s * v
    return (bins.index(max(bins)) + .5) / 24 if max(bins) > 0 else None


def strip(src: Path, ratio: float, n: int) -> bytes:
    """A close-up of the given width to height: the places with the most structure and colour, flat ground loses. n takes the next best
    place that does not overlap much, so no two bands look the same."""
    from PIL import Image, ImageFilter, ImageOps, ImageStat
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        w, h = im.size
        ch = min(h * .55, w * .95 / ratio)
        cw = ch * ratio
        k = 200 / max(w, h)
        small = im.resize((round(w * k), round(h * k)))
        edges, sat = small.convert("L").filter(ImageFilter.FIND_EDGES), small.convert("HSV").split()[1]
        got, marks = [], lettering(im)
        for a in range(7):
            for b in range(7):
                x, y = (w - cw) * a / 6, (h - ch) * b / 6
                box = tuple(round(v * k) for v in (x, y, x + cw, y + ch))
                e, c = ImageStat.Stat(edges.crop(box)), ImageStat.Stat(sat.crop(box))
                got.append((min(e.mean[0], 60) + .35 * c.mean[0] - .25 * c.stddev[0] - (200 if marks is not None and marks.crop((round(x), round(y), round(x + cw), round(y + ch))).histogram()[255] > 20 else 0), x, y))
        got.sort(key=lambda q: (-q[0], q[1], q[2]))
        places: list[tuple[float, float, float]] = []
        for g in got:
            if all(max(0, cw - abs(g[1] - p[1])) * max(0, ch - abs(g[2] - p[2])) < .5 * cw * ch for p in places):
                places.append(g)
        _, x, y = places[n % min(3, len(places))]
        im = im.crop((round(x), round(y), round(x + cw), round(y + ch)))
        im.thumbnail((1000, 1000))      # a strip is small on the slide: never enlarged
        out = io.BytesIO()
        im.save(out, "JPEG", quality=86, optimize=True)
        return out.getvalue()


def original(src: Path) -> Path:
    """The stored picture itself when it lies beside its A4 crop: a wide crop from it is sharper."""
    o = src.with_name(src.name.replace(".a4.jpg", ".jpg"))
    return o if o.exists() else src


def crop(src: Path, again: bool = False) -> tuple[bytes, tuple[int, int]]:
    """The 16:9 crop, kept beside the picture: finding the focus takes a tenth of a second per picture and the deck is built in both
    languages. Same input, same bytes; where the folder is read-only it is made again."""
    from PIL import Image
    o = original(src)
    kept = o.with_name(f"{o.stem}.169{'b' if again else ''}.jpg")
    try:
        if kept.stat().st_mtime >= o.stat().st_mtime:
            blob = kept.read_bytes()
            with Image.open(io.BytesIO(blob)) as im:
                return blob, im.size
    except OSError:
        pass
    blob, size = _crop(o, again)
    try:
        tmp = kept.with_name(f".{kept.name}.{os.getpid()}")
        tmp.write_bytes(blob)
        os.replace(tmp, kept)
    except OSError:
        pass
    return blob, size


def _crop(o: Path, again: bool) -> tuple[bytes, tuple[int, int]]:
    from PIL import Image, ImageOps
    with Image.open(o) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((1920, 4000))
        w, h = im.size
        cw, ch = (w, w * 9 // 16) if w * 9 <= h * 16 else (h * 16 // 9, h)
        f = focus(im)
        if again:
            f = focus(im, f)
        x, y = round((w - cw) * f), round((h - ch) * f)
        im = im.crop((x, y, x + cw, y + ch))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=92, optimize=True, subsampling=0)
        return out.getvalue(), im.size


def credit(p: dict) -> str:
    """Author shortened to fit the line on the slide; the index has the whole name."""
    a = p["author"]
    return f"Bild: {a if len(a) <= 26 else a[:25].rstrip() + '…'}, {p['licence']}, beschnitten"
