-- 0010: sustainability (ESG) KPIs per company and year.
-- Sources, in order of preference: ESRS XBRL facts (method 'xbrl', once issuers tag their CSRD statements),
-- then ESRS tables in the converted report text (method 'text_table', with page/offset and the source row as evidence).
create table if not exists esg_values (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references companies(id) on delete cascade,
  fiscal_year smallint not null,
  code text not null,                     -- our KPI code, e.g. 'ghg_scope1'
  label text not null,
  value numeric(38,6) not null,           -- normalised unit (tCO2e, MWh, m3, t, %, persons)
  unit text not null,
  dimension jsonb not null default '{}',  -- e.g. {"scope3_category": "1"}; {} = total
  source_filing_id uuid not null references filings(id) on delete cascade,
  concept text,                           -- XBRL QName when method = 'xbrl'
  method text not null check (method in ('xbrl', 'text_table')),
  source_page int,
  source_char int,                        -- char offset of the source chunk in the filing text
  evidence text,                          -- the source row as found (text_table), for checking
  reported_value text,                    -- the number as printed, before unit normalisation
  reported_unit text,
  confidence real not null default 1.0 check (confidence between 0 and 1),
  created_at timestamptz not null default now()
);
create unique index if not exists esg_values_current
  on esg_values (company_id, fiscal_year, code, dimension, method);
create index if not exists esg_values_company on esg_values (company_id, fiscal_year desc);
create index if not exists esg_values_filing on esg_values (source_filing_id);
