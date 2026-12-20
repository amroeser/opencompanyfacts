# Gold sets and recall/precision benchmarks of the extractors

Open Company Facts reads figures out of documents with rule-based extractors. This note describes the gold sets that measure
them, how their expected values were obtained, how a run is scored, and the gate in CI that stops an extractor from getting
worse without anyone noticing.

Everything lives in the repository and runs without a database or network:

| Part | Where |
|---|---|
| Gold sets (inputs and expected values) | `tests/gold/<extractor>/` |
| Frozen baseline | `tests/gold/baseline.json` |
| Evaluation | `python tools/gold_eval.py` (`--check`, `--write-baseline`, `--only NAME --cases`) |
| CI test | `tests/api/test_gold.py` (part of `pytest -m "not live"`) |
| Builder of the financial excerpts | `tools/gold_build.py` (run by hand, reads an export of the database) |

## Rule one: the expected values never come from the extractor

An expected value is taken from a source the extractor does not read or from a person reading the excerpt. Each case says
which:

- **xbrl-esef**: the issuer's own ESEF (iXBRL) tagging of the same annual report, as loaded by `app.ingest_ir` /
  `app.ingest_esef` (`financial_values.method = 'xbrl'`). The case keeps the filing and its URL.
- **xbrl-sec**: the SEC company facts of the 10-K (`app.ingest_edgar`), with the accession number and the filing URL.
- **manual**: read by hand in the excerpt; the case says so in `labelled` and notes what was left out on purpose
  (`out_of_scope`, `note`).

The labels were written before any extractor was run on the excerpts (the gold commit precedes the evaluation tool). The
financial builder keeps an XBRL value only when the excerpt prints it (thousands, millions or units, English or German
grouping), so an expected value is always visible on the page; a test checks this for every case.

## Inputs and licences

Inputs are short excerpts of mandatory publications: statement pages of annual financial reports, the outlook section of a
management report, a sustainability statement table, the concentration note of a Form 10-K. No PDF is stored. Each excerpt
carries the storage key of the full text it was cut from (`markdown/pdf/<sha256 of the PDF>-v0.2.md`,
`markdown/sec/<accession>.md`) and the SHA-256 of the full text or of the excerpt, so the original can be fetched
again from the issuer or EDGAR and compared.

## The sets

| Set | Extractor | Cases | Expected | Source of truth |
|---|---|---|---|---|
| `financials_pdf` | `app.financials_pdf.textread` (key figures from report text) | 76 statement-year cases from 24 reports (10 European PDF reports in German and English, 14 US 10-Ks) | 143 amounts: revenue, net income, total assets, total equity | ESEF / SEC XBRL |
| `verify_figures` | `app.verify_figures.check` | the same pages: every own-year XBRL figure must be confirmed; the same figure 7 % off and the prior year's figure must not be | 67 true, 126 false figures | ESEF / SEC XBRL |
| `guidance` | `app.guidance.extract` | 15 outlook excerpts (12 with guidance, 3 with look-backs or macro forecasts only) | 28 guidance items | manual |
| `esg` | `app.esg.extract.from_text` | 15 sustainability-statement excerpts (10 with E1-5/E1-6 tables, 5 with traps: carbon-pricing coverage, target baselines, intensities per tonne) | 36 KPI values | manual |
| `supply_chain` | `app.supply_chain.extract` | 16 Form 10-K concentration excerpts (prose, tables, unnamed customers and vendors, 3 "no customer above 10 %") | 37 edges | manual |

Layouts of the financial set: `pdf-text-de` (German PDF text, e.g. SMA, AIXTRON, Sixt), `pdf-text-en` (English PDF
text of German and Luxembourg issuers, prior year printed first at Beiersdorf and K+S, a bank, real-estate companies),
`sec-10k-markdown` (10-K statements as Markdown tables). The 10-K layout is not an input of the text reader in production
(US figures come from XBRL); it is in the set to show what the reader does with a layout it was not built for.

### Labelling guidelines (manual sets)

- **Guidance**: group-level statements about the next fiscal year in the vocabulary of `app.guidance.extract.METRICS`.
  Ranges as low/high in base units (EUR, not EUR million), percentages as printed. "At least" leaves high empty, "up to" low.
  A margin or result "before special items / before restructuring" is `adjusted_*`. Not labelled: segments,
  sub-perimeters (Industrial Business), market and macro forecasts, look-backs on the reporting year, mid-term ambitions,
  metrics outside the vocabulary (ROCE, combined ratio). The excerpts start inside the outlook section; finding that section
  in a whole report is not measured here.
- **ESG**: values of the excerpt's fiscal year in the normalised unit (tCO2e, MWh, %). A figure whose column cannot be proven
  from the excerpt goes to `ignore` (neither counted right nor wrong). Coverage of carbon-pricing schemes, baseline values
  of targets and combined Scope 1+2 figures are not the gross KPIs.
- **Supply chain**: one edge per counterparty (relation, name, share of revenue or purchases for the reporting year). Members
  of a group with one combined share get no share. Aggregates ("ten largest customers") and sales channels are not edges.
  Figures of other years or of receivables are listed in `also_ok` (not counted either way).

## Scoring

For each set the run counts true positives, false positives and false negatives; precision = TP / (TP + FP), recall =
TP / (TP + FN), F1 their harmonic mean.

- Amounts agree within 0.1 % (financials), 0.5 % (ESG, guidance bounds), shares within half a percentage point.
- A figure read with the wrong amount counts once as FP and once as FN.
- A figure the extractor returns but the case has no independent value for is not scored (financials).
- Guidance matches on metric, fiscal year, kind and the bounds (or the direction); supply-chain names match case-insensitively
  without legal suffixes, one contained in the other.

The table lists every extractor with its method version (the module's own version constant, or a short hash of its source when
it has none) and, for the financial sets, per layout.

## Baseline and CI gate

`tests/gold/baseline.json` freezes, per extractor, the method version, the SHA-256 of the gold files, the counts and the three
scores. `tests/api/test_gold.py` evaluates all sets and fails when

- precision, recall or F1 of an extractor fall more than 0.02 below the baseline, or
- a gold set changed (its digest differs) without a new baseline.

After a deliberate change (a better extractor, a larger gold set) run `python tools/gold_eval.py --write-baseline` and commit
the baseline with the change, so the review sees the numbers move.

## Baseline (2026-12-13)

| Extractor | Method | Precision | Recall | F1 |
|---|---|---|---|---|
| financials_pdf | pdf-text-2026.12 / locator v2.13 | 1.000 | 0.322 | 0.487 |
| — pdf-text-de | | 1.000 | 0.833 | 0.909 |
| — pdf-text-en | | 1.000 | 0.723 | 0.840 |
| — sec-10k-markdown | | 1.000 | 0.024 | 0.046 |
| verify_figures | source hash | 0.727 | 0.597 | 0.656 |
| guidance | guidance-rules-1.0 | 0.364 | 0.286 | 0.320 |
| esg | source hash | 0.933 | 0.389 | 0.549 |
| supply_chain | rules-1.0 | 1.000 | 0.000 | 0.000 |

What the numbers say (per-case detail: `python tools/gold_eval.py --only NAME --cases`):

- The text reader never returned a wrong amount on the European pages; what it misses are whole statements: the bank
  (Deutsche Bank), the two-page balance sheets of the real-estate groups headed "As at December 31" (Aroundtown, Grand City),
  AIXTRON's tab-separated balance sheet with two-digit years ("31.12.25") and Fresenius Medical Care's revenue. It does not
  read 10-K Markdown tables at all.
- The verifier confirms 15 false figures, 13 of them on 10-K pages (prior-year column, 7 % off): its column logic assumes
  printed pages. On the European pages it takes the prior year's equity (Airbus) and net income (Fresenius Medical Care) for
  the current one and does not confirm two true figures.
- Guidance mixes up segments and group (Daimler Truck), reads a look-back as next year's revenue (tonies), takes this year's
  dividend for next year (Munich Re), and misses table rows (freenet) and "plus or minus" ranges (Allianz).
- ESG is precise (one wrong value: IONOS's office-only Scope 1 read as the group's) but misses the E1-6 tables whose columns
  start with a base year (Deutsche Börse, evotec, Hannover Re, Siemens Healthineers), the 2025 column of a target table
  (PUMA) and a figure given in a footnote (IONOS).
- The supply-chain rules find none of the 37 edges: shares in brackets ("(10 percent)"), parentheses after the name, tables and
  short acronyms (EGPC) defeat every pattern.

## Extending a set

- Financials: export the targets and chunks (SQL in `tools/gold_build.py`, read-only), add the statement pages of a PDF
  report to `PDF_PAGES` after reading the page heads, run `python tools/gold_build.py financials EXPORT_DIR --write`.
- Manual sets: add a case with the excerpt, its storage key and SHA-256, the labels and what was left out; label before running
  the extractor. Then write a new baseline.

## Not covered (yet)

- `app.qc` (checks over stored rows, needs a database), `app.insiders` (SEC data sets are already structured; nothing is
  read from text) and `app.report_content` (writes text from stored figures; no extraction) have no gold set.
- The PDF table reader (`app.financials_pdf.run`, word positions) is covered by the layout fixtures in
  `tests/api/fixtures/pdf_layouts`, not by this set: its input is the PDF itself.
- The manual sets have one annotator; disagreements found later are fixed in the gold set and noted in its `note`.
