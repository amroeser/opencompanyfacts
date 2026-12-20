"""MCP tool: qualitative analysis of a company (chapters with quoted evidence, events, rules that matter)."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from app.mcp_tools.common import WEB_URL, Envelope, api, api_error, filing_citation
from app.mcp_tools.data import READ_ONLY, UNTRUSTED_NOTICE, VERSIONS, Company, untrusted


def register(mcp) -> None:
    VERSIONS["get_qualitative_analysis"] = "1.0.0"

    @mcp.tool(annotations=READ_ONLY, meta={"version": "1.0.0"}, tags={"v1.1", "analysis"})
    async def get_qualitative_analysis(
        company: Company,
        chapter: Annotated[Literal["business", "earning", "strategy", "market", "swot", "management", "ownership", "risks", "regulation", "esg", "events",
                                   "outlook", "catalysts", "questions"] | None, Field(description="One chapter; default: all")] = None,
    ) -> Envelope:
        """Qualitative analysis prepared from stored reports: each chapter quotes passages with filing, page and date, names
        gaps, and lists recent events, regulation that matters (with the company's own sentence as evidence) and which value driver they may touch.
        Labels are German, quotes are in the original language. No judgement, no price target."""
        st, d = await api(f"/v1/companies/{company}/qualitative")
        if st != 200:
            return api_error(st, d, "qualitative analysis")
        chapters = [c for c in d["chapters"] if chapter in (None, c["key"])]
        ids = {i for c in chapters for b in c["blocks"] for i in b["items"]}
        if chapter in (None, "events"):
            ids |= {e["evidence"] for e in d["events"]}
        if chapter in (None, "regulation"):
            ids |= {i["evidence"] for r in d["rules_matched"] for i in r["items"]} | {r["own_id"] for r in d["rules_matched"]}
        ev = [e for e in d["evidence"] if e["id"] in ids]
        cites, seen = [], set()
        for e in ev:
            s = e["source"]
            if s.get("filing_id") and (s["filing_id"], s.get("page")) not in seen and len(cites) < 20:
                seen.add((s["filing_id"], s.get("page")))
                cites.append(filing_citation(d["company"]["name"], s.get("title"), s["filing_id"], s.get("page"), source=e["id"]))
        data = {"as_of": d["as_of"], "documents": d["documents"], "chapters": chapters, "checks": d["checks"],
                "evidence": [{**e, "text": untrusted(e["text"]) if e["kind"] in ("quote", "event", "rule") else e["text"]} for e in ev]}
        if chapter in (None, "events"):
            data["events"] = [{**e, "title": untrusted(e["title"]), "also": len(e.get("also") or [])} for e in d["events"]]
        if chapter in (None, "regulation"):
            data["rules"] = [{k: r[k] for k in ("key", "name", "why", "touches", "own_id")} | {"items": [{k: i[k] for k in ("date", "stage", "effective", "evidence")} for i in r["items"]]} for r in d["rules_matched"]]
        return Envelope(data=data, citations=cites, sources=["Company filings, issuer news, regulators' publications; selection by Open Company Facts"], notes=[d["note"], UNTRUSTED_NOTICE],
                        web_url=f"{WEB_URL}/companies/{company}/research")
