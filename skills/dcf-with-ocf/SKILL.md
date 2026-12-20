---
name: ocf-dcf-valuation
description: Build a discounted cash flow valuation from Open Company Facts data (history, FCFF DCF with scenarios and sensitivity, reverse DCF, point-in-time fair value history) via MCP or the ocf CLI, stating every assumption with its source. Use when asked what a company is worth, for a DCF, or what the share price implies.
---

# DCF with Open Company Facts

MCP prompt with the same recipe: `dcf_valuation(company, wacc?, terminal_growth?)`.

## Steps

1. **History first.** `get_financials(company, statement="CF")` and `analyse_cash_flows(company)`:
   revenue growth, EBIT margin, capex and working capital over 5-10 years. CLI: `ocf financials <slug> --statement CF`.
2. **Model.** `value_company_dcf(company)` (FCFF, bear/base/bull, WACC × terminal-growth grid). Defaults come from the
   company's own history and public reference data (ECB / US Treasury rates, Damodaran ERP and betas); every assumption
   has `basis`, `as_of` and a URL. Override with `wacc`, `terminal_growth`, `growth_start`, `margin_target`, `years`.
3. **What the price implies.** `reverse_dcf(company)` (needs a price provider on the instance, or pass `price`):
   implied growth and margin next to the history from step 1.
4. **How the estimate moved.** `get_fair_value_history(company)`: the value at each past annual report date using only
   data published by then (point in time), next to the share price.
5. **Report the versions.** These tools return `data_as_of` and `formula_version`; give both so the result can be reproduced.

## Output

- Assumptions table (value, basis, source, date).
- Value per share as a range (bear / base / bull) and the share of terminal value in enterprise value.
- The sensitivity grid, and which input moves the result most.
- The reverse DCF in one sentence: "the price implies X % growth at Y % margin, against Z % in the last five years".

## Rules

- Book-value weights (no market prices) unless the instance has a price provider; say which.
- Never present a single target price as a fact. Teaching model, not investment advice.
