"""Webhook signal events (app/webhooks.py): price moves, important stories, news spikes, data-health alarms; the
filter per endpoint, stable ids (one delivery per event and endpoint), and the admin routes."""
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import freshness
from app import webhooks as wh
from app.core.config import settings
from app.db import connect
from app.main import app

client = TestClient(app)
MARK = "r2-signals-test"
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


def test_matches():
    s = {"company_ids": {"a"}, "countries": {"DE"}, "indices": {"DAX"}, "z": -3.2}
    assert wh.matches({}, s)
    assert wh.matches({"indices": ["dax"], "countries": ["de"]}, s)
    assert not wh.matches({"indices": ["MDAX"]}, s)
    assert not wh.matches({"company_ids": ["b"]}, s)
    assert wh.matches({"min_z": 3}, s) and not wh.matches({"min_z": 4}, s)
    assert wh.matches({"min_importance": 90, "types": ["AR"]}, s)          # fields the event does not carry pass
    assert not wh.matches({"min_importance": 90}, {"importance": 80})
    assert wh.matches({"datasets": ["prices"]}, {"dataset": "prices"}) and not wh.matches({"datasets": ["news"]}, {"dataset": "prices"})
    assert wh.matches({"company_ids": ["a"]}, {"dataset": "prices"})        # a health alarm carries no company
    row = {"company_id": "a", "country_code": "DE", "type_code": "AR"}
    assert wh._matches({"types": ["AR"], "countries": ["DE"]}, row) and not wh._matches({"types": ["IR"]}, row)
    assert not wh._matches({"indices": ["DAX"]}, {**row, "indices": ["MDAX"]})


def test_health_transitions():
    before = {"prices": "OK", "news": "STALE", "fx_rates": "AGING", "macro": "CRITICAL"}
    after = {"prices": "STALE", "news": "CRITICAL", "fx_rates": "AGING", "macro": "STALE", "filings": "CRITICAL"}
    assert sorted(wh.health_transitions(before, after)) == [("news", "CRITICAL", "STALE"), ("prices", "STALE", "OK")]
    assert wh.health_transitions({}, {"prices": "CRITICAL"}) == []         # first look: nothing to compare


def test_stable_event_ids():
    assert wh.event_id("price_move.explained", "c:2026-12-14") == wh.event_id("price_move.explained", "c:2026-12-14")
    assert wh.event_id("price_move.explained", "c:2026-12-14") != wh.event_id("price_move.silent_divergence", "c:2026-12-14")


def test_signal_settings(monkeypatch):
    monkeypatch.setenv("WEBHOOKS_MOVE_MIN_Z", "2.5")
    monkeypatch.setenv("WEBHOOKS_MOVE_INDEX_ONLY", "0")
    monkeypatch.setenv("WEBHOOKS_STORY_MIN_IMPORTANCE", "bad")
    cfg = wh.signal_settings()
    assert cfg["move_min_z"] == 2.5 and not cfg["move_index_only"] and cfg["story_min_importance"] == 70


def _has(conn, table: str) -> bool:
    return conn.execute("select to_regclass(%s) is not null as x", (table,)).fetchone()["x"]


@pytest.fixture
def scene():
    with connect() as conn:
        for t in ("webhook_signal_state", "price_move_events", "news_stories", "news_story_aliases"):
            if not _has(conn, t):
                pytest.skip(f"table {t} missing")
        tag = uuid.uuid4().hex[:8]
        code, other = f"ZWH{tag[:5].upper()}", f"ZWO{tag[:5].upper()}"
        cid = conn.execute("insert into companies (slug, name, country_code) values (%s, %s, 'DE') returning id::text",
                           (f"wh-sig-{tag}", f"WH Signal {tag}")).fetchone()["id"]
        loner = conn.execute("insert into companies (slug, name, country_code) values (%s, %s, 'DE') returning id::text",
                             (f"wh-sig-loner-{tag}", f"WH Loner {tag}")).fetchone()["id"]
        for c in (code, other):
            conn.execute("insert into indices (code, name, region, sort_order) values (%s, %s, 'ZZ', 1)", (c, f"WH index {c}"))
        conn.execute("""insert into index_members (index_code, company_id, name_as_listed, match_method, as_of)
                        values (%s, %s, 'WH', 'created', current_date)""", (code, cid))
        conn.execute("delete from webhook_signal_state")
        created = datetime.now(UTC) - timedelta(hours=1)
        eps = {}
        for name, events, flt in (
                ("all", list(wh.SIGNAL_EVENTS), {"company_ids": [cid, loner]}),
                ("other_index", ["price_move.silent_divergence", "news.story.important"], {"indices": [other]}),
                ("strict", ["news.story.important", "price_move.silent_divergence"], {"company_ids": [cid], "min_importance": 90, "min_z": 6}),
                ("filings_only", ["filing.processed"], {})):
            eps[name] = conn.execute(
                """insert into webhook_endpoints (url, secret, events, filter, description, created_by, created_at)
                   values ('https://example.invalid/hook', 'whsec_t', %s, %s, %s, 'test', %s) returning id::text""",
                (events, __import__("json").dumps(flt), MARK, created)).fetchone()["id"]
        conn.commit()
        yield {"conn": conn, "cid": cid, "loner": loner, "code": code, "eps": eps, "tag": tag}
        conn.rollback()
        conn.execute("delete from webhook_endpoints where description = %s", (MARK,))
        conn.execute("delete from news_stories where title like %s", (f"%{tag}%",))
        conn.execute("delete from companies where id = any(%s::uuid[])", ([cid, loner],))
        conn.execute("delete from indices where code = any(%s)", ([code, other],))
        conn.execute("delete from webhook_signal_state")
        conn.commit()


def _deliveries(conn, ep: str) -> list[dict]:
    return conn.execute("select event, event_id::text, payload from webhook_deliveries where endpoint_id = %s order by event, created_at",
                        (ep,)).fetchall()


def test_signal_events_end_to_end(scene, monkeypatch):
    conn, cid, loner, code, eps, tag = (scene[k] for k in ("conn", "cid", "loner", "code", "eps", "tag"))
    today = date.today()
    move = """insert into price_move_events (company_id, date, kind, ret, excess_ret, sigma, threshold, news_count, detected_at)
              values (%s, %s, %s, %s, %s, 0.01, 0.02, 0, now())"""
    conn.execute(move, (cid, today - timedelta(days=1), "silent_divergence", -0.05, -0.052))    # z = -5.2
    conn.execute(move, (cid, today - timedelta(days=2), "explained", 0.04, 0.041))
    conn.execute(move, (cid, today - timedelta(days=40), "silent_divergence", 0.09, 0.09))     # backfill: no event
    conn.execute(move, (loner, today - timedelta(days=1), "silent_divergence", 0.07, 0.07))    # no index: no event
    story = """insert into news_stories (title, first_seen, last_seen, importance, credibility, event_type, publisher_count)
               values (%s, now() - interval '2 hours', now(), %s, 60, %s, 3) returning id::text"""
    s_hot = conn.execute(story, (f"Hot story {tag}", 80, "profit_warning")).fetchone()["id"]
    conn.execute(story, (f"Mild story {tag}", 50, "earnings"))
    conn.execute(story, (f"Life story {tag}", 95, "lifestyle"))
    fams = ["reuters", "dpa", "handelsblatt"]
    for i in range(6):
        conn.execute("""insert into news_items (company_id, source_key, source_name, title, url, title_norm, published_at,
                        match_confidence, publisher_family, story_id) values (%s, 'gdelt', %s, %s, %s, %s, now() - make_interval(hours => %s), 0.95, %s, %s)""",
                     (cid, fams[i % 3], f"WH headline {i} {tag}", f"https://example.invalid/{tag}/{i}", f"wh headline {i} {tag}", i + 1,
                      fams[i % 3], s_hot if i == 0 else None))
    conn.commit()
    statuses = iter([{"prices": "OK", "news": "OK"}, {"prices": "STALE", "news": "OK"}, {"prices": "STALE", "news": "OK"},
                     {"prices": "STALE", "news": "OK"}])

    def fake_health(conn, now=None, use_cache=True):
        st = next(statuses)
        return {"checked_at": "x", "datasets": [{"key": k, "status": v, "fetch": {}, "content": {}} for k, v in st.items()]}
    monkeypatch.setattr(freshness, "data_health", fake_health)

    out = wh.collect_signals(conn, force=True)
    assert out["price_moves"] == 2 and out["news_stories"] == 1 and out["news_spikes"] == 1 and out["data_health"] == 0
    got = _deliveries(conn, eps["all"])
    events = [d["event"] for d in got]
    assert events == ["news.company.spike", "news.story.important", "price_move.explained", "price_move.silent_divergence"]
    sd = got[3]["payload"]
    assert sd["type"] == "price_move.silent_divergence" and sd["id"] == got[3]["event_id"]
    assert sd["data"]["company_id"] == cid and sd["data"]["indices"] == [code] and sd["data"]["z"] == pytest.approx(-5.2)
    assert sd["data"]["date"] == (today - timedelta(days=1)).isoformat() and sd["data"]["news"] is None
    st = got[1]["payload"]["data"]
    assert st["story_id"] == s_hot and st["importance"] == 80 and st["companies"][0]["company_id"] == cid
    assert st["companies"][0]["indices"] == [code]
    sp = got[0]["payload"]["data"]
    assert sp["activity"]["level"] == "spike" and sp["activity"]["families_48h"] == 3 and len(sp["headlines"]) == 5
    assert _deliveries(conn, eps["other_index"]) == []                    # filtered by index
    strict = _deliveries(conn, eps["strict"])
    assert strict == []                                                   # story below 90, |z| 5.2 below 6
    assert _deliveries(conn, eps["filings_only"]) == []

    # second run: the health check sees prices turn STALE; everything else was sent already (stable ids)
    out = wh.collect_signals(conn, force=True)
    assert out["price_moves"] == 0 and out["news_stories"] == 0 and out["news_spikes"] == 0 and out["data_health"] == 1
    alarm = [d for d in _deliveries(conn, eps["all"]) if d["event"] == "data.health.alarm"]
    assert len(alarm) == 1 and alarm[0]["payload"]["data"]["dataset"] == "prices"
    assert alarm[0]["payload"]["data"]["previous_status"] == "OK" and alarm[0]["payload"]["data"]["status"] == "STALE"
    # third run: still STALE, no new alarm; not due without force (interval)
    assert wh.collect_signals(conn, force=True)["data_health"] == 0
    # a new clustering merges the hot story into another one (its id becomes an alias): the same news, no second event
    s_new = conn.execute(story, (f"Merged story {tag}", 85, "profit_warning")).fetchone()["id"]
    conn.execute("update news_items set story_id = %s where story_id = %s", (s_new, s_hot))
    conn.execute("insert into news_story_aliases (old_id, story_id) values (%s, %s)", (s_hot, s_new))
    conn.execute("delete from news_stories where id = %s", (s_hot,))
    conn.commit()
    assert wh.collect_signals(conn, force=True)["news_stories"] == 0
    assert [d["event"] for d in _deliveries(conn, eps["all"])].count("news.story.important") == 1
    assert wh.collect_signals(conn) == {}


def test_signals_without_subscribers_only_move_the_cursor(scene):
    conn = scene["conn"]
    conn.execute("update webhook_endpoints set active = false where description = %s", (MARK,))
    conn.commit()
    assert wh.collect_signals(conn, force=True) == {}
    rows = conn.execute("select source, cursor_at from webhook_signal_state order by source").fetchall()
    assert [r["source"] for r in rows] == ["data_health", "news_spikes", "news_stories", "price_moves"]
    assert all(r["cursor_at"] is not None for r in rows)


def test_admin_routes_accept_the_new_events_and_filter(monkeypatch):
    token = settings().admin_token
    if not token:
        pytest.skip("no ADMIN_TOKEN")
    h = {"Authorization": f"Bearer {token}"}
    ev = client.get("/v1/admin/webhooks/events", headers=h)
    assert ev.status_code == 200
    assert {e["event"] for e in ev.json()} == {"filing.processed", *wh.SIGNAL_EVENTS}
    r = client.post("/v1/admin/webhooks", headers=h, json={
        "url": "https://example.org/hook", "description": MARK,
        "events": ["price_move.silent_divergence", "news.story.important", "data.health.alarm"],
        "filter": {"indices": ["DAX"], "min_importance": 85, "min_z": 3, "datasets": ["prices"]}})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["filter"]["indices"] == ["DAX"] and body["filter"]["min_importance"] == 85
    assert client.post("/v1/admin/webhooks", headers=h, json={"url": "https://example.org/hook", "events": ["nope"]}).status_code == 422
    assert client.post("/v1/admin/webhooks", headers=h, json={"url": "https://example.org/hook",
                                                              "filter": {"min_importance": 101}}).status_code == 422
    assert client.delete(f"/v1/admin/webhooks/{body['id']}", headers=h).status_code == 204
