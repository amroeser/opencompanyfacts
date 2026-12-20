"""MCP tool `get_company_estimates`: licensed analyst consensus, ratings and price targets.

Only available when the operator connected a provider (Settings > Data sources & API keys). Every result carries the
provider attribution; the values are licensed to this instance and must not be redistributed.
"""
from __future__ import annotations

from typing import Annotated

from pydantic import Field

from app.mcp_tools.common import WEB_URL, Envelope, api, api_error
from app.mcp_tools.data import READ_ONLY, VERSIONS


def register(mcp) -> None:
    VERSIONS["get_company_estimates"] = "1.0.0"

    @mcp.tool(annotations=READ_ONLY, meta={"version": "1.0.0"}, tags={"v1.1", "market", "licensed"})
    async def get_company_estimates(
        company: Annotated[str, Field(description="Company slug, id, LEI, CIK or name")],
    ) -> Envelope:
        """Analyst consensus (EPS, revenue per fiscal year), recommendation counts and price target from the
        operator's licensed provider (LSEG, FactSet, Financial Modeling Prep or Finnhub). Returns an error when no
        provider is configured. Always show the attribution with the numbers; never present them as advice."""
        st, d = await api(f"/v1/companies/{company}/estimates")
        if st != 200:
            return api_error(st, d, "analyst estimates")
        return Envelope(
            company={"id": d["company_id"]},
            data={"attribution": d["attribution"],
                  **{k: d[k] for k in ("provider", "instrument", "consensus", "ratings", "price_target", "fetched_at", "notes")}},
            sources=[d["attribution"]],
            notes=[d["licence"], "Analyst estimates are third-party opinions, not investment advice."],
            web_url=f"{WEB_URL}/companies/{company}/market")
