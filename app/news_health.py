"""Health of each news channel (issuer feed, press-release list, rendered list, sitemap), kept in news_target_health.

The news job (app/news.py) reads every channel of a company in a worker thread; after each channel it calls
record_target_result(...) (memory only, thread-safe), and the main thread writes the company's results with
flush(conn, company_id) after saving the company. Status per channel:

    OK           items, or nothing new (304 Not Modified; a sitemap without new release pages)
    STALE        answers, but its newest item is older than STALE_DAYS
    EMPTY        answers without an item and never had one
    SILENT_ZERO  answers 200 without an item SILENT_AFTER runs in a row although it had items before
    FAILING      no usable answer in the last run(s): unreachable, refused, an error status, a bot-check or error page
    DEAD         no usable answer DEAD_AFTER runs in a row

Pipeline rules (no manual list):
  * a channel that failed or came back empty is read again sooner (retry_at, read by app.news TARGETS) instead of
    waiting for the company's next turn in the rotation (up to 7 days);
  * entering DEAD or SILENT_ZERO, or a feed address that now serves an HTML page, clears news_targets.feeds_checked_at,
    so the next run looks for the issuer's channels again (feeds move when sites are relaunched);
  * an HTML page where a feed was is its own reason (html_instead_of_feed, or challenge_page when it looks like a
    bot check or an access-denied page): it is recorded, never worked around.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

log = logging.getLogger(__name__)

STALE_DAYS = 30
DEAD_AFTER = 3
SILENT_AFTER = 2
RETRY_FAILED_H = (4, 8, 16, 24)   # hours until the next try after 1, 2, 3, 4+ failed runs
RETRY_EMPTY_H = 12
FORGET_DAYS = 45                  # channels not read for this long (no longer in the company's list) are dropped

SITEMAP, RENDERED = "sitemap:", "rendered:"
STATUSES = ("OK", "STALE", "EMPTY", "SILENT_ZERO", "FAILING", "DEAD")
PROBLEMS = ("DEAD", "FAILING", "SILENT_ZERO", "STALE", "EMPTY")
# words of generic bot-check, rate-limit and access-denied pages (to tell such a page from a press list; never to pass it)
CHALLENGE_MARKERS = (b"just a moment", b"attention required", b"cf-chl", b"challenge-platform", b"captcha", b"are you a robot",
                     b"verify you are human", b"access denied", b"request blocked", b"ddos-guard", b"bot protection",
                     b"enable javascript and cookies", b"403 forbidden", b"too many requests")
_MISSING = object()


@dataclass
class Observation:
    channel: str
    kind: str                  # feed, page, rendered, sitemap
    answered: bool             # a usable answer (or 304 Not Modified)
    items: int
    newest: datetime | None
    reason: str | None = None  # why an answer was not usable or empty
    unchanged: bool = False


def channel_kind(channel: str) -> str:
    return "sitemap" if channel.startswith(SITEMAP) else "rendered" if channel.startswith(RENDERED) else "feed"


def looks_like_html(content: bytes) -> bool:
    head = content[:1000].lstrip().lower()
    return head.startswith((b"<!doctype html", b"<html")) or (b"<html" in head and b"<rss" not in head and b"<feed" not in head)


def looks_like_challenge(content: bytes, size: int | None = None) -> bool:
    """A bot check, rate-limit or access-denied page: short, and names one of the usual phrases."""
    low = content[:20000].lower()
    return any(m in low for m in CHALLENGE_MARKERS) and (size if size is not None else len(content)) < 200_000


def observe(channel: str, items: list[dict], page=_MISSING, unchanged: bool = False, prev_kind: str | None = None) -> Observation:
    """What one read of a channel says. page: the stored answer of a URL channel (None = no usable answer, a
    response object with .content otherwise; left out when it was not kept, e.g. a very large page). Pure."""
    newest = max((it["published_at"] for it in items if it.get("published_at")), default=None)
    kind = channel_kind(channel)
    if kind != "feed":
        # sitemap channels return only release pages not stored yet: nothing new is not a problem there
        return Observation(channel, kind, True, len(items), newest, None if items or kind == "sitemap" else "no_items")
    if unchanged and not items:
        return Observation(channel, prev_kind or "feed", True, 0, None, None, unchanged=True)
    if page is None:
        return Observation(channel, prev_kind or "feed", False, 0, None, "no_answer")
    content = getattr(page, "content", b"") if page is not _MISSING else b""
    html = bool(content) and looks_like_html(content)
    kind = "page" if html else "feed" if content else prev_kind or "feed"
    if items:
        return Observation(channel, kind, True, len(items), newest)
    if html and looks_like_challenge(content, getattr(page, "size", None)):
        return Observation(channel, prev_kind or "feed", False, 0, None, "challenge_page")
    if html and prev_kind == "feed":
        return Observation(channel, "feed", False, 0, None, "html_instead_of_feed")
    return Observation(channel, kind, True, 0, None, "no_items" if html else "no_entries")


def classify(prev: dict | None, obs: Observation, now: datetime | None = None) -> dict:
    """The new state of a channel from its stored state and one observation. rediscover: look for the company's
    channels again in the next run. Pure."""
    now = now or datetime.now(UTC)
    p = prev or {}
    failed = 0 if obs.answered else (p.get("consecutive_failed") or 0) + 1
    empty = (p.get("consecutive_empty") or 0) if obs.unchanged or not obs.answered else (0 if obs.items else (p.get("consecutive_empty") or 0) + 1)
    if obs.kind == "sitemap" and obs.answered:
        empty = 0
    ever = bool(p.get("ever_items")) or obs.items > 0
    last_item = max((x for x in (p.get("last_item_at"), obs.newest) if x), default=None)
    if failed >= DEAD_AFTER:
        status = "DEAD"
    elif failed:
        status = "FAILING"
    elif empty and not ever:
        status = "EMPTY"
    elif empty >= SILENT_AFTER and ever:
        status = "SILENT_ZERO"
    elif last_item and last_item < now - timedelta(days=STALE_DAYS):
        status = "STALE"
    else:
        status = "OK"
    if failed:
        retry = now + timedelta(hours=RETRY_FAILED_H[min(failed, len(RETRY_FAILED_H)) - 1]) if status != "DEAD" else None
    elif empty and obs.kind != "sitemap" and status != "EMPTY":
        retry = now + timedelta(hours=RETRY_EMPTY_H)
    else:
        retry = None
    old = p.get("status")
    rediscover = (status in ("DEAD", "SILENT_ZERO") and old != status) or (
        obs.reason == "html_instead_of_feed" and p.get("reason") != "html_instead_of_feed")
    return {"channel": obs.channel, "kind": obs.kind if obs.answered or not p.get("kind") else p["kind"], "status": status,
            "reason": obs.reason if (obs.reason or obs.answered) else p.get("reason"),
            "consecutive_empty": empty, "consecutive_failed": failed, "ever_items": ever,
            "last_items": obs.items if obs.answered and not obs.unchanged else p.get("last_items"),
            "last_ok_at": now if obs.answered else p.get("last_ok_at"), "last_item_at": last_item, "last_checked_at": now,
            "retry_at": retry, "status_since": now if status != old else p.get("status_since") or now, "rediscover": rediscover}


# ───────────────────────── hook for app/news.py ─────────────────────────

@dataclass
class _Seen:
    """What a worker thread keeps of one channel read until flush (the page itself is not kept)."""
    channel: str
    items: list[dict]
    page: object
    unchanged: bool


@dataclass
class _Head:
    content: bytes
    size: int


_pending: dict[str, list[_Seen]] = {}
_guard = threading.Lock()


def record_target_result(company_id: str, channel: str, items: list[dict], session=None, unchanged_before: int | None = None) -> None:
    """Called by the news job after reading one channel (any thread). session: app.news.Session of the company (its
    stored pages tell an answer from none); unchanged_before: session.unchanged before the channel was read."""
    try:
        page = session.pages.get(channel, _MISSING) if session is not None else _MISSING
        if page is not None and page is not _MISSING:
            raw = getattr(page, "content", b"") or b""
            page = _Head(raw[:20000], len(raw))
        unchanged = session is not None and unchanged_before is not None and session.unchanged > unchanged_before
        seen = _Seen(channel, [{"published_at": it.get("published_at")} for it in items], page, unchanged)
    except Exception:  # noqa: BLE001 - the health record must never cost a company its news
        log.exception("news health: %s not observed", channel)
        return
    with _guard:
        _pending.setdefault(company_id, []).append(seen)


def flush(conn, company_id: str, now: datetime | None = None) -> list[dict]:
    """Write the observations of one company (main thread, inside the caller's transaction; a savepoint keeps a
    failure here from rolling back the company's news)."""
    with _guard:
        seen = _pending.pop(company_id, [])
    if not seen:
        return []
    now = now or datetime.now(UTC)
    out = []
    try:
        with conn.transaction():
            prev = {r["channel"]: r for r in conn.execute(
                "select * from news_target_health where company_id = %s and channel = any(%s)",
                (company_id, [x.channel for x in seen])).fetchall()}
            for x in seen:
                p = prev.get(x.channel)
                o = observe(x.channel, x.items, x.page, x.unchanged, p["kind"] if p else None)
                row = classify(p, o, now)
                out.append(row)
                conn.execute(
                    """insert into news_target_health (company_id, channel, kind, status, reason, consecutive_empty,
                         consecutive_failed, ever_items, last_items, last_ok_at, last_item_at, last_checked_at, retry_at, status_since)
                       values (%(cid)s, %(channel)s, %(kind)s, %(status)s, %(reason)s, %(consecutive_empty)s, %(consecutive_failed)s,
                         %(ever_items)s, %(last_items)s, %(last_ok_at)s, %(last_item_at)s, %(last_checked_at)s, %(retry_at)s, %(status_since)s)
                       on conflict (company_id, channel) do update set kind = excluded.kind, status = excluded.status,
                         reason = excluded.reason, consecutive_empty = excluded.consecutive_empty,
                         consecutive_failed = excluded.consecutive_failed, ever_items = excluded.ever_items,
                         last_items = excluded.last_items, last_ok_at = excluded.last_ok_at, last_item_at = excluded.last_item_at,
                         last_checked_at = excluded.last_checked_at, retry_at = excluded.retry_at, status_since = excluded.status_since""",
                    {"cid": company_id, **row})
            if any(r["rediscover"] for r in out):
                conn.execute("update news_targets set feeds_checked_at = null where company_id = %s", (company_id,))
            conn.execute("delete from news_target_health where company_id = %s and last_checked_at < %s",
                         (company_id, now - timedelta(days=FORGET_DAYS)))
    except Exception as e:  # noqa: BLE001 - e.g. the migration not applied yet: the news themselves are kept
        log.warning("news health of %s not stored: %s", company_id, str(e).splitlines()[0] if str(e) else type(e).__name__)
        return []
    return out


# ───────────────────────── read side ─────────────────────────

def summary(conn, limit: int = 50) -> dict:
    """Counts per status and the channels with a problem (for GET /v1/health/data)."""
    if not conn.execute("select to_regclass('news_target_health') is not null as x").fetchone()["x"]:
        return {"available": False, "counts": {}, "problems": []}
    counts = {r["status"]: r["n"] for r in conn.execute("select status, count(*)::int as n from news_target_health group by status")}
    reasons = {r["reason"]: r["n"] for r in conn.execute(
        "select reason, count(*)::int as n from news_target_health where status <> 'OK' and reason is not null group by reason")}
    rows = conn.execute(
        """select h.channel, h.kind, h.status, h.reason, h.consecutive_empty, h.consecutive_failed, h.last_ok_at, h.last_item_at,
                  h.last_checked_at, h.retry_at, h.status_since, c.slug, c.name
           from news_target_health h join companies c on c.id = h.company_id
           where h.status in ('DEAD', 'FAILING', 'SILENT_ZERO')
           order by array_position(%s::text[], h.status), h.status_since limit %s""", (list(PROBLEMS), limit)).fetchall()
    iso = lambda v: v.isoformat() if v else None  # noqa: E731
    return {"available": True, "counts": {k: counts.get(k, 0) for k in STATUSES}, "reasons": reasons,
            "problems": [{**{k: r[k] for k in ("channel", "kind", "status", "reason", "consecutive_empty", "consecutive_failed", "slug", "name")},
                          **{k: iso(r[k]) for k in ("last_ok_at", "last_item_at", "last_checked_at", "retry_at", "status_since")}}
                         for r in rows]}
