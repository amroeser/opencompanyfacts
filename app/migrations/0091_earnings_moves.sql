-- Reporting days in the price moves (app/price_moves.py): an abnormal move on the trading day a results release
-- (filing type ER, IR or AR) reaches the market, or on the day after, is its own kind, earnings_move, with the release
-- that marks the day. price_move_state.rules: the version of the rules a company was computed under; a company under
-- older rules is recomputed over its whole history by the next run (no hand-run backfill).
-- Applied with lock_timeout and retries by app.worker migrate (new nullable columns: no rewrite; the check is
-- re-validated over price_move_events, which holds a few rows per company).
alter table price_move_events drop constraint if exists price_move_events_kind_check;
alter table price_move_events add constraint price_move_events_kind_check
  check (kind in ('explained', 'silent_divergence', 'earnings_move', 'news_without_move'));
alter table price_move_events add column if not exists earnings_date date;            -- trading day the release reached the market
alter table price_move_events add column if not exists earnings_kind text;            -- filing type of the release: ER, IR, AR
alter table price_move_events add column if not exists earnings_filing_id uuid references filings(id) on delete set null;
create index if not exists price_move_events_earnings on price_move_events (date desc) where kind = 'earnings_move';

alter table price_move_state add column if not exists rules smallint not null default 1;
