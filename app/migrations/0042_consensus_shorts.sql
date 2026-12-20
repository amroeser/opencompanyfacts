-- 0042: company-compiled analyst consensus (from issuers' own IR pages) and net short positions (regulators' open data).
-- Consensus values are research material published by the issuer and are not part of the public bulk export.

create table if not exists consensus_snapshots (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references companies(id) on delete cascade,
  as_of date,                              -- date the issuer states for the consensus, else the retrieval date
  source_url text not null,                -- page or file the values were read from
  page_url text,                           -- IR page that links to the file
  format text not null check (format in ('pdf', 'xlsx', 'xls', 'csv', 'html')),
  provider_note text,                      -- e.g. "compiled by the company from 21 analysts", "data source: Visible Alpha"
  n_analysts int,
  sha256 char(64),
  retrieved_at timestamptz not null default now(),
  unique (company_id, source_url, sha256)
);
create index if not exists consensus_snapshots_company on consensus_snapshots (company_id, as_of desc);

create table if not exists consensus_values (
  snapshot_id uuid not null references consensus_snapshots(id) on delete cascade,
  metric text not null,                    -- revenue, ebit, ebitda, adj_ebit, net_income, eps, dps, fcf, capex, net_debt, ... or 'other'
  label text not null,                     -- the issuer's own row label
  fiscal_year int not null,
  period text not null default 'FY',       -- FY, Q1..Q4, H1, H2
  unit text,                               -- EUR m, EUR, %, ...
  mean double precision,
  median double precision,
  low double precision,
  high double precision,
  n int,
  primary key (snapshot_id, label, fiscal_year, period)
);
create index if not exists consensus_values_metric on consensus_values (metric, fiscal_year);

create table if not exists consensus_ratings (
  snapshot_id uuid primary key references consensus_snapshots(id) on delete cascade,
  buy int, hold int, sell int,
  target_price_mean double precision,
  target_price_median double precision,
  target_price_low double precision,
  target_price_high double precision,
  currency text
);

create table if not exists short_positions (
  id bigserial primary key,
  regulator text not null check (regulator in ('FCA', 'AMF')),
  holder_name text not null,
  holder_lei text,
  issuer_name text not null,
  isin char(12) not null,
  company_id uuid references companies(id) on delete set null,
  position_date date not null,
  net_short_pct numeric(7, 3) not null,
  published_from date,
  published_to date,                       -- AMF: end of publication (position fell below 0.5 %)
  source_url text not null,
  retrieved_at timestamptz not null default now(),
  unique (regulator, holder_name, isin, position_date)
);
create index if not exists short_positions_company on short_positions (company_id, position_date desc);
create index if not exists short_positions_isin on short_positions (isin, position_date desc);

-- holders an operator removed on request (GDPR Art. 17/21): the daily import skips them
create table if not exists short_position_erasures (
  holder_name text primary key,
  erased_at timestamptz not null default now(),
  note text
);
