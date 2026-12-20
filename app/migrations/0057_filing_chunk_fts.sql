-- Stored 'simple' tsvector per filing chunk (app/fts.py): /v1/search ranked exact-word matches by computing
-- to_tsvector('simple', content) for every hit at query time (statement timeouts on common words).
-- Safe on the live database: a new side table (filing_chunks itself is not rewritten, no column is added, its
-- 269k rows and their HNSW index are not touched) and a row trigger. Locks: SHARE ROW EXCLUSIVE on filing_chunks
-- for the trigger and the foreign key, milliseconds, never blocking reads (the worker applies migrations with
-- lock_timeout 5 s and retries). Rows of existing chunks and the GIN index come from the batched job
-- `python -m app.fts` (worker job "fts"), which builds the index CONCURRENTLY.
create table if not exists filing_chunk_fts (
  chunk_id uuid primary key references filing_chunks(id) on delete cascade,
  tsv tsvector not null
);

create or replace function filing_chunk_fts_sync() returns trigger language plpgsql as $$
begin
  insert into filing_chunk_fts (chunk_id, tsv) values (new.id, to_tsvector('simple', new.content))
  on conflict (chunk_id) do update set tsv = excluded.tsv;
  return null;
end $$;

drop trigger if exists filing_chunk_fts_sync on filing_chunks;
create trigger filing_chunk_fts_sync after insert or update of content on filing_chunks
  for each row execute function filing_chunk_fts_sync();
