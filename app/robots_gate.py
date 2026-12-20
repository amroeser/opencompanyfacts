"""One robots.txt check for every outgoing httpx request of the app (RFC 9309, rules in app/robots.py).

`install()` (called by app/__init__.py) wraps the network transport of httpx. Every request and every redirect hop is
checked before it leaves; a disallowed address raises RobotsDisallowed (an httpx.RequestError) and nothing is sent.

Not checked, on purpose:
- addresses in our own network (localhost, containers, private IPs): these are not websites;
- the hosts and paths in app/robots_exceptions.json: documented APIs whose operator invites programs although a general
  robots.txt blocks search engines. Each entry names the reason, the terms and the date it was read. Entries with
  status "decided" were approved by the operator; "decision_pending" are known conflicts that the operator of this instance still has to decide;
- requests inside `with exempt("reason")`: addresses the user entered as a service (webhook targets, AI endpoints).

Only httpx is covered. app/jsrender (browser) checks robots.txt itself; yfinance uses another library and is listed in
robots_exceptions.json.
"""
from __future__ import annotations

import contextlib
import contextvars
import ipaddress
import json
import re
import ssl
import threading
import time
import urllib.parse
from pathlib import Path

import certifi
import httpx

from app import robots

TTL_S, RETRY_S = 24 * 3600, 600      # a read robots.txt is kept one day; after a failure it is tried again after 10 minutes
_SKIP = "ocf_robots_skip"
_exempt: contextvars.ContextVar[str | None] = contextvars.ContextVar("robots_exempt", default=None)
_cache: dict[tuple[str, str], tuple[float, str]] = {}
_guard = threading.Lock()
_orig_sync = httpx.HTTPTransport.handle_request
_orig_async = httpx.AsyncHTTPTransport.handle_async_request


class RobotsDisallowed(httpx.RequestError):
    """robots.txt of the host disallows the address; the request was not sent."""


@contextlib.contextmanager
def exempt(reason: str):
    """Requests to a service the user configured (not retrieval from a website)."""
    tok = _exempt.set(reason)
    try:
        yield
    finally:
        _exempt.reset(tok)


def exceptions() -> list[dict]:
    if not hasattr(exceptions, "rows"):
        exceptions.rows = json.loads((Path(__file__).parent / "robots_exceptions.json").read_text("utf-8"))["exceptions"]
    return exceptions.rows


def exception_for(url: str) -> dict | None:
    p = urllib.parse.urlsplit(url)
    for e in exceptions():
        if (p.hostname or "").lower() == e["host"] and re.match(e.get("path", "/"), p.path or "/"):
            return e
    return None


def private_host(host: str) -> bool:
    h = (host or "").lower().strip("[]")
    try:
        ip = ipaddress.ip_address(h)
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return "." not in h or h.endswith((".local", ".internal", ".localhost", ".test"))


# intermediate certificates some issuer servers do not send, collected by app.ingest_ir (the chain still ends in a trusted
# root). Without them the robots.txt of these hosts could not be read and the whole host counted as closed.
INTERMEDIATES = Path(__file__).resolve().parent.parent / "data" / "certs" / "aia_intermediates.pem"


def _ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=certifi.where())
    try:
        if INTERMEDIATES.exists():
            ctx.load_verify_locations(cafile=str(INTERMEDIATES))
    except (OSError, ssl.SSLError):
        pass
    return ctx


def robots_text(url: str, user_agent: str) -> str:
    """robots.txt of the host of `url`, cached. Redirects are followed (RFC 9309 2.3.1.2); an HTML answer has no rules."""
    p = urllib.parse.urlsplit(url)
    key = (f"{p.scheme}://{p.netloc}", user_agent)
    with _guard:
        hit = _cache.get(key)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    try:
        with httpx.Client(headers={"User-Agent": user_agent}, timeout=20, follow_redirects=True, max_redirects=5, verify=_ssl_context()) as c:
            r = c.get(key[0] + "/robots.txt", extensions={_SKIP: True})
        status, body = r.status_code, r.text
    except httpx.HTTPError:
        status, body = None, ""
    text = robots.text_for_status(status, body)
    ok = status is not None and status < 500 and status != 429
    with _guard:
        _cache[key] = (time.monotonic() + (TTL_S if ok else RETRY_S), text)
    return text


def allowed(url: str, user_agent: str = "opencompanyfacts") -> bool:
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    if private_host(p.hostname) or p.path == "/robots.txt" or exception_for(url):
        return True
    return robots.can_fetch(robots_text(url, user_agent), user_agent, url)


def check(url: str, user_agent: str = "opencompanyfacts") -> None:
    if not allowed(url, user_agent):
        from app import blocked_sources
        blocked_sources.note(url)
        raise RobotsDisallowed(f"robots.txt disallows {url.split('?')[0]}")


def _skip(request: httpx.Request) -> bool:
    return bool(request.extensions.get(_SKIP)) or _exempt.get() is not None


def _sync(self, request):
    if not _skip(request):
        check(str(request.url), request.headers.get("user-agent", ""))
    return _orig_sync(self, request)


async def _async(self, request):
    if not _skip(request):
        import anyio.to_thread
        await anyio.to_thread.run_sync(check, str(request.url), request.headers.get("user-agent", ""))
    return await _orig_async(self, request)


def install() -> None:
    httpx.HTTPTransport.handle_request = _sync
    httpx.AsyncHTTPTransport.handle_async_request = _async
