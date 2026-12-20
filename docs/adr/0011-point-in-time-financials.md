# ADR-0011: Point-in-time standardised financials with provenance and QC

- Status: accepted
- Date: 2026-11-07

## Context
Research (backtests, event studies) needs values as they were known at a date, not silently restated numbers.

## Decision
`financial_values` stores every standardised value with `known_from`/`known_to`, the source filing, the XBRL fact or PDF page, the method (`xbrl`, `pdf_table`, `derived`), the mapping version and QC flags (balance check, year-over-year jumps, sign checks). Restatements in later filings create new rows; the API offers `as_of` and revisions. Raw XBRL facts are kept as filed. Flagged values are shown with a warning, never corrected silently.

## Consequences
Reproducible numbers and transparent errors (e.g. the Siemens FY2018/19 case found in the original product); more storage and more complex queries.
