"""Stored 'simple' (exact-word, language-independent) full-text vectors of filing chunks, for /v1/search and friends.

Before: every query computed to_tsvector('simple', content) for each matching chunk to rank it (about 1 ms per chunk;
a common word such as "revenue" matches 20,000+ chunks, so a search took 6 CPU-s on a quiet copy and up to the API's
60 s statement timeout on the live database). Now the vector is stored once in filing_chunk_fts (migration 0057),
kept current by a trigger on filing_chunks (insert, update of content) and indexed with GIN.

    python -m app.fts                          # backfill missing rows in small batches, then build the GIN index
                                               # CONCURRENTLY (idempotent; a no-op once complete)
    python -m app.fts --drop-expression-index  # afterwards: drop the old expression index filing_chunks_tsv_simple

Readers use the stored vectors only once the index is valid (ready()); until then they keep the old expression, so
the deploy never serves partial results. Backfill batches are short transactions with a lock timeout; nothing here
locks filing_chunks against reads.
"""
from __future__ import annotations

import sys
import time

import psycopg

from app.db import DSN, connect

INDEX = "filing_chunk_fts_tsv"
OLD_EXPRESSION_INDEX = "filing_chunks_tsv_simple"
BATCH = 2000
PAUSE_S = 0.2  # between batches: the backfill stays a background trickle next to the API
RECHECK_S = 60  # while not ready, readers look again after this many seconds

_ready_at: float | None = None
_checked_at = 0.0


def ready(conn) -> bool:
    """True once filing_chunk_fts is complete and its GIN index valid (cached; once true, stays true in the process)."""
    global _ready_at, _checked_at
    if _ready_at is not None:
        return True
    now = time.monotonic()
    if now - _checked_at < RECHECK_S:
        return False
    _checked_at = now
    r = conn.execute("select coalesce((select indisvalid from pg_index where indexrelid = to_regclass(%s)), false) as ok",
                     (INDEX,)).fetchone()
    ok = bool(r["ok"] if isinstance(r, dict) else r[0])
    if ok:
        _ready_at = now
    return ok


def simple_sql(conn) -> tuple[str, str]:
    """(join, vector): SQL to add after "from filing_chunks ch" and the 'simple' tsvector expression to match/rank."""
    if ready(conn):
        return "left join filing_chunk_fts x on x.chunk_id = ch.id", "x.tsv"
    return "", "to_tsvector('simple', ch.content)"


def _missing(conn) -> int:
    return conn.execute("""select count(*) as n from filing_chunks ch
                           where not exists (select 1 from filing_chunk_fts x where x.chunk_id = ch.id)""").fetchone()["n"]


def backfill(conn, batch: int = BATCH, pause: float = PAUSE_S) -> int:
    """Insert the missing rows in id order, one short transaction per batch. Returns rows inserted."""
    done, last = 0, "00000000-0000-0000-0000-000000000000"
    while True:
        conn.execute("set local lock_timeout = '5s'")
        conn.execute("set local statement_timeout = '120s'")
        rows = conn.execute(
            """with b as (select ch.id from filing_chunks ch where ch.id > %s::uuid
                            and not exists (select 1 from filing_chunk_fts x where x.chunk_id = ch.id)
                          order by ch.id limit %s),
                    ins as (insert into filing_chunk_fts (chunk_id, tsv)
                            select ch.id, to_tsvector('simple', ch.content) from filing_chunks ch join b on b.id = ch.id
                            on conflict (chunk_id) do nothing returning chunk_id)
               select (select max(id::text) from b) as last, (select count(*) from b) as n, (select count(*) from ins) as ins""",
            (last, batch)).fetchone()
        conn.commit()
        if not rows["n"]:
            return done
        done += rows["ins"]
        last = rows["last"]
        if done and done % (batch * 25) < batch:
            print(f"  backfill: {done} rows", flush=True)
        time.sleep(pause)


def build_index() -> str:
    """CREATE INDEX CONCURRENTLY (needs autocommit; reads and writes of filing_chunks_fts go on meanwhile).
    An invalid index left by an interrupted build is dropped and built again."""
    with psycopg.connect(DSN, autocommit=True) as ac:
        state = ac.execute("select indisvalid from pg_index where indexrelid = to_regclass(%s)", (INDEX,)).fetchone()
        if state and state[0]:
            return "index valid"
        if state is not None:
            ac.execute(f"drop index concurrently if exists {INDEX}")
        ac.execute("set lock_timeout = '5s'")
        ac.execute("set maintenance_work_mem = '128MB'")
        ac.execute(f"create index concurrently if not exists {INDEX} on filing_chunk_fts using gin (tsv)")
        ac.execute("analyze filing_chunk_fts")
        return "index built"


def drop_expression_index() -> str:
    with psycopg.connect(DSN, autocommit=True) as ac:
        ok = ac.execute("select coalesce((select indisvalid from pg_index where indexrelid = to_regclass(%s)), false)",
                        (INDEX,)).fetchone()[0]
        if not ok:
            return f"{INDEX} not valid yet: kept {OLD_EXPRESSION_INDEX}"
        ac.execute("set lock_timeout = '5s'")
        ac.execute(f"drop index concurrently if exists {OLD_EXPRESSION_INDEX}")
        return f"dropped {OLD_EXPRESSION_INDEX}"


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--drop-expression-index" in argv:
        print(drop_expression_index())
        return 0
    t0 = time.monotonic()
    with connect() as conn:
        if conn.execute("select to_regclass('filing_chunk_fts') is null as missing").fetchone()["missing"]:
            print("filing_chunk_fts missing: run the migrations first (worker start)")
            return 1
        n = backfill(conn)
        missing = _missing(conn)
        conn.commit()
    print(f"backfill: {n} rows inserted, {missing} missing")
    if missing:
        return 1  # rows arrived without the trigger? run again; the index waits for a complete table
    print(build_index(), f"({time.monotonic() - t0:.0f} s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
