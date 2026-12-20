"""Student analysis engine: cash-flow quality analysis and DCF valuation.

Pure calculation functions live in `cashflow.py` and `dcf.py` (no I/O, fully unit-tested).
`loaders.py` reads standardised figures from the database, `reference.py` fetches and caches
public market reference data (risk-free rates, equity risk premiums, industry betas).
Every number returned carries its source so students can audit the whole chain.
"""
