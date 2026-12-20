-- Scores (Piotroski, Altman, Beneish, Open Company Facts quality) and a flat metrics table for the screener.
create table if not exists company_metrics (
  company_id uuid not null references companies(id) on delete cascade,
  fiscal_year smallint not null,
  code text not null,                      -- line item code, ratio code or score code
  kind text not null check (kind in ('line_item', 'ratio', 'score')),
  value double precision not null,
  currency char(3),                        -- only for amounts (line items in currency units)
  unit text,                               -- currency | percent | x | days | shares | score | per_share
  primary key (company_id, fiscal_year, code)
);
create index if not exists company_metrics_screen on company_metrics (code, fiscal_year, value);

create table if not exists company_scores (
  company_id uuid not null references companies(id) on delete cascade,
  fiscal_year smallint not null,
  score text not null check (score in ('piotroski', 'altman', 'beneish', 'quality')),
  value double precision,                  -- null when not applicable / not enough inputs
  zone text,                               -- e.g. safe / grey / distress, likely / unlikely manipulator, strong / weak
  model text,                              -- e.g. altman_z_prime (manufacturing), altman_z_double_prime
  n_inputs smallint,                       -- signals / variables actually computed
  applicable boolean not null default true,
  details jsonb not null default '{}',     -- full trace: every signal / variable with inputs and source filings
  computed_at timestamptz not null default now(),
  primary key (company_id, fiscal_year, score)
);
create index if not exists company_scores_score on company_scores (score, fiscal_year, value);

-- latest fiscal year with standardised data per company (default for the screener)
create or replace view company_latest_fy as
  select company_id, max(fiscal_year) as fiscal_year from company_metrics where kind = 'line_item' group by company_id;
