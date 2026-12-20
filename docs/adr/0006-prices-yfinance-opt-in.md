# ADR-0006: Stock prices through an opt-in provider plugin (yfinance by default for teaching)

- Status: accepted
- Date: 2026-11-07

## Context
No open, redistributable price source exists. yfinance (Apache-2.0) uses unofficial Yahoo Finance endpoints whose terms allow personal/educational use only.

## Decision
Prices come through a provider interface (`app/prices/`): `manual` (user CSV), `yfinance` (only with `PRICES_PROVIDER=yfinance`), `twelvedata` (only with an API key). The teaching instance enables yfinance. Prices and price-derived tables are never exported and are labelled with provider and terms in the UI.

## Consequences
Price charts, market cap and multiples work for teaching; a public instance must switch to a licensed provider. Unofficial endpoints may break without notice.
