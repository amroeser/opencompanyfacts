-- Prediction markets with a company or macro link (app/prediction_markets): Polymarket (Gamma API) and Kalshi (public
-- market data API). Prices are third-party market prices, shown with the source and a link, never exported
-- (app/exports.py). Only new tables: applied with lock_timeout and retries by app.worker migrate.
create table if not exists prediction_markets (
  id bigserial primary key,
  source text not null check (source in ('polymarket', 'kalshi')),
  source_id text not null,                  -- Polymarket market id, Kalshi market ticker
  event_id text,
  event_title text,
  question text not null,
  outcome text,                             -- the outcome whose price is stored as the probability ('Yes')
  url text not null,
  category text,
  tags text[] not null default '{}',
  theme text,                               -- fed_rates | inflation | recession | tariffs | elections | company (rules in app/prediction_markets)
  company_id uuid references companies(id) on delete set null,
  match_rule text,                          -- how the company was found ('alias:tesla')
  end_date timestamptz,
  status text not null default 'open' check (status in ('open', 'closed')),
  probability real,                         -- latest price of the outcome, 0..1
  volume_usd double precision,
  volume_24h_usd double precision,
  liquidity_usd double precision,
  first_seen timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (source, source_id)
);
create index if not exists prediction_markets_company on prediction_markets (company_id) where company_id is not null;
create index if not exists prediction_markets_theme on prediction_markets (theme, status);

create table if not exists prediction_market_days (
  market_id bigint not null references prediction_markets(id) on delete cascade,
  day date not null,                        -- UTC day of the reading (the last reading of the day wins)
  probability real not null,
  volume_usd double precision,
  liquidity_usd double precision,
  primary key (market_id, day)
);
