"""Mounts the Open Company Facts MCP server (streamable HTTP) into the API at /mcp.

app.main includes every module in app/routers; FastAPI routers cannot carry ASGI mounts, so this module
mounts directly on the app object (already created when app.main imports its routers).
Any failure here is logged and skipped: the REST API must never go down because of MCP.
"""
import logging

from fastapi import APIRouter

router = APIRouter(tags=["mcp"])  # no REST routes; kept so the auto-include loop treats this like any router

log = logging.getLogger("opencompanyfacts.mcp")

try:
    from app.main import app as _app
    from app.mcp_server import mount

    mount(_app, "/mcp")
except Exception:  # noqa: BLE001 - never break the API
    log.exception("MCP mount failed; the REST API keeps running without /mcp")
