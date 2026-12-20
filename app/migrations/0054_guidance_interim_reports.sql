-- Guidance from interim reports and EU earnings releases stored as filings (filing types IR, ER): they carry the
-- current outlook (raised/confirmed/lowered) between two annual reports. app.guidance.run checks this constraint and
-- reads interim reports only once it allows 'interim_report'.
alter table guidance_statements drop constraint if exists guidance_statements_source_kind_check;
alter table guidance_statements add constraint guidance_statements_source_kind_check
  check (source_kind in ('annual_report', 'earnings_release', 'interim_report'));
