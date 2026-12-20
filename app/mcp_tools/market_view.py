"""MCP tools `get_company_consensus` and `get_short_positions`: open sentiment sources with citations.

- Company-compiled consensus: the analyst consensus an issuer publishes on its own IR website (source file and as-of
  date cited). Labelled as compiled by the company, not independent.
- Net short positions: disclosures of 0.5 % or more published by the AMF (Licence Ouverte 2.0) and, until
  9 July 2026, by the FCA (Open Government Licence).
"""
from __future__ import annotations

from typing import Annotated

from pydantic import Field

from app.mcp_tools.common import WEB_URL, Citation, Envelope, api, api_error
from app.mcp_tools.data import READ_ONLY, VERSIONS

Company = Annotated[str, Field(description="Company slug, id, LEI, CIK or name")]


def register(mcp) -> None:
    VERSIONS["get_company_consensus"] = "1.0.0"
    VERSIONS["get_short_positions"] = "1.0.0"

    @mcp.tool(annotations=READ_ONLY, meta={"version": "1.0.0"}, tags={"v1.1", "market"})
    async def get_company_consensus(company: Company) -> Envelope:
        """Analyst consensus as compiled and published by the company itself (revenue, EBIT/EBITDA, EPS, DPS per
        period: mean, median, low, high, number of estimates). Cite the source file and as-of date; say that the
        company compiled it. Not investment advice."""
        st, d = await api(f"/v1/companies/{company}/consensus")
        if st != 200:
            return api_error(st, d, "company-compiled consensus")
        snap = d.get("snapshot")
        cites = [Citation(source=snap["source_url"], viewer_url=snap["source_url"], as_of=str(snap["as_of"]))] if snap else []
        return Envelope(
            company={"id": d["company_id"]},
            data={k: d[k] for k in ("snapshot", "metrics", "ratings", "history")},
            citations=cites,
            sources=["Issuer investor-relations website (company-compiled consensus)"],
            notes=[d["label"], d["note"]],
            web_url=f"{WEB_URL}/companies/{company}/market")

    @mcp.tool(annotations=READ_ONLY, meta={"version": "1.0.0"}, tags={"v1.1", "market"})
    async def get_short_positions(
        company: Company,
        days: Annotated[int, Field(ge=30, le=5000, description="Length of the daily series in days")] = 365,
    ) -> Envelope:
        """Disclosed net short positions (0.5 % of shares or more): current holders with their position and date,
        and a daily series of the disclosed total. Positions below the threshold are not public, so the total is a
        lower bound. Sources: AMF (France), FCA (UK, individual disclosures until 9 July 2026)."""
        st, d = await api(f"/v1/companies/{company}/short-positions", {"days": days})
        if st != 200:
            return api_error(st, d, "short positions")
        cites = [Citation(source=f"{r['regulator']}: {r['holder_name']} {r['net_short_pct']} % on {r['position_date']}",
                          viewer_url=r["source_url"]) for r in d.get("current", [])[:20]]
        return Envelope(
            company={"id": d["company_id"]},
            data={k: d.get(k) for k in ("total_pct", "current", "series", "last_disclosure", "regulators")},
            citations=cites,
            sources=[f"{v['name']}: {v['licence']}" for v in d["sources"].values()],
            notes=[d["note"]],
            web_url=f"{WEB_URL}/companies/{company}/market")
