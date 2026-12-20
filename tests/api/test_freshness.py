"""Freshness register (app/freshness.py), GET /v1/health/data, the per-company freshness and the price-job hook."""
import json
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import freshness as F
from app import worker
from app.db import connect
from app.main import app

client = TestClient(app)
MON = datetime(2026, 12, 14, 23, tzinfo=UTC)        # Monday night, after every close
H, DAY = timedelta(hours=1), timedelta(days=1)
PRICES, NEWS, MACRO = F.BY_KEY["prices"], F.BY_KEY["news"], F.BY_KEY["macro"]


def ev(ds, **kw):
    base = {"now": MON, "last_run": MON - timedelta(hours=1), "fetched": None, "newest": None, "count": 1}
    return F.evaluate(ds, **{**base, **kw})


def test_grades():
    assert [F.grade(x) for x in (0, 1, 1.5, 2, 3, 4, 4.1)] == ["OK", "OK", "AGING", "AGING", "STALE", "STALE", "CRITICAL"]
    assert F.grade(None) is None and F.worst("OK", None, "STALE", "AGING") == "STALE" and F.worst() == "NOT_YET_RUN"


def test_prices_count_trading_days_not_calendar_days():
    assert ev(PRICES, newest=date(2026, 12, 14), mics=["XETR"])["status"] == "OK"
    r = ev(PRICES, newest=date(2026, 12, 11), mics=["XETR"])   # Friday's close on Monday night: one session behind
    assert r["content"] == {"newest": "2026-12-11", "age": 1, "unit": "trading_days", "max": 1, "ratio": 1.0, "status": "OK"}
    sunday = datetime(2026, 12, 13, 12, tzinfo=UTC)
    assert ev(PRICES, now=sunday, last_run=sunday - timedelta(hours=14), newest=date(2026, 12, 11), mics=["XETR"])["status"] == "OK"
    xmas = datetime(2026, 12, 28, 12, tzinfo=UTC)               # 24, 25, 28 Dec: Xetra closed on 24 and 25 Dec, 28th not closed yet
    assert F.trading_lag(date(2026, 12, 23), xmas, ["XETR"]) == 0
    assert ev(PRICES, newest=date(2026, 12, 8), mics=["XETR"])["content"]["status"] == "STALE"     # 4 sessions
    assert ev(PRICES, newest=date(2026, 12, 1), mics=["XETR"])["status"] == "CRITICAL"


def test_fetch_age_and_content_age_are_separate():
    r = ev(NEWS, last_run=MON - timedelta(hours=20), newest=MON - timedelta(hours=3))
    assert r["fetch"]["status"] == "STALE" and r["content"]["status"] == "OK" and r["status"] == "STALE"
    r = ev(NEWS, last_run=MON - timedelta(hours=2), newest=MON - timedelta(days=5))
    assert r["fetch"]["status"] == "OK" and r["content"]["status"] == "STALE" and r["status"] == "STALE"
    r = ev(NEWS, last_run=None, fetched=MON - timedelta(hours=1), newest=MON)   # fetched time stored with the rows
    assert r["fetch"]["last_run_at"] == (MON - timedelta(hours=1)).isoformat() and r["status"] == "OK"


def test_content_age_warns_early_and_future_rows_are_flagged():
    r = ev(NEWS, newest=MON - timedelta(days=1.7))            # 0.85 of the 2-day budget: early warning
    assert r["content"]["status"] == "AGING" and r["status"] == "AGING"
    assert ev(NEWS, newest=MON - timedelta(days=1.5))["content"]["status"] == "OK"
    assert ev(PRICES, newest=date(2026, 12, 11), mics=["XETR"])["content"]["status"] == "OK"   # whole sessions: no 0.8 rule
    r = ev(NEWS, newest=MON - timedelta(hours=2), future=3)
    assert r["status"] == "FUTURE_DATED" and r["content"]["future"] == 3 and r["content"]["status"] == "OK"
    assert "FUTURE_DATED" not in F.ALARM and F.worst("FUTURE_DATED", "STALE") == "STALE" and F.worst("AGING", "FUTURE_DATED") == "FUTURE_DATED"
    from app.routers.health_data import STATUS_TEXT
    assert set(STATUS_TEXT) == set(F.ORDER)


def test_future_dated_rows_are_not_the_newest():
    now = datetime.now(UTC)
    with connect() as conn:
        conn.execute("create temp table t_future (published_at timestamptz, day date)")
        conn.execute("insert into t_future values (%s, %s), (%s, %s), (%s, %s)",
                     (now - timedelta(hours=3), now.date(), now + timedelta(days=5), now.date() + timedelta(days=9),
                      now + timedelta(minutes=30), now.date() + timedelta(days=1)))
        ts = F.Dataset("t", ("t", "t"), "t_future", F._sql("t_future", "published_at", "null::timestamptz"), (), H, 2 * DAY)
        m = F.measure(conn, ts, now)
        assert m["future"] == 1 and abs((m["newest"] - (now + timedelta(minutes=30))).total_seconds()) < 1   # within the tolerance
        dd = F.Dataset("d", ("d", "d"), "t_future", F._sql("t_future", "day", "null::timestamptz", day=True), (), H, 2)
        m = F.measure(conn, dd, now)
        assert m["future"] == 1 and m["newest"] == now.date() + timedelta(days=1)
        r = F.evaluate(ts, now=now, last_run=now, fetched=None, newest=now - timedelta(hours=3), count=3, future=1)
        assert r["status"] == "FUTURE_DATED"
        conn.rollback()


def test_not_yet_run_empty_and_disabled():
    assert ev(NEWS, last_run=None, count=0)["status"] == "NOT_YET_RUN"
    assert ev(NEWS, count=0)["status"] == "EMPTY"
    assert ev(PRICES, last_run=None, count=0, enabled=False)["status"] == "DISABLED"
    assert ev(MACRO, newest=date(2026, 10, 1))["status"] == "OK"                                    # monthly series


def test_worker_state_file(tmp_path):
    p = tmp_path / "worker_state.json"
    p.write_text(json.dumps({"news": "2026-12-14T10:50:00.1+00:00", "broken": "x"}))
    assert F.worker_state(p) == {"news": datetime(2026, 12, 14, 10, 50, 0, 100000, tzinfo=UTC)}
    assert F.worker_state(tmp_path / "missing.json") == {}


def test_price_slot_runs_when_a_session_closed_since_the_last_run(monkeypatch):
    ran = []
    monkeypatch.setattr(worker, "run_job", lambda name: ran.append(name) or True)
    monkeypatch.setattr(worker, "last_price_run", lambda: None)
    monkeypatch.setenv("PRICES_MICS", "XETR,XNYS,XLON,XPAR")   # Tokyo would trade on 25 December
    at = lambda *a: datetime(*a, tzinfo=UTC)  # noqa: E731
    # Christmas Day: every one of these exchanges closed, nothing new since the run of 24 December
    assert worker.prices_slot(at(2026, 12, 25, 22, 30), at(2026, 12, 24, 22, 30)) and ran == []
    # Saturday after a good Friday run: nothing new
    assert worker.prices_slot(at(2026, 12, 12, 22, 30), at(2026, 12, 11, 22, 30)) and ran == []
    # Saturday morning after a missed Friday run (the last good one on Thursday): Friday's closes are loaded now
    assert worker.prices_slot(at(2026, 12, 12, 9, 0), at(2026, 12, 10, 22, 30)) and ran == ["prices", "index_levels", "exchange_closures", "market_overview", "price_moves", "market_sentiment"]
    ran.clear()
    assert worker.prices_slot(at(2026, 12, 14, 22, 30), at(2026, 12, 11, 22, 30)) and ran == ["prices", "index_levels", "exchange_closures", "market_overview", "price_moves", "market_sentiment"]
    ran.clear()
    assert worker.prices_slot(at(2026, 12, 13, 22, 30)) and ran == ["prices", "index_levels", "exchange_closures", "market_overview", "price_moves", "market_sentiment"]   # no run yet
    assert any(label == "prices" for label, _, _ in worker.SCHEDULE)


def test_new_session_since_and_final_bars():
    from app.prices.freshness import final_through, new_session_since
    at = lambda *a: datetime(*a, tzinfo=UTC)  # noqa: E731
    assert new_session_since(None, at(2026, 12, 12, 12))
    assert not new_session_since(at(2026, 12, 11, 22, 30), at(2026, 12, 13, 22, 30), ["XETR", "XNYS"])
    assert new_session_since(at(2026, 12, 11, 12, 0), at(2026, 12, 12, 9, 0), ["XNYS"])          # Friday's US close came later
    assert not new_session_since(at(2026, 12, 11, 17, 0), at(2026, 12, 12, 9, 0), ["XETR"])      # Xetra had closed at 16:30 UTC
    # a bar is final once its session has ended: Xetra 17:30 Berlin, an exchange without a calendar at 22:00 UTC
    assert final_through("XETR", at(2026, 12, 11, 15, 0)) == date(2026, 12, 10)
    assert final_through("XETR", at(2026, 12, 11, 17, 0)) == date(2026, 12, 11)
    assert final_through("XSAU", at(2026, 12, 13, 11, 40)) == date(2026, 12, 10)                   # Tadawul: Sunday closes at 12:00 UTC
    assert final_through("XSAU", at(2026, 12, 13, 12, 30)) == date(2026, 12, 13)
    assert final_through("QQQQ", at(2026, 12, 13, 11, 40)) == date(2026, 12, 12)                   # MIC of no known country: 22:00 UTC rule
    assert final_through("QQQQ", at(2026, 12, 13, 22, 30)) == date(2026, 12, 13)
    assert final_through("XBUE", at(2026, 12, 14, 23, 0)) == date(2026, 12, 14)                    # fallback in Buenos Aires time
    assert final_through(None, date(2026, 12, 14)) == date(2026, 12, 13)


# ───────────────────────── database ─────────────────────────

@pytest.fixture
def company():
    with connect() as conn:
        conn.execute("delete from companies where slug = 't-wm-freshness'")
        cid = str(conn.execute("insert into companies (slug, name, country_code) values ('t-wm-freshness', 'Frischetest SE', 'DE') returning id").fetchone()["id"])
        conn.commit()
    yield cid
    with connect() as conn:
        conn.execute("delete from companies where id = %s", (cid,))
        conn.commit()


def test_health_endpoint_lists_every_data_kind(monkeypatch, tmp_path):
    monkeypatch.setattr(F, "STATE", tmp_path / "none.json")
    F.reset_cache()
    r = client.get("/v1/health/data")
    assert r.status_code == 200
    body = r.json()
    assert [d["key"] for d in body["datasets"]] == [d.key for d in F.DATASETS]
    assert all(d["status"] in F.ORDER and d["label"] and d["status_text"] for d in body["datasets"])
    assert "counts" in body["news_feeds"] and body["notes"]
    de = client.get("/v1/health/data", headers={"Accept-Language": "de"}).json()
    assert de["datasets"][0]["label"] == "Aktienkurse"
    strict = client.get("/v1/health/data?strict=1")
    assert strict.status_code == (503 if body["alarm"] else 200)


def test_measure_survives_a_broken_query():
    bad = F.Dataset("x", ("x", "x"), "companies", "select nonsense from nowhere", (), timedelta(hours=1), timedelta(days=1))
    with connect() as conn:
        m = F.measure(conn, bad)
        assert m["count"] == 0 and m["error"]
        assert conn.execute("select 1 as one").fetchone()["one"] == 1      # the connection is still usable


def test_company_freshness_has_prices_and_news(company):
    with connect() as conn:
        conn.execute("""insert into price_symbols (company_id, symbol, mic, provider, status, last_fetched_at)
                        values (%s, 'FRT.DE', 'XETR', 'test', 'ok', now())""", (company,))
        conn.execute("insert into news_targets (company_id, site, last_run_at) values (%s, 'https://x', now() - interval '20 days')", (company,))
        p = F.company_prices(conn, company, date(2026, 12, 8), MON)
        assert p["mic"] == "XETR" and p["trading_days_behind"] == 4 and p["stale"] and p["expected"] == "2026-12-14"
        n = F.company_news(conn, company)
        assert n["status"] == "STALE" and n["stale"] and n["expected_hours"] == 168
        conn.commit()
    r = client.get("/v1/companies/t-wm-freshness/freshness").json()
    assert r["prices_freshness"] is None and r["news_freshness"]["status"] == "STALE"   # no stored bars: no price block
    assert F.company_news.__doc__ and F.company_prices(None, company, None) is None


def test_macro_newest_ignores_projections_and_flags_future_periods():
    """max(period) took the IMF projections (2030) as the newest observation: macro looked fresh for years."""
    import uuid

    now = datetime.now(UTC)
    sid = f"test.r4.{uuid.uuid4().hex[:8]}"
    with connect() as conn:
        conn.execute("create temp table macro_series (like public.macro_series including defaults) on commit drop")
        conn.execute("create temp table macro_observations (like public.macro_observations including defaults) on commit drop")
        conn.execute("""insert into macro_series (id, label, unit, frequency, source, source_url, licence, projection_from)
                        values (%s, 't', 'pct', 'A', 'test', 'https://example.org', 'test', %s)""", (sid, date(now.year + 1, 1, 1)))
        conn.execute("insert into macro_series (id, label, unit, frequency, source, source_url, licence) values (%s, 't', 'pct', 'M', 'test', 'x', 'x')",
                     (sid + "m",))
        conn.execute("insert into macro_observations (series_id, period, value) values (%s, %s, 1), (%s, %s, 2), (%s, %s, 3)",
                     (sid, date(now.year - 1, 1, 1), sid, date(now.year + 1, 1, 1), sid, date(now.year + 4, 1, 1)))
        conn.execute("insert into macro_observations (series_id, period, value) values (%s, %s, 1)", (sid + "m", date(now.year, now.month, 1)))
        m = F.measure(conn, MACRO, now)
        assert m["newest"] == date(now.year, now.month, 1) and m["future"] == 0             # projections: neither newest nor future
        conn.execute("insert into macro_observations (series_id, period, value) values (%s, %s, 1)", (sid + "m", (now + 40 * DAY).date()))
        m = F.measure(conn, MACRO, now)
        assert m["future"] == 1 and m["newest"] == date(now.year, now.month, 1)              # a non-projection after tomorrow
        conn.rollback()
