"""Shared building blocks for MCP tools: response envelope, cursor pagination, structured errors, keyed API calls."""
from __future__ import annotations

import base64
import json
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.mcp_tools.security import current_principal

from app.core.config import _get  # noqa: E402

API_URL = _get("OPENCOMPANYFACTS_API", "http://localhost:8765").rstrip("/")
WEB_URL = _get("OPENCOMPANYFACTS_WEB", "http://localhost:3000").rstrip("/")
TOOLS_VERSION = "1.1.0"


class Citation(BaseModel):
    model_config = ConfigDict(extra="allow")
    company: str | None = None
    filing_title: str | None = None
    filing_id: str | None = None
    viewer_url: str | None = None
    page: int | None = None
    source: str | None = Field(None, description="Upstream source or licence note")


class ToolErrorInfo(BaseModel):
    code: str
    message: str


class Envelope(BaseModel):
    """Uniform result of every v1.1 tool. `data` holds the payload; `citations` let an assistant prove each claim.
    Point-in-time tools also fill as_of, data_as_of and formula_version (app/mcp_tools/as_of.py)."""
    model_config = ConfigDict(extra="forbid")
    tool_version: str = TOOLS_VERSION
    company: dict[str, Any] | None = None
    data: Any = None
    citations: list[Citation] = []
    next_cursor: str | None = Field(None, description="Pass back as `cursor` to fetch the next page; null = last page")
    sources: list[str] = Field([], description="Upstream data sources and their licences")
    notes: list[str] = []
    web_url: str | None = None
    error: ToolErrorInfo | None = None
    as_of: str | None = Field(None, description="Point in time asked for (ISO date); null = the latest data")
    data_as_of: str | None = Field(None, description="Newest date of the data this answer is built from (ISO date)")
    formula_version: str | None = Field(None, description="Version of the computation behind the figures; changes when its code changes")


def fail(code: str, message: str, **kw) -> Envelope:
    return Envelope(error=ToolErrorInfo(code=code, message=message), **kw)


def encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(json.dumps({"o": offset}).encode()).decode()


def decode_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        return max(0, int(json.loads(base64.urlsafe_b64decode(cursor.encode()))["o"]))
    except Exception:  # noqa: BLE001
        raise ValueError("invalid cursor") from None


def _headers() -> dict[str, str]:
    p = current_principal.get()
    return {"X-API-Key": p.raw_key} if p and p.raw_key else {}


async def api(path: str, params: dict | None = None, *, method: str = "GET", body: dict | None = None) -> tuple[int, Any]:
    """Call the REST API as the caller (their key is forwarded, so REST limits and usage apply to them too).
    Returns (status, json-or-None). Never raises for HTTP status codes."""
    clean = {k: v for k, v in (params or {}).items() if v is not None}
    if path.startswith("/v1/companies/"):  # REST takes slug/id/LEI; the tools also promise names
        key, _, rest = path[len("/v1/companies/"):].partition("/")
        from app.mcp_tools.data import _resolve  # late import: data imports this module

        hit = _resolve(key)
        if not hit:
            return 404, {"detail": f"No single company matches '{key}'. Use search_companies, then pass slug or LEI."}
        path = f"/v1/companies/{hit['id']}" + (f"/{rest}" if rest else "")
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.request(method, f"{API_URL}{path}", params=clean, json=body, headers=_headers())
    except httpx.HTTPError as e:
        return 503, {"detail": f"Open Company Facts API not reachable ({e.__class__.__name__})"}
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, None


def api_error(status: int, payload: Any, what: str) -> Envelope:
    detail = (payload or {}).get("detail") if isinstance(payload, dict) else None
    if isinstance(detail, list):
        detail = "; ".join(str(d.get("msg", d)) for d in detail)
    from app.mcp_tools.errors import http_code

    return fail(http_code(status), f"{what}: {detail or f'HTTP {status}'}")


def filing_citation(company: str | None, title: str | None, filing_id: str | None, page: int | None = None, offset: int | None = None,
                    source: str | None = None) -> Citation:
    url = f"{WEB_URL}/filings/{filing_id}" + (f"?offset={offset}" if offset else "") if filing_id else None
    return Citation(company=company, filing_title=title, filing_id=filing_id, viewer_url=url, page=page, source=source)
