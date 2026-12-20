"""MCP error catalog: every error code the Open Company Facts MCP server emits, in one place, with stable codes.

Two channels (see docs/mcp-errors.md, generated from this module):

- domain errors are part of a normal tool result: {"error": {"code", "message"}} in the v1.1 envelope tools, and
  {"error": "<message>", "error_code": "<code>"} in the v1.0 tools (their result shape stays as it was);
- call errors are MCP tool errors (isError true) whose text is JSON {"error": {"code", "message", ...}}
  (authentication, limits, invalid arguments, unknown tool, internal failure).

A code never changes its meaning. New codes are added here first; tests/api/test_mcp_ergonomics.py checks that every code
used in app/mcp_server.py, app/mcp_analysis.py and app/mcp_tools/ is in the catalog and that the document is current.

    python -m app.mcp_tools.errors > docs/mcp-errors.md
"""
from __future__ import annotations

import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class ErrorSpec:
    code: str
    channel: str          # "result" (domain error in the tool result) or "call" (MCP tool error, isError true)
    retryable: bool       # the same call can succeed later without a change
    meaning: str
    action: str           # what a client (or the model) should do next


CATALOG: tuple[ErrorSpec, ...] = (
    # arguments
    ErrorSpec("invalid_argument", "result", False, "An argument has a wrong type, format or value (as a call error: the call violates the input schema).",
              "Fix the argument named in the message; the tool's input schema lists types and ranges."),
    ErrorSpec("invalid_cursor", "result", False, "The pagination cursor is not one this server issued.",
              "Omit the cursor to start from the first page; pass next_cursor values back unchanged."),
    ErrorSpec("invalid_fields", "call", False, "A path in `fields` is malformed (empty segment, bad index, too many or too long paths).",
              "Use dotted paths such as data.rows[].code; the message names the bad path."),
    ErrorSpec("invalid_as_of", "result", False, "`as_of` is not an ISO date (YYYY-MM-DD) or ISO date-time.",
              "Send an ISO date, e.g. 2024-03-31."),
    ErrorSpec("as_of_in_future", "result", False, "`as_of` lies after today (UTC); nothing can be known then yet.",
              "Omit as_of for the latest data or pass a past date."),
    ErrorSpec("before_history_start", "result", False, "Nothing was known about the company at `as_of` (no value published by then).",
              "Pass a later as_of."),
    # lookups
    ErrorSpec("company_not_found", "result", False, "No single company matches the given slug, id, LEI, CIK or name.",
              "Call search_companies (or resolve_identifiers) and pass the slug or LEI it returns."),
    ErrorSpec("not_found", "result", False, "The requested record (filing, fund, series, section ...) does not exist here.",
              "Check the id; list tools (list_filings, list_macro_series ...) return valid ids."),
    ErrorSpec("text_not_available", "result", True, "The filing has no converted text in storage (yet).",
              "Open original_url from the result, or try again after the next conversion run."),
    ErrorSpec("no_data", "result", True, "The company exists, but this kind of data has not been loaded or computed for it yet.",
              "Use another tool for the question, or try again after the next data run."),
    # upstream
    ErrorSpec("upstream_error", "result", True, "The REST API behind the tool answered with an unexpected status.",
              "Retry once; if it persists, report the message with the time of the call."),
    ErrorSpec("upstream_unavailable", "result", True, "The REST API behind the tool is not reachable or overloaded (HTTP 503).",
              "Retry with backoff (a few seconds, then longer)."),
    ErrorSpec("unauthorized", "result", False, "The REST API refused the forwarded credentials (HTTP 401).",
              "Send a valid API key (X-API-Key or Authorization: Bearer)."),
    ErrorSpec("forbidden", "result", False, "The REST API refused the call for this key (HTTP 403).",
              "Use a key with the needed scope or tier."),
    # call errors (MCP tool error, isError true)
    ErrorSpec("auth_required", "call", False, "This server requires an API key and none was sent (MCP_REQUIRE_KEY=1).",
              "Send X-API-Key: <key> or Authorization: Bearer <key> with the HTTP request."),
    ErrorSpec("invalid_key", "call", False, "The API key is unknown, revoked or expired.", "Create or renew a key on the account page."),
    ErrorSpec("unsupported_token", "call", False, "A bearer token that is not an Open Company Facts API key (OAuth is not configured).",
              "Send an Open Company Facts key (of_...)."),
    ErrorSpec("insufficient_scope", "call", False, "The API key lacks the 'read' scope.", "Use a key with the read scope."),
    ErrorSpec("auth_unavailable", "call", True, "Key verification is temporarily unavailable.", "Retry shortly."),
    ErrorSpec("rate_limited", "call", True, "Per-minute tool-call limit reached (in a result: the REST API answered HTTP 429).",
              "Wait retry_after_seconds (given in the error), then retry."),
    ErrorSpec("quota_exceeded", "call", True, "Daily quota of the key reached; resets at 00:00 UTC.", "Wait for the reset or use a higher tier."),
    ErrorSpec("unknown_tool", "call", False, "No tool with this name is registered.", "List the tools (tools/list) and use one of their names."),
    ErrorSpec("internal_error", "call", True, "The tool failed unexpectedly; the incident is logged with the request id.",
              "Retry once; report the request_id if it fails again."),
)
BY_CODE: dict[str, ErrorSpec] = {e.code: e for e in CATALOG}
HTTP_CODES = {400: "invalid_argument", 401: "unauthorized", 403: "forbidden", 404: "not_found", 422: "invalid_argument",
              429: "rate_limited", 503: "upstream_unavailable"}


def http_code(status: int) -> str:
    """The catalog code for a REST status a tool passes on."""
    return HTTP_CODES.get(status, "upstream_error")


def v1_error(code: str, message: str, **extra) -> dict:
    """Domain error of a v1.0 tool: the old `error` string stays, the stable code is added beside it."""
    if code not in BY_CODE:
        raise KeyError(f"error code {code!r} is not in the MCP error catalog (app/mcp_tools/errors.py)")
    return {"error": message, "error_code": code, **extra}


def markdown() -> str:
    """docs/mcp-errors.md: the catalog as a document (generated; edit CATALOG, then regenerate)."""
    out = [
        "# MCP error catalog",
        "",
        "<!-- generated by `python -m app.mcp_tools.errors > docs/mcp-errors.md` from app/mcp_tools/errors.py; do not edit by hand -->",
        "",
        "Every error the Open Company Facts MCP server emits has a stable code. A code never changes its meaning; new codes",
        "are added, none are reused. Errors arrive on one of two channels:",
        "",
        "* **result**: a domain error inside a normal tool result (`isError` is false). The v1.1 tools return",
        "  `{\"error\": {\"code\": \"...\", \"message\": \"...\"}, \"data\": null, ...}`; the v1.0 tools (search_companies,",
        "  resolve_identifiers, list_filings, search_filings, read_filing, get_financials, get_xbrl_facts, compare_companies,",
        "  analyse_cash_flows, value_company_dcf) keep their `\"error\": \"<message>\"` string and add `\"error_code\": \"<code>\"`.",
        "* **call**: an MCP tool error (`isError: true`) whose text is JSON `{\"error\": {\"code\": \"...\", \"message\": \"...\", ...}}`,",
        "  with `retry_after_seconds` for limits and `request_id` for internal errors. A call that violates the input schema",
        "  comes back here with code `invalid_argument` and the list of violations in `details`.",
        "",
        "Branch on `code` (or `error_code`), never on the message text. *Retryable* means the same call can succeed later",
        "without a change.",
        "",
        "| Code | Channel | Retryable | Meaning | What to do |",
        "|---|---|---|---|---|",
    ]
    for e in CATALOG:
        out.append(f"| `{e.code}` | {e.channel} | {'yes' if e.retryable else 'no'} | {e.meaning} | {e.action} |")
    out += [
        "",
        "## Related conventions",
        "",
        "* `fields` (every tool): a list of dotted paths that keeps only these parts of the result, e.g.",
        "  `[\"company.name\", \"data.rows[].code\", \"data.total\"]`. `[]` (or `[*]`) maps over a list, `[0]` picks one",
        "  element. `error`, `error_code`, `next_cursor`, `tool_version` and the as-of fields are always kept. A path that",
        "  matches nothing is listed in `notes` (v1.1) or `fields_unmatched` (v1.0) instead of failing the call.",
        "* As-of fields on point-in-time tools: `as_of` (the requested point in time, null = latest), `data_as_of`",
        "  (newest date of the data the answer is built from) and `formula_version` (version of the computation; it",
        "  changes whenever the code that computes the figures changes).",
        "",
    ]
    return "\n".join(out)


if __name__ == "__main__":
    sys.stdout.write(markdown())
