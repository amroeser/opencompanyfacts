-- Last four quarters (trailing twelve months) of SEC filers, from the XBRL figures of their 10-K and 10-Q (app.ttm).
create table if not exists company_ttm (
  company_id uuid not null references companies(id) on delete cascade,
  line_item_code text not null,
  value numeric not null,
  currency char(3) not null,
  period_end date not null,
  fy_end date not null,
  accession text not null,
  computed_at timestamptz not null default now(),
  primary key (company_id, line_item_code)
);
create table if not exists company_ttm_checked (
  company_id uuid primary key references companies(id) on delete cascade,
  checked_at timestamptz not null default now()
);
-- what a stored multiple is based on: 'ttm' (last four quarters) or 'fy' (fiscal year), and where that period ends
alter table market_metrics add column if not exists basis text;
alter table market_metrics add column if not exists basis_end date;
