-- Industry trend reports (app/report_pdf/trends.py) in the PDF report queue: the subject is a trend radar scope ('all', an
-- OICS sector or group) instead of a company or a fund; year and language stand in options.
alter table report_pdf_jobs add column if not exists trend_scope text;
alter table report_pdf_jobs drop constraint if exists report_pdf_jobs_subject;
alter table report_pdf_jobs add constraint report_pdf_jobs_subject check (company_id is not null or fund_id is not null or trend_scope is not null);
