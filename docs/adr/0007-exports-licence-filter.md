# ADR-0007: Exports contain only data whose terms allow redistribution

- Status: accepted
- Date: 2026-11-07

## Context
Nightly Parquet/DuckDB exports are a core research feature, but sources have different terms.

## Decision
`app/exports.py` discovers tables automatically and excludes: user/operational tables, embeddings and tsvectors, price tables (`price_bars`, `price_symbols`), Fama-French factors (no licence stated), third-party news headlines and derived sentiment, LLM caches, and full texts from issuer IR documents (`de_issuer_ir`). Every export ships `manifest.json` (rows, bytes, sha256), `sources.csv` and `LICENSE.txt`.

## Consequences
New tables are exported by default; adding a restricted source requires adding it to the exclusion list (reviewed in pull requests, tested by `test_prices_never_exported`).
