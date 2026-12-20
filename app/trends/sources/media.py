"""Tech and business news headlines for the trend radar's media signal (feeds in app/news_sources.json, media_feeds).

Stored per item: headline, the teaser the feed itself gives (at most 300 characters; a "summary" that is really the
article body is not kept), link, date, feed language and the headline tone (app.sentiment.score, the lexicon that
fills news_sentiment for company news). Never article bodies.

  * robots.txt of every feed host is asked (app.robots, RFC 9309), its Crawl-delay followed; one request per host at a
    time and at least HOST_DELAY seconds between request starts; an honest User-Agent.
  * Feeds marked "archive": "paged" (WordPress) serve older items with ?paged=N. They are read page by page once,
    back to the start of the window, the page reached kept in trend_signal_state, so the 36-month backfill spreads over
    as many runs as its time budget needs. New items push old ones to later pages, so continuing at the stored page
    reads some items twice (dropped by url) and skips none.
  * Feeds without an archive only grow from the day they are first read.
"""
from __future__ import annotations

import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from html import unescape
from pathlib import Path
from urllib.parse import urlparse

import feedparser
import httpx

from app import robots

UA = "opencompanyfacts/0.1 (open-source research project)"
SOURCES = Path(__file__).resolve().parents[2] / "news_sources.json"
HOST_DELAY = 5.0
TEASER_MAX = 300
BODY_CHARS = 1200            # a feed "summary" longer than this (tags stripped) is the article, not a teaser
MAX_PAGES_PER_RUN = 2000
BACKOFF = (60, 300, 900)     # seconds to wait before asking an archive page again after a refusal

_lock = threading.Lock()
_robots: dict[str, str] = {}
_delay: dict[str, float] = {}
_last: dict[str, float] = {}


def feeds() -> list[dict]:
    try:
        return json.loads(SOURCES.read_text(encoding="utf-8")).get("media_feeds", {}).get("feeds", [])
    except (OSError, ValueError):
        return []


def clean(text: str | None, limit: int) -> str | None:
    """Tags and entities removed, whitespace collapsed, cut at a word boundary to `limit` characters. Pure."""
    if not text:
        return None
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", unescape(text))).strip()
    if not t:
        return None
    return t if len(t) <= limit else t[: limit - 1].rsplit(" ", 1)[0] + "…"


def teaser_of(summary: str | None) -> str | None:
    """The feed's teaser, or None when what the feed calls summary is the article itself. Pure."""
    full = clean(summary, 10**9)
    if not full or len(full) > BODY_CHARS:
        return None
    t = clean(full, TEASER_MAX)
    # WordPress appends "The post X appeared first on Y." / "Continue reading…" to its excerpts: not part of the teaser
    return re.sub(r"\s*(The post .{0,200} appeared first on .*|Continue reading.*|Read more.*|\[(…|\.\.\.)\])$", "", t or "").strip() or None


def parse(content: bytes, feed: dict) -> list[dict]:
    """Items of one feed document. Pure."""
    parsed = feedparser.parse(content)
    lang = (feed.get("language") or parsed.feed.get("language") or "")[:16] or None
    out = []
    for e in parsed.entries:
        ts = e.get("published_parsed") or e.get("updated_parsed")
        title = clean(e.get("title"), 500)
        if not (e.get("link") and title and ts):
            continue
        out.append({"source": feed["key"], "source_name": feed["name"], "title": title, "teaser": teaser_of(e.get("summary")),
                    "url": e.link, "published_at": datetime(*ts[:6], tzinfo=UTC), "language": lang})
    return out


def _robots_ok(url: str) -> bool:
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    with _lock:
        known = base in _robots
    if not known:
        try:
            r = httpx.get(base + "/robots.txt", headers={"User-Agent": UA}, timeout=30, follow_redirects=True)
            text = robots.text_for_status(r.status_code, r.text[:1_000_000])
        except httpx.HTTPError:
            text = robots.text_for_status(None)
        with _lock:
            _robots[base] = text
            _delay[p.netloc] = max(HOST_DELAY, min(robots.crawl_delay(text, UA) or 0.0, 60.0))
    return robots.can_fetch(_robots[base], UA, url)


def get(url: str) -> tuple[int | None, bytes]:
    """(status, body) of one polite request; (None, b'') when robots.txt forbids it or the host cannot be reached."""
    if not _robots_ok(url):
        return None, b"robots"
    host = urlparse(url).netloc
    wait = _delay.get(host, HOST_DELAY) - (time.monotonic() - _last.get(host, 0.0))
    if wait > 0:
        time.sleep(wait)
    _last[host] = time.monotonic()
    try:
        r = httpx.get(url, headers={"User-Agent": UA}, timeout=60, follow_redirects=True)
        return r.status_code, r.content
    except httpx.HTTPError:
        return None, b""


def store(conn, items: list[dict]) -> int:
    from app.sentiment import LEXICON, score
    n = 0
    with conn.cursor() as cur:
        for it in items:
            row = cur.execute(
                """insert into trend_media_items (source, source_name, title, teaser, url, published_at, language, tone, lexicon)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict (url) do nothing returning id""",
                (it["source"], it["source_name"], it["title"], it["teaser"], it["url"], it["published_at"], it["language"],
                 score(it["title"])[0], LEXICON)).fetchone()
            n += 1 if row else 0
    conn.commit()
    return n


def _state(conn, key: str) -> dict:
    r = conn.execute("select value from trend_signal_state where key = %s", (key,)).fetchone()
    return r["value"] if r else {}


def _save_state(conn, key: str, value: dict) -> None:
    conn.execute("""insert into trend_signal_state (key, value) values (%s, %s)
                    on conflict (key) do update set value = excluded.value, updated_at = now()""", (key, json.dumps(value)))
    conn.commit()


def read_feed(feed: dict, since: date, deadline: float, log=print) -> dict:
    """The feed's newest page, then (archive feeds) older pages from where the last run stopped, back to `since`."""
    from app.db import connect
    out = {"feed": feed["key"], "status": None, "new": 0, "pages": 0}
    with connect() as conn:
        status, body = get(feed["url"])
        out["status"] = "robots.txt disallows" if body == b"robots" else status
        if status != 200:
            return out
        items = parse(body, feed)
        out["new"] += store(conn, items)
        out["pages"] = 1
        if not items:
            out["status"] = "no items"
            return out
        if feed.get("archive") != "paged":
            return out
        key = f"media_archive:{feed['key']}"
        st = _state(conn, key)
        if st.get("done") and (st.get("since") or "9999") <= since.isoformat():
            return out
        page = int(st.get("page") or 2)
        sep = "&" if "?" in feed["url"] else "?"
        while time.monotonic() < deadline and out["pages"] < MAX_PAGES_PER_RUN:
            for attempt in range(len(BACKOFF) + 1):
                status, body = get(f"{feed['url']}{sep}paged={page}")
                if status in (200, 404) or attempt == len(BACKOFF) or time.monotonic() + BACKOFF[attempt] > deadline:
                    break
                time.sleep(BACKOFF[attempt])      # 403/429/5xx while paging: the host's rate limit, wait and ask again
            out["pages"] += 1
            if status not in (200, 404):
                log(f"media: {feed['key']} page {page}: {status or 'no answer'}; continuing next run")
                break
            items = parse(body, feed) if status == 200 else []
            done = not items or min(i["published_at"].date() for i in items) < since
            out["new"] += store(conn, [i for i in items if i["published_at"].date() >= since])
            page += 1
            oldest = min((i["published_at"] for i in items), default=None)
            _save_state(conn, key, {"page": page, "since": since.isoformat(), "done": done,
                                    "oldest": oldest.isoformat() if oldest else st.get("oldest")})
            if done:
                break
            if page % 100 == 0:
                log(f"media: {feed['key']} archive page {page}, back to {oldest:%Y-%m-%d}")
    return out


def update(since: date, deadline: float, log=print) -> list[dict]:
    """Every feed once, archive feeds as far back as the time allows; one thread per feed host."""
    fs = feeds()
    with ThreadPoolExecutor(max_workers=max(1, len(fs))) as ex:
        res = list(ex.map(lambda f: _safe(f, since, deadline, log), fs))
    return res


def _safe(feed, since, deadline, log):
    try:
        return read_feed(feed, since, deadline, log)
    except Exception as e:  # noqa: BLE001  (one broken feed never stops the others)
        return {"feed": feed["key"], "status": f"error {e.__class__.__name__}: {str(e)[:120]}", "new": 0, "pages": 0}
