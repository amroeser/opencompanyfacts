"""Decision support (AI-DSS) for single-stock analysis, after Röser (2026).

Method source: A. M. Röser, "AI-based Decision Support for Optimizing Single-Stock Investment Decisions",
doctoral dissertation, University of Sopron, István Széchenyi Economics and Management Doctoral School, 2026.
https://doi.org/10.13147/SOE.2026.17
The dissertation describes four layers; this package maps them onto Open Company Facts' open data:

| layer (dissertation section) | module |
| --- | --- |
| input layer, risk profile (3.2.1) | `profile.py` (reference implementation; the web app computes it client-side) |
| data analysis layer (3.2.2, 4.1, 4.2) | `risk.py` (EGARCH VaR), `hedging.py` (RAG + regression), `sentiment.py` |
| scoring layer (3.2.3) | `scoring.py` |
| output layer (3.2.4) | `report.py` (category outputs O_k) and `llm.py` (optional synthesis) |

Teaching tool. It gives no investment advice and is not a MiFID II suitability assessment. Details and
deviations from the dissertation: docs/methods/decision-support.md.
"""

CITATION = ("Röser, A. M. (2026). AI-based Decision Support for Optimizing Single-Stock Investment Decisions. "
            "Doctoral dissertation, University of Sopron. https://doi.org/10.13147/SOE.2026.17")
