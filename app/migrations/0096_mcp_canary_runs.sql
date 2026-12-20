-- MCP tool canary (app/mcp_canary.py, worker job mcp_canary, daily): one row per run with the result of every tool.
-- Operational state, never exported (app/exports.py: suffix _runs). Read by the freshness register (data kind
-- mcp_canary: newest run without failures) and by GET /v1/health/data (last run and its failures).
-- New table only: no lock on existing tables (applied with lock_timeout and retries by app.worker migrate).
set lock_timeout = '5s';
create table if not exists mcp_canary_runs (
  id bigserial primary key,
  started_at timestamptz not null,
  finished_at timestamptz not null,
  server_version text,
  transport text not null default 'in-process',     -- in-process | http
  tools_total int not null,
  tools_ok int not null,
  tools_degraded int not null,                       -- domain "no data" errors: the tool works, the example lacks data
  tools_failed int not null,
  results jsonb not null                             -- [{tool, version, status, code, ms, message}]
);
create index if not exists mcp_canary_runs_started on mcp_canary_runs (started_at desc);
