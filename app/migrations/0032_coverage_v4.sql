-- Coverage v4: listing status with basis, GLEIF entity status, disk-safe originals, faster fact re-ingest.

-- 1. listing status: new values and the evidence behind each value
alter table companies drop constraint if exists companies_listing_status_check;
alter table companies add constraint companies_listing_status_check
  check (listing_status = any (array['listed', 'delisted', 'suspended', 'debt_only', 'inactive', 'unknown']));
alter table companies add column if not exists listing_basis text;            -- e.g. 'prices: last close 2026-11-06 (yfinance)'
alter table companies add column if not exists listing_checked_at timestamptz;
alter table companies add column if not exists gleif_entity_status text;      -- ACTIVE / INACTIVE (GLEIF Level 1, CC0)
alter table companies add column if not exists gleif_checked_at timestamptz;
create index if not exists companies_listing_status on companies (listing_status) where merged_into_id is null;

-- 2. originals that are not kept on disk (re-downloadable from the source; sha256 proves identity)
alter table filing_documents add column if not exists source_url text;
alter table filing_documents add column if not exists stored boolean not null default true;

-- 3. deleting xbrl_facts (ON DELETE SET NULL from financial_values) scanned financial_values once per fact:
--    the US facts run took ~60 s per company. This index makes the re-ingest of a company take seconds.
create index if not exists financial_values_source_fact_id on financial_values (source_fact_id) where source_fact_id is not null;
create index if not exists xbrl_facts_company_id on xbrl_facts (company_id);
