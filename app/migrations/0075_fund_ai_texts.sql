-- AI assessment of a fund (app.funds.assess): written on request from the stored figures only, kept per filing and language,
-- shown on the fund page and, when asked for, as a marked chapter of the fund report.
create table if not exists fund_ai_texts (
    fund_id uuid not null references funds(id) on delete cascade,     -- the filing the facts came from (newest of the series then)
    language text not null check (language in ('de', 'en')),
    text text not null,
    facts jsonb not null,               -- the numbered facts the model saw, for the citations
    "check" jsonb not null,             -- citations, unverified numbers, removed sentences
    ai jsonb not null,                  -- provider, model, tokens
    created_at timestamptz not null default now(),
    primary key (fund_id, language)
);
