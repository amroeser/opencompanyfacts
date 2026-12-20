-- 0097: public track record. Consensus snapshots against the figures reported later, company guidance
-- against the reported figures, and own signals (point-in-time fair value, Piotroski F, decision support) with a rule
-- fixed when the signal is recorded and resolved later as yes / no / void (app/accuracy, docs/methods/accuracy.md).
-- New tables only: no rewrite of existing ones. Applied with lock_timeout and retries by app.worker migrate.

-- one row per consensus value (snapshot x label x fiscal year x period) that names a reported metric
create table if not exists accuracy_consensus (
  snapshot_id         uuid not null references consensus_snapshots(id) on delete cascade,
  label               text not null,
  fiscal_year         int not null,
  period              text not null,
  company_id          uuid not null references companies(id) on delete cascade,
  metric              text not null,
  as_of               date,
  consensus_mean      double precision,          -- in full units of the reported currency (after the scale rule)
  n_analysts          int,
  scale               double precision,          -- factor applied to the issuer's figure (1e6 for "EUR m", ...)
  scale_basis         text,                      -- unit | label | prior_year | per_share
  line_item_code      text,
  actual              double precision,          -- first published value of the period (point in time)
  currency            char(3),
  reported_on         date,                      -- release date of the filing that first published the actual
  report_filing_id    uuid references filings(id) on delete set null,
  surprise_pct        double precision,          -- (actual - consensus) / |consensus| * 100
  abs_error           double precision,          -- |actual - consensus|, currency units (per share for EPS / DPS)
  abs_pct_error       double precision,          -- |actual - consensus| / |actual| * 100
  direction           text check (direction in ('beat', 'miss', 'inline', 'above', 'below')),
  status              text not null check (status in ('resolved', 'pending', 'void')),
  void_reason         text,
  last_before_report  boolean not null default false,  -- latest snapshot before the report: the one the aggregates count
  recorded_before_report boolean,                -- retrieved by this instance before the report was published
  rule_version        text not null,
  checked_at          timestamptz not null default now(),
  primary key (snapshot_id, label, fiscal_year, period)
);
create index if not exists accuracy_consensus_company on accuracy_consensus (company_id, reported_on desc);
create index if not exists accuracy_consensus_metric on accuracy_consensus (metric, status) where last_before_report;

-- one row per guidance statement, the outcome of app.guidance.evaluate.check stored for aggregation
create table if not exists accuracy_guidance (
  statement_id        uuid primary key references guidance_statements(id) on delete cascade,
  company_id          uuid not null references companies(id) on delete cascade,
  metric              text not null,
  fiscal_year         int,
  published_at        timestamptz,
  status              text not null check (status in ('within', 'above', 'below', 'pending', 'not_checkable', 'void')),
  label               text,                      -- met | beat | missed | above | below
  actual              double precision,
  rule                text,
  reason              text,
  reported_on         date,
  rule_version        text not null,
  checked_at          timestamptz not null default now()
);
create index if not exists accuracy_guidance_company on accuracy_guidance (company_id, fiscal_year desc);
create index if not exists accuracy_guidance_metric on accuracy_guidance (metric, status);

-- own signals with the rule fixed when the signal is recorded; resolved after the horizon as yes / no / void
create table if not exists accuracy_signals (
  id                  bigserial primary key,
  signal              text not null,             -- fair_value_under, fair_value_over, piotroski_high, piotroski_low, dss_strong, dss_weak
  origin              text not null check (origin in ('live', 'reconstructed')),
  company_id          uuid not null references companies(id) on delete cascade,
  issued_on           date not null,             -- the day the signal could first be known (report date, run date)
  horizon_months      smallint not null,
  expectation         text not null check (expectation in ('outperform', 'underperform')),
  rule_version        text not null,
  rule                text not null,             -- the rule in words, as fixed when the row was recorded (English)
  basis               jsonb not null default '{}',  -- what triggered it: value, price, fair value, fiscal year, filing
  due_on              date not null,
  benchmark_code      text,
  start_date          date,
  end_date            date,
  stock_return        double precision,
  benchmark_return    double precision,
  excess_return       double precision,
  status              text not null default 'open' check (status in ('open', 'yes', 'no', 'void')),
  void_reason         text,
  recorded_at         timestamptz not null default now(),
  resolved_at         timestamptz,
  unique (signal, company_id, issued_on, horizon_months, rule_version)
);
create index if not exists accuracy_signals_due on accuracy_signals (due_on) where status = 'open';
create index if not exists accuracy_signals_company on accuracy_signals (company_id, issued_on desc);
create index if not exists accuracy_signals_signal on accuracy_signals (signal, horizon_months, status);

-- per company: what the signal job last read (only companies with new figures are recomputed) and the latest
-- values the release gate snapshots (fair value margin, decision-support total)
create table if not exists accuracy_company_state (
  company_id          uuid primary key references companies(id) on delete cascade,
  versions_print      text,
  signals_at          timestamptz,
  fv_margin           double precision,          -- latest point-in-time fair value / price - 1
  fv_date             date,
  dss_total           double precision,          -- neutral profile, 0-100
  dss_at              timestamptz
);
