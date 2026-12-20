-- stock market indices: definitions, constituents (with provenance) and index levels
create table if not exists indices (
  code text primary key,                 -- 'DAX', 'MDAX', 'SPX' …
  name text not null,
  region text not null,                  -- 'DE', 'EU', 'US', 'GB', 'FR' …
  currency char(3),
  yahoo_symbol text,                     -- for the opt-in price provider (^GDAXI …)
  members_expected int,                  -- nominal size (40 for DAX)
  source_name text,                      -- where the constituent list comes from
  source_url text,
  source_licence text,
  members_as_of date,                    -- date the list was read
  sort_order int not null default 100
);

create table if not exists index_members (
  index_code text not null references indices(code) on delete cascade,
  company_id uuid not null references companies(id) on delete cascade,
  name_as_listed text not null,          -- company name as printed in the source list
  ticker_as_listed text,
  isin_as_listed text,
  match_method text not null check (match_method in ('isin', 'lei', 'ticker', 'cik', 'name', 'created')),
  match_confidence real not null default 1.0,
  as_of date not null,
  primary key (index_code, company_id)
);
create index if not exists index_members_company on index_members (company_id);

create table if not exists index_levels (
  index_code text not null references indices(code) on delete cascade,
  date date not null,
  open numeric(20,6), high numeric(20,6), low numeric(20,6), close numeric(20,6) not null,
  volume bigint,
  provider text not null,
  fetched_at timestamptz not null default now(),
  primary key (index_code, date, provider)
);
