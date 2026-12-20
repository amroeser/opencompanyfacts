-- Exchange closures learned from the stored prices (app/exchange_closures.py) for the holidays the rules of
-- app/market_calendar.py cannot know (lunar and announced ones: Lunar New Year, Chuseok, Diwali, Eid, Golden Weeks,
-- Jewish holidays, election days). 'learned': a weekday on which the exchange's main index and more than 90 % of its
-- shares had no bar although the neighbouring sessions had them; 'pattern': a coming day closed in most past years,
-- used by the calendar only until the day is observed. Derived from provider prices: not exported (app/exports.py).
-- New tables only: no lock on existing tables (applied with lock_timeout and retries by app.worker migrate).
create table if not exists exchange_closures (
  mic            text not null,                   -- calendar MIC (aliases folded: BATS -> XNYS)
  day            date not null,
  source         text not null check (source in ('learned', 'pattern')),
  symbols        integer,                         -- learned: shares on the neighbouring sessions; pattern: years seen closed
  missing_share  real,                            -- learned: share of them without a bar that day
  index_checked  boolean not null default false,  -- the main index had levels in the window (and none that day)
  detected_at    timestamptz not null default now(),
  primary key (mic, day)
);
create index if not exists exchange_closures_source on exchange_closures (source, mic);

-- what the learning has seen per exchange: the calendar forgives an unknown holiday only after observed_until
create table if not exists exchange_calendar_state (
  mic             text primary key,
  observed_from   date,                           -- first normal session the learning has seen
  observed_until  date,                           -- last normal session: every weekday up to it is decided
  symbols         integer,                        -- shares per normal session (median of the last window)
  learned         integer,                        -- learned closures stored
  patterns        integer,                        -- projected closures stored
  rule_open_days  date[] not null default '{}',   -- rule holidays on which the shares traded as usual: a rule to check
  updated_at      timestamptz not null default now()
);
