# ADR-0003: European ESEF filings via filings.xbrl.org

- Status: accepted
- Date: 2026-11-07

## Context
EU issuers file annual reports in ESEF (iXBRL) with national officially appointed mechanisms (OAMs). There is no single EU API until ESAP opens (10 July 2027).

## Decision
Use the filings.xbrl.org JSON:API and its packages and xBRL-JSON for all EU ESEF filings (27,626 filings at ingest time). Its terms state "there are no restrictions on the ways that the data can be used" (checked 2026-11-07). Metadata for all filings is loaded; text and facts follow through a priority queue. Statements are parsed from the issuer's own linkbases.

## Consequences
Broad EU coverage with one polite source; Germany is missing there (0 filings), which ADR-0004/0005 address. ESAP becomes an additional source plugin when it opens.

## Alternatives considered
Scraping national OAMs one by one (different terms and formats per country), commercial data providers (licences forbid redistribution).
