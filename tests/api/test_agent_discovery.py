"""Agent discovery (app/routers/agent_discovery.py): /llms.txt, /llms-full.txt, the MCP server card and the Markdown
twin of a company page. Needs the CI fixture DB."""
import re

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.mcp_server import mcp
from app.routers import agent_discovery as ad

client = TestClient(app)
ASML = "asml-holding-n-v"


@pytest.fixture
async def tool_names():
    return {t.name for t in await mcp.list_tools(run_middleware=False)}


async def test_llms_txt_lists_api_mcp_and_method_notes(tool_names):
    r = client.get("/llms.txt")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/markdown")
    text = r.text
    assert text.startswith("# Open Company Facts\n\n> ") and "## API" in text and "## MCP" in text and "## Methodology" in text
    assert "http://testserver/mcp" in text and "http://testserver/v1/openapi.json" in text
    assert all(name in text for name in tool_names)
    links = re.findall(r"\(http://testserver(/v1/methods/[a-z0-9-]+\.md)\)", text)
    assert "/v1/methods/mcp-errors.md" in links and len(links) >= 3
    for path in links:                                    # every method link resolves
        assert client.get(path).status_code == 200, path
    assert "/admin/" not in text


async def test_llms_full_has_every_public_endpoint_and_tool(tool_names):
    text = client.get("/llms-full.txt").text
    paths = [p for p in app.openapi()["paths"] if "/admin/" not in p]
    missing = [p for p in paths if f" {p}\n" not in text and f" {p} (deprecated)\n" not in text]
    assert missing == []
    assert all(f"### {name}" in text for name in tool_names)
    assert "### dcf_valuation(company, wacc?, terminal_growth?)" in text
    assert "# MCP error catalog" in text and not re.search(r"^### [A-Z]+ /v1/admin/", text, re.M)


async def test_server_card(tool_names):
    for path in ("/.well-known/mcp", "/.well-known/mcp.json", "/.well-known/mcp/server-card.json"):
        card = client.get(path).json()
        assert card["endpoint"] == "http://testserver/mcp" and card["transport"]["type"] == "streamable-http"
        assert {t["name"] for t in card["tools"]} == tool_names and card["capabilities"]["tools"]["count"] == len(tool_names)
        assert card["links"]["llms_txt"].endswith("/llms.txt") and len(card["prompts"]) >= 5


def test_public_api_base_from_settings(monkeypatch):
    monkeypatch.setenv("OPENCOMPANYFACTS_PUBLIC_API", "https://api.example.edu/")
    assert client.get("/.well-known/mcp").json()["endpoint"] == "https://api.example.edu/mcp"


def test_methods_refuse_unknown_and_tricky_names():
    assert client.get("/v1/methods/no-such-note.md").status_code == 404
    assert client.get("/v1/methods/..%2Fsecrets.md").status_code == 404
    assert ad.method_text("../README") is None


def test_company_markdown_twin():
    r = client.get(f"/v1/companies/{ASML}.md")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/markdown")
    md = r.text
    assert md.startswith("# ASML") and "## Master data" in md and "| LEI | 724500Y6DUVHQD6OXN27 |" in md
    assert re.search(r"## Key figures, fiscal year \d{4}", md)
    row = next(line for line in md.splitlines() if line.startswith("| Revenue |"))
    assert "/filings/" in row and re.search(r"\| \d{4}-\d{2}-\d{2} \|$", row)    # source filing and known-since date
    assert "## Ratios" in md and "net income / revenue" in md and "## Sources and licences" in md
    assert 'rel="canonical"' in r.headers["link"]
    assert client.get("/v1/companies/724500y6duvhqd6oxn27.md").status_code == 200       # LEI, any case
    assert client.get("/v1/companies/zz-no-such-company.md").status_code == 404
    assert client.get(f"/v1/companies/{ASML}").headers["content-type"].startswith("application/json")   # JSON route unchanged


def test_company_markdown_without_figures_is_pure():
    c = {"slug": "x", "name": "X AG", "lei": None, "sources": [], "filings_count": 0}
    md = ad.company_markdown("https://api", "https://web", c, None, [], {}, {})
    assert "No standardised figures for this company yet." in md and "https://web/companies/x" in md
    assert "| Filings in this instance | 0 |" in md


def test_operations_skip_admin_and_read_parameters():
    ops = ad.operations({"paths": {"/v1/admin/x": {"get": {}}, "/v1/a/{k}": {"get": {"tags": ["t"], "summary": "S",
                         "parameters": [{"name": "k", "in": "path", "required": True, "schema": {"type": "string"}},
                                        {"name": "q", "in": "query", "schema": {"anyOf": [{"type": "integer"}, {"type": "null"}]}}]}}}})
    assert len(ops) == 1 and ops[0]["parameters"][1]["type"] == "integer" and ops[0]["parameters"][0]["required"]
