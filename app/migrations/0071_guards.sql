-- Guards against flaws found by the report reading test (app.report_pdf.audit) of 2026-12-05: the database refuses
-- them, whatever program writes. Checks over large tables are NOT VALID: they hold for every new or changed row,
-- and superseded history is kept as it was.

-- OICS: a company with no other class takes the class its nearest business profiles share (app.oics, step 5)
alter table companies drop constraint if exists companies_oics_method_check;
alter table companies add constraint companies_oics_method_check
  check (oics_method is null or oics_method in ('sic_crosswalk', 'sic_text_refined', 'wikidata_crosswalk', 'wikidata_text_refined',
                                                'keyword', 'report_text', 'text_neighbours', 'manual'));

-- a Python None printed into a name or title ("Annual report None")
alter table companies drop constraint if exists companies_name_no_none;
alter table companies add constraint companies_name_no_none check (name !~ '\mNone\M' and btrim(name) <> '');
alter table filings drop constraint if exists filings_title_no_none;
alter table filings add constraint filings_title_no_none check (title is null or (title !~ '\mNone\M' and title = btrim(title))) not valid;

-- a fiscal year that cannot have been reported yet (a maturity column "2035" read as a year)
alter table financial_values drop constraint if exists financial_values_year_reported;
alter table financial_values add constraint financial_values_year_reported
  check (fiscal_year <= extract(year from created_at)::int + 1 and fiscal_year >= 1950) not valid;

-- a fund portfolio dated in the future (the fiscal year end taken for the report date). The row is updated every
-- quarter, so the date is compared with the day of writing, not with created_at.
alter table funds drop constraint if exists funds_report_date_past;
alter table funds add constraint funds_report_date_past check (report_date is null or report_date <= current_date + 1) not valid;
