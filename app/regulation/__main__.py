"""Fetch regulatory publications: .venv/bin/python -m app.regulation [--source KEY] [--months 12] [--reclassify]

Archive (history beyond what the feeds carry, run by hand, not by the scheduler):
    python -m app.regulation --archive --since 2025-01-01 [--source KEY]
"""
import sys
from datetime import UTC, datetime

from app.db import connect
from app.regulation.adapters import NoArchive, adapter, archive, default_since
from app.regulation.fetch import Blocked
from app.regulation.sources import SOURCES
from app.regulation.topics import RULES_VERSION, TOPICS, classify

def sync_registry(conn) -> None:
    for i, t in enumerate(TOPICS):
        conn.execute(
            """insert into reg_topics (key, name, description, sort_order) values (%s,%s,%s,%s)
               on conflict (key) do update set name = excluded.name, description = excluded.description, sort_order = excluded.sort_order""",
            (t.key, t.name, t.description, i))
    for s in SOURCES:
        conn.execute(
            """insert into reg_sources (key, name, authority, jurisdiction, access_method, url, enabled, status, status_detail, terms_note)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               on conflict (key) do update set name = excluded.name, authority = excluded.authority, jurisdiction = excluded.jurisdiction,
                 access_method = excluded.access_method, url = excluded.url, enabled = excluded.enabled,
                 status = case when excluded.enabled then reg_sources.status else excluded.status end,
                 status_detail = case when excluded.enabled then reg_sources.status_detail else excluded.status_detail end,
                 terms_note = excluded.terms_note, updated_at = now()""",
            (s.key, s.name, s.authority, s.jurisdiction, s.access_method, s.url, s.enabled,
             "new" if s.enabled else s.status_if_disabled, s.detail or None, s.terms_note or None))
    conn.commit()

# sources with many off-topic entries (all legislative procedures): keep only items that match a topic
TOPIC_REQUIRED = {"dip", "eurlex_oj", "ecb_press", "cssf", "bgbl", "hys", "eba_pubs", "curia"}


def store(conn, src, items: list[dict], *, archived: bool = False) -> int:
    """Insert or refresh items. archived=True (archive mode): an item the source already holds under another id (a feed
    GUID against a list-page URL) is skipped: same URL, or same title within a day."""
    n = 0
    for it in items:
        if (src.key in TOPIC_REQUIRED or it.get("topic_required")) and not classify(it["title"], it.get("teaser")):
            continue
        if archived and conn.execute(
                """select 1 from reg_items where source_key = %s and external_id <> %s
                     and (url = %s or (lower(trim(title)) = lower(trim(%s)) and abs(extract(epoch from published_at - %s)) <= 129600))
                   limit 1""",
                (src.key, it["external_id"], it["url"], it["title"], it["published_at"])).fetchone():
            continue
        row = conn.execute(
            """insert into reg_items (source_key, external_id, url, title, published_at, language, teaser, doc_ref, doc_type, jurisdiction)
               values (%(s)s, %(external_id)s, %(url)s, %(title)s, %(published_at)s, %(language)s, %(teaser)s, %(doc_ref)s, %(doc_type)s, %(j)s)
               on conflict (source_key, external_id) do update set title = excluded.title, url = excluded.url,
                 teaser = excluded.teaser, doc_ref = coalesce(excluded.doc_ref, reg_items.doc_ref), fetched_at = now()
               returning id, (xmax = 0) as inserted""",
            {**it, "s": src.key, "j": src.jurisdiction}).fetchone()
        tag(conn, row["id"], it["title"], it.get("teaser"))
        n += 1 if row["inserted"] else 0
    return n

def tag(conn, item_id, title: str, teaser: str | None) -> None:
    conn.execute("delete from reg_item_topics where item_id = %s", (item_id,))
    for key, score, matched in classify(title, teaser):
        conn.execute(
            "insert into reg_item_topics (item_id, topic_key, score, matched, rules_version) values (%s,%s,%s,%s,%s)",
            (item_id, key, score, matched, RULES_VERSION))

def main(argv: list[str]) -> int:
    only = argv[argv.index("--source") + 1] if "--source" in argv else None
    months = int(argv[argv.index("--months") + 1]) if "--months" in argv else 12
    since = default_since(months)
    with connect() as conn:
        sync_registry(conn)
        if "--archive" in argv:
            start = datetime.fromisoformat(argv[argv.index("--since") + 1]).replace(tzinfo=UTC) if "--since" in argv else since
            return run_archive(conn, start, only)
        if "--reclassify" in argv:
            rows = conn.execute("select id, title, teaser from reg_items").fetchall()
            for r in rows:
                tag(conn, r["id"], r["title"], r["teaser"])
            conn.commit()
            print(f"reclassified {len(rows)} items with rules {RULES_VERSION}")
            return 0
        for s in SOURCES:
            if (only and s.key != only) or not s.enabled:
                continue
            try:
                items = adapter(s)(s, since)
                new = store(conn, s, items)
                conn.execute("update reg_sources set status = 'ok', status_detail = null, last_fetched_at = now(), items_last_run = %s where key = %s",
                             (len(items), s.key))
                conn.commit()
                print(f"{s.key:12} {len(items):5} items in window, {new} new")
            except Blocked as e:
                conn.rollback()
                conn.execute("update reg_sources set status = 'bot_protection', status_detail = %s, last_fetched_at = now() where key = %s", (str(e)[:300], s.key))
                conn.commit()
                print(f"{s.key:12} blocked: {e}")
            except Exception as e:  # one broken source must not stop the run
                conn.rollback()
                conn.execute("update reg_sources set status = 'error', status_detail = %s, last_fetched_at = now() where key = %s",
                             (f"{e.__class__.__name__}: {e}"[:300], s.key))
                conn.commit()
                print(f"{s.key:12} error: {e.__class__.__name__}: {e}")
        from app.regulation.hide import hide
        print(hide(conn))
        conn.commit()
    return 0

def run_archive(conn, since: datetime, only: str | None) -> int:
    """Read each enabled source's archive (options['archive']) back to `since`, committing page by page.
    The status columns of reg_sources belong to the regular run and are left alone."""
    for s in SOURCES:
        if (only and s.key != only) or not s.enabled:
            continue
        fetched = new = 0
        try:
            for what, items in archive(s, since):
                n = store(conn, s, items, archived=True)
                conn.commit()
                fetched, new = fetched + len(items), new + n
                print(f"{s.key:14} {what[:110]:110} {len(items):5} items, {n} new", flush=True)
            print(f"{s.key:14} archive done: {fetched} items in window, {new} new", flush=True)
        except NoArchive as e:
            print(f"{s.key:14} no archive: {e}", flush=True)
        except Blocked as e:
            conn.rollback()
            print(f"{s.key:14} blocked after {fetched} items: {e}", flush=True)
        except Exception as e:  # one broken source must not stop the run
            conn.rollback()
            print(f"{s.key:14} error after {fetched} items: {e.__class__.__name__}: {e}", flush=True)
    from app.regulation.hide import hide
    print(hide(conn))
    conn.commit()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
