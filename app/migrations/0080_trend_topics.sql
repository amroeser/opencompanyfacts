-- Trend radar by topic (app.trends.topics): how close the quoted passage lies to its topic's centre, to show the most
-- typical passages first.
alter table trend_mentions add column if not exists closeness real;
alter table trend_mentions alter column phrase drop not null;

-- Optional names and one-line context written by the configured AI's cheap model (app.trends.names). Kept by the topic's
-- signature (its key phrases), so a rebuild that finds the same topic does not ask again.
create table if not exists trend_names (
    signature text primary key,
    name_en text not null,
    name_de text not null,
    summary_en text not null,
    summary_de text not null,
    model text not null,
    created_at timestamptz not null default now()
);
alter table trend_themes add column if not exists signature text;

-- in the panel (companies with a report in this year and the year before): how many named the topic the year before and
-- how many now, so the share of one and the same companies can be shown (the companies with a report differ by year)
alter table trend_stats add column if not exists panel_before int;
alter table trend_stats add column if not exists panel_now int;

-- the topic's centre in the embedding space (unit vector), so papers and headlines can be matched to a topic by meaning
alter table trend_themes add column if not exists centroid real[];
-- the megatrend a topic belongs to (Ward clustering of the topic centres), with its own name
alter table trend_themes add column if not exists parent int;
create table if not exists trend_megatrends (
    id int primary key,
    label text not null,
    phrases text[] not null default '{}',
    signature text
);
