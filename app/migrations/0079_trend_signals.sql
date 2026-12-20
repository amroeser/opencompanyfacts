-- Trend radar early signals (app.trends.signals): research papers (arXiv) and media headlines per theme and month,
-- and the hype phase derived from those curves and the annual-report breadth (trend_stats).
-- Counts are keyed by the topic's signature (theme_key = trend_themes.signature, or 'mega:<signature>' for a megatrend),
-- not by trend_themes.id: the topics are rebuilt as a whole (new ids) by every app.trends run, their signatures mostly stay.

-- tech and business news from the feeds in app/news_sources.json (media_feeds): metadata only, never article bodies
create table if not exists trend_media_items (
    id bigserial primary key,
    source text not null,                     -- feed key (media_feeds.feeds[].key)
    source_name text not null,
    title text not null,
    teaser text check (teaser is null or length(teaser) <= 300),   -- as given in the feed
    url text not null unique,
    published_at timestamptz not null,
    language varchar(16),
    tone real,                                -- headline tone, app.sentiment.score (the lexicon news_sentiment uses)
    lexicon text,
    fetched_at timestamptz not null default now()
);
create index if not exists trend_media_items_time on trend_media_items (published_at);

-- per theme and month: papers and headlines naming one of the theme's phrases
create table if not exists trend_signal_months (
    theme_key text not null,
    month date not null,                      -- first day of the month
    research int not null default 0,          -- arXiv papers of the embedded sample matched to it, by month of first submission
    media int not null default 0,             -- headlines (headline or teaser)
    tone_sum real not null default 0,         -- sum of the headline tones of those headlines
    media_panel int not null default 0,       -- headlines of the panel feeds only (those reaching back to the window start)
    tone_panel_sum real not null default 0,
    primary key (theme_key, month)
);

-- the normalisers: embedded sample of arXiv papers / all arXiv papers / all stored headlines / headlines of the panel feeds
create table if not exists trend_signal_totals (
    source text not null check (source in ('research', 'research_all', 'media', 'media_panel')),
    month date not null,
    total int not null,
    primary key (source, month)
);

-- the papers and headlines shown as evidence (recent ones first, then the most similar to the topic's centre)
create table if not exists trend_signal_evidence (
    theme_key text not null,
    kind text not null check (kind in ('paper', 'headline')),
    rank smallint not null,
    ref text not null,                        -- arXiv id or headline url
    title text not null,
    url text not null,
    published date not null,
    source text,
    similarity real,                          -- cosine to the topic's centre
    tone real,
    primary key (theme_key, kind, rank)
);

-- the hype phase per theme (scope 'all'), with the numbers behind it
create table if not exists trend_signal_phases (
    theme_key text primary key,
    kind text not null default 'topic' check (kind in ('topic', 'mega')),
    label text not null,
    phase text not null,                      -- trigger, peak, trough, slope, plateau or unknown
    score real,                               -- share of the phase's conditions that hold
    reasons jsonb not null,
    metrics jsonb not null,
    computed_at timestamptz not null default now()
);

-- job progress (media archive pages read, last runs)
create table if not exists trend_signal_state (
    key text primary key,
    value jsonb not null,
    updated_at timestamptz not null default now()
);
