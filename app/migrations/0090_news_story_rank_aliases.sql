-- migrate: no-transaction
-- News stories, second round (app/news_cluster.py, app/news_scoring.py, app/routers/news.py). Outside a transaction,
-- statement by statement, indexes CONCURRENTLY (see 0087): news_items stays readable and writable throughout.
--   * rank_score: the ranking key of sort=importance, importance minus 5 points per day of age, stored so an index serves
--     it (app.news_scoring.rank_score: ordered the same at any time, so it never needs recomputing as time passes);
--   * score_version: app.news_scoring.score_version() of the stored scores; a change of the event rules or of
--     app/news_publishers.json makes the job score every story again, a slice per run (news_cluster_state);
--   * news_story_aliases: the id of a story merged into another keeps working (/v1/news/stories/{id} redirects);
--   * phase 'settled': no new article for 48 hours.
alter table news_stories add column if not exists score_version text;
alter table news_stories add column if not exists rank_score double precision;   -- importance + 5 x days since 2020-01-01 (last_seen)
alter table news_items add column if not exists rank_score double precision;     -- the same per article (published_at)

alter table news_stories drop constraint if exists news_stories_phase_check;
alter table news_stories add constraint news_stories_phase_check
  check (phase in ('breaking', 'developing', 'sustained', 'settled')) not valid;
alter table news_stories validate constraint news_stories_phase_check;

create table if not exists news_story_aliases (
  old_id    uuid primary key,                 -- id of a story that was merged into another
  story_id  uuid not null references news_stories(id) on delete cascade,
  merged_at timestamptz not null default now()
);
create index if not exists news_story_aliases_story on news_story_aliases (story_id);

create table if not exists news_cluster_state (
  key         text primary key,               -- 'recluster' (app.news_cluster.VERSION), 'rescore' (score_version)
  version     text,                           -- the version the pass works towards
  cursor_id   uuid,                           -- rescore: last story id done (stories are walked in id order)
  started_at  timestamptz,
  finished_at timestamptz,                    -- null while the pass runs
  updated_at  timestamptz not null default now()
);

create index concurrently if not exists news_items_rank on news_items (rank_score desc nulls last);
create index concurrently if not exists news_stories_rank on news_stories (rank_score desc nulls last);
