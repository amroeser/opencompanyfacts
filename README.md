<div align="center">

<img src="design/brand/mark.svg" width="88" alt="">

# Open Company Facts

**Company filings from public registers, searchable to the passage. Every number links back to the page it came from.**

![Version](https://img.shields.io/badge/version-0.1.0%20beta-6b2d84)
[![CI](https://github.com/amroeser/opencompanyfacts/actions/workflows/ci.yml/badge.svg)](https://github.com/amroeser/opencompanyfacts/actions/workflows/ci.yml)
[![Security](https://github.com/amroeser/opencompanyfacts/actions/workflows/security.yml/badge.svg)](https://github.com/amroeser/opencompanyfacts/actions/workflows/security.yml)
[![Licence](https://img.shields.io/badge/licence-AGPL--3.0-2b8a57)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.13-3776ab)
![Node](https://img.shields.io/badge/Node-24-5fa04e)
![Self-hosted](https://img.shields.io/badge/runs-self--hosted-5a606b)

[**Quick start**](#quick-start) &nbsp;·&nbsp; [Documentation](#documentation) &nbsp;·&nbsp; [Architecture](docs/ARCHITECTURE.md) &nbsp;·&nbsp; [Operator guide](docs/self-hosting.md) &nbsp;·&nbsp; [Security](SECURITY.md) &nbsp;·&nbsp; [Changelog](CHANGELOG.md)

<br>

<a href="docs/media/demo-tour.mp4"><img src="docs/media/demo-tour.gif" width="960" alt="A 40-second tour: search SAP, explain its operating margin down to the XBRL facts, open the filing side by side with its text, search all reports for a highlighted passage, recalculate a DCF live, and get a cited answer from the MCP server"></a>

<sub>▶ <a href="docs/media/demo-tour.mp4"><b>Watch in full quality (MP4)</b></a> &nbsp;·&nbsp; recorded on a local instance with real data</sub>

</div>

<br>

Open Company Facts is an open-source platform for teaching and research in accounting and finance. It collects annual reports and other regulatory filings from public sources:

- European ESEF reports
- SEC EDGAR filings
- German annual reports from the issuers' own websites

It turns them into searchable text and standardised financial statements. They are available through a web app, a REST API, an MCP server for AI clients, and open bulk exports.

You run it yourself. There is no account, no paywall and no monthly cap.

> [!NOTE]
> **First public beta (0.1.0).** Open Company Facts is under active development. Coverage grows with every release: more companies, more countries and longer history. Once the European single access point (ESAP) opens its interface, Open Company Facts will read EU filings from it directly. See the [roadmap](#roadmap).

## Highlights

<table>
<tr>
<td width="33%" valign="top">

### Every number has a source

Click any ratio, score or key figure. You see the formula, every input with its value, and the filing it came from: XBRL concept or PDF page, linked to the viewer.

</td>
<td width="33%" valign="top">

### Europe from the source

ESEF reports come from filings.xbrl.org. German annual reports are read directly from the issuers' PDFs, and their statement tables are kept only when the balance sheet balances.

</td>
<td width="33%" valign="top">

### Search down to the passage

Hybrid search combines exact words with meaning, so "climate targets" also finds "emission reduction goals". Each hit cites its filing, page and character offset.

</td>
</tr>
<tr>
<td valign="top">

### Standardised and point in time

Statements map to one line-item schema with versioned concept mappings. Restated values keep their history, so a backtest sees only what was published at the time.

</td>
<td valign="top">

### Analysis you can check

Piotroski, Altman and Beneish scores and a quality score. DCF, reverse DCF and a valuation workbench that follows IDW S 1 and the DVFA guidelines. Every assumption is shown and can be changed.

</td>
<td valign="top">

### MCP server for AI clients

<!-- fact:mcp_tools -->45<!-- /fact --> tools cover companies, filings, financials, XBRL facts, tables, valuation, outlook, governance, market view and bank capital. Every result carries citations, so an assistant can point to the filing behind each answer.

</td>
</tr>
<tr>
<td valign="top">

### A real API

<!-- fact:rest_operations -->268<!-- /fact --> REST operations with an OpenAPI spec. It has API keys, rate limits, webhooks, batch lookups, and generated Python and TypeScript clients.

</td>
<td valign="top">

### Open data, honest licences

Nightly Parquet and DuckDB exports record the licence of every source. Data whose terms forbid redistribution, such as share prices, never leaves the instance.

</td>
<td valign="top">

### AI is optional

Research reports can be drafted with your own provider or a local model. Figures never depend on AI. Nothing is sent anywhere until you configure a provider.

</td>
</tr>
</table>

<br>

## See it in action

<table>
<tr>
<td width="58%"><img src="docs/media/search.png" alt="Passage search for climate targets across annual reports"></td>
<td valign="middle">

### Search what companies wrote

Search across every converted report. Each result shows the passage, the company, the report and the page. Filters narrow the results by country, document type and date. Searches can be saved for coursework.

</td>
</tr>
<tr>
<td valign="middle">

### Explain this number

This example is SAP's return on equity for FY2025. It shows the formula and the three inputs. For each input you see the annual report, its publication date and the XBRL concept it was read from.

</td>
<td width="58%"><img src="docs/media/financials-explain.png" alt="Ratio table with the explanation of return on equity open"></td>
</tr>
<tr>
<td width="58%"><img src="docs/media/valuation.png" alt="Valuation workbench: the closed three-statement forecast model with its balance check"></td>
<td valign="middle">

### Valuation by the book

One workbench covers these methods:

- DCF and flow to equity
- IDW S 1 Ertragswert
- economic profit
- multiples
- sum of the parts

Defaults come from the company's own history and published reference rates. Each default states its source.

</td>
</tr>
<tr>
<td valign="middle">

### Original next to text

The viewer shows the original filing and its converted text side by side. Originals render on a separate origin, in a sandbox without scripts. A filing can never run code in the app.

</td>
<td width="58%"><img src="docs/media/viewer-split.png" alt="Filing viewer with the original 20-F on the left and the converted text on the right"></td>
</tr>
<tr>
<td width="58%"><img src="docs/media/index-dax.png" alt="DAX index page with member medians and the member table"></td>
<td valign="middle">

### Indices and peers

Each index page lists its members with their latest standardised figures. It also shows the sector and country mix and the members' medians. All annual reports of an index for one year can be downloaded in one step.

</td>
</tr>
<tr>
<td valign="middle">

### Built to build on

The developer page has the MCP setup for any client, the tool list and the REST API. Scripts, notebooks and assistants get the same data as the web app.

</td>
<td width="58%"><img src="docs/media/developers.png" alt="API and MCP page with client configuration and tool list"></td>
</tr>
<tr>
<td width="58%"><img src="docs/media/settings-ai.png" alt="AI settings with the choice of provider"></td>
<td valign="middle">

### Your model, your choice

Connect a hosted provider, any OpenAI-compatible endpoint, or a local model through Ollama or LM Studio. Keys can stay in your browser. With a local model, nothing leaves your machine.

</td>
</tr>
</table>

<div align="center">

<img src="docs/media/overview-light.png" width="49%" alt="Company header and key figures in light mode">
<img src="docs/media/overview-dark.png" width="49%" alt="Company header and key figures in dark mode">

<sub>Light and dark, following your system setting.</sub>

<br><br>

<img src="docs/media/mobile-overview.png" width="24%" alt="Company overview on a phone">
&nbsp;
<img src="docs/media/mobile-financials.png" width="24%" alt="Financial statements on a phone">
&nbsp;
<img src="docs/media/mobile-search.png" width="24%" alt="Passage search on a phone">

<sub>Built for phones from 390 pixels wide and for keyboard use. Automated axe checks test against WCAG 2.2 AA.</sub>

</div>

<br>

## Quick start

<table>
<tr>
<td width="50%" valign="top">

**1. Configure**

```bash
git clone https://github.com/amroeser/opencompanyfacts.git
cd opencompanyfacts && cp .env.example .env
```

Set three values in `.env`:

- `SEC_USER_AGENT`: your project name and a contact address. The SEC asks every automated client for one.
- `ADMIN_TOKEN` and `API_KEY_PEPPER`: long random values.

Optional: `OPENCOMPANYFACTS_SECRET_KEY` (a long random value) lets you save data-source and AI keys in the web app. Ports already in use? Set `API_PORT`, `WEB_PORT`, `SANDBOX_PORT` and `DB_PORT` in `.env`.

**2. Start**

```bash
docker compose --profile app up -d --build
```

This starts Postgres and runs the migrations. Then the API, the sandbox, the worker and the web app start.

**3. Open**

- Web app: <http://localhost:3000>
- API docs: <http://localhost:8765/v1/docs>

The worker starts loading data on its schedule, which takes many hours for the full universe. To try it with a few companies first:

```bash
docker compose exec worker python -m app.ingest_esef 529900S21EQ1BO4ESM68 549300A0JPRWG1KI7U06   # ESEF by LEI (TotalEnergies, Nokia)
docker compose exec worker python -m app.worker once financials                                 # full statements
docker compose exec worker python -m app.ingest_edgar all --top 1 --enqueue 1 --text-limit 1    # the largest SEC filer
```

filings.xbrl.org has no German issuers; German annual reports come from the issuer-website pipeline (`python -m app.worker once ir`).

</td>
<td width="50%"><img src="docs/media/demo-viewer.gif" alt="Opening a filing and comparing the original with the converted text"></td>
</tr>
</table>

Running an instance for other people? Read the [operator guide](docs/self-hosting.md) first. It covers the required settings, what the instance stores and for how long, and the licences you take on.

<br>

## Data sources

| Source | What Open Company Facts takes | Licence | In open exports |
|---|---|---|---|
| [filings.xbrl.org](https://filings.xbrl.org) | ESEF annual reports, xBRL-JSON facts | free use ("no restrictions") | yes |
| [SEC EDGAR](https://www.sec.gov/edgar) | US filings, XBRL company facts, 13F, Form 4, N-PORT | US public domain | yes |
| Issuer websites (Germany and other EU issuers) | annual, sustainability and remuneration reports as PDF | copyright of the issuer; text and data mining for research | figures yes, text no |
| [GLEIF](https://www.gleif.org) | LEI records, ISIN-to-LEI mapping | CC0 1.0 | yes |
| [EDINET](https://disclosure2.edinet-fsa.go.jp) (Japan, FSA) | annual securities reports via EDINET API v2 (free key `EDINET_API_KEY`) | Public Data License 1.0, credit "Source: EDINET" | yes, with the credit |
| [OpenDART](https://opendart.fss.or.kr) (Korea, FSS) | annual business reports and K-IFRS statements (free key `OPENDART_API_KEY`) | OpenDART terms: free, daily quota per personal key | yes |
| [Companies House](https://find-and-update.company-information.service.gov.uk) (UK) | company numbers (via GLEIF, no key); accounts filings (free key `COMPANIES_HOUSE_API_KEY`) | Open Government Licence v3.0 | yes |
| [EBA EU-wide transparency exercise](https://www.eba.europa.eu/risk-and-data-analysis/risk-analysis/eu-wide-transparency-exercise) | capital, leverage, NPL ratio and size of about 120 EU banking groups, per quarter | reproduction authorised provided the source is acknowledged (EBA legal notice) | yes, with the credit |
| [USAspending](https://www.usaspending.gov) (US Treasury) | US federal contracts from USD 1 million with recipient, parent company, agency, NAICS/PSC (`app/procurement`) | US public domain | yes |
| [TED](https://ted.europa.eu) (Publications Office of the EU) | EU contract award notices (eForms, since October 2023): winners, buyer, value, CPV (`app/procurement`) | reuse authorised provided the source is acknowledged (Commission Decision 2011/833/EU) | yes, with the credit |
| [FDIC BankFind Suite](https://api.fdic.gov/banks) | call-report ratios of US insured banks with assets ≥ USD 10 bn | US public domain | yes |
| [Wikidata](https://www.wikidata.org) | industry, homepage, logos (Wikimedia Commons) | CC0 1.0; logos under their own free licences | yes |
| ECB, Eurostat, IMF, OECD, World Bank, Bundesbank | macro series, reference rates, the IDW base rate | open data, per series | yes |
| ECB Data Portal, [Bundesbank](https://www.bundesbank.de/en/statistics/time-series-databases), [US Treasury](https://home.treasury.gov/resource-center/data-chart-center/interest-rates) | daily euro FX reference rates; ECB, Bund and Treasury yield curves | ECB and Bundesbank: reuse with attribution; Treasury: US public domain | yes, with the credit |
| [ESMA FIRDS](https://registers.esma.europa.eu/publication/searchRegister?core=esma_registers_firds) | shares and outstanding bonds of each issuer and its subsidiaries (coupon, maturity, seniority, issued amount, venues) | reproduction authorised provided the source is acknowledged (ESMA legal notice) | yes, with the credit |
| Issuer websites (consensus pages) | analyst consensus that issuers compile and publish themselves; pages are found automatically from the issuer website and kept in the `consensus_sources` table ([seed list](app/consensus_sources.json)) | copyright of the issuer; shown for research, labelled "compiled by the company" | never |
| [AMF](https://www.data.gouv.fr/datasets/historique-des-positions-courtes-nettes-sur-actions-rendues-publiques-depuis-le-1er-novembre-2012) (France) | net short positions ≥ 0.5 %, daily | Licence Ouverte 2.0 (Etalab) | yes |
| [FCA](https://www.fca.org.uk/markets/short-selling) (UK) | net short positions ≥ 0.5 % until 9 July 2026 (end of individual disclosures) | Open Government Licence v3.0 | yes |
| OICS taxonomy | sector classification | CC BY 4.0 (credit in [NOTICE](NOTICE)) | yes |
| Share prices (yfinance or Twelve Data, opt-in) | daily closes for market multiples | provider terms | never |

Every request is checked against `robots.txt` (exceptions for documented APIs: `app/robots_exceptions.json`), and ingest throttles its requests. It never bypasses bot protection. Sites that block automated access stay gaps.

Japan, Korea and the UK registers are read through their official APIs only (`python -m app.markets status`). Without a key the job skips and Settings › Data sources & API keys shows the key as missing. UK issuers' ESEF reports already come through filings.xbrl.org; Companies House adds company numbers and accounts of UK companies that have no ESEF figures.

As of 2026-11-08, the maintainer's instance holds 884,495 filings from 13,444 companies in 77 countries (`GET /v1/stats`). A new instance starts empty, and the worker fills it.

<br>

## Documentation

<details>
<summary><b>REST API and authentication</b></summary>

<br>

The OpenAPI spec is at `/v1/openapi.json`, and interactive docs are at `/v1/docs`. Anyone can read without a key. An API key raises your rate limit and unlocks saved searches and usage figures.

| Header | |
|---|---|
| `X-API-Key: of_...` or `Authorization: Bearer of_...` | your key |
| `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset` | sent with every response |
| `Retry-After` | sent with `429 Too Many Requests` |
| `X-Request-ID` | echoed or generated; errors are `application/problem+json` and carry it |

There is no sign-up. The operator issues keys with `ADMIN_TOKEN`:

```bash
curl -X POST localhost:8765/v1/admin/keys -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "Content-Type: application/json" -d '{"name":"seminar","owner_email":"student@uni.example","tier":"research"}'
```

The response shows the key once. To manage keys:

- Rotate: `POST /v1/admin/keys/{id}/rotate`
- Revoke: `DELETE /v1/admin/keys/{id}`
- Erase the holder's data: `DELETE /v1/admin/keys/{id}?purge=true`

| Common endpoints | |
|---|---|
| `GET /v1/companies?q=&country=&index=` | company directory |
| `GET /v1/companies/{slug}/financials` | standardised statements, point in time |
| `GET /v1/companies/{slug}/facts` | raw XBRL facts |
| `GET /v1/companies/{slug}/ratios`, `/scores` | ratios and scores, with their sources |
| `GET /v1/search?q=` | passage search |
| `POST /v1/companies/resolve` | resolve 1 to 500 LEIs, ISINs, CIKs, tickers or names |
| `POST /v1/search/batch` | search up to 50 filings in one call |
| `GET /v1/feeds/filings.atom` | new filings as Atom |

**Digest:** `/v1/digests` subscribes to a summary of what is new for followed companies, indices and saved searches (new reports, restatements, insider deals, holding changes, guidance changes, applicable regulation, consensus revisions, important stories, price moves without news), daily, twice daily or weekly, by e-mail, Slack, Discord or Telegram, without AI. Each event is sent once per subscription; every message carries a signed unsubscribe link. The web page is *Settings › Digest* (`/settings/digest`); `GET /v1/digests/{id}/preview` shows the next digest without sending it.

**Webhooks:** `filing.processed`, `price_move.explained`, `price_move.silent_divergence`, `news.story.important`, `news.company.spike`, `data.health.alarm` and `sanctions.match` events (list and filter fields: `GET /v1/admin/webhooks/events`; filter per endpoint by company, country, index, filing type, importance, |z| or data kind) are signed with HMAC-SHA256 over `timestamp.body`, with a 300-second window. Each event has a stable id, so it reaches an endpoint once. Failed deliveries are retried with backoff. Every attempt is logged and can be replayed under `/v1/admin/webhooks`.

**Clients:** `sdk/python` and `sdk/typescript` are generated from the OpenAPI spec. The `notebooks/` folder has examples.

</details>

<details>
<summary><b>MCP server</b></summary>

<br>

The API serves the Model Context Protocol over HTTP at `/mcp`:

```json
{ "mcpServers": { "opencompanyfacts": { "url": "http://localhost:8765/mcp" } } }
```

For a local client without HTTP, use stdio:

```bash
.venv/bin/python -m app.mcp_server        # stdio
```

<!-- mcp:tools -->
| Tools (<!-- fact:mcp_tools -->45<!-- /fact -->) | |
|---|---|
| Companies and filings | `search_companies`, `resolve_identifiers`, `list_filings`, `read_filing`, `search_filings`, `list_filing_sections`, `get_filing_section`, `get_filing_tables`, `search_tables` |
| Financials | `get_financials`, `get_xbrl_facts`, `get_reported_kpis`, `compare_companies`, `get_company_scores`, `analyse_cash_flows`, `get_esg`, `compare_bank_capital` |
| Valuation | `value_company_dcf`, `reverse_dcf`, `get_fair_value_history`, `valuation_workbench`, `idw_base_rate`, `sector_monitor`, `decision_support`, `research_checklist`, `get_qualitative_analysis` |
| Outlook and market view | `get_company_guidance`, `get_company_consensus`, `get_company_estimates`, `get_market_data`, `get_short_positions` |
| Ownership and governance | `get_ownership`, `get_fund_look_through`, `get_company_people`, `get_company_supply_chain`, `get_red_flags`, `screen_red_flags`, `get_company_regulation`, `search_regulation` |
| Screening and context | `screen_companies`, `list_screener_metrics`, `get_industry_classification`, `get_reporting_calendar`, `list_macro_series`, `get_macro_series` |
<!-- /mcp:tools -->

Every result has `sources` and `citations`: the filing, the page or character offset, and a viewer link.

Every tool also takes an optional `fields` list (dotted paths such as `data.rows[].code`) that keeps only those parts of the result. Point-in-time tools add `as_of`, `data_as_of` and `formula_version`; `get_financials` and `compare_companies` take `as_of` (ISO date) for the figures as they were known then. Errors carry stable codes, listed in [docs/mcp-errors.md](docs/mcp-errors.md). Five prompts are research recipes: `peer_comparison`, `red_flag_check`, `dcf_valuation`, `balance_sheet_analysis` and `due_diligence_checklist`. A daily canary (`app/mcp_canary.py`, by hand `tools/mcp_canary.py`) calls every tool and reports in `/v1/health/data`.

For the command line, `pip install ./sdk/python` installs `ocf` (search, company, financials with `--as-of`, ratios, peers, news, prices, filings, export; text table, `--csv` or `--json`). The folder [skills/](skills/) holds five recipes for Claude and other agents that use the MCP server or the CLI: peer comparison, balance sheet quality, DCF, insider and holder changes, and teaching ratios.

Agents that know nothing about the instance start at `/llms.txt` (index), `/llms-full.txt` (every endpoint, tool and method note), the MCP server card at `/.well-known/mcp`, or the Markdown twin of a company page at `/v1/companies/{slug}.md`. The web app serves the same files on its own origin (`/llms.txt`, `/companies/{slug}.md`).

- Anonymous calls have a lower rate limit. Set `MCP_REQUIRE_KEY=1` to require keys.
- Calls are logged without secrets and kept for 90 days.

</details>

<details>
<summary><b>Scheduled jobs</b></summary>

<br>

The `worker` service runs each job as a subprocess under a Postgres advisory lock. A failing job never stops the worker, and two runs of a job never overlap. Every job can run again safely.

| When (UTC) | Job |
|---|---|
| every minute | webhook deliveries (signal events: price moves, stories, news spikes, data health every 5 minutes) |
| every 15 minutes | fundamentals digests that are due, confirmation mails (`app/digest`) |
| every 10 minutes | SEC XBRL feed (daily index once a day) |
| hourly at :05 | ESEF ingest, then statements, text, PDF tables, embeddings |
| hourly at :20 and :35 | EU extraction queue, identifier queue |
| daily 02:30 | issuer-website ingest, then the same follow-up jobs |
| daily 03:45 | German annual-report pipeline (statement pages, plausibility checks) |
| daily 04:00 | Parquet and DuckDB exports |
| daily 04:30 | log retention |
| daily 04:50 | point in time of SEC values: known_from = publication of the filing (`app/sec_known_from.py`, idempotent) |
| daily 05:10 | GLEIF identifiers, industry, Wikidata, OICS |
| daily 06:15 | SEC submissions, facts and text; merging SEC and ESEF duplicates |
| daily 06:20 | factor returns |
| daily 06:50 | bank capital (EBA, FDIC), disclosed customers and suppliers |
| daily 07:00 | reporting calendar, macro series, insider trades, 13F holdings |
| daily 08:20 | Japan, Korea and UK registers (skipped without keys) |
| daily 08:50 | filing sections, management and board, red flags |
| daily 09:10 | company outlook (guidance) |
| daily 10:30 | issuer securities from ESMA FIRDS (40 minutes, each company weekly) |
| daily 19:40 | net short positions (AMF, FCA archive) |
| daily 23:20 | FX reference rates and yield curves (ECB, Bundesbank, US Treasury) |
| Sundays 05:50 | company-compiled analyst consensus |
| daily 04:40 | consensus page discovery (12 issuers per run) |
| daily 01:20 | EU managers' transactions and voting-rights notifications (issuer websites, AFM) |
| daily 22:30 | prices, only when a provider is enabled |
| every 3 hours | regulation feeds |
| every 6 hours | company news and sentiment |

To run one job by hand: `python -m app.worker once <job>`. Ingest jobs stop when free disk space falls below `MIN_FREE_GB` (default 8).

</details>

<details>
<summary><b>Configuration</b></summary>

<br>

All settings are environment variables. The template is [`.env.example`](.env.example). Keys and contacts for external data sources can also be set in the web app under *Settings › Data sources & API keys* (`/settings/data-sources`, admin token required); a value saved there is stored encrypted and wins over the environment variable.

| Variable | Default | |
|---|---|---|
| `SEC_USER_AGENT` | none, required | project name and contact for SEC and document fetches |
| `ADMIN_TOKEN`, `API_KEY_PEPPER` | none, required | admin access; pepper for key hashes |
| `DATABASE_URL` | local Postgres on port 54329 | |
| `CORS_ORIGINS`, `WEB_BASE_URL`, `VITE_API_URL` | localhost | set these when the web app runs on another host |
| `SANDBOX_ORIGIN` | `http://localhost:8766` | must differ from the web app's origin |
| `RATE_LIMIT_*_PER_MIN` | 120 for anonymous calls | limits per tier |
| `MCP_REQUIRE_KEY` | `0` | require API keys for MCP |
| `MCP_CANARY_COMPANY`, `MCP_CANARY_PEER`, `MCP_CANARY_KEY` | ASML, Nokia, none | example companies (slugs) of the daily MCP tool canary; API key for canary runs over HTTP (`--url`) |
| `OPENCOMPANYFACTS_PUBLIC_API` | the address a request came in on | API address in the links of `/llms.txt`, `/llms-full.txt`, `/.well-known/mcp` and `/v1/companies/{slug}.md` |
| `PRICES_PROVIDER`, `TWELVEDATA_API_KEY` | off | opt-in share prices |
| `PRICES_PROVIDERS` | `PRICES_PROVIDER`, then Twelve Data | provider chain in order of preference (e.g. `yfinance,twelvedata`): a symbol the first lacks is asked at the next; also the order in which index levels of several providers are preferred |
| `CRYPTO_PROVIDERS` | `coinpaprika,coingecko` | crypto price chain (`app/crypto`): CoinPaprika's free plan (attribution, a year of daily history), CoinGecko only with `COINGECKO_API_KEY` and after a recorded robots.txt decision |
| `CRYPTO_TOP_N` | 10 | how many of the largest distinct crypto assets get daily closes (stablecoins and wrapped or staked copies are left out by rule) |
| `PREDICTION_MIN_VOLUME` | 10000 | prediction markets with less traded volume (USD, Kalshi: contracts of 1 USD) are stored but not listed (`/v1/prediction-markets`) |
| `PRICES_STALE_TRADING_DAYS` | 2 | sessions of the home exchange after which a stored close counts as out of date (`/market`, the freshness badge, the market-metrics coverage gate); see `app/prices/freshness.py` |
| `PRICES_MICS` | all exchanges with a calendar | exchanges whose closed sessions decide whether the daily price job runs (it runs when one of them closed a session since the last successful run, e.g. `XETR,XFRA`); see `app/market_calendar.py` |
| `EXCHANGE_CLOSURE_SHARE` | 0.9 | share of an exchange's shares without a bar (next to normal sessions) that makes a learned closure, for the lunar and announced holidays the calendar rules cannot know; see `app/exchange_closures.py` |
| `EXCHANGE_CLOSURE_MIN_SYMBOLS` | 5 | shares an exchange needs on the neighbouring sessions before a closure can be learned |
| `MARKET_CALENDAR_LEARNED` | 1 | `0`: the exchange calendar uses its rules only, without the learned closures |
| `PRICES_MAX_MINUTES` | 150 | time budget of the daily price run: every due symbol in a fair order (index members, then symbols with prices, new symbols and retries interleaved), what is left goes first the next night; see `app/prices/__main__.py` |
| `PRICES_SHARE_NEW`, `PRICES_SHARE_RETRY` | 1, 1 | weights of new symbols and of retries against 8 for the symbols with prices in the daily plan |
| `WEBHOOKS_MOVE_INDEX_ONLY`, `WEBHOOKS_MOVE_MIN_Z` | `1`, 0 | price-move webhooks only for index members, and only from this \|excess return / volatility\| (0: every abnormal move) |
| `WEBHOOKS_STORY_MIN_IMPORTANCE` | 70 | `news.story.important` fires when a story first reaches this importance (0-100); an endpoint filter `min_importance` overrides it |
| `WEBHOOKS_SIGNAL_INTERVAL_S` | 300 | how often the webhook job looks for new price moves, stories, news spikes and data-health changes |
| `PRICE_MOVES_BETA` | `auto` | price moves: excess return against beta x index return, the beta from the previous 250 trading days (at least 60) shrunk towards 1; `off` uses beta 1 (`app/price_moves.py`) |
| `PRICE_MOVES_ROUTINE_TYPES` | `voting_rights,directors_dealings,investor_event` | news event types that never count as the follow-up of an unexplained move or as relevant news for the base rate and the lift |
| `HEALTH_DATA_CACHE_S`, `LEAD_LAG_CACHE_S` | 30, 600 | seconds one computation of `/v1/health/data` and `/price-moves/lead-lag` is shared by all callers (0 = off) |
| `CORRECTIONS_MIN_REL_CHANGE` | 0.005 | smallest relative change of a standardised value that the public correction log records (`app/corrections.py`, docs/methods/methods-and-corrections.md) |
| `CORRECTIONS_SETTLE_HOURS` | 48 | hours a superseded value must have settled before the correction log examines it |
| `SANCTIONS_LISTS` | all lists except `un_sc` | sanctions and export-control lists the daily screening reads (`ofac_sdn,ofac_cons,us_csl,eu_fsf,uk_fcdo,un_sc`); the UN Security Council list stays off until its terms of use are settled for this project and is read only when named here; see `app/sanctions/` |
| `SANCTIONS_PERSON_HINTS` | `0` | `0`: board members and managers are never matched by name, and no name hint about a person is shown in the API or the web app (a namesake on a list is no finding about a person); `1` shows these unchecked hints too. Identifier hits are not affected |
| `PROCUREMENT_SINCE` | `2025-01-01` | how far back the weekly procurement job loads awards (it continues the backfill each run; TED winners exist only from 25 October 2023; TED takes about 50 MB of database space per month) |
| `PROCUREMENT_US_MIN_AMOUNT` | 1000000 | smallest US federal contract (USD, amount obligated) that is read from USAspending |
| `PROCUREMENT_DELAY_S` | 1 | pause between two requests to USAspending, TED and GLEIF |
| `SAM_GOV_API_KEY`, `PROCUREMENT_SAM_LIMIT` | off, 10 | optional: ultimate parent of US recipients with several parents (SAM.gov Entity API) |
| `OPENCOMPANYFACTS_LOCAL_RESEARCH` | `0` | include issuer-website text in local bulk downloads |
| `OPENCOMPANYFACTS_SECRET_KEY` | none | encrypts AI keys saved on the server |
| `AI_PROVIDER`, `AI_MODEL`, `AI_BASE_URL` | off | AI provider for the whole instance |
| `*_RETENTION_DAYS` | 90, 365 or 400 days | log retention, per log |
| `METRICS_PUBLIC` | `0` | open `/metrics` to everyone |
| `DIGEST_SMTP_HOST`, `_PORT`, `_USER`, `_PASSWORD`, `_FROM`, `_TLS` | off | e-mail delivery of the fundamentals digest (double opt-in); Slack and Discord webhooks need no setting |
| `DIGEST_TELEGRAM_BOT_TOKEN` | off | Telegram delivery of the digest |
| `DIGEST_SECRET`, `DIGEST_API_URL` | `API_KEY_PEPPER`, localhost | signs the confirm and unsubscribe links; the public API address in them |
| `DIGEST_MAX_BYTES` | 90000 | size limit of one digest e-mail (Gmail clips at 102 KB): less important items are left out, never cut |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | off | OpenTelemetry tracing |
| `EXPORTS_KEEP`, `EXPORTS_MIN_FREE_GB`, `EXPORTS_FULL_EVERY_DAYS` | 3, 50, 7 | bulk exports: snapshots kept, free disk space a run needs on top of the previous snapshot's size, days after which every table is written in full again |
| `DATA_DIR` | `./data` | originals, Markdown, exports; a second stack needs its own |
| `API_PORT`, `WEB_PORT`, `SANDBOX_PORT`, `DB_PORT` | 8765, 3000, 8766, 54329 | host ports of the compose stack (bound to 127.0.0.1); with other ports, the sandbox origin and API URL follow automatically |

</details>

<details>
<summary><b>Bulk exports</b></summary>

<br>

Every night, `app.exports` writes `data/exports/<date>/`:

| File | |
|---|---|
| `<table>.parquet` | one file per public table, zstd-compressed |
| `opencompanyfacts.duckdb` | all tables in one file, plus the view `latest_financials` |
| `sources.csv` | every source with its URL and licence |
| `manifest.json` | rows, bytes and SHA-256 per file |
| `LICENSE.txt` | licence terms for the code and the data |

Exports are incremental: a table that has not changed since the previous snapshot is not written again but shared with it (hard link), and every table is written in full at least once every `EXPORTS_FULL_EVERY_DAYS` (7) days. The newest `EXPORTS_KEEP` (3) snapshots are kept, and only the newest keeps the DuckDB file. A run starts only when `EXPORTS_MIN_FREE_GB` (50) plus the size of the previous snapshot are free, because the database shares the disk; a failed run leaves nothing behind.

Some data is never exported:

- users, API keys and request logs
- job queues
- prices and everything derived from them
- news headlines
- the text of documents from issuer websites

How datasets are versioned and cited: [docs/dataset-versioning.md](docs/dataset-versioning.md). What each column means: [docs/data-dictionary.md](docs/data-dictionary.md).

</details>

<details>
<summary><b>AI providers</b></summary>

<br>

| Provider | Setting | Note |
|---|---|---|
| Anthropic API | `anthropic` | billed per token to your key |
| OpenAI-compatible endpoints | `openai_compatible` and `AI_BASE_URL` | any service with `/v1/chat/completions` |
| Ollama | `ollama` | local, no key |
| LM Studio | `lmstudio` | local, no key |
| Claude Code subscription | `claude_code` | through the official CLI; single-owner instances only; needs `OPENCOMPANYFACTS_ALLOW_CLAUDE_CODE=1` |

The research-report pipeline works in five steps:

1. It gathers evidence and plans the report.
2. It drafts each section with citations.
3. It checks every number against the database.
4. It reviews the draft against the DVFA research principles.
5. A person confirms the recommendation before export. Until then, it is labelled as an AI draft.

`AI_MONTHLY_TOKEN_BUDGET` caps usage.

</details>

<details>
<summary><b>Analyst estimates (licensed, optional)</b></summary>

<br>

There is no open source for analyst consensus. If your institution licenses one of the providers below, the administrator can connect it on **Settings › Data sources & API keys** (`/settings/data-sources`). The company page then shows **Research › Market view › Consensus (licensed)**: consensus EPS and revenue per fiscal year, recommendation counts and the price target. The REST endpoint is `GET /v1/companies/{key}/estimates`, and the MCP tool is `get_company_estimates`.

| Provider (`ESTIMATES_PROVIDER`) | Credentials | Note |
|---|---|---|
| LSEG Data (`lseg`) | `LSEG_APP_KEY`; `LSEG_SESSION` desktop (Workspace on the same machine) or platform (`LSEG_USERNAME`, `LSEG_PASSWORD`) | needs `pip install lseg-data`; queried by ISIN |
| FactSet (`factset`) | `FACTSET_USERNAME_SERIAL`, `FACTSET_API_KEY` | FactSet Estimates API v2; queried by ISIN |
| Financial Modeling Prep (`fmp`) | `FMP_API_KEY` | plan must include analyst estimates |
| Finnhub (`finnhub`) | `FINNHUB_API_KEY` | free tier: recommendation trends; targets and estimates need a paid plan |

Licence rules:

- Results are cached in `estimates_cache` for `ESTIMATES_CACHE_HOURS` (default 24). The table is never exported and never part of the test fixture.
- Every value shows its provider and the note that it is licensed to this instance.
- Licensed values are sent to an AI provider only if you set `ESTIMATES_ALLOW_AI=1`. Check your licence first.

The adapters follow each provider's public API documentation. They were tested against responses written from that documentation, not against live accounts, so use the connectivity test on the settings page once after connecting.

</details>

<details>
<summary><b>Filing sections, people and red flags</b></summary>

<br>

**Sections.** `GET /v1/filings/{id}/sections` returns the table of contents of a filing's text: key, title, level, pages and character range. Standard keys mark the sections readers look for most: `risk_factors`, `mdna` (management report / MD&A), `outlook` (forecast report), `remuneration`, `auditor_report`, `segments`, `related_parties`, `governance`, `controls`, `financial_statements`. They are found from the 10-K and 20-F items (only where the official item title follows, so cross references are skipped), from the heading paths of ESEF reports, and from German and English headings in issuer PDFs. `GET /v1/filings/{id}/sections/{key}` returns the text of one section with a citation; a standard key works as `{key}`. The viewer shows the sections in its side panel. MCP: `list_filing_sections`, `get_filing_section`.

**People.** `GET /v1/companies/{key}/people` lists the management board, the supervisory board or board of directors and the officers. Names come from SEC Forms 3/4/5 (directors and officers who report trades), from the annual report text (names next to a board role, confidence 0.6) and from Wikidata (CEO, chair and board members with dates, CC0). Each person lists every source and what its dates mean. The table `company_people` is not exported; erasure requests go into `people_erasures` (see the [operator guide](docs/self-hosting.md)). MCP: `get_company_people`.

**Red flags.** `GET /v1/companies/{key}/red-flags` and `GET /v1/red-flags/screen` combine checks that already exist elsewhere: Beneish M-score, Altman Z distress zone, SEC Form 8-K Items 4.01 (auditor change) and 4.02 (non-reliance on earlier financial statements), a change of the audit firm named in the annual report, going-concern wording stated as a fact, amended or late SEC annual reports, values changed by later filings, and failed consistency checks. Each flag carries its rule, an explanation and the source. They are signals for further reading, not accusations. Web: a card on the company overview and the screener preset **Red flags** (`/screener/red-flags`). MCP: `get_red_flags`, `screen_red_flags`.

Jobs: `sections`, `people` and `red_flags` run daily at 08:50 UTC.

</details>


<details>
<summary><b>Bank capital and supply chain</b></summary>

<br>

**Bank capital.** `GET /v1/companies/{key}/prudential` returns supervisory metrics for banks: CET1, Tier 1 and total capital ratios, leverage ratio, non-performing loans ratio, risk-weighted assets and total assets, each with its reference date and history. EU banks come from the EBA EU-wide transparency exercise (consolidated banking groups, linked to companies by LEI). US banks come from FDIC call reports (the insured bank, linked to its listed holding company by name). `GET /v1/banks` lists all covered banks and `GET /v1/banks/compare?company=…` compares up to 10. Liquidity ratios (LCR, NSFR) are not in either dataset. Web: a card on bank overviews and the page `/banks`. MCP: `compare_bank_capital`.

**Customers and suppliers.** `GET /v1/companies/{key}/supply-chain` lists counterparties as the annual reports disclose them: major customers (ASC 280, IFRS 8.34, German reports) and key or sole suppliers, with the stated share, the fiscal year and the sentence with its filing and page. It works in both directions: whom a company names, and which companies name it. Counterparties are linked to companies by exact name (confidence 0.9) or a known short brand (0.85). Unnamed counterparties ("one customer accounted for 23 %") keep the share without a name. Precision on 25 randomly drawn named edges: 23 correct (92 %, checked by hand on 2026-11-09). Web: Ownership & governance tab. MCP: `get_company_supply_chain`.

Jobs: `banks` and `supply_chain` run daily at 06:50 UTC (`python -m app.banks all`, `python -m app.supply_chain`).

</details>

<details>
<summary><b>Company outlook (guidance)</b></summary>

<br>

The company's own outlook, read by rules from primary documents: the forecast report of annual reports (Prognosebericht, Report on expected developments, Outlook; English and German) and the outlook in US earnings releases (SEC 8-K, Item 2.02, Exhibit 99.1). Each statement keeps its sentence (at most 300 characters) and links to the passage in the viewer or to the SEC exhibit. These are forward-looking statements by the company, not analyst estimates.

| field | meaning |
|---|---|
| `metric` | revenue, revenue growth, EBIT, EBITDA, margins, EPS, net income, free cash flow, capex, dividend; adjusted measures are marked `adjusted_*` |
| `kind` | `range` (low and/or high), `point` ("around EUR 47.4 bn"), `direction` (up, down, stable, with strength) |
| `fiscal_year`, `fiscal_period` | target year; `FY`, `Q1`–`Q4`, `mid_term`, or `unstated` when a release bullet does not name the period |
| `scope`, `basis` | group or the named segment; reported, organic, comparable, constant currency |

Where the target year has been reported, `check` compares the statement with the standardised figures and states its rule (range with rounding tolerance, point ± 5 % or ± 0.5 pp, direction against the prior year). Only group-level, full-year, reported measures are checked; organic, comparable, constant-currency and adjusted figures stay unchecked.

```sh
python -m app.guidance.run                         # sample: DAX 40 and 22 US large caps
python -m app.guidance.run --index MDAX --no-sec   # annual reports only
```

Endpoints: `GET /v1/companies/{key}/guidance`, `GET /v1/guidance/screen?change=raised|lowered|changed|latest`. MCP tool: `get_company_guidance`. Web: Analysis tab, section *Outlook*. Measured precision on 30 randomly drawn statements: 20 correct (67 %, all fields checked by hand, 2026-11-08). Guidance published only in tables or on calls is not covered.

</details>

<details>
<summary><b>Troubleshooting</b></summary>

<br>

| Problem | Fix |
|---|---|
| US ingest refuses to run | Set `SEC_USER_AGENT` in `.env`. |
| A company has filings but no figures | On the company page, the data status shows queued jobs. *Prioritise* moves them forward. |
| A German report has no statements | Its statement pages were not found, or the balance check failed. The report is listed with the reason, and no unverified figures are shown. |
| The original does not display | The sandbox on port 8766 must be running, and `SANDBOX_ORIGIN` must match it. Large originals take a few seconds to load. |
| Market multiples are empty | Prices are opt-in. Set `PRICES_PROVIDER`, or enter a price on the page. |
| `429 Too Many Requests` | Wait for the time in `Retry-After`, or use an API key. |

Health check: `GET /v1/stats`. Prometheus metrics: `GET /metrics`. By default, metrics are open to trusted IP addresses and the admin token only.

Please do not report security issues as public issues. See [SECURITY.md](SECURITY.md).

</details>

<details>
<summary><b>Development</b></summary>

<br>

Requirements: Docker, [uv](https://docs.astral.sh/uv/), Node 24, `make`.

```bash
make setup      # Python venv and web dependencies
make up         # Postgres 16 + pgvector on 127.0.0.1:54329
make migrate    # apply app/migrations/*.sql (safe to re-run)
make ingest     # ESEF ingest and everything after it
make api        # API on :8765 with reload
make sandbox    # originals on :8766
make web        # web app on :3000
make test       # pytest and Playwright with axe accessibility checks
make lint       # ruff and biome
make tokens     # design tokens to CSS, then the contrast check
node tools/make_media.mjs   # regenerate the screenshots and GIFs in docs/media
```

| Path | |
|---|---|
| `app/` | FastAPI backend: ingest, extraction, analysis, API routes, MCP tools, worker |
| `app/migrations/` | SQL migrations, applied in order and tracked |
| `web/` | TanStack Start and React web app |
| `db/schema.sql` | base schema |
| `design/` | design tokens (W3C DTCG) and brand marks |
| `sdk/`, `notebooks/` | generated clients, teaching notebooks |
| `docs/` | architecture, operator guide, decisions (`adr/`), method notes (`methods/`) |
| `tools/` | coverage runner, backup and restore, SBOM, media |

More detail:

- How ingest, database, API, MCP and web fit together: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- Decisions and their reasons: [docs/adr/](docs/adr/)
- How scores and valuations are computed: [docs/methods/](docs/methods/); how often the forecasts were right: [docs/methods/accuracy.md](docs/methods/accuracy.md); the release gate against score drift: [docs/methods/release-gate.md](docs/methods/release-gate.md)
- Contribution rules: [CONTRIBUTING.md](CONTRIBUTING.md)

</details>

## Background

Open Company Facts grew out of the doctoral research of Alexander Maximilian Röser on AI-based decision support for single-stock investment decisions ([Röser 2026](https://doi.org/10.13147/SOE.2026.17), University of Sopron). The dissertation showed that a decision support system is only as trustworthy as the financial data it reads, and that open, citable primary data were missing for using such a system in teaching. The platform was conceived during the dissertation and developed further afterwards. Its decision-support module implements the dissertation's four-layer method on open data: risk profile, risk metrics (EGARCH Value-at-Risk), hedging coverage, profile-weighted scores and an optional cited summary.

<br>

## Roadmap

Open Company Facts is a beta. These are the next steps, roughly in order:

- **More companies.** Statements for every annual report already queued, MDAX and SDAX annual reports, more European countries.
- **Longer history.** Fiscal years before 2022 for European issuers.
- **Correct point-in-time stamps for every source.** Today the publication date is exact for ESEF and SEC values; values read from PDF reports and report text carry the date they were read.
- **Banks and insurers.** Statement templates for financial companies, so their PDF reports map fully.
- **European single access point (ESAP).** The EU is building one access point for the reports listed companies must publish (Regulation (EU) 2023/2859). When its interface is available, Open Company Facts will use it as the primary source for EU filings, next to filings.xbrl.org.
- **Teaching.** Course universes for lecturers and a classroom study of whether explained figures help students read financial statements.

Ideas and bug reports are welcome as GitHub issues.

<br>

## Licence

The code is free software under the [GNU Affero General Public License v3.0](LICENSE): use, study, change and share it, also commercially, as long as a modified version that you run as a network service offers its source code to its users. The client libraries in [sdk/](sdk/) are under Apache-2.0. Commercial licences without the AGPL obligations are available on request ([COMMERCIAL.md](COMMERCIAL.md)). Data keeps the licence of its source ([NOTICE](NOTICE), [CREDITS.md](CREDITS.md)).

<br>

## Credits

Open Company Facts is written and maintained by **Alexander Maximilian Röser** ([amroeser](https://github.com/amroeser)). It builds on open-source software and open data. [CREDITS.md](CREDITS.md) lists every component and data source with its licence. To cite Open Company Facts in research, use [CITATION.cff](CITATION.cff).

<br>

<div align="center">
<sub>
The code is licensed under AGPL-3.0, the client libraries in sdk/ under Apache-2.0; commercial licences on request (<a href="COMMERCIAL.md">COMMERCIAL.md</a>). Data keeps the licence of its source; see <a href="NOTICE">NOTICE</a> and <a href="CREDITS.md">CREDITS.md</a>.<br>
Open Company Facts is not affiliated with Open Food Facts or its sister projects, the SEC, XBRL International, GLEIF, any index provider or any issuer. Nothing here is investment advice.
</sub>
</div>
