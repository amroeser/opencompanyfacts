"""Stored 'simple' tsvectors for search (app.fts, migration 0057): online-safe migration, fallback until ready, the
trigger keeps rows current, and the stored-vector ranking equals the old per-hit to_tsvector ranking.
DB parts skip where migration 0057 has not been applied yet; writes are rolled back.
"""
from pathlib import Path

import pytest

from app import fts
from app.db import connect

MIGRATION = Path(__file__).resolve().parents[2] / "app" / "migrations" / "0057_filing_chunk_fts.sql"


def test_migration_does_not_rewrite_or_block_filing_chunks():
    sql = MIGRATION.read_text().lower()
    code = "\n".join(line.split("--")[0] for line in sql.splitlines())
    assert "alter table filing_chunks" not in code  # no column, no rewrite of the 269k-row table (and its HNSW index)
    assert "create index" not in code  # the GIN index is built CONCURRENTLY by app.fts, outside the migration
    assert "insert into filing_chunk_fts" in code and "on conflict" in code  # trigger upserts


class _Conn:
    def __init__(self, ok):
        self.ok = ok

    def execute(self, *_):
        return self

    def fetchone(self):
        return {"ok": self.ok}


def test_readers_keep_the_expression_until_the_index_is_valid(monkeypatch):
    monkeypatch.setattr(fts, "_ready_at", None)
    monkeypatch.setattr(fts, "_checked_at", 0.0)
    assert fts.simple_sql(_Conn(False)) == ("", "to_tsvector('simple', ch.content)")
    monkeypatch.setattr(fts, "_checked_at", 0.0)
    join, vec = fts.simple_sql(_Conn(True))
    assert "filing_chunk_fts" in join and vec == "x.tsv"
    assert fts.ready(_Conn(False))  # once ready, stays ready in the process


def _has_fts(conn) -> bool:
    return conn.execute("select to_regclass('filing_chunk_fts') is not null as ok").fetchone()["ok"]


def test_trigger_keeps_vectors_current():
    with connect() as conn:
        if not _has_fts(conn):
            pytest.skip("migration 0057 not applied")
        cid = conn.execute("select id from filing_chunks limit 1").fetchone()["id"]
        conn.execute("update filing_chunks set content = 'zzqxtoken Umsatzerlöse' where id = %s", (cid,))
        row = conn.execute("select tsv::text as t from filing_chunk_fts where chunk_id = %s", (cid,)).fetchone()
        assert row and "zzqxtoken" in row["t"] and "umsatzerlöse" in row["t"]
        conn.rollback()


@pytest.mark.parametrize("q", ["lithography", "Umsatzerlöse", "net debt"])
def test_stored_ranking_equals_the_expression_ranking(q):
    with connect() as conn:
        if not _has_fts(conn) or not conn.execute(
                "select coalesce((select indisvalid from pg_index where indexrelid = to_regclass(%s)), false) as ok",
                (fts.INDEX,)).fetchone()["ok"]:
            pytest.skip("filing_chunk_fts not backfilled yet")
        old = {r["id"]: r["r"] for r in conn.execute(
            """select id::text, greatest(ts_rank_cd(tsv, websearch_to_tsquery('english', %(q)s)),
                                         ts_rank_cd(to_tsvector('simple', content), websearch_to_tsquery('simple', %(q)s))) as r
               from filing_chunks where tsv @@ websearch_to_tsquery('english', %(q)s)
                  or to_tsvector('simple', content) @@ websearch_to_tsquery('simple', %(q)s)""", {"q": q}).fetchall()}
        new = {r["id"]: r["r"] for r in conn.execute(
            """with e as (select id, ts_rank_cd(tsv, websearch_to_tsquery('english', %(q)s)) as r from filing_chunks
                          where tsv @@ websearch_to_tsquery('english', %(q)s)),
                    s as (select chunk_id as id, ts_rank_cd(tsv, websearch_to_tsquery('simple', %(q)s)) as r from filing_chunk_fts
                          where tsv @@ websearch_to_tsquery('simple', %(q)s))
               select id::text, max(r) as r from (select * from e union all select * from s) u group by id""", {"q": q}).fetchall()}
        assert old == new
