-- Prediction markets (app/prediction_markets): the status comes from the source (open, closed, resolved with the
-- result, archived), and an open market that was not read again for two days becomes 'stale' instead of showing an
-- old price as if it were still trading. Small table; applied with lock_timeout and retries by app.worker migrate.
alter table prediction_markets add column if not exists result text;   -- resolved: 'Yes' or 'No'
alter table prediction_markets drop constraint if exists prediction_markets_status_check;
alter table prediction_markets add constraint prediction_markets_status_check
  check (status in ('open', 'closed', 'resolved', 'archived', 'stale'));
create index if not exists prediction_markets_refresh on prediction_markets (source, updated_at) where status = 'open';
