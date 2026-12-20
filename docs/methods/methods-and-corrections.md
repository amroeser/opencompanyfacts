# Method pages, known limitations and the correction log

Every figure Open Company Facts publishes has a method note: what it measures, how it is computed or where it is
taken from, which sources it comes from, what point in time it stands for, and what it cannot do. Every relevant
change of a published standardised value is logged publicly. Both are written for the reader who wants to cite or
check a number, and both are produced by code and data files, never by hand per company.

## Where the notes live

| file | what |
| --- | --- |
| `app/kpis/catalog.yaml`, section `methods` | one note per KPI as companies report them (158 KPIs): the usual definition and the limits of that KPI, English and German. `method_categories` adds sources, point in time and limits per category, `method_defaults` those of all reported KPIs |
| `app/methodology.yaml` | the computed metrics: standardised line items (one note per statement, notes for the main items and every derived item), ratios, scores, market metrics; and the global **known limitations** |
| `app/methodology.py` | joins the notes with the formulas from the code that computes them (`app/financials/ratios.py`, `app/financials/template.py`, `app/financials_us/mapping.py`), so a formula on a method page cannot drift from the number |

A code can exist in two kinds, for example `gearing` as a computed ratio and as a KPI the company reports. The
computed one is the default; the reported one is reached with `?kind=reported` (the API and the page name the other
in `also`).

A test (`tests/api/test_methods.py`) fails when a metric lacks a formula or definition, a source, the point-in-time
note or a limitation, when a catalog KPI lacks its own limit in either language, or when a known limitation names a
metric that does not exist.

### Known limitations

Each entry has: `title`, `affects` (selectors: `*`, `kind:<kind>`, `cat:<category>`, `code:<metric>`,
`family:<unit family>`, `ai`), `cause` (why), `signature` (how to notice it in the data), `handling` (what is done
about it, or why it stays), `status` (`documented`, `by-design`, `open`) and `since`. A method page lists the
global limitations whose selectors match the metric.

### Point in time, in short

- Standardised line items: every value has `known_from` and `known_to`; `?as_of=` returns what was known then.
  `known_from` is the publication date for ESEF/XBRL and register data and the reading date for PDF values.
- Ratios: computed per request from the values current then (or as of a date on `/v1/companies/{key}/ratios`).
- Reported KPIs, scores, market metrics: no history of earlier readings (stated on each page).

## Correction log

Written by the worker job `corrections` (`python -m app.corrections`, daily at 10:40 UTC after the night's loads
and checks; migration `0095_corrections.sql`).

**Values.** The job reads the rows of `financial_values` that were superseded since its last run. It uses a keyset
on the later of `known_to` and `created_at`, so it sees both an update that supersedes a row and a history that
the ESEF reader inserts at once with publication dates. For each it finds the row that followed: same company, line
item, fiscal year, period and consolidation, known from the moment the old one ended. It logs the pair when:

- the value changed by more than `CORRECTIONS_MIN_REL_CHANGE` of the larger absolute value (default 0.005 = 0.5 %), or
- the currency changed, or
- no value followed (withdrawn).

Unchanged re-reads are not logged: in a sample of 5,000 rows superseded in the production database in December 2026, 99.6 % were unchanged re-reads.

| kind | rule |
| --- | --- |
| `manual` | the new value has method `manual` |
| `restatement` | the new value is flagged restated, or its filing was released after the old value's filing |
| `extraction_fix` | same filing, read again (unit, scale, sign, row or mapping corrected) |
| `source_change` | another filing of the same or an earlier date now provides the value |
| `withdrawn` | no value followed; `note` names the QC flags (for example `implausible`) |
| `method_change` | a new version of a mapping or catalog was first seen |

A change is logged only after it has settled for `CORRECTIONS_SETTLE_HOURS` (default 48), so a value removed and read
again in the same night counts once. `effective_at` is when the change became visible: the `known_from` of the new
value (the publication date of the restating filing for ESEF data), or the `known_to` of a withdrawn one.

**Methods.** Every value carries the version of the mapping that produced it (`financial_values.mapping_version`,
`kpi_values.catalog_version`). The job records when each version was first seen (`method_versions`, from the data;
versions of this build without data yet from the code). It logs one `method_change` per component and new version,
with the number of current values under the new version. The components are the IFRS/ESEF mapping, US-GAAP, PDF
tables, key figures from report text, share counts, other markets and the KPI catalog.

**Manual corrections.** The schema allows `method = 'manual'` for a value entered by a maintainer. None exist
today: gaps are closed by rules in the pipelines. If one is written, it is logged as `manual`.

**Not in the log.** Reported KPIs and scores keep no earlier readings, so their changes are not logged; the log covers
the standardised values they are built from. Changes of companies merged into another one are skipped.

## API

| route | returns |
| --- | --- |
| `GET /v1/methods?kind=&category=&q=` | every metric: code, kind, label, category, unit, a one-sentence summary, number of limitations |
| `GET /v1/methods/{code}?kind=` | the full note: definition, formula, inputs, sources, point in time, limitations, the global limitations that apply (`known_limitations`), for reported KPIs the matching rules (patterns, exclusions, plausible range), version, code and API references |
| `GET /v1/known-limitations` | the global known limitations |
| `GET /v1/corrections?company=&kind=&line_item=&fiscal_year=&since=&until=&min_change=&global=&limit=&offset=` | the log, newest first, with counts per kind, a legend of the kinds, both values, both filings, methods and mapping versions; global method changes are included unless `global=false` |

Texts follow the request language (`lang` or `Accept-Language`).

## Web

- `/methods`: all metrics by kind, with search.
- `/methods/<code>` (`?kind=reported` for the reported KPI of a shared code): the full note, with links to the
  inputs, the global limitations and the corrections of a line item.
- `/known-limitations`, `/corrections` (filter by company, kind and line item).
- The explain popover of every figure, the glossary hint next to a metric and the KPI history link to the method page;
  the KPI history of a line item also links to its corrections.

## Settings

| variable | default | meaning |
| --- | --- | --- |
| `CORRECTIONS_MIN_REL_CHANGE` | 0.005 | smallest relative change of a value that is logged |
| `CORRECTIONS_SETTLE_HOURS` | 48 | a superseded value is examined only after this many hours |
