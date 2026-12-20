-- Trend radar: themes that more companies name in their annual reports than a year before (app.trends).
-- Rebuilt as a whole by each run; every number links to the passages it counts.

create table if not exists trend_themes (
    id serial primary key,
    label text not null,                      -- most frequent written form of the leading phrase
    phrases text[] not null,                  -- every phrase counted for the theme (all languages)
    languages text[] not null default '{}',
    lens text,                                -- 'business' or 'reporting' (nearer business news or regulatory texts)
    reg_score real,
    news_score real,
    computed_at timestamptz not null default now()
);

-- one row per theme, scope and fiscal year. scope: 'all' or an OICS code (sector or group)
create table if not exists trend_stats (
    theme_id int not null references trend_themes(id) on delete cascade,
    scope text not null,
    year int not null,
    companies int not null,                   -- companies naming the theme in that year's annual report
    base int not null,                        -- companies with an annual report in scope that year
    panel int,                                -- companies in scope with a report that year and the year before
    gained int,                               -- of the panel: name it now, did not a year before
    lost int,                                 -- of the panel: named it a year before, not now
    expected real,                            -- net change the companies' general take-up and drop of words would give
    p_value real,                             -- two-sided test of the net change against that expectation
    q_value real,                             -- p adjusted for all themes tested in that scope and year (Benjamini-Hochberg)
    risk_share real,                          -- share of the passages that stand in the risk section
    primary key (theme_id, scope, year)
);
create index if not exists trend_stats_scope on trend_stats (scope, year);

-- the passage that counts each company for a theme and year (the first one in the report)
create table if not exists trend_mentions (
    theme_id int not null references trend_themes(id) on delete cascade,
    company_id uuid not null,
    year int not null,
    filing_id uuid not null,
    chunk_id uuid not null,
    page int,
    at int not null,                          -- character offset in the filing text
    phrase text not null,
    section text,
    snippet text not null,
    passages int not null default 1,          -- passages naming it in that report
    primary key (theme_id, company_id, year)
);
create index if not exists trend_mentions_company on trend_mentions (company_id);
