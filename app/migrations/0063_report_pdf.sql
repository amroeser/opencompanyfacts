-- PDF investment reports (app/report_pdf), AI cost control and web research for reports. All tables are excluded from exports.
create table if not exists report_pdf_jobs (
  id              uuid primary key default gen_random_uuid(),
  company_id      uuid not null references companies(id) on delete cascade,
  research_job_id uuid references research_jobs(id) on delete set null,
  status          text not null default 'queued' check (status in ('queued', 'running', 'done', 'failed')),
  options         jsonb not null default '{}'::jsonb,
  result          jsonb,
  file            text,
  error           text,
  attempts        integer not null default 0,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now()
);
create index if not exists report_pdf_jobs_open on report_pdf_jobs (created_at) where status in ('queued', 'running');

alter table research_jobs add column if not exists options jsonb not null default '{}'::jsonb;
alter table research_jobs add column if not exists budget_usd numeric;
alter table research_jobs add column if not exists cost_usd numeric not null default 0;
alter table research_jobs add column if not exists estimate jsonb;

-- answers by the hash of everything that went into the request: an unchanged section is never paid for twice
create table if not exists ai_response_cache (
  key        text primary key,
  model      text not null,
  text       text not null,
  tokens_in  integer not null default 0,
  tokens_out integer not null default 0,
  created_at timestamptz not null default now()
);

-- claims found by the optional web research step, each with its link and date
create table if not exists report_web_claims (
  id           uuid primary key default gen_random_uuid(),
  company_id   uuid not null references companies(id) on delete cascade,
  claim        text not null,
  quote        text not null,
  url          text not null,
  title        text,
  published    text,
  retrieved_at timestamptz not null default now(),
  unique (company_id, url, claim)
);
