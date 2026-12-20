"""Report pictures: licence and motif rules, pixel checks, permitted sources only, own artwork"""
import json

import httpx
import numpy as np
import pytest
from PIL import Image, ImageDraw

from app import wikimedia as W
from app.report_pdf import generative as G
from app.report_pdf import pictures as P

OK = ("CC BY-SA 4.0", "Jane Doe", "Crystals of vanillin in polarised light", 3000, 2000)


@pytest.mark.parametrize(("change", "why"), [
    ({}, None), ({0: "CC BY-NC 4.0"}, "licence"), ({0: "GFDL"}, "licence"), ({0: ""}, "licence"), ({0: "Public domain (NASA)"}, None),
    ({1: " "}, "no author"), ({2: "Portrait of a scientist"}, "motif"), ({2: "Company logo"}, "motif"), ({3: 1000}, "resolution"),
    ({3: 9000}, "format")])
def test_reject_reasons(change, why):
    a = [change.get(i, v) for i, v in enumerate(OK)]
    got = P.reject_reason(*a)
    assert (got is None) if why is None else got.startswith(why)


def _noise(w=1400, h=2000):
    a = np.random.default_rng(1).uniform(0, 255, (h // 20, w // 20, 1)).repeat(3, 2).astype(np.uint8)
    return Image.fromarray(a).resize((w, h), Image.Resampling.BICUBIC)


def test_pixels_flat_plain_and_scale_bar():
    good, score = P.pixel_check(_noise())
    assert good is None and score > 0
    assert P.pixel_check(Image.new("RGB", (1400, 2000), (120, 120, 120)))[0] == "flat, dark or bright"
    half = _noise()
    half.paste((90, 20, 20), (0, 0, 1400, 1000))
    assert "backdrop" in P.pixel_check(half)[0]
    bar = _noise()
    ImageDraw.Draw(bar).rectangle((900, 1900, 1250, 1905), fill=(255, 255, 255))
    assert P.pixel_check(bar)[0] == "scale bar or text"


def test_prefetch_uses_thumbnails_stores_credits_and_stops_on_refusal(monkeypatch, tmp_path):
    import io
    buf = io.BytesIO()
    _noise().save(buf, "JPEG")
    page = {"licence": "CC BY 4.0", "artist": "Jane <b>Doe</b>", "licence_url": "https://x", "thumbs": {1920: "https://thumb.example.org/a.jpg"},
            "original": "https://upload.example.org/a.jpg", "width": 2800, "height": 4000, "description": "x", "categories": []}
    urls = []

    def fetch(c, url, tries=2):
        urls.append(url)
        if "Category:" in url:
            return httpx.Response(200, text='<a href="/wiki/File:A_crystal.jpg">')
        if "/wiki/File:" in url:
            return httpx.Response(200, text="page")
        return httpx.Response(200, content=buf.getvalue(), headers={"content-type": "image/jpeg"})
    monkeypatch.setattr(W, "fetch", fetch)
    monkeypatch.setattr(W, "parse_file_page", lambda t: dict(page))
    monkeypatch.setattr(P, "CATEGORIES", [("Some_crystals", "crystal")])
    got = P.prefetch(tmp_path, ["HC"], client=object(), log=lambda *a: None)
    assert got["crystal"] == 1 and "https://thumb.example.org/a.jpg" in urls and "https://upload.example.org/a.jpg" not in urls
    (p,) = json.loads((tmp_path / "motif-crystal.json").read_text())
    assert p["author"] == "Jane Doe" and p["licence"] == "CC BY 4.0" and p["page_url"].endswith("File:A_crystal.jpg")
    n = len(urls)
    P.prefetch(tmp_path, ["HC"], client=object(), log=lambda *a: None)                  # pages are not read twice
    assert urls[n:] == []
    pics = P.choose({"slug": "x", "oics_code": "HC10"}, 2, tmp_path)
    assert [x["kind"] for x in pics] == ["commons", "art"] and all(x["file"] for x in pics)
    assert len(P.choose({"slug": "x", "oics_code": "HC10"}, 3, tmp_path, art=False)) == 1
    assert P.choose({"slug": "x", "oics_code": "HC10"}, 1, tmp_path, {"A crystal"}, art=False) == []


def test_download_budget(monkeypatch, tmp_path):
    s = P.Source(tmp_path, client=object())
    s.max_downloads = 0
    assert s.take(P.Picture("t", "a", "CC0", "", "u", 2000, 3000), "https://x.example/a.jpg") == "download budget used"


def test_every_sector_has_motifs_with_a_source():
    have = {m for _, m in P.CATEGORIES}
    assert all(ms and set(ms) <= have for ms in P.THEMES.values())


@pytest.mark.parametrize("style", G.STYLES)
def test_artwork_is_deterministic_and_not_flat(style):
    a, b = (np.asarray(G.draw("siemens", 1, (200, 283), style)) for _ in range(2))
    assert (a == b).all() and a.std() > 25
    assert (a != np.asarray(G.draw("sap", 1, (200, 283), style))).any()


def test_artwork_is_prepared_once(tmp_path):
    a = G.prepare("siemens", 0, tmp_path, (124, 175))
    t = (tmp_path / a["path"]).stat().st_mtime_ns
    assert G.prepare("siemens", 0, tmp_path, (124, 175)) == a and (tmp_path / a["path"]).stat().st_mtime_ns == t
    assert a["kind"] == "art" and a["licence"]


def test_a_refusal_ends_the_run(monkeypatch, tmp_path):
    urls = []

    def fetch(c, url, tries=2):
        urls.append(url)
        raise W.Unavailable("HTTP 429")
    monkeypatch.setattr(W, "fetch", fetch)
    P.prefetch(tmp_path, ["HC", "MA"], client=object(), log=lambda *a: None)
    assert len(urls) == 1
