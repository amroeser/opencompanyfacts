# Architecture

This document describes how Open Company Facts is built: its parts, how they talk to each other, and why they are built that way. It is for people who work on the code or want to understand a problem in depth.

- How to use and run it: [README](../README.md)
- How to operate an instance for others: [self-hosting.md](self-hosting.md)
- Security: [SECURITY.md](../SECURITY.md)
- Individual decisions and their reasons: [adr/](adr/)

## Overview

```mermaid
flowchart LR
    subgraph Sources["Public sources"]
        XBRL["filings.xbrl.org<br/>ESEF reports, xBRL-JSON"]
        SEC["SEC EDGAR<br/>submissions, company facts, feed"]
        IR["Issuer websites<br/>annual reports (PDF)"]
        REF["GLEIF · OpenFIGI · Wikidata<br/>ECB · Eurostat · IMF · OECD · World Bank"]
    end

    subgraph Instance["Open Company Facts instance (docker compose)"]
        direction TB
        WORKER["worker<br/>app/worker.py<br/>scheduled jobs + job queue"]
        DB[("Postgres 16 + pgvector")]
        OBJ[("data/objects<br/>originals, Markdown")]
        API["api<br/>FastAPI :8765<br/>REST /v1 · MCP /mcp"]
        SANDBOX["sandbox<br/>:8766<br/>originals, CSP sandbox"]
        WEB["web<br/>TanStack Start :3000"]
        EXP[("data/exports<br/>Parquet + DuckDB")]
    end

    BROWSER["Browser"]
    CLIENT["Scripts · notebooks · SDKs"]
    MCPC["MCP clients"]

    XBRL --> WORKER
    SEC --> WORKER
    IR --> WORKER
    REF --> WORKER
    WORKER --> DB
    WORKER --> OBJ
    WORKER --> EXP
    API --> DB
    API --> OBJ
    SANDBOX --> OBJ
    WEB -- "server-side fetch" --> API
    BROWSER --> WEB
    BROWSER -- "iframe sandbox" --> SANDBOX
    CLIENT --> API
    MCPC --> API
```

| Part | Process | Job |
|---|---|---|
| `worker` | long-running, one per instance | runs scheduled jobs and the job queue; the only writer for ingest |
| `api` | uvicorn, 2 workers | REST API, MCP server, middleware for keys, limits and metering |
| `sandbox` | uvicorn | serves original filings on their own origin |
| `web` | Node (Nitro) | renders pages; reads only from the API |
| `db` | Postgres 16 with pgvector | all structured data, full-text and vector indexes, job queue |
| `migrate` | one-shot | applies `app/migrations/*.sql` before api and worker start |

There is one database and no message broker. The job queue is a Postgres table read with `FOR UPDATE SKIP LOCKED`. Every scheduled job holds a Postgres advisory lock. This keeps the stack to five containers and makes a backup one `pg_dump` plus the object folder.

## From filing to answer

```mermaid
flowchart LR
    A["Discover<br/>ingest_esef · ingest_edgar<br/>edgar_live · ingest_ir"] --> B["Store<br/>filings, filing_documents<br/>originals to data/objects"]
    B --> C["Convert<br/>XHTML / HTML / PDF to Markdown<br/>with page markers"]
    C --> D["Chunk + embed<br/>filing_chunks<br/>tsvector + vector(384)"]
    B --> E["Extract facts<br/>xBRL-JSON · company facts<br/>PDF statement tables"]
    E --> F["Standardise<br/>concept mappings<br/>financial_values (point in time)"]
    F --> G["Check<br/>balance, plausibility, QC flags"]
    G --> H["Derive<br/>ratios · scores · KPIs"]
    D --> API2["API · MCP · web"]
    H --> API2
```

1. **Discover.** Sources are polled on a schedule:
   - `app.ingest_esef`: filings.xbrl.org, hourly
   - `app.ingest_edgar`: SEC submissions, daily
   - `app.edgar_live`: the SEC XBRL feed every 10 minutes, the daily index, and foreign issuers in turn (ADR-0015)
   - `app.ingest_ir`: issuer documents from `app/ir_sources*.json`

   New filings get a row in `filings`, and the follow-up work is enqueued in `jobs` with a priority.

2. **Store.** Originals go to `data/objects`. An original that can be downloaded again from a public source is not kept after conversion; the database keeps its URL, size and SHA-256 (`app/storage.py`). Converted Markdown is always kept, optionally compressed with gzip.

3. **Convert.** XHTML and HTML are converted directly. PDFs go through pypdfium2, and page markers (`<!-- page n -->`) are kept so citations can name the page.

4. **Chunk and embed.** Text is split into passages. Each passage gets an English and a simple `tsvector`, and a 384-dimension embedding from a multilingual model (fastembed). The search combines both with reciprocal rank fusion.

5. **Extract facts.**
   - ESEF: xBRL-JSON and the report package give the facts and the calculation tree.
   - SEC: company facts give the facts.
   - German PDFs: the statement pages are located in the page-marked text, and the tables are parsed by column (`app/financials_pdf`).

6. **Standardise.** Concepts map to one line-item schema (`line_item_definitions`), with a versioned mapping. Values are written point in time (`known_from`, `known_to`), so a restatement adds a row instead of overwriting one. When the same value exists from XBRL and from a PDF table, XBRL wins.

7. **Check.** Every value runs through quality checks: the balance check, year-on-year jumps and margin ranges. The results are stored as flags. A PDF page map is accepted only if the balance sheet balances and the figures are plausible. Otherwise its values are retired and the reason is recorded.

8. **Derive.** Ratios, scores (Piotroski, Altman, Beneish, quality), reported KPIs and segment data are computed from the standardised values. Each one keeps references to its inputs, which is what powers "Explain this number".

## API

`app/main.py` creates the FastAPI app and includes every module in `app/routers/`. Middleware runs outermost first:

```
CORS → Gateway → GZip → ETag → routes
```

The Gateway (`app/core/middleware.py`) does the following for every request:

- assigns or accepts an `X-Request-ID`
- identifies the caller: an API key from `X-API-Key` or `Authorization: Bearer`, the admin token, or anonymous
- applies a token-bucket rate limit and the daily quota, and sends `RateLimit-*` headers and `429` with `Retry-After`
- restricts `/v1/admin/*` to the admin token
- adds security headers and `Cache-Control` by route class (`CACHE_CLASSES`: polled jobs `no-cache`; health, prices, moves and news 60 s; company pages and other daily data 5 min; filed documents and reference tables 1 h), each with `stale-while-revalidate` and `stale-if-error` for shared caches. Requests with an API key get `private` answers without ETag; key, account and admin paths stay `no-store`
- records Prometheus metrics, per-key usage and one JSON access-log line, without IP addresses or secrets

Errors are `application/problem+json`. Public JSON responses get weak ETags (`If-None-Match` gives `304`) and `Vary: Accept-Language, X-API-Key, Authorization`. Expensive read endpoints (`/v1/health/data`, `/price-moves/lead-lag`) compute once for all concurrent callers and keep the result for a few seconds (`app/core/singleflight.py`; `HEALTH_DATA_CACHE_S`, `LEAD_LAG_CACHE_S`).

The **MCP server** (`app/mcp_server.py`, `app/mcp_tools/`) is mounted into the same app at `/mcp` (streamable HTTP), so it shares authentication, limits and metering. It can also run over stdio for local clients. Tools call the REST API internally. Each result is wrapped in one envelope with `sources`, `citations`, `next_cursor` and a link to the web page. Calls are audited in `mcp_audit`, without secrets.

**Webhooks** (`app/webhooks.py`): the worker turns processed filings into `filing.processed` events, and every few minutes (`WEBHOOKS_SIGNAL_INTERVAL_S`) new abnormal price moves of index members into `price_move.explained` / `price_move.silent_divergence`, stories that first reach the importance threshold into `news.story.important`, news-volume spikes into `news.company.spike` and data kinds that turn STALE or CRITICAL into `data.health.alarm`. Event ids are uuid5 of event and subject (filing, company and day, story, data kind and day), so an event reaches an endpoint once; the collectors keep their cursors in `webhook_signal_state`. It signs each delivery with HMAC-SHA256 over `timestamp.body` and retries with backoff from 1 minute to 24 hours. Every attempt is logged.

## Web app

`web/` is a TanStack Start app on React 19 with Tailwind CSS v4 and Radix primitives. Pages fetch from the API with TanStack Query. The API base URL is set at build time.

The design tokens live in `design/tokens.dtcg.json` (W3C Design Tokens). `tools/tokens.py` turns them into CSS custom properties for light and dark mode, and `tools/contrast.py` checks every text and background pair against WCAG AA.

Each company page has six sections with a sub-navigation: overview, financials, valuation, research, ownership and governance, documents.

## Original filings and the sandbox

Filings are third-party documents and can contain active content. They are never rendered on the API or web origin. `app/sandbox.py` is a separate small app on its own origin (`SANDBOX_ORIGIN`, port 8766 by default). Every response from it carries:

```
Content-Security-Policy: sandbox; default-src 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline';
  font-src 'self' data:; frame-ancestors <web origin>; base-uri 'none'; form-action 'none'
```

The viewer embeds it in `<iframe sandbox="">`. Assets resolve only from the document's own folder and only for allowed file types. Path traversal and scripts return 404. Originals that are not stored locally are streamed from their source. Only allowed hosts are fetched, with the operator's `SEC_USER_AGENT`.

## Worker and schedule

`app/worker.py` keeps the schedule in one list (`SCHEDULE`). Each entry names when it runs and which jobs it starts. Every job is a Python module run as a subprocess:

- with a timeout
- under an advisory lock named after the job

A failing job is logged and the worker carries on. A job whose module is missing is skipped. The schedule is listed in the README under *Scheduled jobs*.

Long-running extraction goes through the job queue (`app/queue.py`) instead:

- several queue workers can run in parallel
- a worker that loses its database connection reconnects with backoff
- jobs left running by a lost worker are requeued after 30 minutes

## Data model, in brief

| Table | Holds |
|---|---|
| `companies`, `company_identifiers` | issuers with LEI, ISIN, CIK, ticker and MIC, FIGI |
| `filings`, `filing_documents`, `filing_texts` | filings, their files and converted texts |
| `filing_chunks` | passages with `tsvector` and `vector(384)` |
| `xbrl_facts` | raw facts as reported |
| `financial_values` | standardised values, point in time, with QC flags and source references |
| `line_item_definitions`, `concept_mappings` | the schema and the versioned mappings |
| `company_scores`, `kpi_values`, `doc_tables` | derived figures and extracted tables |
| `index_members`, `macro_series`, `macro_observations` | context data |
| `jobs` | the queue |
| `api_keys`, `api_usage`, `api_audit_log`, `mcp_audit`, `webhook_*` | operations; never exported |

Column-level documentation: [data-dictionary.md](data-dictionary.md).

## Exports

`app/exports.py` discovers every table in the `public` schema and writes each one to Parquet with a stable column schema. It leaves out the tables in an explicit exclusion list, plus everything with the prefixes `api_`, `webhook` and `ai_`. It then builds one DuckDB file from the Parquet files, with the view `latest_financials`, and writes a manifest with SHA-256 checksums.

The export is written to a temporary folder and renamed when complete. A reader never sees half an export.

Text from issuer websites is filtered out of `filing_chunks` and `doc_tables`, because those documents are used for research but not redistributed.

## Security model

| Asset | Protection |
|---|---|
| API keys | only an HMAC-SHA256 of the key with a server-side pepper is stored; the key is shown once |
| Admin access | `ADMIN_TOKEN`, required for `/v1/admin/*` |
| AI credentials | encrypted with Fernet (key derived from `OPENCOMPANYFACTS_SECRET_KEY`); keys entered in the browser stay in the browser |
| Original filings | separate origin, CSP sandbox, no scripts, allow-listed asset types |
| Personal data | no sign-up; key holders are known by e-mail only to the operator; logs hold no IP addresses, except the MCP audit for anonymous calls, which is deleted after 90 days |
| Licensed data | exclusion list in `app/exports.py`; prices and issuer-website text never leave the instance |
| Source websites | `robots.txt` respected, throttled requests, a declared user agent, no bypassing of bot protection |
| Supply chain | exact version pins, `pip-audit` and `npm audit` in CI, Renovate updates, CycloneDX SBOMs (`tools/sbom.sh`) |

## Why it is built this way

- **One database.** Full-text search, vectors, queue and locks all live in Postgres ([ADR-0002](adr/0002-postgres-search.md)). An operator runs one stateful service, not four.
- **Point in time from the start.** Teaching and research need to know what was known at the time ([ADR-0011](adr/0011-point-in-time-financials.md)).
- **Sources that allow it.** ESEF comes through filings.xbrl.org ([ADR-0003](adr/0003-esef-via-filings-xbrl-org.md)). German reports come from the issuers' own sites, with no automation of registers that forbid it ([ADR-0004](adr/0004-no-unternehmensregister-automation.md), [ADR-0005](adr/0005-issuer-ir-plugin.md)).
- **Prices are opt-in.** No open source of share prices allows redistribution ([ADR-0006](adr/0006-prices-yfinance-opt-in.md), [ADR-0007](adr/0007-exports-licence-filter.md)).
- **Citations everywhere.** The MCP design returns sources with every result, so AI answers can be checked ([ADR-0009](adr/0009-mcp-design.md)).

## In numbers

Counted from the code by tools/inventory_facts.py; CI fails when this table or a marked count elsewhere is stale.

<!-- facts:table -->
| Count | Value | Counted from |
|---|---|---|
| rest_operations | 268 | operations in the OpenAPI spec (app.main) |
| mcp_tools | 45 | tools of the MCP server (app.mcp_server) |
| worker_jobs | 91 | jobs the worker knows (app.worker.JOBS) |
| migrations | 102 | SQL migrations in app/migrations |
| latest_migration | 0110 | number of the newest migration |
| sources_read | 93 | hosts that are read (docs/sources.md) |
| kpi_catalog | 158 | KPIs in the catalogue app/kpis/catalog.yaml |
| esg_kpis | 20 | ESG key figures read from sustainability statements (app.esg.mapping) |
| gold_cases | 122 | cases in the extractor gold sets (tests/gold) |
<!-- /facts:table -->
