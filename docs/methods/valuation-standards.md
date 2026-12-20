# Valuation, research reports and AI by professional standards

Status 2026-11-08: done. All tests pass:

| test suite | result |
| --- | --- |
| formula tests (`tests/api/test_valuation_formulas.py`) | 25 passed |
| API tests (`tests/api/test_valuation_api.py`) | 11 passed |
| pipeline and claim-checker tests (`tests/api/test_report_pipeline.py`) | 6 passed |
| decision-support tests after the switch to the shared AI layer (`tests/api/test_dss.py`) | 26 passed |
| Playwright `web/tests/valuation.spec.ts` (`-c playwright.dev.config.ts --workers=1`) | 6 passed, axe-clean |

`tsc` and ruff are clean.

## Sources

- DVFA, *Deutsche Grundsätze für Finanzresearch* (2018)
- DVFA, *Leitfaden für Unternehmensbewertungen im Aktienresearch* (2018)
- IDW S 1 i.d.F. 2008
- KPMG, *Kapitalkostenstudie 2024* (cost of capital study). The figures were checked against the rendered PDF, pages 5, 26 and 37–38.
- FCF Bewertungsmonitor (layout idea only)

These are teaching copies under copyright. The code implements their methods and cites them by section; no text is copied, and the PDFs are neither stored nor indexed.

## Requirements mapped to features

| requirement | where | status |
| --- | --- | --- |
| At least two valuation methods, shown side by side, chosen value marked with a rationale (Grundsätze 3.3) | football field in the Valuation tab; `chosen_low`/`chosen_high`/`rationale` fields; checklist | done |
| Separate valuation of business parts (Leitfaden 1) | Sum of the parts: user enters segment metric and multiple; optional holding discount | partial: no standardised segment data in the database |
| Peer group of at least 5, each peer described with comparability, country listed, aggregation method disclosed, outliers named (Leitfaden 2) | `multiples.py`, `loaders.peer_candidates` (OICS industry → group → sector) | done; needs the opt-in price provider |
| Profit figure used, special items (Leitfaden 3) | multiples use reported IFRS/GAAP figures; adjustments are free text in the report | partial |
| Two consecutive forecast years depending on the quarter (Leitfaden 3) | `multiples.forecast_years` | done; peer forward multiples are extrapolated, not consensus (A183) |
| Absolute numerator, denominator and price date per multiple; central measure (Leitfaden 4) | peer table with price date and inputs; median, mean, trimmed mean or IQR outlier rule | done |
| Net debt: which items, which date (Leitfaden 5 and 6.1.3) | net-debt bridge with toggles and source per item | done |
| Cash flow definition, FTE vs. entity, gross vs. net debt (Leitfaden 6.1) | DCF/FTE panel from the three-statement model | done |
| Discount rate disclosed and justified if it changes over time (6.2.1) | `wacc_path` gets a warning flag | done |
| Cost of debt, non-interest-bearing liabilities (6.2.2) | `cost_of_capital.cost_of_debt` (implied or risk-free plus spread, with justification) | done |
| Cost of equity components: base rate (spot or average), MRP (source, current or historical), beta (asset or equity, source) (6.2.3) | cost-of-capital panel | done |
| WACC weights: market or book, actual or target (6.2.4) | `weights.basis` | done |
| Terminal value: rate, growth justified, TV share of value (6.2.5) | DCF panel; growth rationale field; benchmark warning | done |
| EVA with documented conversions (Leitfaden 7) | `eva.py`; same value as the DCF in a test | done |
| Stock options and capital raising (Leitfaden 8–9) | free text in the report | partial |
| IDW S 1: objectified value, Ertragswert, Tax-CAPM, base rate, growth deduction, payout assumption, non-operating assets, liquidation value, market price | `idw.py`, `basiszins.py` | done; simplifications in A178–A181 |
| Research contents 3.1–3.10 and general requirements 2.1–2.7 | `report.py` sections and checklist; Research report tab | done; management has no structured data (filings and passages only) |
| Recommendation: absolute or relative, reference index, horizon | report builder; the AI drafts it as "AI draft, educational, not investment advice", and print/export stay blocked until the user confirms | done (A185) |
| KPMG 2024 averages and IDW FAUB MRP range as benchmarks | `standards.py`, benchmark panel | done |
| Sector monitor (FCF layout idea) | `/monitor`, `monitor.py` | done; coverage is limited by our data (DAX: 40 matched, 21 with figures, 8 with prices) |

## AI layer (`app/ai/`)

### Providers

| provider | how it works |
| --- | --- |
| Anthropic API | official SDK; `claude-opus-5-5` (cheaper option `claude-sonnet-5-5`); adaptive thinking; refusal fallback |
| OpenAI-compatible | any base URL plus key |
| Ollama | local server |
| LM Studio | local server |
| Claude Code (subscription) | official `claude` CLI, headless (details below) |
| fake | deterministic, for tests only, never in production |

### Claude Code (subscription)

- **Command:** `claude -p --output-format json --tools "" --no-session-persistence --strict-mcp-config`, run in an empty temporary directory.
- **Login:** either the server's own CLI login, or a token from `claude setup-token`. The token is stored encrypted and passed only as `CLAUDE_CODE_OAUTH_TOKEN` to the CLI process. It is never logged, never sent to the browser and never used for direct HTTP calls.
- **Switch:** works only when `OPENCOMPANYFACTS_ALLOW_CLAUDE_CODE=1` is set.
- **Sharing:** a subscription belongs to one person. On a shared instance each user stores their own token, encrypted and bound to their API key (`ai_user_credentials`).
- **Usage limits:** a limit error pauses the report job, which resumes automatically.

### Settings (`/settings/ai`)

- provider presets
- "Load models": Anthropic Models API, `{base}/models`, Ollama `/api/tags`, or the Claude Code aliases
- test connection
- per-feature switches and a monthly token budget
- personal key kept only in the browser
- notice on which data leave the instance

### Automated report (`report_pipeline.py`)

The report is written by a background job:

1. Gather evidence from our own data: financial figures, the valuation workbench, decision support, peers, holdings, ESG, news and filing passages.
2. Plan the report (JSON output).
3. Draft each section with citations.
4. Check every number in a draft against the evidence. One correction call, then any sentence still holding an unverified number is removed.
5. Review the report against the DVFA checklist (AI review), then revise once.
6. Draft the recommendation.
7. Write the final report, with versions.

The job supports progress display, cancel, resume and a token budget. A token and cost estimate is available before the start. Prompts are split per section and outputs are lenient JSON with retries, so small models work.

**Hook for ** `from app.ai import complete`. `app/dss/llm.py` already uses it.

### Endpoints

- **AI settings (admin):** `GET`/`POST /v1/admin/ai/settings`, `POST /v1/admin/ai/test`, `POST /v1/admin/ai/models`.
- **Status, models, Claude Code, personal credentials:** `GET /v1/ai/status`, `POST /v1/ai/models`, `GET /v1/ai/claude-code`, `POST`/`DELETE /v1/ai/credentials`.
- **Single-step AI features:** `POST /v1/ai/research/draft`, `POST /v1/ai/research/review`, `POST /v1/ai/explain`, `POST /v1/ai/ask`.
  Draft, explain and ask answer through the **citation gate** (`app/ai/claims.py`, no further AI call): every sentence
  with a number or a quotation (three words or more) must be backed by a block it cites. Numbers are compared in German
  and English notation (`1.234,5` = `1,234.5`; `1.234` read both ways), at any usual scale (`4,8 Mrd.` = 4,812,000,000)
  and at the precision written; a percentage may also be the share or change of two cited values. Quotations are
  compared after normalising case, quotation marks, dashes, hyphenation at line ends and whitespace; an ellipsis may skip
  text. A sentence backed by no block is removed (`check.removed_sentences`); one backed only by a block it does not
  cite, or citing nothing, is marked `[⚠ not backed by the cited source]` (`check.marked_sentences`). The verdict per
  sentence is in `check.gate`. The check tests presence, not meaning (see `/known-limitations#ai-citation-gate`).
- **Report jobs:**
  - `POST /v1/ai/research/estimate`
  - `POST /v1/ai/research/jobs`
  - `GET /v1/ai/research/jobs/{id}`
  - `POST /v1/ai/research/jobs/{id}/cancel`
  - `POST /v1/ai/research/jobs/{id}/resume`
  - `POST /v1/ai/research/jobs/{id}/versions`, `GET /v1/ai/research/jobs/{id}/versions/{n}`
  - `GET /v1/companies/{key}/research/jobs`
- **Valuation, research and monitor:**
  - `GET`/`POST /v1/companies/{key}/valuation/workbench`
  - `GET /v1/valuation/base-rate`
  - `GET /v1/valuation/benchmarks`
  - `GET /v1/companies/{key}/research/prefill`
  - `GET /v1/research/structure`
  - `POST /v1/research/checklist`
  - `GET /v1/monitor/universes`, `GET /v1/monitor`
- **MCP tools** (`app/mcp_tools/valuation.py`, registered automatically): `valuation_workbench`, `idw_base_rate`, `sector_monitor`, `research_checklist`.

### Tables

Migrations `0036_ai_settings.sql` and `0037_ai_report_jobs.sql` add `ai_settings`, `ai_usage`, `ai_user_credentials` and `research_jobs`. All four are excluded from exports.

## Web

| page | contents |
| --- | --- |
| `/companies/$slug/valuation` | inputs with their basis; method switch (Overview, DCF/FTE, IDW, EVA, Multiples, SOTP, Forecast model); football field (dataviz rules, chart tokens) with chosen range and price line; cost of capital with benchmarks; net-debt bridge; DVFA checks |
| `/companies/$slug/research` | automated report panel; sections with material and sources; citations; checklist; AI draft and review only when AI is available; recommendation confirmation gate; print/PDF; JSON export and import; save versions; link to Decision support |
| `/monitor` | valuation monitor by index or sector |
| `/settings/ai` | AI settings |

## Integration with decision support (2026-11-08)

**Personal key in the decision-support summary.** `app/routers/dss.py` passes `X-AI-Key` (via `byok_from_headers`) through `report.build(byok=...)` to `llm.synthesise`. This happens only when `llm=true`; the key is never stored.

**Prices.** `app/valuation` (loaders, workbench, monitor) reads prices only through `app.analysis.prices.StoredPrices`; it no longer queries `price_bars` directly. Inherited from that provider:
- minor units (GBp and similar)
- conversion to the reporting currency with ECB rates
- the ADR guard: a US quote for a foreign reporter is not used

`implausible_market_cap` is also applied to the target company, every peer and every monitor member. Peers are pre-selected via `price_symbols.status = 'ok'`.

## Open point

AI report jobs run as threads inside the API process; a separate worker queue would be more robust.


## PDF investment report (`app/report_pdf/`)

| part | file |
| --- | --- |
| everything the report states, read from the database | `data.py` |
| planning, earnings value, scenarios, gap analysis (pure) | `planning.py` |
| document of fixed A4 pages, contents page, German text by rules | `html.py`, `charts.py`, `art.py` |
| printing with Chromium, worker, jobs | `pdf.py`, `worker.py`, `jobs.py` |
| pictures from Wikimedia Commons, fetched ahead | `images.py` |

**Types.** `full`: all required inputs are stored. `financial`: bank, insurer, securities dealer (`app.analysis.suitability`): ratios, no earnings value. `short`: a required input is missing; the report names it.

**No guessing.** Unlike the workbench, the report has no default values for figures. Required: three years in a row of revenue and EBIT (or profit before tax), tax rate, net income of the shareholders, equity, share count, base rate, a significant own beta (t of at least 2). Optional inputs that are missing are named with their effect. Conventions (growth deduction 1 %, payout 50 % in the terminal phase, middle of the FAUB range) are stated in the report.

**Differences from the workbench value.** Base rate from the stored yield curve (30-year rate held), own beta instead of a peer median, finance result held at the last reported level, no interest on accumulating cash (the surplus is attributed to the owners), compounding from the fiscal year end to the valuation date.

**Scenarios.** Growth: company guidance, else stored consensus, else own history (quartiles of yearly rates). Margin and investment: quartiles of own history. Capitalisation rate: beta plus or minus one adjusted standard error. Probabilities only from the user.

**Worker.** Compose profile `report`. The parent waits with LISTEN; Chromium and the report code live in a child that exits 120 s after the last report. Image: `opencompanyfacts-jsrender:dev` (already built; a second browser image would cost another 0.8 GB).

**Why Chromium.** It is already on the instance, prints SVG charts and web fonts, and needs one pass because pages have a fixed size and the page numbers are known beforehand. A pure Python renderer would add another large dependency to the API image.

**Pictures.** Commons API with the licence filter CC0, public domain, CC BY, CC BY-SA; only files rated quality or featured; no people, logos, maps or restricted files. robots.txt of Commons disallows `/w/` for crawlers; the API is used under its own API etiquette (one request at a time, maxlag, about a hundred requests per week at most), as `app.wikidata_enrich` already does. Set REPORT_PICTURES_DIR to an empty folder to use own artwork only.

**AI cost** (`app/ai/cost.py`): profiles `standard`, `ausgewogen`, `sparsam`; hard budget per report in USD; answers cached by evidence hash; batch option; model per step. The default model is unchanged. Web research (`app/ai/webresearch.py`) is off unless WEB_RESEARCH=1.
