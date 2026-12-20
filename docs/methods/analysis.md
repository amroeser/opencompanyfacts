# Analysis engine: cash-flow analysis and DCF valuation

For students: every number comes from a filing (with filing id, XBRL concept or PDF page), and every assumption names its source and can be changed. Code: `app/analysis/` (pure functions in `cashflow.py` and `dcf.py`, database loaders in `loaders.py`, reference data in `reference.py`). The functions are unit-tested in `tests/api/test_analysis.py` against hand-checked numbers.

## Where to use it

| place | how |
| --- | --- |
| Web | company page → tab **Analysis** (`/companies/<slug>/analysis`). Assumptions are in the URL (`g`, `m`, `tg`, `wacc`, `years`, `nd`, `s`), so a link reproduces a valuation exactly |
| API | `GET/POST /v1/companies/{id}/analysis/cashflow`, `GET/POST /v1/companies/{id}/analysis/dcf` (override any assumption in the query string or POST body; invalid combinations such as WACC ≤ g return 422), `GET /v1/reference/rates`, `GET /v1/reference/industries` |
| MCP | tools `analyse_cash_flows` and `value_company_dcf` (an AI assistant can run and explain a valuation with citations) |

## Cash-flow analysis (per fiscal year, oldest first)

| metric | formula |
| --- | --- |
| cash conversion | operating cash flow / net income |
| capex | capex + capex on intangibles (or reported total) |
| free cash flow (FCF) | operating cash flow − capex |
| FCF margin | FCF / revenue |
| capex / D&A | capex / depreciation and amortisation |
| accruals ratio (Sloan 1996, cash-flow version) | (net income − operating cash flow) / average total assets |
| operating net working capital | inventories + trade receivables + contract assets − trade payables − contract liabilities |
| Δ NWC | NWC(t) − NWC(t−1) |
| ROIC (approx.) | EBIT × (1 − tax rate) / average invested capital, invested capital = equity + debt − cash |

A missing input gives `null` with a reason, never 0. Flags mark, for example, cash conversion persistently below 1 or a high accruals ratio.

## DCF valuation (free cash flow to the firm, FCFF)

- Revenue grows by g, which fades linearly from the starting growth to terminal growth over the forecast horizon (5–10 years).
- EBIT margin moves linearly from today's margin to the target margin.
- NOPAT = EBIT × (1 − tax rate).
- Reinvestment = capex − D&A + Δ NWC. Each is a share of revenue taken from the company's history.
- FCFF = NOPAT − reinvestment. Discounting uses the mid-year convention by default.
- Terminal value: by default Gordon growth with the value-driver formula, FCFF(N+1) = NOPAT(N+1) × (1 − g / RONIC). RONIC defaults to WACC, i.e. no excess returns forever. Alternative: an exit multiple on EBITDA.
- Enterprise value = Σ PV(FCFF) + PV(terminal value).
- Equity value = EV − net debt − minorities (− pensions, optional). Per share = equity value / diluted shares.
- WACC:
  - levered beta = unlevered beta × (1 + (1 − t) × D/E) (Hamada)
  - cost of equity = r_f + β × ERP (CAPM)
  - cost of debt = r_f + credit spread, after tax
  - WACC = E/(D+E) × k_e + D/(D+E) × k_d × (1 − t)
- Output:
  - base case and 3 scenarios (bear, base, bull)
  - sensitivity grid WACC × terminal growth (9 × 5)
  - football field, bridge (waterfall) and the full calculation trace with sources

## Reference data (fetched politely, cached in `data/reference/`, cited in every response)

| input | source |
| --- | --- |
| EUR risk-free rate | European Central Bank (ECB), euro-area AAA government yield curve, 10-year spot rate (series `YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y`) |
| USD risk-free rate | U.S. Department of the Treasury, daily par yield curve, 10-year |
| equity risk premium and marginal tax rate per country | Aswath Damodaran (NYU Stern), "Country Default Spreads and Risk Premiums" |
| industry unlevered betas | Damodaran, "Betas by Sector (US)", used as a proxy for European firms |

Damodaran's pages state no explicit licence. The data are posted publicly for teaching and valuation practice, so we cite them and never redistribute them in our exports.

## Limits (read before using a result)

- **Market prices are optional.** Without a usable price (no opt-in provider, no price entered, an ADR, or a failed plausibility check), market cap and market D/E are unavailable; WACC weights use book values or a target D/E, and the response says so. With a price, see "Prices" below.
- **Price and share count must describe the same share.** A split after the last fiscal year, a preferred or secondary share class as the listed symbol, or a share count in thousands makes price × shares wrong by orders of magnitude. Such prices are rejected (P/E outside 2–1000, price / diluted EPS outside 2–1000, P/S outside 0.01–200, P/B outside 0.02–500) and never used for weights or multiples; a price the user enters is always used as given.
- **Banks and insurers:** an FCFF DCF is not meaningful for them. The API warns, and a dividend-discount or excess-return model would be needed.
- **Missing balance-sheet inputs:** if a company's data lack debt or share count (e.g. Siemens from PDF extraction), only enterprise value is computed. Net debt, equity value and per-share value stay empty with a note to enter them manually; they are never guessed.
- Industry betas are US-based proxies. The engine is for teaching; it gives no investment advice.

## Fair value

The Analysis tab opens with an interactive chart of **fair value over time**. Code: `app/analysis/fair_value.py`, `app/analysis/prices.py`, `web/src/components/of/fair-value-chart.tsx`, `web/src/components/of/fair-value-section.tsx`. Tests: `tests/api/test_fair_value.py` and `web/tests/fairvalue.spec.ts`.

### Point-in-time history

`GET /v1/companies/{id}/analysis/fair-value-history?points=10&terminal_growth=&margin_target=&wacc=&years=`

For every fiscal year Y, the DCF is recomputed as it could have been done on the day Y's annual report was published (the point's date):

| input | as of the point's date |
| --- | --- |
| figures | only values whose source filing was released on or before that day. A value restated later is used in the version known then: `financial_values` keeps superseded rows, and their filings' release dates decide |
| risk-free rate | the official 10-year rate observed that day: ECB euro area AAA spot curve for EUR, U.S. Treasury par curve for USD. Daily history is cached in `data/reference/` (`reference.risk_free_at`) |
| default rules | the same as today's DCF (`loaders.build_inputs`) with base year Y. Terminal growth defaults to min(2%, risk-free), so years with negative euro rates get a low terminal growth |
| held constant | equity risk premium and industry beta: today's Damodaran values. Historical archives are not wired, and the response says so |

Every point shows bear, base and bull values, the inputs (growth, margins, terminal growth, WACC, risk-free rate with its observation date), the share count used and the source filing.

Points the chart does **not** plot (they still appear in the data table, with the reason):

- **back-filled years:** first published more than 400 days after their period end, i.e. known only as a comparative in a later report. Example: ASML FY2019 and FY2020, which come only from the 2021 ESEF report.
- **different basis:** points valued as equity or enterprise value when the rest of the series is per share.

**Share splits:** a share-count jump between consecutive years that matches a common split ratio (±6%), e.g. Apple's 4-for-1 in 2020, is reported in `splits`. Earlier per-share values are divided by the factor so the line compares like with like. The original values stay in `*_reported_basis`.

Overrides (terminal growth, target margin, WACC, years) apply to every point. Dragging a handle in the chart therefore moves the whole history, which shows how one assumption would have changed every past valuation.

### Reverse DCF

`GET /v1/companies/{id}/analysis/reverse-dcf?price=` (or `POST` with `{price | market_cap, solve_for, overrides}`)

Which assumption justifies a price, with every other input unchanged? Bisection on:

- the starting revenue growth (bounded −30% … 60%; it fades to terminal growth as in the model), or
- the target EBIT margin (bounded −20% … 70%).

If the price is outside what the bounded interval can produce, the response reports the bound and says so; it never forces a number. The API returns 422 when net debt is unknown or, for a price per share, when no share count is reported (a market capitalisation is accepted instead).

### Prices

Precedence: a price the user enters (URL parameter `p`, query/body `price`, pasted `date,price` history) > the latest **stored** close > none. Stored prices exist only when the instance operator enabled a price provider (`PRICES_PROVIDER=yfinance`, personal and educational use) and ran `python -m app.prices`; they are never exported (`price_bars`, `price_symbols` and the derived `market_metrics` are in `EXCLUDED_TABLES`). `GET …/analysis/dcf?use_market=false` reproduces the book-value valuation.

Code: `app/analysis/prices.py` (`StoredPrices`, `market_snapshot`, `fx_factor`, `implausible_market_cap`; `ManualPrices` for pasted series).

| step | rule |
| --- | --- |
| currency | London quotes in pence (`GBp`) are divided by 100. A close in another currency than the reporting currency is converted with ECB euro reference rates, cross rate via EUR (latest observation on or before the price date). Without a rate the price is not used |
| ADRs | a US listing (Yahoo symbol without exchange suffix) of a company that reports in another currency is treated as a depositary receipt: one ADR can stand for several ordinary shares, the ratio is not in our data, so the price is not used. The user can enter the home-market price |
| DCF | market cap = latest close × shares (outstanding, else diluted weighted average of the base year). D/E for the WACC = book debt / market cap (flagged `kind: market` in `assumptions.debt_to_equity`); the response gets a `market` block: price, date, source, market cap, market EV (market cap + net debt + minorities), upside = model value per share / price − 1, market P/E, P/B, EV/EBITDA, EV/revenue and FCF yield |
| reverse DCF | without `price` and `market_cap` the latest stored close is used (`price_source` says so); a price that is tested also sets the market-value weights |
| fair value history | `stored_prices`: weekly closes in the reporting currency from the first point on; close is split-adjusted by the provider but not dividend-adjusted, so it compares with per-share values. The chart draws it as a dotted line, and the price compared with today's value defaults to the latest close |
| screener | `python -m app.prices.market_job` (run at the end of `python -m app.prices`) stores market cap, P/E, P/B, EV, EV/EBITDA, dividend yield and FCF yield per company in `market_metrics`, attached to the latest fiscal year; the screener offers them as `mkt_*` metrics |
| company overview | `GET /v1/companies/{id}/market` converts the close the same way before computing multiples |

Not changed on purpose: the Altman Z-score keeps the book-value variants. Scores are stored in `company_metrics`, which is part of the open export, and a market-value Z would carry price-derived values into it.
