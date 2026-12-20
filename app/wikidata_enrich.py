"""Company websites and freely licensed logos from Wikidata / Wikimedia Commons (v2).

    .venv/bin/python -m app.wikidata_enrich [--limit N] [--max-minutes M] [--retry-failed] [--normalise-only] [--refetch-ok]

1. The company's Wikidata item is companies.wikidata_id (set by app.indices from the constituent table's article link
   and by app.wikidata_dump from LEI or CIK). Index members come first in every run.
2. Official website: P856 (Wikidata is CC0) -> companies.homepage_url, homepage_source = 'Wikidata (CC0)'.
3. Logo: P154 (logo image), falling back to P8972 (small logo or icon) -> Commons file page.
   Accepted only when the licence is free (public domain, CC0, CC BY, CC BY-SA, PD-textlogo / PD-ineligible style).
   Non-free / fair-use files are rejected (logo_status = 'non_free').
4. Every downloaded image is validated and re-encoded with Pillow into PNG files:
   data/objects/logos/<company_id>.png (fits 128 px) and <company_id>@2x.png (fits 256 px, when the source is big enough).
   Broken or empty images are rejected (logo_status = 'invalid'), never served.

Robustness (v2, after the v1 deadlock):
- Network first, database after: each company is written in its own short transaction (autocommit), so no row lock
  is held while waiting for Wikimedia; deadlocks/serialisation errors are retried.
- Transient failures (HTTP 429/5xx, timeouts) get logo_status = 'failed' and are retried on the next run
  (--retry-failed, or automatically after 24 h); only definite outcomes are final.
- Permitted pages only (app.wikimedia): item pages, file pages and the thumbnails they link to; one request per 5
  seconds. The APIs and the query service are closed to bots by robots.txt. Items are cached 30 days.
Logos identify the company only; no endorsement is implied.
"""
import hashlib
import io
import re
import sys
import time
from pathlib import Path

import httpx
import psycopg
from PIL import Image, UnidentifiedImageError

from app import wikimedia as W
from app.db import DSN, connect

Image.MAX_IMAGE_PIXELS = 40_000_000  # decompression-bomb guard for untrusted images


LOGO_DIR = Path(__file__).resolve().parent.parent / "data" / "objects" / "logos"
SIZES = {"": 128, "@2x": 256}

FREE = re.compile(r"^(public domain|pd\b|pd-|cc0|cc[ -]by(?:[ -]sa)?(?:[ -]\d(?:\.\d)?)?|cc-by|cc-by-sa|attribution|gfdl)", re.I)
NON_FREE = re.compile(r"non-free|fair use|copyrighted|all rights reserved|logo-?fur", re.I)


class Transient(Exception):
    """Temporary failure (rate limit, server error, timeout): retry on a later run."""


def is_free_licence(short_name: str | None, usage_terms: str | None = None) -> bool:
    """True only for clearly free licences. Unknown or empty licence = not free."""
    text = " ".join(x for x in (short_name, usage_terms) if x).strip()
    if not text or NON_FREE.search(text):
        return False
    return bool(FREE.search(short_name or "")) or bool(re.search(r"public domain|CC0|creative commons attribution", text, re.I))


def strip_html(s: str | None) -> str | None:
    if not s:
        return None
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:300] or None


def lookup(client: httpx.Client, qid: str) -> dict | None:
    """{item, read, website?, logo?, icon?} from the item page (first value of the best rank); None = no such item."""
    try:
        e = W.item(client, qid)
    except W.Unavailable as ex:
        raise Transient(str(ex)) from ex
    if e is None:
        return None
    out = {"item": qid, "read": e["read"]}
    for field, prop in (("website", "P856"), ("logo", "P154"), ("icon", "P8972")):
        v = next((x for x in W.truthy(e, prop) if isinstance(x, str) and x), None)
        if v:
            out[field] = v
    return out


def commons_info(client: httpx.Client, file_name: str) -> dict | None:
    """Licence metadata + a thumbnail URL, from the file page. None = file missing on Commons (definite)."""
    try:
        f = W.file_page(client, file_name)
    except W.Unavailable as ex:
        raise Transient(str(ex)) from ex
    if not f:
        return None
    licence = next((s for s in f["licences"] if is_free_licence(s)), f["licence"])
    # a standard thumbnail the page itself links to: the smallest one that is big enough, else the original
    big = sorted(k for k in f["thumbs"] if k >= 256)
    thumb = f["thumbs"][big[0]] if big else (f["original"] or (f["thumbs"][max(f["thumbs"])] if f["thumbs"] else None))
    return {"thumb": thumb, "page": f"https://commons.wikimedia.org/wiki/File:{file_name.replace(' ', '_')}",
            "licence": licence, "licence_url": f["licence_url"], "usage": f["usage"], "artist": strip_html(f["artist"]),
            "credit": f["credit"], "attribution_required": f["attribution_required"]}


def normalise(raw: bytes, company_id: str) -> dict:
    """Validate an image and write <id>.png (<=128 px) and, if large enough, <id>@2x.png (<=256 px).
    Raises ValueError for invalid / empty images."""
    if not raw or len(raw) > 5_000_000:
        raise ValueError("empty or too large")
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            probe.verify()
        img = Image.open(io.BytesIO(raw))
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError) as e:
        raise ValueError(f"not a valid image ({e.__class__.__name__})") from e
    if getattr(img, "is_animated", False):
        img.seek(0)
    img = img.convert("RGBA")
    if img.getbbox() is None or max(img.size) < 16 or min(img.size) < 2:
        raise ValueError("blank or tiny image")
    LOGO_DIR.mkdir(parents=True, exist_ok=True)
    out = {"has_2x": False}
    for suffix, box in SIZES.items():
        if suffix and max(img.size) < 160:  # no upscaled @2x
            continue
        im = img.copy()
        im.thumbnail((box, box), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=True)
        data = buf.getvalue()
        tmp = LOGO_DIR / f".{company_id}{suffix}.png.tmp"
        tmp.write_bytes(data)
        tmp.replace(LOGO_DIR / f"{company_id}{suffix}.png")  # atomic: readers never see half a file
        if suffix:
            out["has_2x"] = True
        else:
            out.update(sha256=hashlib.sha256(data).hexdigest(), width=im.width, height=im.height)
    return out


_conn: psycopg.Connection | None = None


def write(company_id: str, sql: str, params: tuple) -> None:
    """One short autocommit statement per update on a reused connection; retry on deadlock, lock timeout
    and lost or slow connections (reconnect). Gives up on this row after 6 attempts and moves on."""
    global _conn
    for attempt in range(6):
        try:
            if _conn is None or _conn.closed:
                _conn = psycopg.connect(DSN, autocommit=True, connect_timeout=30)
                _conn.execute("set lock_timeout = '5s'")
            _conn.execute(sql, params)
            return
        except (psycopg.errors.DeadlockDetected, psycopg.errors.LockNotAvailable, psycopg.errors.SerializationFailure):
            time.sleep(1 + attempt)
        except psycopg.OperationalError:
            try:
                if _conn is not None:
                    _conn.close()
            except Exception:
                pass
            _conn = None
            time.sleep(5 * (attempt + 1))
    print(f"    write failed after retries for {company_id}", flush=True)


def set_status(company_id: str, status: str, error: str | None = None) -> None:
    """Record an outcome. A transient failure or an unusable new download never removes a logo already served;
    a definite 'no free logo any more' (no_logo, non_free, not_matched) does."""
    keep = status in ("failed", "invalid")
    write(company_id,
          f"""update companies set
                logo_status = case when %s and logo_path is not null then 'ok' else %s end,
                logo_error = %s, logo_checked_at = now()
                {"" if keep else ", logo_path = null, logo_licence = null, logo_attribution = null, logo_source_url = null, logo_sha256 = null, logo_has_2x = false"}
              where id = %s""",
          (keep, status, (error or "")[:300] or None, company_id))


def fetch_logo(client: httpx.Client, company_id: str, candidates: list[str]) -> None:
    """Try P154 then P8972; record a definite status or 'failed' (transient)."""
    reasons = []
    for file_url in candidates:
        try:
            info = commons_info(client, file_url)
        except Transient as e:
            set_status(company_id, "failed", f"commons file page: {e}")
            return
        if not info:
            reasons.append("file missing on Commons")
            continue
        if not is_free_licence(info["licence"], info["usage"]):
            reasons.append(f"non-free licence: {info['licence'] or 'unknown'}")
            continue
        try:
            r = W.fetch(client, info["thumb"])
        except W.Unavailable as e:
            set_status(company_id, "failed", f"thumbnail: {e}")
            return
        if r.status_code != 200:
            reasons.append(f"thumbnail HTTP {r.status_code}")
            continue
        try:
            meta = normalise(r.content, company_id)
        except ValueError as e:
            reasons.append(str(e))
            continue
        attribution = info["artist"] if info["attribution_required"] or "BY" in (info["licence"] or "").upper() else None
        write(company_id,
              """update companies set logo_path = %s, logo_licence = %s, logo_attribution = %s, logo_source_url = %s,
                        logo_status = 'ok', logo_error = null, logo_sha256 = %s, logo_width = %s, logo_height = %s,
                        logo_has_2x = %s, logo_checked_at = now() where id = %s""",
              (f"logos/{company_id}.png", info["licence"], attribution, info["page"], meta["sha256"], meta["width"],
               meta["height"], meta["has_2x"], company_id))
        return
    status = "non_free" if reasons and all(x.startswith("non-free") for x in reasons) else "invalid" if reasons else "no_logo"
    set_status(company_id, status, "; ".join(reasons) or None)


def normalise_existing() -> dict:
    """Re-encode every stored logo into validated PNG (fixes JPEG/WebP files served as image/png)."""
    stats = {"ok": 0, "invalid": 0}
    with connect() as conn:
        rows = conn.execute("select id::text, logo_path from companies where logo_path is not null and logo_sha256 is null").fetchall()
    for r in rows:
        f = LOGO_DIR.parent / r["logo_path"]
        try:
            meta = normalise(f.read_bytes(), r["id"]) if f.exists() else None
            if meta is None:
                raise ValueError("file missing")
        except ValueError as e:
            write(r["id"], "update companies set logo_path = null, logo_status = 'invalid', logo_error = %s where id = %s", (str(e), r["id"]))
            stats["invalid"] += 1
            continue
        write(r["id"], "update companies set logo_sha256 = %s, logo_width = %s, logo_height = %s, logo_status = 'ok' where id = %s",
              (meta["sha256"], meta["width"], meta["height"], r["id"]))
        stats["ok"] += 1
    return stats


def main() -> None:
    args = sys.argv
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args else 100_000
    max_minutes = float(args[args.index("--max-minutes") + 1]) if "--max-minutes" in args else 30
    deadline = time.monotonic() + max_minutes * 60
    slug = args[args.index("--company") + 1] if "--company" in args else None
    if not slug:
        print("normalised existing logos:", normalise_existing(), flush=True)
    if "--normalise-only" in args:
        return
    with connect() as conn, W.new_client() as client:       # new listed companies: item through their article
        from app.wikidata_link import fill_from_articles, link
        print("linked to Wikidata items:", link(conn, client, time.monotonic() + max_minutes * 30, slug=slug), flush=True)
    refetch = "--refetch-ok" in args  # re-download 'ok' logos without @2x (to get the 256 px version)
    retry_sql = "or (c.logo_status = 'failed')" if "--retry-failed" in args else "or (c.logo_status = 'failed' and c.logo_checked_at < now() - interval '24 hours')"
    refetch_sql = "or (c.logo_status = 'ok' and not c.logo_has_2x)" if refetch else ""
    with connect() as conn:
        todo = conn.execute(
            f"""select c.id::text, c.wikidata_id from companies c
               where c.merged_into_id is null and c.wikidata_id ~ '^Q[0-9]+$'
                 and (%s::text is null or c.slug = %s)
                 and (c.logo_checked_at is null or c.logo_status is null {retry_sql} {refetch_sql}
                      or (c.logo_status = 'not_matched' and c.wikidata_id is not null)
                      or (c.homepage_url is null and c.wikidata_id is not null
                          and (exists (select 1 from index_members m where m.company_id = c.id)
                               or exists (select 1 from de_listed l where l.company_id = c.id))
                          and c.logo_checked_at < now() - interval '7 days'))
               order by (exists (select 1 from index_members m where m.company_id = c.id)) desc,
                        (exists (select 1 from de_listed l where l.company_id = c.id)) desc,
                        (c.logo_status = 'ok') nulls first,
                        (exists (select 1 from financial_values v where v.company_id = c.id)) desc,
                        (select count(*) from filings f where f.company_id = c.id) desc
               limit %s""", (slug, slug, limit)).fetchall()
    print(f"{len(todo)} companies to check", flush=True)
    stats = {"matched": 0, "websites": 0, "ok": 0, "no_logo": 0, "non_free": 0, "invalid": 0, "failed": 0, "not_matched": 0}
    with W.new_client() as client:
        for n, r in enumerate(todo, 1):
            if time.monotonic() > deadline:
                print("time budget reached; rerun to continue", flush=True)
                break
            try:
                d = lookup(client, r["wikidata_id"])
            except Transient as e:
                print(f"  {e}; the rest on the next run", flush=True)
                break
            if not d:
                set_status(r["id"], "not_matched")
                stats["not_matched"] += 1
                continue
            stats["matched"] += 1
            if d.get("website"):
                write(r["id"], """update companies set homepage_url = %s, homepage_source = 'Wikidata (CC0)', homepage_as_of = %s
                                  where id = %s and (homepage_url is null or homepage_source = 'Wikidata (CC0)')""",
                      (d["website"], d["read"], r["id"]))
                stats["websites"] += 1
            cands = [x for x in (d.get("logo"), d.get("icon")) if x]
            if not cands:
                set_status(r["id"], "no_logo")
                stats["no_logo"] += 1
                continue
            fetch_logo(client, r["id"], cands)
            if n % 100 == 0:
                print(f"  {n}/{len(todo)} checked", flush=True)
    with connect() as conn, W.new_client() as client:       # what Wikidata does not say may stand in the article
        print("from articles:", fill_from_articles(conn, client, deadline + 600, slug), flush=True)
    with connect() as conn:
        print("status:", dict((r["logo_status"] or "unchecked", r["n"]) for r in conn.execute(
            """select logo_status, count(*) as n from companies
               where merged_into_id is null and (lei is not null or cik is not null) group by 1""").fetchall()))


if __name__ == "__main__":
    main()
