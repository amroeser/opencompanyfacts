-- Shares of German issuers on a German regulated market (app.listed_universe, ESMA FIRDS). One row per share class (ISIN);
-- rows are never deleted when a share leaves the market, only their status changes.
create table if not exists company_listings (
  isin             text primary key,
  company_id       uuid not null references companies(id) on delete cascade,
  market           char(2) not null default 'DE',
  lei              text not null,                 -- issuer LEI as FIRDS reports it for this share
  full_name        text,
  cfi              text,
  venues           text[] not null default '{}',  -- regulated-market MICs with a live record
  status           text not null check (status in ('active', 'ended')),
  issuer_request   boolean not null default false, -- a venue reports that the issuer itself asked for or approved trading
  flags            text[] not null default '{}',  -- liquidation, insolvency, lei_lapsed, lei_conflict, ...
  match_method     text not null,
  first_trade_date date,
  ended_on         date,
  first_seen       timestamptz not null default now(),
  last_seen        timestamptz not null default now()
);
create index if not exists company_listings_company on company_listings (company_id);

-- companies with a share on a German regulated market now
create or replace view de_listed as
  select distinct company_id from company_listings where market = 'DE' and status = 'active';

-- app.listing reads this table; until now only the first run of app.identifiers created it (missing on a new install)
create table if not exists identifier_lookups (
  company_id uuid primary key references companies(id) on delete cascade,
  looked_up_at timestamptz not null default now(),
  isins_tried int not null default 0,
  result text not null
);
