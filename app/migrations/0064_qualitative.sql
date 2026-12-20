-- Qualitative analysis (app/qualitative), prepared ahead. Both tables are excluded from exports (quotes from reports, AI text).
create table if not exists qualitative_docs (
  company_id    uuid primary key references companies(id) on delete cascade,
  rules         text not null,
  input_state   text not null,          -- fingerprint of the stored inputs: an unchanged company is not read again
  evidence_hash text not null,
  doc           jsonb not null,
  as_of         date not null,
  computed_at   timestamptz not null default now()
);
create index if not exists qualitative_docs_computed on qualitative_docs (computed_at);

-- optional AI prose, one row per company, profile and evidence hash: unchanged evidence is never paid for twice
create table if not exists qualitative_ai (
  company_id    uuid not null references companies(id) on delete cascade,
  profile       text not null,
  evidence_hash text not null,
  model         text,
  doc           jsonb not null,
  cost_usd      numeric not null default 0,
  created_at    timestamptz not null default now(),
  primary key (company_id, profile, evidence_hash)
);

-- runs of the AI text: one open run per company, profile and evidence; a visitor's own key makes a private run
create table if not exists qualitative_jobs (
  id               uuid primary key default gen_random_uuid(),
  company_id       uuid not null references companies(id) on delete cascade,
  profile          text not null,
  evidence_hash    text not null,
  provider         text not null,
  status           text not null default 'queued' check (status in ('queued', 'running', 'done', 'cancelled', 'failed')),
  progress         jsonb not null default '{}'::jsonb,
  result           jsonb,
  budget_usd       numeric,
  cost_usd         numeric not null default 0,
  cancel_requested boolean not null default false,
  private          boolean not null default false,
  error            text,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now()
);
create unique index if not exists qualitative_jobs_open on qualitative_jobs (company_id, profile, evidence_hash) where status in ('queued', 'running') and not private;
