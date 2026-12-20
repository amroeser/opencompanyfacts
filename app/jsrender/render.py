"""Rendering with Playwright and Chromium's headless shell. Imported only by the jsrender job (docker/jsrender.Dockerfile);
the rules it applies are in app.jsrender.policy. One page at a time, one fresh browser context per page (no cookies or
storage carried between pages), the browser closed at the end of the run."""
from __future__ import annotations

import time
import urllib.parse
from dataclasses import dataclass, field

from app import ingest_ir, robots
from app.ingest_esef import UA as BASE_UA
from app.jsrender import policy as P

# the same product token as every other request of the application (robots.txt groups match it), plus what it is
UA = BASE_UA[:-1] + "; renders pages with headless Chromium)" if BASE_UA.endswith(")") else BASE_UA + " (headless Chromium)"
LAUNCH_ARGS = ["--disable-dev-shm-usage", "--disable-gpu", "--no-first-run", "--disable-extensions",
               "--disable-background-networking", "--disable-component-update", "--disable-sync",
               "--metrics-recording-only", "--mute-audio", "--renderer-process-limit=2",
               "--js-flags=--max-old-space-size=256"]
NAV_TIMEOUT_MS = 60_000
SETTLE_MS = 8_000          # after DOMContentLoaded: wait for the page's data requests (network idle), at most this long
FETCH_TIMEOUT_MS = 20_000
MIN_TEXT = 200             # characters of visible text below which a page counts as empty


@dataclass
class Rendered:
    url: str
    status: str = "error"
    detail: str = ""
    final_url: str | None = None
    html: str | None = None
    data_urls: list[str] = field(default_factory=list)
    requests: int = 0
    blocked: dict[str, int] = field(default_factory=dict)
    ms: int = 0


ROBOTS_TIMEOUT_S = 15     # robots.txt of a host a page loads from: a host that does not answer is not waited on for 2 min


def _robots_ok(url: str) -> bool:
    """app.ingest_ir.robots_allows (RFC 9309, our User-Agent, shared cache) with a short timeout for the first fetch of a
    host's robots.txt; no answer = disallow (RFC 9309 'unreachable')."""
    import httpx

    p = urllib.parse.urlsplit(url)
    base = f"{p.scheme}://{p.netloc}"
    if p.scheme in ("http", "https") and p.netloc and base not in ingest_ir._robots:
        _wait(p.netloc, P.HOST_DELAY_S)
        try:
            resp = ingest_ir.client.get(base + "/robots.txt", timeout=ROBOTS_TIMEOUT_S)
            ingest_ir._robots[base] = robots.text_for_status(resp.status_code, resp.text)
        except httpx.ConnectError as e:
            if not ingest_ir._cert_error(e):  # a missing intermediate: ingest_ir completes the chain and retries
                ingest_ir._robots[base] = robots.text_for_status(None)
        except httpx.HTTPError:
            ingest_ir._robots[base] = robots.text_for_status(None)
    return ingest_ir.robots_allows(url)


def _crawl_delay(url: str) -> float | None:
    p = urllib.parse.urlsplit(url)
    return robots.crawl_delay(ingest_ir._robots.get(f"{p.scheme}://{p.netloc}", ""), ingest_ir.UA)


def _wait(netloc: str, gap: float) -> None:
    last = ingest_ir._last_hit.get(netloc, 0.0)  # shared with the static fetches of the same process (robots.txt)
    pause = gap - (time.monotonic() - last)
    if pause > 0:
        time.sleep(pause)
    ingest_ir._last_hit[netloc] = time.monotonic()


def _static_get(url: str, headers: dict) -> tuple[int, dict, bytes] | None:
    """GET without following redirects through app.ingest_ir's client (robots.txt and the host delay were applied by
    the caller). None when it fails."""
    import httpx

    keep = {k: v for k, v in headers.items() if k.lower() in ("accept", "accept-language", "content-type", "referer")}
    host = urllib.parse.urlsplit(url).hostname or ""
    for attempt in (0, 1):
        try:
            r = ingest_ir.client.get(url, headers=keep, follow_redirects=False)
            drop = {"content-encoding", "content-length", "transfer-encoding", "connection"}
            return r.status_code, {k: v for k, v in r.headers.items() if k.lower() not in drop}, r.content[:20_000_000]
        except httpx.ConnectError as e:
            if attempt or not (ingest_ir._cert_error(e) and ingest_ir.fetch_missing_intermediate(host)):
                return None
        except httpx.HTTPError:
            return None
    return None


class Renderer:
    def __init__(self) -> None:
        self.refused: dict[str, str] = {}   # host -> why it refused (401/403/429/challenge): not asked again this run
        self._cm = None
        self._pw = None
        self.browser = None

    def __enter__(self) -> Renderer:
        from playwright.sync_api import sync_playwright

        self._cm = sync_playwright()
        self._pw = self._cm.__enter__()
        self.browser = self._pw.chromium.launch(headless=True, args=LAUNCH_ARGS)
        return self

    def __exit__(self, *exc) -> None:
        try:
            if self.browser:
                self.browser.close()
        finally:
            if self._cm:
                self._cm.__exit__(*exc)

    def render(self, url: str) -> Rendered:
        from playwright.sync_api import Error as PwError
        from playwright.sync_api import TimeoutError as PwTimeout

        r = Rendered(url)
        t0 = time.monotonic()
        host = P.host_of(url)
        if host in self.refused:
            r.status, r.detail = "challenge", f"host refused earlier in this run ({self.refused[host]})"
            return r
        why = P.decide(url, "document")
        if why == "terms":
            r.status, r.detail = "terms_excluded", f"{host}: its terms forbid storing its content"
            return r
        if why != "load":
            r.status, r.detail = "error", f"not a page to render ({why})"
            return r
        if not _robots_ok(url):
            r.status, r.detail = "robots_blocked", f"robots.txt disallows {url}"
            return r
        delay = _crawl_delay(url)
        if delay and delay > P.MAX_CRAWL_DELAY_S:
            r.status, r.detail = "crawl_delay", f"robots.txt asks for {delay:g} s between requests: too slow to render"
            return r
        state: dict = {"n": 0, "main_status": None, "main_block": None}
        ctx = self.browser.new_context(user_agent=UA, locale="en-US", service_workers="block", accept_downloads=False,
                                       viewport={"width": 1280, "height": 2000})
        page = ctx.new_page()
        ctx.on("page", lambda p: p.close())  # pop-ups the page opens are closed at once

        def is_main(req) -> bool:
            try:
                return req.is_navigation_request() and req.frame == page.main_frame
            except PwError:
                return False

        def on_route(route) -> None:
            try:
                handle(route)
            except PwError:   # the request was cancelled meanwhile (page navigated, frame removed): nothing to do
                pass

        def handle(route) -> None:
            req = route.request
            u, rt = req.url, req.resource_type
            reason = P.decide(u, rt)
            if reason == "scheme":   # data:, blob: - no network
                route.continue_()
                return
            if reason == "load":
                if state["n"] >= P.MAX_REQUESTS:
                    reason = "limit"
                elif not _robots_ok(u):
                    reason = "robots"
            if reason != "load":
                r.blocked[reason] = r.blocked.get(reason, 0) + 1
                if is_main(req):
                    state["main_block"] = (reason, u)
                route.abort("blockedbyclient")
                return
            netloc = urllib.parse.urlsplit(u).netloc
            gap = P.gap_for(rt, _crawl_delay(u))
            pause = max(0.0, gap - (time.monotonic() - ingest_ir._last_hit.get(netloc, 0.0)))
            if time.monotonic() - t0 + pause > P.PAGE_BUDGET_S:
                r.blocked["time"] = r.blocked.get("time", 0) + 1
                route.abort("timedout")
                return
            state["n"] += 1
            _wait(netloc, gap)
            try:
                # redirects are not followed here: the browser asks for the next hop, which comes through this
                # handler again, so robots.txt and the terms are checked for every hop
                resp = route.fetch(max_redirects=0, timeout=FETCH_TIMEOUT_MS)
                status, headers = resp.status, resp.headers
            except PwError as e:
                if "certificate" not in str(e).lower() or req.method != "GET":
                    route.abort("failed")
                    return
                # a server that omits its intermediate certificate: the same client as the static jobs, which
                # completes the chain from the certificate's AIA address (app.ingest_ir.fetch_missing_intermediate)
                got = _static_get(u, req.headers)
                if got is None:
                    route.abort("failed")
                    return
                status, headers, body = got
                resp = None
            if is_main(req) and not 300 <= status < 400:
                state["main_status"] = status
            ctype = (headers.get("content-type") or "").lower()
            if rt in ("xhr", "fetch") and 200 <= status < 300 and ("json" in ctype or "xml" in ctype) and "svg" not in ctype \
                    and len(r.data_urls) < 20:
                r.data_urls.append(u)
            if resp is not None:
                route.fulfill(response=resp)
            else:
                route.fulfill(status=status, headers=headers, body=body)

        page.route("**/*", on_route)
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS)
            try:
                page.wait_for_load_state("networkidle", timeout=SETTLE_MS)
            except PwTimeout:
                pass   # a page that keeps polling: what is there after SETTLE_MS is read
            r.final_url = page.url
            full = page.content()
            title = page.title()
            text_len = page.evaluate("() => document.body ? document.body.innerText.length : 0")
            refusal = P.challenge(state["main_status"], title, full, text_len)
            if state["main_block"]:
                reason, where = state["main_block"]
                r.status = {"robots": "robots_blocked", "terms": "terms_excluded"}.get(reason, "error")
                r.detail = f"{reason}: {where}"
            elif refusal:
                self.refused[host] = refusal
                r.status, r.detail = "challenge", f"{refusal} - not bypassed; host skipped for the rest of the run"
            elif state["main_status"] and state["main_status"] >= 400:
                r.status, r.detail = "http_error", f"HTTP {state['main_status']}"
            else:
                html = page.evaluate(P.STRIP_JS)
                frames = []
                for f in page.frames:
                    if f == page.main_frame or not f.url.startswith(("http://", "https://")):
                        continue
                    try:
                        frames.append(P.frame_section(f.url, f.evaluate(P.STRIP_JS)))
                    except PwError:
                        continue
                if frames:
                    cut = html.rfind("</body>")
                    html = (html[:cut] + "".join(frames) + html[cut:]) if cut >= 0 else html + "".join(frames)
                r.html = html[:P.MAX_HTML]
                r.status = "ok" if text_len >= MIN_TEXT else "empty"
                r.detail = f"{text_len} characters of text" + (
                    f"; request cap of {P.MAX_REQUESTS} reached, {r.blocked['limit']} requests not made" if r.blocked.get("limit") else "")
        except PwTimeout:
            r.status, r.detail = "timeout", f"no DOMContentLoaded within {NAV_TIMEOUT_MS // 1000} s"
        except PwError as e:
            r.status, r.detail = "error", str(e).splitlines()[0][:200]
        finally:
            r.requests = state["n"]
            try:
                ctx.close()
            except PwError:
                pass
        r.ms = int((time.monotonic() - t0) * 1000)
        return r
