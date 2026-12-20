"""MCP tools for filing sections, people and governing bodies, and red flags.

    list_filing_sections   table of contents of a filing
    get_filing_section     text of one section (by key or standard key), with citation
    get_company_people     management, boards and officers with their sources
    get_red_flags          red flags of one company with rule and evidence
    screen_red_flags       companies by red flag

Registered from app/mcp_server.py. All tools call the REST API with the caller's key.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from app.mcp_tools.common import WEB_URL, Citation, Envelope, api, api_error, filing_citation
from app.mcp_tools.data import READ_ONLY, UNTRUSTED_NOTICE, VERSIONS, Company, untrusted

FILING_SOURCE = "Company filing text (SEC EDGAR, filings.xbrl.org ESEF, issuer websites); sections derived by Open Company Facts"
PEOPLE_SOURCE = "SEC Forms 3/4/5 (public domain), annual reports, Wikidata (CC0)"
FLAGS_NOTE = "Red flags are signals for further reading, not accusations. Quote the rule and the source when you mention one."


def register(mcp) -> None:
    for name in ("list_filing_sections", "get_filing_section", "get_company_people", "get_red_flags", "screen_red_flags"):
        VERSIONS[name] = "1.0.0"

    @mcp.tool(annotations=READ_ONLY, meta={"version": "1.0.0"}, tags={"v1.1", "filings"})
    async def list_filing_sections(
        filing_id: Annotated[str, Field(description="Filing id (UUID) from list_filings or search results")],
    ) -> Envelope:
        """Table of contents of a filing: each section with key, title, level, pages and character range, plus the
        keys of standard sections (risk_factors, mdna, outlook, remuneration, auditor_report, segments,
        related_parties, governance, controls, financial_statements). Use get_filing_section to read one."""
        st, d = await api(f"/v1/filings/{filing_id}/sections")
        if st != 200:
            return api_error(st, d, "filing sections")
        f = d["filing"]
        return Envelope(company={"name": f["company"], "slug": f["company_slug"]},
                        data={"sections": d["sections"], "standard": d["standard"]},
                        citations=[filing_citation(f["company"], f["title"], f["id"], source="table of contents")],
                        sources=[FILING_SOURCE], web_url=f"{WEB_URL}/filings/{f['id']}")

    @mcp.tool(annotations=READ_ONLY, meta={"version": "1.0.0"}, tags={"v1.1", "filings"})
    async def get_filing_section(
        filing_id: Annotated[str, Field(description="Filing id (UUID)")],
        section: Annotated[str, Field(description="Section key from list_filing_sections, or a standard key such as "
                                                  "risk_factors, mdna, outlook, remuneration, auditor_report")],
        offset: Annotated[int, Field(ge=0, description="Characters into the section; use next_offset to continue")] = 0,
        max_chars: Annotated[int, Field(ge=500, le=50_000)] = 12_000,
    ) -> Envelope:
        """Text of one filing section with its page and a viewer link. The text is copied from the filing and is
        wrapped in <untrusted_document>."""
        st, d = await api(f"/v1/filings/{filing_id}/sections/{section}", {"offset": offset, "max_chars": max_chars})
        if st != 200:
            return api_error(st, d, "filing section")
        f, c = d["filing"], d["citation"]
        return Envelope(company={"name": f["company"], "slug": f["company_slug"]},
                        data={"section": d["section"], "text": untrusted(d["text"]), "offset": d["offset"],
                              "complete_text": d["complete_text"]},
                        next_cursor=str(d["next_offset"]) if d["next_offset"] is not None else None,
                        citations=[filing_citation(f["company"], f["title"], f["id"], c["page"], c["char_start"], source=d["section"]["title"])],
                        sources=[FILING_SOURCE], notes=[UNTRUSTED_NOTICE],
                        web_url=f"{WEB_URL}/filings/{f['id']}?at={c['char_start']}")

    @mcp.tool(annotations=READ_ONLY, meta={"version": "1.0.0"}, tags={"v1.1", "companies"})
    async def get_company_people(
        company: Company,
        include_former: Annotated[bool, Field(description="Also people no longer in office")] = False,
    ) -> Envelope:
        """Management board, supervisory board / board of directors and officers of a company, merged from SEC
        Forms 3/4/5, the annual report and Wikidata. Each person lists the sources that name them and what the dates mean."""
        st, d = await api(f"/v1/companies/{company}/people", {"include_former": include_former})
        if st != 200:
            return api_error(st, d, "people")
        cites: list[Citation] = []
        for g in d["groups"]:
            for p in g["people"]:
                for s in p["sources"]:
                    if s["kind"] == "annual_report" and s.get("filing_id") and len(cites) < 10:
                        cites.append(filing_citation(None, s.get("filing_title"), s["filing_id"], s.get("page"), s.get("offset"),
                                                     source=f"{p['name']}: {s['role']}"))
        return Envelope(data=d, citations=cites, sources=[PEOPLE_SOURCE], notes=[d["note"]],
                        web_url=f"{WEB_URL}/companies/{company}/ownership")

    @mcp.tool(annotations=READ_ONLY, meta={"version": "1.0.0"}, tags={"v1.1", "analysis"})
    async def get_red_flags(company: Company) -> Envelope:
        """Red flags of one company (Beneish M-score, Altman distress, SEC 8-K items 4.01/4.02, auditor change,
        going-concern wording, amended or late annual reports, restated values, failed consistency checks), each with
        severity, rule, explanation and evidence."""
        st, d = await api(f"/v1/companies/{company}/red-flags")
        if st != 200:
            return api_error(st, d, "red flags")
        cites = [filing_citation(None, f["evidence"].get("filing_title"), f["evidence"]["filing_id"], None, f["evidence"].get("offset"),
                                 source=f["title"]) for f in d["flags"] if f["evidence"].get("filing_id")][:10]
        flags = [{**f, "evidence": {**f["evidence"], "quote": untrusted(f["evidence"]["quote"])} if f["evidence"].get("quote") else f["evidence"]}
                 for f in d["flags"]]
        return Envelope(data={"flags": flags, "count": d["count"]}, citations=cites,
                        sources=["Open Company Facts scores and checks; SEC EDGAR; company annual reports"],
                        notes=[FLAGS_NOTE, UNTRUSTED_NOTICE], web_url=f"{WEB_URL}/companies/{company}")

    @mcp.tool(annotations=READ_ONLY, meta={"version": "1.0.0"}, tags={"v1.1", "screener"})
    async def screen_red_flags(
        flag: Annotated[list[Literal["beneish_m", "altman_distress", "non_reliance_8k", "auditor_change_8k", "auditor_change",
                                     "going_concern", "amended_annual_report", "restated_values", "qc_flags",
                                     "late_annual_report", "annual_report_overdue"]] | None,
                        Field(description="Only companies with any of these flags")] = None,
        severity: Annotated[Literal["high", "medium", "low"] | None, Field(description="Minimum severity")] = None,
        index: Annotated[str | None, Field(description="Index code, e.g. DAX, DJI")] = None,
        country: Annotated[str | None, Field(description="ISO alpha-2 country code")] = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 25,
    ) -> Envelope:
        """Companies with red flags, most severe first. Signals for further reading, not accusations."""
        st, d = await api("/v1/red-flags/screen", {"flag": flag, "severity": severity, "index": index, "country": country,
                                                    "limit": limit})
        if st != 200:
            return api_error(st, d, "red-flag screen")
        return Envelope(data=d, sources=["Open Company Facts scores and checks; SEC EDGAR; company annual reports"],
                        notes=[FLAGS_NOTE], web_url=f"{WEB_URL}/screener/red-flags")
