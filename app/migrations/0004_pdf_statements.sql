-- 0004: PDF-sourced statements. Idempotent.
-- PDF statements have no XBRL facts, so the as-reported line keeps its own values and page.
alter table statement_roles add column if not exists source text not null default 'xbrl';
alter table statement_roles drop constraint if exists statement_roles_source_check;
alter table statement_roles add constraint statement_roles_source_check check (source in ('xbrl', 'pdf', 'ixbrl'));
alter table statement_roles add column if not exists source_pages int[];
alter table statement_roles add column if not exists scale bigint;          -- multiplier applied to printed numbers (1e6 = millions)

alter table statement_lines add column if not exists source_page int;
alter table statement_lines add column if not exists "values" jsonb;       -- {"2025-FY": 78914000000.0, ...} for PDF lines only
alter table statement_lines add column if not exists section text;         -- heading the line sits under, as printed

-- financial_values.confidence and method 'pdf_table' come from 0003; repeated here so 0004 works alone
alter table financial_values add column if not exists confidence real;
