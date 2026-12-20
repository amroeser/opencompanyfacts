-- daily price bars from an opt-in provider (never exported: see app/exports.py EXCLUDED_TABLES)
create table if not exists price_bars (
  company_id uuid not null references companies(id) on delete cascade,
  symbol text not null,
  date date not null,
  open numeric(20,6),
  high numeric(20,6),
  low numeric(20,6),
  close numeric(20,6) not null,
  adj_close numeric(20,6),
  volume bigint,
  currency char(3),
  provider text not null,
  fetched_at timestamptz not null default now(),
  primary key (company_id, date, provider)
);
create index if not exists price_bars_company_date on price_bars (company_id, date desc);

-- which symbol was used per company (and why), so failures are not retried every run
create table if not exists price_symbols (
  company_id uuid primary key references companies(id) on delete cascade,
  symbol text not null,
  mic text,
  provider text not null,
  currency char(3),
  status text not null default 'ok' check (status in ('ok', 'no_data', 'error')),
  last_error text,
  last_fetched_at timestamptz
);
