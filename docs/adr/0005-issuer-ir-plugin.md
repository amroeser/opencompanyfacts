# ADR-0005: Issuer investor-relations plugin with robots.txt and curated URLs

- Status: accepted
- Date: 2026-11-07

## Context
German issuers publish annual, sustainability and remuneration reports on their own websites (§ 162 AktG requires remuneration reports there for ten years).

## Decision
A curated list of official document URLs per company (`app/ir_sources*.json`), fetched with an honest User-Agent, robots.txt checked per host for our User-Agent (HTTP 401/403 on robots.txt is treated as "disallow all", conservative), at least 5 s between requests per host, size caps, zip-bomb guards, idempotent by sha256. Documents are used for research under text-and-data-mining exceptions (DE § 60d UrhG); full texts of these documents are not redistributed in exports. Original files are never rendered on our origin.

## Consequences
Reliable, legally defensible coverage that needs curation; sites with bot protection or JavaScript-only pages remain gaps.
