-- News job (app/news.py): what it remembers between runs, so that no site is asked more than needed.
create table if not exists news_hosts (
  host       text primary key,             -- host that could not be reached or asked us to wait (api.gdeltproject.org too)
  fails      smallint not null default 1,  -- failed runs in a row
  why        text,                         -- ConnectError, ConnectTimeout, ReadTimeout, HTTP 429, gdelt throttled
  retry_at   timestamptz not null,         -- not asked before
  updated_at timestamptz not null default now()
);
alter table news_targets add column if not exists http jsonb not null default '{}';            -- url -> [ETag, Last-Modified, time read]
alter table news_targets add column if not exists read_urls text[] not null default '{}';      -- release pages read (newest last)
alter table news_targets add column if not exists empty_checks smallint not null default 0;    -- searches in a row without a channel
alter table news_targets add column if not exists gdelt_at timestamptz;                        -- last GDELT answer
