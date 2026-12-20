-- Market overview per index (app/market_overview.py, after the prices): breadth per trading day, sector returns per
-- period (equal- and cap-weighted) and each member's period return for the heat map. Precomputed by the job, read by
-- /v1/market/breadth and /v1/market/sectors. Derived from provider prices: never exported (app/exports.py).
-- New tables only: applied with lock_timeout and retries by app.worker migrate without touching existing ones.
create table if not exists market_breadth (
  index_code text not null references indices(code) on delete cascade,
  date date not null,                      -- trading day of the index (bars of at least half its members with prices)
  members int not null,                    -- members when the row was computed
  with_price int not null,                 -- members with a bar on the day
  advancers int not null,                  -- close above the previous bar
  decliners int not null,
  unchanged int not null,
  above_50 int not null,                   -- close above the mean of the last 50 bars
  with_50 int not null,                    -- members with 50 bars (the base of above_50)
  above_200 int not null,
  with_200 int not null,
  new_highs int not null,                  -- close above every close of the previous 52 weeks
  new_lows int not null,
  with_52w int not null,                   -- members with 52 weeks of bars
  computed_at timestamptz not null default now(),
  primary key (index_code, date)
);

create table if not exists market_sector_returns (
  index_code text not null references indices(code) on delete cascade,
  period text not null check (period in ('1d', '1w', '1m', 'ytd', '1y')),
  sector_code text not null,               -- OICS sector code, 'unclassified', or '*' for the whole index
  as_of date not null,                     -- the index's latest trading day
  base_date date,                          -- returns start from the last close on or before this date
  members int not null,
  with_return int not null,
  ret_equal double precision,              -- mean of the members' returns
  ret_cap double precision,                -- weighted by market cap at the start of the period (EUR)
  cap_members int not null default 0,      -- members with a market cap (the base of ret_cap)
  cap_eur double precision,
  advancers int not null default 0,
  decliners int not null default 0,
  computed_at timestamptz not null default now(),
  primary key (index_code, period, sector_code)
);

create table if not exists market_member_returns (
  index_code text not null references indices(code) on delete cascade,
  company_id uuid not null references companies(id) on delete cascade,
  period text not null,
  as_of date not null,
  ret double precision,                    -- null: no close at the end or at the start of the period
  cap_eur double precision,                -- latest market cap in EUR (ECB rate), null without one
  sector_code text not null,
  primary key (index_code, period, company_id)
);
