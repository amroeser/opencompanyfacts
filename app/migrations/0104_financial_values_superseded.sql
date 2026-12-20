-- migrate: no-transaction
-- The correction log (app/corrections.py) walks the superseded rows of financial_values in the order of
-- greatest(known_to, created_at), id. Without an index every batch scanned the whole table (3.9 million rows); this
-- partial index holds only the superseded rows. Built CONCURRENTLY outside a transaction: reads and writes go on.
create index concurrently if not exists financial_values_superseded_seen
  on financial_values ((greatest(known_to, created_at)), id) where known_to is not null;
