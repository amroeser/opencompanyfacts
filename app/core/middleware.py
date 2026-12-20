"""ASGI middleware stack (outermost first): CORS → Gateway → GZip → ETag → app.

Gateway (pure ASGI, streaming-safe):
  - X-Request-ID (accepts a sane incoming value, else generates one), echoed on every response
  - identity: API key (X-API-Key / Bearer) → tier limits; invalid key → 401; key in query string → 400
  - rate limit per identity (token bucket) with RateLimit-* headers, 429 + Retry-After
  - daily quota per key (if set)
  - admin-only paths (/v1/admin/*) need the ADMIN_TOKEN
  - security headers, X-API-Version, Cache-Control per route class (cache_control(); see CACHE_CLASSES)
  - Prometheus metrics + usage metering + one structured JSON access-log line (no IPs, no secrets)
ETag: weak ETag over JSON/Markdown GET bodies up to 2 MB; If-None-Match → 304 (weak comparison, RFC 9110 13.1.2).
Not for no-store answers (keys, accounts, admin) nor for answers to requests with an API key: those are private.

Cache-Control of a successful public GET under /v1/ comes from the first matching route class: max-age for browsers and
shared caches, stale-while-revalidate (a cache may answer from its stale copy while it fetches a new one in the
background) and stale-if-error (it may keep answering from it while the API fails). A route that sets its own
Cache-Control keeps it. Requests with an API key get "private" with the same max-age and no stale extensions, so no
shared cache stores what was metered against a key; key, account and admin paths and every non-GET stay no-store;
errors are never public (404/410: private, max-age=30; other 4xx and 5xx: no-store). Vary names Accept-Language (app.i18n) and the key headers.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import uuid

from anyio import to_thread
from prometheus_client import Counter, Histogram
from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.gzip import GZipMiddleware

from app.core import auth
from app.core.config import settings
from app.core.metering import meter
from app.core.ratelimit import limiter

log = logging.getLogger("opencompanyfacts.access")

REQUESTS = Counter("opencompanyfacts_http_requests_total", "HTTP requests", ["method", "route", "status"])
LATENCY = Histogram("opencompanyfacts_http_request_duration_seconds", "Request latency", ["method", "route"],
                    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10))
LIMITED = Counter("opencompanyfacts_rate_limited_total", "Requests refused by rate limit or quota", ["tier", "reason"])

EXEMPT = ("/healthz", "/readyz", "/metrics", "/v1/docs", "/v1/redoc", "/v1/openapi.json", "/logos/", "/favicon")
# whole path segments: /v1/me and /v1/me/digests, not /v1/methods; digests hold addresses and manage tokens
NO_STORE = ("/v1/keys", "/v1/me", "/v1/admin", "/v1/digests", "/account")


def no_store(path: str) -> bool:
    """A key, account, admin or digest path (the prefix as whole path segments)."""
    return any(path == p or path.startswith(p + "/") for p in NO_STORE)

REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")

# (name, path pattern, max-age, stale-while-revalidate, stale-if-error) in seconds; first match wins.
# max-age None: "no-cache" (a cache must ask every time; with the ETag that costs a 304).
CACHE_CLASSES: tuple[tuple[str, re.Pattern, int | None, int, int], ...] = tuple((n, re.compile(p), a, s, e) for n, p, a, s, e in (
    # jobs and loads that a client polls: always ask
    ("job", r"^/v1/(ai/|report-pdf/|company-loads/|qualitative/jobs/|companies/[^/]+/(load|research/))", None, 0, 0),
    # computed once a day after the prices (app.market_overview) or the learned closures (app.exchange_closures): daily,
    # ahead of the live class that holds the rest of /v1/market/
    # also the market sentiment index (after the prices) and the CFTC positions (weekly)
    ("daily", r"^/v1/(exchanges(/|$)|market/(breadth|sectors|reports|sentiment|cot)(/|$))", 300, 3600, 86400),
    # changes within minutes: health, prices, moves, news and stories (/v1/news/stories/{id}), monitor
    ("live", r"^/v1/(health/|prices/|market/|news|monitor|stats|data-status/|feeds/|filings/feed|"
             r"companies/[^/]+/(news|price-moves|prices|market|freshness|data-status|short-positions|feed))", 60, 60, 600),
    # filed documents and reference tables: change rarely
    ("reference", r"^/v1/(filings/[^/]+/(document|markdown|sections|tables|original)|chunks/|tables/[^/]+$|"
                  r"reference/|filing-types|line-items|oics|factors|decision-support/questionnaire|research/structure|"
                  r"regulation/(sources|topics)|macro/(sources|indicators|countries)|trends/scopes|openapi\.json)", 3600, 86400, 604800),
    # loaded daily or less often: company pages, indices, macro, rates, screens
    ("daily", r"^/v1/(companies/[^/]+|filings/[^/]+|indices|macro/|rates/|calendar|consensus|funds|managers|banks|trends|regulation|"
              r"screener|guidance/|red-flags/|shorts/|valuation/|oics/|tables/search|logos|exports|qc/|"
              # track record, method notes and correction log, deprecations, sanctions and procurement (daily or weekly
              # jobs), crypto closes (daily) and prediction markets (twice a day)
              r"accuracy(/|$)|methods(/|$)|known-limitations$|corrections$|deprecations$|sanctions/|procurement/|crypto/|"
              r"prediction-markets(/|$))", 300, 3600, 86400),
    # everything else under /v1/ (search, lists of filings and companies)
    ("default", r"^/v1/", 60, 300, 3600),
))


def cache_control(path: str, method: str, status: int, keyed: bool) -> str | None:
    """Cache-Control for a response of path (None: leave it to the route). Pure; see the module docstring."""
    if no_store(path) or method not in ("GET", "HEAD") or status >= 500:
        return "no-store"
    if status >= 400:
        # an error is never public: a 404 or 410 may stay in the browser for a moment, anything else (400, 401, 422,
        # 429 ...) depends on the request and is not stored at all; this also overrides what a route had set
        return "private, max-age=30" if status in (404, 410) else "no-store"
    if not path.startswith("/v1/"):
        return None
    cls = next((c for c in CACHE_CLASSES if c[1].match(path)), None)
    if cls is None:  # pragma: no cover - "default" matches every /v1/ path
        return None
    _name, _rx, max_age, swr, sie = cls
    if max_age is None:
        return "private, no-cache" if keyed else "no-cache"
    if keyed:
        return f"private, max-age={max_age}"
    return f"public, max-age={max_age}, stale-while-revalidate={swr}, stale-if-error={sie}"


def add_vary(h: MutableHeaders, *names: str) -> None:
    have = [v.strip() for v in h.get("vary", "").split(",") if v.strip()]
    low = {v.lower() for v in have}
    add = [n for n in names if n.lower() not in low]
    if add:
        h["vary"] = ", ".join(have + add)
KEY_QUERY_PARAMS = {b"api_key", b"apikey", b"x-api-key", b"access_token"}


def _problem_bytes(status: int, title: str, detail: str, path: str, rid: str, **extra) -> bytes:
    body = {"type": "https://opencompanyfacts.example.edu/problems/" + title.lower().replace(" ", "-"),
            "title": title, "status": status, "detail": detail, "instance": path, "request_id": rid}
    body.update(extra)
    return json.dumps(body).encode()


def _client_ip(scope) -> str:
    client = scope.get("client") or ("", 0)
    return client[0] or ""


class Gateway:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        cfg = settings()
        path: str = scope.get("path", "")
        method: str = scope.get("method", "GET")
        headers = Headers(scope=scope)
        incoming = headers.get("x-request-id", "")
        rid = incoming if REQUEST_ID_RE.match(incoming or "") else uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = rid
        start = time.perf_counter()
        exempt = path.startswith(EXEMPT) or method == "OPTIONS"

        identity, tier, per_min, key_info = "anon", "anon", cfg.rate_anon_per_min, None
        rl_headers: list[tuple[bytes, bytes]] = []

        async def reject(status: int, title: str, detail: str, extra_headers: list[tuple[bytes, bytes]] | None = None, **extra):
            body = _problem_bytes(status, title, detail, path, rid, **extra)
            hdrs = [(b"content-type", b"application/problem+json"), (b"content-length", str(len(body)).encode()),
                    (b"x-request-id", rid.encode()), (b"cache-control", b"no-store")] + (extra_headers or [])
            await send({"type": "http.response.start", "status": status, "headers": hdrs})
            await send({"type": "http.response.body", "body": body})
            self._finish(method, path, None, status, start, identity, tier, rid)

        # PostgreSQL text cannot hold NUL: without this every route with a key answered 500
        if "\x00" in path:
            return await reject(400, "Bad Request", "The path contains a NUL character.")

        # keys never belong in URLs
        qs = scope.get("query_string", b"")
        if qs and any(part.split(b"=", 1)[0].lower() in KEY_QUERY_PARAMS for part in qs.split(b"&")):
            return await reject(400, "Key in URL", "Send the API key in the X-API-Key header, never in the query string.")

        # admin area: the bootstrap ADMIN_TOKEN, or an API key with the admin:keys scope (checked below)
        admin_area = path.startswith("/v1/admin")
        if admin_area and auth.is_admin_token(headers):
            identity, tier, per_min = "admin", "internal", 0
        elif admin_area and not auth.extract_key(headers):
            return await reject(401, "Unauthorized", "Admin endpoints need the ADMIN_TOKEN as a Bearer token or a key with the admin:keys scope.",
                                [(b"www-authenticate", b'Bearer realm="opencompanyfacts-admin"')])

        key = auth.extract_key(headers) if identity == "anon" else None
        if key:
            try:
                key_info = await to_thread.run_sync(auth.lookup, key)  # DB on cache miss: keep it off the event loop
            except Exception:  # noqa: BLE001 - DB down: fail closed for keyed requests
                return await reject(503, "Service Unavailable", "Key verification is unavailable; retry shortly.")
            if key_info is None:
                return await reject(401, "Unauthorized", "Unknown, revoked or expired API key.",
                                    [(b"www-authenticate", b'ApiKey realm="opencompanyfacts"')])
            identity, tier = key_info.id, key_info.tier
            per_min = key_info.rate_limit_per_min or cfg.rate_tier_per_min.get(tier, cfg.rate_key_per_min)
            scope["state"]["api_key"] = key_info
            if admin_area and "admin:keys" not in key_info.scopes:
                return await reject(403, "Forbidden", "This API key lacks the admin:keys scope.")
        elif identity == "anon" and _client_ip(scope) in cfg.rate_trusted_ips:
            tier, per_min = "trusted", 0  # local web server / tests
        elif identity == "anon" and scope["state"].get("ocf_internal"):
            # an in-process call of a job (the digest re-running saved searches): set in the ASGI scope, which no HTTP
            # client can reach; not limited, metered as "internal"
            identity, tier, per_min = "internal", "internal", 0

        if not exempt and per_min > 0:
            bucket_id = identity if identity != "anon" else f"anon:{_client_ip(scope)}"
            ok, limit, remaining, reset = limiter.hit(bucket_id, per_min)
            rl_headers = [(b"ratelimit-limit", str(limit).encode()), (b"ratelimit-remaining", str(remaining).encode()),
                          (b"ratelimit-reset", str(reset).encode()),
                          (b"ratelimit-policy", f"{limit};w=60".encode())]
            if not ok:
                LIMITED.labels(tier, "rate").inc()
                return await reject(429, "Too Many Requests",
                                    f"Rate limit of {limit} requests per minute exceeded. Use an API key for higher limits.",
                                    rl_headers + [(b"retry-after", str(reset).encode())], retry_after_seconds=reset)
        if key_info and key_info.daily_quota and not exempt:
            used = await to_thread.run_sync(meter.used_today, identity)
            if used >= key_info.daily_quota:
                LIMITED.labels(tier, "quota").inc()
                return await reject(429, "Quota Exceeded", f"Daily quota of {key_info.daily_quota} requests reached; resets at 00:00 UTC.",
                                    [(b"retry-after", b"3600")], quota=key_info.daily_quota)

        status_holder = {"status": 500}

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                h = MutableHeaders(scope=message)
                h["x-request-id"] = rid
                h["x-api-version"] = cfg.version
                h.setdefault("x-content-type-options", "nosniff")
                h.setdefault("referrer-policy", "no-referrer")
                h.setdefault("x-frame-options", "DENY")
                h.setdefault("permissions-policy", "interest-cohort=()")
                h.setdefault("cross-origin-resource-policy", "cross-origin" if path.startswith("/logos/") else "same-site")
                if not path.startswith(("/v1/docs", "/v1/redoc", "/mcp")):
                    h.setdefault("content-security-policy", "default-src 'none'; frame-ancestors 'none'")
                if cfg.hsts:
                    h.setdefault("strict-transport-security", "max-age=63072000; includeSubDomains")
                cc = cache_control(path, method, message["status"], key_info is not None or identity == "admin")
                if cc and ((cc == "no-store" and (no_store(path) or method not in ("GET", "HEAD"))) or message["status"] >= 400):
                    h["cache-control"] = cc          # never cacheable (errors: never public), whatever the route said
                elif cc and "cache-control" not in h:
                    h["cache-control"] = cc
                if method in ("GET", "HEAD") and path.startswith("/v1/") and "no-store" not in h.get("cache-control", ""):
                    add_vary(h, "Accept-Language", "X-API-Key", "Authorization")
                for k, v in rl_headers:
                    h.append(k.decode(), v.decode())
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            self._finish(method, path, scope.get("route"), status_holder["status"], start, identity, tier, rid,
                         key_info.prefix if key_info else None)

    @staticmethod
    def _finish(method, path, route_obj, status, start, identity, tier, rid, key_prefix=None):
        ms = int((time.perf_counter() - start) * 1000)
        route = getattr(route_obj, "path", None) or ("/mcp" if path.startswith("/mcp") else "unmatched")
        REQUESTS.labels(method, route, str(status)).inc()
        LATENCY.labels(method, route).observe(ms / 1000)
        if not path.startswith(("/metrics", "/healthz", "/readyz")):
            meter.record(identity if identity not in ("anon", "admin") else identity, method, route, status, ms)
        if settings().log_json:
            log.info(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "request_id": rid, "method": method,
                                 "route": route, "status": status, "ms": ms, "tier": tier,
                                 "key": key_prefix or ("admin" if identity == "admin" else None)}))


class ETag:
    """Weak ETag for small GET responses (JSON / Markdown); 304 on If-None-Match."""

    MAX = 2 * 1024 * 1024

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") != "GET" or (scope.get("path", "").startswith(("/mcp", "/logos/", "/metrics")) or no_store(scope.get("path", ""))):
            return await self.app(scope, receive, send)
        if (scope.get("state") or {}).get("api_key") is not None:   # keyed: a private answer (Gateway sets the key)
            return await self.app(scope, receive, send)
        inm = Headers(scope=scope).get("if-none-match")
        start_msg = None
        chunks: list[bytes] = []
        passthrough = False

        async def wrapper(message):
            nonlocal start_msg, passthrough
            if passthrough:
                return await send(message)
            if message["type"] == "http.response.start":
                hd = Headers(raw=message["headers"])
                ct = hd.get("content-type", "")
                if (message["status"] != 200 or not (ct.startswith("application/json") or ct.startswith("text/markdown"))
                        or "no-store" in hd.get("cache-control", "") or "etag" in hd):
                    passthrough = True
                    return await send(message)
                start_msg = message
                return None
            if message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))
                if sum(len(c) for c in chunks) > self.MAX:
                    passthrough = True
                    await send(start_msg)
                    await send({"type": "http.response.body", "body": b"".join(chunks), "more_body": message.get("more_body", False)})
                    return None
                if message.get("more_body"):
                    return None
                body = b"".join(chunks)
                tag = 'W/"' + hashlib.sha1(body, usedforsecurity=False).hexdigest()[:20] + '"'
                h = MutableHeaders(scope=start_msg)
                h["etag"] = tag
                if inm and etag_matches(inm, tag):
                    start_msg["status"] = 304
                    del h["content-length"]
                    await send(start_msg)
                    await send({"type": "http.response.body", "body": b""})
                    return None
                await send(start_msg)
                await send({"type": "http.response.body", "body": body})
            return None

        await self.app(scope, receive, wrapper)


def etag_matches(if_none_match: str, tag: str) -> bool:
    """Weak comparison: W/"x" and "x" are the same tag; * matches any."""
    def opaque(t: str) -> str:
        t = t.strip()
        return t[2:] if t.startswith(("W/", "w/")) else t
    want = opaque(tag)
    return any(t.strip() == "*" or opaque(t) == want for t in if_none_match.split(","))


class SelectiveGZip:
    """GZip except for streams that must not be buffered (MCP streamable HTTP) and images."""

    def __init__(self, app):
        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=1024)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and not scope.get("path", "").startswith(("/mcp", "/logos/")):
            return await self.gzip(scope, receive, send)
        return await self.app(scope, receive, send)
