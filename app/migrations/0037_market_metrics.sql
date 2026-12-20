-- Market metrics per company: latest stored close (opt-in price provider) combined with the latest annual
-- fundamentals, in the reporting currency. Derived from price data, so excluded from the open exports like price_bars.
create table if not exists market_metrics (
  company_id uuid not null references companies(id) on delete cascade,
  code text not null,                        -- market_cap, pe, pb, ev, ev_ebitda, dividend_yield, fcf_yield
  value double precision,
  currency text,                             -- reporting currency (close converted with ECB rates when needed)
  price_date date not null,
  fiscal_year smallint,
  computed_at timestamptz not null default now(),
  primary key (company_id, code)
);
create index if not exists market_metrics_code_value on market_metrics (code, value);

-- queue: jobs per company are looked up when a company page is opened (data-status, prioritise)
create index if not exists jobs_company_id on jobs ((payload ->> 'company_id'));
