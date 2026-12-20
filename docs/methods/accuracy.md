# Track record: consensus, guidance and own signals

How often were the forecasts right that this instance shows? The track record (`app/accuracy`, job `accuracy`, daily
09:40 UTC after the guidance job) checks three kinds of forecast against what happened. The rule of every check is
fixed before the outcome is known, every case that cannot be checked fairly is **void** (neither a hit nor a miss, and
counted separately), and a share is only published from **30 resolved cases** on, with a 95 % Wilson score interval.
Below that the page and the API show the counts only.

    python -m app.accuracy                         # everything: consensus, guidance, signals, monthly DSS, resolve
    python -m app.accuracy consensus --company sap # one step, one company
    make accuracy                                  # through the worker, as scheduled

API: `GET /v1/accuracy` (filters `origin`, `index`, `sector`), `GET /v1/accuracy/breakdown` (`kind` consensus |
guidance | signals, `by` company | index | sector | metric), `GET /v1/companies/{key}/accuracy`. Web: `/accuracy`
("Track record" / "Treffsicherheit") and the "Consensus surprises" tile on the company overview.

## Consensus against the reported figure

Input: the consensus the companies compile from their analysts and publish on their IR pages (`consensus_snapshots`,
`consensus_values`, app/consensus). For every value of a metric with a reported line item (revenue, EBIT, EBITDA, net
income, EPS, DPS, capex, free cash flow, net debt):

* **Actual** is the value of the period as it was **first published**: the earliest filing among all versions in
  `financial_values` (current and superseded, ADR-0011), not a later restatement. The consensus forecast what the
  company was about to report.
* A consensus dated on or after the release of that filing is no forecast and is left out. A snapshot without its own
  date counts on the day this instance retrieved it.
* **Scale**: from the unit or the bracket in the label ("EUR m", "Revenue (£m)", "Mio. €", pence or cents per share);
  without one, the power of 1,000 that brings the consensus within a factor of 10 of the latest full-year figure
  published **on or before the consensus date** (no look-ahead). EPS of a company reporting in GBP that is about 100
  times the reported EPS is read as pence.
* **Surprise** = (actual − consensus mean) / |consensus mean|; **absolute error** = |actual − consensus|;
  **absolute % error** = |actual − consensus| / |actual|.
* **Direction**: in line within ±1 % of the consensus, else beat / miss for metrics where more is better (revenue,
  profits, EPS, DPS, free cash flow) and above / below for capex and net debt.
* Of several snapshots before one report, the **latest** counts in the aggregates (`last_before_report`), so a company
  that publishes its consensus every month does not weigh more than one that publishes it once.
* `recorded_before_report` says whether this instance had the snapshot before the report came out (a live record) or
  read it later from the issuer's archive.

Void, with the reason stored: adjusted, underlying, organic or "before special items" measures (they cannot be
recomputed from reported statements); rows that count analysts; units that are not money ("m unit cases", %); a
currency other than the reported one; no unit and no earlier figure; a consensus that differs from the reported figure
by more than a factor of 5 (another definition or an unstated unit); no reported figure by the end of the following
calendar year. Pending: the period has not been reported yet.

## Guidance

Each outlook statement (`guidance_statements`, app/guidance) is checked by `app.guidance.evaluate` with the rule shown
on the company's outlook page (range with rounding tolerance, point ± 5 %, direction against the prior year; organic,
adjusted, segment and several-metric sentences are not checkable). The track record adds one rule: a statement
published **on or after** the release of the figures it describes is a description, not guidance, and is void. Shares:
"met" (within the range or point) and "met or beaten" (for measures where more is better).

## Own signals

Rules (version `v1`; a changed rule gets a new version, rows of the old one keep their text):

| Signal | Recorded when | Expectation |
|---|---|---|
| `fair_value_under` | point-in-time DCF value per share (base case, app.analysis.fair_value) ≥ 1.25 × the first close after the annual report | beats its benchmark index |
| `fair_value_over` | fair value ≤ 0.75 × that close | trails its benchmark |
| `piotroski_high` | Piotroski F 8 or 9, at least 8 of 9 signals computable, from the figures published by the report date | beats |
| `piotroski_low` | F 0 to 2 (same inputs) | trails |
| `dss_strong` | decision-support total (neutral profile, app.dss) ≥ 70 on the monthly run | beats |
| `dss_weak` | total < 50 | trails |

Each signal is checked after **6 and 12 months**: excess return = return of the share − return of its benchmark index
between the first close after the signal day and the last close on or before the due day (at most 7 days old).
**Yes** when the excess return is above 0 for "beats" (below 0 for "trails"), else **no**. Benchmark: the company's
highest-ranked index with stored levels, else the main index of the country whose exchange its prices come from (a
Cayman company quoted in Hong Kong is measured against the Hang Seng), else the main index of its own country, else the
European one (the same rule as the price moves, `app.price_moves.benchmark_for`); the index closes come from the best
provider that has them (`app.indices.levels_by_date`). Against the performance indices DAX, MDAX, SDAX and TecDAX the
share's return includes dividends (adjusted close); the other indices are price indices, so the share's price return
is used.

**Void**: no close after the signal day, no close near the due day (delisted, suspended, data gap) or no benchmark
level, once the due day is 60 days past; until then the row stays open. Voids for missing data are checked again on
every run with the same rule (a benchmark loaded later still settles them).

**Origin.** A row recorded within 7 days of its signal day is **live**: the rule was applied before the outcome could
be known. Fair value and Piotroski signals of earlier report dates are **reconstructed** from point-in-time data (only
figures published by that day, ADR-0011): a backtest. Reconstructed records have known biases and are kept apart in
every aggregate: survivorship (only companies that still have a price symbol), today's index membership as benchmark,
and today's equity risk premium and industry beta in the fair value. Decision-support signals are only ever live,
because the risk, sentiment and ESG inputs of the past are not stored.

A signal row is never rewritten once recorded (`insert … on conflict do nothing`): only its outcome fields are filled in.
Companies whose figures did not change since the last run are skipped (`accuracy_company_state.versions_print`); the
run has a time budget (`--max-minutes`, 40 in the worker) and takes companies never done first, then index members.

## Aggregates

* Share and interval: Wilson score interval at 95 % (z = 1.96). No share, median or mean below **30** resolved cases;
  the counts are always shown. The share of voids is published next to the hits.
* Groups: per metric (consensus, guidance), per rule × horizon × origin (signals), and by company, index (current
  members; a company in several indices counts in each) or OICS sector (first segment of the code).

## Tables

| Table | One row per | Exported |
|---|---|---|
| `accuracy_consensus` | consensus value (snapshot × label × fiscal year × period) | no (issuers' consensus values) |
| `accuracy_guidance` | guidance statement | yes |
| `accuracy_signals` | signal × company × signal day × horizon × rule version | no (returns from provider prices) |
| `accuracy_company_state` | company: last run, latest fair value margin and decision-support total (read by the release gate) | no (state) |

Migration: `app/migrations/0097_accuracy_track_record.sql`.

## Limits

* The consensus is compiled by the companies themselves, from analysts they choose; it is not an independent consensus.
* Consensus fiscal years are taken as the issuer labels them; a company with a fiscal year that does not end in
  December can label a year differently from its filings (the factor-5 rule voids the clear cases).
* Few companies publish a consensus, so most groups stay below 30 cases for a long time: the page then shows counts.
* A track record is a description of the past, for research and teaching; it is not investment advice.
