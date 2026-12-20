---
name: ocf-insider-and-holder-changes
description: Track insider transactions, institutional holders, fund positions and disclosed short positions of a company with Open Company Facts (SEC Forms 3/4/5, EU managers' transactions, 13F, N-PORT, regulators' short-position data) via MCP or REST, each row with its filing. Use for questions about who bought or sold, ownership changes or short interest.
---

# Insider and holder changes with Open Company Facts

## Steps

1. **Fix the company.** `resolve_identifiers([...])` → slug. US issuers have the most ownership data (SEC).
2. **Insiders.** `get_ownership(company, kind="insiders")`: SEC Forms 3/4/5 and, for European issuers, managers'
   transactions (MAR Art. 19) from the issuer's notices or the AFM register; each row has person, relationship, dates,
   transaction code, shares, price and `filing_url`. Page with `cursor`. REST: `/v1/companies/<slug>/insiders`.
   Group by person and month; separate open-market buys and sells (transaction codes P / S) from grants and exercises
   (A, M, F): only P and S say something about conviction.
3. **Institutional holders.** `get_ownership(company, kind="holders")`: the largest 13F managers with value and change
   against the previous quarter. 13F data are quarterly and arrive up to 45 days after quarter end: state the report date.
4. **Funds.** `get_ownership(company, kind="funds")`: mutual funds and ETFs holding the share (N-PORT).
5. **Short interest.** `get_short_positions(company)`: net short positions disclosed to European regulators (above the
   publication threshold), with holder and date.
6. **Context.** `get_company_people(company)` for the roles of the insiders, `list_filings(company)` for results around the
   trades, `get_market_data(company)` for the price path if the instance has prices.

## Output

A dated timeline (trade or report date, who, what, how much, source link), then a short reading: clusters of buys or
sells, changes among the top holders, short positions above 0.5 %.

## Rules

- Use `fields` to keep long lists small, e.g. `fields=["data.rows[].person_name","data.rows[].transaction_date","data.rows[].transaction_code","data.rows[].shares","data.rows[].price","data.rows[].filing_url"]`.
- Name the data's lag (13F quarterly, N-PORT monthly with delay, Form 4 within two business days).
- People's names come from public filings; do not combine them with other personal data.
- Not investment advice.
