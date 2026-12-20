"""Enterprise MCP tests: auth, limits, structured errors, audit, v1.1 tools, pagination, and a real
streamable-HTTP session at http://localhost:8765/mcp with and without an API key.

Needs the dev DB and the API on :8765 (with the MCP mount).
    .venv/bin/python -m pytest tests/api/test_mcp_enterprise.py -q
"""
import json
import os
import uuid

import httpx
import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.exceptions import ToolError

from app.db import connect
from app.mcp_server import mcp
from app.mcp_tools import security
from app.mcp_tools.security import AuthError, Principal, RateLimited, check_rate, principal_from_request

pytestmark = pytest.mark.asyncio
MCP_URL = os.environ.get("OPENCOMPANYFACTS_API", "http://localhost:8765").rstrip("/") + "/mcp"
ASML = "asml-holding-n-v"
NEW_TOOLS = {"list_screener_metrics", "screen_companies", "get_company_scores", "get_market_data", "get_ownership",
             "search_regulation", "get_company_regulation", "get_reported_kpis", "search_tables", "get_filing_tables",
             "get_esg", "list_macro_series", "get_macro_series", "get_reporting_calendar", "get_industry_classification",
             "get_fair_value_history", "reverse_dcf", "decision_support"}


def sc(result):
    if getattr(result, "structured_content", None):
        return result.structured_content
    return json.loads(result.content[0].text)


@pytest.fixture
def api_key():
    """A real key in the API key store (HMAC hash), low per-minute limit; deleted afterwards."""
    from app.core import auth

    raw = auth.new_key()
    tag = uuid.uuid4().hex[:8]
    with connect() as conn:
        uid = conn.execute(
            """insert into users (email, auth_provider, auth_subject, role) values (%s, 'api', %s, 'student')
               returning id""", (f"mcp-test-{tag}@example.invalid", f"mcp-test-{tag}")).fetchone()["id"]
        kid = conn.execute(
            """insert into api_keys (user_id, name, key_prefix, key_hash, scopes, tier, rate_limit_per_min)
               values (%s, 'mcp test', %s, %s, '{read}', 'standard', 5) returning id::text""",
            (uid, auth.key_prefix(raw), auth.hash_key(raw))).fetchone()["id"]
        conn.commit()
    auth.invalidate_cache()
    yield raw, kid
    with connect() as conn:
        conn.execute("delete from mcp_audit where identity = %s", (kid,))
        conn.execute("delete from api_keys where id = %s", (kid,))
        conn.execute("delete from users where id = %s", (uid,))
        conn.commit()
    auth.invalidate_cache()


# ───────────── unit: identity and limits ─────────────

def test_stdio_and_trusted_and_anonymous():
    assert principal_from_request(None).kind == "stdio"
    assert principal_from_request({}, "127.0.0.1").kind == "trusted"
    p = principal_from_request({}, "203.0.113.9")
    assert p.kind == "anonymous" and p.identity == "anon:203.0.113.9" and p.per_minute == security.ANON_PER_MIN


def test_require_key(monkeypatch):
    monkeypatch.setenv("MCP_REQUIRE_KEY", "1")
    with pytest.raises(AuthError) as e:
        principal_from_request({}, "203.0.113.9")
    assert e.value.code == "auth_required"


def test_invalid_key_and_oauth_token():
    with pytest.raises(AuthError) as e:
        principal_from_request({"X-API-Key": "of_dev_" + "x" * 32}, "203.0.113.9")
    assert e.value.code == "invalid_key"
    with pytest.raises(AuthError) as e:
        principal_from_request({"Authorization": "Bearer eyJhbGciOi.not-an-opencompanyfacts-key"}, "203.0.113.9")
    assert e.value.code == "unsupported_token"


def test_valid_key_keeps_small_limit(api_key):
    raw, kid = api_key
    p = principal_from_request({"X-API-Key": raw}, "203.0.113.9")
    assert p.kind == "key" and p.identity == kid and p.per_minute == 5 and p.raw_key == raw
    assert raw not in repr(p)  # never in logs
    p2 = principal_from_request({"Authorization": f"Bearer {raw}"}, "203.0.113.9")
    assert p2.identity == kid


def test_rate_limit_bucket():
    p = Principal(identity=f"test:{uuid.uuid4()}", kind="anonymous", per_minute=3)
    for _ in range(3):
        check_rate(p)
    with pytest.raises(RateLimited) as e:
        check_rate(p)
    assert e.value.retry_after >= 1 and e.value.limit == 3


# ───────────── in-memory: tools, schemas, errors, pagination ─────────────

async def test_new_tools_listed_with_versions_and_schemas():
    async with Client(mcp) as c:
        tools = {t.name: t for t in await c.list_tools()}
    assert NEW_TOOLS <= set(tools)
    for name in NEW_TOOLS:
        t = tools[name]
        assert t.annotations.readOnlyHint is True
        assert t.outputSchema and "citations" in t.outputSchema.get("properties", {})
        assert (t.meta or {}).get("version") == "1.0.0", t.meta
    assert (tools["search_companies"].meta or {}).get("version") == "1.0.0"


async def test_decision_support_envelope():
    async with Client(mcp) as c:
        r = sc(await c.call_tool("decision_support", {"company": ASML, "profile": "neutral"}))
    if r.get("error"):
        assert r["error"]["code"] and r["error"]["message"]  # structured even when the engine lacks data
    else:
        assert r["company"]["slug"] == ASML and r["sources"] and r["notes"]


async def test_server_info_resource():
    async with Client(mcp) as c:
        res = await c.read_resource("opencompanyfacts://server-info")
    info = json.loads(res[0].text)
    assert info["version"] == "1.2.0" and info["tools"]["screen_companies"] == "1.0.0"
    assert "X-API-Key" in info["auth"]["http"]


async def test_structured_domain_error():
    async with Client(mcp) as c:
        r = sc(await c.call_tool("get_esg", {"company": "zzqx nonexistent corp 4711"}))
    assert r["error"]["code"] == "company_not_found" and r["data"] is None
    async with Client(mcp) as c:
        r = sc(await c.call_tool("list_macro_series", {"cursor": "!!bad!!"}))
    assert r["error"]["code"] == "invalid_cursor"


async def test_pagination_cursor_regulation():
    async with Client(mcp) as c:
        p1 = sc(await c.call_tool("search_regulation", {"limit": 3}))
        assert p1["next_cursor"] and len(p1["data"]["items"]) == 3
        p2 = sc(await c.call_tool("search_regulation", {"limit": 3, "cursor": p1["next_cursor"]}))
    ids1 = {i["id"] for i in p1["data"]["items"]}
    assert ids1.isdisjoint({i["id"] for i in p2["data"]["items"]})
    assert all(cit["viewer_url"] for cit in p1["citations"])
    assert p1["data"]["items"][0]["teaser"] is None or "<untrusted_document>" in p1["data"]["items"][0]["teaser"]


def _kpi_company_with_pages() -> str:
    """ASML when its reported KPIs carry page numbers (CI fixture), else the company with the most KPI values that
    all carry one. KPIs read from ESEF Markdown have no page when the XHTML original was not kept (storage policy,
    KEEP_RAW_ORIGINALS unset): the tool can only cite the page the table extraction knew."""
    with connect() as conn:
        r = conn.execute(
            """select c.slug from kpi_values k join companies c on c.id = k.company_id group by c.slug
               having bool_and(k.page is not null) order by (c.slug = %s) desc, count(*) desc limit 1""", (ASML,)).fetchone()
    if not r:
        pytest.skip("no company whose reported KPIs carry page numbers")
    return r["slug"]


async def test_data_tools_cite_sources():
    async with Client(mcp) as c:
        esg = sc(await c.call_tool("get_esg", {"company": ASML}))
        kpis = sc(await c.call_tool("get_reported_kpis", {"company": _kpi_company_with_pages()}))
        tables = sc(await c.call_tool("search_tables", {"query": "revenue", "company": ASML, "k": 3}))
        macro = sc(await c.call_tool("list_macro_series", {"limit": 2}))
        screen = sc(await c.call_tool("screen_companies", {"limit": 2, "country": ["NL"]}))
        oics = sc(await c.call_tool("get_industry_classification", {"company": ASML}))
    assert esg["citations"] and esg["citations"][0]["filing_id"]
    assert all("<untrusted_document>" in i["evidence"] for i in esg["data"]["items"] if i.get("evidence"))
    assert kpis["citations"] and kpis["citations"][0]["page"] is not None
    assert tables["citations"] and "<untrusted_document>" in tables["data"]["hits"][0]["caption"]
    assert macro["sources"] and macro["next_cursor"]
    assert screen["data"]["rows"] and screen["next_cursor"]
    assert oics["data"]["code"] and "CC BY 4.0" in oics["sources"][0]


async def test_fund_ownership_paged_with_sources():
    # N-PORT fund holdings are loaded by hand (python -m app.funds <quarter zip>); ASML when it has some (CI fixture)
    with connect() as conn:
        r = conn.execute(
            """select c.slug from fund_holdings h join companies c on c.id = h.company_id group by c.slug
               having count(*) > 2 order by (c.slug = %s) desc, count(*) desc limit 1""", (ASML,)).fetchone()
    if not r:
        pytest.skip("no N-PORT fund holdings loaded in this instance (python -m app.funds)")
    async with Client(mcp) as c:
        own = sc(await c.call_tool("get_ownership", {"company": r["slug"], "kind": "funds", "limit": 2}))
    assert own["data"]["rows"] and own["next_cursor"] and own["sources"]


async def test_filing_tables_untrusted_and_paged():
    async with Client(mcp) as c:
        hits = sc(await c.call_tool("search_tables", {"query": "revenue", "company": ASML, "k": 1}))
        fid = hits["data"]["hits"][0]["filing_id"]
        r = sc(await c.call_tool("get_filing_tables", {"filing_id": fid, "limit": 2}))
    assert len(r["data"]["tables"]) == 2 and r["next_cursor"]
    assert r["data"]["tables"][0]["content"].startswith("<untrusted_document>")
    assert r["citations"][0]["filing_id"] == fid


async def test_audit_row_written():
    async with Client(mcp) as c:
        await c.call_tool("list_macro_series", {"query": "audit-probe-" + uuid.uuid4().hex[:6]})
    with connect() as conn:
        row = conn.execute("""select identity, outcome, args from mcp_audit where tool = 'list_macro_series'
                              order by id desc limit 1""").fetchone()
    assert row["identity"] == "stdio" and row["outcome"] == "ok" and row["args"]["query"].startswith("audit-probe-")


# ───────────── real HTTP session at /mcp ─────────────

def _require_http():
    try:
        r = httpx.post(MCP_URL, json={}, headers={"Accept": "application/json, text/event-stream"}, timeout=20)
    except httpx.HTTPError:
        pytest.skip("API on :8765 not reachable")
    if r.status_code == 404:
        pytest.skip("MCP not mounted on the API")


async def test_http_session_without_key():
    _require_http()
    async with Client(StreamableHttpTransport(MCP_URL), timeout=60) as c:
        tools = {t.name for t in await c.list_tools()}
        r = sc(await c.call_tool("search_companies", {"query": "asml"}))
    assert NEW_TOOLS <= tools and r["companies"]


async def test_http_session_with_key_and_audit(api_key):
    _require_http()
    raw, kid = api_key
    async with Client(StreamableHttpTransport(MCP_URL, headers={"X-API-Key": raw}), timeout=60) as c:
        ok = sc(await c.call_tool("list_macro_series", {"limit": 1}))
    assert ok["data"]["series"]
    with connect() as conn:
        row = conn.execute("select outcome, tier, key_prefix from mcp_audit where identity = %s order by id desc limit 1",
                           (kid,)).fetchone()
    assert row and row["outcome"] == "ok" and row["tier"] == "standard" and row["key_prefix"]
    assert raw not in json.dumps(row, default=str)


async def test_http_key_limit_returns_429(api_key):
    """Over its 5/min limit the key is refused (HTTP 429 problem+json from the shared limiter, or the tool-level
    rate_limited error, whichever is hit first). Raw JSON-RPC posts: the FastMCP client waits on a 429 response."""
    _require_http()
    raw, _ = api_key
    hdrs = {"X-API-Key": raw, "Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_macro_series", "arguments": {"limit": 1}}}
    seen = []
    async with httpx.AsyncClient(timeout=60) as h:
        for _ in range(10):
            r = await h.post(MCP_URL, json=body, headers=hdrs)
            seen.append(r.status_code)
            if r.status_code == 429 or "rate_limited" in r.text:
                break
    assert seen[-1] == 429 or "rate_limited" in r.text, seen
    if r.status_code == 429:
        assert r.headers["content-type"].startswith("application/problem+json") and r.headers.get("retry-after")


async def test_tool_level_rate_limit_is_structured(monkeypatch):
    from app.mcp_tools import middleware

    p = Principal(identity=f"test:{uuid.uuid4()}", kind="key", tier="standard", per_minute=1)
    monkeypatch.setattr(middleware, "principal_from_request", lambda *a, **k: p)
    async with Client(mcp) as c:
        await c.call_tool("list_macro_series", {"limit": 1})
        with pytest.raises(ToolError) as e:
            await c.call_tool("list_macro_series", {"limit": 1})
    err = json.loads(str(e.value))["error"]
    assert err["code"] == "rate_limited" and err["retry_after_seconds"] >= 1 and err["limit"] == 1


async def test_http_invalid_key_rejected():
    _require_http()
    with pytest.raises(Exception) as e:  # noqa: B017 - 401 from the HTTP layer surfaces as a transport error
        async with Client(StreamableHttpTransport(MCP_URL, headers={"X-API-Key": "of_dev_" + "y" * 32}), timeout=30) as c:
            await c.list_tools()
    assert "401" in str(e.value) or "Unauthorized" in str(e.value) or "invalid" in str(e.value).lower()
