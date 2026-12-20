# Changelog

All notable changes to Open Company Facts are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/). Before 1.0, a minor version can change the API or the database schema; migrations handle the schema.

## [Unreleased]

### Fixed

- Digest: Slack, Discord and Telegram targets are confirmed with a 6-digit code posted to the chat (`POST /v1/digests/{id}/verify`, at most 3 digests and one confirmation per target and day, tests only when confirmed); multi-message digests resume with the missing messages only (outbox, migration 0105); unexpected errors count as failures and pause; no built-in signing secret (off without `DIGEST_SECRET`/`API_KEY_PEPPER`, rotation with `DIGEST_SECRET_PREVIOUS`); confirmation sent once, absolute form targets, saved searches as internal calls, Telegram HTML cut with closed tags.
- Webhooks, digest webhooks and AI base URLs never reach private, loopback, link-local or metadata addresses, on every instance; the address is checked again when sending and only the checked address is dialled (`app/net_guard.py`; `WEBHOOKS_ALLOW_PRIVATE_TARGETS=1` for a local receiver outside production).
- A non-Latin path parameter no longer answers 500 (successor Link header percent-encoded); error answers are never public in caches.
- Prediction markets take their status from the source (closed, resolved with the result, archived), markets that dropped out of the listings are read again, unread ones become stale (migration 0106).
- Sanctions: a list's first import is `initial_import`, hidden from `/v1/sanctions/changes` by default (migration 0107); one-word names need a matching country; UK counts as GB; removed entries are no hits.
- News dated more than two days ahead get their fetch time (source date kept, migration 0108); lists hide items dated more than an hour ahead unless `include_future=1`. Macro freshness ignores projections.
- Market sentiment: each member's own price provider, one breadth method over the whole history, headlines after the close on the next trading day, CFTC dates on the real publication day. Crypto fair values add up every asset. Recalls ("ruft … zurück") classified. Beta pairs only same-day returns. `/v1/prices/status` cached per price-job run.
- Company slugs in ASCII (`deutsche-boerse`), old slugs kept as 301 aliases (migration 0109, daily job `slug_aliases` 04:35).

### Changed

- Every outgoing request is checked against robots.txt before it is sent (`app/robots_gate.py`); documented exceptions are in `app/robots_exceptions.json`. Wikipedia, Wikidata and Commons are read through the pages their robots.txt permits, no longer through the APIs and the query service (`app/wikimedia.py`, ADR-0014). Websites and industries from Wikidata carry the date of the reading (migration 0065).
- New SEC filings come from the XBRL feed, the daily index and data.sec.gov instead of the Atom feed under `/cgi-bin`, which the SEC's robots.txt closes (ADR-0015). All SEC requests share one pace. `GET /v1/data-status/sources` and Data > Data status list closed sources and the measured delay (`app/blocked_sources.py`, migration 0066, daily job).

### Added

- Sanctions and export-control screening (`app/sanctions`, migration 0098, daily job `sanctions` 07:10): OFAC SDN and consolidated, the US Consolidated Screening List, the EU Financial Sanctions File and the UK Sanctions List read from their publishers with history; exact identifiers (LEI, ISIN, IMO, register numbers) against companies, GLEIF subsidiaries, holders and supply-chain partners are hits (red flags `sanctions_listed`, `sanctions_subsidiary`, `sanctions_partner`, webhook `sanctions.match`), similar names unchecked hints. Cautious defaults: the UN list only when `SANCTIONS_LISTS` names `un_sc`, no name hints about people unless `SANCTIONS_PERSON_HINTS=1`. `GET /v1/companies/{key}/sanctions-screening`, `/v1/sanctions/changes`, `/v1/sanctions/lists`; automatic screening, not legal advice; never exported.
- Fundamentals digest without AI (`app/digest`, migration 0100, job `digest` every 15 minutes): new reports, restatements, insider deals, holding changes, guidance and consensus changes, applicable regulation, important stories and price moves without news for a watchlist, indices or saved searches, by e-mail (double opt-in), Slack, Discord or Telegram, each event once per subscription; `/v1/digests` and *Settings › Digest*. Needs `DIGEST_SECRET` and, for e-mail, `DIGEST_SMTP_*`.
- Market sentiment and crypto (migrations 0101-0103): the OCF market sentiment index 0-100 for US, DE and EU from breadth, highs and lows, momentum, volatility, stocks against bonds, news and CFTC positioning (`/v1/market/sentiment`, after the daily prices), CFTC Commitments of Traders (`/v1/market/cot`, Fridays), prediction markets of Polymarket and Kalshi by theme and company (`/v1/prediction-markets`, twice a day), daily closes of the largest crypto assets from CoinPaprika and companies' crypto holdings with mNAV (`/v1/crypto/*`, `/crypto`, daily 00:25; calendar XCRY, never a share-price day). CoinGecko stays off: its robots.txt disallows `/api/v3` and no exception is recorded.
- Method notes and correction log (`/methods`, `/known-limitations`, `/corrections`; `GET /v1/methods`, `/v1/known-limitations`, `/v1/corrections`; migration 0095, job `corrections` daily 10:40, index migration 0104), deprecation headers (RFC 9745, RFC 8594, `GET /v1/deprecations`) and a citation gate for the AI answers.
- MCP 1.2: field projection, one error catalog (`docs/mcp-errors.md`), as_of on point-in-time tools, research prompts, a daily tool canary (`mcp_canary` 10:25, migration 0096), `/llms.txt`, `/llms-full.txt`, `/.well-known/mcp`, Markdown company pages, the `ocf` command-line client and skill recipes.
- Gold sets for the extractors with a frozen baseline (`make gold`), a source inventory with the licence of every host read (`app/source_terms.json`, `docs/sources.md`) and counts in the docs generated from the code (`make docs-gen`).
- Track record (`/accuracy`, "Treffsicherheit"): the consensus that companies publish, dated before the report, against the figure that report first published (surprise, absolute error, beat / miss / in line), company guidance against the reported figures (void when published after them), and own signals with rules fixed when recorded (point-in-time fair value at least 25 % above or below the price, Piotroski F 8-9 or 0-2, decision-support total strong or weak) resolved after 6 and 12 months as yes / no / void against the benchmark index; live and reconstructed (backtest) records kept apart; shares with a 95 % Wilson interval only from 30 cases on. `GET /v1/accuracy`, `GET /v1/accuracy/breakdown`, `GET /v1/companies/{key}/accuracy`, a consensus-surprises tile on the company overview (`app/accuracy`, migration 0097, worker job `accuracy` daily 09:40, docs/methods/accuracy.md).
- Release gate against score and ranking drift: `python -m app.release_gate freeze | audit | weekly` (`make gate-freeze`, `make gate-audit`) snapshots score distributions and rankings per sector cohort and reports rank jumps, saturated and constant signals, leaders on few inputs and distribution drift as Markdown; weekly worker job `release_gate` (docs/methods/release-gate.md).
- Public contracts per company: awarded US federal contracts from USAspending (from USD 1 million, with recipient UEI and the parent company the recipient profile names) and EU contract award notices from TED (eForms, since October 2023), linked to companies only by an unambiguous key (LEI, the single parent the source names, a unique normalised name in the same country, the ultimate parent in GLEIF). Names that fit several companies are not linked and wait in a review list. Value per year with an indicative share of revenue, per buyer and per category, the latest awards with their source page. `GET /v1/companies/{key}/procurement`, `GET /v1/procurement/top`, `GET /v1/procurement/review`, company tab *Public contracts* under Ownership & governance (`app/procurement`, migration 0099, weekly worker job `procurement` with backfill towards `PROCUREMENT_SINCE`; SAM.gov optional with `SAM_GOV_API_KEY`).
- Market view from open sources (Research › Market view): the analyst consensus that companies compile and publish on their own IR websites (11 DAX and MDAX companies at the start; PDF, XLSX and HTML layouts recognised automatically, each value with its source file and as-of date, labelled "compiled by the company, not independent", never exported), net short positions of 0.5 % or more from the AMF (open data) and the FCA archive (until the UK moved to aggregate reporting on 13 July 2026) with current holders, a daily series and a most-shorted screen, and a summary of the 13F holders. `GET /v1/companies/{key}/consensus`, `GET /v1/companies/{key}/short-positions`, `GET /v1/shorts/screen`, MCP tools `get_company_consensus` and `get_short_positions` (`app/consensus`, `app/shorts`, migration 0042, worker jobs `consensus` on Sundays and `shorts` daily). German short positions are published only in the Bundesanzeiger and are not read.
- Bank capital and credit quality from supervisory data: CET1, Tier 1 and total capital ratios, leverage ratio, non-performing loans ratio, risk-weighted and total assets from the EBA EU-wide transparency exercise (consolidated groups, linked by LEI) and FDIC call reports (US insured banks, linked by holding-company name). `GET /v1/companies/{key}/prudential`, `GET /v1/banks`, `GET /v1/banks/compare`, MCP tool `compare_bank_capital`, a card on bank overviews and the comparison page `/banks` (`app/banks`, migration 0046, worker job `banks`).
- Customers and suppliers as disclosed: rules read major-customer and supplier disclosures (ASC 280, IFRS 8.34, German reports) from annual-report text into counterparty, relation, share and year, each with its sentence, filing and page, in both directions (whom a company names, and who names it). `GET /v1/companies/{key}/supply-chain`, MCP tool `get_company_supply_chain`, a section on Ownership & governance (`app/supply_chain`, worker job `supply_chain`).
- Company outlook (guidance) from primary documents: forecast reports of annual reports (English and German) and the outlook in SEC earnings releases (8-K, Exhibit 99.1), read by rules into metric, range, point or direction, target year, scope and basis, each with its quoted sentence and a link to it. A check against later reported figures states met, beat or missed and its rule. `GET /v1/companies/{key}/guidance`, `GET /v1/guidance/screen`, MCP tool `get_company_guidance`, section *Outlook* on the Analysis tab (`app/guidance`, migration 0041).
- Settings › Data sources & API keys (`/settings/data-sources`): one admin page for every data-source key, contact and opt-in switch, with status, connectivity tests and how-to links. Values are stored encrypted with `OPENCOMPANYFACTS_SECRET_KEY`, win over the environment variable, and are never returned, logged or exported. Registry: `app/source_keys.yaml`; code reads keys with `app.core.source_keys.get_key()`.
- Analyst estimates from a licensed provider the operator connects (LSEG Data, FactSet, Financial Modeling Prep, Finnhub): consensus EPS and revenue, recommendation counts and price targets on Research › Market view, `GET /v1/companies/{key}/estimates` and the MCP tool `get_company_estimates`. Cached in `estimates_cache`, never exported, always shown with the provider; kept out of AI prompts unless `ESTIMATES_ALLOW_AI=1`.

- New markets through official register APIs (`app/markets`, worker job `markets` daily 08:20): Japan from EDINET API v2 (annual securities reports, EDINET's own XBRL-to-CSV, J-GAAP, IFRS and the five-year summary), Korea from OpenDART (annual business reports, K-IFRS statements through the shared IFRS concept map) and the UK from Companies House (company numbers from GLEIF without a key; accounts filings and their inline XBRL with a key). Free keys `EDINET_API_KEY`, `OPENDART_API_KEY`, `COMPANIES_HOUSE_API_KEY` on Settings › Data sources & API keys; jobs skip without them. Values carry the register's publication date as `known_from`, run through the same plausibility checks as ESEF values, and the company profile shows the register identifiers (`registry_ids`).

- Filing sections: `GET /v1/filings/{id}/sections` and `/sections/{key}` with a table of contents for 10-K and 20-F items, ESEF heading paths and German/English report headings, standard keys (risk factors, MD&A, outlook, remuneration, auditor's report, segments, related parties), a sections panel in the filing viewer and the MCP tools `list_filing_sections` and `get_filing_section`.
- Management & board: `GET /v1/companies/{key}/people` from SEC Forms 3/4/5, annual-report text and Wikidata, each person with their sources, on the Ownership & governance tab and as the MCP tool `get_company_people`. Not exported; erasure list `people_erasures`.
- Red flags: `GET /v1/companies/{key}/red-flags` and `GET /v1/red-flags/screen` (Beneish, Altman distress, 8-K Items 4.01/4.02, auditor change, going-concern wording, amended or late annual reports, restated values, consistency checks), each with rule and source; a card on the company overview, the screener preset `/screener/red-flags` and the MCP tools `get_red_flags` and `screen_red_flags`. Signals for further reading, not accusations.

## [0.1.0] - 2026-11-08

First public beta. The project is under active development; see the roadmap in the README.

Renamed from openfilings to Open Company Facts before the first public release (repository, packages, environment variables; the former variable names still work as a deprecated fallback).

### Data and ingest

- ESEF annual reports from filings.xbrl.org, with xBRL-JSON facts and a priority queue for extraction.
- SEC EDGAR:
  - submissions and XBRL company facts
  - 10-K and 20-F text
  - 13F holdings, Form 4 insider trades, N-PORT fund holdings
  - the latest-filings feed, polled every 5 minutes
- German and other EU annual, sustainability and remuneration reports from issuer websites, curated per document.
  - Statement pages are located automatically.
  - Tables are parsed by column.
  - A table is kept only when the balance sheet balances and passes plausibility checks.
- Identifiers from GLEIF (LEI, ISIN-to-LEI), OpenFIGI and Wikidata.
- Merging of companies that file both with the SEC and in ESEF.
- Index membership for 16 indices, including DAX, MDAX, SDAX, TecDAX, EURO STOXX 50 and S&P 500.
- Macro series from the ECB, Eurostat, IMF, OECD and World Bank. The IDW base rate from the Bundesbank yield curve.
- Opt-in share prices (yfinance or Twelve Data) with currency conversion at ECB rates. Prices are never exported.

### Financials

- One standardised line-item schema with versioned concept mappings for IFRS and US GAAP.
- Point-in-time values: restatements keep their history (`known_from`, `known_to`).
- Quality checks on every value: balance check, year-on-year jumps, margin ranges.
- Ratios, reported KPIs from report tables, segments, dividends and ESG figures from ESRS tags.
- "Explain this number": formula, inputs and source filing for every ratio, score and key figure.

### Analysis

- Piotroski F-score, Altman Z′, Beneish M-score and a quality score.
- DCF with scenarios, reverse DCF and fair value over time.
- A valuation workbench following IDW S 1 and the DVFA guidelines:
  - Ertragswert with Tax-CAPM
  - flow to equity
  - economic profit
  - trading multiples
  - sum of the parts
  - cost-of-capital benchmarks
- Decision support:
  - a risk-profile questionnaire, kept in the browser only
  - EGARCH value at risk with backtests
  - hedging analysis
  - weighted category scores
- Screener, peer comparison, portfolio, watchlist, reporting calendar and sector monitor.
- Optional AI research reports:
  - each section is drafted with citations
  - every number is checked against the database
  - the draft is reviewed against the DVFA research principles
  - a person confirms the recommendation before export

### Interfaces

- Web app (TanStack Start, React 19):
  - company pages in six sections
  - search, filings, indices, macro, screener and settings
  - light and dark mode, phone layouts
  - axe accessibility checks
- Filing viewer showing the original next to the converted text. Originals render on a separate sandbox origin without scripts.
- REST API with 154 operations:
  - API keys, rate limits with `RateLimit-*` headers, problem+json errors, ETags
  - batch identifier resolution and batch search
  - Atom feeds
- Webhooks (`filing.processed`, HMAC-SHA256 signatures, retries, delivery log, replay).
- MCP server with 32 tools. Every result carries citations.
- Generated Python and TypeScript clients, and three teaching notebooks.
- Nightly Parquet and DuckDB exports with per-source licences and a SHA-256 manifest.

### Operations

- `docker compose` stack: database, migrations, API, sandbox, worker, web.
- Worker with a fixed schedule and an advisory lock per job.
- Disk guard for ingest jobs.
- Log retention: 90 days for the MCP audit and webhook attempts, 365 days for the admin audit, 400 days for API usage.
- Erasure of an API key holder's data (`DELETE /v1/admin/keys/{id}?purge=true`).
- Operator guide (`docs/self-hosting.md`), architecture decisions (`docs/adr/`) and method notes (`docs/methods/`).

### Security

- All Python and npm dependencies pinned. `pip-audit` and `npm audit` report no known vulnerabilities at release.
- Exports leave out personal data, credentials, request logs, prices and the text of documents from issuer websites.

[0.1.0]: https://github.com/amroeser/opencompanyfacts/commits/main
