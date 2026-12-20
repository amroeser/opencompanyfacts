"""Own artwork in the look of polarised crystals, drawn with numpy. No source, no licence, no network.

The same company and page always give the same picture (seed = SHA-256 of slug and number). Colours of the crystal styles
come from the physics of the real photographs: white light between crossed polarisers, with the path difference of a
birefringent layer (Michel-Levy colours). `prepare` draws ahead into the cache; a page takes a few seconds.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

SIZE = (1240, 1754)          # A4 at 150 dpi, as images.crop_a4
STYLES = ("spherulite", "feather", "blades", "lamella")
DUOTONES = [((10, 22, 30), (38, 92, 104), (214, 158, 88), (247, 226, 188)), ((14, 12, 34), (66, 48, 110), (206, 96, 92), (250, 214, 170)),
            ((8, 24, 20), (30, 96, 82), (170, 176, 92), (240, 234, 196)), ((20, 14, 12), (96, 52, 34), (212, 130, 62), (250, 222, 170)),
            ((8, 14, 34), (24, 66, 130), (96, 170, 196), (236, 240, 232))]


def rng(seed: str, n: int) -> np.random.Generator:
    return np.random.default_rng(int.from_bytes(hashlib.sha256(f"{seed}:{n}".encode()).digest()[:8], "big"))


def noise(r: np.random.Generator, x: np.ndarray, y: np.ndarray, octaves: int = 5, gain: float = 0.5) -> np.ndarray:
    """Smooth value noise (about -1..1) at the coordinates x, y; cells of size 1."""
    out, amp, total = np.zeros_like(x), 1.0, 0.0
    for o in range(octaves):
        grid = r.uniform(-1, 1, (64, 64)).astype(np.float32)
        u, v = x * 2 ** o + o * 11.3, y * 2 ** o + o * 7.7
        i, j = np.floor(u).astype(np.int32), np.floor(v).astype(np.int32)
        fu, fv = u - i, v - j
        fu, fv = fu * fu * (3 - 2 * fu), fv * fv * (3 - 2 * fv)
        g = lambda a, b: grid[b % 64, a % 64]  # noqa: B023, E731
        out += amp * ((g(i, j) * (1 - fu) + g(i + 1, j) * fu) * (1 - fv) + (g(i, j + 1) * (1 - fu) + g(i + 1, j + 1) * fu) * fv)
        total += amp
        amp *= gain
    return out / total


def _levy() -> np.ndarray:
    """RGB of the interference colour for path differences 0..2600 nm (crossed polarisers, white light)."""
    d = np.arange(2600, dtype=np.float64)[:, None]
    wl = np.linspace(400, 700, 31)[None, :]
    inten = np.sin(np.pi * d / wl) ** 2
    bell = lambda m, s: np.exp(-((wl - m) / s) ** 2)  # noqa: E731
    sens = np.stack([bell(600, 45) + 0.25 * bell(440, 22), bell(545, 42), bell(452, 30)], 0)[:, 0, :]
    rgb = inten @ (sens / sens.sum(1, keepdims=True)).T
    return np.clip(rgb, 0, 1) ** (1 / 1.7)


LEVY = _levy().astype(np.float32)


def levy(delta: np.ndarray) -> np.ndarray:
    return LEVY[np.clip(delta, 0, 2599).astype(np.int32)]


def _grid(w: int, h: int):
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    return x / w, y / w


def _cells(r, x, y, n: int, spread: float = 0.12):
    """Growth cells: for every pixel the winning seed, its distance, and how close the border is."""
    ratio = float(y.max())
    px, py = r.uniform(-0.15, 1.15, n), r.uniform(-0.15, ratio + 0.15, n)
    late = r.uniform(0, spread, n)
    best, second = np.full(x.shape, 9.0, np.float32), np.full(x.shape, 9.0, np.float32)
    who = np.zeros(x.shape, np.int32)
    for k in range(n):
        d = np.hypot(x - px[k], y - py[k]) + late[k]
        m = d < best
        second = np.where(m, best, np.minimum(second, d))
        best = np.where(m, d, best)
        who = np.where(m, k, who)
    return who, best - late[who].astype(np.float32), second - best, px[who].astype(np.float32), py[who].astype(np.float32)


def spherulite(r, w, h) -> np.ndarray:
    """Round crystals that grew until they met, with the dark cross of crossed polarisers."""
    x, y = _grid(w, h)
    xw, yw = x + 0.05 * noise(r, x * 3, y * 3, 4), y + 0.05 * noise(r, x * 3 + 9, y * 3, 4)
    who, d, edge, cx, cy = _cells(r, xw, yw, int(r.integers(4, 10)), 0.25)
    th = np.arctan2(yw - cy, xw - cx)
    fibre = noise(r, np.cos(th) * 14 + who * 3.1, np.sin(th) * 14 + d * 1.5, 5, 0.65)
    fine = noise(r, np.cos(th) * 60 + who, np.sin(th) * 60 + d * 4, 4, 0.6)
    band = noise(r, d * 24 + who * 5.3, who * 1.7 + 0.15 * fibre, 4, 0.6)           # irregular growth rings
    delta = r.uniform(250, 900) + r.uniform(500, 1500) * d + 260 * band + 120 * fibre + 80 * fine + r.uniform(-250, 250, 64)[who % 64]
    cross = np.sin(2 * (th + 0.12 * fibre + r.uniform(0, np.pi))) ** 2
    img = levy(delta) * (0.06 + 1.0 * cross ** 0.75 * (0.8 + 0.35 * fine + 0.2 * band))[..., None]
    return img * (0.2 + 0.8 * np.clip(edge * 110, 0, 1))[..., None]


def feather(r, w, h) -> np.ndarray:
    """Long curved blades, as vitamin C or amino acids crystallise from the melt."""
    x, y = _grid(w, h)
    a = r.uniform(0, np.pi)
    u, v = x * np.cos(a) + y * np.sin(a), -x * np.sin(a) + y * np.cos(a)
    bend = 0.28 * noise(r, u * 1.6, v * 1.6, 2)
    v = v + bend
    blade = v * r.uniform(6, 11) + 0.9 * noise(r, u * 1.1, v * 3, 3)
    k = np.floor(blade).astype(np.int32)
    f = blade - k
    per = r.uniform(0, 1, 512).astype(np.float32)[k % 512]
    fibre = noise(r, u * 5 + per * 40, v * 160, 4)
    grain = noise(r, u * 30, v * 420, 3)
    delta = 180 + 1050 * per + 520 * f * (0.4 + per) + 260 * fibre + 130 * grain + 300 * noise(r, u * 1.3, v * 2, 3)
    angle = np.pi * (0.15 + 0.35 * per) + 0.5 * fibre + 0.8 * bend
    img = levy(delta) * (0.22 + 0.85 * np.sin(2 * angle) ** 2)[..., None]
    crack = np.clip(np.minimum(f, 1 - f) * 16, 0, 1)
    return img * (0.18 + 0.82 * crack * (0.8 + 0.2 * np.clip(fibre + 0.5, 0, 1)))[..., None]


def blades(r, w, h) -> np.ndarray:
    """Fans of flat crystal plates with sharp edges and muted colours, dark in the depth."""
    x, y = _grid(w, h)
    img = np.zeros((h, w, 3), np.float32)
    shade = np.ones((h, w), np.float32)
    base, sweep = r.uniform(0, np.pi), noise(r, x * 1.1, y * 1.1, 3)
    for k in range(5):
        a = base + r.uniform(-0.5, 0.5)
        u, v = x * np.cos(a) + y * np.sin(a), -x * np.sin(a) + y * np.cos(a) + 0.35 * sweep + r.uniform()
        s = v * r.uniform(3.0, 6.5) + 0.35 * noise(r, u * 2, v * 9, 4)
        i = np.floor(s).astype(np.int32)
        f = s - i
        per, depth = (r.uniform(0, 1, 256).astype(np.float32)[i % 256] for _ in range(2))
        line = noise(r, u * 1.5 + i * 2.3, v * 120, 4, 0.6)
        col = levy(150 + 1500 * per + 420 * f + 130 * line + 260 * noise(r, u * 2, v * 4 + i, 3))
        lum = (0.15 + 0.85 * (1 - f) ** 0.8) * (0.55 + 0.45 * depth + 0.22 * line)
        show = depth > (0.0 if k == 0 else 0.62)
        cut = np.clip(f * 30, 0, 1)
        img = np.where(show[..., None], col * (lum * cut)[..., None], img)
        shade = np.where(show, 1, shade * (0.6 + 0.4 * np.clip(noise(r, x * 3, y * 3, 2) + 0.6, 0, 1)))
    grey = img.mean(2, keepdims=True)
    return (0.72 * img + 0.28 * grey) * shade[..., None]


def lamella(r, w, h) -> np.ndarray:
    """Etched metal: grains, each with its own direction of fine plates, in two tones."""
    x, y = _grid(w, h)
    xw, yw = x + 0.045 * noise(r, x * 5, y * 5, 5), y + 0.045 * noise(r, x * 5 + 5, y * 5, 5)
    who, d, edge, _, _ = _cells(r, xw, yw, int(r.integers(10, 26)), 0.05)
    ang = r.uniform(0, np.pi, 64).astype(np.float32)[who % 64]
    tone = r.uniform(0, 1, 64).astype(np.float32)[(who * 7) % 64]
    u, v = x * np.cos(ang) + y * np.sin(ang), -x * np.sin(ang) + y * np.cos(ang) + 0.02 * noise(r, x * 4, y * 4, 3)
    plates = noise(r, u * 5 + who * 3.7, v * 46 + who, 4, 0.6)
    edges = np.abs(np.mod(plates * 5, 1) - 0.5)
    light = 0.30 + 0.35 * tone * np.abs(np.sin(2 * ang)) + 0.5 * plates + 0.35 * edges + 0.10 * noise(r, x * 120, y * 120, 2)
    return _ramp(r, light) * (0.25 + 0.75 * np.clip(edge * 160, 0, 1))[..., None]


def _ramp(r, t: np.ndarray) -> np.ndarray:
    pal = np.array(DUOTONES[int(r.integers(len(DUOTONES)))], np.float32) / 255
    pos = np.clip(t, 0, 1) * (len(pal) - 1)
    i = np.minimum(pos.astype(np.int32), len(pal) - 2)
    f = (pos - i)[..., None]
    return pal[i] * (1 - f) + pal[i + 1] * f


def draw(seed: str, n: int = 0, size: tuple[int, int] = SIZE, style: str | None = None):
    """PIL image. Styles follow each other, so the pages of one report differ."""
    from PIL import Image
    w, h = size
    first = hashlib.sha256(seed.encode()).digest()[0]
    style = style or STYLES[(first + n) % len(STYLES)]
    img = np.clip(globals()[style](rng(seed, n), w, h), 0, 1)
    lo, hi = np.percentile(img, (1, 99.3))
    img = np.clip((img - lo) / max(hi - lo, 0.2), 0, 1) ** 1.08
    return Image.fromarray((img * 255).astype(np.uint8), "RGB")


def prepare(slug: str, n: int, cache: Path, size: tuple[int, int] = SIZE) -> dict:
    """File and credit of artwork n of a company, drawn once. Same keys as a picture of images.choose."""
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / f"gen1-{hashlib.sha256(slug.encode()).hexdigest()[:16]}-{n}.jpg"
    if not f.exists():
        tmp = f.with_suffix(".tmp")
        draw(slug, n, size).save(tmp, "JPEG", quality=84, optimize=True)
        tmp.replace(f)
    return {"title": f"Own artwork {n + 1}", "author": "Open Company Facts", "licence": "own work (computed)", "licence_url": "", "page_url": "",
            "width": size[0], "height": size[1], "path": f.name, "query": "", "kind": "art", "file": str(f)}
