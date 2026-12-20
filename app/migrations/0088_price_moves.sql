-- migrate: no-transaction
-- News and price moves (app/price_moves.py, app/news_sessions.py): the trading day a headline can move, abnormal daily
-- moves against the company's benchmark index and its own volatility, the headline that explains a move (or none), and
-- the follow-up of unexplained moves (scorecard). Derived from provider prices: never exported (app/exports.py).
-- Runs statement by statement outside a transaction (app.worker migrate, marker above, see 0087): the indexes on
-- news_items, which the API and the news job use all the time, are built CONCURRENTLY; every statement can run again.
alter table news_items add column if not exists effective_trading_day date;   -- home exchange's session alignment
create index concurrently if not exists news_items_company_effday on news_items (company_id, effective_trading_day)
  where effective_trading_day is not null;
create index concurrently if not exists news_items_effday_todo on news_items (company_id) where effective_trading_day is null;  -- the job's work list

create table if not exists price_move_events (
  id bigserial primary key,
  company_id uuid not null references companies(id) on delete cascade,
  date date not null,                                -- bar date of the move (the day of the news for news_without_move)
  kind text not null check (kind in ('explained', 'silent_divergence', 'news_without_move')),
  ret real,                                          -- daily return of the share (adjusted close where given)
  benchmark_code text references indices(code) on delete set null,
  benchmark_ret real,
  excess_ret real,                                   -- ret - benchmark_ret (ret where the benchmark has no level that day)
  sigma real,                                        -- standard deviation of the excess return, previous 60 bars
  threshold real,                                    -- max(2 %, 2 sigma)
  news_id uuid references news_items(id) on delete set null,      -- the leading headline (explained, news_without_move)
  news_count int not null default 0,                 -- matching headlines on the day and the day before
  provider text,
  detected_at timestamptz not null default now(),    -- when the job first saw the move: the scorecard's start
  later_news_id uuid references news_items(id) on delete set null, -- silent_divergence: first headline after detection
  later_lag_days smallint,                           -- trading days from the move to that headline (0: same day, indexed later)
  followup_1d boolean,                               -- null: the next trading day is not there yet
  followup_3d boolean,
  updated_at timestamptz not null default now()
);
create unique index if not exists price_move_events_move on price_move_events (company_id, date) where kind <> 'news_without_move';
create unique index if not exists price_move_events_info on price_move_events (company_id, date) where kind = 'news_without_move';
create index if not exists price_move_events_date on price_move_events (date desc);
create index if not exists price_move_events_open on price_move_events (company_id) where kind = 'silent_divergence' and followup_3d is null;

-- what the job has read per company, so a run only takes companies with new bars, new news or open follow-ups
create table if not exists price_move_state (
  company_id uuid primary key references companies(id) on delete cascade,
  last_bar_date date,
  last_news_at timestamptz,
  benchmark_code text,
  computed_at timestamptz not null default now()
);
