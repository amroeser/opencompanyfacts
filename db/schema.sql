-- Open Company Facts: first migration
-- Postgres 16 + pgvector. All times are timestamptz in UTC.
-- Public regulatory data has no owner and no row-level security.
-- User-owned tables (api_keys, watchlists, saved_searches) carry user_id and are
-- checked in the data layer: one authorisation check per query (FastAPI dependency).

create extension if not exists pgcrypto;
create extension if not exists vector;
create extension if not exists pg_trgm;
create extension if not exists unaccent;

-- trigger to keep updated_at current
create or replace function set_updated_at() returns trigger language plpgsql as $$
begin new.updated_at = now(); return new; end $$;

-- unaccent is not immutable; wrap it so it can be used in generated columns
create or replace function unaccent_immutable(text) returns text
  language sql immutable parallel safe as $$ select public.unaccent('public.unaccent'::regdictionary, $1) $$;

-- ───────────────────────── reference data ─────────────────────────

create table countries (
  alpha_2 char(2) primary key,
  alpha_3 char(3) not null unique,
  numeric_code char(3) not null,
  name text not null
);

create table languages (
  code varchar(3) primary key,            -- ISO 639-1 (fallback 639-2)
  name text not null
);

-- upstream systems we ingest from (named honestly, unlike a masked "Official Filing Authority")
create table sources (
  id uuid primary key default gen_random_uuid(),
  key text not null unique,               -- 'sec_edgar', 'xbrl_org_esef', 'de_unternehmensregister', ...
  name text not null,
  url text,
  country_code char(2) references countries(alpha_2) on delete restrict,
  licence text not null,                  -- e.g. 'US public domain', 'see terms: <url>'
  rate_limit_per_sec numeric(6,2),
  enabled boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table filing_categories (
  id uuid primary key default gen_random_uuid(),
  key text not null unique,               -- 'financial_reporting', 'equity', 'esg', ...
  name text not null,
  sort_order int not null default 0
);

create table filing_types (
  id uuid primary key default gen_random_uuid(),
  code text not null unique,              -- own taxonomy: 'AR', 'IR', 'ER', 'DIRS', 'MAJ', 'AGM', ...
  name text not null,
  description text not null default '',
  category_id uuid not null references filing_categories(id) on delete restrict,
  is_periodic boolean not null default false
);
create index on filing_types (category_id);

-- maps a source's own form name to our type (10-K -> AR, 8-K item 2.02 -> ER, ESEF AFR -> AR)
create table filing_type_crosswalk (
  source_id uuid not null references sources(id) on delete cascade,
  source_form text not null,              -- '10-K', '8-K', '4', 'SC 13D', 'ESEF'
  filing_type_id uuid not null references filing_types(id) on delete restrict,
  rule jsonb not null default '{}',       -- optional extra conditions (8-K items, title regex)
  primary key (source_id, source_form, rule)
);
create index on filing_type_crosswalk (filing_type_id);

-- ───────────────────────── companies ─────────────────────────

create table companies (
  id uuid primary key default gen_random_uuid(),
  slug text not null unique,              -- '/companies/siemens-ag'
  name text not null,
  legal_name text,
  country_code char(2) references countries(alpha_2) on delete restrict,
  lei char(20) unique,
  cik varchar(10) unique,                 -- zero-padded SEC CIK
  description text,
  homepage_url text,
  ir_url text,
  industry_code text,                     -- open classification (ISIC Rev.5 or SIC mapped)
  industry_scheme text check (industry_scheme in ('isic5','sic','nace2')),
  listing_status text not null default 'unknown'
    check (listing_status in ('listed','delisted','suspended','unknown')),
  fiscal_year_end_mmdd char(4),           -- '0930' for Siemens and Apple
  merged_into_id uuid references companies(id) on delete set null,
  search_tsv tsvector generated always as
    (to_tsvector('simple', unaccent_immutable(coalesce(name,'') || ' ' || coalesce(legal_name,'')))) stored,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index on companies (country_code);
create index on companies (industry_code);
create index on companies (merged_into_id);
create index companies_name_trgm on companies using gin (name gin_trgm_ops);
create index companies_search on companies using gin (search_tsv);
create trigger companies_updated before update on companies for each row execute function set_updated_at();

-- every identifier, with history (ISINs and tickers change; names change)
create table company_identifiers (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references companies(id) on delete cascade,
  scheme text not null check (scheme in ('isin','ticker','figi','composite_figi','former_name','local_id')),
  value text not null,
  mic char(4),                            -- exchange for tickers ('XETR', 'XNAS')
  is_primary boolean not null default false,
  valid_from date,
  valid_to date,
  source_id uuid references sources(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint ticker_needs_mic check (scheme <> 'ticker' or mic is not null)
);
create unique index on company_identifiers (scheme, value, coalesce(mic,''), coalesce(valid_from,'1900-01-01'));
create index on company_identifiers (company_id);
create index company_identifiers_value_trgm on company_identifiers using gin (value gin_trgm_ops);
create trigger company_identifiers_updated before update on company_identifiers for each row execute function set_updated_at();

-- ───────────────────────── filings ─────────────────────────

create table filings (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references companies(id) on delete restrict,
  source_id uuid not null references sources(id) on delete restrict,
  source_filing_id text not null,         -- EDGAR accession number, ESEF package hash, ...
  source_form text,                       -- the source's own form name, verbatim
  source_url text not null,               -- always shown: students must cite the primary source
  filing_type_id uuid references filing_types(id) on delete set null,
  type_confidence real check (type_confidence between 0 and 1),
  type_method text check (type_method in ('crosswalk','rule','model','manual')),
  title text not null,
  language_code varchar(3) references languages(code) on delete set null,
  released_at timestamptz not null,       -- publication time at the source, UTC
  released_at_precision text not null default 'minute' check (released_at_precision in ('minute','day')),
  fiscal_year smallint,
  fiscal_period text check (fiscal_period in ('FY','H1','H2','Q1','Q2','Q3','Q4','9M')),
  period_end date,
  amends_filing_id uuid references filings(id) on delete set null,
  status text not null default 'queued'
    check (status in ('queued','fetching','converting','indexing','extracting','completed','failed','skipped')),
  status_detail text,
  ingest_mode text not null default 'realtime' check (ingest_mode in ('realtime','backfill')),
  withdrawn_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint filings_source_unique unique (source_id, source_filing_id)   -- idempotent ingest
);
create index on filings (company_id, released_at desc);
create index on filings (filing_type_id, released_at desc);
create index on filings (released_at desc);
create index on filings (status) where status <> 'completed';
create index on filings (fiscal_year, fiscal_period);
create index on filings (amends_filing_id);
create trigger filings_updated before update on filings for each row execute function set_updated_at();

-- original files (PDF, HTML, iXBRL XHTML, ESEF ZIP and its members), stored in S3-compatible storage
create table filing_documents (
  id uuid primary key default gen_random_uuid(),
  filing_id uuid not null references filings(id) on delete cascade,
  role text not null check (role in ('main','exhibit','package','xbrl_instance','other')),
  storage_key text not null unique,       -- 'raw/sec/0000320193-26-000123/aapl-20260926.htm'
  original_name text not null,
  mime_type text not null,
  size_bytes bigint not null check (size_bytes >= 0),
  sha256 char(64) not null,
  page_count int,
  created_at timestamptz not null default now()
);
create index on filing_documents (filing_id);
create index on filing_documents (sha256);

-- converted Markdown, versioned (converter upgrades re-run; old versions kept for reproducibility)
create table filing_texts (
  id uuid primary key default gen_random_uuid(),
  filing_id uuid not null references filings(id) on delete cascade,
  document_id uuid references filing_documents(id) on delete cascade,
  converter text not null,                -- 'docling 2.x', 'edgar-html 0.3'
  converter_version text not null,
  storage_key text not null unique,       -- markdown lives in object storage
  char_count int not null,
  page_markers boolean not null default true,   -- '<!-- page N -->' kept for citations
  is_current boolean not null default true,
  created_at timestamptz not null default now()
);
create unique index on filing_texts (filing_id) where is_current;
create index on filing_texts (document_id);

-- RAG units: chunks with page and char offsets, full-text and vector indexes
create table filing_chunks (
  id uuid primary key default gen_random_uuid(),
  filing_text_id uuid not null references filing_texts(id) on delete cascade,
  filing_id uuid not null references filings(id) on delete cascade,  -- denormalised for filtering
  company_id uuid not null references companies(id) on delete cascade,
  ordinal int not null,
  char_start int not null,
  char_end int not null check (char_end > char_start),
  page_from int,
  page_to int,
  section_path text[],                    -- ['Item 7', 'Results of Operations']
  kind text not null default 'text' check (kind in ('text','table','heading')),
  content text not null,
  tsv tsvector not null,                  -- built with the filing's language config
  embedding vector(1024),                 -- multilingual model, e.g. bge-m3; null until embedded
  embedding_model text,
  unique (filing_text_id, ordinal)
);
create index on filing_chunks (filing_id);
create index on filing_chunks (company_id);
create index filing_chunks_tsv on filing_chunks using gin (tsv);
create index filing_chunks_embedding on filing_chunks using hnsw (embedding vector_cosine_ops);

-- audit trail (type changes, status changes, withdrawals): students can see why a filing changed
create table filing_events (
  id uuid primary key default gen_random_uuid(),
  filing_id uuid not null references filings(id) on delete cascade,
  event text not null check (event in ('created','status','reclassified','period_set','withdrawn','text_reconverted','language_checked')),
  actor text not null default 'system',
  changes jsonb not null default '{}',
  created_at timestamptz not null default now()
);
create index on filing_events (filing_id, created_at);

-- ───────────────────────── financial data ─────────────────────────

-- raw XBRL facts exactly as filed (US-GAAP via EDGAR, IFRS via ESEF): the ground truth
create table xbrl_facts (
  id uuid primary key default gen_random_uuid(),
  filing_id uuid not null references filings(id) on delete cascade,
  company_id uuid not null references companies(id) on delete cascade,
  taxonomy text not null,                 -- 'us-gaap', 'ifrs-full', 'dei', company extension prefix
  concept text not null,                  -- 'Revenues', 'Revenue'
  period_start date,
  period_end date not null,
  instant boolean not null,
  dimensions jsonb not null default '{}', -- {} = consolidated total; segments live here
  unit text not null,                     -- 'USD', 'EUR', 'shares', 'USD/shares'
  value numeric(38,6),
  decimals int,
  is_extension boolean not null default false
);
create index on xbrl_facts (company_id, concept, period_end);
create index on xbrl_facts (filing_id);
create index xbrl_facts_dims on xbrl_facts using gin (dimensions);

-- our open standard line items (published as a CSV in the repo, CC BY 4.0)
create table line_item_definitions (
  code text primary key,                  -- 'revenue', 'operating_income', 'total_assets'
  name text not null,
  statement text not null check (statement in ('IS','BS','CF','SUP')),
  parent_code text references line_item_definitions(code) on delete restrict,
  depth smallint not null default 0,
  sort_order int not null default 0,
  template text not null default 'industrial' check (template in ('industrial','bank','insurer')),
  sign_convention text not null default 'as_reported' check (sign_convention in ('as_reported','positive','negative')),
  description text not null default ''
);
create index on line_item_definitions (parent_code);

-- concept -> line item mapping, versioned, with the rule visible to students
create table concept_mappings (
  id uuid primary key default gen_random_uuid(),
  taxonomy text not null,
  concept text not null,
  line_item_code text not null references line_item_definitions(code) on delete cascade,
  priority smallint not null default 100,  -- lower wins when several concepts exist
  mapping_version text not null,
  note text not null default '',
  unique (taxonomy, concept, line_item_code, mapping_version)
);
create index on concept_mappings (line_item_code);

-- standardised values; every value points back to its fact or its PDF page
create table financial_values (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references companies(id) on delete cascade,
  line_item_code text not null references line_item_definitions(code) on delete restrict,
  fiscal_year smallint not null,
  fiscal_period text not null check (fiscal_period in ('FY','H1','H2','Q1','Q2','Q3','Q4','9M')),
  period_end date not null,
  value numeric(38,6) not null,           -- always in full units of currency; no "scale" ambiguity
  currency char(3) not null,
  accounting_standard text check (accounting_standard in ('us_gaap','ifrs','local_gaap','other')),
  consolidation text not null default 'consolidated' check (consolidation in ('consolidated','standalone')),
  source_filing_id uuid not null references filings(id) on delete cascade,
  source_fact_id uuid references xbrl_facts(id) on delete set null,
  source_page int,                        -- for PDF extraction
  method text not null check (method in ('xbrl','pdf_table','derived','manual')),
  mapping_version text not null,
  is_restated boolean not null default false,
  known_from timestamptz not null default now(),   -- point-in-time: what was known when
  known_to timestamptz,
  qc_status text not null default 'unchecked' check (qc_status in ('unchecked','passed','flagged','rejected')),
  qc_flags text[] not null default '{}',  -- 'yoy_jump', 'margin_out_of_range', 'bs_not_balanced'
  created_at timestamptz not null default now()
);
create unique index financial_values_current
  on financial_values (company_id, line_item_code, fiscal_year, fiscal_period, consolidation)
  where known_to is null;
create index on financial_values (company_id, fiscal_year);
create index on financial_values (source_filing_id);
create index on financial_values (qc_status) where qc_status <> 'passed';

-- corporate actions (could-haves; table now so the schema is stable)
create table dividends (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references companies(id) on delete cascade,
  kind text not null check (kind in ('interim','final','quarterly','special','annual','other')),
  status text not null check (status in ('announced','paid','cancelled')),
  amount_per_share numeric(20,8) not null, -- per-share amounts are fractional; cents would lose precision
  currency char(3) not null,
  announced_on date,
  ex_date date,
  record_date date,
  pay_date date,
  source_filing_id uuid references filings(id) on delete set null,
  evidence_quote text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index on dividends (company_id, ex_date desc);
create index on dividends (source_filing_id);
create trigger dividends_updated before update on dividends for each row execute function set_updated_at();

-- ───────────────────────── ingest bookkeeping ─────────────────────────

create table ingest_cursors (
  source_id uuid primary key references sources(id) on delete cascade,
  cursor jsonb not null default '{}',     -- last EDGAR index date, last ESEF page, ...
  last_success_at timestamptz,
  last_error text,
  updated_at timestamptz not null default now()
);

create table jobs (                        -- simple Postgres queue (FOR UPDATE SKIP LOCKED), no Redis
  id uuid primary key default gen_random_uuid(),
  kind text not null,                     -- 'fetch_filing', 'convert', 'chunk_embed', 'extract_xbrl', 'qc'
  payload jsonb not null,
  dedupe_key text unique,                 -- e.g. 'convert:<filing_id>:<converter_version>'
  status text not null default 'queued' check (status in ('queued','running','done','failed','dead')),
  attempts smallint not null default 0,
  run_after timestamptz not null default now(),
  locked_at timestamptz,
  last_error text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index on jobs (status, run_after) where status in ('queued','failed');

-- coverage universe: self-hosters choose what to ingest (e.g. S&P 500 + STOXX 600)
create table universes (
  id uuid primary key default gen_random_uuid(),
  key text not null unique,
  name text not null,
  created_at timestamptz not null default now()
);
create table universe_members (
  universe_id uuid not null references universes(id) on delete cascade,
  company_id uuid not null references companies(id) on delete cascade,
  primary key (universe_id, company_id)
);
create index on universe_members (company_id);

-- ───────────────────────── users (optional, for keys and saved work) ─────────────────────────

create table users (
  id uuid primary key default gen_random_uuid(),
  email text not null unique,
  display_name text,
  auth_provider text not null check (auth_provider in ('oidc','email_code')),
  auth_subject text not null,
  role text not null default 'student' check (role in ('student','instructor','admin')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (auth_provider, auth_subject)
);
create trigger users_updated before update on users for each row execute function set_updated_at();

create table api_keys (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references users(id) on delete cascade,
  name text not null,
  key_prefix char(8) not null,            -- shown in UI
  key_hash text not null unique,          -- argon2/sha256 of the secret; secret shown once
  last_used_at timestamptz,
  revoked_at timestamptz,
  created_at timestamptz not null default now()
);
create index on api_keys (user_id);

create table watchlists (
  user_id uuid not null references users(id) on delete cascade,
  company_id uuid not null references companies(id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (user_id, company_id)
);
create index on watchlists (company_id);

create table saved_searches (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references users(id) on delete cascade,
  name text not null,
  query jsonb not null,                   -- filters + text query, re-runnable for reproducible coursework
  created_at timestamptz not null default now()
);
create index on saved_searches (user_id);

create table missing_filing_reports (
  id uuid primary key default gen_random_uuid(),
  user_id uuid references users(id) on delete set null,
  company_id uuid not null references companies(id) on delete cascade,
  description text not null,
  status text not null default 'open' check (status in ('open','resolved','rejected')),
  created_at timestamptz not null default now()
);
create index on missing_filing_reports (company_id);
create index on missing_filing_reports (user_id);
