# Release gate: score and ranking drift

A score can be computed correctly and still rank companies in a way nobody would defend, because one input has a
coverage gap, one goalpost is reached by nearly everyone, or a whole cohort is scored on two of four inputs. Unit tests
of the formulas do not see this. The release gate (`app/release_gate.py`) looks at the **result**: distributions and
rankings per sector cohort, compared with a frozen snapshot, written as a Markdown report for release review. It tells
the reviewer where to look; it decides nothing by itself.

## When to run it

* before a release that changes a score model (app/scores/models.py), the screener metrics, the fair value
  (app/analysis) or the decision support (app/dss);
* after a large data load (a new source, a mapping change) that feeds the scores;
* automatically every Sunday (worker job `release_gate`, 10:20 UTC): audit against last week's snapshot, then a new
  snapshot; reports in `data/release-gate/audit-<date>.md` and `audit-latest.md`, the last 12 snapshots kept.

## Commands

    make gate-freeze                               # snapshot -> data/release-gate/snapshot-<date>.json
    make gate-freeze OUT=docs/snapshots/release-gate-2026-12-13.json   # a baseline to keep with a release
    make gate-audit                                # current state vs the newest snapshot -> data/release-gate/audit.md
    make gate-audit BASELINE=docs/snapshots/release-gate-2026-12-13.json STRICT=1
    python -m app.release_gate audit --baseline a.json --current b.json --out report.md   # two snapshots, no database

`--strict` (`STRICT=1`) exits with code 3 when a blocking finding is there; the report is written first.

## What a snapshot holds

Per cohort (the OICS sector, first segment of the code; "unclassified" without one; "ALL" for every company):

* the distribution of each signal: count, coverage (share of the cohort with a value), min, p10, p25, median, p75, p90,
  max, mean, standard deviation, number of distinct values, share at the minimum and at the maximum, mean number of
  inputs of the model;
* the ranking by the quality score (ties: Piotroski F, then name) with every company's rank, and the top 25 by name.

Signals: the latest Piotroski F, Altman Z, Beneish M and quality score per company (`company_scores`, app/scores), the
fundamentals category of the decision support computed from the same scores (app.dss.scoring.fundamentals), and from
the track-record job the latest point-in-time fair value margin and decision-support total
(`accuracy_company_state`, see [accuracy.md](accuracy.md)) where they exist.

## What the audit flags

| Section | Rule | Blocking |
|---|---|---|
| Movers | rank change of 10 places or more within a cohort, or entering / leaving its top 25 | no |
| Saturated signals | 40 % or more of a cohort (n ≥ 10) at the signal's minimum or maximum | no |
| Constant signals | one value across a cohort of 5 or more companies | yes |
| Leaders on low inputs | a top-25 company whose quality score rests on fewer than 3 of 4 pillars, whose Piotroski F rests on fewer than 7 of 9 signals, or whose figures cover one fiscal year | yes |
| Distribution drift | cohort median moved by more than half the baseline's interquartile range (any move when the baseline had no spread), or coverage by more than 10 % of the cohort | yes |
| Cohorts | a cohort appeared, disappeared or changed size by more than 20 % | no |

Every section is printed, empty ones as "_none_", so a reader learns to look for each of them.

## Reading a finding

Before changing a formula because a company "should not" rank where it does, classify the finding:

1. **data**: a wrong or missing input (a unit, a sign, a mapping) — fix the data rule in the pipeline, not the case;
2. **method**: the formula treats a sub-group wrongly (banks, holding companies, negative equity) — change the rule and
   document it in the method page of the score;
3. **construct**: the score measures what it says, and the result is surprising but right — leave it, note it in the
   release notes;
4. **judgement**: a weighting question — decide openly, with the before/after audit attached.

Do not write acceptance criteria of the kind "company X must rank above company Y": they tune the score to a list.
