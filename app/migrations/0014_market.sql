-- market data from public sources: 13F holdings, insider transactions, dividends, reporting calendar, macro series
--

-- institutional managers (13F filers)
create table if not exists managers_13f (
  cik varchar(10) primary key,
  name text not null,
  is_curated boolean not null default false,   -- "superinvestor" list (curated by us, see app/holdings/curated.py)
  updated_at timestamptz not null default now()
);

-- one row per manager x security x quarter (aggregated over the 13F information table)
create table if not exists holdings_13f (
  id uuid primary key default gen_random_uuid(),
  manager_cik varchar(10) not null references managers_13f(cik) on delete cascade,
  period_end date not null,                     -- report period of the 13F
  cusip char(9) not null,
  issuer_name text not null,
  title_of_class text,
  value_usd numeric(20,2) not null,             -- as reported (USD; SEC switched from x1000 to x1 in 2023)
  shares numeric(20,2),
  share_type text,                              -- SH / PRN
  put_call text,
  company_id uuid references companies(id) on delete set null,
  match_confidence real,
  match_method text,
  accession text not null,
  unique (manager_cik, period_end, cusip, put_call, title_of_class)
);
create index if not exists holdings_13f_company on holdings_13f (company_id, period_end);
create index if not exists holdings_13f_manager on holdings_13f (manager_cik, period_end);
create index if not exists holdings_13f_cusip on holdings_13f (cusip);

-- CUSIP -> company mapping derived by name matching (cached, auditable)
create table if not exists cusip_map (
  cusip char(9) primary key,
  issuer_name text not null,
  company_id uuid references companies(id) on delete set null,
  confidence real,
  method text not null,
  updated_at timestamptz not null default now()
);
create index if not exists cusip_map_company on cusip_map (company_id);

-- insider transactions (SEC Forms 3/4/5 structured data sets)
create table if not exists insider_transactions (
  id uuid primary key default gen_random_uuid(),
  company_id uuid references companies(id) on delete cascade,
  issuer_cik varchar(10) not null,
  accession text not null,
  form text not null,
  filed_on date,
  person_name text not null,
  person_cik varchar(10),
  relationship text,                            -- Director, Officer (title), 10% owner, Other
  transaction_date date,
  transaction_code text,                        -- P purchase, S sale, A grant, M option exercise, …
  security_title text,
  shares numeric(20,4),
  price numeric(20,6),
  acquired_disposed char(1),                    -- A / D
  shares_after numeric(20,4),
  direct_indirect char(1),
  is_derivative boolean not null default false,
  source_row text not null,                     -- accession + table + row key, for dedupe
  unique (source_row)
);
create index if not exists insider_tx_company on insider_transactions (company_id, transaction_date desc);

-- reporting calendar estimates
create table if not exists reporting_calendar (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references companies(id) on delete cascade,
  report_kind text not null check (report_kind in ('annual', 'interim', 'quarterly')),
  period_end date not null,
  expected_date date not null,
  window_start date,
  window_end date,
  legal_deadline date,
  method text not null,                         -- 'cadence-median', 'legal-deadline'
  basis jsonb not null default '{}',            -- lags used, n observations, deadline rule
  computed_at timestamptz not null default now(),
  unique (company_id, report_kind, period_end)
);
create index if not exists reporting_calendar_date on reporting_calendar (expected_date);

-- macro time series cache (official open APIs)
create table if not exists macro_series (
  id text primary key,                          -- our id, e.g. 'ecb.dfr'
  label text not null,
  unit text not null,
  frequency text not null,
  source text not null,
  source_url text not null,
  licence text not null,
  updated_at timestamptz not null default now()
);
create table if not exists macro_observations (
  series_id text not null references macro_series(id) on delete cascade,
  period date not null,
  value double precision not null,
  primary key (series_id, period)
);
