"""Company scores from standardised annual figures, with a full input trace.

Pure functions in `models.py` (no I/O, unit-tested). `run.py` loads `financial_values`, computes ratios
(app.financials.ratios) and scores, and writes `company_metrics` (flat, for the screener) and
`company_scores` (with details). Run: `python -m app.scores [--company slug]`.
Method and formulas: docs/methods/scores.md.
"""
