-- Digest (app/digest), fixes of round four:
-- * chat targets (Slack, Discord, Telegram) are confirmed like e-mail addresses: a 6-digit code goes to the chat and
--   has to be entered (stored only as an HMAC, with its expiry and the failed attempts);
-- * a digest that takes several chat messages is written to an outbox before the first one goes out, and each message
--   sent is recorded there at once: a retry sends only the missing messages, a rollback after sending cannot make the
--   job send the same digest twice;
-- * the per-target limits look subscriptions up by target.
-- Applied with lock_timeout and retries by app.worker migrate (small tables).
alter table digest_subscriptions add column if not exists confirm_code_hash text;
alter table digest_subscriptions add column if not exists confirm_code_expires_at timestamptz;
alter table digest_subscriptions add column if not exists confirm_attempts smallint not null default 0;
create index if not exists digest_subscriptions_target on digest_subscriptions (target) where status <> 'unsubscribed';

create table if not exists digest_outbox (
  subscription_id uuid primary key references digest_subscriptions(id) on delete cascade,
  created_at      timestamptz not null default now(),
  window_from     timestamptz,
  window_to       timestamptz,
  subject         text not null default '',
  body_text       text not null default '',
  body_html       text,
  messages        text[] not null default '{}',  -- chat: the messages in order; e-mail: empty (one mail)
  parts           int not null,                  -- sends this digest takes
  sent_parts      int not null default 0,        -- sends that went out (recorded right after each one)
  event_keys      text[] not null default '{}',  -- marked as sent once every part went out
  items           int not null default 0,
  dropped         int not null default 0,
  bytes           int
);
