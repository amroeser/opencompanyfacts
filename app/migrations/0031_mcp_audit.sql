-- MCP tool-call audit log. One row per tools/call: who (API key id or anon:<client>, never the key),
-- what (tool + arguments without secrets), outcome and duration. Retention: 90 days (prune via worker / cron).
create table if not exists mcp_audit (
    id           bigserial primary key,
    at           timestamptz not null default now(),
    identity     text not null,
    tier         text,
    key_prefix   text,
    tool         text not null,
    outcome      text not null,
    duration_ms  integer not null default 0,
    args         jsonb,
    detail       text,
    request_id   text
);
create index if not exists mcp_audit_at_idx on mcp_audit (at desc);
create index if not exists mcp_audit_identity_idx on mcp_audit (identity, at desc);
