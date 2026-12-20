# ADR-0013: Market data for EU issuers: which open sources are used and which cannot be

- Status: accepted
- Date: 2026-12-01

## Context
An audit of the 40 DAX members (2026-11-30) found the market-data endpoints empty for nearly all of them: prices,
market, multiples-history, insiders, holders, short-positions, consensus, estimates, dividends-history, news. The US
sources behind them (SEC Forms 3/4/5, 13F, XBRL facts) do not cover German issuers, and German ESEF reports go to the
Unternehmensregister, which is not automated (ADR-0004).

## Decision
Each endpoint uses only open sources whose robots.txt and terms allow automated reuse, found by the application itself:

| Endpoint | Source for German / EU issuers |
| --- | --- |
| prices, market, multiples-history | opt-in price provider (ADR-0006); missing share counts, diluted EPS and EBITDA are derived from basic EPS, net income and operating result, and each derivation is named in the response |
| dividends-history | XBRL facts, then the standardised dividends_per_share, then the cash dividends by ex-date the price provider returns with the prices (`price_dividends`, never exported) |
| insiders, holders | managers' transactions (MAR Art. 19) and voting-rights notifications (WpHG §§ 33 ff., Transparency Directive Art. 12) that issuers publish on their own websites; AFM registers (Netherlands) |
| consensus | analyst consensus compiled and published by the issuer on its IR website |
| short-positions | regulators' open data: FCA (OGL), AMF (Licence Ouverte); covers German issuers only where they report to those regulators |
| news | GDELT and the issuer's own RSS/Atom feeds, search names derived from the database |
| identifiers | GLEIF ISIN-LEI files and OpenFIGI; the share ISIN is the one with an equity listing |

## Sources that cannot be used (checked 2026-11-30 / 2026-12-01)
- **BaFin databases** (portal.mvp.bafin.de: managers' transactions, voting rights): robots.txt is `User-agent: * / Disallow: /`.
- **Bundesanzeiger / Unternehmensregister**: ADR-0004 (CAPTCHA, terms § 7(3)). German net short positions are published
  only there, so short positions in German issuers reported to BaFin stay a gap.
- **EQS / DGAP news** (eqs-news.com): feed terms could not be confirmed and robots.txt blocks AI crawlers by name; issuer
  pages that only embed EQS widgets loaded by JavaScript stay a gap.
- **AMF info-financiere.gouv.fr**: robots.txt disallows `/api/` and dataset downloads.
- **FCA National Storage Mechanism**: content signals `ai-train=no, use=reference`, UK issuers only.
- **Independent analyst estimates** (ratings, price targets, consensus of all brokers): no open source exists. Only an
  operator-licensed provider (/estimates, ESTIMATES_PROVIDER) or the issuer's own compilation (/consensus).
- **Issuer websites** whose robots.txt disallows us or that answer 403 are skipped, never worked around.

## Consequences
Coverage depends on what issuers publish in static HTML/PDF and on the opt-in price provider. Gaps are reported by the
endpoints with the reason instead of being filled by hand.
