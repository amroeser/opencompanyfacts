"""Outgoing webhooks: filings, price moves, important news stories, news spikes and data-health alarms; signed,
retried, logged, replayable.

    .venv/bin/python -m app.webhooks dispatch     # collect new events, send due deliveries (worker: every minute)
    .venv/bin/python -m app.webhooks collect      # only collect events

Signature (verify it on your side with `verify()` or the same three lines):

    X-OpenCompanyFacts-Signature: t=<unix seconds>,v1=<hex HMAC-SHA256(secret, "<t>.<raw body>")>

Reject a request when the signature does not match or when |now - t| > 300 seconds (replay window).
Each delivery also carries `X-OpenCompanyFacts-Event` and `X-OpenCompanyFacts-Delivery` (stable id: use it to deduplicate,
because a delivery can arrive more than once after a timeout).

Events (every payload: {"id", "type", "created_at", "data"}; the id is stable per event and subject, so one event
reaches an endpoint once, which is also the deduplication and the cooldown):
  filing.processed               once per filing: the first time the collector sees it 'completed'
  price_move.explained           an abnormal move with a headline on the day or the day before (app.price_moves), once
  price_move.silent_divergence   an abnormal move without one; once per company and trading day. Only moves the job
                                 saw within 5 days of their date (no backfill), by default only of index members
                                 (WEBHOOKS_MOVE_INDEX_ONLY=1) and from |z| >= WEBHOOKS_MOVE_MIN_Z (default 0: every
                                 abnormal move; z = excess return / its volatility)
  news.story.important           a story (app.news_cluster) at importance >= WEBHOOKS_STORY_MIN_IMPORTANCE (default 70)
                                 for the first time, seen within 48 h; once per story; look-backs and lifestyle left out
  news.company.spike             a company's news volume at 'spike' (app.news_scoring.company_activity: three times its
                                 30-day rate, two publisher families or more); at most once per company and UTC day
  data.health.alarm              a data kind of /v1/health/data (app.freshness) turned STALE or CRITICAL (a change to a
                                 worse status, not the state at the first check); at most once per kind, status and day
  sanctions.match                the daily sanctions screening (app.sanctions) found a new exact-identifier match for a
                                 company, a subsidiary or a supply-chain partner (never for name hints); once per
                                 company, subject and list entry; enqueued by the sanctions job itself
  webhook.test                   sent by the admin test route
Events fire only for things that happen after the endpoint was created. The signal events are collected every
WEBHOOKS_SIGNAL_INTERVAL_S seconds (default 300), and only when an active endpoint subscribes to them.

Filter of an endpoint (all optional; a filter applies to the events that carry its field, all others pass):
  company_ids, countries   the company (for a story: any of its companies)
  indices                  index codes the company belongs to (e.g. DAX)
  types                    filing type codes (filing.processed)
  min_importance           news.story.important: instead of WEBHOOKS_STORY_MIN_IMPORTANCE
  min_z                    price_move.*: at least this |z| (on top of WEBHOOKS_MOVE_MIN_Z)
  datasets                 data.health.alarm: data kinds (keys of /v1/health/data)

Retries: a non-2xx answer or a network error schedules the next attempt after 1 min, 5 min, 30 min, 2 h, 6 h,
12 h and 24 h; after 8 attempts the delivery is 'dead' (it can still be replayed). Redirects are not followed.
Endpoint URLs must not resolve to private, loopback, link-local or metadata addresses (app.net_guard; checked when
saved and again when sending, where the connection dials only the checked address); in production they must be https.
WEBHOOKS_ALLOW_PRIVATE_TARGETS=1 allows private targets on a development machine (ignored in production).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

import httpx

from app import net_guard, robots_gate
from app.db import connect

TOLERANCE_S = 300
BACKOFF_S = (60, 300, 1800, 7200, 21600, 43200, 86400)
MAX_ATTEMPTS = len(BACKOFF_S) + 1
TIMEOUT_S = 10
SIGNAL_EVENTS = ("price_move.explained", "price_move.silent_divergence", "news.story.important", "news.company.spike",
                 "data.health.alarm")
SANCTIONS_EVENTS = ("sanctions.match",)  # app/sanctions/notify.py: a new identifier match on a sanctions list
EVENTS = {"filing.processed", "webhook.test", *SIGNAL_EVENTS, *SANCTIONS_EVENTS}
MOVE_LIVE_DAYS = 5                     # a move first seen within 5 days of its date: the running job, not a backfill
STORY_RECENT = timedelta(hours=48)     # a story must have news within this time to be announced
STORY_EXCLUDED = ("retrospective", "lifestyle")
HEALTH_ALARM = ("STALE", "CRITICAL")
OVERLAP = timedelta(minutes=15)        # each scan looks this far behind its cursor (rows committed late); ids deduplicate
SCAN_LIMIT = 2000
NS = uuid.UUID("6f1c2a52-6b0e-4d1e-9a51-0b6f0a3c7e11")  # namespace for stable event ids
SIG_HEADER = "X-OpenCompanyFacts-Signature"
UA = "opencompanyfacts-webhooks/1.0"
COUNTRY_ALIASES = {"UK": "GB", "EL": "GR"}   # common non-ISO country codes in filters


# ───────────────────────── signing ─────────────────────────

def new_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(32)


def sign(secret: str, body: bytes, ts: int | None = None) -> str:
    ts = int(time.time()) if ts is None else ts
    mac = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={ts},v1={mac}"


def verify(secret: str, header: str, body: bytes, now: int | None = None, tolerance: int = TOLERANCE_S) -> bool:
    """True if `header` is a valid signature of `body` made within the tolerance window."""
    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        ts = int(parts["t"])
    except (ValueError, KeyError):
        return False
    now = int(time.time()) if now is None else now
    if abs(now - ts) > tolerance:
        return False
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, v) for k, v in (p.split("=", 1) for p in header.split(",")) if k == "v1")


# ───────────────────────── endpoint URL policy ─────────────────────────

def allow_private_targets(production: bool | None = None) -> bool:
    """WEBHOOKS_ALLOW_PRIVATE_TARGETS=1 lets admin webhooks reach private addresses on a development machine (a local
    receiver); never in production. Digest webhooks never may (app.digest.channels)."""
    from app.core.config import _get, settings

    production = settings().is_production if production is None else production
    return not production and _get("WEBHOOKS_ALLOW_PRIVATE_TARGETS", "0") == "1"


def url_problem(url: str, production: bool | None = None) -> str | None:
    """Why this endpoint URL is not allowed, or None. Private, loopback, link-local and metadata addresses are refused
    everywhere (app.net_guard), not only in production; production also requires https."""
    from app.core.config import settings

    production = settings().is_production if production is None else production
    u = urlparse(url)
    if u.scheme not in ("https", "http") or not u.hostname:
        return "URL must be http(s) with a host"
    if u.username or u.password:
        return "credentials in the URL are not allowed"
    if production and u.scheme != "https":
        return "production endpoints must use https"
    if allow_private_targets(production):
        return None
    return net_guard.url_problem(url)


def client() -> httpx.Client:
    """The delivery client: dials only checked public addresses (DNS is resolved again at send time), no redirects."""
    if allow_private_targets():
        return httpx.Client(timeout=TIMEOUT_S, follow_redirects=False, trust_env=False)
    return net_guard.guarded_client(TIMEOUT_S)


# ───────────────────────── events ─────────────────────────

def event_id(event: str, subject: str) -> str:
    return str(uuid.uuid5(NS, f"{event}:{subject}"))


def filing_payload(row: dict, eid: str) -> dict:
    return {
        "id": eid,
        "type": "filing.processed",
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "data": {
            "filing_id": str(row["id"]), "company_id": str(row["company_id"]), "company_name": row["company_name"],
            "company_slug": row["slug"], "country_code": row["country_code"], "title": row["title"],
            "type_code": row["type_code"], "released_at": row["released_at"].isoformat() if row["released_at"] else None,
            "source_url": row["source_url"], "api_url": f"/v1/filings/{row['id']}",
        },
    }


def matches(flt: dict, subject: dict) -> bool:
    """Whether an event passes an endpoint's filter. subject: what the event carries, any of company_ids (set),
    countries (set), indices (set), type_code, importance, z, dataset. A filter field the event does not carry passes."""
    def norm(key: str, x) -> str:
        if key == "company_ids":
            return str(x)
        v = str(x).strip().upper()
        return COUNTRY_ALIASES.get(v, v) if key == "countries" else v

    def overlap(key: str) -> bool:
        want = {norm(key, x) for x in flt.get(key) or []}
        if not want or key not in subject:
            return True
        have = {norm(key, x) for x in subject[key] or []}
        return bool(want & have)
    if not (overlap("company_ids") and overlap("countries") and overlap("indices")):
        return False
    if flt.get("types") and "type_code" in subject and (subject["type_code"] or "") not in set(flt["types"]):
        return False
    if flt.get("min_importance") is not None and subject.get("importance") is not None and subject["importance"] < flt["min_importance"]:
        return False
    if flt.get("min_z") is not None and subject.get("z") is not None and abs(subject["z"]) < flt["min_z"]:
        return False
    return not (flt.get("datasets") and "dataset" in subject and subject["dataset"] not in set(flt["datasets"]))


def _matches(flt: dict, row: dict) -> bool:
    """A filing row against a filter (company, country, filing type)."""
    subject = {"company_ids": {str(row["company_id"])}, "countries": {row["country_code"] or ""}, "type_code": row["type_code"]}
    if "indices" in row:
        subject["indices"] = set(row["indices"])
    return matches(flt, subject)


def collect(conn, limit: int = 2000) -> int:
    """Turn filings that became 'completed' since the cursor into deliveries for subscribed endpoints."""
    endpoints = conn.execute(
        "select id, filter, created_at from webhook_endpoints where active and 'filing.processed' = any(events)").fetchall()
    cursor = conn.execute("select last_seen from webhook_cursor where id").fetchone()["last_seen"]
    rows = conn.execute(
        """select f.id, f.company_id, f.title, f.released_at, f.source_url, f.updated_at, c.name as company_name, c.slug,
                  c.country_code, t.code as type_code
           from filings f join companies c on c.id = f.company_id left join filing_types t on t.id = f.filing_type_id
           where f.status = 'completed' and f.updated_at >= %s order by f.updated_at limit %s""", (cursor, limit)).fetchall()
    made = 0
    idx = _indices(conn, list({str(r["company_id"]) for r in rows})) if any((ep["filter"] or {}).get("indices") for ep in endpoints) else {}
    for r in rows:
        eid = event_id("filing.processed", str(r["id"]))
        payload = None
        for ep in endpoints:
            if r["updated_at"] < ep["created_at"] or not _matches(ep["filter"] or {}, {**r, "indices": idx.get(str(r["company_id"]), [])}):
                continue
            payload = payload or filing_payload(r, eid)
            made += conn.execute(
                """insert into webhook_deliveries (endpoint_id, event_id, event, payload) values (%s, %s, 'filing.processed', %s)
                   on conflict (endpoint_id, event_id) do nothing returning id""", (ep["id"], eid, json.dumps(payload))).rowcount or 0
    if rows:
        last = rows[-1]["updated_at"]
        if last == cursor and len(rows) == limit:  # a bulk update with one timestamp larger than a page: move on
            last = last + timedelta(microseconds=1)
        conn.execute("update webhook_cursor set last_seen = %s where id", (last,))
    conn.commit()
    return made


# ───────────────────────── signal events ─────────────────────────

def signal_settings() -> dict:
    """WEBHOOKS_* settings of the signal events (read on every run, so a changed .env needs no restart of the worker)."""
    from app.core.config import _get

    def num(name: str, default: float) -> float:
        try:
            return float(_get(name, str(default)) or default)
        except ValueError:
            return default
    return {"move_min_z": num("WEBHOOKS_MOVE_MIN_Z", 0.0),
            "move_index_only": (_get("WEBHOOKS_MOVE_INDEX_ONLY", "1") or "1").strip().lower() not in ("0", "false", "no", "off"),
            "story_min_importance": num("WEBHOOKS_STORY_MIN_IMPORTANCE", 70),
            "interval_s": num("WEBHOOKS_SIGNAL_INTERVAL_S", 300)}


def envelope(event: str, eid: str, data: dict) -> dict:
    return {"id": eid, "type": event, "created_at": datetime.now(UTC).isoformat(timespec="seconds"), "data": data}


def _iso(v) -> str | None:
    return v.isoformat() if v is not None else None


def _subscribers(conn, events: tuple[str, ...] | list[str]) -> list[dict]:
    return conn.execute("""select id, filter, created_at, events from webhook_endpoints
                           where active and events && %s::text[]""", (list(events),)).fetchall()


def _enqueue(conn, endpoint_id, eid: str, event: str, payload: dict) -> int:
    return conn.execute(
        """insert into webhook_deliveries (endpoint_id, event_id, event, payload) values (%s, %s, %s, %s)
           on conflict (endpoint_id, event_id) do nothing returning id""", (endpoint_id, eid, event, json.dumps(payload, default=str))).rowcount or 0


def _fan_out(conn, endpoints: list[dict], event: str, subject_key: str, data: dict, subject: dict, at: datetime,
             also: list[str] | tuple[str, ...] = ()) -> int:
    """One delivery per subscribed endpoint whose filter passes and that existed at time at. also: earlier keys of the
    same subject (the ids a merged news story had): an endpoint that got the event under one of them gets no second."""
    eid = event_id(event, subject_key)
    prev = [event_id(event, k) for k in also if k != subject_key]
    payload, made = None, 0
    for ep in endpoints:
        if event not in ep["events"] or at < ep["created_at"] or not matches(ep["filter"] or {}, subject):
            continue
        if prev and conn.execute("select 1 from webhook_deliveries where endpoint_id = %s and event_id::text = any(%s) limit 1",
                                 (ep["id"], prev)).fetchone():
            continue
        payload = payload or envelope(event, eid, data)
        made += _enqueue(conn, ep["id"], eid, event, payload)
    return made


def _state(conn, source: str) -> dict | None:
    return conn.execute("select cursor_at, last_run_at, state from webhook_signal_state where source = %s", (source,)).fetchone()


def _save_state(conn, source: str, cursor_at: datetime | None, state: dict | None = None) -> None:
    conn.execute("""insert into webhook_signal_state (source, cursor_at, last_run_at, state) values (%s, %s, now(), %s)
                    on conflict (source) do update set cursor_at = excluded.cursor_at, last_run_at = now(), state = excluded.state""",
                 (source, cursor_at, json.dumps(state or {})))


def _table(conn, name: str) -> bool:
    return conn.execute("select to_regclass(%s) is not null as x", (name,)).fetchone()["x"]


def _indices(conn, company_ids: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    if company_ids:
        for r in conn.execute("""select company_id::text as cid, index_code from index_members where company_id = any(%s::uuid[])
                                 order by index_code""", (company_ids,)):
            out.setdefault(r["cid"], []).append(r["index_code"])
    return out


def _next_cursor(rows: list[dict], key: str, started: datetime, old: datetime) -> datetime:
    if len(rows) >= SCAN_LIMIT:              # more waiting: continue after the last one seen
        return rows[-1][key]
    return max(old, started - OVERLAP)


def collect_moves(conn, endpoints: list[dict], cursor: datetime, started: datetime, cfg: dict) -> tuple[int, datetime]:
    """price_move.explained / price_move.silent_divergence for moves detected since the cursor."""
    if not _table(conn, "price_move_events"):
        return 0, cursor
    rows = conn.execute(
        """select e.company_id::text as cid, e.date, e.kind, e.ret::float8, e.benchmark_code, e.benchmark_ret::float8,
                  e.excess_ret::float8, e.sigma::float8, e.threshold::float8, e.beta::float8, e.news_count, e.detected_at,
                  c.name, c.slug, c.country_code, n.title as n_title, n.url as n_url, n.source_name as n_source,
                  n.published_at as n_pub
           from price_move_events e join companies c on c.id = e.company_id left join news_items n on n.id = e.news_id
           where e.kind in ('explained', 'silent_divergence') and e.detected_at > %s and (e.detected_at::date - e.date) <= %s
           order by e.detected_at limit %s""", (cursor - OVERLAP, MOVE_LIVE_DAYS, SCAN_LIMIT)).fetchall()
    idx = _indices(conn, list({r["cid"] for r in rows}))
    made = 0
    for r in rows:
        members = idx.get(r["cid"], [])
        if cfg["move_index_only"] and not members:
            continue
        z = r["excess_ret"] / r["sigma"] if r["excess_ret"] is not None and r["sigma"] else None
        if cfg["move_min_z"] and (z is None or abs(z) < cfg["move_min_z"]):
            continue
        event = f"price_move.{r['kind']}"
        data = {"company_id": r["cid"], "company_name": r["name"], "company_slug": r["slug"], "country_code": r["country_code"],
                "indices": members, "date": r["date"].isoformat(), "kind": r["kind"], "return": r["ret"],
                "benchmark": r["benchmark_code"], "benchmark_return": r["benchmark_ret"], "beta": r["beta"],
                "excess_return": r["excess_ret"], "sigma": r["sigma"], "threshold": r["threshold"], "z": z,
                "news_count": r["news_count"], "detected_at": _iso(r["detected_at"]),
                "news": {"title": r["n_title"], "url": r["n_url"], "source_name": r["n_source"], "published_at": _iso(r["n_pub"])}
                if r["n_title"] else None,
                "api_url": f"/v1/companies/{r['slug']}/price-moves"}
        subject = {"company_ids": {r["cid"]}, "countries": {r["country_code"] or ""}, "indices": set(members), "z": z}
        made += _fan_out(conn, endpoints, event, f"{r['cid']}:{r['date'].isoformat()}", data, subject, r["detected_at"])
    return made, _next_cursor(rows, "detected_at", started, cursor)


def collect_stories(conn, endpoints: list[dict], cursor: datetime, started: datetime, cfg: dict) -> tuple[int, datetime]:
    """news.story.important for stories that reached the importance threshold."""
    eps = [ep for ep in endpoints if "news.story.important" in ep["events"]]
    if not eps or not _table(conn, "news_stories"):
        return 0, cursor
    default = cfg["story_min_importance"]
    floor = min((ep["filter"] or {}).get("min_importance") if (ep["filter"] or {}).get("min_importance") is not None else default
                for ep in eps)
    rows = conn.execute(
        """select s.id::text as sid, s.title, s.importance, s.credibility, s.event_type, s.tier, s.publisher_count, s.item_count,
                  s.company_count, s.velocity_level, s.phase, s.first_seen, s.last_seen, s.updated_at,
                  li.url as lead_url, li.source_name as lead_source
           from news_stories s left join news_items li on li.id = s.lead_item_id
           where s.updated_at > %s and s.importance >= %s and s.last_seen > now() - %s
             and coalesce(s.event_type, '') <> all(%s)
           order by s.updated_at limit %s""",
        (cursor - OVERLAP, floor, STORY_RECENT, list(STORY_EXCLUDED), SCAN_LIMIT)).fetchall()
    comps: dict[str, list[dict]] = {}
    if rows:
        for c in conn.execute(
                """select distinct n.story_id::text as sid, c.id::text as cid, c.name, c.slug, c.country_code
                   from news_items n join companies c on c.id = n.company_id where n.story_id = any(%s::uuid[])""",
                ([r["sid"] for r in rows],)):
            comps.setdefault(c["sid"], []).append(dict(c))
    idx = _indices(conn, list({c["cid"] for cs in comps.values() for c in cs}))
    # a story that absorbed others (app.news_cluster: the merged ids become aliases) is the same news: an endpoint that
    # was told under one of its former ids is not told again
    aliases: dict[str, list[str]] = {}
    if rows and _table(conn, "news_story_aliases"):
        for a in conn.execute("select old_id::text as old, story_id::text as sid from news_story_aliases where story_id = any(%s::uuid[])",
                              ([r["sid"] for r in rows],)):
            aliases.setdefault(a["sid"], []).append(a["old"])
    made = 0
    for r in rows:
        cs = sorted(comps.get(r["sid"], []), key=lambda c: c["name"])
        data = {"story_id": r["sid"], "title": r["title"], "importance": r["importance"], "credibility": r["credibility"],
                "event_type": r["event_type"], "tier": r["tier"], "publisher_count": r["publisher_count"],
                "item_count": r["item_count"], "velocity_level": r["velocity_level"], "phase": r["phase"],
                "first_seen": _iso(r["first_seen"]), "last_seen": _iso(r["last_seen"]),
                "lead": {"url": r["lead_url"], "source_name": r["lead_source"]} if r["lead_url"] else None,
                "companies": [{"company_id": c["cid"], "company_name": c["name"], "company_slug": c["slug"],
                               "country_code": c["country_code"], "indices": idx.get(c["cid"], [])} for c in cs],
                "api_url": f"/v1/news/stories/{r['sid']}"}
        subject = {"company_ids": {c["cid"] for c in cs}, "countries": {c["country_code"] or "" for c in cs},
                   "indices": {i for c in cs for i in idx.get(c["cid"], [])}, "importance": r["importance"]}
        # endpoints without their own min_importance use the default threshold
        own = [ep for ep in eps if (ep["filter"] or {}).get("min_importance") is not None or r["importance"] >= default]
        made += _fan_out(conn, own, "news.story.important", r["sid"], data, subject, r["updated_at"], aliases.get(r["sid"], ()))
    return made, _next_cursor(rows, "updated_at", started, cursor)


def collect_spikes(conn, endpoints: list[dict], now: datetime) -> int:
    """news.company.spike for companies whose news volume of the last 48 h is at 'spike' (app.news_scoring)."""
    from app import news_scoring as sc
    if not any("news.company.spike" in ep["events"] for ep in endpoints):
        return 0
    cand = [r["cid"] for r in conn.execute(
        """select company_id::text as cid from news_items where published_at > %s and company_id is not null
           group by company_id having count(*) >= 3""", (now - sc.SPIKE_RECENT,))]
    if not cand:
        return 0
    rows: dict[str, list[dict]] = {}
    for r in conn.execute(
            """select company_id::text as cid, source_key, source_name, url, title, published_at, publisher_family
               from news_items where company_id = any(%s::uuid[]) and published_at > %s""",
            (cand, now - sc.SPIKE_RECENT - sc.SPIKE_BASELINE)):
        rows.setdefault(r["cid"], []).append(dict(r))
    hits = {}
    for cid, items in rows.items():
        act = sc.company_activity([(n["published_at"], n["publisher_family"] or sc.family_and_tier(n)[0]) for n in items], now)
        if act["level"] == "spike":
            hits[cid] = (act, sorted((n for n in items if n["published_at"] > now - sc.SPIKE_RECENT),
                                     key=lambda n: n["published_at"], reverse=True)[:5])
    if not hits:
        return 0
    meta = {r["cid"]: r for r in conn.execute("select id::text as cid, name, slug, country_code from companies where id = any(%s::uuid[])",
                                              (list(hits),))}
    idx = _indices(conn, list(hits))
    made = 0
    for cid, (act, recent) in hits.items():
        c = meta.get(cid)
        if not c:
            continue
        data = {"company_id": cid, "company_name": c["name"], "company_slug": c["slug"], "country_code": c["country_code"],
                "indices": idx.get(cid, []), "day": now.date().isoformat(), "activity": act,
                "headlines": [{"title": n["title"], "url": n["url"], "source_name": n["source_name"],
                               "published_at": _iso(n["published_at"])} for n in recent],
                "api_url": f"/v1/companies/{c['slug']}/news"}
        subject = {"company_ids": {cid}, "countries": {c["country_code"] or ""}, "indices": set(idx.get(cid, []))}
        made += _fan_out(conn, endpoints, "news.company.spike", f"{cid}:{now.date().isoformat()}", data, subject, now)
    return made


def health_transitions(before: dict[str, str], after: dict[str, str]) -> list[tuple[str, str, str | None]]:
    """(data kind, new status, old status) for kinds that became STALE or CRITICAL, i.e. moved to one of them from a
    better status. A kind seen for the first time raises nothing (no previous status to compare). Pure."""
    from app.freshness import ORDER
    out = []
    for key, new in after.items():
        old = before.get(key)
        if old is None or new not in HEALTH_ALARM or new == old:
            continue
        if old in ORDER and ORDER.index(new) > ORDER.index(old):
            out.append((key, new, old))
    return out


def collect_health(conn, endpoints: list[dict], before: dict[str, str], now: datetime) -> tuple[int, dict[str, str]]:
    """data.health.alarm when a data kind turned STALE or CRITICAL since the last check; returns the statuses now."""
    from app import freshness
    res = freshness.data_health(conn, use_cache=False)
    after = {r["key"]: r["status"] for r in res["datasets"]}
    made = 0
    for key, new, old in health_transitions(before, after):
        ds = freshness.BY_KEY.get(key)
        r = next(x for x in res["datasets"] if x["key"] == key)
        data = {"dataset": key, "label": ds.label[0] if ds else key, "status": new, "previous_status": old,
                "fetch": r.get("fetch"), "content": r.get("content"), "checked_at": res.get("checked_at"),
                "api_url": "/v1/health/data"}
        made += _fan_out(conn, endpoints, "data.health.alarm", f"{key}:{new}:{now.date().isoformat()}", data, {"dataset": key}, now)
    return made, after


def collect_signals(conn, now: datetime | None = None, force: bool = False) -> dict:
    """Run the signal collectors that are due (every WEBHOOKS_SIGNAL_INTERVAL_S; force: now). Each keeps its own cursor
    or state in webhook_signal_state; a collector without subscribed endpoints only moves its cursor."""
    cfg = signal_settings()
    now = now or datetime.now(UTC)
    started = conn.execute("select now() as t").fetchone()["t"]
    endpoints = _subscribers(conn, SIGNAL_EVENTS)
    subscribed = {e for ep in endpoints for e in ep["events"]}
    out: dict[str, int] = {}
    for source, events in (("price_moves", ("price_move.explained", "price_move.silent_divergence")),
                           ("news_stories", ("news.story.important",)), ("news_spikes", ("news.company.spike",)),
                           ("data_health", ("data.health.alarm",))):
        st = _state(conn, source)
        if st and not force and st["last_run_at"] and (started - st["last_run_at"]).total_seconds() < cfg["interval_s"]:
            continue
        cursor = (st or {}).get("cursor_at") or started
        if not subscribed & set(events):
            _save_state(conn, source, max(cursor, started - OVERLAP))   # nothing to send: no backlog for a later subscriber
            conn.commit()
            continue
        try:
            if source == "price_moves":
                out[source], cursor = collect_moves(conn, endpoints, cursor, started, cfg)
                state = None
            elif source == "news_stories":
                out[source], cursor = collect_stories(conn, endpoints, cursor, started, cfg)
                state = None
            elif source == "news_spikes":
                out[source] = collect_spikes(conn, endpoints, now)
                state = None
            else:
                out[source], statuses = collect_health(conn, endpoints, ((st or {}).get("state") or {}).get("statuses", {}), now)
                state = {"statuses": statuses}
            _save_state(conn, source, cursor, state)
            conn.commit()
        except Exception as e:  # noqa: BLE001 - one broken collector must not stop the filings and the deliveries
            conn.rollback()
            out[source] = -1
            print(json.dumps({"webhook_signal_error": source, "error": f"{type(e).__name__}: {e}"[:300]}), file=sys.stderr)
    return out


def enqueue_test(conn, endpoint_id: str) -> str:
    eid = str(uuid.uuid4())
    payload = {"id": eid, "type": "webhook.test", "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
               "data": {"message": "Test delivery from opencompanyfacts."}}
    row = conn.execute(
        """insert into webhook_deliveries (endpoint_id, event_id, event, payload) values (%s, %s, 'webhook.test', %s)
           returning id::text""", (endpoint_id, eid, json.dumps(payload))).fetchone()
    conn.commit()
    return row["id"]


# ───────────────────────── delivery ─────────────────────────

def _send(client: httpx.Client, url: str, secret: str, delivery_id: str, event: str, body: bytes) -> tuple[int | None, str | None, int]:
    headers = {"Content-Type": "application/json", "User-Agent": UA, SIG_HEADER: sign(secret, body),
               "X-OpenCompanyFacts-Event": event, "X-OpenCompanyFacts-Delivery": delivery_id}
    t0 = time.monotonic()
    try:
        r = client.post(url, content=body, headers=headers)
        return r.status_code, None if 200 <= r.status_code < 300 else f"HTTP {r.status_code}", int((time.monotonic() - t0) * 1000)
    except httpx.HTTPError as e:
        return None, f"{e.__class__.__name__}: {e}"[:300], int((time.monotonic() - t0) * 1000)


def deliver_one(conn, client: httpx.Client, d: dict, replay: bool = False) -> bool:
    problem = url_problem(d["url"])
    body = json.dumps(d["payload"], separators=(",", ":"), sort_keys=True).encode()
    if problem:
        code, err, ms = None, f"blocked: {problem}", 0
    else:
        code, err, ms = _send(client, d["url"], d["secret"], str(d["id"]), d["event"], body)
    attempts = d["attempts"] + 1
    conn.execute("insert into webhook_attempts (delivery_id, status_code, error, duration_ms, replay) values (%s,%s,%s,%s,%s)",
                 (d["id"], code, err, ms, replay))
    if err is None:
        conn.execute("""update webhook_deliveries set status = 'delivered', attempts = %s, last_status_code = %s, last_error = null,
                        delivered_at = now() where id = %s""", (attempts, code, d["id"]))
    else:
        dead = attempts >= MAX_ATTEMPTS
        wait = BACKOFF_S[min(attempts - 1, len(BACKOFF_S) - 1)]
        conn.execute(
            """update webhook_deliveries set status = %s, attempts = %s, last_status_code = %s, last_error = %s,
                      next_attempt_at = now() + make_interval(secs => %s) where id = %s""",
            ("dead" if dead else "pending", attempts, code, err, wait, d["id"]))
    conn.commit()
    return err is None


def send_due(conn, limit: int = 200, max_seconds: float = 50) -> dict:
    t0, ok, failed = time.monotonic(), 0, 0
    with robots_gate.exempt("webhook target entered by the user"), client() as http:
        while time.monotonic() - t0 < max_seconds and ok + failed < limit:
            d = conn.execute(
                """select d.id, d.event, d.payload, d.attempts, e.url, e.secret from webhook_deliveries d
                   join webhook_endpoints e on e.id = d.endpoint_id
                   where d.status = 'pending' and d.next_attempt_at <= now() and e.active
                   order by d.next_attempt_at limit 1 for update of d skip locked""").fetchone()
            if not d:
                conn.rollback()
                break
            if deliver_one(conn, http, d):
                ok += 1
            else:
                failed += 1
    return {"delivered": ok, "failed": failed}


def replay(conn, delivery_id: str) -> dict | None:
    """Send a delivery again now (any status), logged as a replay attempt."""
    d = conn.execute(
        """select d.id, d.event, d.payload, d.attempts, e.url, e.secret from webhook_deliveries d
           join webhook_endpoints e on e.id = d.endpoint_id where d.id = %s""", (delivery_id,)).fetchone()
    if not d:
        return None
    with robots_gate.exempt("webhook target entered by the user"), client() as http:
        ok = deliver_one(conn, http, d, replay=True)
    return {"delivered": ok}


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "dispatch"
    with connect() as conn:
        made = collect(conn)
        signals = collect_signals(conn)
        made += sum(v for v in signals.values() if v > 0)
        if cmd == "collect":
            print(json.dumps({"events": made, "signals": signals}))
            return 0
        if cmd != "dispatch":
            print(__doc__, file=sys.stderr)
            return 2
        print(json.dumps({"events": made, **send_due(conn)}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
