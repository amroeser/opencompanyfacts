# Scores, screener, industry peers, KPI history

Built from our own standardised annual figures (`financial_values`, fiscal period FY), with the ratios of `app/financials/ratios.py`. Every score keeps a full trace: each signal or variable, its inputs, and the source filing. Code: `app/scores/` (pure models in `models.py`, runner in `run.py`). Run `python -m app.scores [--company <slug>]` after every financials update. Tests: `tests/api/test_scores.py`, all with hand-checked numbers.

Storage (migration `0013_scores.sql`):
- `company_scores`: score, value, zone, model, number of inputs, applicability and a `details` JSON trace.
- `company_metrics`: one row per company, year and metric (line items, ratios and scores) for the screener.
- view `company_latest_fy`: the latest fiscal year per company.

## Piotroski F-Score (Piotroski 2000)

The score has 9 binary signals, one point each. ROA uses beginning-of-year total assets.

| signal | passes when |
| --- | --- |
| roa_positive | net income / total assets (start of year) > 0 |
| cfo_positive | operating cash flow > 0 |
| roa_improving | ROA higher than in the prior year |
| accruals | operating cash flow / total assets > ROA |
| leverage_falling | long-term borrowings (or total debt) / total assets lower than in the prior year |
| liquidity_improving | current ratio higher than in the prior year |
| no_dilution | weighted basic shares (or shares outstanding) not higher than in the prior year (0.1 % tolerance) |
| margin_improving | gross margin higher than in the prior year (gross profit, else revenue − cost of sales) |
| turnover_improving | revenue / total assets (start of year) higher than in the prior year |

A score is published only when at least 7 of the 9 signals are computable. Zones: 7–9 strong, 4–6 average, 0–3 weak.

## Altman Z-Score (book-value variants, because there are no market prices)

The variables:

| variable | definition |
| --- | --- |
| X1 | working capital / total assets |
| X2 | retained earnings / total assets |
| X3 | EBIT / total assets |
| X4 | book equity / total liabilities |
| X5 | revenue / total assets |

- **Z′ (manufacturing):** 0.717 X1 + 0.847 X2 + 3.107 X3 + 0.420 X4 + 0.998 X5. Zones: below 1.23 distress, 1.23–2.9 grey, above 2.9 safe.
- **Z″ (non-manufacturing):** 6.56 X1 + 3.26 X2 + 6.72 X3 + 1.05 X4. Zones: below 1.1 distress, 1.1–2.6 grey, above 2.6 safe.
- **Manufacturing:** SIC 2000–3999 for US filers. Otherwise keywords in the industry label, e.g. automotive, chemical, semiconductor, machinery or pharmaceutical.
- **Banks and insurers:** marked as not applicable. They are detected by SIC 6000–6799 (real estate 65xx excluded), by industry words, or by bank or insurer line items.

## Beneish M-Score (8 variables, Beneish 1999), shown only when all inputs exist

M = −4.84 + 0.920 DSRI + 0.528 GMI + 0.404 AQI + 0.892 SGI + 0.115 DEPI − 0.172 SGAI + 4.679 TATA − 0.327 LVGI.

An M above −1.78 is flagged as "possible manipulator". It is a screening signal only, not proof. Banks and insurers are not scored.

## Open Company Facts quality score (0–100, our own open formula `opencompanyfacts_quality_v1`)

The score has four pillars of 25 points each. Each component is clamped to 0–1, and each pillar is the mean of its components.

| pillar | components |
| --- | --- |
| profitability | ROE / 20 % (average equity); operating margin / 20 % |
| stability | 1 − standard deviation of operating margin over up to 5 years / 10 percentage points; share of years with positive net income (both need 3 or more years) |
| balance sheet | equity ratio / 50 %; 1 − (net debt / EBITDA) / 4 (net cash counts as 1; negative EBITDA with net debt counts as 0) |
| cash conversion | operating cash flow / net income (only when net income is positive, capped at 1); FCF margin / 15 % |

- Missing pillars are left out and the score is rescaled to 100. Such scores are flagged `rescaled`.
- At least 2 pillars are needed.
- Zones: 70 or more high, 40–70 medium, below 40 low.

## API

| route | returns |
| --- | --- |
| `GET /v1/companies/{id}/scores?year=` | current scores with trace, plus the history per score |
| `GET /v1/screener?f=code:op:value…&country=&industry=&has_type=&year=&columns=&sort=&order=&limit≤500&offset` | companies in their latest FY (or `year`) matching every filter. Operators: gt, gte, lt, lte, eq, neq. Invalid codes or filters return 422 |
| `GET /v1/screener/metrics` | catalogue of filterable metrics (line items, ratios, scores) with unit |
| `GET /v1/companies/{id}/peers/industry?basis=auto\|industry\|country` | the same SIC 2-digit group (exact SIC first), else the same industry label (Wikidata), else the same country. Includes the company itself and a key-metric comparison |
| `GET /v1/companies/{id}/kpis/{code}` | annual series (oldest first) with year-over-year change, source filing and page, plus CAGR over 3, 5 and 10 years (needs an exact start-year value; start and end must be positive) |

Amounts are in each company's reporting currency; there is no FX conversion. Ratio and score filters are currency-neutral.

## Web

- `/screener`: condition builder with metric, operator and value; presets (F-Score ≥ 7, Net cash, FCF margin > 10 %, Quality ≥ 80, Altman safe zone); country and industry filters; sortable columns; CSV export. All state is in the URL.
- Company Overview: a "Scores" card with the F-Score and its 9 signals, the Altman zone (or "n/a" for financials), the Beneish M-Score when available, and the quality pillars.
- Peers tab: switch between "By industry" and "By country", with a metric comparison table.
- `/companies/<slug>/kpis/<code>`: history chart (oldest year left), CAGR tiles and a table with source links. It opens from the chart icon next to each line item in the Financials tab.

## Limits

- SIC 2-digit groups are coarse; Apple, for example, shares group 35 with Caterpillar. Exact SIC matches are ranked first.
- Industry labels from Wikidata are free text, so peers by label need an exact label match.
- Scores depend on line-item coverage. Companies from PDF extraction often miss retained earnings or shares, so their Z or F score may be empty. The trace lists what is missing.
- Run `python -m app.scores` after new financials (the worker should call it after `financials`, `financials_pdf` and `us_facts`).
