"""MCP tool canary: call every registered MCP tool with example arguments and check the answer against its schema.

    python -m app.mcp_canary                    # in process (the tools reach the REST API at OPENCOMPANYFACTS_API)
    python -m app.mcp_canary --store            # and record the run in mcp_canary_runs (worker job, daily)
    python -m app.mcp_canary --url http://localhost:8765/mcp   # over streamable HTTP, as a client sees it
    python tools/mcp_canary.py ...              # the same from a checkout

Per tool:
    ok         the call answered and the structured result fits the tool's output schema
    degraded   a domain error from the catalog that says "no data here" (no_data, not_found, text_not_available ...):
               the tool works, this instance lacks the data for the example
    failed     a call error (internal_error, invalid_argument ...), a result that does not fit the output schema, an
               unknown error code, or no example arguments for a required parameter (a new tool must get an example)

Exit code 1 when a tool failed. The run is visible in the freshness register (app/freshness.py, data kind
"mcp_canary": the newest run without failures) and in GET /v1/health/data (mcp_canary: the last run and its failures).
Example arguments come from EXAMPLES, else from the parameter name (ARG_DEFAULTS); ids (filings, macro series) are
looked up from the data first, so the canary works on any instance.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import UTC, datetime
from typing import Any

COMPANY = os.environ.get("MCP_CANARY_COMPANY") or "asml-holding-n-v"
PEER = os.environ.get("MCP_CANARY_PEER") or "nokia-oyj"
DEGRADED = {"no_data", "not_found", "text_not_available", "before_history_start", "company_not_found", "upstream_unavailable"}

# per tool, arguments that the parameter names alone do not give; "{filing_id}" etc. are filled from lookups
EXAMPLES: dict[str, dict[str, Any]] = {
    "search_companies": {"query": "asml"},
    "search_filings": {"query": "revenue", "company": COMPANY, "k": 2},
    "search_tables": {"query": "revenue", "k": 2},
    "get_xbrl_facts": {"company": COMPANY, "concept": "Revenue", "limit": 3},
    "get_filing_section": {"filing_id": "{filing_id}", "section": "risk_factors", "max_chars": 500},
    "read_filing": {"filing_id": "{filing_id}", "max_chars": 500},
    "get_macro_series": {"ids": ["{macro_id}"], "max_points": 10},
    "get_fund_look_through": {"fund": "S&P 500"},
    "research_checklist": {"report": {"product_type": "equity_research", "sections": {"summary": "Canary test report."}}},
    "sector_monitor": {"index": "DAX"},
    "get_market_data": {"company": COMPANY, "include_prices": False},
    "screen_companies": {"limit": 3},
    "screen_red_flags": {"limit": 3},
    "search_regulation": {"limit": 3},
    "get_reporting_calendar": {"limit": 3},
    "list_macro_series": {"limit": 3},
    "list_screener_metrics": {"limit": 3},
    "get_industry_classification": {"company": COMPANY},
    "value_company_dcf": {"company": COMPANY},
    "reverse_dcf": {"company": COMPANY, "price": 100.0},   # without a price provider there is no last close to start from
    "get_fair_value_history": {"company": COMPANY, "points": 3},
}
ARG_DEFAULTS: dict[str, Any] = {
    "company": COMPANY, "companies": [COMPANY, PEER], "identifiers": [COMPANY, "ZZZZZZZZZZZZZZZZZZZZ"],
    "filing_id": "{filing_id}", "query": "revenue", "ids": ["{macro_id}"],
}


async def lookups(call) -> dict[str, str]:
    """Ids the examples need, taken from this instance's own data."""
    out = {"filing_id": "00000000-0000-0000-0000-000000000000", "macro_id": "imf.cpi_yoy.DE"}
    try:
        r = await call("list_filings", {"company": COMPANY, "limit": 10})
        filings = (r or {}).get("filings") or []
        best = next((f for f in filings if f.get("has_text")), filings[0] if filings else None)
        if best:
            out["filing_id"] = best["id"]
        r = await call("list_macro_series", {"limit": 1})
        series = ((r or {}).get("data") or {}).get("series") or []
        if series:
            out["macro_id"] = series[0]["id"]
    except Exception:  # noqa: BLE001 - the canary reports the tools themselves below
        pass
    return out


def _fill(v: Any, ids: dict[str, str]) -> Any:
    if isinstance(v, str) and v.startswith("{") and v.endswith("}") and v[1:-1] in ids:
        return ids[v[1:-1]]
    if isinstance(v, list):
        return [_fill(x, ids) for x in v]
    if isinstance(v, dict):
        return {k: _fill(x, ids) for k, x in v.items()}
    return v


def example_args(tool: str, schema: dict, ids: dict[str, str]) -> tuple[dict | None, list[str]]:
    """(arguments, required parameters without an example). Pure."""
    args = dict(EXAMPLES.get(tool) or {})
    missing = []
    for p in (schema or {}).get("required", []):
        if p in args:
            continue
        if p in ARG_DEFAULTS:
            args[p] = ARG_DEFAULTS[p]
        else:
            missing.append(p)
    return (None if missing else _fill(args, ids)), missing


def check_schema(result: Any, schema: dict | None) -> str | None:
    """None when the result fits the output schema, else the first violation (jsonschema comes with the mcp package;
    without it the check is skipped)."""
    if not schema:
        return None
    try:
        import jsonschema
    except ImportError:
        return None
    try:
        jsonschema.validate(result, schema)
    except jsonschema.ValidationError as e:
        where = "/".join(str(x) for x in e.absolute_path) or "(root)"
        return f"{where}: {e.message[:200]}"
    except jsonschema.SchemaError as e:
        return f"output schema invalid: {e.message[:200]}"
    return None


def classify(structured: Any, call_error: dict | None, schema_problem: str | None) -> tuple[str, str | None]:
    """(status, error code) of one tool call. Pure."""
    from app.mcp_tools.errors import BY_CODE

    if call_error is not None:
        return "failed", call_error.get("code") or "call_error"
    if schema_problem:
        return "failed", "schema_mismatch"
    err = structured.get("error") if isinstance(structured, dict) else None
    code = None
    if isinstance(err, dict):
        code = err.get("code")
    elif err:
        code = structured.get("error_code") or "uncoded_error"
    if code is None:
        return "ok", None
    if code not in BY_CODE:
        return "failed", code
    return ("degraded" if code in DEGRADED else "failed"), code


def _call_error(e: Exception) -> dict:
    try:
        return json.loads(str(e))["error"]
    except (ValueError, KeyError, TypeError):
        return {"code": "call_error", "message": str(e)[:300]}


async def run(url: str | None = None, only: list[str] | None = None, timeout: float = 90) -> dict:
    """Call every tool once; the summary and one row per tool."""
    from fastmcp import Client

    if url:
        from fastmcp.client.transports import StreamableHttpTransport
        key = os.environ.get("MCP_CANARY_KEY")
        target: Any = StreamableHttpTransport(url, headers={"X-API-Key": key} if key else None)
    else:
        from app.mcp_server import mcp
        target = mcp
    started = datetime.now(UTC)
    rows = []
    async with Client(target, timeout=timeout) as client:
        tools = sorted(await client.list_tools(), key=lambda t: t.name)
        version = None
        try:
            info = await client.read_resource("opencompanyfacts://server-info")
            version = json.loads(info[0].text).get("version")
        except Exception:  # noqa: BLE001
            pass

        async def call(name: str, args: dict) -> Any:
            r = await client.call_tool(name, args, raise_on_error=True)
            return r.structured_content

        ids = await lookups(call)
        for t in tools:
            if only and t.name not in only:
                continue
            args, missing = example_args(t.name, t.inputSchema, ids)
            row: dict[str, Any] = {"tool": t.name, "version": (t.meta or {}).get("version")}
            if args is None:
                rows.append({**row, "status": "failed", "code": "no_example", "message": f"no example for {', '.join(missing)}"})
                continue
            t0 = time.monotonic()
            structured, call_err, problem = None, None, None
            for attempt in (1, 2):
                try:
                    res = await client.call_tool(t.name, args, raise_on_error=True)
                    structured, call_err = res.structured_content, None
                    problem = check_schema(structured, t.outputSchema)
                except Exception as e:  # noqa: BLE001 - every failure is a finding, not a crash
                    call_err = _call_error(e)
                # over HTTP without a key the anonymous per-minute limit is lower than the number of tools: wait once
                wait = call_err.get("retry_after_seconds") if call_err and call_err.get("code") == "rate_limited" else None
                if attempt == 1 and isinstance(wait, int | float) and 0 < wait <= 65:
                    await asyncio.sleep(wait)
                    t0 = time.monotonic()
                    continue
                break
            status, code = classify(structured, call_err, problem)
            row.update(status=status, code=code, ms=int((time.monotonic() - t0) * 1000))
            if problem:
                row["message"] = problem
            elif call_err:
                row["message"] = str(call_err.get("message"))[:300]
            rows.append(row)
    count = {s: sum(r["status"] == s for r in rows) for s in ("ok", "degraded", "failed")}
    return {"started_at": started.isoformat(timespec="seconds"), "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "server_version": version, "transport": "http" if url else "in-process", "tools_total": len(rows), **count,
            "failed_tools": [r["tool"] for r in rows if r["status"] == "failed"], "results": rows}


def store(summary: dict) -> None:
    from psycopg.types.json import Jsonb

    from app.db import connect
    with connect() as conn:
        conn.execute(
            """insert into mcp_canary_runs (started_at, finished_at, server_version, transport, tools_total, tools_ok,
                                            tools_degraded, tools_failed, results)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (summary["started_at"], summary["finished_at"], summary["server_version"], summary["transport"],
             summary["tools_total"], summary["ok"], summary["degraded"], summary["failed"], Jsonb(summary["results"])))
        conn.commit()


def last_run(conn) -> dict | None:
    """The newest stored run for /v1/health/data: counts and the failed tools with their codes."""
    if not conn.execute("select to_regclass('mcp_canary_runs') is not null as x").fetchone()["x"]:
        return None
    r = conn.execute(
        """select started_at, server_version, transport, tools_total, tools_ok, tools_degraded, tools_failed,
                  (select coalesce(jsonb_agg(jsonb_build_object('tool', x->>'tool', 'code', x->>'code', 'message', x->>'message')), '[]')
                   from jsonb_array_elements(results) x where x->>'status' = 'failed') as failures
           from mcp_canary_runs order by started_at desc limit 1""").fetchone()
    if not r:
        return None
    return {"started_at": r["started_at"].isoformat(), "server_version": r["server_version"], "transport": r["transport"],
            "tools": r["tools_total"], "ok": r["tools_ok"], "degraded": r["tools_degraded"], "failed": r["tools_failed"],
            "failures": r["failures"]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="mcp_canary", description="Call every MCP tool once and check its answer.")
    ap.add_argument("--url", help="MCP endpoint (streamable HTTP); default: in process")
    ap.add_argument("--tool", action="append", help="only this tool (repeatable)")
    ap.add_argument("--store", action="store_true", help="record the run in mcp_canary_runs")
    ap.add_argument("--json", action="store_true", help="print the whole result as JSON")
    a = ap.parse_args(argv)
    summary = asyncio.run(run(a.url, a.tool))
    if a.store:
        store(summary)
    if a.json:
        print(json.dumps(summary, indent=1, default=str))
    else:
        for r in summary["results"]:
            if r["status"] != "ok":
                print(f"{r['status']:9} {r['tool']:30} {r.get('code') or ''} {r.get('message') or ''}"[:220])
        print(f"{summary['tools_total']} tools: {summary['ok']} ok, {summary['degraded']} degraded, {summary['failed']} failed")
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
