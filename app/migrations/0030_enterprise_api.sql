-- Enterprise API: API key scopes/tiers/limits, usage metering, audit log.
-- Idempotent: safe to re-run.

alter table users drop constraint if exists users_auth_provider_check;
alter table users add constraint users_auth_provider_check check (auth_provider in ('oidc', 'email_code', 'api'));

alter table api_keys add column if not exists scopes text[] not null default '{read}';
alter table api_keys add column if not exists tier text not null default 'standard';
alter table api_keys drop constraint if exists api_keys_tier_check;
alter table api_keys add constraint api_keys_tier_check check (tier in ('standard', 'research', 'enterprise', 'internal'));
alter table api_keys add column if not exists rate_limit_per_min integer check (rate_limit_per_min is null or rate_limit_per_min > 0);
alter table api_keys add column if not exists daily_quota integer check (daily_quota is null or daily_quota > 0);
alter table api_keys add column if not exists expires_at timestamptz;
alter table api_keys add column if not exists description text;
alter table api_keys add column if not exists created_by text;

-- request counts per identity ('anon' or api key id), day, route template (no query strings, no IPs)
create table if not exists api_usage (
  identity text not null,
  day date not null,
  method text not null,
  route text not null,
  requests bigint not null default 0,
  errors bigint not null default 0,
  total_ms bigint not null default 0,
  primary key (identity, day, method, route)
);
create index if not exists api_usage_day on api_usage (day);

-- who did what with keys (admin actions); never stores secrets
create table if not exists api_audit_log (
  id bigserial primary key,
  at timestamptz not null default now(),
  actor text not null,
  action text not null,
  target text,
  detail jsonb not null default '{}',
  request_id text
);
create index if not exists api_audit_log_at on api_audit_log (at desc);
