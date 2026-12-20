-- automated research report jobs, per-user AI credentials, more providers.
alter table ai_settings drop constraint if exists ai_settings_provider_check;
alter table ai_settings add constraint ai_settings_provider_check
    check (provider in ('off', 'anthropic', 'openai_compatible', 'ollama', 'lmstudio', 'claude_code'));

-- One row per user (API-key holder): their own provider credential, Fernet-encrypted. Never shared, never exported.
create table if not exists ai_user_credentials (
    user_id     uuid primary key references users(id) on delete cascade,
    provider    text not null check (provider in ('anthropic', 'openai_compatible', 'ollama', 'lmstudio', 'claude_code')),
    model       text,
    base_url    text,
    token_enc   text not null,
    updated_at  timestamptz not null default now()
);

create table if not exists research_jobs (
    id            uuid primary key default gen_random_uuid(),
    company_id    uuid not null references companies(id) on delete cascade,
    status        text not null default 'queued'
                  check (status in ('queued', 'running', 'paused', 'cancel_requested', 'cancelled', 'failed', 'done')),
    provider      text not null,
    model         text,
    language      text not null default 'en',
    owner         text,                         -- API key id, or a hash of the browser's job secret
    steps         jsonb not null default '[]'::jsonb,
    evidence      jsonb,
    report        jsonb,
    versions      jsonb not null default '[]'::jsonb,
    error         text,
    resume_at     timestamptz,
    budget_tokens integer,
    tokens_in     integer not null default 0,
    tokens_out    integer not null default 0,
    created_at    timestamptz not null default now(),
    updated_at    timestamptz not null default now()
);
create index if not exists research_jobs_company_idx on research_jobs (company_id, created_at desc);
