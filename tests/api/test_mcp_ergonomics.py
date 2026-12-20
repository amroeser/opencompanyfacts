"""MCP ergonomics: fields projection, error catalog, as-of fields, prompts and the tool canary.

Unit tests need nothing; the in-memory MCP tests need the CI fixture DB and the API (OPENCOMPANYFACTS_API) like
tests/api/test_mcp.py.
"""
import json
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from app import freshness as F
from app import mcp_canary
from app.mcp_server import mcp
from app.mcp_tools import as_of, errors, projection

ROOT = Path(__file__).resolve().parents[2]
ASML = "asml-holding-n-v"


def sc(result):
    return result.structured_content if getattr(result, "structured_content", None) else json.loads(result.content[0].text)


def call_error(e: ToolError) -> dict:
    return json.loads(str(e))["error"]


# ───────────── projection (pure) ─────────────

def test_parse_paths():
    assert projection.parse("data.rows[].code") == [("key", "data"), ("key", "rows"), ("each", None), ("key", "code")]
    assert projection.parse("rows[*].values.*.value")[3] == ("any", None)
    assert projection.parse("items[2].x") == [("key", "items"), ("index", 2), ("key", "x")]
    for bad in ("", "a..b", "a.", ".a", "a[x]", "a.[0]", "x" * 201):
        with pytest.raises(projection.FieldsError):
            projection.parse(bad)
    with pytest.raises(projection.FieldsError):
        projection.parse_all(["a"] * 51)
    with pytest.raises(projection.FieldsError):
        projection.parse_all("data.rows")   # a string, not a list


def test_project_keeps_nesting_and_always_keys():
    res = {"tool_version": "1.0.0", "error": None, "next_cursor": "c1", "company": {"name": "ASML", "slug": "asml"},
           "data": {"total": 2, "rows": [{"code": "revenue", "values": {"2024": {"value": 1, "concept": "x"}, "2023": {"value": 2}}},
                                         {"code": "net_income", "values": {}}]},
           "citations": [{"filing_id": "f"}]}
    out, missed = projection.project(res, ["company.name", "data.rows[].code", "data.rows.values.*.value", "data.total", "nope.x"])
    assert out["company"] == {"name": "ASML"} and out["data"]["total"] == 2
    assert out["data"]["rows"][0] == {"code": "revenue", "values": {"2024": {"value": 1}, "2023": {"value": 2}}}
    assert out["data"]["rows"][1] == {"code": "net_income"}            # nothing under values: the key is left out
    assert "citations" not in out and out["next_cursor"] == "c1" and out["tool_version"] == "1.0.0" and "error" in out
    assert missed == ["nope.x"]
    one, _ = projection.project({"items": [{"a": 1}, {"a": 2}, {"a": 3}]}, ["items[1].a"])
    assert one == {"items": [{"a": 2}]}
    whole, missed = projection.project({"a": None, "b": [1, 2]}, ["a", "b"])
    assert whole == {"a": None, "b": [1, 2]} and missed == []


# ───────────── error catalog ─────────────

USE = re.compile(r"""(?:fail|tool_error|v1_error|AuthError|_err)\(\s*["']([a-z_]+)["']|["']error_code["']:\s*["']([a-z_]+)["']""")


def test_every_code_in_the_source_is_in_the_catalog():
    files = [ROOT / "app/mcp_server.py", ROOT / "app/mcp_analysis.py", *sorted((ROOT / "app/mcp_tools").glob("*.py"))]
    used = {a or b for f in files for a, b in USE.findall(f.read_text(encoding="utf-8"))}
    used |= {"quota_exceeded", "rate_limited"}                      # set by expression in the middleware
    assert used - set(errors.BY_CODE) == set(), "add new codes to app/mcp_tools/errors.py"
    assert {"company_not_found", "invalid_argument", "invalid_fields", "unknown_tool", "internal_error"} <= used | {"invalid_fields"}
    assert all(e.channel in ("result", "call") for e in errors.CATALOG)
    assert len(errors.BY_CODE) == len(errors.CATALOG)               # no code twice


def test_error_document_is_generated_from_the_catalog():
    doc = (ROOT / "docs/mcp-errors.md").read_text(encoding="utf-8")
    assert doc == errors.markdown(), "regenerate: python -m app.mcp_tools.errors > docs/mcp-errors.md"


def test_http_codes_and_v1_errors():
    assert errors.http_code(404) == "not_found" and errors.http_code(503) == "upstream_unavailable" and errors.http_code(500) == "upstream_error"
    assert errors.v1_error("company_not_found", "x", hits=[]) == {"error": "x", "error_code": "company_not_found", "hits": []}
    with pytest.raises(KeyError):
        errors.v1_error("made_up_code", "x")


# ───────────── as-of fields (pure) ─────────────

def test_parse_as_of():
    today = date(2026, 12, 13)
    assert as_of.parse_as_of(None) == (None, None) and as_of.parse_as_of("2024-03-31", today) == ("2024-03-31", None)
    assert as_of.parse_as_of("2024-03-31T23:30:00-02:00", today)[0] == "2024-04-01"     # cut to the UTC date
    assert as_of.parse_as_of("31.03.2024", today)[1]["error_code"] == "invalid_as_of"
    assert as_of.parse_as_of("2027-01-01", today)[1]["error_code"] == "as_of_in_future"


def test_newest_date_and_fill():
    data = {"rows": [{"known_from": "2024-02-01"}, {"known_from": "2025-02-10T08:00:00Z"}], "calendar": {"date": "2099-01-01"},
            "label": "2030-01-01"}
    assert as_of.newest_date(data, today=date(2026, 12, 13)) == "2025-02-10"     # future dates and other keys ignored
    out = as_of.fill("get_company_scores", {"data": data}, {})
    assert out["as_of"] is None and out["data_as_of"] == "2025-02-10" and out["formula_version"].startswith("scores-")
    assert as_of.fill("search_companies", {"x": 1}, {}) == {"x": 1}                # not a point-in-time tool
    assert as_of.fill("get_company_scores", {"error": {"code": "not_found"}}, {}) == {"error": {"code": "not_found"}}


def test_every_formula_has_code_and_every_point_in_time_tool_exists():
    for name in as_of.FORMULAS:
        v = as_of.formula_version(name)
        assert v and re.fullmatch(rf"{name}-[0-9a-f]{{10}}", v), name


async def test_point_in_time_tools_are_registered():
    async with Client(mcp) as c:
        names = {t.name for t in await c.list_tools()}
    assert set(as_of.POINT_IN_TIME) <= names


# ───────────── in-memory MCP: fields, errors, as_of, prompts ─────────────

async def test_every_tool_offers_fields():
    async with Client(mcp) as c:
        tools = await c.list_tools()
    assert tools and all("fields" in t.inputSchema["properties"] for t in tools)


async def test_fields_projection_on_envelope_and_v1_tools():
    async with Client(mcp) as c:
        r = sc(await c.call_tool("list_macro_series", {"limit": 3, "fields": ["data.series[].id", "data.total", "made.up"]}))
        assert set(r["data"]) == {"series", "total"} and all(set(s) == {"id"} for s in r["data"]["series"])
        assert "citations" not in r and r["next_cursor"] and any("made.up" in n for n in r["notes"])
        r = sc(await c.call_tool("search_companies", {"query": "asml", "fields": ["companies[].slug", "zzz"]}))
        assert r["companies"][0] == {"slug": ASML} and r["fields_unmatched"] == ["zzz"]


async def test_call_errors_have_catalog_codes():
    async with Client(mcp) as c:
        with pytest.raises(ToolError) as e:
            await c.call_tool("list_macro_series", {"limit": "many"})
        err = call_error(e.value)
        assert err["code"] == "invalid_argument" and err["details"][0]["loc"] == "limit" and "many" not in json.dumps(err)
        with pytest.raises(ToolError) as e:
            await c.call_tool("no_such_tool", {})
        assert call_error(e.value)["code"] == "unknown_tool"
        with pytest.raises(ToolError) as e:
            await c.call_tool("list_macro_series", {"fields": ["a..b"]})
        assert call_error(e.value)["code"] == "invalid_fields"


async def test_v1_tools_add_error_code():
    async with Client(mcp) as c:
        r = sc(await c.call_tool("list_filings", {"company": "zzqx nonexistent corp 4711"}))
        assert r["error_code"] == "company_not_found" and r["error"] and r["filings"] == []
        r = sc(await c.call_tool("read_filing", {"filing_id": "not-a-uuid"}))
        assert r["error_code"] == "invalid_argument"


async def test_get_financials_as_of():
    future = (datetime.now(UTC).date() + timedelta(days=3)).isoformat()
    async with Client(mcp) as c:
        assert sc(await c.call_tool("get_financials", {"company": ASML, "as_of": future}))["error_code"] == "as_of_in_future"
        assert sc(await c.call_tool("get_financials", {"company": ASML, "as_of": "last year"}))["error_code"] == "invalid_as_of"
        assert sc(await c.call_tool("get_financials", {"company": ASML, "as_of": "1990-01-01"}))["error_code"] == "before_history_start"
        latest = sc(await c.call_tool("get_financials", {"company": ASML, "statement": "IS"}))
        assert latest["as_of"] is None and latest["data_as_of"] and latest["formula_version"].startswith("financials-")
        cut = latest["data_as_of"]
        then = sc(await c.call_tool("get_financials", {"company": ASML, "statement": "IS", "as_of": cut}))
        assert then["as_of"] == cut and then["data_as_of"] <= cut
        both = sc(await c.call_tool("compare_companies", {"companies": [ASML, "nokia-oyj"], "as_of": cut}))
        assert both["as_of"] == cut and both["formula_version"].startswith("financials-")


async def test_envelope_tool_gets_as_of_fields():
    async with Client(mcp) as c:
        r = sc(await c.call_tool("get_company_scores", {"company": ASML}))
    if r.get("error"):
        pytest.skip(f"no scores in this fixture: {r['error']}")
    assert r["as_of"] is None and r["formula_version"].startswith("scores-")


async def test_prompts_and_error_resource():
    async with Client(mcp) as c:
        names = {p.name for p in await c.list_prompts()}
        assert {"peer_comparison", "red_flag_check", "dcf_valuation", "balance_sheet_analysis", "due_diligence_checklist"} <= names
        p = await c.get_prompt("balance_sheet_analysis", {"company": ASML, "years": "3", "as_of": "2024-06-30"})
        text = p.messages[0].content.text
        assert ASML in text and "as_of='2024-06-30'" in text and "cite every figure" in text
        res = await c.read_resource("opencompanyfacts://errors")
    codes = {e["code"] for e in json.loads(res[0].text)["errors"]}
    assert codes == set(errors.BY_CODE)


# ───────────── canary ─────────────

async def test_canary_has_an_example_for_every_tool():
    async with Client(mcp) as c:
        tools = await c.list_tools()
    ids = {"filing_id": "f", "macro_id": "m"}
    missing = {t.name: mcp_canary.example_args(t.name, t.inputSchema, ids)[1] for t in tools}
    assert {k: v for k, v in missing.items() if v} == {}, "add the tool to EXAMPLES in app/mcp_canary.py"
    for name, args in mcp_canary.EXAMPLES.items():
        t = next((t for t in tools if t.name == name), None)
        assert t is not None, f"EXAMPLES names a tool that does not exist: {name}"
        assert set(args) <= set(t.inputSchema["properties"]), name


def test_canary_classify():
    assert mcp_canary.classify({"data": 1}, None, None) == ("ok", None)
    assert mcp_canary.classify({"error": {"code": "not_found"}}, None, None) == ("degraded", "not_found")
    assert mcp_canary.classify({"error": "x", "error_code": "no_data"}, None, None) == ("degraded", "no_data")
    assert mcp_canary.classify({"error": {"code": "invalid_argument"}}, None, None) == ("failed", "invalid_argument")
    assert mcp_canary.classify({"error": "x"}, None, None) == ("failed", "uncoded_error")
    assert mcp_canary.classify(None, {"code": "internal_error"}, None) == ("failed", "internal_error")
    assert mcp_canary.classify({}, None, "data: bad") == ("failed", "schema_mismatch")
    assert mcp_canary.check_schema({"a": 1}, {"type": "object", "properties": {"a": {"type": "string"}}}).startswith("a:")


async def test_canary_run_store_and_health():
    from fastapi.testclient import TestClient

    from app.db import connect
    from app.main import app

    summary = await mcp_canary.run(only=["search_companies", "list_macro_series", "get_financials"])
    assert summary["tools_total"] == 3 and summary["failed"] == 0, summary
    assert all(r["status"] in ("ok", "degraded") for r in summary["results"])
    mcp_canary.store(summary)
    try:
        F.reset_cache()
        body = TestClient(app).get("/v1/health/data").json()
        assert body["mcp_canary"]["tools"] == 3 and body["mcp_canary"]["failures"] == []
        ds = next(d for d in body["datasets"] if d["key"] == "mcp_canary")
        assert ds["records_at_least"] >= 1 and ds["content"]["newest"]
    finally:
        with connect() as conn:
            conn.execute("delete from mcp_canary_runs where started_at = %s", (summary["started_at"],))
            conn.commit()
        F.reset_cache()


def test_canary_freshness_grades_failing_days():
    ds, now = F.BY_KEY["mcp_canary"], datetime(2026, 12, 14, 12, tzinfo=UTC)
    ok = F.evaluate(ds, now=now, last_run=now - timedelta(hours=2), fetched=None, newest=now - timedelta(hours=2), count=1)
    assert ok["status"] == "OK"
    one_bad = F.evaluate(ds, now=now, last_run=now - timedelta(hours=2), fetched=None, newest=now - timedelta(hours=26), count=1)
    assert one_bad["status"] == "AGING"
    two_bad = F.evaluate(ds, now=now, last_run=now - timedelta(hours=2), fetched=None, newest=now - timedelta(hours=52), count=1)
    assert two_bad["status"] == "STALE"


def test_worker_runs_the_canary_daily():
    from app import worker
    assert worker.JOBS["mcp_canary"].module == "app.mcp_canary" and worker.module_exists("app.mcp_canary")
    assert any(label == "mcp canary" for label, _, _ in worker.SCHEDULE)
