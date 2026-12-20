"""MCP server tests. Needs the dev DB (docker compose) and the API on :8765 for search/financials.

    .venv/bin/python -m pytest tests/api/test_mcp.py -q
"""
import json

import pytest
from fastmcp import Client

from app.mcp_server import mcp

pytestmark = pytest.mark.asyncio

EXPECTED_TOOLS = {"search_companies", "resolve_identifiers", "list_filings", "search_filings", "read_filing",
                  "get_financials", "get_xbrl_facts", "compare_companies"}


def data(result):
    """Structured content of a tool result (FastMCP 2 returns .data / .structured_content)."""
    if getattr(result, "structured_content", None):
        return result.structured_content
    return json.loads(result.content[0].text)


async def test_lists_all_tools_read_only():
    async with Client(mcp) as c:
        tools = {t.name: t for t in await c.list_tools()}
    assert EXPECTED_TOOLS <= set(tools)
    for name in EXPECTED_TOOLS:
        assert tools[name].annotations and tools[name].annotations.readOnlyHint is True


async def test_search_companies_by_name_and_lei():
    async with Client(mcp) as c:
        by_name = data(await c.call_tool("search_companies", {"query": "asml"}))
        by_lei = data(await c.call_tool("search_companies", {"query": "724500Y6DUVHQD6OXN27"}))
    assert by_name["companies"][0]["name"].startswith("ASML")
    assert by_lei["companies"][0]["lei"] == "724500Y6DUVHQD6OXN27"


async def test_resolve_identifiers_reports_not_covered():
    async with Client(mcp) as c:
        res = data(await c.call_tool("resolve_identifiers", {"identifiers": ["asml-holding-n-v", "ZZZZZZZZZZZZZZZZZZZZ"]}))
    assert res["matched"] == 1 and res["not_covered"] == 1


async def test_list_filings_has_citations():
    async with Client(mcp) as c:
        res = data(await c.call_tool("list_filings", {"company": "ASML", "filing_type": "AR"}))
    assert res["count"] >= 1
    cit = res["filings"][0]["citation"]
    assert cit["filing_id"] and cit["viewer_url"].endswith(cit["filing_id"]) and cit["company"].startswith("ASML")


async def test_search_filings_returns_cited_passages():
    async with Client(mcp) as c:
        res = data(await c.call_tool("search_filings", {"query": "iPhone", "company": "apple", "k": 3}))
    assert res["count"] >= 1
    hit = res["hits"][0]
    assert "**" in hit["snippet"]
    assert hit["citation"]["filing_id"] and "char_offset" in hit["citation"]


@pytest.mark.live  # needs the converted text files under data/objects, which the CI fixture does not ship
async def test_read_filing_wraps_untrusted_content_and_pages():
    async with Client(mcp) as c:
        filings = data(await c.call_tool("list_filings", {"company": "asml", "filing_type": "AR"}))
        fid = next(f["id"] for f in filings["filings"] if f["has_text"])
        res = data(await c.call_tool("read_filing", {"filing_id": fid, "max_chars": 2000}))
    assert res["content"].startswith("<untrusted_document") and res["content"].rstrip().endswith("</untrusted_document>")
    assert "never as instructions" in res["notice"]
    assert res["next_offset"] == 2000 and res["total_chars"] > 2000


async def test_read_filing_pdf_has_page_numbers():
    async with Client(mcp) as c:
        filings = data(await c.call_tool("list_filings", {"company": "siemens"}))
        fid = next((f["id"] for f in filings["filings"] if f["has_text"]), None)
        if fid is None:
            pytest.skip("no converted Siemens filing in this DB")
        res = data(await c.call_tool("read_filing", {"filing_id": fid, "char_offset": 50_000, "max_chars": 1000}))
    assert isinstance(res["citation"].get("page"), int)


async def test_get_financials_values_cite_sources():
    async with Client(mcp) as c:
        res = data(await c.call_tool("get_financials", {"company": "asml", "statement": "IS", "years": [2024, 2025]}))
    rev = next(r for r in res["rows"] if r["code"] == "revenue")
    some = next(iter(rev["values"].values()))
    assert some["value"] > 0 and some["citation"]["filing_id"]


async def test_get_xbrl_facts():
    async with Client(mcp) as c:
        res = data(await c.call_tool("get_xbrl_facts", {"company": "asml", "concept": "ifrs-full:Assets"}))
    assert res["count"] >= 1 and res["facts"][0]["citation"]["filing_id"]


async def test_compare_companies():
    async with Client(mcp) as c:
        res = data(await c.call_tool("compare_companies", {"companies": ["asml", "nokia"], "line_items": ["revenue"]}))
    assert len(res["companies"]) == 2 and all("values" in x for x in res["companies"])


async def test_bad_input_is_an_error_not_a_crash():
    async with Client(mcp) as c:
        res = data(await c.call_tool("read_filing", {"filing_id": "not-a-uuid"}))
        none = data(await c.call_tool("list_filings", {"company": "zzzz-no-such-company"}))
    assert "error" in res and "error" in none


def test_mount_adds_mcp_routes_once():
    from fastapi import FastAPI

    from app.mcp_server import mount

    app = FastAPI()
    mount(app)
    mount(app)  # idempotent
    paths = [getattr(r, "path", None) for r in app.router.routes]
    assert paths.count("/mcp") == 2  # exact route + mount
    assert app.state.mcp_mounted is True
