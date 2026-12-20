-- Fund look-through (app.funds.lookthrough): every N-PORT filing of a quarter with its whole portfolio in figures, not only
-- the holdings that match a company stored here (fund_holdings).
alter table funds add column if not exists registrant text;
alter table funds add column if not exists is_etf boolean not null default false;
create index if not exists funds_name on funds using gin (to_tsvector('simple', name));

create table if not exists fund_profiles (
  fund_id      uuid primary key references funds(id) on delete cascade,
  positions    integer not null,
  issuers      integer not null,
  top10_pct    double precision,           -- % of net assets in the ten largest issuers
  hhi          double precision,           -- Herfindahl index of the issuers' shares of the long positions (0..1)
  effective_n  double precision,           -- 1 / hhi: equally weighted issuers with the same concentration
  matched_pct  double precision not null,  -- % of net assets in shares of companies stored here
  asset_mix    jsonb not null,             -- {N-PORT asset category: % of net assets}
  issuer_mix   jsonb not null,             -- {issuer type: %}
  country_mix  jsonb not null,             -- {ISO country: %}
  top          jsonb not null,             -- [{name, lei, cusip, asset, country, pct, value_usd, company_id}] 25 largest issuers
  updated_at   timestamptz not null default now()
);
