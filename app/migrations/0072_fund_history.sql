-- Fund history (app.funds.history): every N-PORT quarter since 2019q4, not only the newest. funds keeps one row per filing,
-- so a series' filings in date order are its history; is_latest marks the newest of each series (company holders, search).
alter table funds add column if not exists filing_date date;
alter table funds add column if not exists sub_type text;
alter table funds add column if not exists total_assets double precision;
alter table funds add column if not exists total_liabilities double precision;
alter table funds add column if not exists is_latest boolean not null default true;
create index if not exists funds_series_date on funds (series_id, report_date desc);
create index if not exists funds_latest on funds (series_id) where is_latest;

-- what the filing says beyond the portfolio: risk figures and the shape of the bond part
alter table fund_profiles add column if not exists risk jsonb;   -- {dv01: {ccy: {3m,1y,5y,10y,30y}}, dv100, spread_ig, spread_hy, borrowings, lent_usd, level3_pct, restricted_pct, derivatives: {cat: {n, pct}}, index}
alter table fund_profiles add column if not exists debt jsonb;   -- {pct, maturity_years, coupon, default_pct, fixed_pct}: weighted by % of net assets

-- the three months of each filing: flows and gains of the fund, returns of each share class
create table if not exists fund_months (
  fund_id      uuid not null references funds(id) on delete cascade,
  month        date not null,              -- first day of the month
  sales        double precision,           -- USD sold to investors
  reinvestment double precision,           -- USD of reinvested distributions
  redemption   double precision,           -- USD redeemed
  realized     double precision,           -- net realized gain on non-derivatives, USD
  unrealized   double precision,           -- change of unrealized appreciation on non-derivatives, USD
  primary key (fund_id, month)
);

create table if not exists fund_returns (
  fund_id    uuid not null references funds(id) on delete cascade,
  class_id   text not null,
  month      date not null,
  return_pct double precision not null,    -- total return of the month in %, after the class's fees
  primary key (fund_id, class_id, month)
);

-- every issuer's weight, keyed by a hash of LEI / CUSIP issuer part / name: turnover between filings and overlap with other funds
create table if not exists fund_weights (
  fund_id uuid primary key references funds(id) on delete cascade,
  keys    bigint[] not null,
  pct     real[] not null
);

-- the funds whose portfolios overlap most, among the newest filing of each series (app.funds.peers after each load)
create table if not exists fund_peers (
  fund_id      uuid not null references funds(id) on delete cascade,
  peer_id      uuid not null references funds(id) on delete cascade,
  rank         smallint not null,
  overlap_pct  double precision not null,  -- sum of the smaller weight of each common issuer
  common       integer not null,
  primary key (fund_id, peer_id)
);

-- share classes: ticker and name from the SEC's lists (company_tickers_mf.json), fees from the prospectus data sets
create table if not exists fund_classes (
  class_id    text primary key,
  series_id   text,
  cik         text,
  ticker      text,
  name        text,
  expense_ratio    double precision,       -- total annual operating expenses after waivers, % of net assets
  expense_gross    double precision,       -- before waivers
  management_fee   double precision,
  max_sales_load   double precision,
  fees_as_of  date,
  fees_source text,
  updated_at  timestamptz not null default now()
);
create index if not exists fund_classes_series on fund_classes (series_id);
create index if not exists fund_classes_ticker on fund_classes (upper(ticker));

create table if not exists fund_quarters (
  quarter    text primary key,               -- 2019q4
  filings    integer not null,
  loaded_at  timestamptz not null default now()
);

-- words for the codes of N-PORT (asset class, issuer type, derivative, country), read from the SEC's own stylesheets
create table if not exists fund_code_labels (
  category text not null,                  -- ASSET_CATEGORY_TYPE, ISSUER_CATEGORY_TYPE, DERIV_INST_CATEGORY_TYPE, COUNTRY, ...
  code     text not null,
  label    text not null,
  primary key (category, code)
);
