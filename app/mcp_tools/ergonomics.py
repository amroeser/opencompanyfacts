"""MCP ergonomics middleware: the `fields` projection on every tool, the as-of fields of point-in-time tools, and catalog
codes for calls the server itself refuses (schema violations, unknown tools).

Runs inside EnterpriseMiddleware (registered after it), so authentication, limits and the audit log see the call as
the client sent it, and the audit records the projected result's outcome.

- tools/list: every tool's input schema gets an optional `fields` property (unless the tool has its own).
- tools/call: `fields` is taken out of the arguments before the tool runs; afterwards the result is projected
  (app/mcp_tools/projection.py). Paths that match nothing are named in notes (v1.1 envelope) or fields_unmatched (v1.0).
- point-in-time tools (app/mcp_tools/as_of.py): as_of, data_as_of and formula_version are filled where the tool did not.
- a call that violates the input schema answers invalid_argument with the violations (it used to be internal_error),
  an unknown tool name answers unknown_tool.
"""
from __future__ import annotations

import copy
import json
from typing import Any

from fastmcp.exceptions import NotFoundError, ValidationError
from fastmcp.server.middleware import Middleware, MiddlewareContext
from mcp.types import TextContent

from app.mcp_tools import as_of, projection
from app.mcp_tools.middleware import tool_error

FIELDS_SCHEMA = {
    "anyOf": [{"type": "array", "items": {"type": "string", "maxLength": projection.MAX_PATH_LEN}, "maxItems": projection.MAX_PATHS},
              {"type": "null"}],
    "default": None,
    "title": "Fields",
    "description": ("Optional: keep only these parts of the result, as dotted paths, e.g. [\"company.name\", \"data.rows[].code\"]. "
                    "[] maps over a list, [0] picks one element, * matches every key. error, next_cursor and the as-of fields "
                    "are always kept. Omit for the full result."),
}


def with_fields(tool):
    """A copy of the tool whose input schema also offers `fields`."""
    params = copy.deepcopy(tool.parameters or {"type": "object", "properties": {}})
    props = params.setdefault("properties", {})
    if "fields" in props:
        return tool
    props["fields"] = FIELDS_SCHEMA
    return tool.model_copy(update={"parameters": params})


def _violations(e: Exception) -> list[dict]:
    cause = e.__cause__
    errors = getattr(cause, "errors", None)
    if not callable(errors):
        return [{"msg": str(e)[:300]}]
    out = []
    for err in errors(include_url=False)[:20]:   # the rejected input is not echoed back
        out.append({"loc": ".".join(str(x) for x in err.get("loc", ()) if x not in ("arguments",)), "msg": err.get("msg"), "type": err.get("type")})
    return out


def _rebuild(result, sc: dict):
    """The tool result with new structured content and the matching JSON text block."""
    from fastmcp.tools.tool import ToolResult

    return ToolResult(content=[TextContent(type="text", text=json.dumps(sc, ensure_ascii=False, default=str))],
                      structured_content=sc, meta=getattr(result, "meta", None))


def shape(tool: str, sc: Any, arguments: dict, fields: list[str] | None) -> Any:
    """The structured result after the as-of fields and the projection. Pure (apart from formula hashes)."""
    if not isinstance(sc, dict):
        return sc
    out = as_of.fill(tool, sc, arguments)
    if fields is None or out.get("error"):
        return out
    projected, missed = projection.project(out, fields)
    if missed:
        note = "fields matched nothing: " + ", ".join(missed)
        if "notes" in out and isinstance(out.get("notes"), list):     # v1.1 envelope
            projected["notes"] = [*(projected.get("notes") or []), note]
        else:
            projected["fields_unmatched"] = missed
    return projected


class ErgonomicsMiddleware(Middleware):
    async def on_list_tools(self, context: MiddlewareContext, call_next):
        tools = await call_next(context)
        return [with_fields(t) for t in tools]

    async def on_call_tool(self, context: MiddlewareContext, call_next):
        name = getattr(context.message, "name", "?")
        args = dict(getattr(context.message, "arguments", None) or {})
        fields = args.pop("fields", None)
        if fields is not None:
            try:
                projection.parse_all(fields)
            except projection.FieldsError as e:
                raise tool_error("invalid_fields", str(e)) from None
        ctx = context.copy(message=context.message.model_copy(update={"arguments": args}))
        try:
            result = await call_next(ctx)
        except ValidationError as e:
            raise tool_error("invalid_argument", f"The arguments of {name} do not fit its input schema.", details=_violations(e)) from None
        except NotFoundError:
            raise tool_error("unknown_tool", f"No tool named {name!r}; list the tools to see their names.") from None
        sc = getattr(result, "structured_content", None)
        if not isinstance(sc, dict):
            return result
        new = shape(name, sc, args, fields)
        return result if new is sc else _rebuild(result, new)
