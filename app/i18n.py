"""Language of an API response: English (default) or German, for the texts the server writes (labels, notes, reasons,
method texts). Data stays as it is: names from filings, codes, numbers (numbers are sent as numbers; the client formats them).

The language of a request: the query parameter `lang` (en/de), else the first tag of Accept-Language (the web app sends
the site language there), else English, so an API client that asks for nothing gets what it always got.

In code: tl("English", "Deutsch") picks by the request's language (a contextvar set by the middleware, so it is right in
any module a route calls, sync routes in threads included). A table of labels holds pairs and is resolved per request:
LABELS = {"revenue": ("Revenue", "Umsatzerlöse")}; pick(LABELS["revenue"]). English first, as in the web app's t(en, de).
(The PDF reports have their own language, app.report_pdf.lang, German first.)"""
from __future__ import annotations

from contextvars import ContextVar
from urllib.parse import parse_qs

from starlette.datastructures import MutableHeaders

API_LANG: ContextVar[str] = ContextVar("api_language", default="en")


def lang() -> str:
    return API_LANG.get()


def tl(en: str, de: str) -> str:
    return de if API_LANG.get() == "de" else en


def pick(pair: tuple[str, str] | str | None) -> str | None:
    """An (English, German) pair in the request's language; a plain string (a name, data) as it is."""
    if pair is None or isinstance(pair, str):
        return pair
    return pair[1] if API_LANG.get() == "de" else pair[0]


def from_request(query: str, accept_language: str | None) -> str:
    """The language of a request from its query string and Accept-Language header. Pure."""
    q = parse_qs(query).get("lang", [""])[0].lower()
    if q in ("en", "de"):
        return q
    first = (accept_language or "").split(",")[0].strip().lower()
    return "de" if first.startswith("de") else "en"


class Middleware:
    """Sets the language of each HTTP request, and says so in the response (Content-Language; Vary: Accept-Language so
    a cache never serves one language for the other)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        code = from_request(scope.get("query_string", b"").decode("latin-1"), headers.get("accept-language"))
        token = API_LANG.set(code)

        async def send_with_language(message):
            if message["type"] == "http.response.start":
                h = MutableHeaders(scope=message)
                h["Content-Language"] = code
                vary = h.get("Vary")
                if not vary or "accept-language" not in vary.lower():
                    h["Vary"] = f"{vary}, Accept-Language" if vary else "Accept-Language"
            await send(message)

        try:
            await self.app(scope, receive, send_with_language)
        finally:
            API_LANG.reset(token)
