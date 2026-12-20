"""News and price moves (app/news_sessions.py, app/price_moves.py, app/routers/price_moves.py): session alignment of
headlines, abnormal moves against the benchmark, explained vs silent, follow-up and scorecard, lead/lag, and the API."""
import random
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import news_sessions as ns
from app import price_moves as pm
from app.main import app
from app.routers.price_moves import lead_lag_verdict, scorecard_stats

client = TestClient(app)
U = UTC


# ---------------------------------------------------------------- session alignment

def test_easter_dates():
    assert ns.easter(2026) == date(2026, 4, 5)
    assert ns.easter(2025) == date(2025, 4, 20)
    assert ns.easter(2024) == date(2024, 3, 31)


@pytest.mark.parametrize("published,mic,expected", [
    (datetime(2026, 12, 15, 10, 0, tzinfo=U), "XETR", date(2026, 12, 15)),    # Tuesday, during the session
    (datetime(2026, 12, 15, 5, 0, tzinfo=U), "XETR", date(2026, 12, 15)),     # before the open: same day
    (datetime(2026, 12, 15, 16, 29, tzinfo=U), "XETR", date(2026, 12, 15)),   # 17:29 CET, one minute before the close
    (datetime(2026, 12, 15, 16, 30, tzinfo=U), "XETR", date(2026, 12, 16)),   # 17:30 CET: at the close -> next day
    (datetime(2026, 12, 18, 20, 0, tzinfo=U), "XETR", date(2026, 12, 21)),    # Friday evening -> Monday
    (datetime(2026, 12, 19, 12, 0, tzinfo=U), "XETR", date(2026, 12, 21)),    # Saturday -> Monday
    (datetime(2026, 4, 3, 9, 0, tzinfo=U), "XETR", date(2026, 4, 7)),         # Good Friday, then Easter Monday closed
    (datetime(2026, 12, 24, 18, 0, tzinfo=U), "XETR", date(2026, 12, 28)),    # after the close, 25 + 26 Dec, weekend
    (datetime(2026, 7, 1, 15, 20, tzinfo=U), "XETR", date(2026, 7, 1)),       # summer time: 17:20 CEST
    (datetime(2026, 7, 1, 15, 40, tzinfo=U), "XETR", date(2026, 7, 2)),       # 17:40 CEST
    (datetime(2026, 12, 14, 20, 30, tzinfo=U), "XNYS", date(2026, 12, 14)),   # 15:30 ET
    (datetime(2026, 12, 14, 21, 30, tzinfo=U), "XNYS", date(2026, 12, 15)),   # 16:30 ET, after hours
    (datetime(2026, 12, 15, 8, 0, tzinfo=U), "XNYS", date(2026, 12, 15)),     # 03:00 ET overnight: same trading day
    (datetime(2026, 4, 6, 15, 0, tzinfo=U), "XNYS", date(2026, 4, 6)),        # Easter Monday trades in New York
    (datetime(2026, 12, 15, 16, 45, tzinfo=U), "XLON", date(2026, 12, 16)),   # 16:45 London
])
def test_effective_trading_day(published, mic, expected):
    assert ns.effective_trading_day(published, mic) == expected


def test_home_mic_and_naive_time():
    assert ns.home_mic(None, "US") == "XNYS"
    assert ns.home_mic("XXXX", "FR") == "XPAR"
    assert ns.home_mic(None, None) == "XETR"
    assert ns.effective_trading_day(datetime(2026, 12, 15, 10, 0), None, "DE") == date(2026, 12, 15)  # naive = UTC


def test_one_calendar_for_news_alignment():
    """app.news_sessions has no calendar of its own: holidays (rule and learned), early closes and weekends come from
    app.market_calendar; the Frankfurt floor aligns with Xetra's close."""
    from app import market_calendar as cal
    assert not hasattr(ns, "HOURS") and ns.easter(2027) == cal.easter_sunday(2027)
    # Frankfurt floor (open until 22:00): the price that moves is Xetra's, closed at 17:30
    assert ns.home_mic("XFRA") == "XETR" and ns.home_mic("xstu") == "XETR"
    assert ns.effective_trading_day(datetime(2026, 12, 15, 17, 0, tzinfo=U), "XFRA") == date(2026, 12, 16)   # 18:00 CET
    # Lisbon closes at 13:05 local time on 24 December (14:05 Paris)
    assert ns.effective_trading_day(datetime(2026, 12, 24, 13, 0, tzinfo=U), "XLIS") == date(2026, 12, 24)
    assert ns.effective_trading_day(datetime(2026, 12, 24, 13, 10, tzinfo=U), "XLIS") == date(2026, 12, 28)
    # Tadawul: Thursday after the close -> Sunday
    assert ns.effective_trading_day(datetime(2026, 12, 17, 13, 0, tzinfo=U), "XSAU") == date(2026, 12, 20)
    # a learned closure (Seollal) moves the headline to the next session
    cal.set_learned({"XKRX": [date(2026, 2, 16), date(2026, 2, 17), date(2026, 2, 18)]}, {"XKRX": date(2026, 3, 13)}, {})
    try:
        assert ns.effective_trading_day(datetime(2026, 2, 16, 3, 0, tzinfo=U), None, "KR") == date(2026, 2, 19)
    finally:
        cal.set_learned()
    # an exchange without rules: the fallback calendar (Monday to Friday) in the country's time
    assert ns.effective_trading_day(datetime(2026, 12, 15, 10, 0, tzinfo=U), "XBUC") == date(2026, 12, 15)
    assert ns.effective_trading_day(datetime(2026, 12, 18, 17, 0, tzinfo=U), "XBUC") == date(2026, 12, 21)   # 19:00 Bucharest, Friday


# ---------------------------------------------------------------- moves

def _series(n, start=date(2026, 1, 5)):
    d, out = start, []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def test_returns_prefer_adjusted_and_skip_gaps():
    bars = [(date(2026, 1, 5), 100.0, 98.0), (date(2026, 1, 6), 101.0, 99.0), (date(2026, 1, 7), 102.0, None),
            (date(2026, 1, 20), 103.0, None)]
    r = pm.returns(bars)
    assert r[0] is None
    assert r[1] == pytest.approx(99 / 98 - 1)        # both adjusted
    assert r[2] == pytest.approx(102 / 101 - 1)      # adjusted missing: close
    assert r[3] is None                              # 13 days gap


def test_benchmark_returns_use_the_last_level_on_or_before():
    dates = [date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 7)]
    levels = [(date(2026, 1, 2), 100.0), (date(2026, 1, 5), 110.0), (date(2026, 1, 7), 121.0)]  # no level on the 6th
    assert pm.benchmark_returns(dates, levels) == [None, 0.0, pytest.approx(0.1)]


def _quiet(n, size=0.004):
    return [None] + [size if i % 2 else -size for i in range(1, n)]


def test_abnormal_against_volatility_and_benchmark():
    rets = _quiet(70)
    rets[65] = 0.05
    brets = [None] + [0.0] * 69
    days = pm.day_stats(rets, brets)
    assert days[30].sigma is None and not days[30].abnormal          # fewer than 40 earlier returns
    assert days[65].abnormal and days[65].threshold == pytest.approx(0.02)  # sigma 0.4 %: the 2 % floor applies
    assert days[65].z > 10
    brets[65] = 0.048                                                # the market moved too: excess 0.2 %
    assert not pm.day_stats(rets, brets)[65].abnormal
    rets2 = _quiet(70, 0.02)                                         # a volatile share: 2 sigma is about 4 %
    rets2[65] = 0.035
    d2 = pm.day_stats(rets2, [None] * 70)[65]
    assert d2.excess == pytest.approx(0.035) and d2.threshold > 0.035 and not d2.abnormal


def test_news_go_to_the_first_bar_on_or_after_their_day():
    dates = [date(2026, 12, 23), date(2026, 12, 28)]   # the holiday bars are missing
    news = [{"effective_trading_day": date(2026, 12, 24)}, {"effective_trading_day": date(2026, 12, 23)},
            {"effective_trading_day": date(2026, 12, 29)}]
    b = pm.bucket_news(dates, news)
    assert [len(x) for x in b] == [1, 1]                # 24 Dec -> 28 Dec bar; 29 Dec waits for its bar


def _n(i, **kw):
    return {"id": f"n{i}", "published_at": datetime(2026, 12, 1, 8, i, tzinfo=U), "fetched_at": datetime(2026, 12, 1, 9, tzinfo=U),
            "source_key": "gdelt", "source_name": f"Outlet {i}", "match_confidence": 0.8, **kw}


def test_leading_headline_and_important_days():
    a, b, c = _n(1), _n(2, source_key="issuer_rss", match_confidence=0.7), _n(3, match_confidence=0.95)
    assert pm.best_news([a, b, c])["id"] == "n2"           # the issuer's own release first
    assert pm.best_news([a, c])["id"] == "n3"              # then confidence
    assert pm.best_news([_n(4, importance=0.9), b])["id"] == "n4"  # an importance column ranks first
    assert pm.important_day([b]) and not pm.important_day([a, c])
    assert pm.important_day([_n(5), _n(6), _n(7)])         # three outlets


def test_stories_count_once_and_lead_with_their_most_important_item():
    # three reports of one story (two of them syndicated copies of the third: the story has one publisher), one other story
    s1 = [_n(1, story_id="s1", publisher_family="dpa", importance=0.4, credibility=0.6, story_importance=0.8, story_publishers=1),
          _n(2, story_id="s1", publisher_family="site:a.example", importance=0.3, credibility=0.3, story_importance=0.8, story_publishers=1),
          _n(3, story_id="s1", publisher_family="site:b.example", importance=0.3, credibility=0.3, story_importance=0.8, story_publishers=1)]
    s2 = [_n(4, story_id="s2", publisher_family="reuters", importance=0.6, credibility=0.9, story_importance=0.6, story_publishers=2)]
    units = pm.story_units(s1 + s2)
    assert len(units) == 2                                         # news_count counts stories, not copies
    top = pm.best_news(s1 + s2)
    assert top["id"] == "n1" and top["importance"] == 0.8          # the story's importance, its best item
    assert pm.outlet_count(s1 + s2) == 2
    copies = [_n(7 + i, story_id="s3", publisher_family=f"site:{i}.example", story_publishers=1) for i in range(3)]
    assert pm.outlet_count(copies) == 1 and not pm.important_day(copies)   # three sites, one syndicated report
    assert pm.important_day(s1)                                     # story importance 0.8 >= 0.7
    # credibility breaks a tie in importance before the match confidence
    a, b = _n(5, importance=0.5, credibility=0.2, match_confidence=0.95), _n(6, importance=0.5, credibility=0.9, match_confidence=0.8)
    assert pm.best_news([a, b])["id"] == "n6"


def test_followup_of_a_silent_move():
    det = datetime(2026, 12, 1, 23, tzinfo=U)
    buckets = [[], [], [], [_n(9)], []]
    f = pm.followup(buckets, 1, det)
    assert f == {"later_news_id": "n9", "later_lag_days": 2, "followup_1d": False, "followup_3d": True}
    f = pm.followup(buckets[:3], 1, det)                    # day 3 not there yet
    assert f["followup_1d"] is False and f["followup_3d"] is None
    late = [[], [_n(8, fetched_at=det + timedelta(hours=5))], [], [], []]
    assert pm.followup(late, 1, det)["later_lag_days"] == 0  # same day, indexed after detection


def test_reporting_days_count_a_release_once_per_season():
    d = date(2026, 2, 2)
    rel = [{"kind": "ER", "effective_trading_day": d, "filing_id": "a"},
           {"kind": "AR", "effective_trading_day": d + timedelta(days=20), "filing_id": "b"},   # the 10-K after its 8-K
           {"kind": "IR", "effective_trading_day": d + timedelta(days=90), "filing_id": "c"},   # next season, no ER: counts
           {"kind": "IR", "effective_trading_day": d + timedelta(days=92), "filing_id": "d"},   # a second version of it
           {"kind": "ER", "effective_trading_day": d + timedelta(days=180), "filing_id": "e"},  # an earnings release always counts
           {"kind": "ER", "effective_trading_day": None, "filing_id": "f"}]
    days = pm.earnings_days(rel)
    assert [r["filing_id"] for r in days] == ["a", "c", "e"]
    bars = [d + timedelta(days=i) for i in range(100)]
    buckets = pm.bucket_news(bars, days)
    assert pm.earnings_at(buckets, 0)["filing_id"] == "a"          # the reporting day itself
    assert pm.earnings_at(buckets, 1)["filing_id"] == "a"          # and the trading day after it
    assert pm.earnings_at(buckets, 2) is None


def test_choose_benchmark():
    idx = {"DAX": ("DE", 10), "MDAX": ("DE", 11), "SX5E": ("EU", 20), "CAC": ("FR", 30), "SPX": ("US", 40)}
    lv = {"DAX", "MDAX", "SX5E", "SPX"}
    assert pm.choose_benchmark(["SX5E", "DAX"], "DE", idx, lv) == "DAX"
    assert pm.choose_benchmark(["MDAX"], "DE", idx, lv) == "MDAX"
    assert pm.choose_benchmark([], "DE", idx, lv) == "DAX"
    assert pm.choose_benchmark([], "FR", idx, lv) == "SX5E"        # CAC has no levels
    assert pm.choose_benchmark(["CAC"], "FR", idx, lv) == "SX5E"
    assert pm.choose_benchmark([], "US", idx, lv) == "SPX"
    assert pm.choose_benchmark([], "JP", idx, lv) is None


def test_pearson_and_fisher_by_hand():
    assert pm.pearson([1, 2, 3, 4], [2, 4, 6, 8]) == pytest.approx(1.0)
    assert pm.pearson([1, 1, 1], [1, 2, 3]) is None
    lo, hi = pm.fisher_ci(0.5, 103)                         # z = 0.5493, se = 0.1
    assert lo == pytest.approx(0.3393, abs=1e-3) and hi == pytest.approx(0.6322, abs=1e-3)


def test_lead_lag_finds_a_planted_lead_and_reports_nulls_honestly():
    rnd = random.Random(7)
    n = 250
    counts = [rnd.choice([0, 0, 0, 1, 3]) for _ in range(n)]
    excess = [None] + [0.002 * rnd.random() for _ in range(n - 1)]
    for t in range(n - 1):
        if counts[t] >= 3:
            excess[t + 1] = 0.03 + 0.01 * rnd.random()      # news today, move tomorrow
    res = pm.lead_lag(counts, excess)
    assert res["best"]["lag"] == 1 and res["best"]["significant"]
    assert len(res["lags"]) == 7
    noise = pm.lead_lag([rnd.choice([0, 1]) for _ in range(n)], [rnd.gauss(0, 0.01) for _ in range(n)])
    assert noise["enough_data"] and all(x["n"] >= 60 for x in noise["lags"])
    small = pm.lead_lag([1, 0, 2] * 5, [0.01, None, 0.02] * 5)
    assert not small["enough_data"] and small["best"] is None
    assert "Too few" in lead_lag_verdict(small)


def test_scorecard_counts():
    rows = [{"kind": "explained", "followup_1d": None, "followup_3d": None, "later_lag_days": None},
            {"kind": "silent_divergence", "followup_1d": True, "followup_3d": True, "later_lag_days": 1},
            {"kind": "silent_divergence", "followup_1d": False, "followup_3d": True, "later_lag_days": 3},
            {"kind": "silent_divergence", "followup_1d": False, "followup_3d": None, "later_lag_days": None},
            {"kind": "news_without_move", "followup_1d": None, "followup_3d": None, "later_lag_days": None}]
    s = scorecard_stats(rows)
    assert (s["moves"], s["explained"], s["silent_divergence"], s["news_without_move"]) == (4, 1, 3, 1)
    assert s["explained_share"] == 0.25
    assert (s["checked_1d"], s["later_explained_1d"]) == (3, 1)
    assert (s["checked_3d"], s["later_explained_3d"], s["later_explained_share_3d"]) == (2, 2, 1.0)


# ---------------------------------------------------------------- job + API against the database

def _db():
    from app.db import connect
    try:
        c = connect()
        conn = c.__enter__()
        conn.execute("select 1 from price_move_events limit 1")
        return c, conn
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"no database with the price-move tables: {e}")


@pytest.fixture
def world(monkeypatch):
    """One company in a private test index: 100 weekday bars ending last week, quiet returns with planted moves.
    Beta 1 (PRICE_MOVES_BETA=off): the planted excess returns are checked by hand; test_price_move_stats turns it on."""
    monkeypatch.setenv("PRICE_MOVES_BETA", "off")
    ctx, conn = _db()
    tag = uuid.uuid4().hex[:8]
    slug, code = f"pm-test-{tag}", f"ZPM{tag[:5].upper()}"
    end = date.today() - timedelta(days=7)
    dates = _series(100, end - timedelta(days=150))
    dates = [d for d in dates if d <= end][-100:]
    assert len(dates) == 100
    rets = [0.0] + [0.004 if i % 2 else -0.004 for i in range(1, 100)]
    bret = [0.0] + [0.001 if i % 2 else -0.001 for i in range(1, 100)]
    rets[70] = 0.06                     # explained: a headline before the close
    rets[75] = 0.045                    # explained: a headline after the previous close
    rets[80] = -0.05                    # silent, a headline two days later
    rets[90] = 0.05
    bret[90] = 0.05                     # moves with the market: not abnormal
    rets[97] = -0.06                    # silent, its own headline arrives later
    closes, levels = [100.0], [1000.0]
    for i in range(1, 100):
        closes.append(closes[-1] * (1 + rets[i]))
        levels.append(levels[-1] * (1 + bret[i]))
    cid = conn.execute("insert into companies (slug, name, country_code) values (%s, %s, 'DE') returning id::text",
                       (slug, f"PM Test {tag}")).fetchone()["id"]
    conn.execute("insert into indices (code, name, region, sort_order) values (%s, %s, 'ZZ', 1)", (code, f"PM index {tag}"))
    conn.execute("""insert into index_members (index_code, company_id, name_as_listed, match_method, as_of)
                    values (%s, %s, 'PM Test', 'created', current_date)""", (code, cid))
    conn.execute("""insert into price_symbols (company_id, symbol, mic, provider, currency, status) values (%s, %s, 'XETR', 'test-pm', 'EUR', 'ok')""",
                 (cid, f"PM{tag}.DE"))
    with conn.cursor() as cur:
        cur.executemany("insert into price_bars (company_id, symbol, date, close, currency, provider) values (%s, %s, %s, %s, 'EUR', 'test-pm')",
                        [(cid, f"PM{tag}.DE", d, c) for d, c in zip(dates, closes)])
        cur.executemany("insert into index_levels (index_code, date, close, provider) values (%s, %s, %s, 'test-pm')",
                        [(code, d, v) for d, v in zip(dates, levels)])
    t0 = datetime.now(U) - timedelta(days=1)

    def news(i, when, source="gdelt", conf=0.95, fetched=None):
        conn.execute("""insert into news_items (company_id, source_key, source_name, title, url, title_norm, published_at,
                        match_confidence, fetched_at) values (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                     (cid, source, f"Outlet {i}", f"PM headline {i} {tag}", f"https://example.invalid/{tag}/{i}", f"pm headline {i} {tag}",
                      when, conf, fetched or t0))

    def at(d, hh, mm=0):  # Berlin wall clock -> UTC
        from zoneinfo import ZoneInfo
        return datetime(d.year, d.month, d.day, hh, mm, tzinfo=ZoneInfo("Europe/Berlin")).astimezone(U)

    news("a", at(dates[70], 11))                       # day of the 6 % move, before the close
    news("b", at(dates[74], 18))                       # after the close of bar 74 -> bar 75
    news("c", at(dates[82], 12))                       # two trading days after the silent move at bar 80
    news("d", at(dates[95], 8), source="issuer_rss")   # issuer release, no move
    news("e", at(dates[60], 12), conf=0.4)             # weak match: ignored
    conn.commit()
    yield {"conn": conn, "cid": cid, "slug": slug, "code": code, "dates": dates, "news": news, "at": at}
    conn.rollback()
    conn.execute("delete from companies where id = %s", (cid,))
    conn.execute("delete from indices where code = %s", (code,))
    conn.commit()
    ctx.__exit__(None, None, None)


def _events(conn, cid):
    return {r["date"]: r for r in conn.execute(
        """select e.*, n.title, l.title as later_title from price_move_events e left join news_items n on n.id = e.news_id
           left join news_items l on l.id = e.later_news_id where e.company_id = %s order by e.date""", (cid,))}


def test_job_classifies_moves_and_follows_up(world):
    conn, cid, dates = world["conn"], world["cid"], world["dates"]
    out = pm.run(conn, slug=world["slug"], levels=False, history_days=400)
    assert out["companies"] == 1
    eff = conn.execute("select title, effective_trading_day from news_items where company_id = %s order by title", (cid,)).fetchall()
    assert eff[1]["effective_trading_day"] == dates[74] + timedelta(days=1 if dates[74].weekday() < 4 else 3)
    ev = _events(conn, cid)
    assert ev[dates[70]]["kind"] == "explained" and "headline a" in ev[dates[70]]["title"]
    assert ev[dates[70]]["benchmark_code"] == world["code"]
    assert ev[dates[70]]["excess_ret"] == pytest.approx(0.06 + 0.001, abs=1e-5)       # the index fell 0.1 % that day
    assert ev[dates[75]]["kind"] == "explained" and "headline b" in ev[dates[75]]["title"]
    s = ev[dates[80]]
    assert s["kind"] == "silent_divergence" and s["news_id"] is None
    assert (s["followup_1d"], s["followup_3d"], s["later_lag_days"]) == (False, True, 2) and "headline c" in s["later_title"]
    assert dates[90] not in ev                                       # moved with the benchmark
    assert ev[dates[95]]["kind"] == "news_without_move" and "headline d" in ev[dates[95]]["title"]
    late = ev[dates[97]]
    assert late["kind"] == "silent_divergence" and late["followup_1d"] is False and late["followup_3d"] is None
    assert dates[60] not in ev
    # the move's own headline arrives after detection: it stays silent, the headline is its follow-up (lag 0)
    world["news"]("f", world["at"](dates[97], 10), fetched=datetime.now(U) + timedelta(minutes=1))
    conn.commit()
    touched = pm.align_news(conn)
    assert cid in touched and [c["cid"] for c in pm.due_companies(conn, touched, world["slug"], 5)] == [cid]
    pm.run(conn, slug=world["slug"], levels=False, history_days=400)
    late = _events(conn, cid)[dates[97]]
    assert late["kind"] == "silent_divergence" and late["later_lag_days"] == 0 and late["followup_1d"] is True
    assert pm.due_companies(conn, set(), world["slug"], 5) == []        # nothing new: not taken again


def test_job_counts_a_story_once_and_takes_index_levels_of_any_provider(world):
    conn, cid, code, dates = world["conn"], world["cid"], world["code"], world["dates"]
    # the share's prices come from 'test-pm'; from bar 60 on the index has levels from another provider only
    conn.execute("update index_levels set provider = 'yfinance' where index_code = %s and date >= %s", (code, dates[60]))
    # the 6 % move's headline and two syndicated copies of it form one story with one publisher
    sid = conn.execute("""insert into news_stories (title, first_seen, last_seen, publisher_count, importance, credibility)
                          values ('PM story', now(), now(), 1, 85, 70) returning id""").fetchone()["id"]
    for i in (1, 2):
        world["news"](f"copy{i}", world["at"](dates[70], 12 + i))
    conn.execute("""update news_items set story_id = %s, credibility = 60, publisher_family = 'site:' || md5(title),
                      importance = case when title like '%%headline a %%' then 80 else 30 end
                    where company_id = %s and (title like '%%headline a %%' or title like '%%headline copy%%')""", (sid, cid))
    conn.commit()
    assert len(pm.load_levels(conn, code, dates[0])) == 100
    pm.run(conn, slug=world["slug"], levels=False, history_days=400)
    e = _events(conn, cid)[dates[70]]
    assert e["kind"] == "explained" and e["news_count"] == 1 and "headline a " in e["title"]
    assert e["benchmark_code"] == code and e["excess_ret"] == pytest.approx(0.06 + 0.001, abs=1e-5)
    conn.execute("delete from news_stories where id = %s", (sid,))
    conn.commit()


def _filing(conn, cid, code, when, tag):
    return conn.execute(
        """insert into filings (company_id, source_id, source_filing_id, source_url, filing_type_id, title, released_at)
           values (%s, (select id from sources where key = 'sec_edgar'), %s, %s, (select id from filing_types where code = %s), %s, %s)
           returning id::text""",
        (cid, f"pm-test-{tag}", f"https://example.invalid/filing/{tag}", code, f"Results {tag}", when)).fetchone()["id"]


def test_job_marks_moves_on_reporting_days(world):
    conn, cid, slug, code, dates, at = world["conn"], world["cid"], world["slug"], world["code"], world["dates"], world["at"]
    tag = uuid.uuid4().hex[:8]
    try:
        er = _filing(conn, cid, "ER", at(dates[79], 22), f"{tag}-er")      # after the close of bar 79: reaches bar 80
        _filing(conn, cid, "IR", at(dates[85], 10), f"{tag}-ir")           # the interim report of that season: no day of its own
        conn.commit()
        pm.run(conn, slug=slug, levels=False, history_days=400)
        ev = _events(conn, cid)
        e = ev[dates[80]]
        assert e["kind"] == "earnings_move" and e["earnings_kind"] == "ER" and e["earnings_date"] == dates[80]
        assert str(e["earnings_filing_id"]) == er and e["followup_1d"] is None
        assert ev[dates[70]]["kind"] == "explained" and ev[dates[97]]["kind"] == "silent_divergence"
        # a release filed after detection still marks the move: the trading day after an earnings release
        _filing(conn, cid, "ER", at(dates[96], 9), f"{tag}-er2")
        conn.commit()
        pm.run(conn, slug=slug, levels=False, history_days=400)
        late = _events(conn, cid)[dates[97]]
        assert late["kind"] == "earnings_move" and late["earnings_date"] == dates[96] and late["later_news_id"] is None
        # API: own kind and label, filter, the release, the scorecard leaves reporting days out of the explained share
        body = client.get(f"/v1/companies/{slug}/price-moves?kind=earnings_move").json()
        assert {x["date"] for x in body["events"]} == {dates[80].isoformat(), dates[97].isoformat()}
        x = next(x for x in body["events"] if x["date"] == dates[80].isoformat())
        assert x["label"] == "Results day" and x["earnings"]["kind"] == "ER" and x["earnings"]["filing_id"] == er
        assert x["earnings"]["label"] == "Earnings release"
        de = client.get(f"/v1/companies/{slug}/price-moves?kind=earnings_move&lang=de").json()
        assert de["events"][0]["label"] == "Quartalszahlen" and de["events"][0]["earnings"]["label"] == "Ergebnismeldung"
        nm = client.get(f"/v1/market/moves?index={code}&date={dates[97].isoformat()}&kind=news_moves").json()
        assert nm["events"] == []
        m = client.get(f"/v1/market/moves?index={code}&date={dates[97].isoformat()}").json()
        assert [x["kind"] for x in m["events"]] == ["earnings_move"]
        sc = client.get(f"/v1/market/moves/scorecard?index={code}&days=365").json()["all"]
        assert (sc["moves"], sc["explained"], sc["earnings_move"], sc["silent_divergence"]) == (4, 2, 2, 0)
        assert sc["explained_share"] == 1.0
        # a company computed under older rules is due again, over its whole history
        conn.execute("update price_move_state set rules = 1 where company_id = %s", (cid,))
        conn.commit()
        assert [c["cid"] for c in pm.due_companies(conn, set(), None, 100000) if c["cid"] == cid] == [cid]
        pm.run(conn, slug=slug, levels=False, history_days=400)
        assert conn.execute("select rules from price_move_state where company_id = %s", (cid,)).fetchone()["rules"] == pm.RULES
    finally:
        conn.rollback()
        conn.execute("delete from filings where company_id = %s", (cid,))
        conn.commit()


def test_api(world):
    conn, slug, code, dates = world["conn"], world["slug"], world["code"], world["dates"]
    pm.run(conn, slug=slug, levels=False, history_days=400)
    r = client.get(f"/v1/companies/{slug}/price-moves")
    assert r.status_code == 200
    body = r.json()
    assert body["benchmark"]["code"] == code
    kinds = {e["date"]: e["kind"] for e in body["events"]}
    assert kinds[dates[80].isoformat()] == "silent_divergence" and kinds[dates[70].isoformat()] == "explained"
    e70 = next(e for e in body["events"] if e["date"] == dates[70].isoformat())
    assert e70["news"]["url"].startswith("https://example.invalid/") and e70["return"] == pytest.approx(0.06, abs=1e-5)
    assert e70["label"] == "Explained by a headline"
    de = client.get(f"/v1/companies/{slug}/price-moves?kind=silent_divergence&lang=de").json()
    assert {e["kind"] for e in de["events"]} == {"silent_divergence"} and de["events"][0]["label"] == "Keine Nachricht gefunden"
    assert client.get(f"/v1/companies/{slug}/price-moves?kind=bad").status_code == 422
    m = client.get(f"/v1/market/moves?index={code.lower()}").json()
    assert m["date"] == dates[97].isoformat() and m["events"][0]["company_slug"] == slug
    m = client.get(f"/v1/market/moves?index={code}&date={dates[95].isoformat()}&kind=news_without_move").json()
    assert len(m["events"]) == 1
    assert client.get("/v1/market/moves?index=NOPE").status_code == 404
    sc = client.get(f"/v1/market/moves/scorecard?index={code}&days=365").json()
    assert sc["all"]["silent_divergence"] == 2 and sc["all"]["explained"] == 2 and sc["all"]["news_without_move"] == 1
    assert sc["all"]["checked_3d"] == 1 and sc["all"]["later_explained_3d"] == 1
    p = client.get(f"/v1/companies/{slug}/prices?benchmark=auto").json()
    assert p["benchmark"]["code"] == code and p["benchmark"]["points"][0]["value"] == pytest.approx(100.0)
    assert len(p["benchmark"]["points"]) == len(p["bars"])
    assert client.get(f"/v1/companies/{slug}/prices").json()["benchmark"] is None
    assert client.get(f"/v1/companies/{slug}/prices?benchmark=XX-NONE").status_code == 422
    wk = client.get(f"/v1/companies/{slug}/prices?benchmark={code}&interval=1wk").json()
    assert [x["date"] for x in wk["benchmark"]["points"]] == [b["date"] for b in wk["bars"]]
    ll = client.get(f"/v1/companies/{slug}/price-moves/lead-lag").json()
    assert len(ll["lags"]) == 7 and ll["verdict"]
