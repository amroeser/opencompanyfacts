"""Deprecation and sunset of API routes and response fields: one registry, headers by the standards.

A route (or some fields of its response) is marked where it is defined, with the decorator:

    @router.get("/v1/old")
    @deprecated(since="2026-11-01", sunset="2027-05-01", successor="/v1/new/{key}",
                reason=("Use the industry peers.", "Bitte die Branchen-Peers verwenden."))
    def old(...): ...

    @deprecated(since="2026-12-15", fields={"meta": "country_name"})   # only these fields, with their successors

install(app) (called once in app.main after every router is included) collects the marked routes, flags them in the
OpenAPI document and lets the middleware answer:

- Deprecation: @<unix seconds>               RFC 9745 (the date the route was deprecated, a structured-field date)
- Sunset: <HTTP-date>                        RFC 8594 (when the route goes away), when a date is set
- Link: <successor>; rel="successor-version" RFC 5829, with the request's path parameters filled in
- Link: </v1/deprecations#...>; rel="deprecation"   RFC 9745 (where the deprecation is described)
- Link: </v1/deprecations>; rel="sunset"     RFC 8594 (the sunset policy)

For deprecated fields the resource itself is not deprecated: the response carries the Link with rel="deprecation" and
Deprecated-Fields: <name>, <name> (Open Company Facts header), and the OpenAPI schema marks the fields deprecated.
After the sunset date a route that set gone_after_sunset answers 410 Gone (problem+json) with the same Link headers.
GET /v1/deprecations lists the registry. Policy and client guidance: docs/api-versioning.md.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from email.utils import format_datetime

from app.core import headers as hdr

ATTR = "__ocf_deprecation__"
DOC = "/v1/deprecations"


@dataclass
class Deprecation:
    since: date
    sunset: date | None = None
    successor: str | None = None
    reason: tuple[str, str] = ("", "")
    fields: dict[str, str | None] = field(default_factory=dict)   # field -> successor field (None: no successor)
    gone_after_sunset: bool = True
    path: str = ""
    methods: tuple[str, ...] = ()
    model: str | None = None          # name of the response model whose fields are deprecated
    _regex: re.Pattern | None = None

    @property
    def kind(self) -> str:
        return "fields" if self.fields else "route"

    @property
    def anchor(self) -> str:
        return re.sub(r"[^a-z0-9]+", "-", f"{'-'.join(self.methods)} {self.path}".lower()).strip("-")

    def status(self, today: date | None = None) -> str:
        today = today or datetime.now(UTC).date()
        return "sunset" if self.sunset and today >= self.sunset else "deprecated"


REGISTRY: list[Deprecation] = []


def _date(s: str | date | None) -> date | None:
    if s is None or isinstance(s, date):
        return s
    return date.fromisoformat(s)


def deprecated(*, since: str | date, sunset: str | date | None = None, successor: str | None = None,
               reason: tuple[str, str] | str = ("", ""), fields: dict[str, str | None] | list[str] | None = None,
               gone_after_sunset: bool = True):
    """Marks a route function (or the listed fields of its response) as deprecated. Put it below the route decorator."""
    since_d, sunset_d = _date(since), _date(sunset)
    if sunset_d and sunset_d < since_d:
        raise ValueError("sunset before deprecation")
    flds = dict.fromkeys(fields, None) if isinstance(fields, list) else dict(fields or {})
    info = Deprecation(since=since_d, sunset=sunset_d, successor=successor,
                       reason=(reason, reason) if isinstance(reason, str) else tuple(reason), fields=flds,
                       gone_after_sunset=gone_after_sunset and not flds)

    def mark(fn):
        setattr(fn, ATTR, info)
        return fn
    return mark


def install(app) -> list[Deprecation]:
    """Collects the marked routes of the app into REGISTRY and flags them in the OpenAPI document. Idempotent."""
    REGISTRY.clear()
    for r in app.routes:
        info = getattr(getattr(r, "endpoint", None), ATTR, None)
        if info is None or not getattr(r, "path", None):
            continue
        d = Deprecation(**{k: v for k, v in info.__dict__.items() if not k.startswith("_")})
        d.path, d.methods, d._regex = r.path, tuple(sorted(getattr(r, "methods", None) or ())), r.path_regex
        model = getattr(r, "response_model", None)
        inner = getattr(model, "__args__", (model,))[0] if model is not None else None
        d.model = getattr(inner, "__name__", None) if d.fields else None
        if d.kind == "route":
            r.deprecated = True
        REGISTRY.append(d)
    app.openapi_schema = None
    return REGISTRY


def find(path: str, method: str) -> tuple[Deprecation, dict] | None:
    for d in REGISTRY:
        m = d._regex.match(path) if d._regex else None
        if m and (not d.methods or method in d.methods or (method == "HEAD" and "GET" in d.methods)):
            return d, m.groupdict()
    return None


def _ts(d: date) -> int:
    return int(datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp())


def headers(d: Deprecation, params: dict | None = None) -> list[tuple[str, str]]:
    """The response headers of a deprecated route or field set (name, value); Link may appear more than once."""
    out: list[tuple[str, str]] = []
    links = [f'<{DOC}#{d.anchor}>; rel="deprecation"; type="application/json"']
    if d.kind == "route":
        out.append(("Deprecation", f"@{_ts(d.since)}"))
        if d.sunset:
            out.append(("Sunset", format_datetime(datetime(d.sunset.year, d.sunset.month, d.sunset.day, tzinfo=UTC), usegmt=True)))
            links.append(f'<{DOC}>; rel="sunset"; type="application/json"')
        if d.successor:
            try:
                # path parameters come decoded from the request path ("Łodz"): encode them again (RFC 3986), header
                # values are Latin-1 at most and a URL in a Link header must be a URI anyway
                succ = d.successor.format(**{k: hdr.path_param(v) for k, v in (params or {}).items()})
            except (KeyError, IndexError):
                succ = d.successor
            links.append(f'<{hdr.url(succ)}>; rel="successor-version"')
    else:
        out.append(("Deprecated-Fields", ", ".join(d.fields)))
    out += [("Link", v) for v in links]
    return out


def describe(d: Deprecation, lang: str = "en") -> dict:
    return {"path": d.path, "methods": list(d.methods), "kind": d.kind, "anchor": d.anchor, "deprecated_since": d.since.isoformat(),
            "sunset": d.sunset.isoformat() if d.sunset else None, "status": d.status(), "successor": d.successor,
            "fields": [{"name": k, "successor": v} for k, v in d.fields.items()], "model": d.model,
            "gone_after_sunset": d.gone_after_sunset, "reason": (d.reason[1] if lang == "de" else d.reason[0]) or None}


def annotate_openapi(schema: dict) -> dict:
    """Marks deprecated operations (with x-deprecated-since / x-sunset / x-successor) and deprecated fields."""
    for d in REGISTRY:
        ops = schema.get("paths", {}).get(d.path, {})
        for m in d.methods:
            op = ops.get(m.lower())
            if not isinstance(op, dict):
                continue
            if d.kind == "route":
                op["deprecated"] = True
                op["x-deprecated-since"] = d.since.isoformat()
                if d.sunset:
                    op["x-sunset"] = d.sunset.isoformat()
                if d.successor:
                    op["x-successor"] = d.successor
            else:
                op["x-deprecated-fields"] = [{"name": k, "successor": v, "since": d.since.isoformat(),
                                               "sunset": d.sunset.isoformat() if d.sunset else None} for k, v in d.fields.items()]
        props = schema.get("components", {}).get("schemas", {}).get(d.model or "", {}).get("properties", {})
        for k in d.fields:
            if k in props:
                props[k]["deprecated"] = True
    return schema


class Middleware:
    """Adds the deprecation headers to the responses of registered routes; answers 410 after a route's sunset."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not REGISTRY:
            return await self.app(scope, receive, send)
        hit = find(scope.get("path", ""), scope.get("method", "GET"))
        if not hit:
            return await self.app(scope, receive, send)
        d, params = hit
        extra = [(k.lower().encode("latin-1"), v.encode("latin-1", "replace")) for k, v in headers(d, params)]
        if d.gone_after_sunset and d.status() == "sunset":
            from app.i18n import tl
            detail = tl(f"This endpoint was retired on {d.sunset.isoformat()}.", f"Dieser Endpunkt wurde am {d.sunset.isoformat()} abgeschaltet.")
            succ = next((v[1:v.index(">")] for k, v in headers(d, params) if k == "Link" and 'rel="successor-version"' in v), None)
            if succ:
                detail += " " + tl(f"Successor: {succ}", f"Nachfolger: {succ}")
            body = json.dumps({"type": "https://opencompanyfacts.example.edu/problems/gone", "title": "Gone", "status": 410,
                               "detail": detail, "instance": scope.get("path"), "successor": succ}).encode()
            await send({"type": "http.response.start", "status": 410,
                        "headers": [(b"content-type", b"application/problem+json"), (b"content-length", str(len(body)).encode())] + extra})
            await send({"type": "http.response.body", "body": body})
            return

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                message = {**message, "headers": list(message.get("headers") or []) + extra}
            await send(message)
        await self.app(scope, receive, send_with_headers)
