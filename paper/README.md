# Paper: Open Company Facts, open and citation-grounded access to company filings for teaching, research and AI-assisted analysis

Software paper for arXiv (primary category cs.AI, cross-list q-fin.GN optional).

**Read it:** [opencompanyfacts.pdf](opencompanyfacts.pdf)

Structure: introduction (public filings, independence from commercial providers, financial literacy, AI), related work, project vision, underlying technologies, code design (ingest and quality checks, provenance and point in time, analysis layer, features for financial literacy, AI interfaces, safe handling of untrusted documents), evaluation (coverage and quality, footprint and latency, three experiments, comparison with related tools), limitations, conclusion.

## Build

```sh
make            # build/main.pdf, copied to opencompanyfacts.pdf (needs tectonic: brew install tectonic)
make arxiv      # dist/opencompanyfacts-arxiv.tar.gz: main.tex, main.bbl, figures/ (no build files)
make figures    # regenerate the evaluation plots and the UI screenshots (web on :3000, API on :8765)
make measure    # re-run every measurement against a local instance (API on :8765, database running)
```

## Where the numbers and figures come from

Every number and plot in the paper comes from a script in `tools/`; the raw output is in `data/`.

| file | produced by | used in |
| --- | --- | --- |
| `data/measurements.json` | `tools/measure.py` | Table 1, quality, point-in-time check, Figure 7 (latency) |
| `data/resources.json` | `tools/resources.py` | Figure 6b (countries), footprint (Section 6.2) |
| `data/claim_check_v1.json` | `tools/claim_check_eval.py` on the first version of `app/ai/grounding.check` | Table 2 and Figure 8, "first version" |
| `data/claim_check_v2.json` | `tools/claim_check_eval.py` on the current version | Table 2 and Figure 8, "current version" |
| `data/retrieval.json`, `data/retrieval_questions.json` | `tools/retrieval_eval.py` | Table 3, Figure 9 |
| `data/sandbox_check.json` | `tools/sandbox_check.mjs` (Google Chrome via Playwright) | Figure 10 |
| `figures/fig-*.pdf` | `tools/make_figures.py` (matplotlib, vector PDF) | Figures 6--10 |
| `figures/shots/*.png` | `tools/make_figure_shots.mjs` (Playwright, scale factor 2) | Figures 3 and 4 |
| `figures/*.tex` | hand-written TikZ | Figures 1, 2, 3, 4, 5 |

Test counts: 533 backend tests (`pytest --collect-only`), 429 end-to-end tests (`npx playwright test --list`); the CI numbers (483 passed, 27 skipped, 23 marked live) are from the latest green CI run on 8 November 2026. The KPI-table precision (78 %) is an earlier manual check of 50 values, not re-measured for the paper. All measurements were taken on 8 November 2026 on the development instance.

Figures use one accent colour plus neutrals; every series also differs by line style and marker, so they read in greyscale.
