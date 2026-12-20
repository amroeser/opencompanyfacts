"""SEC filings from permitted addresses, one pace for all SEC requests, and the daily check for closed sources."""
import json
import re
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import blocked_sources as B
from app import edgar_live as L
from app import ingest_edgar as I
from app import robots, robots_gate, sec_throttle
from app.db import connect

APP = Path(__file__).resolve().parents[2] / "app"
CIK = "0000937966"   # ASML
FEED = """<?xml version="1.0" encoding="windows-1252"?><rss version="2.0"><channel>%s</channel></rss>"""
ITEM = """<item><title>x</title><edgar:xbrlFiling xmlns:edgar="https://www.sec.gov/Archives/edgar">
<edgar:companyName>%s</edgar:companyName><edgar:formType>%s</edgar:formType><edgar:cikNumber>%s</edgar:cikNumber>
<edgar:accessionNumber>%s</edgar:accessionNumber><edgar:acceptanceDatetime>%s</edgar:acceptanceDatetime>%s</edgar:xbrlFiling></item>"""
A1, A2, A3 = "0009999999-26-000001", "0009999999-26-000003", "0009999999-26-000004"
XML = FEED % (ITEM % ("ASML HOLDING NV", "10-Q", CIK, A1, "20261106160852", "") + ITEM % ("UNTRACKED", "8-K", "0009999999", A2, "20261106150000", ""))
FRI = datetime(2026, 11, 6, 21, 33, tzinfo=UTC)     # 16:33 Eastern


def test_feed_is_read_with_co_registrants_and_eastern_time():
    es = L.parse_feed(FEED % (ITEM % ("A", "8-K", "0000000001", A1, "20260706160852", "<edgar:otherCikNumbers>0000000002, 3</edgar:otherCikNumbers>")))
    assert [e.cik for e in es] == ["0000000001", "0000000002", "0000000003"] and es[0].updated == "2026-07-06T16:08:52-04:00"


def test_master_index_lines():
    es = L.parse_master("Description: x\n\nCIK|Company Name|Form Type|Date Filed|File Name\n-----\n"
                        f"937966|ASML|6-K|20261202|edgar/data/937966/{A1}.txt\nbroken|line\n")
    assert [(e.cik, e.form, e.accession, e.via) for e in es] == [(CIK, "6-K", A1, "index")]


def test_hours_and_days():
    assert L.feed_open(FRI) and not L.feed_open(FRI + timedelta(days=1)) and not L.feed_open(datetime(2026, 11, 6, 8, 0, tzinfo=UTC))
    fri = date(2026, 11, 6)
    assert L.index_days(fri, datetime(2026, 11, 8, 12, tzinfo=UTC)) == []                          # weekend: nothing to ask for
    assert L.index_days(fri, datetime(2026, 11, 10, 2, tzinfo=UTC)) == []                          # Monday 21:00 Eastern
    assert L.index_days(fri, datetime(2026, 11, 10, 3, 30, tzinfo=UTC)) == [date(2026, 11, 9)]     # 22:30: today's list


def test_no_address_is_closed_by_the_robots_txt_of_the_sec():
    text = "User-agent: *\nAllow: /Archives/edgar/data\nDisallow: /Archives/bin\nDisallow: /cgi-bin\n"
    for u in (L.FEED, L.INDEX.format(year=2026, q=4) + "index.json"):
        assert robots.can_fetch(text, "x", u)
    assert "cgi-bin" not in L.FEED + L.INDEX and not re.search(r"get\([^)]*cgi-bin", (APP / "edgar_live.py").read_text("utf-8"))
    assert not any("sec.gov" in e["host"] for e in robots_gate.exceptions())                       # no exception was added


def answer(status=200, content=b"", headers=None, js=None):
    return httpx.Response(status, content=json.dumps(js).encode() if js is not None else content, headers=headers or {},
                          request=httpx.Request("GET", "https://x"))


def test_unchanged_feed_costs_one_empty_answer(monkeypatch):
    seen = []
    monkeypatch.setattr(I, "sec_get", lambda u, headers=None: seen.append(headers) or answer(304))
    st = {"feed_last_modified": "Thu, 03 Dec 2026 20:32:03 GMT", "feed_errors": 3}
    assert L.read_feed(st) == [] and seen == [{"If-Modified-Since": "Thu, 03 Dec 2026 20:32:03 GMT"}] and st["feed_errors"] == 0


def test_feed_errors_are_counted_not_raised(monkeypatch):
    st = {}
    monkeypatch.setattr(I, "sec_get", lambda u, headers=None: answer(403))
    assert L.read_feed(st) == [] and st["feed_errors"] == 1 and "feed_last_modified" not in st

    def boom(u, headers=None):
        raise RuntimeError("giving up")
    monkeypatch.setattr(I, "sec_get", boom)
    assert L.read_feed(st) == [] and st["feed_errors"] == 2
    monkeypatch.setattr(I, "sec_get", lambda u, headers=None: answer(200, b"<rss>", {"last-modified": "x"}))
    assert L.read_feed(st) == [] and st["feed_errors"] == 1 and "feed_last_modified" not in st


def test_a_gap_in_the_feed_is_noted(monkeypatch):
    monkeypatch.setattr(I, "sec_get", lambda u, headers=None: answer(200, XML.encode()))
    st = {"newest_updated": "2026-11-06T15:30:00-05:00"}
    L.read_feed(st)
    assert "feed_gap_at" not in st and st["newest_updated"] == "2026-11-06T16:08:52-05:00"
    st = {"newest_updated": "2026-11-06T14:00:00-05:00"}
    L.read_feed(st)
    assert st["feed_gap_at"]


def index(monkeypatch, names, files=None):
    urls = []

    def get(u, headers=None):
        urls.append(u)
        if u.endswith("index.json"):
            return answer(js={"directory": {"item": [{"name": n} for n in names]}}) if names is not None else answer(403)
        return answer(200, (files or {}).get(u.rsplit("/", 1)[1], "").encode())
    monkeypatch.setattr(I, "sec_get", get)
    return urls


def test_index_asks_only_for_listed_files_and_skips_holidays(monkeypatch):
    now = datetime(2026, 11, 30, 12, tzinfo=UTC)        # Monday after Thanksgiving (26 November)
    urls = index(monkeypatch, ["master.20261125.idx", "master.20261127.idx"], {"master.20261127.idx": f"937966|A|6-K|20261127|edgar/data/1/{A1}.txt"})
    st = {"index_day": "2026-11-25"}
    assert [e.accession for e in L.read_index(st, now)] == [A1]
    assert [u.rsplit("/", 1)[1] for u in urls] == ["index.json", "master.20261127.idx"] and st["index_day"] == "2026-11-27"
    assert L.read_index(st, now) == [] and len(urls) == 2                                           # nothing left: no request


def test_index_not_there_yet_is_quiet(monkeypatch):
    now = datetime(2026, 12, 3, 6, tzinfo=UTC)
    urls = index(monkeypatch, [])
    st = {"index_day": "2026-12-01"}
    assert L.read_index(st, now) == [] and st["index_day"] == "2026-12-01" and len(urls) == 1
    assert L.read_index(st, now + timedelta(minutes=10)) == [] and len(urls) == 1                   # asked again after 30 minutes
    assert L.read_index(st, now + timedelta(minutes=31)) == [] and len(urls) == 2
    index(monkeypatch, None)                                                                        # new quarter: folder missing
    assert L.read_index({"index_day": "2026-12-31"}, datetime(2027, 1, 5, tzinfo=UTC)) == []
    st = {"index_day": "2026-11-25"}                                                                # a day that never comes
    index(monkeypatch, [])
    L.read_index(st, datetime(2026, 12, 2, 12, tzinfo=UTC))
    assert st["index_day"] == "2026-11-27"


def sub(accs, forms, days):
    n = len(accs)
    keys = {"accessionNumber": accs, "form": forms, "filingDate": days, "reportDate": [""] * n, "items": [""] * n,
            "acceptanceDateTime": [f"{d}T16:08:52.000Z" for d in days], "primaryDocument": ["a.htm"] * n}
    return {"name": "ASML HOLDING NV", "filings": {"recent": keys, "files": [{"name": "old.json", "filingTo": "2025-01-01"}]}}


@pytest.fixture
def rounds(monkeypatch):
    """poll() against answers given by the test, on the database; everything it wrote is removed afterwards."""
    box = {"feed": answer(304), "sub": {}, "urls": []}

    def get(u, headers=None):
        box["urls"].append(u)
        if u == L.FEED:
            return box["feed"]
        if "/submissions/CIK" in u:
            cik = u.split("CIK")[1][:10]
            return answer(js=box["sub"][cik]) if cik in box["sub"] else answer(404)
        if u.endswith("index.json"):
            return answer(js={"directory": {"item": []}})
        raise AssertionError(u)
    monkeypatch.setattr(I, "sec_get", get)
    monkeypatch.setattr(L, "foreign_turn", lambda conn, after, n=20: [])
    with connect() as c:
        src = I.source_id(c)
        cur = c.execute("select cursor, last_success_at from ingest_cursors where source_id = %s", (src,)).fetchone()
        comp = c.execute("select c.* from companies c join sec_company_meta m on m.company_id = c.id where m.cik = %s", (CIK,)).fetchone()
        meta = c.execute("select * from sec_company_meta where cik = %s", (CIK,)).fetchone()
        c.execute("update sec_company_meta set submissions_fetched_at = now() where cik = %s", (CIK,))
        c.execute("update ingest_cursors set cursor = cursor - 'live' where source_id = %s", (src,))
        c.commit()
    yield box
    with connect() as c:
        c.execute("delete from filings where source_filing_id in (%s, %s, %s) and source_id = %s", (A1, A2, A3, src))
        c.execute("delete from ingest_cursors where source_id = %s", (src,))
        if cur:
            c.execute("insert into ingest_cursors (source_id, cursor, last_success_at) values (%s, %s::jsonb, %s)", (src, json.dumps(cur["cursor"]), cur["last_success_at"]))
        for t, row, key in (("companies", comp, "id"), ("sec_company_meta", meta, "company_id")):
            cols = ("name", "legal_name", "country_code", "fiscal_year_end_mmdd", "description", "industry_code", "industry_scheme") if t == "companies" \
                else ("sic", "sic_description", "state_of_incorporation", "fiscal_year_end", "submissions_fetched_at")
            c.execute(f"update {t} set {', '.join(k + ' = %s' for k in cols)} where {key} = %s", [row[k] for k in cols] + [row[key]])
        c.commit()


def state():
    with connect() as c:
        return L.load_state(c, I.source_id(c))


def test_round_stores_once_and_stays_quiet(rounds):
    rounds["feed"] = answer(200, XML.encode(), {"last-modified": "Fri, 06 Nov 2026 21:30:33 GMT"})
    rounds["sub"] = {CIK: sub([A1], ["10-Q"], ["2026-11-06"])}
    s = L.poll(now=FRI)
    assert (s["new_accessions"], s["stored"], s["pending"]) == (1, 1, 0)
    assert not any("old.json" in u for u in rounds["urls"])                  # the older files are not read again
    st = state()
    assert st["delays"][0][:2] == [A1, "feed"] and st["last_new"]["stored"] == 1
    assert 324 <= st["delays"][0][2] < 327                                    # 16:08:52 UTC (the Z is true) to 21:33 UTC
    rounds["urls"].clear()
    s = L.poll(now=FRI)                                                       # the same feed again: no submissions request
    assert (s["new_accessions"], s["stored"]) == (0, 0) and [u for u in rounds["urls"] if "submissions" in u] == []


def test_round_tries_again_until_the_company_list_has_it(rounds):
    rounds["feed"] = answer(200, XML.encode(), {"last-modified": "x"})
    rounds["sub"] = {CIK: sub([], [], [])}
    assert L.poll(now=FRI)["pending"] == 1
    rounds["feed"] = answer(304)
    rounds["sub"] = {CIK: sub([A1], ["10-Q"], ["2026-11-06"])}
    s = L.poll(now=FRI)
    assert (s["stored"], s["pending"]) == (1, 0)


def test_round_gives_up_after_some_tries(rounds):
    rounds["feed"] = answer(200, XML.encode(), {"last-modified": "x"})
    rounds["sub"] = {CIK: sub([], [], [])}
    for _ in range(L.MAX_TRIES):
        s = L.poll(now=FRI)
    assert s["pending"] == 0 and state()["given_up"] == [A1]
    rounds["urls"].clear()
    L.poll(now=FRI)
    assert not [u for u in rounds["urls"] if "submissions" in u]


def test_weekend_round_sends_nothing(rounds):
    with connect() as c:
        L.save_cursor(c, I.source_id(c), {"index_day": "2026-11-06"})
        c.commit()
    L.poll(now=datetime(2026, 11, 8, 12, tzinfo=UTC))
    assert rounds["urls"] == []


def test_foreign_issuers_in_turn(rounds, monkeypatch):
    monkeypatch.setattr(L, "foreign_turn", lambda conn, after, n=20: [CIK])
    rounds["sub"] = {CIK: sub([A3], ["6-K"], ["2026-11-05"])}
    s = L.poll(now=FRI)
    assert L.measure(rounds["sub"][CIK], {A3}, "x", FRI + timedelta(days=9)) == []       # catching up is not a delay
    assert (s["rotated"], s["stored"]) == (1, 1) and state()["turn_after"] == CIK and state()["delays"][0][1] == "submissions"
    assert L.poll(now=FRI)["stored"] == 0


def test_failed_feed_is_reported_after_two_hours(monkeypatch, capsys):
    base = {"new_accessions": 0, "stored": 0}
    monkeypatch.setattr(I, "user_agent", lambda: "x")
    monkeypatch.setattr(L, "poll", lambda dry: {**base, "feed_errors": L.FEED_ERRORS_ALERT})
    assert L.main([]) == 1
    monkeypatch.setattr(L, "poll", lambda dry: {**base, "feed_errors": 0})
    capsys.readouterr()
    assert L.main([]) == 0 and capsys.readouterr().out == ""                  # nothing new: nothing printed


def test_turn_starts_again_at_the_top():
    class C:
        def execute(self, *a):
            return self

        def fetchall(self):
            return [{"cik": c} for c in "abcd"]
    assert L.foreign_turn(C(), "c", 3) == ["d", "a", "b"]


def test_delay_summary():
    d = L.delays({"delays": [["a", "feed", 5], ["b", "feed", 9], ["c", "feed", 30], ["d", "index", 600]]})
    assert d == {"feed": {"n": 3, "median_min": 9, "p90_min": 30}, "index": {"n": 1, "median_min": 600, "p90_min": 600}}


def test_sec_requests_share_one_pace(tmp_path, monkeypatch):
    monkeypatch.setattr(sec_throttle, "FILE", tmp_path / "sec" / ".pace")
    sec_throttle.wait()
    t0 = time.monotonic()
    for _ in range(3):
        sec_throttle.wait()
    assert time.monotonic() - t0 >= 0.6
    if sys.platform != "win32":
        assert float(sec_throttle.FILE.read_text()) <= time.time()


def test_the_worker_asks_after_the_sec_built_its_feed():
    from app.worker import JOBS, SCHEDULE
    nxt = {label: f for label, f, _ in SCHEDULE}
    assert nxt["edgar live"](datetime(2026, 11, 8, 10, 7, 30, tzinfo=UTC)) == datetime(2026, 11, 8, 10, 13, tzinfo=UTC)
    assert nxt["edgar live"](datetime(2026, 11, 8, 10, 13, tzinfo=UTC)) == datetime(2026, 11, 8, 10, 23, tzinfo=UTC)
    assert nxt["edgar live"](datetime(2026, 11, 8, 10, 2, tzinfo=UTC)) == datetime(2026, 11, 8, 10, 3, tzinfo=UTC)
    assert "blocked sources" in nxt and "blocked_sources" in JOBS


# ───────────────────────── closed sources ─────────────────────────

def test_every_host_in_the_code_is_listed():
    """A new source must be added to app/source_targets.json, so that the daily check knows it."""
    listed = json.loads((APP / "source_targets.json").read_text("utf-8"))
    known = {httpx.URL(t["url"]).host for t in B.targets()} | set(listed["not_read"])
    for f in APP.rglob("*.py"):
        for m in re.finditer(r"https?://((?:[a-z0-9-]+\.)+[a-z0-9-]+)", f.read_text("utf-8")):
            assert m[1] in known, f"{m[1]} in {f.name}: add it to app/source_targets.json"


@pytest.fixture
def clean():
    yield
    with connect() as c:
        c.execute("delete from source_checks where host like '%%.blocked.example'")
        c.execute("delete from robots_blocks where host like '%%.blocked.example'")
        c.commit()


def test_daily_check_reports_a_closed_source_once(monkeypatch, clean, capsys):
    rows = [{"url": "https://a.blocked.example/x", "job": "j", "gives": "A"}, {"url": "https://b.blocked.example/x", "job": "j", "gives": "B", "replaced": True},
            {"url": "https://c.blocked.example/x", "job": "j", "gives": "C"}, {"url": "https://d.blocked.example/x", "job": "j", "gives": "D"}]
    texts = {"a": "User-agent: *\nDisallow: /x", "b": "User-agent: *\nDisallow: /x", "c": robots.DISALLOW_ALL, "d": ""}
    monkeypatch.setattr(B, "targets", lambda: rows)
    monkeypatch.setattr(robots_gate, "robots_text", lambda url, ua: texts[url[8]])
    with connect() as c:
        kept = c.execute("select * from source_checks").fetchall()
    assert B.main([]) == 1 and B.main([]) == 0                # an error on the first day only
    out = capsys.readouterr().out
    assert "disallowed: a.blocked.example/x" in out and "replaced: b.blocked" in out and "unreachable: c.blocked" in out and "d.blocked" not in out
    with connect() as c:
        st = B.status(c)
        for r in kept:
            c.execute("insert into source_checks (host, path, job, gives, alternative, replaced, state, state_since, checked_at) values "
                      "(%(host)s,%(path)s,%(job)s,%(gives)s,%(alternative)s,%(replaced)s,%(state)s,%(state_since)s,%(checked_at)s) on conflict do nothing", r)
        c.commit()
    assert [(r["host"][0], r["replaced"]) for r in st["blocked"]] == [("a", False), ("b", True)] and not st["stale"]
    texts["a"] = ""
    assert B.main([]) == 0


def test_stopped_request_is_noted_without_its_query(monkeypatch, clean):
    monkeypatch.setenv("ROBOTS_NOTES_IN_TESTS", "1")
    monkeypatch.setattr(B, "_noted", set())
    monkeypatch.setattr(robots_gate, "robots_text", lambda url, ua: "User-agent: *\nDisallow: /")
    for _ in range(2):
        with pytest.raises(robots_gate.RobotsDisallowed):
            httpx.get("https://n.blocked.example/a/b/c.pdf?token=secret")
    with connect() as c:
        r = c.execute("select * from robots_blocks where host = 'n.blocked.example'").fetchall()
    assert len(r) == 1 and r[0]["path"] == "/a/b" and r[0]["runs"] == 1 and r[0]["job"]
    with monkeypatch.context() as m:            # no database: the caller still sees the robots answer
        m.setattr("app.db.DSN", "postgresql://nobody@127.0.0.1:1/x")
        with pytest.raises(robots_gate.RobotsDisallowed):
            httpx.get("https://n.blocked.example/other/x")


def test_status_page_answer():
    from app.main import app
    r = TestClient(app).get("/v1/data-status/sources")
    assert r.status_code == 200
    j = r.json()
    assert {"checked_at", "stale", "counts", "blocked", "unreachable", "stopped_requests", "edgar"} <= set(j)
    assert {"polled_at", "feed_built_at", "delays", "index_day"} <= set(j["edgar"])
