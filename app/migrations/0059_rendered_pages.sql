-- JavaScript-rendered pages (app/jsrender): asked for by the static jobs (issuer notices, news, consensus) when a page
-- they need is empty in its static HTML, rendered by the optional job `python -m app.jsrender` (docker/jsrender.Dockerfile).
-- New table only: no lock on any existing table.
create table if not exists rendered_pages (
  url text primary key,
  purposes text[] not null,                    -- press | notices | consensus | nav (who asked; the fastest cadence wins)
  company_id uuid references companies(id) on delete cascade,
  requested_at timestamptz not null default now(),   -- last time a job asked for it; not asked for 45 days = not rendered again
  rendered_at timestamptz,
  next_due timestamptz,                        -- when it is rendered again (app.jsrender.policy.CADENCE_DAYS / RETRY_DAYS)
  status text,                                 -- ok | empty | robots_blocked | terms_excluded | challenge | http_error | timeout | error | too_many_requests
  detail text,
  final_url text,
  html text,                                   -- rendered DOM without scripts and styles (frames appended), status ok only
  data_urls text[],                            -- JSON/XML the page loaded from allowed hosts (where its list comes from)
  requests int,                                -- requests the page made / were not made
  blocked int,
  render_ms int
);
create index if not exists rendered_pages_due on rendered_pages (next_due nulls first);
