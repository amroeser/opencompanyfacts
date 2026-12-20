"""News channel health (app/news_health.py): statuses from answers in a row, HTML instead of a feed, shorter
re-reads, rediscovery of a company's channels, and the hook in the news job."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app import news, news_health as NH
from app.db import connect

NOW = datetime(2026, 12, 14, 12, tzinfo=UTC)
FEED = "https://ir.example.com/news.rss"
RSS = b'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title></channel></rss>'
CHALLENGE = b"<!DOCTYPE html><html><head><title>Just a moment...</title></head><body>Checking your browser</body></html>"
PRESS = b"<!doctype html><html><body><ul><li>nothing dated</li></ul></body></html>"


def page(content: bytes):
    return SimpleNamespace(content=content)


def item(days_ago: float):
    return {"published_at": NOW - timedelta(days=days_ago)}


def run(prev, obs, now=NOW):
    return NH.classify(prev, obs, now)


def test_feed_with_items_is_ok_and_remembers_the_newest():
    r = run(None, NH.observe(FEED, [item(1), item(3)], page(RSS)))
    assert r["status"] == "OK" and r["kind"] == "feed" and r["ever_items"] and r["last_item_at"] == NOW - timedelta(days=1)
    assert r["retry_at"] is None and not r["rediscover"]


def test_old_items_make_a_channel_stale():
    r = run(None, NH.observe(FEED, [item(45)], page(RSS)))
    assert r["status"] == "STALE"


def test_empty_from_the_start_is_empty_not_silent():
    r = run(None, NH.observe(FEED, [], page(RSS)))
    assert r["status"] == "EMPTY" and r["reason"] == "no_entries" and r["retry_at"] is None
    r = run(r, NH.observe(FEED, [], page(RSS)))
    assert r["status"] == "EMPTY" and r["consecutive_empty"] == 2


def test_silent_zero_after_items_and_rediscovery_once():
    r = run(None, NH.observe(FEED, [item(2)], page(RSS)))
    r = run(r, NH.observe(FEED, [], page(RSS)))
    assert r["status"] == "OK" and r["consecutive_empty"] == 1 and r["retry_at"] == NOW + timedelta(hours=NH.RETRY_EMPTY_H)
    r = run(r, NH.observe(FEED, [], page(RSS)))
    assert r["status"] == "SILENT_ZERO" and r["rediscover"]
    r = run(r, NH.observe(FEED, [], page(RSS)))
    assert r["status"] == "SILENT_ZERO" and not r["rediscover"]           # only when it becomes so
    r = run(r, NH.observe(FEED, [item(0.5)], page(RSS)))
    assert r["status"] == "OK" and r["consecutive_empty"] == 0


def test_failures_count_up_to_dead_with_shorter_retries():
    r = run(None, NH.observe(FEED, [item(1)], page(RSS)))
    seen = []
    for _ in range(3):
        r = run(r, NH.observe(FEED, [], None))
        seen.append((r["status"], r["retry_at"] and round((r["retry_at"] - NOW).total_seconds() / 3600)))
    assert seen == [("FAILING", 4), ("FAILING", 8), ("DEAD", None)] and r["rediscover"] and r["reason"] == "no_answer"
    assert r["last_ok_at"] == NOW and r["ever_items"]
    r = run(r, NH.observe(FEED, [item(1)], page(RSS)))
    assert r["status"] == "OK" and r["consecutive_failed"] == 0


def test_not_modified_is_a_good_answer():
    r = run(None, NH.observe(FEED, [item(1)], page(RSS)))
    r = run(r, NH.observe(FEED, [], None, unchanged=True, prev_kind="feed"))
    assert r["status"] == "OK" and r["consecutive_empty"] == 0 and r["consecutive_failed"] == 0 and r["last_items"] == 1


def test_html_where_a_feed_was():
    o = NH.observe(FEED, [], page(CHALLENGE), prev_kind="feed")
    assert not o.answered and o.reason == "challenge_page"
    o = NH.observe(FEED, [], page(PRESS), prev_kind="feed")
    assert not o.answered and o.reason == "html_instead_of_feed"
    prev = run(None, NH.observe(FEED, [item(1)], page(RSS)))
    r = run(prev, o)
    assert r["status"] == "FAILING" and r["rediscover"] and r["kind"] == "feed"
    assert not run(r, o)["rediscover"]                                    # asked once, not every run


def test_press_list_page_is_not_a_failure():
    o = NH.observe("https://ex.com/press", [item(3)], page(PRESS))
    assert o.answered and o.kind == "page"
    o = NH.observe("https://ex.com/press", [], page(PRESS), prev_kind="page")
    assert o.answered and o.reason == "no_items"
    assert not NH.looks_like_challenge(b"<html>" + b"x" * 300_000 + b"captcha")   # a large real page that names a captcha


def test_sitemap_without_new_pages_is_fine():
    ch = "sitemap:https://ex.com"
    r = run(None, NH.observe(ch, [], None))
    assert r["status"] == "OK" and r["consecutive_empty"] == 0 and r["kind"] == "sitemap"
    r = run(None, NH.observe("rendered:https://ex.com/p", [], None))
    assert r["status"] == "EMPTY" and r["kind"] == "rendered"


def test_hook_keeps_only_what_it_needs(monkeypatch):
    monkeypatch.setattr(NH, "_pending", {})
    s = news.Session()
    s.pages[FEED] = page(RSS * 3)
    NH.record_target_result("c1", FEED, [{"published_at": NOW, "title": "t", "url": "u"}], s, 0)
    seen = NH._pending["c1"][0]
    assert seen.items == [{"published_at": NOW}] and seen.page.size == len(RSS) * 3 and not seen.unchanged
    s.unchanged = 1
    NH.record_target_result("c1", "https://x/other", [], s, 0)
    assert NH._pending["c1"][1].unchanged and NH._pending["c1"][1].page is NH._MISSING


def test_news_job_calls_the_hook_for_every_channel(monkeypatch):
    calls = []
    monkeypatch.setattr(news.news_health, "record_target_result", lambda cid, ch, items, s, u0: calls.append((cid, ch, len(items))))
    monkeypatch.setattr(news, "feeds_due", lambda *a, **k: False)
    monkeypatch.setattr(news, "feed_items", lambda name, f: [{"published_at": NOW}] if f.endswith("a.rss") else [])
    monkeypatch.setattr(news, "sitemap_items", lambda *a: [])
    monkeypatch.setattr(news.jsrender, "enabled", lambda: False)
    r = {"id": "cid", "name": "X", "feeds": ["https://x/a.rss", "sitemap:https://x"], "feeds_checked_at": NOW, "http": {}, "read_urls": []}
    res = news.read_issuer(r, {"site": "https://x", "feeds": []}, set())
    assert res.error is None and calls == [("cid", "https://x/a.rss", 1), ("cid", "sitemap:https://x", 0)]


# ───────────────────────── database ─────────────────────────

@pytest.fixture
def company():
    with connect() as conn:
        if not conn.execute("select to_regclass('news_target_health') is not null as x").fetchone()["x"]:
            pytest.skip("migration 0085 not applied")
        conn.execute("delete from companies where slug = 't-wm-news-health'")
        cid = str(conn.execute("insert into companies (slug, name, country_code) values ('t-wm-news-health', 'Feedtest AG', 'DE') returning id").fetchone()["id"])
        conn.execute("insert into news_targets (company_id, site, feeds, feeds_checked_at, last_run_at) values (%s, 'https://x', %s, now(), now())",
                     (cid, [FEED]))
        conn.commit()
    yield cid
    with connect() as conn:
        conn.execute("delete from companies where id = %s", (cid,))
        conn.commit()


def test_flush_stores_rows_and_asks_for_rediscovery(company, monkeypatch):
    monkeypatch.setattr(NH, "_pending", {})
    s = news.Session()
    with connect() as conn:
        s.pages[FEED] = page(RSS)
        NH.record_target_result(company, FEED, [item(1)], s, 0)
        rows = NH.flush(conn, company, NOW)
        conn.commit()
        assert [r["status"] for r in rows] == ["OK"]
        s.pages[FEED] = None
        for day in range(1, 4):
            NH.record_target_result(company, FEED, [], s, 0)
            rows = NH.flush(conn, company, NOW + timedelta(days=day))
            conn.commit()
        h = conn.execute("select * from news_target_health where company_id = %s", (company,)).fetchone()
        assert h["status"] == "DEAD" and h["consecutive_failed"] == 3 and h["kind"] == "feed" and h["ever_items"]
        assert conn.execute("select feeds_checked_at from news_targets where company_id = %s", (company,)).fetchone()["feeds_checked_at"] is None
        s.pages[FEED] = page(PRESS)                                     # the feed address now serves a web page
        NH.record_target_result(company, FEED, [], s, 0)
        NH.flush(conn, company, NOW + timedelta(days=5))
        h = conn.execute("select status, reason from news_target_health where company_id = %s", (company,)).fetchone()
        assert (h["status"], h["reason"]) == ("DEAD", "html_instead_of_feed")
        summary = NH.summary(conn)
        assert summary["available"] and summary["counts"]["DEAD"] >= 1
        assert any(p["slug"] == "t-wm-news-health" and p["reason"] == "html_instead_of_feed" for p in summary["problems"])
        conn.rollback()


def test_a_due_retry_makes_the_company_due_before_its_rotation(company):
    with connect() as conn:
        conn.execute("insert into indices (code, name, region) values ('T-WMH', 'Test index', 'DE') on conflict do nothing")
        conn.execute("""insert into index_members (index_code, company_id, name_as_listed, match_method, as_of)
                        values ('T-WMH', %s, 'Feedtest', 'name', current_date)""", (company,))
        conn.execute("update news_targets set last_run_at = now() - interval '2 hours' where company_id = %s", (company,))
        ids = lambda: {r["id"] for r in news.select_targets(conn, None, 100_000)}  # noqa: E731
        assert company not in ids()
        conn.execute("""insert into news_target_health (company_id, channel, status, consecutive_failed, retry_at)
                        values (%s, %s, 'FAILING', 1, now() - interval '1 minute')""", (company, FEED))
        assert company in ids()
        conn.execute("update news_targets set last_run_at = now() where company_id = %s", (company,))
        assert company not in ids()                                           # read since: not due again until its next retry
        conn.rollback()


def test_flush_survives_a_missing_table(monkeypatch):
    class Broken:
        def transaction(self):
            raise RuntimeError("no table")
    monkeypatch.setattr(NH, "_pending", {"x": [NH._Seen(FEED, [], None, False)]})
    assert NH.flush(Broken(), "x") == []
