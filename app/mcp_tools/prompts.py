"""MCP prompts: five research recipes that tell an assistant which tools to call, in which order, and how to cite.

    peer_comparison           a company against its industry peers on growth, margins, returns and balance sheet
    red_flag_check            accounting and governance warning signs, each with the filing that shows it
    dcf_valuation             a DCF with stated assumptions, scenarios and sensitivity, next to the reverse DCF
    balance_sheet_analysis    liquidity, leverage, working capital and the quality of equity over several years
    due_diligence_checklist   a structured first look at a company before deeper work

Registered from app/mcp_server.py. The texts are English like every tool description; the assistant answers in the
user's language. Each recipe ends with the same rules: cite every figure, say what is missing, no investment advice.
"""
from typing import Annotated

from pydantic import Field

RULES = (
    "Rules: cite every figure with the citation the tool returned (filing title, filing_id, page or viewer_url). "
    "Use fields=[...] to keep large results small. Report point-in-time fields (as_of, data_as_of, formula_version) "
    "where a tool returns them. If a tool answers with an error code, say what is missing instead of guessing; "
    "never fill gaps with outside knowledge without saying so. Currencies are not converted: compare ratios across "
    "currencies, not amounts. This is teaching material, not investment advice."
)

Company = Annotated[str, Field(description="Company slug, LEI or name, e.g. 'asml-holding-n-v'")]


def _lines(*parts: str) -> str:
    return "\n".join(parts)


def register(mcp) -> None:
    @mcp.prompt(tags={"recipe"})
    def peer_comparison(
        company: Company,
        peers: Annotated[str | None, Field(description="Comma-separated peers; empty = industry peers from the data")] = None,
        years: Annotated[int, Field(ge=2, le=10, description="How many fiscal years")] = 5,
    ) -> str:
        """Compare a company with its peers on growth, margins, returns and balance sheet strength."""
        pick = (f"Peers given by the user: {peers}. Resolve each with resolve_identifiers." if peers else
                "Find peers: get_industry_classification(company=...) for its OICS node, then "
                "get_industry_classification(code=<node>) or screen_companies with the same industry; take 4-6 companies of similar size.")
        return _lines(
            f"Peer comparison for {company} over the last {years} fiscal years.",
            "1. search_companies / resolve_identifiers to fix the company's slug.",
            f"2. {pick}",
            f"3. compare_companies(companies=[...], line_items=['revenue','operating_income','net_income','total_assets','total_equity','operating_cash_flow'], years=<last {years}>).",
            "4. screen_companies with columns such as operating_margin, net_margin, roe, equity_ratio for the same companies (list_screener_metrics lists codes).",
            "5. get_market_data for valuation multiples where prices exist.",
            "Answer with one table (companies x metrics, latest year) and one paragraph per notable difference, naming its cause where a filing explains it (search_filings).",
            RULES)

    @mcp.prompt(tags={"recipe"})
    def red_flag_check(company: Company) -> str:
        """Look for accounting and governance warning signs, each backed by a filing."""
        return _lines(
            f"Red-flag check for {company}.",
            "1. get_red_flags(company) for the stored signals with their evidence.",
            "2. get_company_scores(company): Beneish M-score (earnings manipulation), Altman Z (distress), Piotroski F (quality); read each signal's inputs.",
            "3. analyse_cash_flows(company): cash conversion below 1 for several years, accruals ratio, capex far below depreciation.",
            "4. get_financials(company, statement='BS'): receivables or inventory growing much faster than revenue, rising goodwill, falling equity.",
            "5. search_filings(query='going concern' | 'material weakness' | 'restatement' | 'auditor', company=company) and get_company_people for auditor or board changes.",
            "6. get_short_positions(company) where available.",
            "Answer as a list: flag, severity (low/medium/high), evidence with citation, innocent explanation if the filing gives one.",
            RULES)

    @mcp.prompt(tags={"recipe"})
    def dcf_valuation(
        company: Company,
        wacc: Annotated[float | None, Field(ge=0.01, le=0.3, description="WACC override as a decimal")] = None,
        terminal_growth: Annotated[float | None, Field(ge=-0.02, le=0.06, description="Terminal growth override as a decimal")] = None,
    ) -> str:
        """A discounted cash flow valuation with stated assumptions, scenarios, sensitivity and the reverse DCF."""
        overrides = ", ".join(f"{k}={v}" for k, v in (("wacc", wacc), ("terminal_growth", terminal_growth)) if v is not None)
        return _lines(
            f"DCF valuation of {company}" + (f" with {overrides}." if overrides else " with the default assumptions."),
            "1. get_financials(company, statement='CF') and analyse_cash_flows(company) to see the history the forecast starts from.",
            f"2. value_company_dcf(company{', ' + overrides if overrides else ''}): base, bear and bull scenarios and the WACC x growth grid.",
            "3. reverse_dcf(company): which growth and margin the current price implies; compare with the history from step 1.",
            "4. get_fair_value_history(company) to show how the estimate moved with each annual report (point in time).",
            "Explain each assumption (source and date as returned), the share of terminal value in the enterprise value, "
            "and which input moves the result most. Give a range, not a single target.",
            RULES)

    @mcp.prompt(tags={"recipe"})
    def balance_sheet_analysis(
        company: Company,
        years: Annotated[int, Field(ge=2, le=10, description="How many fiscal years")] = 5,
        as_of: Annotated[str | None, Field(description="Optional ISO date: the balance sheets as known then")] = None,
    ) -> str:
        """Liquidity, leverage, working capital and equity quality over several years."""
        pit = f", as_of='{as_of}'" if as_of else ""
        return _lines(
            f"Balance sheet analysis of {company} over {years} fiscal years" + (f", as known on {as_of}." if as_of else "."),
            f"1. get_financials(company, statement='BS'{pit}) with fields=['company','currency','rows[].code','rows[].values'].",
            f"2. get_financials(company, statement='IS'{pit}) and statement='CF' for revenue, EBIT, interest, operating cash flow.",
            "3. Compute and show: current ratio, quick ratio, equity ratio, net debt / EBITDA, interest cover, days sales outstanding, "
            "days inventory, days payables, goodwill / equity. Show the formula once and the inputs per year.",
            "4. get_xbrl_facts for items outside the standard template (leases, pensions, contingencies) where relevant.",
            "5. search_filings for the notes behind large changes (debt refinancing, impairments, acquisitions).",
            "Answer with a year-by-year table, then the three most important trends with their citations.",
            RULES)

    @mcp.prompt(tags={"recipe"})
    def due_diligence_checklist(company: Company) -> str:
        """A structured first look at a company: business, numbers, governance, risks and open questions."""
        return _lines(
            f"Due diligence checklist for {company}. Work through every section; mark each item done, open or not available.",
            "A. Identity: resolve_identifiers, get_industry_classification, list_filings (latest annual and interim report, reporting calendar via get_reporting_calendar).",
            "B. Numbers: get_financials (5 years), get_company_scores, analyse_cash_flows, get_reported_kpis.",
            "C. Valuation: get_market_data, reverse_dcf, value_company_dcf (state the assumptions).",
            "D. Ownership and governance: get_ownership (holders, insiders), get_company_people, get_red_flags.",
            "E. Regulation and sustainability: get_company_regulation, get_esg.",
            "F. Outlook and market view: get_company_guidance, get_company_consensus, get_short_positions.",
            "G. Risks: search_filings(query='risk factors' | 'litigation' | 'going concern', company=company); read_filing around the hits.",
            "End with open questions a human should check in the original documents.",
            RULES)
