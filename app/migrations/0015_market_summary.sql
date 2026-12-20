-- 13F per-company aggregates (all reporting managers), so top-N storage still gives totals
create table if not exists holdings_13f_summary (
  company_id uuid not null references companies(id) on delete cascade,
  period_end date not null,
  holders int not null,
  value_usd numeric(22,2) not null,
  shares numeric(22,2),
  primary key (company_id, period_end)
);
