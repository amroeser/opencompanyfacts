-- Fundamentals digest (app/digest): subscriptions to a summary of what is new for followed companies, indices and saved
-- searches (filings, restatements, insider deals, holdings, guidance, regulation, consensus, news stories, price moves
-- without news), sent daily, twice daily or weekly by e-mail, Slack, Discord or Telegram. No AI in the content.
-- Operational state with addresses and webhook URLs: never exported (app/exports.py excludes the digest_ prefix).
-- Applied with lock_timeout and retries by app.worker migrate (new tables only).

create table if not exists digest_subscriptions (
  id              uuid primary key default gen_random_uuid(),
  user_id         uuid references users(id) on delete cascade,   -- set when created with an API key (saved searches need it)
  manage_hash     text not null unique,                          -- HMAC of the manage token (shown once, like an API key)
  label           text,
  lang            text not null default 'en' check (lang in ('en', 'de')),
  cadence         text not null default 'daily' check (cadence in ('daily', 'twice_daily', 'weekly')),
  send_hour       smallint not null default 7 check (send_hour between 0 and 23),   -- local hour (twice daily: and +12 h)
  weekday         smallint not null default 0 check (weekday between 0 and 6),      -- weekly: 0 = Monday
  timezone        text not null default 'Europe/Berlin',
  channel         text not null check (channel in ('email', 'slack', 'discord', 'telegram')),
  target          text not null,                                 -- e-mail address, incoming-webhook URL or Telegram chat id
  sections        text[] not null default '{}',                  -- empty: every section
  min_importance  smallint not null default 60 check (min_importance between 0 and 100),  -- news stories
  status          text not null default 'pending' check (status in ('pending', 'active', 'paused', 'unsubscribed')),
  confirm_sent_at timestamptz,                                   -- e-mail double opt-in: last confirmation mail
  confirmed_at    timestamptz,
  next_due_at     timestamptz,                                   -- next slot (UTC); null while pending
  last_sent_at    timestamptz,                                   -- end of the window of the last digest sent: the next one starts here
  last_attempt_at timestamptz,
  fail_count      smallint not null default 0,                   -- failed attempts in a row
  last_error      text,
  test_sent_at    timestamptz,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now()
);
create index if not exists digest_subscriptions_due on digest_subscriptions (next_due_at) where status = 'active';
create index if not exists digest_subscriptions_user on digest_subscriptions (user_id) where user_id is not null;
create index if not exists digest_subscriptions_confirm on digest_subscriptions (created_at) where status = 'pending';

-- what a subscription follows: companies (the watchlist), index members, saved searches (re-run at send time)
create table if not exists digest_items (
  subscription_id uuid not null references digest_subscriptions(id) on delete cascade,
  kind            text not null check (kind in ('company', 'index', 'saved_search')),
  ref             text not null,                                 -- company id, index code, saved search id
  label           text,
  primary key (subscription_id, kind, ref)
);

-- every run that sent, failed or found nothing (what was sent, how large, why it failed)
create table if not exists digest_sends (
  id              bigint generated always as identity primary key,
  subscription_id uuid not null references digest_subscriptions(id) on delete cascade,
  at              timestamptz not null default now(),
  kind            text not null default 'digest' check (kind in ('digest', 'confirm', 'test')),
  status          text not null check (status in ('sent', 'failed', 'empty')),
  window_from     timestamptz,
  window_to       timestamptz,
  items           int not null default 0,
  dropped         int not null default 0,                        -- items left out by the size limit
  bytes           int,
  error           text
);
create index if not exists digest_sends_sub on digest_sends (subscription_id, at desc);

-- dedupe: an event is sent once per subscription (filing, story, deal ...), also across sections and saved searches
create table if not exists digest_sent_events (
  subscription_id uuid not null references digest_subscriptions(id) on delete cascade,
  event_key       text not null,
  sent_at         timestamptz not null default now(),
  primary key (subscription_id, event_key)
);
create index if not exists digest_sent_events_age on digest_sent_events (sent_at);
