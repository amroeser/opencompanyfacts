"""Market overview (app/market_overview.py, app/routers/market_overview.py): breadth per index, sector returns for the
heat map, and the reporting dates of index members in a week."""
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import market_overview as mo
from app.main import app

client = TestClient(app)


def weekdays(n: int, end: date) -> list[date]:
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return out[::-1]


# ---------------------------------------------------------------- pure rules

def test_series_never_mixes_adjusted_and_raw_closes():
    d = date(2026, 1, 5)
    assert mo.series([(d, 10.0, 9.0), (d + timedelta(days=1), 11.0, 10.0)])[1] == [9.0, 10.0]
    assert mo.series([(d, 10.0, 9.0), (d + timedelta(days=1), 11.0, None)])[1] == [10.0, 11.0]
    assert mo.series([]) == ([], [])


def test_index_days_need_half_of_the_members():
    a = [date(2026, 3, 2), date(2026, 3, 3), date(2026, 3, 4)]
    b = [date(2026, 3, 2), date(2026, 3, 4)]
    c = [date(2026, 3, 2)]
    assert mo.index_days([a, b, c, []], date(2026, 1, 1)) == [date(2026, 3, 2), date(2026, 3, 4)]   # 3 Mar: 1 of 3
    assert mo.index_days([a, b, c], date(2026, 3, 3)) == [date(2026, 3, 4)]
    assert mo.index_days([[], []], date(2026, 1, 1)) == []


def test_breadth_of_a_day_by_hand():
    ds = weekdays(300, date(2026, 12, 11))          # about 420 calendar days
    up = [100 + i for i in range(300)]
    down = [400 - i for i in range(300)]
    flat = [50.0] * 300
    short = (ds[-60:], [10.0 + i for i in range(60)])          # 60 bars: in the 50-day share only, no 52 weeks
    gone = (ds[:-1], up[:-1])                                  # no bar on the day
    r = mo.breadth_row([(ds, up), (ds, down), (ds, flat), short, gone], ds[-1])
    assert r == {"members": 5, "with_price": 4, "advancers": 2, "decliners": 1, "unchanged": 1, "above_50": 2, "with_50": 4,
                 "above_200": 1, "with_200": 3, "new_highs": 1, "new_lows": 1, "with_52w": 3}
    # a gap of more than a week gives no daily change
    assert mo.member_day([date(2026, 3, 2), date(2026, 3, 12)], [1.0, 2.0], date(2026, 3, 12))["change"] is None
    assert mo.member_day(ds, up, date(2026, 12, 12)) is None                # Saturday: no bar


def test_periods_and_returns():
    as_of = date(2026, 3, 31)
    assert mo.base_date("1d", as_of, date(2026, 3, 30)) == date(2026, 3, 30)
    assert mo.base_date("1w", as_of, None) == date(2026, 3, 24)
    assert mo.base_date("1m", as_of, None) == date(2026, 2, 28)
    assert mo.base_date("ytd", as_of, None) == date(2025, 12, 31)
    assert mo.base_date("1y", as_of, None) == date(2025, 3, 31)
    assert mo.base_date("1d", as_of, None) is None
    with pytest.raises(ValueError):
        mo.base_date("5y", as_of, None)
    ds = [date(2025, 12, 30), date(2026, 3, 27), date(2026, 3, 30), date(2026, 3, 31)]
    px = [100.0, 110.0, 120.0, 126.0]
    assert mo.period_return(ds, px, as_of, date(2026, 3, 30)) == pytest.approx(0.05)
    assert mo.period_return(ds, px, as_of, date(2025, 12, 31)) == pytest.approx(0.26)     # the last close on or before
    assert mo.period_return(ds, px, as_of, date(2025, 12, 1)) is None                     # no close within a week of the base
    assert mo.period_return(ds, px, date(2026, 4, 10), date(2026, 3, 31)) is None         # the end is stale
    assert mo.period_return(ds, px, as_of, None) is None


def test_equal_and_cap_weighted_by_hand():
    rows = [{"ret": 0.10, "cap_eur": 110.0, "sector": "TC"},   # 100 at the start
            {"ret": -0.5, "cap_eur": 50.0, "sector": "TC"},    # 100 at the start
            {"ret": None, "cap_eur": 10.0, "sector": "FI"},
            {"ret": 0.20, "cap_eur": None, "sector": None}]
    a = mo.aggregate(rows)
    assert a["ret_equal"] == pytest.approx((0.1 - 0.5 + 0.2) / 3)
    assert a["ret_cap"] == pytest.approx((10 - 50) / 200)
    assert (a["members"], a["with_return"], a["cap_members"], a["cap_eur"], a["advancers"], a["decliners"]) == (4, 3, 2, 160.0, 2, 1)
    s = mo.sector_rows(rows)
    assert set(s) == {"*", "TC", "FI", "unclassified"}
    assert s["TC"]["ret_cap"] == pytest.approx(-0.2) and s["FI"]["ret_equal"] is None and s["unclassified"]["ret_cap"] is None
    assert mo.to_eur(125.0, "xts", {"XTS": 1.25}) == pytest.approx(100.0) and mo.to_eur(1.0, "ABC", {}) is None


# ---------------------------------------------------------------- job + API against the database

@pytest.fixture
def market():
    """A private index of three companies with 300 weekday bars up to the last weekday before today: A rises 0.1 % a
    day, B falls 0.1 % a day, C is flat and gains 1 % on the last day. Caps: A 1000 EUR, B 1250 XTS (1000 EUR), C none."""
    from app.db import connect
    try:
        ctx = connect()
        conn = ctx.__enter__()
        conn.execute("select 1 from market_breadth limit 1")
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"no database with the market overview tables: {e}")
    tag = uuid.uuid4().hex[:8]
    code = f"ZMO{tag[:5].upper()}"
    ds = weekdays(300, date.today() - timedelta(days=1))
    conn.execute("insert into indices (code, name, region, sort_order) values (%s, %s, 'ZZ', 1)", (code, f"MO index {tag}"))
    paths = {"a": [100 * 1.001 ** i for i in range(300)], "b": [100 * 0.999 ** i for i in range(300)],
             "c": [50.0] * 299 + [50.5]}
    sector = {"a": "TC", "b": "TC", "c": None}
    cids = {}
    for k, px in paths.items():
        cid = conn.execute("insert into companies (slug, name, country_code, oics_code) values (%s, %s, 'DE', %s) returning id::text",
                           (f"mo-test-{k}-{tag}", f"MO {k.upper()} {tag}", sector[k])).fetchone()["id"]
        cids[k] = cid
        conn.execute("""insert into index_members (index_code, company_id, name_as_listed, match_method, as_of)
                        values (%s, %s, %s, 'created', current_date)""", (code, cid, k))
        conn.execute("insert into price_symbols (company_id, symbol, mic, provider, currency, status) values (%s, %s, 'XETR', 'test-mo', 'EUR', 'ok')",
                     (cid, f"MO{k}{tag}"))
        with conn.cursor() as cur:
            cur.executemany("""insert into price_bars (company_id, symbol, date, close, adj_close, currency, provider)
                               values (%s, %s, %s, %s, %s, 'EUR', 'test-mo')""", [(cid, f"MO{k}{tag}", d, p, p) for d, p in zip(ds, px)])
    for k, val, cur_ in (("a", 1000.0, "EUR"), ("b", 1250.0, "XTS")):
        conn.execute("""insert into market_metrics (company_id, code, value, currency, price_date) values (%s, 'market_cap', %s, %s, %s)""",
                     (cids[k], val, cur_, ds[-1]))
    conn.execute("""insert into fx_rates (source, base, currency, day, rate) values ('ecb', 'EUR', 'XTS', current_date, 1.25)
                    on conflict do nothing""")
    conn.commit()
    yield {"conn": conn, "code": code, "cids": cids, "dates": ds, "tag": tag}
    conn.rollback()
    conn.execute("delete from companies where id = any(%s::uuid[])", (list(cids.values()),))
    conn.execute("delete from indices where code = %s", (code,))
    conn.execute("delete from fx_rates where currency = 'XTS'")
    conn.commit()
    ctx.__exit__(None, None, None)


def test_job_computes_breadth_and_sectors(market):
    conn, code, ds = market["conn"], market["code"], market["dates"]
    out = mo.run(conn, only=[code], history_days=30)
    assert out[code]["as_of"] == ds[-1].isoformat()
    rows = conn.execute("select * from market_breadth where index_code = %s order by date", (code,)).fetchall()
    assert rows[-1]["date"] == ds[-1] and len(rows) == len([d for d in ds if d >= date.today() - timedelta(days=30)])
    last = rows[-1]
    assert (last["members"], last["with_price"], last["advancers"], last["decliners"], last["unchanged"]) == (3, 3, 2, 1, 0)
    assert (last["above_50"], last["with_50"], last["above_200"], last["with_200"]) == (2, 3, 2, 3)
    assert (last["new_highs"], last["new_lows"], last["with_52w"]) == (2, 1, 3)
    assert rows[-2]["unchanged"] == 1 and rows[-2]["advancers"] == 1
    # the next run recomputes only the last days and keeps the rest
    conn.execute("update market_breadth set computed_at = now() - interval '1 day' where index_code = %s", (code,))
    conn.commit()
    mo.run(conn, only=[code])
    old = conn.execute("""select count(*) filter (where computed_at < now() - interval '1 hour') as old, count(*) as n
                          from market_breadth where index_code = %s""", (code,)).fetchone()
    assert old["n"] == len(rows) and 0 < old["old"] < old["n"]
    sec = {r["sector_code"]: r for r in conn.execute(
        "select * from market_sector_returns where index_code = %s and period = '1d'", (code,)).fetchall()}
    assert set(sec) == {"*", "TC", "unclassified"}
    w_a, w_b = 1000 / 1.001, 1000 / 0.999
    assert sec["TC"]["ret_equal"] == pytest.approx(0.0, abs=1e-8)                    # prices are stored with 6 decimals
    assert sec["TC"]["ret_cap"] == pytest.approx((w_a * 0.001 - w_b * 0.001) / (w_a + w_b), abs=1e-8)
    assert sec["TC"]["cap_eur"] == pytest.approx(2000.0) and sec["TC"]["cap_members"] == 2
    assert sec["unclassified"]["ret_equal"] == pytest.approx(0.01) and sec["unclassified"]["ret_cap"] is None
    assert sec["*"]["ret_equal"] == pytest.approx(0.01 / 3) and sec["*"]["with_return"] == 3
    ytd = conn.execute("select ret from market_member_returns where index_code = %s and period = 'ytd' and company_id = %s",
                       (code, market["cids"]["a"])).fetchone()["ret"]
    assert ytd > 0


def test_api(market):
    conn, code, ds, tag = market["conn"], market["code"], market["dates"], market["tag"]
    mo.run(conn, only=[code], history_days=30)
    allb = client.get("/v1/market/breadth").json()
    row = next(x for x in allb["indices"] if x["index"] == code)
    assert row["advancers"] == 2 and row["advancers_share"] == pytest.approx(2 / 3) and row["above_200_share"] == pytest.approx(2 / 3)
    b = client.get(f"/v1/market/breadth?index={code.lower()}&history=1").json()
    assert b["latest"]["date"] == ds[-1].isoformat() and b["history"][-1] == b["latest"] and len(b["history"]) > 10
    assert client.get(f"/v1/market/breadth?index={code}").json()["history"] is None
    assert client.get("/v1/market/breadth?index=NOPE").status_code == 404
    s = client.get(f"/v1/market/sectors?index={code}&period=1d").json()
    assert s["as_of"] == ds[-1].isoformat() and s["base_date"] == ds[-2].isoformat()
    assert [x["code"] for x in s["sectors"]] == ["TC", "unclassified"]          # largest cap first, unclassified last
    tc = s["sectors"][0]
    assert tc["name"] == "Technology" and [c["slug"] for c in tc["companies"]][0].startswith("mo-test-")
    assert {round(c["return"], 6) for c in tc["companies"]} == {0.001, -0.001}
    assert s["total"]["return_equal"] == pytest.approx(0.01 / 3) and s["sectors"][1]["name"] == "Unclassified"
    de = client.get(f"/v1/market/sectors?index={code}&period=ytd&lang=de").json()
    assert de["period_label"] == "Seit Jahresbeginn" and de["sectors"][1]["name"] == "Ohne Zuordnung"
    assert client.get(f"/v1/market/sectors?index={code}&period=5y").status_code == 422
    assert client.get("/v1/market/sectors?index=NOPE").status_code == 404
    # reporting dates of the week: A has filed its results, B is expected, A's own estimate is past
    a, b_ = market["cids"]["a"], market["cids"]["b"]
    conn.execute("""insert into filings (company_id, source_id, source_filing_id, source_url, filing_type_id, title, released_at)
                    values (%s, (select id from sources where key = 'sec_edgar'), %s, 'https://example.invalid/f',
                            (select id from filing_types where code = 'ER'), 'Q3 results', %s)""",
                 (a, f"mo-{tag}", datetime(ds[-1].year, ds[-1].month, ds[-1].day, 12, 0, tzinfo=UTC)))
    for cid in (a, b_):
        conn.execute("""insert into reporting_calendar (company_id, report_kind, period_end, expected_date, method)
                        values (%s, 'quarterly', %s, %s, 'cadence-median')""", (cid, ds[-1] - timedelta(days=40), ds[-1] + timedelta(days=1)))
    conn.commit()
    try:
        r = client.get(f"/v1/market/reports?index={code}&from={(ds[-1] - timedelta(days=2)).isoformat()}&to={(ds[-1] + timedelta(days=3)).isoformat()}").json()
        got = [(x["slug"].split("-")[2], x["status"], x["report_kind"]) for x in r["items"]]
        assert got == [("a", "reported", "ER"), ("b", "expected", "quarterly")]
        assert r["items"][0]["label"] == "Earnings release" and r["items"][0]["indices"] == [code]
        assert client.get(f"/v1/market/reports?index={code}&from=2026-01-10&to=2026-01-01").status_code == 422
        wk = client.get("/v1/market/reports").json()
        start = date.fromisoformat(wk["from"])
        assert start.weekday() == 0 and date.fromisoformat(wk["to"]) == start + timedelta(days=6)
    finally:
        conn.execute("delete from filings where company_id = %s", (a,))
        conn.execute("delete from reporting_calendar where company_id = any(%s::uuid[])", ([a, b_],))
        conn.commit()
