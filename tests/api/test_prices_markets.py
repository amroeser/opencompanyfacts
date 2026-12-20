"""Prices beyond Europe and the US, and the fair plan of the daily price run (branch r2-prices).

Symbols per exchange (Yahoo suffix and the exchange's own code), the home-exchange rule, the other-board retry for
Korea and Taiwan, intraday bars that are never stored nor taken as a re-adjustment, the interleaved queues with a time
budget, the coverage gate over the planned symbols, FX for the new quote currencies and the benchmark of the listing's
country. No test fetches anything from the network."""
from datetime import UTC, date, datetime, timedelta

import pytest

from app.analysis.prices import ECB_FX_COUNTRY, USD_PEGS, normalise_currency, per_eur
from app.db import connect
from app.indices import BY_CODE, INDICES
from app.price_moves import choose_benchmark
from app.prices import (
    MIC_COUNTRY,
    MIC_SUFFIX,
    china_suffix,
    local_code,
    pick_listing,
    provider_ticker,
    yahoo_alternative,
    yahoo_alternatives,
    yahoo_symbol,
)
from app.prices import __main__ as job
from app.prices import market_job
from app.prices.freshness import final_through, provisional
from app.prices.providers import OK, Bar, Result, TwelveDataProvider

at = lambda *a: datetime(*a, tzinfo=UTC)  # noqa: E731


@pytest.mark.parametrize("ticker,mic,symbol", [
    ("7203", "XTKS", "7203.T"), ("72030", "XTKS", "7203.T"), ("130A", "XTKS", "130A.T"), ("130A0", "XTKS", "130A.T"),
    ("5930", "XKRX", "005930.KS"), ("247540", "XKOS", "247540.KQ"),
    ("700", "XHKG", "0700.HK"), ("00700", "XHKG", "0700.HK"), ("9988", "XHKG", "9988.HK"), ("5", "XHKG", "0005.HK"),
    ("600519", "XSHG", "600519.SS"), ("858", "XSHE", "000858.SZ"), ("000858", "XSHG", "000858.SZ"),   # the code decides
    ("RELIANCE", "XNSE", "RELIANCE.NS"), ("M&M", "XNSE", "M&M.NS"), ("RELIANCE", "XBOM", "RELIANCE.BO"),
    ("2330", "XTAI", "2330.TW"), ("50", "XTAI", "0050.TW"), ("6488", "ROCO", "6488.TWO"),
    ("BHP", "XASX", "BHP.AX"), ("D05", "XSES", "D05.SI"), ("FPH", "XNZE", "FPH.NZ"), ("BBCA", "XIDX", "BBCA.JK"),
    ("RY", "XTSE", "RY.TO"), ("BBD.B", "XTSE", "BBD-B.TO"), ("NFG", "XTSX", "NFG.V"),
    ("PETR4", "BVMF", "PETR4.SA"), ("GFNORTE O", "XMEX", "GFNORTEO.MX"), ("WALMEX *", "XMEX", "WALMEX.MX"),
    ("2222", "XSAU", "2222.SR"), ("TEVA", "XTAE", "TEVA.TA"), ("NPN", "XJSE", "NPN.JO"),
    ("THYAO", "XIST", "THYAO.IS"), ("ARION", "XICE", "ARION.IC"), ("LHV1T", "XTAL", "LHV1T.TL"),
    ("GRD1R", "XRIS", "GRD1R.RG"), ("TEL1L", "XLIT", "TEL1L.VS"), ("OTE", "ATHX", "OTE.AT"),
    # the former rules stay as they were
    ("BRK.B", "XNYS", "BRK-B"), ("SAP", "XETR", "SAP.DE"), ("NOVOB", "XCSE", "NOVOB.CO"), ("SIE", "XXXX", None),
])
def test_symbol_per_exchange(ticker, mic, symbol):
    assert yahoo_symbol(ticker, mic) == symbol


def test_local_codes_and_the_provider_ticker():
    assert local_code("700", "XHKG") == "0700" and local_code("80737", "XHKG") == "80737"
    assert china_suffix("600519") == ".SS" and china_suffix("300750") == ".SZ" and china_suffix("900901") == ".SS"
    assert china_suffix("830799") is None and china_suffix("ABC") is None
    assert provider_ticker("5930", "XKRX") == "005930" and provider_ticker("brk.b", "XNYS") == "BRK.B"   # US: as stored
    # every exchange with a suffix has a country, and the suffixes of different countries never collide
    assert set(MIC_SUFFIX) <= set(MIC_COUNTRY)
    by_suffix: dict[str, set] = {}
    for m, s in MIC_SUFFIX.items():
        by_suffix.setdefault(s, set()).add(MIC_COUNTRY[m])
    assert all(len(c) == 1 for c in by_suffix.values())


def test_other_board_and_nordic_alternatives():
    assert yahoo_alternatives("005930.KS") == ["005930.KQ"] and yahoo_alternatives("247540.KQ") == ["247540.KS"]
    assert yahoo_alternatives("6488.TW") == ["6488.TWO"] and yahoo_alternatives("6488.TWO") == ["6488.TW"]
    assert yahoo_alternative("NOVOB.CO") == "NOVO-B.CO"         # only asked after the plain symbol had no data
    assert yahoo_alternatives("7203.T") == [] and yahoo_alternative("SAP.DE") is None


def test_home_exchange_first():
    L = lambda *xs: [{"ticker": t, "mic": m, "is_primary": p} for t, m, p in xs]  # noqa: E731
    assert pick_listing(L(("TM", "XNYS", True), ("7203", "XTKS", False)), "JP")["mic"] == "XTKS"
    assert pick_listing(L(("BABA", "XNYS", True), ("9988", "XHKG", False)), "KY")["mic"] == "XNYS"   # no home exchange
    assert pick_listing(L(("RELIANCE", "XNSE", False), ("500325", "XBOM", False)), "IN")["mic"] == "XNSE"
    assert pick_listing(L(("SAP", "XDUS", False), ("SAP", "XETR", False), ("SAP", "XFRA", False)), "DE")["mic"] == "XETR"
    assert pick_listing(L(("SHOP", "XNYS", True), ("SHOP", "XTSE", True)), "CA")["mic"] == "XTSE"
    assert pick_listing(L(("X", "XKRX", False),), "KR")["mic"] == "XKRX"
    assert pick_listing(L(("X", "XXXX", True),), "KR") is None


# ---------- intraday bars ----------

def test_intraday_bars_are_provisional():
    # Riyadh (no calendar here yet): 22:00 UTC rule; Xetra by its calendar; a past holiday is not intraday
    assert provisional(date(2026, 12, 13), "XSAU", at(2026, 12, 13, 11, 40))
    assert not provisional(date(2026, 12, 13), "XSAU", at(2026, 12, 13, 22, 5))
    assert provisional(date(2026, 12, 11), "XETR", at(2026, 12, 11, 12, 0))
    assert not provisional(date(2026, 12, 11), "XETR", at(2026, 12, 11, 17, 0))
    assert not provisional(date(2026, 12, 25), "XETR", at(2026, 12, 28, 12, 0))       # holiday bar of a fake provider
    assert final_through("XNYS", at(2026, 12, 12, 3, 0)) == date(2026, 12, 11)


def _bars(*days, close=100.0):
    return [Bar(d, close, close, close, close, close, 1) for d in days]


def test_final_bars_and_the_readjustment_check():
    res = job.final_bars(Result(OK, _bars(date(2026, 12, 10), date(2026, 12, 11))), "XETR", at(2026, 12, 11, 12, 0))
    assert [b.date for b in res.bars] == [date(2026, 12, 10)]
    # the stored bar of 11 December was fetched at noon: its close differs from the final one, and that is no re-adjustment
    stored = {date(2026, 12, 10): (100.0, 100.0, False), date(2026, 12, 11): (97.0, 97.0, True)}
    assert not job.adjusted(stored, _bars(date(2026, 12, 10), date(2026, 12, 11)))
    stored[date(2026, 12, 11)] = (97.0, 97.0, False)                                   # a final close that changed: yes
    assert job.adjusted(stored, _bars(date(2026, 12, 10), date(2026, 12, 11)))
    assert job.adjusted({date(2026, 12, 10): (90.0, 90.0)}, _bars(date(2026, 12, 10)))   # former two-item form


# ---------- the plan ----------

def test_interleave_by_weight():
    out = job.interleave([(list(range(20)), 8), (["n1", "n2", "n3"], 1), (["r1", "r2"], 1)])
    assert out[:10].count("n1") == 1 and "r1" in out[:10] and len(out) == 25
    assert job.interleave([([], 8), (["n"], 1), (["r"], 0)]) == ["n", "r"]           # weight 0: after the others


def _row(cid, status=None, last_date=None, fetched=None, in_index=False, mic="XETR"):
    return {"company_id": cid, "status": status, "last_date": last_date, "last_fetched_at": fetched, "in_index": in_index,
            "stored_mic": mic, "mic": mic, "listed": False, "has_fin": False, "name": cid}


def test_plan_skips_current_symbols_and_never_starves_retries():
    now = at(2026, 12, 14, 22, 30)                                       # Monday night: Monday's closes are due
    rows = [_row(f"ok{i}", "ok", date(2026, 12, 11), at(2026, 12, 11, 22, 40) + timedelta(seconds=i)) for i in range(50)]
    rows += [_row("current", "ok", date(2026, 12, 14)), _row("idx", "ok", date(2026, 12, 10), in_index=True)]
    rows += [_row(f"new{i}") for i in range(5)] + [_row(f"err{i}", "error", fetched=at(2026, 12, 1)) for i in range(5)]
    plan = job.plan(rows, now, weights={"ok": 8, "new": 1, "retry": 1})
    ids = [r["company_id"] for r in plan]
    assert "current" not in ids and ids[0] == "idx" and len(ids) == 61
    assert sum(x.startswith("err") for x in ids[:21]) == 2                  # every tenth slot goes to a retry
    assert ids.index("ok0") < ids.index("ok49")                             # longest unrefreshed first
    assert len(job.plan(rows, now, limit=11)) == 11
    # Saturday: Friday's closes are in, nothing is due
    assert job.classify(_row("x", "ok", date(2026, 12, 11)), at(2026, 12, 12, 12)) is None
    assert job.classify(_row("x", "no_data"), now) == "retry" and job.classify(_row("x", "ok"), now) == "new"


class _Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        self.t += 1.0
        return self.t


def test_run_stops_at_the_time_budget(monkeypatch):
    stored = []
    monkeypatch.setattr(job, "_stored_state", lambda conn, ids, lap, since, mics=None: ({}, {}))
    monkeypatch.setattr(job, "load_symbol", lambda *a, **k: Result(OK, [], "EUR", provider="fake"))
    monkeypatch.setattr(job, "store", lambda cur, b, res, primary, has_bars: stored.append(b["company_id"]) or OK)
    monkeypatch.setattr(job, "load_states", lambda conn, gates: None)
    monkeypatch.setattr(job, "save_states", lambda conn, gates: None)

    class Conn:
        def commit(self):
            pass

        def cursor(self):
            import contextlib
            return contextlib.nullcontext(None)

    class P:
        name = "fake"

        class gate:  # noqa: N801
            @staticmethod
            def unavailable():
                return None

    todo = [{"company_id": f"c{i}", "symbol": f"S{i}", "mic": "XETR"} for i in range(100)]
    stats = job.run(Conn(), [P()], todo, date(2026, 1, 1), log=lambda s: None, deadline=30.5, clock=_Clock())
    assert stats["ok"] == len(stored) and 0 < len(stored) < 100 and stats["skipped"] == 100 - len(stored)


# ---------- providers ----------

def test_twelvedata_plan_limit_is_not_a_failure():
    import httpx
    from tests.api.test_prices_robust import quiet_gate

    def handler(request):
        return httpx.Response(200, json={"status": "error", "code": 403,
                                         "message": "This symbol is available starting with the Pro plan. Upgrade"})
    td = TwelveDataProvider(gate=quiet_gate("twelvedata"), client=httpx.Client(transport=httpx.MockTransport(handler)), key="k")
    from app.prices.providers import Request
    r = td.fetch(Request("0700.HK", date(2026, 1, 1), ticker="0700", mic="XHKG"))
    assert r.skipped == "cannot_serve" and not r.attempted and td.gate.consecutive_failures == 0


# ---------- FX and benchmarks ----------

def test_minor_units_and_new_currencies():
    assert normalise_currency("ILA") == ("ILS", 100.0) and normalise_currency("ZAc") == ("ZAR", 100.0)
    assert normalise_currency("ZAC") == ("ZAR", 100.0) and normalise_currency("GBp") == ("GBP", 100.0)
    for ccy in ("HKD", "SGD", "NZD", "ILS", "ISK", "JPY", "KRW", "INR", "CNY", "AUD", "CAD", "BRL", "MXN", "ZAR", "TRY", "IDR"):
        assert ccy in ECB_FX_COUNTRY
    assert "TWD" not in ECB_FX_COUNTRY and "TWD" not in USD_PEGS               # no reference rate: blank, never a guess
    assert USD_PEGS["SAR"] == 3.75


def test_pegged_currency_goes_through_the_usd_rate():
    with connect() as conn:
        usd = per_eur(conn, "USD", date(2026, 12, 1))
        sar = per_eur(conn, "SAR", date(2026, 12, 1))
        assert per_eur(conn, "TWD", date(2026, 12, 1)) is None
        conn.rollback()
    if not usd:
        pytest.skip("no ECB USD rate in this database")
    assert sar[0] == pytest.approx(usd[0] * 3.75) and sar[1] == usd[1]


def test_benchmark_indices_and_main_index_per_country():
    codes = [d.code for d in INDICES]
    assert len(codes) == len(set(codes))
    for code, region in (("N225", "JP"), ("KOSPI", "KR"), ("HSI", "HK"), ("SSEC", "CN"), ("NIFTY50", "IN"), ("TAIEX", "TW"),
                         ("ASX200", "AU"), ("STI", "SG"), ("TSX", "CA"), ("IBOV", "BR"), ("IPC", "MX"),
                         ("TA35", "IL"), ("JALSH", "ZA"), ("NZX50", "NZ"), ("JKSE", "ID"), ("XU100", "TR")):
        d = BY_CODE[code]
        assert d.region == region and d.yahoo and not d.page
        main = min((x for x in INDICES if x.region == region), key=lambda x: x.sort)
        assert main.code == code, region                                   # the first index of its country
    idx = {d.code: (d.region, d.sort) for d in INDICES}
    levels = set(idx)
    assert choose_benchmark([], "KY", idx, levels, listing_country="HK") == "HSI"
    assert choose_benchmark([], "CN", idx, levels, listing_country="US") == "SPX"
    assert choose_benchmark([], "JP", idx, levels) == "N225"
    assert choose_benchmark(["DAX"], "DE", idx, levels, listing_country="DE") == "DAX"
    assert choose_benchmark([], "KR", idx, levels - {"KOSPI", "KOSDAQ"}, listing_country="KR") is None
    assert choose_benchmark([], "SA", idx, levels, listing_country="SA") is None          # no daily TASI series: raw return


# ---------- the coverage gate over the planned symbols ----------

SLUGS = ["allianz-se", "deutsche-telekom-ag", "amazon-com-inc"]


@pytest.fixture
def three():
    with connect() as conn:
        rows = conn.execute("select id::text, slug from companies where slug = any(%s)", (SLUGS,)).fetchall()
        if len(rows) < 3:
            pytest.skip("fixture companies missing")
        ids = {r["slug"]: r["id"] for r in rows}

        def clean():
            for t in ("price_bars", "price_symbols"):
                conn.execute(f"delete from {t} where company_id = any(%s::uuid[])", (list(ids.values()),))
            conn.execute("delete from price_runs where providers = 'faker2'")
            conn.commit()
        clean()
        yield conn, ids
        conn.rollback()
        clean()


def test_coverage_counts_the_planned_symbols(three):
    conn, ids = three
    today = date.today()
    fresh_day = today - timedelta(days=1)
    old_day = today - timedelta(days=40)
    started = datetime.now(UTC) - timedelta(minutes=5)
    conn.execute("insert into price_runs (kind, started_at, providers, targets, ok) values ('prices', %s, 'faker2', 2, 1)", (started,))
    for slug, day, fetched in (("allianz-se", fresh_day, started + timedelta(minutes=1)),            # asked, current
                               ("deutsche-telekom-ag", old_day, started + timedelta(minutes=2)),   # asked, still stale
                               ("amazon-com-inc", old_day, started - timedelta(days=3))):          # not reached
        conn.execute("""insert into price_symbols (company_id, symbol, mic, provider, status, last_fetched_at)
                        values (%s, %s, 'XETR', 'faker2', 'ok', %s)""", (ids[slug], slug, fetched))
        conn.execute("""insert into price_bars (company_id, symbol, date, close, provider) values (%s, %s, %s, 10, 'faker2')""",
                     (ids[slug], slug, day))
    conn.commit()
    in_index = conn.execute("select company_id::text from index_members where company_id = any(%s::uuid[])",
                            (list(ids.values()),)).fetchall()
    cov = market_job.coverage(conn, today=today + timedelta(days=1))
    conn.commit()
    mine = {r["company_id"] for r in in_index}
    # amazon counts only as an index member; allianz and telekom count as asked by the run
    assert cov["all_targets"] >= 3 and cov["targets"] <= cov["all_targets"]
    if ids["amazon-com-inc"] not in mine:
        assert cov["targets"] < cov["all_targets"]

def test_one_fx_table_for_prices_hedging_and_labels():
    from app.dss.hedging import CURRENCIES
    from app.macro.sources import FX, FX_ONLY_NAMES, NAME
    assert ECB_FX_COUNTRY == {ccy: c for c, ccy in FX.items() if c != "US"} and ECB_FX_COUNTRY["HKD"] == "HK"
    assert all(c in NAME or c in FX_ONLY_NAMES for c in FX)                      # every rate has a country name for its label
    assert not set(FX_ONLY_NAMES) & set(NAME)                                    # no macro dashboard asked for them
    assert set(ECB_FX_COUNTRY) <= set(CURRENCIES)                                # the exposure reader knows every rated currency
