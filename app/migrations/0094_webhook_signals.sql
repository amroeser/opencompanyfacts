-- Webhook signal events (app/webhooks.py): price moves, important news stories, news spikes, data-health alarms.
-- One row per collector: where its scan stopped (cursor_at), when it last ran, and what it compares against
-- (data_health: the status of each data kind at the last check). Operational state, never exported (prefix webhook).
-- Applied with lock_timeout and retries by app.worker migrate.
create table if not exists webhook_signal_state (
  source      text primary key,               -- price_moves, news_stories, news_spikes, data_health
  cursor_at   timestamptz,
  last_run_at timestamptz,
  state       jsonb not null default '{}'
);
