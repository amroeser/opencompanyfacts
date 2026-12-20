-- 0046: bank supervision metrics (EBA EU-wide transparency exercise, FDIC call reports) and customer/supplier
-- relations as disclosed in annual reports. Idempotent.

create table if not exists bank_metrics (
  id            bigserial primary key,
  source        text not null check (source in ('eba', 'fdic')),
  entity_id     text not null,                 -- EBA: LEI; FDIC: certificate number of the insured bank
  entity_name   text not null,
  lei           text,
  rssd          text,                          -- FDIC/FFIEC RSSD id of the bank
  holding_rssd  text,                          -- RSSD id of the top holding company (FDIC RSSDHCR)
  holding_name  text,
  company_id    uuid references companies(id) on delete set null,
  match_method  text,                          -- 'lei' | 'holding_name' | null
  ref_date      date not null,
  metric        text not null,                 -- cet1_ratio, tier1_ratio, total_capital_ratio, leverage_ratio, rwa, npl_ratio, total_assets, ...
  value         numeric not null,
  unit          text not null check (unit in ('ratio', 'eur_m', 'usd_k')),
  source_url    text not null,
  fetched_at    timestamptz not null default now(),
  unique (source, entity_id, ref_date, metric)
);
create index if not exists bank_metrics_company on bank_metrics (company_id, ref_date desc);
create index if not exists bank_metrics_lei on bank_metrics (lei);

create table if not exists supply_chain_edges (
  id                      bigserial primary key,
  company_id              uuid not null references companies(id) on delete cascade,
  relation                text not null check (relation in ('customer', 'supplier')),
  counterparty_name       text,                -- null: the filing names no counterparty ("one customer")
  counterparty_company_id uuid references companies(id) on delete set null,
  match_confidence        numeric,
  share                   numeric,             -- 0.23 = 23 %
  share_basis             text check (share_basis in ('revenue', 'purchases', 'receivables')),
  fiscal_year             int,
  filing_id               uuid not null references filings(id) on delete cascade,
  char_start              int,                 -- offset of the sentence in the filing text
  page                    int,
  sentence                text not null,       -- the disclosure, at most 400 characters
  method                  text not null,       -- extractor rule name and version
  extracted_at            timestamptz not null default now(),
  unique (filing_id, char_start, relation, counterparty_name)
);
create index if not exists supply_chain_company on supply_chain_edges (company_id, fiscal_year desc);
create index if not exists supply_chain_counterparty on supply_chain_edges (counterparty_company_id);
