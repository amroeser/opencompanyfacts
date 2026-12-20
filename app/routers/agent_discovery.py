"""Agent discovery: what an AI agent or crawler needs to find and use this instance without prior knowledge.

    GET /llms.txt                          short index (llmstxt.org): API, MCP, method notes, links
    GET /llms-full.txt                     every REST endpoint with its parameters, every MCP tool, prompt and resource,
                                           the error catalog and the method notes in one Markdown file
    GET /.well-known/mcp                   MCP server card (JSON): endpoint, transport, auth, tools, prompts, links
        (also /.well-known/mcp.json and /.well-known/mcp/server-card.json)
    GET /v1/companies/{key}.md             Markdown twin of a company page: master data, key figures and simple ratios,
                                           each figure with its source filing and the date it was first published
    GET /v1/methods/{name}.md              one method note (docs/methods) or the MCP error catalog (mcp-errors)

Everything is generated from what the instance runs: the OpenAPI document of this app, the MCP registry
(app.mcp_server) and the method notes, so the files never describe endpoints or tools that do not exist. The web app
serves the same files on its own origin (web/src/routes: llms[.]txt.ts, ...); links point at the API given by
OPENCOMPANYFACTS_PUBLIC_API (default: the URL the request came in on) and at the web app (OPENCOMPANYFACTS_WEB).
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from app.core import headers as hdr
from app.core.config import _get
from app.db import connect

router = APIRouter(tags=["meta"])

ROOT = Path(__file__).resolve().parents[2]
METHODS = ROOT / "docs" / "methods"
MARKDOWN = "text/markdown; charset=utf-8"
CACHE = {"Cache-Control": "public, max-age=3600"}
SUMMARY = ("Open filings, standardised financial statements and market context of listed companies from public, "
           "licence-checked sources, for teaching and research. Every figure names the filing it comes from.")
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")


def bases(request: Request) -> tuple[str, str]:
    """(public API base, web base) without a trailing slash."""
    api = (_get("OPENCOMPANYFACTS_PUBLIC_API") or str(request.base_url)).rstrip("/")
    web = (_get("OPENCOMPANYFACTS_WEB") or "http://localhost:3000").rstrip("/")
    return api, web


def _first_line(text: str | None) -> str:
    for line in (text or "").strip().splitlines():
        if line.strip():
            return line.strip()
    return ""


def method_notes() -> list[tuple[str, str]]:
    """(name, title) of the method notes shipped with the app (docs/methods/*.md)."""
    if not METHODS.is_dir():
        return []
    out = []
    for f in sorted(METHODS.glob("*.md")):
        title = _first_line(f.read_text(encoding="utf-8")).lstrip("# ").strip() or f.stem
        out.append((f.stem, title))
    return out


def method_text(name: str) -> str | None:
    if name == "mcp-errors":
        from app.mcp_tools.errors import markdown
        return markdown()
    if not _NAME.match(name):
        return None
    f = METHODS / f"{name}.md"
    return f.read_text(encoding="utf-8") if f.is_file() else None


# ───────────────────────── registries ─────────────────────────

def operations(openapi: dict) -> list[dict]:
    """Every documented GET/POST operation: method, path, tag, summary, description, parameters. Pure."""
    out = []
    for path, item in sorted((openapi.get("paths") or {}).items()):
        if "/admin/" in path:   # operator endpoints (ADMIN_TOKEN) are no use to an agent
            continue
        for method, op in item.items():
            if method not in ("get", "post", "put", "patch", "delete") or not isinstance(op, dict):
                continue
            params = [{"name": p.get("name"), "in": p.get("in"), "required": bool(p.get("required")),
                       "type": (p.get("schema") or {}).get("type") or _any_type(p.get("schema") or {}),
                       "description": _first_line(p.get("description") or (p.get("schema") or {}).get("description"))}
                      for p in op.get("parameters") or [] if isinstance(p, dict)]
            out.append({"method": method.upper(), "path": path, "tag": (op.get("tags") or ["other"])[0],
                        "summary": op.get("summary") or "", "description": (op.get("description") or "").strip(),
                        "deprecated": bool(op.get("deprecated")), "parameters": params})
    return out


def _any_type(schema: dict) -> str:
    types = [s.get("type") for s in schema.get("anyOf") or [] if s.get("type") and s.get("type") != "null"]
    return "|".join(types) or "any"


async def mcp_registry() -> dict[str, list[dict]]:
    """Tools, prompts and resources of the MCP server as registered in this process."""
    from app.mcp_server import mcp
    tools = sorted(await mcp.list_tools(run_middleware=False), key=lambda t: t.name)
    prompts = sorted(await mcp.list_prompts(run_middleware=False), key=lambda p: p.name)
    resources = await mcp.list_resources(run_middleware=False)
    templates = await mcp.list_resource_templates(run_middleware=False)
    return {
        "tools": [{"name": t.name, "description": (t.description or "").strip(), "version": (t.meta or {}).get("version"),
                   "parameters": t.parameters or {}} for t in tools],
        "prompts": [{"name": p.name, "description": (p.description or "").strip(),
                     "arguments": [{"name": a.name, "required": bool(a.required), "description": a.description or ""}
                                   for a in (p.arguments or [])]} for p in prompts],
        "resources": sorted([str(r.uri) for r in resources] + [str(t.uri_template) for t in templates]),
    }


def _params_md(schema: dict) -> list[str]:
    req = set(schema.get("required") or [])
    out = []
    for name, p in (schema.get("properties") or {}).items():
        t = p.get("type") or _any_type(p)
        desc = _first_line(p.get("description"))
        out.append(f"  - `{name}` ({t}{', required' if name in req else ''}){': ' + desc if desc else ''}")
    return out


# ───────────────────────── documents ─────────────────────────

def llms_txt(api: str, web: str, ops: list[dict], reg: dict, notes: list[tuple[str, str]], tag_text: dict[str, str]) -> str:
    """The short index. Pure."""
    by_tag: dict[str, list[dict]] = {}
    for o in ops:
        if not o["deprecated"]:
            by_tag.setdefault(o["tag"], []).append(o)
    lines = [
        "# Open Company Facts", "", f"> {SUMMARY}", "",
        f"This instance: REST API at {api}, web app at {web}. Everything is read-only. Anonymous use is rate-limited; "
        "an API key (header X-API-Key) raises the limits. Source and licence travel with every record; prices from "
        "licensed providers are shown, never exported.", "",
        "## API", "",
        f"- [OpenAPI specification]({api}/v1/openapi.json): every endpoint with parameters and response schemas",
        f"- [API reference]({api}/v1/docs): interactive documentation",
        f"- [Company as Markdown]({api}/v1/companies/{{slug}}.md): master data and key figures of one company with source "
        f"filing and date; the web page {web}/companies/{{slug}} has the same twin at {web}/companies/{{slug}}.md",
        f"- [Company directory]({api}/v1/companies?limit=50): slugs, LEIs and countries to start from",
    ]
    for tag in sorted(by_tag):
        sample = ", ".join(f"{o['method']} {o['path']}" for o in by_tag[tag][:3])
        n = len(by_tag[tag])
        lines.append(f"- {tag_text.get(tag) or tag} ({n} endpoint{'' if n == 1 else 's'}), e.g. {sample}")
    lines += [
        "", "## MCP", "",
        f"- [MCP endpoint]({api}/mcp): streamable HTTP, {len(reg['tools'])} read-only tools, every result cites its source",
        f"- [Server card]({api}/.well-known/mcp): transport, authentication, tools, prompts",
        f"- [Error catalog]({api}/v1/methods/mcp-errors.md): stable error codes and what to do",
        "- Prompts: " + ", ".join(p["name"] for p in reg["prompts"]),
        "- Tools: " + ", ".join(t["name"] for t in reg["tools"]),
        "", "## Methodology", "",
    ]
    lines += [f"- [{title}]({api}/v1/methods/{name}.md)" for name, title in notes]
    lines += [
        "", "## Optional", "",
        f"- [Everything in one file]({api}/llms-full.txt): all endpoints, tools and method notes",
        f"- [Data health]({api}/v1/health/data): freshness of every data kind",
        f"- [Bulk exports]({api}/v1/exports): Parquet and DuckDB snapshots with licence notes",
        "",
    ]
    return "\n".join(lines)


def llms_full(api: str, web: str, ops: list[dict], reg: dict, notes: list[tuple[str, str]]) -> str:
    """Everything in one Markdown file. Pure apart from reading the method notes."""
    lines = [
        "# Open Company Facts (full reference for language models)", "", f"> {SUMMARY}", "",
        f"API: {api} · Web: {web} · MCP: {api}/mcp · Generated {datetime.now(UTC).strftime('%Y-%m-%d %H:%M')} UTC from the running instance.",
        "", "## REST endpoints", "",
        "Errors are RFC 9457 problem details. List endpoints use limit/offset. Point-in-time endpoints take as_of (ISO date).", "",
    ]
    for o in ops:
        lines.append(f"### {o['method']} {o['path']}" + (" (deprecated)" if o["deprecated"] else ""))
        if o["summary"]:
            lines.append(o["summary"])
        if o["description"] and o["description"] != o["summary"]:
            lines.append(o["description"])
        for p in o["parameters"]:
            lines.append(f"- `{p['name']}` ({p['in']}, {p['type']}{', required' if p['required'] else ''})"
                         + (f": {p['description']}" if p["description"] else ""))
        lines.append("")
    lines += ["## MCP tools", "",
              "Every tool also takes `fields` (list of dotted result paths to keep). Point-in-time tools return as_of, "
              "data_as_of and formula_version.", ""]
    for t in reg["tools"]:
        lines += [f"### {t['name']}" + (f" (v{t['version']})" if t["version"] else ""), t["description"], *_params_md(t["parameters"]), ""]
    lines += ["## MCP prompts", ""]
    for p in reg["prompts"]:
        args = ", ".join(a["name"] + ("" if a["required"] else "?") for a in p["arguments"])
        lines += [f"### {p['name']}({args})", p["description"], ""]
    lines += ["## MCP resources", "", *[f"- {r}" for r in reg["resources"]], ""]
    for name, _ in [("mcp-errors", "MCP error catalog"), *notes]:
        text = method_text(name) or ""
        lines += ["---", "", text.strip(), ""]
    return "\n".join(lines)


def server_card(api: str, web: str, reg: dict) -> dict:
    """MCP server card. Pure apart from the auth settings."""
    from app.mcp_server import SERVER_VERSION
    from app.mcp_tools.security import ANON_PER_MIN, require_key
    return {
        "name": "opencompanyfacts", "title": "Open Company Facts", "version": SERVER_VERSION, "description": SUMMARY,
        "endpoint": f"{api}/mcp",
        "transport": {"type": "streamable-http", "url": f"{api}/mcp", "stateless": True},
        "authentication": {"required": require_key(), "schemes": ["X-API-Key header", "Authorization: Bearer <API key>"],
                           "anonymous_tool_calls_per_minute": None if require_key() else ANON_PER_MIN,
                           "keys": f"{web}/account/keys"},
        "capabilities": {"tools": {"count": len(reg["tools"]), "read_only": True, "fields_projection": True},
                         "prompts": {"count": len(reg["prompts"])}, "resources": {"count": len(reg["resources"])}},
        "tools": [{"name": t["name"], "version": t["version"], "description": _first_line(t["description"])} for t in reg["tools"]],
        "prompts": [{"name": p["name"], "description": p["description"]} for p in reg["prompts"]],
        "resources": reg["resources"],
        "links": {"llms_txt": f"{api}/llms.txt", "llms_full_txt": f"{api}/llms-full.txt", "openapi": f"{api}/v1/openapi.json",
                  "errors": f"{api}/v1/methods/mcp-errors.md", "documentation": f"{web}/developers", "health": f"{api}/v1/health/data"},
        "license": {"code": "AGPL-3.0-only", "data": "per source; every result lists its sources and licences"},
    }


@cache
def _tag_text() -> dict[str, str]:
    from app.main import TAGS
    return {t["name"]: t["description"].rstrip(".") for t in TAGS}


async def _gather(request: Request) -> tuple[str, str, list[dict], dict]:
    from app.main import app
    api, web = bases(request)
    return api, web, operations(app.openapi()), await mcp_registry()


@router.get("/llms.txt", response_class=PlainTextResponse, include_in_schema=False)
async def llms(request: Request):
    api, web, ops, reg = await _gather(request)
    return PlainTextResponse(llms_txt(api, web, ops, reg, method_notes(), _tag_text()), media_type=MARKDOWN, headers=CACHE)


@router.get("/llms-full.txt", response_class=PlainTextResponse, include_in_schema=False)
async def llms_full_txt(request: Request):
    api, web, ops, reg = await _gather(request)
    return PlainTextResponse(llms_full(api, web, ops, reg, method_notes()), media_type=MARKDOWN, headers=CACHE)


@router.get("/.well-known/mcp", include_in_schema=False)
@router.get("/.well-known/mcp.json", include_in_schema=False)
@router.get("/.well-known/mcp/server-card.json", include_in_schema=False)
async def mcp_card(request: Request):
    api, web = bases(request)
    return JSONResponse(server_card(api, web, await mcp_registry()), headers=CACHE)


@router.get("/v1/methods/{name}.md", response_class=PlainTextResponse, summary="A method note or the MCP error catalog as Markdown")
def method(name: str):
    text = method_text(name)
    if text is None:
        raise HTTPException(404, "No method note with this name")
    return PlainTextResponse(text, media_type=MARKDOWN, headers=CACHE)


# ───────────────────────── company twin ─────────────────────────

def _num(v: float | None) -> str:
    if v is None:
        return "–"
    return f"{v:,.0f}" if abs(v) >= 1000 else f"{v:,.4g}"


def _pct(a: float | None, b: float | None) -> str | None:
    return f"{a / b * 100:.1f} %" if a is not None and b not in (None, 0) else None


def _cell(v: Any) -> str:
    return str(v).replace("|", "\\|").replace("\n", " ") if v not in (None, "") else "–"


RATIOS = (("Net margin", "net_income", "revenue", "net income / revenue"),
          ("Operating margin", "operating_income", "revenue", "operating income / revenue"),
          ("Free cash flow margin", "free_cash_flow", "revenue", "free cash flow / revenue"),
          ("Equity ratio", "total_equity", "total_assets", "total equity / total assets"),
          ("Return on equity", "net_income", "total_equity", "net income / total equity (year end)"))


def company_markdown(api: str, web: str, c: dict, kf: dict | None, filings: list[dict], known: dict[str, str | None],
                     titles: dict[str, str]) -> str:
    """The Markdown twin of a company page. Pure."""
    slug = c["slug"]
    out = [f"# {c['name']}", ""]
    if c.get("description"):
        out += [f"> {_first_line(c['description'])}", ""]
    out += [f"Open Company Facts record · web page: {web}/companies/{slug} · JSON: {api}/v1/companies/{slug} · "
            f"generated {datetime.now(UTC).strftime('%Y-%m-%d %H:%M')} UTC", "",
            "## Master data", "", "| Field | Value | Source |", "|---|---|---|"]
    ind = c.get("industry") or {}
    rows = [("Legal name", c.get("legal_name"), None), ("Country", c.get("country_name") or c.get("country_code"), None),
            ("LEI", c.get("lei"), f"GLEIF, https://search.gleif.org/#/record/{c['lei']}" if c.get("lei") else None),
            ("SEC CIK", c.get("cik"), "SEC EDGAR" if c.get("cik") else None),
            ("Industry", ind.get("label"), " · ".join(x for x in (ind.get("source"), ind.get("as_of") and f"as of {ind['as_of']}") if x) or None),
            ("OICS class", c.get("oics_code"), "Open Industry Classification Standard (CC BY 4.0)" if c.get("oics_code") else None),
            ("ISIN", ", ".join(c.get("isins") or []) or None, None),
            ("Ticker", c.get("ticker") and f"{c['ticker']}" + (f" ({c['mic']})" if c.get("mic") else ""), None),
            ("Website", c.get("homepage_url"), " · ".join(x for x in (c.get("homepage_source"), c.get("homepage_as_of") and f"as of {c['homepage_as_of']}") if x) or None),
            ("Listing status", c.get("listing_status"), None),
            ("Filings in this instance", c.get("filings_count"), None)]
    out += [f"| {k} | {_cell(v)} | {_cell(s)} |" for k, v, s in rows if v not in (None, "")]
    out.append("")
    if kf:
        items = {i["code"]: i for i in kf["items"]}
        out += [f"## Key figures, fiscal year {kf['fiscal_year']} (period ending {kf['period_end']}, {kf['currency']})", "",
                "| Item | Value | Source filing | Page | Known since |", "|---|---:|---|---:|---|"]
        for i in kf["items"]:
            fid = i.get("source_filing_id")
            src = f"[{_cell(titles.get(fid) or 'filing')}]({web}/filings/{fid})" if fid else "–"
            out.append(f"| {_cell(i['label'])} | {_num(i['value'])} | {src} | {_cell(i.get('page'))} | {_cell(known.get(i['code']))} |")
        out += ["", "Values in full currency units as reported, standardised by Open Company Facts. *Known since* is the date the "
                "value was first published in this form (later restatements get a new date).", ""]
        ratio_rows = [(name, _pct((items.get(a) or {}).get("value"), (items.get(b) or {}).get("value")), formula)
                      for name, a, b, formula in RATIOS]
        ratio_rows = [r for r in ratio_rows if r[1]]
        if ratio_rows:
            out += [f"## Ratios, fiscal year {kf['fiscal_year']}", "", "| Ratio | Value | Formula |", "|---|---:|---|"]
            out += [f"| {n} | {v} | {f} |" for n, v, f in ratio_rows]
            out += ["", f"Computed from the key figures above (same sources). More ratios with inputs: {api}/v1/companies/{slug}/ratios", ""]
    else:
        out += ["## Key figures", "", "No standardised figures for this company yet.", ""]
    if filings:
        out += ["## Latest filings", "", "| Released | Type | Title | Source |", "|---|---|---|---|"]
        out += [f"| {f['released']} | {_cell(f['type_code'])} | [{_cell(f['title'])}]({web}/filings/{f['id']}) | {_cell(f['source'])} |"
                for f in filings]
        out.append("")
    srcs = c.get("sources") or []
    if srcs:
        out += ["## Sources and licences", ""]
        out += [f"- {s['name']} ({s.get('role')}): {s.get('licence') or 'see source'}" + (f", {s['url']}" if s.get("url") else "") for s in srcs]
        out.append("")
    out += ["## Machine access", "",
            f"- Financial statements: {api}/v1/companies/{slug}/financials (as_of=YYYY-MM-DD for figures as known then)",
            f"- MCP: get_financials(company=\"{slug}\") at {api}/mcp", f"- Everything else: {api}/llms.txt", ""]
    return "\n".join(out)


@router.get("/v1/companies/{key}.md", response_class=PlainTextResponse, tags=["companies"],
            summary="Company page as Markdown (master data, key figures with source and date)")
def company_md(key: str, request: Request):
    """The Markdown twin of the company page for agents and readers without JavaScript: master data, the latest
    annual key figures with source filing, page and the date each value was first published, simple ratios, the
    latest filings and the sources with their licences."""
    from app.main import company as company_record
    from app.routers.financials import key_figures

    with connect() as conn:
        hit = conn.execute(
            """select coalesce(m.slug, c.slug) as slug from companies c left join companies m on m.id = c.merged_into_id
               where c.slug = %(k)s or c.lei = upper(%(k)s) or c.cik = lpad(%(k)s, 10, '0') or c.id::text = lower(%(k)s) limit 1""",
            {"k": key}).fetchone()
    if not hit:
        raise HTTPException(404, "Company not found")
    c = company_record(hit["slug"]).model_dump()
    try:
        kf = key_figures(c["id"]).model_dump()
    except HTTPException:
        kf = None
    with connect() as conn:
        filings = conn.execute(
            """select f.id::text, f.title, t.code as type_code, s.name as source,
                      to_char(f.released_at at time zone 'UTC', 'YYYY-MM-DD') as released
               from filings f join sources s on s.id = f.source_id left join filing_types t on t.id = f.filing_type_id
               where f.company_id = %s and f.withdrawn_at is null order by f.released_at desc limit 5""", (c["id"],)).fetchall()
        known, titles = {}, {}
        if kf:
            ids = sorted({i["source_filing_id"] for i in kf["items"] if i.get("source_filing_id")})
            titles = {r["id"]: r["title"] for r in conn.execute(
                "select id::text, title from filings where id = any(%s::uuid[])", (ids,)).fetchall()}
            known = {r["code"]: r["k"] for r in conn.execute(
                """select line_item_code as code, to_char(min(known_from) at time zone 'UTC', 'YYYY-MM-DD') as k
                   from financial_values where company_id = %s and fiscal_year = %s and fiscal_period = 'FY' and known_to is null
                     and line_item_code = any(%s) group by 1""",
                (c["id"], kf["fiscal_year"], [i["code"] for i in kf["items"]])).fetchall()}
    api, web = bases(request)
    return PlainTextResponse(company_markdown(api, web, c, kf, filings, known, titles), media_type=MARKDOWN,
                             headers={"Cache-Control": "public, max-age=900", "Link": f'<{hdr.url(web + "/companies/" + c["slug"])}>; rel="canonical"'})
