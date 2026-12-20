-- Filing event 'language_checked': app.discover_reports.relanguage() sets filings.language_code from the report's
-- text (the URL guess of app.ingest_ir is wrong for many PDFs) and records each check once. Constraint widened only.
alter table filing_events drop constraint if exists filing_events_event_check;
alter table filing_events add constraint filing_events_event_check
  check (event in ('created','status','reclassified','period_set','withdrawn','text_reconverted','language_checked'));
