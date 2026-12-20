# Decision support (AI-DSS) after Röser (2026)

Source: A. M. Röser, *AI-based Decision Support for Optimizing Single-Stock Investment Decisions*, doctoral dissertation, University of Sopron, 2026, https://doi.org/10.13147/SOE.2026.17. The dissertation's four-layer system is rebuilt on Open Company Facts' open data. Code: `app/dss/` and `app/routers/dss.py`. Web: `/profile` and the company tab **Decision support** (`/companies/<slug>/decision`). MCP: tool `decision_support`. Tests: `tests/api/test_dss.py` (26, with numbers checked by hand) and `web/tests/dss.spec.ts` (4, with axe).

This is a teaching tool. It gives no investment advice and is not a MiFID II suitability assessment. The UI, the API and the report all say so.

## Mapping: dissertation section to module

| dissertation | what | Open Company Facts |
| --- | --- | --- |
| 3.2.1 input layer | 5 risk-tolerance and 5 risk-willingness questions, answers s ∈ {1, 3, 5}, S_d = Σ s ∈ {5…25}; averse ≤ 12 < neutral ≤ 18 < seeking; P = min(C(S_t), C(S_w)) | `profile.py` (reference) and `web/src/lib/dss-api.ts` (browser). Question wording is our own. Answers stay in the URL (`?t=hmlhx&w=…`) and in localStorage; the server stores nothing |
| 3.2.2 / 4.1.1 data analysis layer | LSEG, SERP API, Reddit, company websites | standardised financials and scores, our annual-report chunks, the opt-in price provider (`app/prices`), World Bank Pink Sheet and ECB FX ('s `macro_series`, or our own cache `data/reference/dss/`), news headlines; Reddit only as an opt-in |
| 4.2.2 EGARCH VaR | EGARCH(1,1,1), VaR 95/99/99.9 %, comparison with parametric VaR, backtest | `risk.py`: Student-t EGARCH (arch 8.0.0); out-of-sample backtest over the last 250 days with Kupiec POF and Christoffersen tests; 252-day volatility, Sharpe, Sortino, maximum drawdown, volume variation |
| 4.2.3 sentiment (FinBERT) | FinBERT on Reddit and news, 7-day weighted | `sentiment.py`: our headline lexicon by default; FinBERT opt-in (`DSS_FINBERT=1`); weight 0.5^(age / 3 days) |
| 4.2.4 strategy and risk-management analysis | RAG on annual reports plus regression of the share on commodity and FX prices; a significant link means a possibly uncovered risk | `hedging.py`: regex retrieval of hedging passages (English and German) quoted with filing and page; monthly log returns, Pearson r, single and multiple OLS (statsmodels); flag at p < 0.05; the dissertation's caveat is shown next to the results |
| 3.2.3 scoring layer | six categories scored 0–100, total = Σ w_k S_k, weights depend on P | `scoring.py` (criteria below) |
| 3.2.4 output layer | one agent per category, LLM report as PDF | `report.py`: deterministic category outputs O_k with sources; `llm.py`: optional summary (claude-opus-5-5) citing evidence ids; printable report via print CSS |

## Scoring criteria (our choices; the dissertation does not publish them)

Every score reads "higher = more favourable for a cautious investor". `lin(x, a, b)` maps x = a to 0 and x = b to 100 and is clipped.

| category | criteria (weight inside the category) |
| --- | --- |
| fundamentals | quality score 0–100 (0.5), Piotroski F/9 (0.3), Altman zone: safe 100, grey 50, distress 0 (0.2); −15 if Beneish flags "possible manipulator" |
| risk | lin(volatility, 60 %, 15 %), lin(EGARCH VaR 99 %, 8 %, 2 %), lin(max drawdown, 70 %, 20 %), equal weights; −10 if Kupiec rejects at 5 % |
| performance | lin(Sharpe, −0.5, 1.5) (0.5), lin(Sortino, −0.5, 2) (0.25), lin(12-month return, −30 %, +30 %) (0.25) |
| hedging | 100 − 30 per factor with a significant link |
| sentiment | 50 + 50 × weighted mean score (−1…1); low-confidence note below 3 headlines |
| ESG | coverage of 8 core metrics (0.4), lin(Δ scope 1+2 emissions, +10 %, −10 %) (0.4), renewable energy share in % (0.2) |

Weights by profile:

| profile | fundamentals | risk | performance | hedging | sentiment | ESG |
| --- | --- | --- | --- | --- | --- | --- |
| averse | 25 % | 30 % | 10 % | 15 % | 5 % | 15 % |
| neutral | 25 % | 20 % | 20 % | 15 % | 10 % | 10 % |
| seeking | 25 % | 10 % | 30 % | 10 % | 15 % | 10 % |

Categories without data are left out and the other weights are rescaled; the response names what was left out. Bands: strong ≥ 70, moderate ≥ 50, weak below 50.

The **risk fit** compares the share's volatility class with P: ≤ 20 % is averse, ≤ 35 % neutral, above that seeking. The share fits when its class is not riskier than P.

## API

- `GET /v1/decision-support/questionnaire`: questions and thresholds.
- `POST /v1/decision-support/profile` `{tolerance: [5 answers], willingness: [5 answers]}`: stateless scoring.
- `GET /v1/companies/{key}/decision-support?profile=averse|neutral|seeking&llm=false`: total, risk fit, categories with criteria, outputs O_k, EGARCH, backtest series, hedging (exposures, quotes, regression), sentiment, method (citation, weights, risk-free rate), disclaimer. The analysis that does not depend on the profile is cached in memory for an hour per company.

## Example results (dev DB, 2026-11-07)

| company | total (averse) | risk fit | notes |
| --- | --- | --- | --- |
| Mercedes-Benz Group | 50.6 moderate | no (neutral class, 26 % volatility) | EGARCH VaR 99 % = 5.4 %; backtest 2 exceedances vs 2.5 expected (parametric: 6). Copper flagged as possibly uncovered |
| BASF | 58.2 moderate | no (neutral) | European natural gas r = −0.41, p = 0.001: flagged. The report names no commodity twice in hedging passages, so industry defaults were used |
| Apple | 74.0 strong | no (neutral) | no annual-report text in this instance, so hedging was not scored |

Most companies have no sentiment yet: there are only 68 headlines in the instance.

## Opt-in parts and limits

- **Prices**: these come from the operator's opt-in provider. Without them there are no risk or performance scores, and no hedging regression.
- **LLM summary**: needs `ANTHROPIC_API_KEY` and the `anthropic` package (not in requirements). It sits behind `app/dss/llm.py:synthesise`, which can be switched to 's `app.ai.complete`.
- **FinBERT**: `DSS_FINBERT=1` plus `transformers`. The model licence is CC BY-NC-SA 4.0 (non-commercial).
- **Reddit**: `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET` and optionally `REDDIT_USER_AGENT`, under Reddit's Data API terms. Titles are fetched on request and never stored.
- **Retrieval**: keyword regex over the latest annual report, not a vector search or knowledge graph. Commodity prices are monthly averages, so short-term hedging effects are invisible.
- **Shareholder structure and analyst ratings** (report sections 5 and 7 of the dissertation) are not part of this tab. Shareholder data is in the Ownership tab; there is no open source for analyst ratings.
