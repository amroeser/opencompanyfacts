"""MCP tools for the analysis engine. Registered from app/mcp_server.py via `register(mcp)`.

Tools are read-only and call the REST API (async, to avoid a self-call deadlock when MCP runs inside the API process).
Every number keeps its source; the DCF result explains its assumptions so an assistant can show students the reasoning.
"""
from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field

READ_ONLY = {"readOnlyHint": True, "openWorldHint": False}


def register(mcp) -> None:
    from app.mcp_server import _api_get, _citation, _resolve_company  # late import: avoid a circular import
    from app.db import connect
    from app.mcp_tools.errors import v1_error

    def resolve(company: str) -> dict | None:
        with connect() as conn:
            return _resolve_company(conn, company)

    @mcp.tool(annotations=READ_ONLY, meta={"version": "1.0.0"}, tags={"v1.0", "valuation"})
    async def analyse_cash_flows(
        company: Annotated[str, Field(description="Company slug, id, LEI or name")],
        years: Annotated[int, Field(description="How many fiscal years (oldest first)", ge=2, le=20)] = 10,
    ) -> dict:
        """Cash-flow quality: cash conversion (OCF / net income), free cash flow and margin, capex vs depreciation,
        Sloan accruals ratio, change in working capital, approximate ROIC, plus warning flags. Each year cites its filings."""
        c = resolve(company)
        if not c:
            return v1_error("company_not_found", f"No company matches '{company}'.")
        d = await _api_get(f"/v1/companies/{c['id']}/analysis/cashflow", {"years": years})
        if not d:
            return v1_error("no_data", "Not enough cash-flow data for this company.", company=c)
        for r in d["rows"]:
            r["citations"] = [_citation(c["name"], s.get("filing_title") or "source filing", s["source_filing_id"], page=s.get("page"))
                              for s in r.pop("sources", []) if s.get("source_filing_id")][:3]
        return d

    @mcp.tool(annotations=READ_ONLY, meta={"version": "1.0.0"}, tags={"v1.0", "valuation"})
    async def value_company_dcf(
        company: Annotated[str, Field(description="Company slug, id, LEI or name")],
        wacc: Annotated[float | None, Field(description="Override WACC as a decimal, e.g. 0.08")] = None,
        terminal_growth: Annotated[float | None, Field(description="Terminal growth as a decimal, e.g. 0.02")] = None,
        growth_start: Annotated[float | None, Field(description="First forecast year revenue growth (decimal)")] = None,
        margin_target: Annotated[float | None, Field(description="EBIT margin at the end of the forecast (decimal)")] = None,
        years: Annotated[int | None, Field(description="Forecast horizon in years (3-10)")] = None,
        net_debt: Annotated[float | None, Field(description="Override net debt in full currency units")] = None,
    ) -> dict[str, Any]:
        """FCFF discounted cash flow valuation with bear/base/bull scenarios and a WACC × terminal-growth sensitivity grid.
        Defaults come from the company's own history and public reference data (ECB / US Treasury rates, Damodaran ERP
        and betas); no market prices are used, so weights are book values. Educational estimate, not investment advice."""
        c = resolve(company)
        if not c:
            return v1_error("company_not_found", f"No company matches '{company}'.")
        params = {"wacc": wacc, "terminal_growth": terminal_growth, "growth_start": growth_start,
                  "margin_target": margin_target, "years": years, "net_debt": net_debt}
        d = await _api_get(f"/v1/companies/{c['id']}/analysis/dcf", params)
        if not d:
            return v1_error("no_data", "No standardised figures for this company yet.", company=c)
        b = d["base"]
        return {
            "company": c, "currency": d["currency"], "base_year": d["base_year"], "metric": d["metric"],
            "result": {"enterprise_value": b["enterprise_value"], "equity_value": b["equity_value"], "per_share": b["per_share"],
                       "wacc": d["wacc"], "terminal_value_share_of_ev": b["implied"]["terminal_value_share_of_ev"]},
            "scenarios": {k: {kk: v.get(kk) for kk in ("per_share", "equity_value", "enterprise_value", "assumptions")}
                          for k, v in d["scenarios"].items()},
            "assumptions": {k: {kk: v.get(kk) for kk in ("value", "basis", "as_of", "url", "note") if isinstance(v, dict) and v.get(kk) is not None}
                            for k, v in d["assumptions"].items() if isinstance(v, dict)},
            "sensitivity": d["sensitivity"], "notes": d["notes"],
            "web": f"http://localhost:3000/companies/{c['slug']}/analysis",
            "disclaimer": "Teaching model built on reported figures; not investment advice.",
        }
