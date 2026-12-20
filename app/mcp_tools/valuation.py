"""MCP tools of standards-based valuation workbench, IDW base rate, sector monitor, DVFA report checklist.
Registered automatically by app/mcp_server.py (`_register_optional("app.mcp_tools.valuation")`).
All tools call the REST API with the caller's key, so REST limits and usage apply."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from app.mcp_tools.common import WEB_URL, Envelope, api, api_error, fail
from app.mcp_tools.data import READ_ONLY, VERSIONS

STANDARDS = ["DVFA Leitfaden für Unternehmensbewertungen im Aktienresearch (2018)", "DVFA Grundsätze für Finanzresearch (2018)",
             "IDW S 1 i.d.F. 2008", "KPMG Cost of Capital Study 2024 (benchmarks only)"]
DATA = ["Open Company Facts standardised financials (ESEF/XBRL, SEC EDGAR)", "Deutsche Bundesbank yield curve (open data)",
        "ECB / U.S. Treasury risk-free rates", "Damodaran ERP and industry betas (cited, not redistributed)",
        "share prices from the operator's opt-in provider (not redistributed)"]


def compact_workbench(d: dict) -> dict:
    """Keep the decision-relevant numbers; drop long tables (pure, tested)."""
    m = d.get("model") or {}
    return {
        "currency": d["currency"], "base_year": d["base_year"], "valuation_date": d["valuation_date"], "price": d.get("price"),
        "cost_of_capital": {k: d["cost_of_capital"][k] for k in ("risk_free", "mrp", "beta", "cost_of_equity", "cost_of_debt",
                                                                 "weights", "wacc")},
        "net_debt": {"value": d["net_debt"]["net_debt"], "as_of": d["net_debt"]["as_of"],
                     "items": [{k: i[k] for k in ("label", "value", "included")} for i in d["net_debt"]["items"]]},
        "dcf": d.get("dcf") and {"entity": {k: d["dcf"]["entity"].get(k) for k in ("enterprise_value", "equity_value", "per_share",
                                                                                   "terminal_value_share")},
                                  "fte": {k: d["dcf"]["fte"].get(k) for k in ("equity_value", "per_share")},
                                  "terminal_growth": d["dcf"]["terminal_growth"], "flags": d["dcf"]["flags"]},
        "idw": d.get("idw") and {k: d["idw"].get(k) for k in ("base_rate", "cost_of_equity", "value", "per_share",
                                                              "lower_bound_checks", "simplifications")},
        "eva": d.get("eva") and {k: d["eva"].get(k) for k in ("enterprise_value", "equity_value", "per_share", "conversions")},
        "multiples": {k: d["multiples"].get(k) for k in ("peer_basis", "peer_count", "peer_reason", "central_measure", "forecast_years",
                                                          "closest_comparable", "note", "forward_note")}
        | {"aggregate": {k: {x: a.get(x) for x in ("value", "n", "low", "high")} for k, a in d["multiples"]["aggregate"].items()},
           "peers": [p["name"] for p in d["multiples"]["peers"]]},
        "forecast": [{"year": y["year"], "revenue": y["income_statement"]["revenue"], "ebit": y["income_statement"]["ebit"],
                      "net_income": y["income_statement"]["net_income"], "fcff": y["fcff"]} for y in m.get("years", [])],
        "model_balanced": m.get("balanced"),
        "football_field": d["football_field"], "benchmarks": d["benchmarks"]["rows"], "notes": d["notes"],
    }


def register(mcp) -> None:
    for name in ("valuation_workbench", "idw_base_rate", "sector_monitor", "research_checklist"):
        VERSIONS[name] = "1.0.0"

    @mcp.tool(annotations=READ_ONLY, meta={"version": "1.0.0"}, tags={"v1.1", "analysis", "valuation"})
    async def valuation_workbench(
        company: Annotated[str, Field(description="Company slug, id, LEI, CIK or name")],
        terminal_growth: Annotated[float | None, Field(ge=-0.02, le=0.05, description="Terminal growth (decimal)")] = None,
        beta_source: Annotated[Literal["own", "peers", "damodaran"] | None, Field(description="Beta source")] = None,
        multiple_method: Annotated[Literal["median", "mean", "trimmed", "iqr"], Field(description="Central measure for peer multiples")] = "median",
        personal_taxes: Annotated[bool, Field(description="IDW S 1 with typified personal taxes (Tax-CAPM)")] = True,
    ) -> Envelope:
        """Standards-based valuation after DVFA and IDW S 1: closed three-statement forecast, entity DCF and flow to equity,
        IDW Ertragswert with the Bundesbank base rate, economic profit, trading multiples (DVFA forecast-year rule), betas,
        net-debt bridge, KPMG 2024 / IDW FAUB benchmarks and a football field. Every input carries its basis.
        Teaching tool: never present results as investment advice."""
        body = {k: v for k, v in {"terminal_growth": terminal_growth, "beta_source": beta_source, "multiple_method": multiple_method,
                                  "personal_taxes": personal_taxes}.items() if v is not None}
        st, d = await api(f"/v1/companies/{company}/valuation/workbench", method="POST", body=body)
        if st != 200:
            return api_error(st, d, "valuation workbench")
        c = d["company"]
        return Envelope(company={"id": c["id"], "name": c["name"], "slug": c["slug"]}, data=compact_workbench(d),
                        sources=STANDARDS + DATA, notes=["Inputs and their basis are in the data; change them via POST "
                                                         "/v1/companies/{key}/valuation/workbench."],
                        web_url=f"{WEB_URL}/companies/{c['slug']}/valuation")

    @mcp.tool(annotations=READ_ONLY, meta={"version": "1.0.0"}, tags={"v1.1", "valuation"})
    async def idw_base_rate(
        valuation_date: Annotated[str | None, Field(description="YYYY-MM-DD; default today")] = None,
    ) -> Envelope:
        """IDW Basiszinssatz from the Deutsche Bundesbank Svensson yield curve: 3-month average of spot rates,
        present-value-equivalent uniform rate, rounded to 1/4 pp (0.1 pp below 1%)."""
        st, d = await api("/v1/valuation/base-rate", {"valuation_date": valuation_date})
        if st != 200:
            return api_error(st, d, "base rate")
        return Envelope(data=d, sources=[d["source"], "IDW S 1 Tz. 116-117"])

    @mcp.tool(annotations=READ_ONLY, meta={"version": "1.0.0"}, tags={"v1.1", "valuation", "market"})
    async def sector_monitor(
        index: Annotated[str | None, Field(description="Index code, e.g. DAX, MDAX, SX5E")] = None,
        oics: Annotated[str | None, Field(description="OICS code prefix, e.g. TC or TC.SC")] = None,
    ) -> Envelope:
        """Valuation monitor for an index or sector: per company fundamentals and multiples, medians, historical median
        EV/EBITDA and P/E, equally weighted performance (price parts need the operator's opt-in price provider)."""
        if not index and not oics:
            return fail("invalid_argument", "Give index or oics.")
        st, d = await api("/v1/monitor", {"index": index, "oics": oics})
        if st != 200:
            return api_error(st, d, "sector monitor")
        rows = [{k: r.get(k) for k in ("name", "slug", "fiscal_year", "ev_ebitda", "pe", "ebitda_margin", "roe", "leverage", "sales_cagr_3y")}
                for r in d["rows"][:60]]
        return Envelope(data={"label": d["label"], "aggregate": d["aggregate"], "rows": rows, "history": d["history"],
                              "prices_available": d["prices_available"]}, sources=DATA, notes=d["notes"],
                        web_url=f"{WEB_URL}/monitor?u={'index:' + index if index else 'oics:' + str(oics)}")

    @mcp.tool(annotations=READ_ONLY, meta={"version": "1.0.0"}, tags={"v1.1", "research"})
    async def research_checklist(
        report: Annotated[dict, Field(description="Report JSON: {product_type, sections{key: text}, meta{}, valuation{}, recommendation{}}")],
    ) -> Envelope:
        """DVFA research-principles checklist with a weighted completeness score and a hint for every open item."""
        st, d = await api("/v1/research/checklist", method="POST", body=report)
        if st != 200:
            return api_error(st, d, "research checklist")
        return Envelope(data=d, sources=STANDARDS[:2])
