"""Pictures for the report: macro and abstract photographs from pages whose robots.txt and terms permit it.

Drop-in for images.py (same Picture, prefetch, choose, crop_a4), without the Commons API that robots.txt closes to bots.
Source: Wikimedia Commons, hand-picked category pages and the file pages (/wiki/...), one request per 5 seconds, standard
thumbnails only (app.wikimedia). NASA's library is left out: its file host answers 403 for robots.txt (ADR-0005).
Only CC0, public domain, CC BY and CC BY-SA with an author; credits stay with the file. A refusal stops the source.
Artwork of generative.py fills what is missing.
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import urllib.parse
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

from app import wikimedia as W
from app.report_pdf import generative

MIN_SHORT, MIN_LONG, MAX_BYTES, POOL = 1100, 1700, 25_000_000, 30
OK_LICENCE = re.compile(r"^(cc0|cc[ -]zero|public domain|pd\b|cc[ -]by(?:[ -]sa)?[ -]\d(?:\.\d)?(?:[ -][a-z]{2,3})?$)", re.I)
BAD_LICENCE = re.compile(r"\b(nc|nd|noncommercial|noderiv|fair use|non-free)\b", re.I)
BAD_WORDS = re.compile(
    r"\b(logos?|portraits?|selfie|people|persons?|m[ae]n|wom[ae]n|child(?:ren)?|girls?|boys?|patients?|doctors?|astronauts?|cosmonauts?|crew|"
    r"staff|team|soldiers?|nav(?:y|al)|army|speaker|conference|ceremony|maps?|flags?|diagrams?|charts?|graphs?|drawings?|illustrations?|"
    r"paintings?|engravings?|posters?|screenshots?|adverts?|stamps?|banknotes?|coins?|jewel\w*|rings?|collage|montage|composite|anatomy|"
    r"blood|urine|semen|sperm|faeces|tumou?rs?|cancer|wounds?|virus\w*|bacteri\w*|parasit\w*|insects?|spiders?|flies|mites?|bugs?|worms?|"
    r"wars?|bomb\w*|missiles?|oil spill|hurricanes?|typhoons?|cyclones?|tornado\w*|wildfires?|eruptions?|fires?|floods?|tsunami|earthquakes?|"
    r"disasters?|spacecraft|space station|rockets?|launch\w*|rover|telescope|artist'?s? concept|concept art|simulation|"
    r"brands?|trademarks?|scale bar|labell?ed|annotated|shuttle|iss0\w*)\b", re.I)

# Commons category -> motif. Only motifs that work without people, text or logos.
CATEGORIES: list[tuple[str, str]] = [
    ("Featured_pictures_of_microscopic_crystals", "crystal"), ("Microscopic_images_of_crystals", "crystal"),
    ("Microscopic_images_of_ascorbic_acid", "crystal"), ("Microscopic_images_of_citric_acid", "crystal"),
    ("Polarizing_microscopic_images_of_amino_acid_crystals", "crystal"), ("Microscopic_images_of_vanillin_crystals", "crystal"),
    ("Microscopic_images_of_sugar_crystals", "crystal"), ("Microscopic_images_of_paracetamol_crystals", "crystal"),
    ("Microscopic_images_of_glucose", "crystal"), ("Integrated_circuit_dies", "chip"),
    # tried on 2026-12-03 and left out: rust, metallography, ice, dunes and mineral categories give everyday scenes or
    # specimens on a backdrop that do not fit the style
]
# motifs by the first OICS level, best first; "XX" for everybody else. Own artwork fills the rest of a report.
THEMES: dict[str, list[str]] = {"TC": ["chip", "crystal"], **{k: ["crystal"] for k in ("HC", "IN", "MA", "CE", "CL", "CM", "EN", "UT", "FI", "RE", "XX")}}


@dataclass
class Picture:
    title: str
    author: str
    licence: str
    licence_url: str
    page_url: str
    width: int
    height: int
    path: str = ""
    query: str = ""                   # the motif
    kind: str = "commons"             # commons | art
    tags: list[str] = field(default_factory=list)
    score: float = 0.0


def _text(x: str | None) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x or ""))).strip()


def licence_ok(short: str | None) -> bool:
    s = _text(short)
    return bool(s) and not BAD_LICENCE.search(s.replace("-", " ")) and bool(OK_LICENCE.match(s))


def reject_reason(licence: str, author: str, words: str, w: int, h: int) -> str | None:
    """Why a picture is not used, from its description (None = usable). Pure."""
    if not licence_ok(licence):
        return f"licence {_text(licence) or 'missing'}"
    if not _text(author):
        return "no author"
    if min(w, h) < MIN_SHORT or max(w, h) < MIN_LONG:
        return f"resolution {w}x{h}"
    if not 0.5 <= w / h <= 2.2:
        return f"format {w}x{h}"
    bad = BAD_WORDS.search(words.replace("_", " "))
    return f"motif: {bad.group(0)}" if bad else None


def pixel_check(im) -> tuple[str | None, float]:
    """(reason or None, score) of the A4 crop: not flat, dark or white; no plain backdrop; no scale bar; detail and colour count."""
    import numpy as np
    from PIL import ImageOps
    a = np.asarray(ImageOps.fit(im.convert("RGB"), (620, 877))).astype(np.float32)
    g = a.mean(2)
    if g.std() < 22 or not 30 <= g.mean() <= 190:
        return "flat, dark or bright", 0.0
    blocks = g[:864, :616].reshape(27, 32, 22, 28).std(axis=(1, 3))
    plain = float((blocks < 3).mean())
    if plain > 0.30:
        return f"plain backdrop {plain:.0%}", 0.0
    if scale_bar(g):
        return "scale bar or text", 0.0
    mx, mn = a.max(2), a.min(2)
    sat = float(((mx - mn) / np.maximum(mx, 1)).mean())
    return None, round(float(g.std()) / 60 + sat * 1.5 + float(np.median(blocks)) / 30 - plain, 3)


def scale_bar(g) -> bool:
    """A thin, long, straight line of one extreme tone near the top or bottom edge, with clean rows above and below."""
    import numpy as np
    h = g.shape[0]
    for rows in (range(4, h // 5), range(h * 4 // 5, h - 8)):
        for y in rows:
            for ext, other in ((g[y] > 238, g[[y - 4, min(y + 6, h - 1)]].max(0) < 205), (g[y] < 14, g[[y - 4, min(y + 6, h - 1)]].min(0) > 60)):
                line = ext & other
                if line.sum() < 28:
                    continue
                run = np.diff(np.flatnonzero(np.diff(np.concatenate(([0], line.view(np.int8), [0])))))[::2]
                if run.size and run.max() >= 28:
                    return True
    return False


def look(path: Path) -> int:
    """64-bit difference hash: the same picture published twice gives nearly the same number."""
    from PIL import Image
    with Image.open(path) as im:
        px = list(im.convert("L").resize((9, 8), Image.Resampling.BOX).getdata())
    return sum((px[r * 9 + c] > px[r * 9 + c + 1]) << (r * 8 + c) for r in range(8) for c in range(8))


def crop_a4(src: Path, dst: Path, size: tuple[int, int] = (1240, 1754)) -> bool:
    """Cropped and scaled to a full A4 page at 150 dpi (the picture index says so: 'beschnitten')."""
    from PIL import Image, ImageOps
    try:
        with Image.open(src) as im:
            ImageOps.fit(ImageOps.exif_transpose(im).convert("RGB"), size, Image.Resampling.LANCZOS).save(dst, "JPEG", quality=84, optimize=True)
        return True
    except OSError:
        return False


class Source:
    """Reads category and file pages slowly and keeps everything on disk."""

    def __init__(self, cache: Path, client=None, log=print):
        self.cache, self.log, self.stopped, self._client = cache, log, set(), client
        self.max_downloads: int | None = None
        self.downloads = 0
        cache.mkdir(parents=True, exist_ok=True)

    @property
    def client(self):
        if self._client is None:
            self._client = W.new_client()
        return self._client

    def _page(self, url: str, source: str):
        if source in self.stopped:
            return None
        try:
            r = W.fetch(self.client, url)
        except W.Unavailable as e:
            self.log(f"{source} stopped: {e}")
            self.stopped.add(source)
            return None
        return r if r.status_code == 200 else None

    def _kept(self, key: str, make):
        f = self.cache / f"c-{hashlib.sha256(key.encode()).hexdigest()[:16]}.json"
        if f.exists():
            return json.loads(f.read_text("utf-8"))
        v = make()
        if v is not None:
            f.write_text(json.dumps(v), "utf-8")
        return v

    def commons(self, category: str) -> list[str]:
        def make():
            r = self._page(f"https://commons.wikimedia.org/wiki/Category:{category}", "commons")
            if r is None:
                return None if "commons" in self.stopped else []
            return list(dict.fromkeys(urllib.parse.unquote(x) for x in re.findall(r'/wiki/File:([^"#?]+?\.(?:jpe?g|JPE?G|png))"', r.text)))
        return self._kept(f"cat:{category}", make) or []

    def commons_file(self, name: str, motif: str) -> tuple[Picture, str, str] | None:
        def make():
            r = self._page(f"https://commons.wikimedia.org/wiki/File:{urllib.parse.quote(name, safe='_(),.-')}", "commons")
            return (W.parse_file_page(r.text) or {}) if r is not None else (None if "commons" in self.stopped else {})
        f = self._kept(f"file:{name}", make)
        if not f:
            return None
        sizes = {int(k): v for k, v in f["thumbs"].items()}
        # a standard thumbnail the page links to. Never the original: Wikimedia asks for thumbnails and answered HTTP 429 to a
        # series of originals (trial of 2026-12-03)
        big = sorted(k for k in sizes if k >= 1900) or sorted(k for k in sizes if k >= 1200 and f["height"] >= f["width"])
        url = sizes[big[0]] if big else ""
        words = f"{name} {f.get('description') or ''} {' '.join(f['categories'])}"
        p = Picture(name.rsplit(".", 1)[0].replace("_", " "), _text(f["artist"])[:120], next((x for x in f.get("licences", []) if licence_ok(x)), _text(f["licence"])), f.get("licence_url") or "",
                    f"https://commons.wikimedia.org/wiki/File:{name}", f["width"], f["height"], "", motif, "commons", [motif])
        return p, url, words

    def budget_left(self) -> bool:
        return self.max_downloads is None or self.downloads < self.max_downloads

    def take(self, p: Picture, url: str) -> str | None:
        """Download, check the pixels, crop. Returns the reason when it is not used."""
        from PIL import Image
        f = self.cache / f"i-{hashlib.sha256(url.encode()).hexdigest()[:20]}.jpg"
        if not f.exists():
            if not self.budget_left():
                return "download budget used"
            self.downloads += 1
            r = self._page(url, p.kind)
            if r is None:
                return "not available"
            if not (r.headers.get("content-type") or "").startswith("image/") or len(r.content) > MAX_BYTES:
                return "not an image or too large"
            f.write_bytes(r.content)
        try:
            with Image.open(f) as im:
                p.width, p.height = p.width or im.width, p.height or im.height
                if min(im.size) < MIN_SHORT:
                    return f"resolution {im.width}x{im.height}"
                bad, p.score = pixel_check(im)
        except (OSError, ValueError) as e:
            return f"broken: {e.__class__.__name__}"
        page = f.with_suffix(".a4.jpg")
        if bad or not (page.exists() or crop_a4(f, page)):
            return bad or "crop failed"
        p.path = page.name
        return None


def prefetch(cache: Path, levels: list[str] | None = None, client=None, log=print, max_new: int = 60, per_source: int = 4,
             max_downloads: int | None = None) -> dict[str, int]:
    """Fill the motif pools, category by category. Called by a job, never while somebody waits for a report."""
    s = Source(cache, client, log)
    s.max_downloads = max_downloads
    wanted = {m for lv in (levels or THEMES) for m in THEMES.get(lv, THEMES["XX"])}
    pools: dict[str, list[dict]] = {}
    for m in wanted:
        f = cache / f"motif-{m}.json"
        pools[m] = json.loads(f.read_text("utf-8")) if f.exists() else []
    used = {p["page_url"] for v in pools.values() for p in v}
    looks = [look(cache / p["path"]) for v in pools.values() for p in v if (cache / p["path"]).exists()]
    new = 0
    for name, motif in CATEGORIES:
        if motif not in wanted or new >= max_new or s.stopped:
            continue
        got = tried = 0
        for file_name in s.commons(name):
            if got >= per_source or new >= max_new or tried >= per_source * 4 or len(pools[motif]) >= POOL or not s.budget_left():
                break
            if BAD_WORDS.search(file_name.replace("_", " ")) or f"https://commons.wikimedia.org/wiki/File:{file_name}" in used:
                continue
            tried += 1
            cand = s.commons_file(file_name, motif)
            if not cand:
                continue
            p, url, words = cand
            bad = reject_reason(p.licence, p.author, words, p.width, p.height) or (None if url else "no fitting thumbnail")
            if not bad and url:
                bad = s.take(p, url)
                if not bad:
                    lk = look(cache / p.path)
                    bad = "same picture twice" if any(bin(lk ^ x).count("1") <= 8 for x in looks) else None
                    looks.append(lk)
            if bad or not url:
                log(f"  - {p.title[:60]}: {bad}")
                continue
            used.add(p.page_url)
            pools[motif].append(asdict(p))
            got, new = got + 1, new + 1
        log(f"{name} ({motif}): +{got}")
    for m, v in pools.items():
        v.sort(key=lambda p: -p["score"])
        (cache / f"motif-{m}.json").write_text(json.dumps(v, ensure_ascii=False, indent=1), "utf-8")
    return {m: len(v) for m, v in pools.items()}


SHARP = 2.0


@lru_cache(maxsize=512)
def sharpness(path: str, size: int = 0) -> float:
    """How crisp a stored picture is on a wide page: fine edges against coarse ones, less for coloured grain. Pure reading, no network."""
    import numpy as np
    from PIL import Image, ImageFilter
    try:
        with Image.open(path) as im:
            im = im.convert("RGB")
            w, h = im.size
            ch = min(h, w * 9 // 16)
            im = im.crop((0, (h - ch) // 2, w, (h - ch) // 2 + ch)).resize((1240, 697), Image.Resampling.LANCZOS)
    except (OSError, ValueError):
        return 0.0
    g = im.convert("L")
    fine, coarse = (np.percentile(np.hypot(*np.gradient(np.asarray(g.filter(ImageFilter.GaussianBlur(r))).astype(np.float32))), 99) for r in (1, 4))
    c = np.asarray(im).astype(np.float32)
    grain = np.mean([np.median(np.abs(np.diff(c[..., k] - c.mean(2), axis=1))) for k in (0, 2)])
    return round(float(fine / (coarse + 1e-3) - 0.15 * grain), 2)


_SHARP_FILE = "sharpness.json"
_sharp: dict[str, float] | None = None


def stored_sharpness(cache: Path, rel: str) -> float:
    """sharpness() kept on disk beside the pictures (path and size as key): measuring 18 pictures takes about three seconds, and every
    report is a new process. A lost write only means one more measurement."""
    global _sharp
    f = cache / _SHARP_FILE
    if _sharp is None:
        try:
            _sharp = json.loads(f.read_text("utf-8"))
        except (OSError, ValueError):
            _sharp = {}
    path = cache / rel
    try:
        key = f"{rel}:{path.stat().st_size}"
    except OSError:
        return 0.0
    if key not in _sharp:
        _sharp[key] = sharpness(str(path), path.stat().st_size)
        try:
            tmp = f.with_name(f".{_SHARP_FILE}.{os.getpid()}")
            tmp.write_text(json.dumps(_sharp), "utf-8")
            os.replace(tmp, f)
        except OSError:
            pass     # read-only: measured again next time
    return _sharp[key]


def choose(company: dict, n: int, cache: Path, exclude: set[str] | None = None, art: bool = True) -> list[dict]:
    """n prepared pictures for a company (no network), the sector's motifs first, in an order that stays the same for the
    company. Missing ones are own artwork (art=False: fewer pictures, as images.choose)."""
    slug = str(company.get("slug") or company.get("name") or "")
    level = (company.get("oics_code") or "")[:2]
    out: list[dict] = []
    pools = []
    for m in THEMES.get(level, THEMES["XX"]):
        f = cache / f"motif-{m}.json"
        if f.exists():
            pool = [p for p in json.loads(f.read_text("utf-8")) if p["title"] not in (exclude or ()) and (cache / p["path"]).exists()]
            # sharp pictures first, soft or grainy ones only when the others are used up
            pool.sort(key=lambda p: (stored_sharpness(cache, p["path"]) < SHARP, hashlib.sha256(f"{slug}{p['title']}".encode()).hexdigest()))
            pools.append(pool)
    while any(pools) and len(out) < n:                         # alternate between the motifs
        for pool in pools:
            if pool and len(out) < n:
                p = pool.pop(0)
                out.append({**p, "file": str(cache / p["path"])})
    while art and len(out) < n:
        out.append(generative.prepare(slug, len(out), cache))
    return out
