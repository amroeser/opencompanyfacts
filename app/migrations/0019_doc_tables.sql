-- tables extracted from report documents + KPIs matched from them ("as reported")
create table if not exists doc_tables (
  id uuid primary key default gen_random_uuid(),
  filing_id uuid not null references filings(id) on delete cascade,
  company_id uuid not null references companies(id) on delete cascade,
  ordinal int not null,                    -- position in the document
  page int,                                -- 1-based page (PDF pages; XHTML page divs when detectable)
  char_offset int,                         -- offset in the filing's Markdown text (text_lines method)
  heading_path text[],
  caption text,
  unit_text text,                          -- unit phrase found ("in € million", "tCO2e")
  scale numeric,                           -- multiplier implied by unit_text (1e6 for "million")
  currency char(3),
  n_rows int not null,
  n_cols int not null,
  header jsonb not null default '[]',      -- list of header rows (list of strings)
  rows jsonb not null,                     -- list of body rows (list of strings), capped at 300 rows
  year_columns jsonb not null default '{}',-- {"2025": col_index, ...}
  language text,
  method text not null check (method in ('xhtml_table', 'text_lines', 'md_table')),
  quality real not null default 0,         -- 0..1: numeric density, header with years, shape consistency
  row_hash text not null,                  -- dedupe within a filing
  search_tsv tsvector,                     -- filled by app/tables (caption + headings + row labels)
  created_at timestamptz not null default now(),
  unique (filing_id, row_hash)
);
create index if not exists doc_tables_filing on doc_tables (filing_id, ordinal);
create index if not exists doc_tables_company on doc_tables (company_id);
create index if not exists doc_tables_search on doc_tables using gin (search_tsv);

create table if not exists doc_table_runs (       -- resumable extraction bookkeeping
  filing_id uuid primary key references filings(id) on delete cascade,
  status text not null check (status in ('done', 'failed', 'skipped')),
  n_tables int not null default 0,
  detail text,
  finished_at timestamptz not null default now()
);

create table if not exists kpi_values (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references companies(id) on delete cascade,
  fiscal_year smallint not null,
  kpi_code text not null,                  -- app/kpis/catalog.yaml
  value numeric not null,                  -- in the catalog's base unit (currency units, t, MWh, %, count …)
  unit text not null,                      -- base unit after scaling (EUR, tCO2e, MWh, %, FTE, count …)
  scale numeric not null default 1,        -- factor applied to the printed number
  reported_value text not null,            -- number as printed
  reported_unit text,                      -- unit phrase as printed
  row_label text not null,                 -- row label as printed
  source_table_id uuid not null references doc_tables(id) on delete cascade,
  source_filing_id uuid not null references filings(id) on delete cascade,
  page int,
  confidence real not null,
  method text not null default 'table_match',
  catalog_version text not null,
  created_at timestamptz not null default now(),
  unique (company_id, fiscal_year, kpi_code, source_table_id)
);
create index if not exists kpi_values_company on kpi_values (company_id, kpi_code, fiscal_year);
create index if not exists kpi_values_filing on kpi_values (source_filing_id);
