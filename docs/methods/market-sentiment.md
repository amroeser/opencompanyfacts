# Market sentiment, futures positioning, prediction markets and crypto

Three additions to the market pages, each computed from data that OCF loads by rule (no hand-kept lists) and each
shown with its source. None of them is a forecast or advice.

## Market sentiment index ("Markt-Stimmung")

A transparent index from 0 (very pessimistic) to 100 (very optimistic) for the United States, Germany and the euro
area, computed every trading day after the prices (`app/market_sentiment`, worker job `market_sentiment` in the
prices slot). It is OCF's own construction; it does not use or imitate any commercial "fear and greed" index, and it
does not use survey data.

### Components

| Key | Raw value per trading day | Direction |
|---|---|---|
| `breadth` | share of the region's index members closing above their 50-day average | high = optimistic |
| `highs_lows` | (new 52-week highs - new 52-week lows) / members with 52 weeks of closes | high = optimistic |
| `momentum` | benchmark / its 125-day average - 1 | high = optimistic |
| `volatility` | realised volatility of the benchmark over 20 trading days, annualised | inverted: calm = optimistic |
| `safe_haven` | 20-day return of the benchmark minus the 20-day return of a 10-year government bond (duration 8: -8 x yield change) | high = optimistic |
| `news` | mean headline sentiment (`news_sentiment`) of the region's companies over 7 days, at least 20 headlines; a headline counts for the trading day whose close can reflect it (after the close of the region's exchange, on weekends and holidays: the next trading day; `app/news_sessions.py`) | high = optimistic |
| `positioning` | CFTC: speculators' net position in US equity index futures as a share of open interest (US only), dated on the day of publication (Friday; the next business day, usually Monday, when a US federal holiday falls in that week) | high = optimistic |

**Universe.** The members of the region's indices (`indices.region`): US = S&P 500, Nasdaq-100, Dow Jones; DE = DAX,
MDAX, SDAX, TecDAX; EU = the euro-area indices (EURO STOXX 50, STOXX Europe 50, DAX family, CAC 40, AEX, IBEX 35,
FTSE MIB). Closes are adjusted closes where the provider gives them, each company's from its own price provider only
(`price_symbols`), as in the market overview.

**Benchmark.** The region's index level (`index_levels`: SPX, DAX, SX5E) when at least a year of levels is stored,
otherwise an equal-weighted composite of the members' daily returns (each return capped at +-50 %).

**Breadth and highs/lows** are computed one way over the whole history: from `market_breadth` (the market overview, same
definitions) only when that table covers the loaded history from its start, otherwise from the members' `price_bars` on
every day. The two are never spliced together, so no level shift appears where the table's history begins. The API
names the source used (`sources`).

**Bonds.** 10-year par yield of the US Treasury (`ust_par`), the Bundesbank curve (`bbk_bund`) for Germany, the ECB
AAA curve (`ecb_aaa`, else `bbk_bund`) for the euro area.

### From components to the score

1. Each component becomes the **percentile** of today's value among the region's own values of the previous three years
   (756 trading days; at least 250, for news at least 60), the day itself excluded, ties counted half. 50 means "as usual
   for this market". Volatility is inverted (100 - percentile).
2. The **score** is the plain mean of the component percentiles available that day, with at least three components.
   Equal weights: no component is judged more important than another.
3. **Bands:** 0-20 very pessimistic, 20-40 pessimistic, 40-60 neutral, 60-80 optimistic, 80-100 very optimistic. The
   web page shows the number and the band in words, never colour alone.

The whole history is recomputed on every run from the stored data, so a late price correction changes the history too.

### Limits

Percentiles describe how unusual a value is for the region, not whether it is high in absolute terms. The composite
benchmark is equal-weighted and differs from the capitalisation-weighted index. Headline sentiment is a word count
(lexicon), not a reading of the article. CFTC positions exist only for US equity index futures, so DE and EU have six
components at most.

## CFTC Commitments of Traders

Weekly positions of the US futures markets (legacy report, futures only), published by the CFTC on Fridays 15:30 Eastern
time with Tuesday's positions; public domain. Source: Socrata dataset `6dca-aqww` on publicreporting.cftc.gov (robots.txt
allows `/resource/`, Crawl-delay 1 s; OCF waits at least 5 s between requests). Job `cot` (`app/market_sentiment/cot.py`),
Fridays 21:45 UTC; a report delayed by a holiday is caught up the next week.

Contracts by rule: on the latest report date, the largest contracts by open interest of each commodity subgroup (six in
stock indices, two in interest rates and currencies, one elsewhere), without total-return, dividend and micro futures.
For S&P 500, Nasdaq-100 and DJIA the CFTC's "Consolidated" rows are used (they combine E-mini and micro contracts and are
the rows that carry the subgroup). Speculators = non-commercial traders; net = long - short; the API gives the net
position, its share of open interest, the change against the week before and the percentile among the previous three
years of weekly reports.

## Prediction markets

Markets of Polymarket (Gamma API) and Kalshi (public market data API) that concern a company or the macro picture
(`app/prediction_markets`, job twice a day). A probability is the price of a contract that pays 1 if the event happens:
a market price, not a forecast of OCF.

* **Terms and robots.txt** (checked 2026-12-13): gamma-api.polymarket.com and api.elections.kalshi.com answer /robots.txt
  with 404, so every path is allowed; both APIs are documented for programs and need no key for market data. Requests
  go through `app.regulation.fetch.get` (robots.txt, 5 s between requests, backoff). Not exported; each market links to
  its page at the source.
* **Themes** come from the source's own tags (Polymarket tag slugs, Kalshi series tags), confirmed by the title:
  interest rates and central banks, inflation, growth and recession, tariffs and trade, national elections (only votes
  with at least 1 million USD traded; candidacies, nominations and primaries are left out). Kalshi series that run
  daily or weekly (price ladders) are skipped; at most 150 series per run.
* **Companies**: a company name in the market's own question, by the name rules of the news job (legal form stripped,
  names another company shares are dropped, words that name a theme such as "Fed" never count), written with a capital
  letter; the longest name wins ("Siemens Energy" over "Siemens"); two different companies in one title -> no match; a
  one-word name that the titles of the run also use as a lower-case word ("next") never counts. Candidates: companies
  in an index or with a market capitalisation.
* Binary yes/no contracts only. Markets with less than `PREDICTION_MIN_VOLUME` (10,000 USD; Kalshi: contracts of 1 USD)
  are stored but not listed. One reading per market and UTC day builds the history.

## Crypto

* **Assets:** the `CRYPTO_TOP_N` (10) largest by market capitalisation at CoinPaprika, read on every run. Left out by
  rule: stablecoins (price within 3 % of 1 USD and less than 3 % change over 30 days) and copies of a larger tracked
  asset (wrapped or staked: price within 2 % and the same 30-day change within 2 points).
* **Closes:** CoinPaprika's free plan (no key, a year of daily history, about 20,000 calls a month, attribution
  "Data: CoinPaprika" required); CoinGecko as fallback only with a demo key and only after the operator records a
  decision on its robots.txt, which disallows /api/v3. The close of a UTC day is the price at 00:00 UTC of the next day;
  the calendar is XCRY (every day a session). Not exported.
* **Holdings of companies** (`company_crypto_holdings`): SEC XBRL frames of ASU 2023-08 (CryptoAssetFairValue, or its
  current and noncurrent parts, and CryptoAssetCost) for the last eight quarters, all filers in one request per concept
  and quarter; brokers (SIC 6211) and platform operators that tag a safeguarding asset for customers' crypto are flagged,
  because their value may include customers' assets, and the ranking leaves them out. In addition, holding sentences in
  report text ("we held approximately 640,031 bitcoins", "hielt die Gesellschaft ... 1.200 Bitcoin") for bitcoin and
  ether: the reporting entity as the holder ("we", "the Company", "the Trust"), a holding verb before the number, at
  most 21 million BTC; when one report gives several quantities only the one in the sentence that names the
  balance-sheet date; dated by the date the sentence states (an update after the year end keeps its date, a sentence
  about an old year is skipped). Value now = units x latest close where units are stated, else the
  reported fair value; share of market capitalisation and mNAV (market cap / crypto value) at the ECB reference rate;
  sensitivity = change of that share for a 10 % move in the crypto price.

## API

    GET /v1/market/sentiment?region=US|DE|EU          score, band, components (raw, percentile), sources, method
    GET /v1/market/sentiment/history?region=&from=&components=true
    GET /v1/market/cot?category=equity_index|rates|fx|energy|metals|agriculture
    GET /v1/market/cot/{code}/history
    GET /v1/prediction-markets?theme=&company=&source=&include_closed=
    GET /v1/prediction-markets/themes
    GET /v1/prediction-markets/{id}/history
    GET /v1/companies/{key}/prediction-markets
    GET /v1/crypto/assets, /v1/crypto/assets/{id}/prices?from=
    GET /v1/crypto/holders?asset=&include_platforms=
    GET /v1/companies/{key}/crypto-holdings
