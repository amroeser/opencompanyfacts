---
name: ocf-teaching-ratios
description: Teach financial ratios with real company data from Open Company Facts - define a ratio, compute it step by step from cited filing figures, compare across years and companies, and set exercises. Use for lessons, tutorials or student questions such as "what is ROE and how high is it for company X".
---

# Teaching ratios with real data (Open Company Facts)

## Steps

1. **Pick one ratio and one company the class knows.** Resolve the slug (`search_companies` or `ocf search`).
2. **Definition first.** State the formula in words and symbols, what it measures, and its usual pitfalls
   (e.g. ROE rises with leverage; average vs year-end equity).
3. **Get the inputs with sources.** `get_financials(company, statement="IS")` and `"BS"` with
   `fields=["currency","rows[].code","rows[].values.*.value","rows[].values.*.citation"]`, or
   `ocf financials <slug> --long --csv`. Every input gets its filing and page.
4. **Compute in front of the learner.** One year in full detail (inputs → formula → result), then the other years in a table.
   Check against the ready-made ratio: `ocf ratios <slug>` or `screen_companies(columns=[...])`; if they differ, explain why
   (definition, average vs year-end, restated figures).
5. **Compare.** Two or three peers (`compare_companies`) or the same company before and after an event; with
   `as_of` show what was known at the time (point in time) versus restated figures today.
6. **Exercise.** Give the learner the inputs of another year or company and ask for the ratio; give the solution with
   the citation afterwards.

## Ratios that work well

Net margin, operating margin, ROE, ROA, equity ratio, current ratio, net debt / EBITDA, cash conversion,
asset turnover, days sales outstanding. Scores to discuss later: Piotroski F, Altman Z, Beneish M (`get_company_scores`).

## Rules

- Always show units and currency; amounts are in full currency units.
- Say when a figure is a comparative from a later report (restated).
- The figures are real; the conclusions are an exercise, not investment advice.
