"""Standards-based valuation workbench.

Methods follow published professional standards; all text and code are written fresh for this project:
  - DVFA "Leitfaden für Unternehmensbewertungen im Aktienresearch" (2018): peer groups, multiples,
    discounting methods, cost of capital disclosure, terminal value, EVA, stock options, capital raising.
  - DVFA "Deutsche Grundsätze für Finanzresearch" (2018): research contents (sections 2 and 3).
  - IDW S 1 i.d.F. 2008 "Grundsätze zur Durchführung von Unternehmensbewertungen": Ertragswertverfahren,
    Basiszinssatz, Tax-CAPM, growth deduction, non-operating assets, liquidation value, stock-market price.
  - KPMG "Cost of Capital Study 2024" (Kapitalkostenstudie): survey averages used as benchmarks only.
Mapping requirement -> feature: docs/methods/valuation-standards.md.

Modules are pure functions (unit-tested with hand-checked numbers) except `loaders.py` (database).
"""
