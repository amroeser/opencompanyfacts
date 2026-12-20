"""Websites + logos from Wikidata / Commons: licence filter, route safety, stored provenance."""
import uuid

from fastapi.testclient import TestClient

from app.db import connect
from app.main import app
from app.wikidata_enrich import is_free_licence

client = TestClient(app)


def test_free_licences_accepted():
    for lic in ["Public domain", "PD-textlogo", "PD-ineligible", "CC0", "CC BY 4.0", "CC BY-SA 3.0", "CC-BY-SA-4.0"]:
        assert is_free_licence(lic), lic


def test_non_free_licences_rejected():
    for lic, usage in [("Non-free logo", None), ("Fair use", None), ("", None), (None, None),
                       ("Copyrighted", "All rights reserved"), ("CC BY-SA 4.0", "non-free media, fair use")]:
        assert not is_free_licence(lic, usage), (lic, usage)


def test_logo_route_404_for_unknown_and_bad_ids():
    assert client.get(f"/logos/{uuid.uuid4()}.png").status_code == 404
    assert client.get("/logos/not-a-uuid.png").status_code == 404
    assert client.get("/logos/..%2F..%2F.env.png").status_code == 404


def test_stored_logos_have_licence_and_source():
    with connect() as conn:
        rows = conn.execute(
            "select id::text, logo_licence, logo_source_url from companies where logo_path is not null limit 20").fetchall()
    if not rows:
        return  # enrichment not run in this DB
    for r in rows:
        assert r["logo_licence"] and is_free_licence(r["logo_licence"])
        assert r["logo_source_url"].startswith("https://commons.wikimedia.org/")
    res = client.get(f"/logos/{rows[0]['id']}.png")
    assert res.status_code == 200 and res.headers["content-type"] == "image/png"
    assert res.content[:8] == b"\x89PNG\r\n\x1a\n"  # true PNG, not a JPEG renamed
    assert "max-age" in res.headers.get("cache-control", "")


def test_websites_carry_source():
    with connect() as conn:
        bad = conn.execute(
            "select count(*) as n from companies where homepage_source = 'Wikidata (CC0)' and homepage_url is null").fetchone()["n"]
    assert bad == 0


# ---------- v2: validation, caching, batch ----------
import io  # noqa: E402

import pytest  # noqa: E402
from PIL import Image  # noqa: E402

from app import wikidata_enrich as we  # noqa: E402


def _img(fmt: str, size=(300, 120), colour=(200, 30, 30, 255)) -> bytes:
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    im.paste(Image.new("RGBA", (size[0] // 2, size[1] // 2), colour), (10, 10))
    buf = io.BytesIO()
    (im.convert("RGB") if fmt == "JPEG" else im).save(buf, format=fmt)
    return buf.getvalue()


def test_normalise_reencodes_to_png_with_2x(tmp_path, monkeypatch):
    monkeypatch.setattr(we, "LOGO_DIR", tmp_path)
    for fmt in ("JPEG", "WEBP", "PNG", "GIF"):
        meta = we.normalise(_img(fmt), f"x-{fmt}")
        one, two = tmp_path / f"x-{fmt}.png", tmp_path / f"x-{fmt}@2x.png"
        assert one.read_bytes()[:4] == b"\x89PNG" and two.read_bytes()[:4] == b"\x89PNG"
        assert max(Image.open(one).size) <= 128 and max(Image.open(two).size) <= 256
        assert meta["has_2x"] and len(meta["sha256"]) == 64 and meta["width"] == 128


def test_normalise_small_source_has_no_upscaled_2x(tmp_path, monkeypatch):
    monkeypatch.setattr(we, "LOGO_DIR", tmp_path)
    meta = we.normalise(_img("PNG", (100, 40)), "small")
    assert not meta["has_2x"] and not (tmp_path / "small@2x.png").exists()


@pytest.mark.parametrize("raw", [b"", b"<html>not an image</html>", _img("PNG")[:60], _img("PNG", colour=(0, 0, 0, 0))])
def test_normalise_rejects_broken_or_blank(tmp_path, monkeypatch, raw):
    monkeypatch.setattr(we, "LOGO_DIR", tmp_path)
    with pytest.raises(ValueError):
        we.normalise(raw, "bad")
    assert not list(tmp_path.glob("bad*"))


def _one_logo():
    with connect() as conn:
        return conn.execute("""select id::text, logo_sha256 from companies
                               where logo_path is not null and logo_sha256 is not null limit 1""").fetchone()


def test_versioned_url_is_immutable_and_etag_gives_304():
    r = _one_logo()
    if not r:
        pytest.skip("no logos in this DB")
    res = client.get(f"/logos/{r['id']}.png?v={r['logo_sha256'][:12]}")
    assert res.status_code == 200 and "immutable" in res.headers["cache-control"]
    assert res.headers["x-content-type-options"] == "nosniff"
    etag = res.headers["etag"]
    assert client.get(f"/logos/{r['id']}.png", headers={"If-None-Match": etag}).status_code == 304
    stale = client.get(f"/logos/{r['id']}.png?v=000000000000")
    assert stale.status_code == 200 and "immutable" not in stale.headers["cache-control"]
    two = client.get(f"/logos/{r['id']}@2x.png")
    assert two.status_code == 200 and two.headers["content-type"] == "image/png"


def test_batch_endpoint():
    r = _one_logo()
    res = client.get(f"/v1/logos?ids={r['id'] if r else uuid.uuid4()},{uuid.uuid4()},not-a-uuid")
    assert res.status_code == 200
    logos = res.json()["logos"]
    if r:
        assert logos[r["id"]]["url"] == f"/logos/{r['id']}.png?v={r['logo_sha256'][:12]}"
        assert len(logos) == 1
    assert client.get("/v1/logos?ids=").json() == {"logos": {}}


def test_status_values_and_ok_rows_have_files():
    with connect() as conn:
        rows = conn.execute("""select logo_status, count(*) as n, count(*) filter (where logo_path is null) as no_path
                               from companies where logo_status is not null group by 1""").fetchall()
    for r in rows:
        assert r["logo_status"] in {"ok", "no_logo", "non_free", "failed", "not_matched", "invalid"}
        if r["logo_status"] == "ok":
            assert r["no_path"] == 0
