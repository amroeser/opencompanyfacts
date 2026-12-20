"""FastMCP middleware: authenticate every tool call, enforce per-minute limits and the shared daily quota, meter,
audit, and turn failures into structured tool errors (`{"error": {"code", "message", ...}}`) instead of tracebacks."""
from __future__ import annotations

import json
import logging
import time

from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware, MiddlewareContext

from app.mcp_tools.security import (AuthError, RateLimited, audit, check_rate, current_principal, meter_call,
                                    principal_from_request)

log = logging.getLogger("opencompanyfacts.mcp")


def _request():
    """(headers, client, API key info, request id) of the HTTP request behind this MCP message; headers None = stdio."""
    try:
        from fastmcp.server.dependencies import get_http_request

        req = get_http_request()
    except Exception:  # noqa: BLE001 - no HTTP request: stdio / in-memory transport
        return None, "stdio", None, None
    client = req.client.host if req.client else "unknown"
    state = getattr(req, "state", None)
    key_info = getattr(state, "api_key", None) if state is not None else None
    rid = getattr(state, "request_id", None) if state is not None else None
    if rid is None:
        rid = req.scope.get("state", {}).get("request_id") if isinstance(req.scope.get("state"), dict) else None
    return dict(req.headers), client, key_info, rid


def tool_error(code: str, message: str, **extra) -> ToolError:
    return ToolError(json.dumps({"error": {"code": code, "message": message, **extra}}))


class EnterpriseMiddleware(Middleware):
    async def on_call_tool(self, context: MiddlewareContext, call_next):
        name = getattr(context.message, "name", "?")
        args = getattr(context.message, "arguments", None) or {}
        t0 = time.monotonic()
        headers, client, key_info, rid = _request()
        try:
            principal = principal_from_request(headers, client, key_info)
        except AuthError as e:
            audit(None, name, args, e.code, 0, e.message, rid)
            raise tool_error(e.code, e.message, status=e.status) from None
        try:
            remaining = check_rate(principal)
        except RateLimited as e:
            audit(principal, name, args, "rate_limited" if e.reason == "rate" else "quota_exceeded", 0, str(e), rid)
            raise tool_error("rate_limited" if e.reason == "rate" else "quota_exceeded", str(e),
                             retry_after_seconds=e.retry_after, limit=e.limit) from None
        token = current_principal.set(principal)
        try:
            result = await call_next(context)
        except ToolError as e:
            ms = int((time.monotonic() - t0) * 1000)
            audit(principal, name, args, "tool_error", ms, str(e), rid)
            meter_call(principal, name, False, ms)
            raise
        except Exception as e:  # noqa: BLE001 - never leak tracebacks to clients
            ms = int((time.monotonic() - t0) * 1000)
            log.exception("tool %s failed", name)
            audit(principal, name, args, "error", ms, f"{e.__class__.__name__}: {e}", rid)
            meter_call(principal, name, False, ms)
            raise tool_error("internal_error", "The tool failed unexpectedly; the incident is logged.", request_id=rid) from None
        finally:
            current_principal.reset(token)
        ms = int((time.monotonic() - t0) * 1000)
        sc = getattr(result, "structured_content", None)
        outcome = "ok"
        if isinstance(sc, dict) and sc.get("error"):
            err = sc["error"]
            outcome = f"error:{err.get('code', 'error')}" if isinstance(err, dict) else f"error:{sc.get('error_code') or 'error'}"
        audit(principal, name, args, outcome, ms, None if remaining < 0 else f"remaining={remaining}", rid)
        meter_call(principal, name, outcome == "ok", ms)
        return result
