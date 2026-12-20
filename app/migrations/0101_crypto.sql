-- Crypto assets, their daily closes and companies' crypto holdings (app/crypto). Only new tables: applied with lock_timeout
-- and retries by app.worker migrate like every migration.
-- crypto_assets, crypto_prices: provider data (CoinPaprika free plan with attribution, CoinGecko fallback), shown with the
-- attribution, never exported (app/exports.py). company_crypto_holdings: read from public SEC XBRL frames and from the
-- companies' own report text, exported like other filing data.
create table if not exists crypto_assets (
  id text primary key,                      -- CoinPaprika coin id, e.g. 'btc-bitcoin'
  symbol text not null,                     -- 'BTC'
  name text not null,
  rank int,                                 -- market-cap rank at the provider on the last run
  tracked boolean not null default false,   -- in the automatic top list (CRYPTO_TOP_N largest, rules in app/crypto)
  excluded_reason text,                     -- 'pegged' (stablecoin) or 'derivative' (wrapped or staked copy of a larger asset)
  market_cap_usd double precision,
  provider_ids jsonb not null default '{}', -- ids of the same coin at other providers ({"coingecko": "bitcoin"})
  first_seen timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists crypto_assets_symbol on crypto_assets (symbol);

create table if not exists crypto_prices (
  asset_id text not null references crypto_assets(id) on delete cascade,
  date date not null,                       -- UTC day; close = the provider's price at 00:00 UTC of the next day
  close_usd double precision not null,
  volume_usd double precision,
  market_cap_usd double precision,
  provider text not null,
  fetched_at timestamptz not null default now(),
  primary key (asset_id, date)
);

create table if not exists company_crypto_holdings (
  id bigserial primary key,
  company_id uuid not null references companies(id) on delete cascade,
  as_of date not null,                      -- balance-sheet date of the report
  asset text not null,                      -- 'BTC', 'ETH' or 'CRYPTO' (all crypto assets, no split given)
  quantity double precision,                -- units, when the report states them
  fair_value double precision,
  cost_basis double precision,
  currency char(3),
  source text not null check (source in ('sec_xbrl', 'report_text')),
  concept text,                             -- XBRL concepts, or the text rule that matched
  accession text,                           -- SEC accession number
  filing_id uuid references filings(id) on delete set null,
  excerpt text,                             -- the sentence a quantity was read from
  platform_operator boolean not null default false,  -- broker or crypto platform: the value may include customers' assets
  fetched_at timestamptz not null default now(),
  unique (company_id, as_of, asset, source)
);
create index if not exists company_crypto_holdings_asset on company_crypto_holdings (asset, as_of desc);
create index if not exists company_crypto_holdings_company on company_crypto_holdings (company_id, as_of desc);
