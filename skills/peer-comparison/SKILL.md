---
name: ocf-peer-comparison
description: Compare a listed company with its industry peers on growth, margins, returns and balance sheet strength using Open Company Facts (MCP server or the ocf CLI), with a citation for every figure. Use when asked how a company stacks up against competitors, sector peers or a named peer group.
---

# Peer comparison with Open Company Facts

Works with the Open Company Facts MCP server (tools named below) or the `ocf` command-line client. The MCP prompt
`peer_comparison` gives the same recipe inside an MCP client.

## Steps

1. **Fix the company.** `search_companies(query)` or `resolve_identifiers([...])`; keep the `slug`.
   CLI: `ocf search "<name>"`.
2. **Pick the peers.**
   - The user named them: resolve each one the same way.
   - Otherwise: `get_industry_classification(company=<slug>)` gives the OICS node; list it with
     `get_industry_classification(code=<node>)`, or call `screen_companies(industry=..., columns=["revenue"])`.
     Take 4 to 6 companies of similar size. CLI: `ocf peers <slug>` (industry peers with key metrics).
3. **Get comparable figures.** `compare_companies(companies=[...], line_items=["revenue","operating_income","net_income","total_assets","total_equity","operating_cash_flow"], years=[...])`.
   Keep the payload small with `fields=["companies[].company","companies[].values"]`.
   CLI: `ocf financials <slug> --statement IS --csv` per company.
4. **Ratios.** `screen_companies(filters=[], columns=["operating_margin","net_margin","roe","equity_ratio"], ...)` or per company
   `ocf ratios <slug> --csv`. Ratios are decimals (0.2 = 20 %).
5. **Valuation (optional).** `get_market_data(company)` for multiples where the instance has prices.
6. **Explain differences.** For each notable gap, `search_filings(query="<topic>", company=<slug>)` and quote the passage.

## Output

- One table: companies × metrics for the latest common fiscal year (state the year and currency of each company).
- Three to five short findings, each with the citation the tool returned (filing title, page or viewer link).

## Rules

- Currencies are not converted: compare ratios, not amounts, across currencies.
- Fiscal years can end on different dates; say so when they differ.
- Say which peers have no data instead of dropping them silently (error code `no_data` or empty rows).
- Teaching material, not investment advice.
