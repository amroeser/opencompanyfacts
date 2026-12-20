"""Price loading made robust: explicit outcomes per symbol, incremental loads with re-adjustment check, provider
chain, gate with backoff and circuit breaker, coverage gate of market_metrics, status endpoint and stale flag.

Providers are fakes: no test fetches anything from the network. DB tests use three fixture companies with tickers
and remove every price row they write."""
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.prices import __main__ as job
from app.prices import market_job, providers
from app.prices.freshness import close_freshness, is_stale, trading_days_behind
from app.prices.gate import Gate
from app.prices.providers import (
    ERROR,
    NOT_FOUND,
    OK,
    RATE_LIMITED,
    BaseProvider,
    Bar,
    Request,
    Result,
    TwelveDataProvider,
    YFinanceProvider,
    classify_yahoo_error,
    fetch_chain,
    parse_retry_after,
)

SINCE = date(2026, 6, 1)


def last_weekday_before(d: date) -> date:
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


END = last_weekday_before(date.today())


def quiet_gate(name, **kw):
    kw.setdefault("breaker_failures", 1000)
    return Gate(name, min_interval=0, sleep=lambda s: None, rand=lambda: 0.0, **kw)


def bars(since: date, end: date, factor: float = 1.0, volume: int = 1000) -> list[Bar]:
    out, d = [], since
    while d <= end:
        if d.weekday() < 5:
            c = 100.0 + (d - SINCE).days      # the same close for a date in every request
            out.append(Bar(d, c - 1, c + 1, c - 2, c, round(c * factor, 4), volume))
        d += timedelta(days=1)
    return out


class Fake(BaseProvider):
    """Scripted provider: `script` maps a symbol to a status or to a function (request -> Result)."""

    def __init__(self, name, script=None, default=OK, end=END, gate=None):
        self.name = name
        super().__init__(gate or quiet_gate(name))
        self.script, self.default, self.end, self.calls = script or {}, default, end, []

    def enabled(self):
        return True

    def _fetch_once(self, req):
        self.calls.append(req)
        what = self.script.get(req.symbol, self.default)
        if callable(what):
            return what(req)
        if what == OK:
            return Result(OK, bars(req.since, self.end), "EUR")
        return Result(what, message=f"scripted {what}")


# ---------- outcomes of the providers ----------

class YFTickerMissingError(Exception):
    pass


class YFTzMissingError(YFTickerMissingError):
    pass


class YFRateLimitError(Exception):
    pass


def test_yahoo_errors_are_told_apart():
    assert classify_yahoo_error(YFRateLimitError("Too Many Requests")).status == RATE_LIMITED
    assert classify_yahoo_error(YFTzMissingError("$X: possibly delisted; no timezone found")).status == NOT_FOUND
    assert classify_yahoo_error(ConnectionError("reset by peer")).status == ERROR
    assert classify_yahoo_error(Exception("HTTP Error 429: Too Many Requests")).status == RATE_LIMITED


def test_yfinance_provider_outcomes_without_network():
    import pandas as pd

    class Y(YFinanceProvider):
        def __init__(self, behaviour):
            super().__init__(quiet_gate("yfinance"))
            self.behaviour, self.n = behaviour, 0

        def _history(self, symbol, since):
            self.n += 1
            if isinstance(self.behaviour, Exception):
                raise self.behaviour
            return self.behaviour

        def _currency(self, symbol):
            return "EUR"

    idx = pd.DatetimeIndex([pd.Timestamp("2026-12-10"), pd.Timestamp("2026-12-11")])
    df = pd.DataFrame({"Open": [1.0, 2.0], "High": [1.5, 2.5], "Low": [0.5, 1.5], "Close": [1.2, float("nan")],
                       "Adj Close": [1.1, 2.1], "Volume": [10, 20], "Dividends": [0.0, 0.0]}, index=idx)
    r = Y(df).fetch(Request("SAP.DE", SINCE))
    assert r.status == OK and [b.date for b in r.bars] == [date(2026, 12, 10)] and r.currency == "EUR"
    y = Y(YFRateLimitError("Too Many Requests"))
    r = y.fetch(Request("SAP.DE", SINCE))
    assert r.status == RATE_LIMITED and y.n == 2            # tried again once, then given up for this run
    assert Y(YFTzMissingError("no timezone")).fetch(Request("XX.DE", SINCE)).status == NOT_FOUND
    assert Y(df.iloc[0:0]).fetch(Request("XX.DE", SINCE)).status == NOT_FOUND
    # the former interface (index levels, notebooks) still answers symbol -> (bars, currency)
    assert Y(df).daily(["SAP.DE"], SINCE)["SAP.DE"][1] == "EUR"
    assert Y(ConnectionError("x")).daily(["SAP.DE"], SINCE) == {}


def _td(handler):
    return TwelveDataProvider(gate=quiet_gate("twelvedata"), client=httpx.Client(transport=httpx.MockTransport(handler)), key="k")


def test_twelvedata_outcomes():
    req = Request("SAP.DE", SINCE, ticker="SAP", mic="XETR")
    seen = {}

    def ok(request):
        seen.update(request.url.params)
        return httpx.Response(200, json={"meta": {"currency": "EUR"}, "values": [
            {"datetime": "2026-12-11", "open": "1", "high": "2", "low": "0.5", "close": "1.5", "volume": "10"},
            {"datetime": "2026-12-10", "open": "1", "high": "2", "low": "0.5", "close": "1.4", "volume": "9"}]})
    r = _td(ok).fetch(req)
    assert r.status == OK and [b.close for b in r.bars] == [1.4, 1.5] and r.currency == "EUR"
    assert seen["symbol"] == "SAP" and seen["mic_code"] == "XETR" and seen["start_date"] == SINCE.isoformat()
    r = _td(lambda q: httpx.Response(429, headers={"Retry-After": "7"})).fetch(req)
    assert r.status == RATE_LIMITED and r.retry_after == 7
    r = _td(lambda q: httpx.Response(200, json={"status": "error", "code": 400, "message": "**symbol** not found: XYZ"})).fetch(req)
    assert r.status == NOT_FOUND
    r = _td(lambda q: httpx.Response(200, json={"status": "error", "code": 429, "message": "You have run out of API credits"})).fetch(req)
    assert r.status == RATE_LIMITED
    assert _td(lambda q: httpx.Response(503)).fetch(req).status == ERROR
    assert _td(lambda q: httpx.Response(200, text="<html>")).fetch(req).status == ERROR
    # index levels and listings without a MIC are not asked for
    r = _td(ok).fetch(Request("^GDAXI", SINCE))
    assert not r.attempted


def test_retry_after_parsing():
    now = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
    assert parse_retry_after("120") == 120
    assert parse_retry_after("Sun, 13 Dec 2026 12:01:00 GMT", now) == 60
    assert parse_retry_after("soon") is None and parse_retry_after(None) is None


# ---------- gate ----------

class Clock:
    def __init__(self):
        self.t, self.slept = 1_000_000.0, []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(round(s, 3))
        self.t += s


def test_gate_spacing_retry_after_backoff_and_breaker():
    c = Clock()
    g = Gate("p", min_interval=2.0, breaker_failures=3, breaker_minutes=10, backoff_base=4, backoff_max=60,
             clock=c, sleep=c.sleep, rand=lambda: 0.0)
    g.wait()
    g.wait()
    assert c.slept == [2.0]                                   # minimum spacing between two requests
    g.failure(RATE_LIMITED, retry_after=30)
    g.wait()
    assert c.slept[-1] == 30.0                                # Retry-After respected
    g.failure(ERROR)                                          # second in a row: backoff 4*2 = 8, half fixed with rand 0
    g.wait()
    assert c.slept[-1] == 4.0
    assert g.unavailable() is None
    g.failure(ERROR)                                          # third in a row: paused
    assert g.is_open() and "paused" in g.unavailable()
    c.t += 10 * 60 + 1
    assert not g.is_open()
    g.success()
    assert g.consecutive_failures == 0
    g.failure(RATE_LIMITED, retry_after=3600)                 # longer than the backoff cap: pause, no sleep in the run
    assert g.is_open()
    state = g.state()
    h = Gate("p", clock=c)
    h.restore(state)
    assert h.is_open() and h.consecutive_failures == 1


def test_gate_budget():
    g = quiet_gate("p", max_requests=2)
    g.wait()
    g.wait()
    assert "budget" in g.unavailable()


def test_breaker_stops_the_provider_inside_fetch():
    p = Fake("p", default=ERROR, gate=quiet_gate("p", breaker_failures=2))
    assert p.fetch(Request("A", SINCE)).status == ERROR
    r = p.fetch(Request("B", SINCE))
    assert not r.attempted and len(p.calls) == 2              # no further request once paused


# ---------- chain ----------

def test_chain_cascade_rules():
    req = lambda p: Request("SAP.DE", SINCE, ticker="SAP", mic="XETR")  # noqa: E731
    a, b = Fake("a", default=NOT_FOUND), Fake("b")
    r, attempts = fetch_chain([a, b], req)
    assert r.status == OK and r.provider == "b" and len(attempts) == 2
    r, _ = fetch_chain([Fake("a", default=NOT_FOUND), Fake("b", default=NOT_FOUND)], req)
    assert r.status == NOT_FOUND                                          # everybody agreed
    r, _ = fetch_chain([Fake("a", default=RATE_LIMITED), Fake("b", default=NOT_FOUND)], req)
    assert r.status == RATE_LIMITED
    paused = Fake("b", gate=quiet_gate("b", max_requests=0))
    r, _ = fetch_chain([Fake("a", default=NOT_FOUND), paused], req)
    assert r.status == ERROR                                              # a paused provider makes not_found inconclusive
    b = Fake("b")
    r, _ = fetch_chain([Fake("a", default=ERROR), b], req, fallback_on=frozenset({NOT_FOUND}))
    assert r.status == ERROR and not b.calls                              # an error does not move an established symbol


def test_configured_names(monkeypatch):
    keys = {}
    monkeypatch.setattr(providers, "get_key", lambda n: keys.get(n))
    keys["PRICES_PROVIDERS"] = "twelvedata, yfinance, nope"
    assert providers.configured_names() == ["twelvedata", "yfinance"]
    keys.clear()
    keys["PRICES_PROVIDER"] = "yfinance"                                  # the former variable keeps working
    assert providers.configured_names() == ["yfinance", "twelvedata"]
    assert [p.name for p in providers.provider_chain()] == ["yfinance"]   # Twelve Data only with its key
    keys["TWELVEDATA_API_KEY"] = "k"
    assert [p.name for p in providers.provider_chain()] == ["yfinance", "twelvedata"]
    keys.clear()
    assert providers.provider_chain() == [] and providers.active_provider() is None


# ---------- pure rules ----------

def test_stale_rule_counts_trading_days():
    fri, mon = date(2026, 12, 11), date(2026, 12, 14)
    assert trading_days_behind(fri, mon, "XETR") == 0 and not is_stale(fri, mon, lag=0, mic="XETR")
    assert trading_days_behind(date(2026, 12, 7), mon, "XETR") == 4      # Tue..Fri
    assert is_stale(date(2026, 12, 7), mon, lag=3, mic="XETR") and not is_stale(date(2026, 12, 9), mon, lag=3, mic="XETR")
    assert is_stale(None)
    # exchange holidays do not count: Xetra is closed on 24 and 25 December, the NYSE only on the 25th
    assert trading_days_behind(date(2026, 12, 23), date(2026, 12, 28), "XETR") == 0
    assert trading_days_behind(date(2026, 12, 23), date(2026, 12, 28), "XNYS") == 1
    f = close_freshness(date(2026, 12, 8), "XETR", datetime(2026, 12, 14, 18, tzinfo=UTC))
    assert f["trading_days_behind"] == 4 and f["stale"] and f["status"] == "STALE" and f["expected"] == "2026-12-14"


def test_adjustment_detection_and_backoff():
    stored = {date(2026, 12, 1): (100.0, 95.0)}
    assert not job.adjusted(stored, [Bar(date(2026, 12, 1), None, None, None, 100.0, 95.05, 1)])
    assert job.adjusted(stored, [Bar(date(2026, 12, 1), None, None, None, 100.0, 93.0, 1)])        # dividend re-adjustment
    assert job.adjusted({date(2026, 12, 1): (100.0, None)}, [Bar(date(2026, 12, 1), None, None, None, 50.0, None, 1)])  # split
    assert [job.retry_days(n) for n in (1, 2, 3, 4, 5, 9)] == [None, None, 2, 4, 8, 14]


def test_not_found_needs_a_witness():
    lone = {"a": Result(NOT_FOUND, provider="p"), "b": Result(NOT_FOUND, provider="p")}
    assert job.confirm_not_found(lone) == 2 and lone["a"].status == ERROR
    seen = {"a": Result(NOT_FOUND, provider="p"), "b": Result(OK, provider="p")}
    assert job.confirm_not_found(seen) == 0 and seen["a"].status == NOT_FOUND


# ---------- the job against the database ----------

SLUGS = ["deutsche-telekom-ag", "allianz-se", "amazon-com-inc"]


def _clean(conn, ids):
    for t in ("price_bars", "price_dividends", "price_symbols", "market_metrics"):
        conn.execute(f"delete from {t} where company_id = any(%s::uuid[])", (ids,))
    conn.execute("delete from price_providers where provider like 'fake%%'")
    conn.execute("delete from price_runs where providers like 'fake%%' or (kind = 'market_metrics' and started_at > now() - interval '1 hour')")
    conn.commit()


@pytest.fixture
def db():
    with connect() as conn:
        rows = conn.execute("select id::text, slug from companies where slug = any(%s)", (SLUGS,)).fetchall()
        if len(rows) < 3:
            pytest.skip("fixture companies missing")
        ids = [r["id"] for r in rows]
        _clean(conn, ids)
        yield conn
        conn.rollback()
        _clean(conn, ids)


def todo(conn):
    out = [x for s in SLUGS for x in job.candidates(conn, 10, s)]
    conn.commit()
    assert len(out) == 3
    return out


def state(conn):
    return {r["slug"]: r for r in conn.execute(
        """select c.slug, ps.*, ps.company_id::text as company_id from price_symbols ps join companies c on c.id = ps.company_id where c.slug = any(%s)""", (SLUGS,)).fetchall()}


def due_ids(conn):
    ids = {c["company_id"] for c in job.candidates(conn, 100000, None)}
    conn.commit()
    return ids


def test_failed_downloads_never_mark_no_data(db):
    """The former bug: a lost download returned nothing and the whole batch became no_data for good."""
    p = Fake("fakea", default=ERROR)
    stats = job.run(db, [p], todo(db), SINCE, log=lambda s: None)
    assert stats["error"] == 3 and not stats["not_found"]
    st = state(db)
    assert {r["status"] for r in st.values()} == {"error"} and {r["fail_count"] for r in st.values()} == {1}
    assert {r["company_id"] for r in st.values()} <= due_ids(db)               # tried again next run
    job.run(db, [Fake("fakea", default=RATE_LIMITED)], todo(db), SINCE, log=lambda s: None)
    assert {r["fail_count"] for r in state(db).values()} == {1}                # throttling does not count against a symbol
    for _ in range(2):
        job.run(db, [Fake("fakea", default=ERROR)], todo(db), SINCE, log=lambda s: None)
    st = state(db)
    assert {r["fail_count"] for r in st.values()} == {3} and all(r["retry_after"] for r in st.values())
    assert not ({r["company_id"] for r in st.values()} & due_ids(db))         # paused after the third failure


def test_not_found_marks_no_data_with_recheck(db):
    script = {"DTE.DE": OK}
    stats = job.run(db, [Fake("fakea", script, default=NOT_FOUND)], todo(db), SINCE, log=lambda s: None)
    assert stats["ok"] == 1 and stats["not_found"] == 2
    st = state(db)
    nd = [r for r in st.values() if r["status"] == "no_data"]
    assert len(nd) == 2 and all(r["last_outcome"] == NOT_FOUND for r in nd)
    days = (nd[0]["retry_after"] - datetime.now(UTC)).days
    assert 28 <= days <= 30
    assert not ({r["company_id"] for r in nd} & due_ids(db))
    # recheck after the pause; and rows marked no_data before outcomes existed are due at once
    db.execute("update price_symbols set retry_after = now() - interval '1 day' where company_id = %s", (nd[0]["company_id"],))
    db.execute("update price_symbols set retry_after = null, last_outcome = null where company_id = %s", (nd[1]["company_id"],))
    db.commit()
    assert {r["company_id"] for r in nd} <= due_ids(db)
    # nothing answered at all: a not_found is not believed
    stats = job.run(db, [Fake("fakea", default=NOT_FOUND)], [x for x in todo(db) if x["status"] != "ok"], SINCE, log=lambda s: None)
    assert stats["unconfirmed"] == 2 and stats["error"] == 2


def test_incremental_upsert_and_full_reload(db):
    first_end = END - timedelta(days=14)
    p = Fake("fakea", end=first_end)
    job.run(db, [p], todo(db), SINCE, log=lambda s: None)
    assert {r.since for r in p.calls} == {SINCE}                               # new symbols: full history
    last = db.execute("select max(date) as d from price_bars where provider = 'fakea'").fetchone()["d"]
    db.commit()

    def more_volume(req):
        return Result(OK, bars(req.since, END, volume=5000), None)
    p2 = Fake("fakea", default=more_volume)
    stats = job.run(db, [p2], todo(db), SINCE, log=lambda s: None)
    assert {r.since for r in p2.calls} == {last - timedelta(days=10)}          # only the overlap and the new days
    assert stats["incremental"] == 3 and not stats["reloaded"]
    assert all(not r.need_currency for r in p2.calls)                          # currency known: not asked again
    vol = db.execute("select volume, open from price_bars where provider = 'fakea' and date = %s limit 1", (last,)).fetchone()
    assert vol["volume"] == 5000                                               # volume (and open/high/low) updated
    db.commit()

    def readjusted(req):
        return Result(OK, bars(req.since, END, factor=0.9), None)
    p3 = Fake("fakea", default=readjusted)
    stats = job.run(db, [p3], todo(db), SINCE, log=lambda s: None)
    assert stats["reloaded"] == 3
    assert sorted({r.since for r in p3.calls}) == [SINCE, END - timedelta(days=10)]
    early = db.execute("select close::float8, adj_close::float8 from price_bars where provider = 'fakea' order by date limit 1").fetchone()
    assert early["adj_close"] == pytest.approx(early["close"] * 0.9, rel=1e-4)  # whole history on the new basis
    db.commit()


def test_provider_chain_per_symbol(db):
    a, b = Fake("fakea", {"AMZN": NOT_FOUND}), Fake("fakeb")
    stats = job.run(db, [a, b], todo(db), SINCE, log=lambda s: None)
    assert stats["ok"] == 3 and stats["via_fakeb"] == 1
    st = state(db)
    assert st["amazon-com-inc"]["provider"] == "fakeb" and st["allianz-se"]["provider"] == "fakea"
    assert db.execute("select count(*) as n from price_bars b join companies c on c.id = b.company_id "
                      "where c.slug = 'amazon-com-inc' and b.provider = 'fakeb'").fetchone()["n"] > 0
    db.commit()
    # established symbols stay with the provider of their bars; a passing error does not switch the series
    a2, b2 = Fake("fakea", {"DTE.DE": ERROR}), Fake("fakeb")
    stats = job.run(db, [a2, b2], todo(db), SINCE, log=lambda s: None)
    assert {r.symbol for r in b2.calls} == {"AMZN"} and {r.symbol for r in a2.calls} == {"DTE.DE", "ALV.DE"}
    st = state(db)
    assert st["deutsche-telekom-ag"]["status"] == "ok" and st["deutsche-telekom-ag"]["last_outcome"] == ERROR
    assert st["deutsche-telekom-ag"]["fail_count"] == 1 and st["deutsche-telekom-ag"]["provider"] == "fakea"


def test_breaker_pauses_and_status_endpoint(db, monkeypatch):
    p = Fake("fakea", default=ERROR, gate=quiet_gate("fakea", breaker_failures=2))
    stats = job.run(db, [p], todo(db), SINCE, log=lambda s: None)
    assert stats["error"] == 1 and stats["skipped"] == 2 and len(p.calls) == 2
    assert len(state(db)) == 1                                                  # skipped symbols are left untouched
    row = db.execute("select * from price_providers where provider = 'fakea'").fetchone()
    assert row["open_until"] > datetime.now(UTC)
    db.commit()
    # a new run sees the paused provider and asks nobody
    p2 = Fake("fakea")
    stats = job.run(db, [p2], todo(db), SINCE, log=lambda s: None)
    assert not p2.calls and stats["skipped"] == 3
    from app.main import app
    monkeypatch.setattr(providers, "provider_chain", lambda names=None: [Fake("fakea")])
    s = TestClient(app).get("/v1/prices/status").json()
    assert s["provider"] == "fakea" and s["providers"][0]["breaker_open"] is True
    assert s["providers"][0]["consecutive_failures"] >= 2


def test_status_market_and_coverage_gate(db, monkeypatch):
    from app.main import app
    c = TestClient(app)
    old_end = last_weekday_before(END - timedelta(days=39))
    job.run(db, [Fake("fakea", end=old_end), Fake("fakeb")], todo(db), SINCE, log=lambda s: None)
    s = c.get("/v1/prices/status").json()
    assert s["as_of"] == old_end.isoformat()                                    # newest stored close, not today
    assert s["coverage"]["ok"] >= 3 and s["coverage"]["stale"] >= 3
    m = c.get("/v1/companies/allianz-se/market")
    assert m.status_code == 200, m.text
    d = m.json()
    assert d["last_date"] == old_end.isoformat() and d["stale"] is True and d["price_at"]
    assert any("not current" in n for n in d["notes"])
    # coverage gate: stale prices -> market_metrics keeps its previous values
    cid = db.execute("select id::text from companies where slug = 'allianz-se'").fetchone()["id"]
    db.execute("insert into market_metrics (company_id, code, value, currency, price_date) values (%s, 'pe', 12.5, 'EUR', %s)",
               (cid, old_end))
    db.commit()
    r = market_job.refresh("allianz-se")
    assert r["degraded"] is True and r["kept_rows"] == 1
    assert db.execute("select value from market_metrics where company_id = %s and code = 'pe'", (cid,)).fetchone()["value"] == 12.5
    run = db.execute("select * from price_runs where kind = 'market_metrics' order by id desc limit 1").fetchone()
    assert run["degraded"] is True
    db.commit()
    # current prices -> rewritten (the placeholder row goes)
    r = market_job.refresh("allianz-se", today=old_end + timedelta(days=1))
    assert not r.get("degraded")
    assert db.execute("select value from market_metrics where company_id = %s and code = 'pe'", (cid,)).fetchone() is None \
        or db.execute("select value from market_metrics where company_id = %s and code = 'pe'", (cid,)).fetchone()["value"] != 12.5
    db.commit()
    job.run(db, [Fake("fakea")], todo(db), SINCE, log=lambda s: None)             # current closes up to the last weekday
    d = c.get("/v1/companies/allianz-se/market").json()
    assert d["stale"] is False and d["last_date"] == END.isoformat()
    assert c.get("/v1/prices/status").json()["as_of"] == END.isoformat()


def test_index_levels_incremental(monkeypatch):
    from app import indices
    with connect() as conn:
        codes = {r["code"] for r in conn.execute("select code from indices").fetchall()}
        defn = next((d for d in indices.INDICES if d.code in codes and d.yahoo), None)
        if defn is None:
            pytest.skip("no index with a level symbol in this database")
        conn.execute("delete from index_levels where provider = 'fakea'")
        conn.commit()
        p = Fake("fakea")
        monkeypatch.setattr(providers, "provider_chain", lambda names=None: [p])
        try:
            n = indices.load_levels(conn, defn, SINCE)
            conn.commit()
            assert n > 0 and p.calls[-1].since == SINCE and p.calls[-1].symbol == defn.yahoo
            indices.load_levels(conn, defn, SINCE)
            conn.commit()
            assert p.calls[-1].since == END - timedelta(days=10)
        finally:
            conn.rollback()
            conn.execute("delete from index_levels where provider = 'fakea'")
            conn.execute("delete from price_providers where provider like 'fake%%'")
            conn.commit()
