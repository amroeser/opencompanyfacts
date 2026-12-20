-- 0052: per-company news state, written by the news job (app/news.py). Feeds are found automatically on the
-- issuer website (companies.homepage_url) and kept here, not in the repository; last_run_at drives the rotation.
create table if not exists news_targets (
  company_id       uuid primary key references companies(id) on delete cascade,
  site             text,                        -- website the feeds were looked for on
  feeds            text[] not null default '{}', -- RSS/Atom feeds found on the issuer's own pages (robots.txt honoured)
  feeds_checked_at timestamptz,                 -- last feed discovery; repeated after FEED_RECHECK_DAYS
  query_used       text,                        -- GDELT query phrase of the last run
  last_run_at      timestamptz,
  last_kept        integer,                     -- items kept (match confidence >= 0.6) in the last run
  last_new         integer,                     -- of those, new rows
  last_note        text                         -- e.g. 'gdelt throttled', 'phrase too short'
);
create index if not exists news_targets_last_run on news_targets (last_run_at nulls first);
