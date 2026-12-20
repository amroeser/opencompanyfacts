-- Public correction log (app/corrections.py, GET /v1/corrections, web /corrections): every relevant change of a published
-- standardised value, written automatically by the worker job "corrections" from the point-in-time history of
-- financial_values (a row whose known_to is set and the row that took its place), plus the version changes of the
-- mappings and catalogs that produce the values. Nothing is entered by hand; a value written with method 'manual'
-- is logged as such. Applied with lock_timeout and retries by app.worker migrate (new tables only: no lock on
-- financial_values).
create table if not exists value_corrections (
  id bigserial primary key,
  company_id uuid references companies(id) on delete cascade,      -- null: a global change (method_change)
  kind text not null check (kind in ('restatement', 'extraction_fix', 'source_change', 'withdrawn', 'manual', 'method_change')),
  line_item_code text,
  fiscal_year smallint,
  fiscal_period text,
  consolidation text,
  old_value numeric,
  new_value numeric,                                               -- null: withdrawn without a successor
  old_currency char(3),
  new_currency char(3),
  rel_change real,                                                 -- (new - old) / |old|; null when old is 0 or no successor
  old_value_id uuid,                                               -- financial_values ids (no FK: history may be purged)
  new_value_id uuid,
  old_filing_id uuid references filings(id) on delete set null,
  new_filing_id uuid references filings(id) on delete set null,
  old_method text,
  new_method text,
  old_mapping_version text,
  new_mapping_version text,
  component text,                                                  -- method_change: mapping or catalog family
  version_from text,
  version_to text,
  values_affected int,                                             -- method_change: current values under version_to
  note text,                                                       -- e.g. the QC flags of a withdrawn value
  effective_at timestamptz not null,                               -- when the change became visible
  created_at timestamptz not null default now()
);
create unique index if not exists value_corrections_old_value on value_corrections (old_value_id) where old_value_id is not null;
create unique index if not exists value_corrections_method on value_corrections (component, version_to) where kind = 'method_change';
create index if not exists value_corrections_company on value_corrections (company_id, effective_at desc);
create index if not exists value_corrections_effective on value_corrections (effective_at desc, id desc);
create index if not exists value_corrections_kind on value_corrections (kind, effective_at desc);

-- versions of the mappings and catalogs, with the time each was first seen (from the data, else from the code)
create table if not exists method_versions (
  component text not null,
  version text not null,
  first_seen timestamptz not null,
  source text not null default 'data' check (source in ('data', 'code')),
  primary key (component, version)
);

-- how far the job has read the history of financial_values (keyset: greatest(known_to, created_at), id)
create table if not exists correction_scan_state (
  id boolean primary key default true check (id),
  scanned_to timestamptz not null,
  last_id uuid,
  updated_at timestamptz not null default now()
);
