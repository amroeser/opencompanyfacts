-- 0047: daily FX reference rates and government yield curves (app.rates), and equity/debt instruments per company
-- from ESMA FIRDS with issuer LEIs from GLEIF level-2 data (app.instruments). Idempotent.

create table if not exists fx_rates (
  source    text not null,                 -- 'ecb'
  base      text not null,                 -- 'EUR'
  currency  text not null,                 -- ISO 4217
  day       date not null,
  rate      numeric not null,              -- units of currency per one unit of base
  primary key (source, base, currency, day)
);
create index if not exists fx_rates_day on fx_rates (source, day desc);

create table if not exists yield_curves (
  id          text primary key,            -- ecb_aaa, ecb_all, bbk_bund, ust_par
  label       text not null,
  source      text not null,
  source_url  text not null,
  licence     text not null,
  kind        text not null check (kind in ('spot', 'zero', 'par')),
  currency    text not null,
  country     text,
  updated_at  timestamptz
);

create table if not exists yield_curve_points (
  curve_id      text not null references yield_curves(id) on delete cascade,
  day           date not null,
  tenor_months  numeric not null,          -- 1.5 for the Treasury's 6-week bill
  value         numeric not null,          -- per cent
  primary key (curve_id, day, tenor_months)
);
create index if not exists yield_curve_points_day on yield_curve_points (curve_id, day desc);
create index if not exists yield_curve_points_tenor on yield_curve_points (curve_id, tenor_months, day);

create table if not exists instruments (
  company_id        uuid not null references companies(id) on delete cascade,
  isin              text not null,
  lei               text not null,         -- issuer LEI as in FIRDS
  issuer_name       text,                  -- legal name from GLEIF when a subsidiary issued (null: the company itself)
  issuer_relation   text not null check (issuer_relation in ('self', 'subsidiary')),
  full_name         text,
  short_name        text,
  cfi               text,                  -- ISO 10962 classification
  asset_class       text not null check (asset_class in ('equity', 'debt', 'other')),
  debt_type         text,                  -- bond, convertible, medium-term note, money market, ...
  currency          text,
  maturity_date     date,                  -- null: perpetual or not stated
  fixed_rate        numeric,               -- coupon in per cent (FIRDS 'fixed rate'); null for floating notes
  floating          jsonb,                 -- FIRDS floating-rate fields (reference rate, term, spread) when given
  seniority         text,                  -- senior, mezzanine, subordinated, junior
  nominal_total     numeric,               -- total issued nominal amount, in currency
  nominal_unit      numeric,               -- denomination
  first_trade_date  date,
  termination_date  date,
  venues            text[] not null default '{}',   -- MICs of the trading venues with a FIRDS record
  status            text not null check (status in ('active', 'terminated')),
  rca               text,                  -- relevant competent authority (country)
  published_at      timestamptz,           -- FIRDS publication of the record used
  fetched_at        timestamptz not null default now(),
  primary key (company_id, isin)
);
create index if not exists instruments_isin on instruments (isin);
create index if not exists instruments_debt on instruments (company_id, asset_class, maturity_date);

create table if not exists instrument_lookups (
  company_id   uuid primary key references companies(id) on delete cascade,
  looked_at    timestamptz not null,
  leis         int not null,               -- own LEI + GLEIF ultimate children queried
  records      int not null,               -- FIRDS records read (one per ISIN and venue)
  instruments  int not null,
  truncated    boolean not null default false,
  result       text
);
