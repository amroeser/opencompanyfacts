"""One content object for report and presentation: five chapters, same order, same numbers, same sources.

    build(m)            m: data of app.report_pdf.data.build, with the analysis attached (app.qualitative.attach)
    python -m app.report_content SLUG [--out FILE]     JSON export, writes nothing to the database
    GET /v1/companies/{key}/report-content             the same JSON

Shape (schema 1.0; new fields keep 1.x, a renamed or removed field makes it 2.0)
  {schema, language, company, date, currency, type, base_year, notice, sources[], hypotheses[], chapters[5], plan, investment_case, gaps[], ai_text, evidence_hash}
  type     full (planning and value) | financial (bank, insurer, property, holding) | short (inputs missing)
  chapters overview, qualitative, quantitative, plan_value, case; always in this order
  plan     {available, kind: integrated | equity, opening, rows[], drivers[], checks[], segments} or {available: false, why}
  investment_case {thesis, values, for[], against[], catalysts[], risks[], must_be_true[], change_view[], gaps[], recommendation}; recommendation is null until the user confirms one
  chapter  {no, key, title, sections: [{key, title, blocks[]}], gaps[]}
  block    {kind, ...}: text | list | kpis | table | series | quotes | callout | hypotheses
  hypotheses block: view intro | evidence | numbers | result, items = ids of hypotheses[]
  hypothesis {id, statement, why, driver_text, measure_text, threshold_text, refuted_text, last_text, horizon, origin, status, status_text, numbers_for, numbers_against, evidence_for[], evidence_against[], missing[], refs}
  status   supported | open | not_supported | not_testable; from numbers alone, quotes are sorted by topic and never change it
  tag "gap" marks a missing part: keep it visible
  refs     [{"s": "S3", "p": 12}] -> sources[].id and page
Numbers come twice: "value" (raw) and "text" (as printed), so nobody rounds again."""
from __future__ import annotations

from app.report_content.content import SCHEMA, build

__all__ = ["SCHEMA", "build"]
