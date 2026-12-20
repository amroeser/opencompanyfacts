"""Polite HTTP: robots.txt per host read per RFC 9309 (app/robots.py) with our own User-Agent, at least 5 s between
requests to the same host (longer when robots.txt asks for a Crawl-delay: BMF 180 s), retries with backoff on 429/5xx."""
import time
import urllib.parse

import httpx

from app import robots

UA = "opencompanyfacts/0.1 (open-source research project)"
HOST_DELAY = 5.0

_robots: dict[str, str] = {}
_delay: dict[str, float] = {}
_last: dict[str, float] = {}


def sec_user_agent() -> str:
    from app.core.source_keys import get_key
    return get_key("SEC_USER_AGENT") or UA  # Settings › Data sources, else env / .env


class Blocked(Exception):
    """robots.txt forbids the URL, or the host refuses automated clients."""


def _wait(host: str) -> None:
    w = _delay.get(host, HOST_DELAY) - (time.time() - _last.get(host, 0))
    if w > 0:
        time.sleep(w)
    _last[host] = time.time()


def allowed(url: str, ua: str) -> bool:
    p = urllib.parse.urlsplit(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots:
        _wait(p.netloc)
        try:
            r = httpx.get(base + "/robots.txt", headers={"User-Agent": ua}, timeout=20, follow_redirects=True)
            _robots[base] = robots.text_for_status(r.status_code, r.text)
        except httpx.HTTPError:
            _robots[base] = robots.text_for_status(None)
        cd = robots.crawl_delay(_robots[base], ua)
        if cd:
            _delay[p.netloc] = max(HOST_DELAY, min(cd, 600.0))
    return robots.can_fetch(_robots[base], ua, url)


def get(url: str, *, ua: str = UA, params: dict | None = None, headers: dict | None = None) -> httpx.Response:
    full = url if not params else f"{url}?{urllib.parse.urlencode(params)}"
    if not allowed(full, ua):
        raise Blocked(f"robots.txt disallows {url}")
    host = urllib.parse.urlsplit(url).netloc
    last_exc: Exception | None = None
    for attempt in range(4):
        _wait(host)
        try:
            r = httpx.get(url, params=params, timeout=60, follow_redirects=True,
                          headers={"User-Agent": ua, "Accept": "application/rss+xml, application/atom+xml, application/json, application/xml;q=0.9, */*;q=0.5", **(headers or {})})
        except httpx.HTTPError as e:
            last_exc = e
            time.sleep(2 ** attempt)
            continue
        if r.status_code in (401, 403):
            raise Blocked(f"HTTP {r.status_code} from {host} (automated clients refused)")
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(min(60, 5 * 2 ** attempt))
            continue
        r.raise_for_status()
        return r
    raise RuntimeError(f"giving up on {url}: {last_exc}")
