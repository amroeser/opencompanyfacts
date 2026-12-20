"""Crypto (app/crypto, app/routers/crypto.py): the automatic top list, the provider chain with its gates, the 24/7
calendar XCRY, companies' holdings from SEC XBRL frames and report text, and the API. Recorded answers only."""
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import crypto as C
from app import exports, freshness, worker
from app import market_calendar as cal
from app.crypto import holdings as H
from app.db import connect
from app.main import app
from app.prices.gate import Gate
from app.prices.providers import ERROR, NOT_FOUND, OK, RATE_LIMITED, Request, Result

FX = Path(__file__).resolve().parent.parent / "fixtures" / "r3_sentiment"
client = TestClient(app)


def _fx(name):
    return json.loads((FX / name).read_text("utf-8"))


# ---------------------------------------------------------------- top list

def test_top_list_leaves_out_stablecoins_and_copies():
    seen = C.select(C.parse_tickers(_fx("coinpaprika_tickers.json")), 10)
    tracked = [c.symbol for c in seen if c.tracked]
    assert tracked[:3] == ["BTC", "ETH", "BNB"] and len(tracked) == 10
    why = {c.symbol: c.excluded for c in seen if not c.tracked}
    assert why == {"USDT": "pegged", "USDC": "pegged", "STETH": "derivative"}


def test_top_list_size_from_setting(monkeypatch):
    monkeypatch.setenv("CRYPTO_TOP_N", "3")
    assert C.top_n() == 3
    monkeypatch.setenv("CRYPTO_TOP_N", "nonsense")
    assert C.top_n() == 10


# ---------------------------------------------------------------- providers

def test_paprika_midnight_price_is_the_close_of_the_day_before():
    rows = _fx("coinpaprika_btc_historical.json")
    first = datetime.fromisoformat(rows[0]["timestamp"].replace("Z", "+00:00")).date()
    bars = C.paprika_bars(rows, first + timedelta(days=5))
    assert bars[0].date == first - timedelta(days=1) and bars[0].close == rows[0]["price"]
    assert bars[-1].date < first + timedelta(days=5)            # a day not yet closed is left out
    assert [b.date for b in bars] == sorted(b.date for b in bars)


def _gate(name):
    return Gate(name, min_interval=0, sleep=lambda s: None, rand=lambda: 0.0)


class Resp:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._body, self.headers, self.text = status, body, headers or {}, json.dumps(body)

    def json(self):
        return self._body


def test_paprika_rate_limit_then_success(monkeypatch):
    answers = [Resp(429, {"error": "slow down"}, {"retry-after": "1"}), Resp(200, _fx("coinpaprika_btc_historical.json"))]
    monkeypatch.setattr(C.httpx, "get", lambda *a, **k: answers.pop(0))
    p = C.CoinPaprika(_gate("coinpaprika"))
    res = p.fetch(Request("btc-bitcoin", date(2026, 10, 1)))
    assert res.status == OK and res.provider == "coinpaprika" and res.currency == "USD" and res.bars
    assert p.gate.consecutive_failures == 0


def test_paprika_unknown_coin_is_not_found(monkeypatch):
    monkeypatch.setattr(C.httpx, "get", lambda *a, **k: Resp(404, {"error": "id not found"}))
    assert C.CoinPaprika(_gate("coinpaprika")).fetch(Request("nope", date(2026, 10, 1))).status == NOT_FOUND


def test_chain_moves_on_and_coingecko_needs_its_key(monkeypatch):
    monkeypatch.setenv("CRYPTO_PROVIDERS", "coinpaprika,coingecko")
    monkeypatch.delenv("COINGECKO_API_KEY", raising=False)
    assert [p.name for p in C.chain({"coinpaprika": _gate("coinpaprika"), "coingecko": _gate("coingecko")})] == ["coinpaprika"]

    class Down:
        name = "a"

        def fetch(self, req):
            return Result(ERROR, message="down", provider="a")

    class Up:
        name = "b"

        def fetch(self, req):
            return Result(OK, bars=C.paprika_bars(_fx("coinpaprika_btc_historical.json"), date(2030, 1, 1)), provider="b")

    assert C.fetch([Down(), Up()], Request("btc-bitcoin", date(2026, 1, 1))).provider == "b"
    assert C.fetch([Down()], Request("btc-bitcoin", date(2026, 1, 1))).status == ERROR


def test_coingecko_is_refused_by_its_robots_txt(monkeypatch):
    """The gate of the whole app reads robots.txt: CoinGecko disallows /api/v3, so nothing is sent."""
    from app import robots_gate
    monkeypatch.setattr(robots_gate, "robots_text", lambda url, ua: "User-agent: *\nDisallow: /api/v3")
    with pytest.raises(robots_gate.RobotsDisallowed):
        robots_gate.check(f"{C.GECKO}/coins/bitcoin/market_chart", C.UA)


def test_gecko_bars():
    ms = int(datetime(2026, 12, 10, tzinfo=UTC).timestamp() * 1000)
    body = {"prices": [[ms, 100.0], [ms + 3600_000, 101.0]], "total_volumes": [[ms, 5.0]]}
    bars = C.gecko_bars(body, date(2026, 12, 13))
    assert [(b.date, b.close, b.volume) for b in bars] == [(date(2026, 12, 9), 100.0, 5)]


def test_rate_limited_status_has_retry_after():
    r = C._status(Resp(429, {}, {"retry-after": "30"}))
    assert r.status == RATE_LIMITED and r.retry_after == 30.0


# ---------------------------------------------------------------- calendar XCRY

def test_crypto_calendar_has_no_weekend_and_closes_at_midnight():
    sat = date(2026, 12, 12)
    assert cal.is_trading_day("XCRY", sat) and cal.holidays("XCRY", 2026) == []
    assert cal.previous_trading_day("XCRY", date(2026, 12, 14)) == date(2026, 12, 13)
    assert cal.last_closed_session("XCRY", datetime(2026, 12, 13, 0, 5, tzinfo=UTC)) == date(2026, 12, 12)
    assert cal.session("XCRY", datetime(2026, 12, 13, 3, tzinfo=UTC)) == "regular"
    assert cal.continuous("XCRY") and not cal.continuous("XETR") and not cal.continuous(None)


def test_crypto_calendar_never_makes_a_share_price_day(monkeypatch):
    monkeypatch.setenv("PRICES_MICS", "XCRY,XETR")
    assert cal.price_mics() == ("XETR",)
    assert not cal.should_fetch_prices(date(2026, 12, 12))                   # Saturday
    assert not cal.should_fetch_prices(date(2026, 12, 12), ("XCRY",))


def test_crypto_calendar_never_starts_the_share_price_slot(monkeypatch):
    """The r2 price slot runs when an exchange of price_mics() closed a session since the last run: XCRY is never one."""
    from app import worker
    from app.prices.freshness import new_session_since
    ran = []
    monkeypatch.setattr(worker, "run_job", lambda name: ran.append(name) or True)
    monkeypatch.setattr(worker, "last_price_run", lambda: None)
    for env in ("XCRY", "XCRY,XETR"):
        monkeypatch.setenv("PRICES_MICS", env)
        assert "XCRY" not in cal.price_mics() and "XCRY" not in cal.default_price_mics()
        # Saturday after a good Friday run: a crypto day closed at midnight, but no exchange session
        assert worker.prices_slot(datetime(2026, 12, 12, 22, 30, tzinfo=UTC), datetime(2026, 12, 11, 22, 30, tzinfo=UTC))
        assert ran == []
    assert not new_session_since(datetime(2026, 12, 11, 22, 30, tzinfo=UTC), datetime(2026, 12, 13, 22, 30, tzinfo=UTC), ("XCRY",))


def test_freshness_counts_crypto_in_calendar_days():
    ds = freshness.BY_KEY["crypto_prices"]
    assert ds.mics == ("XCRY",)
    now = datetime(2026, 12, 14, 12, tzinfo=UTC)                             # Monday
    r = freshness.evaluate(ds, now=now, last_run=now, fetched=now, newest=date(2026, 12, 11), count=10, mics=ds.mics)
    assert r["content"]["age"] == 2 and r["status"] == "OK"                  # Saturday and Sunday count
    r = freshness.evaluate(ds, now=now, last_run=now, fetched=now, newest=date(2026, 12, 9), count=10, mics=ds.mics)
    assert r["status"] in ("AGING", "STALE")


# ---------------------------------------------------------------- holdings: SEC frames and text

def test_quarters():
    assert H.quarters(date(2026, 12, 13), 3) == ["CY2026Q3I", "CY2026Q2I", "CY2026Q1I"]
    assert H.quarters(date(2026, 2, 1), 2) == ["CY2025Q4I", "CY2025Q3I"]


def test_frames_combine_current_and_noncurrent():
    nc = _fx("sec_frame_crypto_noncurrent.json")["data"]
    row = nc[0]
    frames = {H.FV_NONCURRENT: nc, H.FV_CURRENT: [dict(row, val=1000)], H.COST: [dict(row, val=5)]}
    h = H.combine_frames(frames)[(int(row["cik"]), row["end"])]
    assert h["fair_value"] == row["val"] + 1000 and h["cost_basis"] == 5
    assert h["concept"] == "CryptoAssetFairValueCurrent+CryptoAssetFairValueNoncurrent+CryptoAssetCost"
    total = H.combine_frames({H.FV: [dict(row, val=7)], H.FV_NONCURRENT: [row]})[(int(row["cik"]), row["end"])]
    assert total["fair_value"] == 7                                          # the tagged total wins


@pytest.mark.parametrize("s,lang,expected", [
    ("640,031", "en", 640031.0), ("11.5", "en", 11.5), ("1.200", "de", 1200.0), ("1.200,5", "de", 1200.5),
    ("1,23,456", "en", None), ("8,033", "en", 8033.0),
])
def test_parse_number(s, lang, expected):
    assert H.parse_number(s, lang) == expected


def test_holding_sentence_takes_the_balance_sheet_date():
    text = ("As of September 30, 2025, we held approximately 640,031 bitcoins. Since then we purchased more and "
            "as of October 26, 2025 we held 640,808 bitcoins.\nWe also hold 12,000 ETH in a separate wallet.")
    q = H.quantities(text, "en", date(2025, 9, 30))
    assert q["BTC"][0] == 640031 and "September 30, 2025" in q["BTC"][1] and q["BTC"][2] == date(2025, 9, 30)
    assert q["ETH"][0] == 12000 and q["ETH"][2] == date(2025, 9, 30)


def test_holder_must_be_the_reporting_entity_and_dates_count():
    assert H.quantities("Strategy (NASDAQ:MSTR), which owns 641,692 BTC valued at $61 billion.", "en", date(2025, 8, 31)) == {}
    assert H.quantities("Over 220 public companies were collectively holding about 592,100 bitcoins.", "en", date(2025, 3, 31)) == {}
    later = H.quantities("As of February 25, 2026, we held approximately 9,542.16 bitcoins.", "en", date(2025, 12, 31))
    assert later["BTC"][2] == date(2026, 2, 25)                                  # an update after the year end keeps its date
    old = "Argo held 2,441 Bitcoin (fair valued at $80 million as at 31 December 2022) on its balance sheet. The Group held 2,441 Bitcoin."
    assert H.quantities(old.split(". ")[0] + ". We held 2,441 Bitcoin as at 31 December 2022.", "en", date(2024, 12, 31)) == {}
    assert H.sentence_dates("Zum 31. Dezember 2025 und am March 3, 2026") == [date(2026, 3, 3), date(2025, 12, 31)] or \
        sorted(H.sentence_dates("Zum 31. Dezember 2025 und am March 3, 2026")) == [date(2025, 12, 31), date(2026, 3, 3)]


def test_ambiguous_quantities_are_skipped_and_limits_hold():
    text = "We held 100 bitcoins in cold storage. The fund held 250 bitcoins at year end."
    assert H.quantities(text, "en", date(2025, 12, 31)) == {}
    assert H.quantities("We held 22,000,000 bitcoins.", "en", None) == {}
    assert H.quantities("We purchased 5,000 bitcoins.", "en", None) == {}       # buying is not holding
    assert H.quantities("The company owns 3 bitcoin miners.", "en", None) == {}      # machines, not coins


def test_german_holding_sentence():
    q = H.quantities("Zum 31. Dezember 2025 hielt die Gesellschaft insgesamt 1.200 Bitcoin.", "de", date(2025, 12, 31))
    assert q["BTC"][0] == 1200


def test_position_and_market_metrics():
    rows = [{"as_of": date(2026, 9, 30), "asset": "BTC", "quantity": 10.0, "fair_value": None, "currency": None},
            {"as_of": date(2026, 9, 30), "asset": "CRYPTO", "quantity": None, "fair_value": 900.0, "currency": "USD"},
            {"as_of": date(2026, 6, 30), "asset": "CRYPTO", "quantity": None, "fair_value": 500.0, "currency": "USD"}]
    closes = {"BTC": {"close_usd": 100.0, "date": date(2026, 12, 12)}}
    p = H.position(rows, closes)
    assert p["value_usd"] == 1000.0 and p["basis"] == "quantity_x_latest_close"
    m = H.with_market(p, 4000.0, "EUR", 0.5)                                 # 1000 USD = 500 EUR
    assert m["share_of_market_cap"] == 0.125 and m["mnav"] == 8.0 and m["sensitivity_10pct"] == pytest.approx(0.0125)
    reported = H.position(rows[1:], {})
    assert reported["value_usd"] == 900.0 and reported["basis"] == "reported_fair_value"
    assert H.with_market(reported, None, None, None)["share_of_market_cap"] is None
    # several assets with a reported fair value and no close: the value is their sum, not the first row
    many = [{"as_of": date(2026, 9, 30), "asset": "ETH", "quantity": None, "fair_value": 300.0, "currency": "USD"},
            {"as_of": date(2026, 9, 30), "asset": "SOL", "quantity": None, "fair_value": 200.0, "currency": None},
            {"as_of": date(2026, 6, 30), "asset": "ETH", "quantity": None, "fair_value": 999.0, "currency": "USD"}]
    s = H.position(many, {})
    assert s["value_usd"] == 500.0 and {a["asset"] for a in s["assets"]} == {"ETH", "SOL"}
    assert H.position(many[:1] + [dict(many[1], currency="EUR")], {})["value_usd"] is None    # mixed currencies: unknown, not wrong
    total = H.position(many[:2] + [{"as_of": date(2026, 9, 30), "asset": "CRYPTO", "quantity": None, "fair_value": 520.0, "currency": "USD"}], {})
    assert total["value_usd"] == 520.0                                           # the reported total is not added to its parts


# ---------------------------------------------------------------- database and API

@pytest.fixture
def holder():
    cid, slug = str(uuid.uuid4()), f"crypto-test-{uuid.uuid4().hex[:8]}"
    pid, pslug = str(uuid.uuid4()), f"crypto-platform-{uuid.uuid4().hex[:8]}"
    with connect() as c:
        for i, s, n in ((cid, slug, "Crypto Test Holder Inc"), (pid, pslug, "Crypto Test Platform Inc")):
            c.execute("insert into companies (id, slug, name, country_code) values (%s, %s, %s, 'US')", (i, s, n))
        c.execute("""insert into crypto_assets (id, symbol, name, rank, tracked) values ('zz-testcoin', 'ZZT', 'Testcoin', 999, false)
                     on conflict (id) do nothing""")
        c.execute("insert into crypto_prices (asset_id, date, close_usd, provider) values ('zz-testcoin', current_date - 1, 50, 'coinpaprika') on conflict do nothing")
        c.execute("""insert into company_crypto_holdings (company_id, as_of, asset, quantity, source, concept, excerpt)
                     values (%s, current_date - 60, 'ZZT', 1000, 'report_text', 'text:holding-sentence', 'We held 1,000 ZZT.')""", (cid,))
        c.execute("""insert into company_crypto_holdings (company_id, as_of, asset, fair_value, currency, source, concept, accession)
                     values (%s, current_date - 60, 'CRYPTO', 60000, 'USD', 'sec_xbrl', 'CryptoAssetFairValue', '0000000000-26-000001')""", (cid,))
        c.execute("""insert into company_crypto_holdings (company_id, as_of, asset, fair_value, currency, source, concept, platform_operator)
                     values (%s, current_date - 60, 'CRYPTO', 9e12, 'USD', 'sec_xbrl', 'CryptoAssetFairValue', true)""", (pid,))
        c.execute("insert into market_metrics (company_id, code, value, currency, price_date) values (%s, 'market_cap', 200000, 'USD', current_date - 1)", (cid,))
        c.commit()
    yield slug, pslug
    with connect() as c:
        c.execute("delete from companies where id = any(%s)", ([cid, pid],))
        c.execute("delete from crypto_assets where id = 'zz-testcoin'")
        c.commit()


def test_company_holdings_api(holder):
    slug, pslug = holder
    r = client.get(f"/v1/companies/{slug}/crypto-holdings").json()
    assert len(r["holdings"]) == 2 and not r["platform_operator"]
    latest = r["latest"]
    assert latest["basis"] == "quantity_x_latest_close" and latest["value_usd"] == 50000
    assert latest["share_of_market_cap"] == pytest.approx(0.25) and latest["mnav"] == pytest.approx(4.0)
    assert r["attribution"] == ["Data: CoinPaprika (coinpaprika.com)"]
    p = client.get(f"/v1/companies/{pslug}/crypto-holdings").json()
    assert p["platform_operator"] and p["platform_note"]


def test_holders_ranking_leaves_out_platforms(holder):
    slug, pslug = holder
    items = client.get("/v1/crypto/holders?limit=500").json()["items"]
    assert slug in [i["slug"] for i in items] and pslug not in [i["slug"] for i in items]
    items = client.get("/v1/crypto/holders?limit=500&include_platforms=true").json()["items"]
    assert items[0]["slug"] == pslug and items[0]["platform_operator"]


def test_holders_ranking_leaves_out_crypto_funds(holder):
    slug, _ = holder
    with connect() as c:
        cik = f"{uuid.uuid4().int % 10**10:010d}"
        cid = c.execute("update companies set cik = %s where slug = %s returning id", (cik, slug)).fetchone()["id"]
        c.execute("insert into sec_company_meta (company_id, cik, sic) values (%s, %s, '6221')", (cid, cik))
        c.commit()
    try:
        assert slug not in [i["slug"] for i in client.get("/v1/crypto/holders?limit=500").json()["items"]]
        assert slug in [i["slug"] for i in client.get("/v1/crypto/holders?limit=500&include_funds=true").json()["items"]]
        assert client.get(f"/v1/companies/{slug}/crypto-holdings").json()["investment_vehicle"]
    finally:
        with connect() as c:
            c.execute("delete from sec_company_meta where cik = %s", (cik,))
            c.commit()


def test_crypto_assets_api_and_unknown_asset():
    r = client.get("/v1/crypto/assets")
    assert r.status_code == 200 and r.json()["calendar"] == "XCRY" and r.json()["attribution"]
    assert client.get("/v1/crypto/assets/does-not-exist/prices").status_code == 404


def test_store_top_keeps_dropped_coins_untracked():
    from app.crypto.__main__ import store_top
    coins = C.select(C.parse_tickers(_fx("coinpaprika_tickers.json")), 2)
    with connect() as c:
        c.execute("savepoint s")
        store_top(c, coins)
        assert {r["id"] for r in c.execute("select id from crypto_assets where tracked").fetchall()} == {"btc-bitcoin", "eth-ethereum"}
        store_top(c, C.select(C.parse_tickers(_fx("coinpaprika_tickers.json"))[1:], 1))
        rows = {r["id"]: r["tracked"] for r in c.execute("select id, tracked from crypto_assets where id in ('btc-bitcoin', 'eth-ethereum')").fetchall()}
        assert rows == {"btc-bitcoin": False, "eth-ethereum": True}
        c.rollback()


# ---------------------------------------------------------------- wiring

def test_wiring_exports_worker_and_hosts():
    assert {"crypto_assets", "crypto_prices"} <= exports.EXCLUDED_TABLES
    assert "company_crypto_holdings" not in exports.EXCLUDED_TABLES
    assert worker.JOBS["crypto"].module == "app.crypto" and worker.module_exists("app.crypto")
    assert "crypto" in {label for label, _, _ in worker.SCHEDULE}
    hosts = {httpx.URL(t["url"]).host for t in json.loads((Path(worker.__file__).parent / "source_targets.json").read_text("utf-8"))["targets"]}
    assert {"api.coinpaprika.com", "api.coingecko.com", "data.sec.gov"} <= hosts
