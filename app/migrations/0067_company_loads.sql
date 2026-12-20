-- Loading one company on request or at night (app.company_load), and the daily check what each listed company misses.
create table if not exists company_loads (
  id            uuid primary key default gen_random_uuid(),
  company_id    uuid not null references companies(id) on delete cascade,
  origin        text not null check (origin in ('report', 'click', 'nightly')),
  status        text not null default 'queued' check (status in ('queued', 'running', 'done', 'failed')),
  steps         jsonb not null default '[]'::jsonb,  -- [{key, label, status, seconds, note}]
  missing       jsonb not null default '[]'::jsonb,  -- what could not be found, with the reason
  report        jsonb,                               -- options of the PDF report to make when the data are there
  report_job_id uuid,
  error         text,
  created_at    timestamptz not null default now(),
  started_at    timestamptz,
  finished_at   timestamptz
);
create unique index if not exists company_loads_open on company_loads (company_id) where status in ('queued', 'running');
create index if not exists company_loads_company on company_loads (company_id, created_at desc);

create table if not exists company_completeness (
  company_id uuid primary key references companies(id) on delete cascade,
  checked_at timestamptz not null default now(),
  complete   boolean not null,
  items      jsonb not null                          -- [{key, label, ok, why, job, when}]
);
