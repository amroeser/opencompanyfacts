-- factor returns (Kenneth R. French Data Library), fund holdings (SEC Form N-PORT), headline sentiment
create table if not exists factor_returns (
  region text not null,            -- us | europe | developed
  freq text not null check (freq in ('monthly', 'daily')),
  date date not null,              -- month end (monthly) or trading day (daily)
  mkt_rf double precision,         -- decimals (0.0123 = 1.23 %)
  smb double precision,
  hml double precision,
  rf double precision,
  mom double precision,
  primary key (region, freq, date)
);

create table if not exists funds (
  id uuid primary key default gen_random_uuid(),
  series_id text,                  -- SEC series id (S000…), may be null
  filer_cik text,
  name text not null,
  report_date date,
  total_net_assets double precision,
  accession text unique not null,  -- N-PORT accession number (one filing per series and period)
  created_at timestamptz not null default now()
);
create index if not exists funds_series on funds (series_id);

create table if not exists fund_holdings (
  fund_id uuid not null references funds(id) on delete cascade,
  company_id uuid not null references companies(id) on delete cascade,
  issuer_name text not null,
  cusip text,
  isin text,
  balance double precision,
  value_usd double precision,
  pct_of_nav double precision,
  match_method text not null check (match_method in ('isin', 'cusip', 'name')),
  match_confidence real not null,
  primary key (fund_id, company_id, issuer_name)
);
create index if not exists fund_holdings_company on fund_holdings (company_id, value_usd desc);

create table if not exists news_sentiment (
  news_id uuid primary key references news_items(id) on delete cascade,
  score real not null,             -- (pos - neg) / max(1, pos + neg), range -1..1
  pos smallint not null,
  neg smallint not null,
  lexicon text not null,           -- lexicon name + version
  scored_at timestamptz not null default now()
);
