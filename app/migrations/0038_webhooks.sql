-- Outgoing webhooks (filing.processed), signed with HMAC-SHA256 over "<timestamp>.<body>".
-- Admin-managed endpoints; every delivery and every attempt is logged; deliveries can be replayed.
-- Secrets are needed in clear to sign, so they are stored as given and shown once at creation (like most
-- webhook providers). These tables are operational state and never part of the open exports.

create table if not exists webhook_endpoints (
  id uuid primary key default gen_random_uuid(),
  url text not null check (url ~ '^https?://'),
  secret text not null,
  events text[] not null default '{filing.processed}',
  filter jsonb not null default '{}',          -- optional: {"company_ids": [...], "countries": [...], "types": [...]}
  description text,
  active boolean not null default true,
  created_by text not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists webhook_deliveries (
  id uuid primary key default gen_random_uuid(),
  endpoint_id uuid not null references webhook_endpoints(id) on delete cascade,
  event_id uuid not null,                      -- stable per (event, subject): one delivery per endpoint
  event text not null,
  payload jsonb not null,
  status text not null default 'pending' check (status in ('pending', 'delivered', 'dead')),
  attempts int not null default 0,
  next_attempt_at timestamptz not null default now(),
  last_status_code int,
  last_error text,
  created_at timestamptz not null default now(),
  delivered_at timestamptz,
  unique (endpoint_id, event_id)
);
create index if not exists webhook_deliveries_due on webhook_deliveries (next_attempt_at) where status = 'pending';
create index if not exists webhook_deliveries_endpoint on webhook_deliveries (endpoint_id, created_at desc);

create table if not exists webhook_attempts (
  id bigint generated always as identity primary key,
  delivery_id uuid not null references webhook_deliveries(id) on delete cascade,
  attempted_at timestamptz not null default now(),
  status_code int,
  error text,
  duration_ms int,
  replay boolean not null default false
);
create index if not exists webhook_attempts_delivery on webhook_attempts (delivery_id, attempted_at desc);

-- where the event collector stopped (filings.updated_at of the last processed filing it looked at)
create table if not exists webhook_cursor (
  id boolean primary key default true check (id),
  last_seen timestamptz not null default now()
);
insert into webhook_cursor (id) values (true) on conflict do nothing;
