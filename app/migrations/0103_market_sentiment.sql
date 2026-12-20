-- Market sentiment (app/market_sentiment): CFTC Commitments of Traders (public domain) and the OCF market sentiment
-- index 0-100 per region with its components (method: docs/methods/market-sentiment.md). Only new tables: applied with
-- lock_timeout and retries by app.worker migrate.
-- cot_markets, cot_positions: US government data, exported. market_sentiment: derived from provider prices, never
-- exported (app/exports.py), like market_metrics.
create table if not exists cot_markets (
  code text primary key,                    -- CFTC contract market code
  name text not null,                       -- market_and_exchange_names
  commodity_group text,
  commodity_subgroup text,
  category text not null check (category in ('equity_index', 'rates', 'fx', 'energy', 'metals', 'agriculture', 'other')),
  region text,                              -- 'US' for US equity index futures, else null
  tracked boolean not null default false,   -- among the largest contracts of its subgroup by open interest
  open_interest bigint,
  updated_at timestamptz not null default now()
);

create table if not exists cot_positions (
  code text not null references cot_markets(code) on delete cascade,
  report_date date not null,                -- Tuesday of the positions (published on Friday)
  open_interest bigint,
  noncomm_long bigint,
  noncomm_short bigint,
  noncomm_spread bigint,
  comm_long bigint,
  comm_short bigint,
  nonrept_long bigint,
  nonrept_short bigint,
  net_spec bigint,                          -- non-commercial long minus short
  net_spec_share real,                      -- net_spec / open interest
  fetched_at timestamptz not null default now(),
  primary key (code, report_date)
);

create table if not exists market_sentiment (
  region text not null,                     -- 'US', 'DE', 'EU'
  date date not null,
  score real not null,                      -- 0..100, mean of the component percentiles
  components jsonb not null,                -- {key: {raw, percentile, window, observations}}
  n_components int not null,
  computed_at timestamptz not null default now(),
  primary key (region, date)
);
