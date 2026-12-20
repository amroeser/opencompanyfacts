-- 0044: cache for licensed analyst estimates (consensus, ratings, price targets) from the operator's provider.
-- Licensed data: shown on this instance only. Excluded from the bulk export (app/exports.py) and the CI fixture.
create table if not exists estimates_cache (
  company_id uuid not null references companies(id) on delete cascade,
  provider   text not null,
  payload    jsonb not null,
  fetched_at timestamptz not null default now(),
  primary key (company_id, provider)
);
create index if not exists estimates_cache_fetched_idx on estimates_cache (fetched_at);
