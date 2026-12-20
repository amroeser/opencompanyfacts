-- Price moves (app/price_moves.py): the beta used for each move's excess return, and per company the base rate and the
-- lift of relevant news (last 250 judged bars) for the scorecard. Nullable columns: no table rewrite.
-- Applied with lock_timeout and retries by app.worker migrate.
alter table price_move_events add column if not exists beta real;            -- null: no benchmark that day (raw return)

alter table price_move_state add column if not exists beta real;             -- shrunk beta at the last bar (1 when too few pairs)
alter table price_move_state add column if not exists move_days int;         -- judged bars with an abnormal move
alter table price_move_state add column if not exists move_news_days int;    -- ... with a relevant headline that day or the day before
alter table price_move_state add column if not exists base_days int;         -- judged bars without one (normal days)
alter table price_move_state add column if not exists base_news_days int;    -- ... with a relevant headline that day or the day before
