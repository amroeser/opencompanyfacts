-- migrate: no-transaction
-- News stories (app/news_cluster.py, app/news_scoring.py): items that report the same event, across outlets and
-- companies, with a source tier, an event type and two separate scores (importance, credibility), 0-100.
-- Runs statement by statement outside a transaction (app.worker migrate, marker above), so news_items, which the API
-- reads all the time, is locked only for moments: each new column is added on its own (nullable, no default, no
-- check: a catalog change without a table rewrite or scan), the checks and the foreign key follow as NOT VALID and are
-- validated separately under a lock that lets reads and writes go on, and the indexes are built CONCURRENTLY. Every
-- statement can run again (a retry after a lock timeout starts from the top).
create table if not exists news_stories (
  id              uuid primary key default gen_random_uuid(),
  title           text not null,                    -- headline of the lead item (best tier, then most severe, then first)
  lead_item_id    uuid,
  first_seen      timestamptz not null,
  last_seen       timestamptz not null,
  peak            smallint not null default 1,      -- most publishers whose first item fell within one hour
  peak_at         timestamptz,
  velocity        real,                             -- publishers per hour over the story's span (at least 1 h)
  velocity_level  text not null default 'normal' check (velocity_level in ('normal', 'elevated', 'spike')),
  item_count      integer not null default 1,       -- articles
  publisher_count integer not null default 1,       -- independent publishers: families, syndicated copies counted once
  company_count   integer not null default 1,
  phase           text not null default 'breaking' check (phase in ('breaking', 'developing', 'sustained')),
  tier            smallint check (tier between 1 and 4),  -- best source tier in the story
  event_type      text,
  importance      smallint check (importance between 0 and 100),   -- without age; the API adds recency
  credibility     smallint check (credibility between 0 and 100),
  updated_at      timestamptz not null default now()
);
create index if not exists news_stories_last_seen on news_stories (last_seen desc);

alter table news_items add column if not exists story_id uuid;
alter table news_items add column if not exists publisher_family text;   -- e.g. 'reuters', 'issuer:<company id>', 'site:example.com'
alter table news_items add column if not exists tier smallint;
alter table news_items add column if not exists event_type text;
alter table news_items add column if not exists importance smallint;
alter table news_items add column if not exists credibility smallint;
alter table news_items add column if not exists cluster_version text;    -- app.news_cluster.VERSION that placed it
alter table news_items add column if not exists clustered_at timestamptz;

alter table news_items add constraint news_items_story_id_fkey foreign key (story_id) references news_stories(id) on delete set null not valid;
alter table news_items add constraint news_items_tier_check check (tier between 1 and 4) not valid;
alter table news_items add constraint news_items_importance_check check (importance between 0 and 100) not valid;
alter table news_items add constraint news_items_credibility_check check (credibility between 0 and 100) not valid;
alter table news_items validate constraint news_items_story_id_fkey;
alter table news_items validate constraint news_items_tier_check;
alter table news_items validate constraint news_items_importance_check;
alter table news_items validate constraint news_items_credibility_check;

create index concurrently if not exists news_items_story on news_items (story_id);
create index concurrently if not exists news_items_unclustered on news_items (published_at) where cluster_version is null;
