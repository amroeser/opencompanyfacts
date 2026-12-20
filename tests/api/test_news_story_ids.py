"""News stories, second round, in the database and the API: stable story ids (aliases after a merge), the window of
/v1/news without a company, group=story from news_stories, the re-scoring pass after a rule change, the indexable
work list of the clustering job, and migrations that run outside a transaction. Runs against the dev/CI database and
removes its rows afterwards."""
import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import news_cluster as nc
from app import news_scoring as sc
from app import worker
from app.main import app
from tests.api.test_news_stories_api import stored_story  # noqa: F401  (fixture)

client = TestClient(app)


def _conn():
    from app.db import connect
    return connect()


def _story_of(conn, item_id):
    return conn.execute("select story_id from news_items where id = %s", (item_id,)).fetchone()["story_id"]


def test_merged_story_id_redirects(stored_story):  # noqa: F811
    with _conn() as conn:
        keep = _story_of(conn, stored_story["ids"][0])
        other = _story_of(conn, stored_story["ids"][3])
        nc.merge_stories(conn, keep, [other])
        conn.commit()
        assert conn.execute("select story_id from news_story_aliases where old_id = %s", (other,)).fetchone()["story_id"] == keep
        assert not conn.execute("select 1 from news_stories where id = %s", (other,)).fetchone()
    r = client.get(f"/v1/news/stories/{other}", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"].endswith(f"/v1/news/stories/{keep}")
    r = client.get(f"/v1/news/stories/{other}")
    assert r.status_code == 200 and r.json()["story"]["id"] == str(keep)
    with _conn() as conn:
        # a later merge of keep into a third story re-points the old alias too
        third = uuid.uuid4()
        conn.execute("insert into news_stories (id, title, first_seen, last_seen) values (%s, 'x', now(), now())", (third,))
        nc.merge_stories(conn, third, [keep])
        conn.commit()
        rows = conn.execute("select old_id, story_id from news_story_aliases where old_id = any(%s)", ([other, keep],)).fetchall()
        assert {r["story_id"] for r in rows} == {third}
        conn.execute("delete from news_stories where id = %s", (third,))  # its items: set null by the fixture's cleanup
        conn.commit()


def test_news_without_company_has_a_window():
    today = datetime.now(UTC).date()
    body = client.get("/v1/news?limit=1").json()
    assert body["window_from"] == (today - timedelta(days=30)).isoformat()
    assert client.get(f"/v1/news?from={today - timedelta(days=400)}").status_code == 422
    assert client.get(f"/v1/news?from={today - timedelta(days=100)}").json()["window_from"] == str(today - timedelta(days=100))
    assert client.get("/v1/news?sort=importance&group=story").status_code == 200


def test_group_story_across_companies_reads_news_stories(stored_story):  # noqa: F811
    tag = stored_story["tag"]
    g = client.get(f"/v1/news?q={tag}&group=story&limit=50").json()
    assert g["group"] == "story" and g["total"] == 2 and len(g["items"]) == 2
    big = next(i for i in g["items"] if i["story"] and i["story"]["item_count"] == 3)
    assert big["story"]["in_list"] == 3 and big["tier"] == 2
    assert big["story"]["phase"] in ("breaking", "developing")
    imp = client.get(f"/v1/news?q={tag}&group=story&sort=importance").json()
    assert imp["total"] == 2
    # a filter that only the issuer's own item passes: the big story drops out
    only = client.get(f"/v1/news?q={tag}&group=story&min_confidence=0.95").json()
    assert only["total"] == 1


def test_items_carry_a_rank_and_sort_by_it(stored_story):  # noqa: F811
    with _conn() as conn:
        rows = conn.execute("select importance, published_at, rank_score from news_items where id = any(%s::uuid[])",
                            (stored_story["ids"],)).fetchall()
    for r in rows:
        assert r["rank_score"] == pytest.approx(sc.rank_score(r["importance"], r["published_at"]))
    items = client.get(f"/v1/news?q={stored_story['tag']}&sort=importance").json()["items"]
    with _conn() as conn:
        ranks = {str(r["id"]): r["rank_score"] for r in conn.execute(
            "select id, rank_score from news_items where id = any(%s::uuid[])", (stored_story["ids"],)).fetchall()}
    got = [ranks[i["id"]] for i in items]
    assert got == sorted(got, reverse=True)


def test_rescore_after_a_rule_change(stored_story, monkeypatch):  # noqa: F811
    with _conn() as conn:
        sid = _story_of(conn, stored_story["ids"][0])
        assert conn.execute("select score_version from news_stories where id = %s", (sid,)).fetchone()["score_version"] == sc.score_version()
        # as if the rules had changed since the last pass: the stored scores and the pass carry the old version
        conn.execute("update news_stories set score_version = 'score-old', importance = 1 where id = %s", (sid,))
        conn.execute("""insert into news_cluster_state (key, version, finished_at) values ('rescore', 'score-old', now())
                        on conflict (key) do update set version = 'score-old', finished_at = now()""")
        conn.commit()
        n = 0
        while True:
            k = nc.rescore(conn, limit=500)
            n += k
            if not k:
                break
        assert n >= 1
        row = conn.execute("select score_version, importance from news_stories where id = %s", (sid,)).fetchone()
        assert row["score_version"] == sc.score_version() and row["importance"] > 1
        st = conn.execute("select version, finished_at from news_cluster_state where key = 'rescore'").fetchone()
        assert st["version"] == sc.score_version() and st["finished_at"] is not None
        # a new rule set opens the pass again
        monkeypatch.setattr(sc, "score_version", lambda: "score-test-next")
        assert nc.rescore(conn, limit=1) == 1
        assert conn.execute("select finished_at from news_cluster_state where key = 'rescore'").fetchone()["finished_at"] is None
        conn.rollback()
        conn.execute("delete from news_cluster_state where key = 'rescore'")
        conn.commit()


def test_work_list_of_new_items_uses_the_partial_index():
    with _conn() as conn:
        conn.execute("set enable_seqscan = off")
        plan = "\n".join(r["QUERY PLAN"] for r in conn.execute(
            """explain select distinct (published_at at time zone 'UTC')::date as d from news_items
               where cluster_version is null and (%s::date is null or published_at >= %s::date)""", (None, None)).fetchall())
    assert "news_items_unclustered" in plan, plan


def test_recluster_pass_is_closed_once_no_old_item_is_left():
    with _conn() as conn:
        nc._close_recluster(conn)
        st = conn.execute("select version, finished_at from news_cluster_state where key = 'recluster'").fetchone()
        if conn.execute("select 1 from news_items where cluster_version <> %s limit 1", (nc.VERSION,)).fetchone():
            assert st is None or st["finished_at"] is None
        else:
            assert st["version"] == nc.VERSION and st["finished_at"] is not None
        conn.rollback()


# ---------------------------------------------------------------- migrations outside a transaction

def test_statements_are_split_at_line_ends():
    sql = """-- migrate: no-transaction
-- a comment; with a semicolon
create table if not exists t (a int);  -- trailing comment
alter table t add column if not exists b text;
create index concurrently if not exists t_b on t (b);
"""
    st = worker.statements(sql)
    assert len(st) == 3 and st[0].endswith("create table if not exists t (a int)") and st[2].startswith("create index")
    assert worker.CONCURRENT_INDEX.search(st[2]).group(1) == "t_b"


def test_no_transaction_migration_builds_indexes_concurrently_and_repairs_invalid_ones():
    name = f"r2tmp_{uuid.uuid4().hex[:8]}"
    sql = f"""-- migrate: no-transaction
create table if not exists {name} (id int, v int);
alter table {name} add column if not exists w int;
alter table {name} add constraint {name}_v_check check (v >= 0) not valid;
alter table {name} validate constraint {name}_v_check;
create unique index concurrently if not exists {name}_v on {name} (v);
"""
    with psycopg.connect(worker.DSN, autocommit=True) as conn:
        try:
            worker._apply_without_transaction(conn, "test", sql)
            worker._apply_without_transaction(conn, "test", sql)  # again: every statement is skipped or a no-op
            conn.execute(f"insert into {name} (id, v) values (1, 1), (2, 2)")
            # an interrupted build leaves an invalid index behind; the next run drops it and builds it again
            conn.execute(f"drop index {name}_v")
            conn.execute(f"insert into {name} (id, v) values (3, 1)")
            with pytest.raises(psycopg.Error):
                conn.execute(f"create unique index concurrently {name}_v on {name} (v)")
            assert conn.execute("select indisvalid from pg_index i join pg_class c on c.oid = i.indexrelid where c.relname = %s",
                                (f"{name}_v",)).fetchone()[0] is False
            conn.execute(f"delete from {name} where id = 3")
            worker._apply_without_transaction(conn, "test", sql)
            assert conn.execute("select indisvalid from pg_index i join pg_class c on c.oid = i.indexrelid where c.relname = %s",
                                (f"{name}_v",)).fetchone()[0] is True
        finally:
            conn.execute(f"drop table if exists {name}")


def test_story_migrations_are_marked_no_transaction():
    for f in ("0087_news_stories.sql", "0088_price_moves.sql", "0090_news_story_rank_aliases.sql"):
        sql = (worker.MIGRATIONS / f).read_text(encoding="utf-8")
        assert sql.startswith(worker.NO_TRANSACTION), f
        for st in worker.statements(sql):
            low = " ".join(st.lower().split())
            if low.startswith("create index") and "news_items" in low:
                assert "concurrently" in low, st
            if low.startswith("alter table news_items add constraint"):
                assert low.endswith("not valid"), st
            if low.startswith("alter table news_items add column"):
                assert " default " not in low and " check " not in low and " references " not in low, st
