-- Health of every news channel of a company (issuer feed, press-release list page, rendered list,
-- sitemap), written by app/news_health.py from the news job. A channel that keeps failing, answers 200 with nothing
-- in it although it had items before, or serves an HTML page (a bot check, an error page) instead of its feed is
-- seen as such instead of looking like a quiet company. retry_at makes the company due earlier than its usual
-- rotation (app.news TARGETS). New table only: no lock on existing tables (the worker applies migrations with
-- lock_timeout 5 s and retries).
create table if not exists news_target_health (
  company_id          uuid not null references companies(id) on delete cascade,
  channel             text not null,                  -- as in news_targets.feeds ('sitemap:<site>', 'rendered:<page>' or a URL)
  kind                text,                           -- feed, page, rendered, sitemap
  status              text not null default 'OK'
                      check (status in ('OK', 'STALE', 'EMPTY', 'SILENT_ZERO', 'FAILING', 'DEAD')),
  reason              text,                           -- last problem: no_answer, challenge_page, html_instead_of_feed, no_entries, no_items
  consecutive_empty   smallint not null default 0,    -- answered runs in a row without an item
  consecutive_failed  smallint not null default 0,    -- runs in a row without a usable answer
  ever_items          boolean not null default false, -- the channel has had items before (an empty answer is then suspicious)
  last_items          integer,                        -- items in the last answer
  last_ok_at          timestamptz,                    -- last usable answer (304 Not Modified included)
  last_item_at        timestamptz,                    -- publication time of the newest item seen
  last_checked_at     timestamptz not null default now(),
  retry_at            timestamptz,                    -- read again from then on (shorter than the rotation); null: usual rotation
  status_since        timestamptz not null default now(),
  primary key (company_id, channel)
);
create index if not exists news_target_health_retry on news_target_health (retry_at) where retry_at is not null;
create index if not exists news_target_health_status on news_target_health (status) where status <> 'OK';
