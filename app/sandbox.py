"""Sandbox origin for original filings (third-party HTML / XHTML).

    .venv/bin/python -m uvicorn app.sandbox:app --port 8766

Filings are untrusted documents. They are never rendered on the API or web origin. This small app runs on a
separate origin (its own port or host, SANDBOX_ORIGIN) and serves only:

  GET /f/{filing_id}/{document name}   the original document
  GET /f/{filing_id}/{relative asset}  images and stylesheets next to it (same folder, allow-listed types)
  GET /healthz

Every response carries `Content-Security-Policy: sandbox` (opaque origin, no scripts, no forms, no popups),
`default-src 'none'`, images and styles only from this origin, and `frame-ancestors` limited to the web app.
The web viewer embeds it in an <iframe sandbox> as a second layer. Nothing is rewritten in the document.
"""
from __future__ import annotations

import threading
import time
from urllib.parse import urlparse

import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, PlainTextResponse, RedirectResponse, Response, StreamingResponse
from starlette.routing import Route

from app import originals
from app.core.config import settings

MAX_REMOTE_BYTES = 200 * 1024 * 1024
SEC_MIN_INTERVAL = 0.125  # SEC fair access: at most 10 requests per second per host; we stay at 8
_sec_lock = threading.Lock()
_sec_last = 0.0


def _throttle(url: str) -> None:
    global _sec_last
    if urlparse(url).hostname != "www.sec.gov":
        return
    with _sec_lock:
        wait = SEC_MIN_INTERVAL - (time.monotonic() - _sec_last)
        if wait > 0:
            time.sleep(wait)
        _sec_last = time.monotonic()


def csp() -> str:
    ancestors = " ".join(settings().sandbox_frame_ancestors) or "'none'"
    return ("sandbox; default-src 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            f"font-src 'self' data:; frame-ancestors {ancestors}; base-uri 'none'; form-action 'none'")


def _headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    h = {
        "Content-Security-Policy": csp(),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cross-Origin-Resource-Policy": "same-origin",
        "Cache-Control": "public, max-age=3600",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=(), interest-cohort=()",
    }
    return {**h, **(extra or {})}


def _plain(status: int, text: str) -> Response:
    return PlainTextResponse(text, status_code=status, headers=_headers({"Cache-Control": "no-store"}))


def _remote(url: str, media_type: str) -> Response:
    _throttle(url)
    client = httpx.Client(timeout=60, follow_redirects=False, headers={"User-Agent": originals.DOCUMENT_UA})
    try:
        upstream = client.send(client.build_request("GET", url), stream=True)
    except httpx.HTTPError:
        client.close()
        return _plain(502, "The public source did not answer.")
    if upstream.status_code != 200:
        upstream.close()
        client.close()
        return _plain(502, f"The public source returned {upstream.status_code}.")

    def body():
        sent = 0
        try:
            for chunk in upstream.iter_bytes(1 << 16):
                sent += len(chunk)
                if sent > MAX_REMOTE_BYTES:
                    break
                yield chunk
        finally:
            upstream.close()
            client.close()
    return StreamingResponse(body(), media_type=media_type, headers=_headers())


async def healthz(request: Request) -> Response:
    return _plain(200, "ok")


async def filing_root(request: Request) -> Response:
    orig = originals.resolve(request.path_params["filing_id"])
    if not orig:
        return _plain(404, "No original for this filing.")
    return RedirectResponse(f"/f/{request.path_params['filing_id']}/{orig.name}", status_code=307, headers=_headers())


def serve(filing_id: str, rest: str) -> Response:
    orig = originals.resolve(filing_id)
    if not orig:
        return _plain(404, "No original for this filing.")
    if rest == orig.name:
        if not orig.renderable:
            return _plain(415, "This original is not an HTML document; download it from the API instead.")
        media = f"{orig.mime}; charset=utf-8" if orig.mime == "text/html" else orig.mime
        if orig.path is not None:
            return FileResponse(orig.path, media_type=media, headers=_headers())
        return _remote(orig.url, media)
    loc = originals.asset_location(orig, rest)
    if not loc:
        return _plain(404, "Not an allowed asset of this document.")
    kind, where = loc
    media = originals.ASSET_TYPES[("." + rest.rsplit(".", 1)[-1]).lower()]
    if kind == "local":
        return FileResponse(where, media_type=media, headers=_headers())
    return _remote(where, media)


async def filing_file(request: Request) -> Response:
    from starlette.concurrency import run_in_threadpool

    if request.method not in ("GET", "HEAD"):
        return _plain(405, "Read only.")
    return await run_in_threadpool(serve, request.path_params["filing_id"], request.path_params["rest"])


app = Starlette(routes=[
    Route("/healthz", healthz),
    Route("/f/{filing_id}", filing_root),
    Route("/f/{filing_id}/", filing_root),
    Route("/f/{filing_id}/{rest:path}", filing_file, methods=["GET", "HEAD"]),
])
