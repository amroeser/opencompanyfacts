-- Price loading with explicit outcomes per symbol (app.prices): ok | not_found | rate_limited | error.
-- Before, a download that lost every retry looked like "no data" and the whole batch was marked no_data and skipped
-- for good. Now only a confirmed not_found marks a symbol without prices, and only until retry_after (30 days);
-- errors and rate limits are tried again in the next run, after the third failure in a row with a growing pause.
-- Rows marked no_data before this change carry no outcome (last_outcome null) and no pause: the job treats them as due
-- (rule in app/prices/__main__.py candidates()), so they are checked again without a one-off update here.
-- Small table (one row per company with a ticker): adding nullable columns and a default is a catalogue change.
alter table price_symbols add column if not exists last_outcome text;
alter table price_symbols add column if not exists fail_count int not null default 0;
alter table price_symbols add column if not exists retry_after timestamptz;
alter table price_symbols add column if not exists last_ok_at timestamptz;

-- circuit breaker state per provider (app/prices/gate.py), read by the next run and by /v1/prices/status
create table if not exists price_providers (
  provider text primary key,
  consecutive_failures int not null default 0,
  open_until timestamptz,
  last_error text,
  last_error_at timestamptz,
  last_ok_at timestamptz,
  updated_at timestamptz not null default now()
);

-- one row per price run and per market-metrics refresh (degraded: the coverage gate kept the previous values)
create table if not exists price_runs (
  id bigserial primary key,
  kind text not null,                 -- prices | market_metrics
  started_at timestamptz not null default now(),
  finished_at timestamptz not null default now(),
  providers text,
  targets int,
  ok int,
  not_found int,
  rate_limited int,
  error int,
  skipped int,
  reloaded int,
  coverage real,
  degraded boolean not null default false,
  note text
);
create index if not exists price_runs_kind_started on price_runs (kind, started_at desc);
