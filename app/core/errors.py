"""RFC 9457 problem details for every error response (`application/problem+json`).

Backwards compatible: `detail` stays a human-readable string (the web reads it), validation errors add
an `errors` list with field locations. Every problem carries `request_id` for support.
"""
from __future__ import annotations

import logging
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("opencompanyfacts.errors")
PROBLEM = "application/problem+json"
TYPE_BASE = "https://opencompanyfacts.example.edu/problems/"


def problem(status: int, detail: str, *, request: Request | None = None, type_: str | None = None,
            title: str | None = None, headers: dict | None = None, **extra) -> JSONResponse:
    phrase = HTTPStatus(status).phrase if status in HTTPStatus._value2member_map_ else "Error"
    body = {
        "type": type_ or (TYPE_BASE + phrase.lower().replace(" ", "-")),
        "title": title or phrase,
        "status": status,
        "detail": detail,
    }
    if request is not None:
        body["instance"] = request.url.path
        rid = getattr(request.state, "request_id", None)
        if rid:
            body["request_id"] = rid
    body.update(extra)
    return JSONResponse(body, status_code=status, media_type=PROBLEM, headers=headers)


def install(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return problem(exc.status_code, detail, request=request, headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        errors = [{"loc": list(e.get("loc", [])), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
        first = errors[0] if errors else {}
        where = ".".join(str(x) for x in first.get("loc", []) if x not in ("query", "body", "path"))
        detail = f"Invalid request: {where} {first.get('msg', '')}".strip() if errors else "Invalid request"
        return problem(422, detail, request=request, type_=TYPE_BASE + "validation-error",
                       title="Validation error", errors=errors)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        return problem(500, "Internal error. Quote the request_id when reporting it.", request=request)
