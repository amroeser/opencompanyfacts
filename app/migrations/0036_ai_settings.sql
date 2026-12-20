-- AI provider settings (one row, admin-managed) and token usage per month/feature.
-- No prompt text and no keys in clear text are stored; api_key_enc is Fernet-encrypted (OPENCOMPANYFACTS_SECRET_KEY).
create table if not exists ai_settings (
    id                   smallint primary key default 1 check (id = 1),
    provider             text not null default 'off' check (provider in ('off', 'anthropic', 'openai_compatible', 'ollama')),
    model                text,
    cheap_model          text,
    base_url             text,
    api_key_enc          text,
    features             jsonb not null default '{}'::jsonb,
    monthly_token_budget bigint check (monthly_token_budget is null or monthly_token_budget >= 0),
    allow_byok           boolean not null default true,
    updated_at           timestamptz not null default now()
);

create table if not exists ai_usage (
    id            bigserial primary key,
    month         date not null,
    feature       text not null,
    provider      text not null,
    model         text not null,
    input_tokens  integer not null default 0,
    output_tokens integer not null default 0,
    byok          boolean not null default false,
    created_at    timestamptz not null default now()
);
create index if not exists ai_usage_month_idx on ai_usage (month, byok);
