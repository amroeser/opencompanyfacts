# Roadmap: towards "Bloomberg Terminal level" with open data

Status: 2026-12-01. Scope: equity, credit and macro research on European (German first) and US companies.
This page compares the main Bloomberg Terminal function families with what Open Company Facts holds, names an
open, legally usable source for each gap, and says plainly what cannot be had without a paid licence.

Bloomberg function codes are given only as orientation for readers who know the Terminal (DES, FA, EE, ...).
Open Company Facts is not affiliated with Bloomberg; OpenFIGI identifiers, which Bloomberg dedicates to the
public domain, are the only Bloomberg-originated data used here.

Legend. **Status**: done / partial / missing / impossible (no open source, or licence forbids it).
**Effort**: S (days), M (one to two weeks), L (more). **Priority**: 1 (next) to 3 (later).

## Capability table

| Bloomberg function family | Status here | Open, legally usable source (EU/DE · US) | Effort | Priority |
|---|---|---|---|---|
| Company description, identifiers (DES, ISIN/FIGI/LEI) | done: `app/identifiers.py` (GLEIF ISIN-LEI, OpenFIGI), Wikidata, registers | GLEIF (CC0), OpenFIGI, Wikidata (CC0), Handelsregister/Unternehmensregister (manual only, ADR 0004) · SEC EDGAR | - | - |
| Financial statements, as reported and standardised (FA) | done: ESEF via filings.xbrl.org, SEC XBRL, PDF statements (other agent) | ESEF/filings.xbrl.org, ESAP once open · SEC Financial Statement Data Sets, companyfacts | - | - |
| Segments, guidance, KPIs, red flags | done / in progress (other agents) | issuers' reports | - | - |
| Estimates and consensus (EE, ANR) | partial: company-compiled consensus from IR sites, own estimates | issuers' published consensus only · none open for US | M | 2 |
| Analyst research, ratings and target prices of brokers | impossible | broker research is licensed to clients; republishing is not permitted | - | - |
| Ownership: major holders, funds, insiders (HDS, OWN) | partial: 13F, Form 4, voting-rights notices (other agent) | BaFin voting rights (WpHG §§33 ff.) via issuer notices, ESMA MAR managers' transactions via issuer publications · SEC 13F/13D/G, Form 3/4/5 | M | 2 |
| Short interest (SI) | partial: AMF, FCA archive (other agent) | national net-short publications (Bundesanzeiger for DE is behind terms that forbid scraping), ESMA has no consolidated file · FINRA short interest (twice monthly) | M | 2 |
| Prices, intraday and end-of-day (GP, HP) | partial: opt-in end-of-day (ADR 0006), display only | exchange EOD files are licensed; Deutsche Börse/Xetra real-time and delayed data need a market-data licence · SEC has none | - | impossible for real-time |
| Real-time tick data, order books, TRACE/MiFID post-trade in bulk | impossible | exchange and APA data licences; FINRA TRACE public dissemination has terms against redistribution | - | - |
| **FX spot/reference rates (FXC, WCRS)** | **done (this branch): `app/rates.py`** ECB daily reference rates, ~30 currencies since 1999, cross rates | ECB Data Portal (reuse with attribution) · Fed H.10 (needs FRED key or the Fed DDP; public domain) | S | 1 |
| **Government yield curves (YCRV, GC)** | **done (this branch): `app/rates.py`** ECB AAA and all-issuer spot curves, Bundesbank Bund zero curve, US Treasury par curve | ECB YC, Bundesbank BBSIS, US Treasury · BoE yield curves (Bank of England terms), SNB | S | 1 |
| Swap curves, OIS, money-market fixings | partial: €STR possible, EURIBOR not | ECB €STR (open) · NY Fed SOFR (open); EURIBOR and ICE swap rates need licences (EMMI, ICE) | S | 2 |
| **Issuer debt, bond reference data (DDIS, DES on bonds)** | **done (this branch): `app/instruments.py`** ESMA FIRDS per issuer and GLEIF subsidiaries: ISIN, coupon, maturity, seniority, issued amount, venues; maturity ladder | ESMA FIRDS (attribution), GLEIF level 2 (CC0) · SEC EDGAR indentures/424B prospectuses (text only), FINRA bond reference data (licensed) | M | 1 |
| Bond prices, yields, spreads, CDS | impossible (open) | venue and dealer data are licensed; CDS from ICE/S&P/LSEG only | - | - |
| Credit ratings | impossible except own publications | ESMA CRA register (CEREP) gives rating statistics, not issuer ratings; agencies' terms forbid redistribution; issuers' own statements of their ratings can be cited | S (issuer statements) | 3 |
| Credit fundamentals (leverage, coverage, liquidity) | done: from statements (`app/scores`, `app/analysis`) | own computation | - | - |
| Bank prudential data | done: EBA transparency exercise, FDIC | EBA, ECB supervisory statistics, Pillar 3 reports | - | - |
| Corporate actions: dividends, splits, capital measures (CACS, DVD) | partial: dividends from XBRL (other agent) | issuer ad hoc notices (MAR Art. 17), Bundesanzeiger (terms), ESMA FIRDS new ISINs as a signal for capital measures · SEC 8-K items 3.02/5.03, Form 25 | M | 2 |
| Events calendar: AGMs, results dates (EVTS, ERN) | partial: estimated report dates (`app/calendar`) | issuers' financial calendars (IR pages, already crawled by `app/ingest_ir.py`), AGM invitations (§121 AktG in the Bundesanzeiger) · SEC DEF 14A | M | 2 |
| News (CN, NI) | partial: RSS from issuers and regulators (other agent) | issuer press releases, regulators' RSS, ad hoc notices via issuer sites; commercial wires are licensed | - | - |
| Macro: GDP, CPI, labour, money (ECO, ECST) | done: `app/macro` ECB, Eurostat, World Bank, IMF, BIS, OECD, BLS, Treasury | add Destatis GENESIS (DL-DE BY 2.0), Bundesbank, BEA/Census (public domain); FRED needs a key and some series carry third-party copyright | S-M | 2 |
| Economic release calendar (ECO) | missing | Eurostat release calendar (iCal/API), Destatis, BLS/BEA schedules (public domain) | S | 2 |
| Commodities (CMDTY) | partial: World Bank Pink Sheet monthly | EIA (public domain), ECB energy indices; exchange futures data licensed | S | 3 |
| Indices and constituents (MEMB) | partial: `app/indices` | index providers' composition files are licensed (STOXX, Deutsche Börse); issuers' and Wikipedia lists only as a hint | - | - |
| ESG (ESG) | partial: ESRS/CSRD data from reports (other agent) | ESEF/ESRS XBRL once tagged, EU ETS verified emissions (EUTL, open), E-PRTR · EPA GHGRP (public domain) | M | 2 |
| Supply chain (SPLC) | partial: disclosed customers/suppliers from report text | issuer disclosures; US 10-K major-customer notes | - | - |
| Peers, industry classification (RV, BICS) | done: OICS open classification, peers | own classification (ADR 0010), NACE/SIC | - | - |
| Screening (EQS) | done: `/screener` | own data | - | - |
| Alerts (ALRT) | done: webhooks for new filings/events | own data | - | - |
| Excel/API access (BDP/BDH, BLPAPI) | done: REST API, Parquet/DuckDB exports, MCP server, Python SDK | - | - | - |
| Regulatory filings and rules (FILI, BREG) | done: filings, `app/regulation` | ESMA, EBA, BaFin, EUR-Lex, SEC | - | - |
| Fund holdings, ETF data | partial: 13F managers | SEC N-PORT (public domain, quarterly with 60-day lag); EU UCITS have no open holdings file | M | 3 |
| Instrument reference data for all EU securities (FIRDS full files) | partial: per covered issuer only | ESMA FIRDS full and delta files (daily) | M | 3 |
| Short-selling bans, MAR transparency (ESMA registers) | missing | ESMA registers (attribution) | S | 3 |
| Options, volatility surfaces | impossible (open) | exchange data licences (Eurex, OPRA) | - | - |

## What this branch adds

1. **FX reference rates and government yield curves** (`app/rates.py`, job `rates`, daily 23:20 UTC).
   Tables `fx_rates`, `yield_curves`, `yield_curve_points` (migration 0047). API:
   `/v1/rates/fx/latest`, `/v1/rates/fx`, `/v1/rates/fx/convert`, `/v1/rates/curves`,
   `/v1/rates/curves/{id}` (with comparison curves 1w..5y earlier), `/v1/rates/curves/{id}/history`.
   Cross rates are computed from two ECB euro rates and labelled as such.
2. **Issuer instruments and debt** (`app/instruments.py`, job `instruments`, daily 10:30 UTC, 40-minute budget,
   each company refreshed weekly). Tables `instruments`, `instrument_lookups`. API:
   `/v1/companies/{key}/instruments`, `/v1/companies/{key}/debt` (maturity ladder per currency, nominal-weighted
   coupon and remaining term, issuing entities), `/v1/instruments/{isin}`.
3. **Web pages**: `/rates` (reference-rate table with a converter, five-year history per pair, four yield curves
   with the curve one month and one year earlier) and the company page "Financials > Debt & securities"
   (maturity ladder per currency, issuing entities, bonds/shares table).

First run on the live data (2026-12-01): about 264,000 FX observations (1999-2026), 125,000 ECB, 66,000
Bundesbank and 100,000 Treasury curve points; Volkswagen 238 outstanding bonds and notes across 9 currencies
from 211 group LEIs, Deutsche Bank about 1,600. The FIRDS register indexes dates as tokenised text, so maturity
filtering works on year terms and is completed in code (see `app/instruments.py`).

## Honest limits

- **No real-time or delayed prices, no bond prices or yields, no CDS, no ratings, no broker research.** These exist
  only under commercial licences (exchanges, APAs, dealers, rating agencies, brokers). The platform will not scrape
  them, and it does not use services whose terms forbid automated use.
- **FIRDS is reference data, not holdings or outstanding amounts.** The issued nominal amount does not fall with
  buy-backs or partial redemptions; tapped issues update it only when venues re-report. Bonds traded only in the US
  are missing unless an EU venue admits them, so US issuers' debt is incomplete.
- **Subsidiaries come from GLEIF level-2 data**, which depends on what each parent reported. A group whose parent
  relationships are not reported (exception reasons such as "NON_CONSOLIDATING") shows only its own LEI's
  securities.
- **ECB reference rates are fixed once a day** (about 16:00 CET) for information; they are not trading rates.
- **US macro via FRED** stays out: FRED needs an API key and several FRED series carry third-party copyright.
  The original publishers (BLS, BEA, Treasury, Fed DDP) are used instead.
- **German registers** (Unternehmensregister, Bundesanzeiger) forbid automated retrieval in their terms
  (ADR 0004); events, voting-rights notices and AGM invitations have to come from issuers' own publications.

## Next steps (priority 1-2)

1. €STR and SOFR fixings into `app/rates.py` (ECB and NY Fed APIs, open).
2. Financial calendar from issuers' IR pages (dates already crawled by the IR job) plus SEC 8-K/DEF 14A dates,
   replacing estimates where an issuer date exists.
3. Economic release calendar (Eurostat, Destatis, BLS, BEA).
4. Corporate-action signals: new ISINs and terminations in FIRDS, SEC 8-K items, issuer ad hoc notices.
5. Destatis GENESIS and Bundesbank macro series for Germany.
