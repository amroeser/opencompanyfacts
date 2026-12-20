-- A report job is for a company or for a fund (app.report_pdf.fund).
alter table report_pdf_jobs alter column company_id drop not null;
alter table report_pdf_jobs add column if not exists fund_id uuid references funds(id) on delete cascade;
do $$ begin
  alter table report_pdf_jobs add constraint report_pdf_jobs_subject check (company_id is not null or fund_id is not null);
exception when duplicate_object then null; end $$;
