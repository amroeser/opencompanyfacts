"""Companies listed in Germany from ESMA FIRDS (app.listed_universe): parsing, matching, ending; and the jobs that read them."""
import uuid
from datetime import UTC, date, datetime

import pytest

from app import discover_reports as dr
from app import listed_universe as lu
from app import worker
from app.consensus.discover import due
from app.db import connect
from app.listing import derive

TODAY = date(2026, 12, 3)
ADESSO = "529900KOICE97ZSA1O52"


def rec(isin="DE000A0Z23Q5", lei=ADESSO, mic="XETA", cfi="ESVUFR", status="UNCH", **kw):
    return {"isin": isin, "lei": lei, "mic": mic, "gnr_cfi_code": cfi, "status": status, "gnr_full_name": "x AG",
            "mrkt_issr_trdng_rqst_flag": "Yes", "mrkt_trdng_start_date": "2007-01-02T00:00:00Z", "publication_date": "2026-11-28", **kw}


def test_share_classes_of_one_lei_are_one_issuer_with_the_ordinary_share_first():
    found, _, _ = lu.issuers([rec("DE0000000002", cfi="EPNXFR"), rec("DE0000000002", cfi="EPNXFR", mic="FRAA"), rec("DE0000000001")], TODAY)
    assert list(found) == [ADESSO] and [s["isin"] for s in found[ADESSO]] == ["DE0000000001", "DE0000000002"]
    assert found[ADESSO][1]["venues"] == ["FRAA", "XETA"]


def test_only_live_shares_on_regulated_markets_count():
    docs = [rec("DE0000000001", mic="XETB"), rec("DE0000000002", mic="XEMA"), rec("DE0000000003", mic="EQTB"), rec("NL0000000004"),
            rec("DE0000000005", cfi="CIOIBS"), rec("DE0000000006", status="TERM", mrkt_trdng_trmination_date="2026-11-25T22:59:59Z"),
            rec("DE0000000007", mrkt_trdng_trmination_date="2026-12-02T22:59:59Z"),
            rec("DE0000000008", lei=None), rec("DE0000000009", mrkt_trdng_trmination_date="2027-01-31T22:59:59Z")]
    found, ended, rejects = lu.issuers(docs, TODAY)
    assert [s["isin"] for s in found[ADESSO]] == ["DE0000000009"]
    assert ended == {"DE0000000006": date(2026, 11, 25), "DE0000000007": date(2026, 12, 2)}
    assert {r["isin"] for r in rejects} == {"DE0000000001", "DE0000000002", "DE0000000003", "DE0000000005", "DE0000000008"}


def test_the_newest_live_record_names_the_issuer():
    old, new = rec(lei="OLDOLDOLDOLDOLDOLD00", mic="STUA", publication_date="2024-01-01"), rec(mic="XETA")
    assert list(lu.issuers([new, old], TODAY)[0]) == [ADESSO]


def test_one_filter_per_condition_in_the_register_query():
    url = lu.firds_url("XETA", "ES", 500)
    assert url.count("fq=") == 3 and "mic%3AXETA" in url and "start=500" in url and "isin%3ADE" not in url


def test_flags_come_from_gleif_events_and_names():
    d = {"id": "L", "attributes": {"lei": "L", "registration": {"status": "LAPSED"}, "entity": {
        "legalName": {"name": "Muster AG i.L."}, "legalAddress": {"country": "DE"}, "category": "GENERAL", "status": "ACTIVE",
        "eventGroups": [{"events": [{"type": "INSOLVENCY", "status": "IN_PROGRESS"}, {"type": "CHANGE_LEGAL_NAME", "status": "COMPLETED"}]}]}}}
    g = lu.gleif_record(d)
    assert lu.all_flags(g, [], "") == ["insolvency", "lei_lapsed", "liquidation"]
    assert lu.all_flags({"name": "K+S AG", "flags": []}, [{"full_name": "Intl AG Inhaber-Aktien o.N."}]) == []


def test_a_failed_venue_is_reported_and_three_stop_the_run():
    def get(url):
        if "mic%3AFRAA" in url:
            raise RuntimeError("504")
        return {"response": {"numFound": 1, "docs": [rec()]}}
    docs, failed = lu.fetch(get)
    assert failed == ["FRAA"] and len(docs) == 2 * (len(lu.VENUES) - 1)

    def down(url):
        raise RuntimeError("504")
    with pytest.raises(RuntimeError):
        lu.fetch(down)


@pytest.fixture
def conn(monkeypatch):
    """Rolled back at the end. Jobs called here commit on their own (one left a test company in the database): not in a test."""
    with connect() as c:
        monkeypatch.setattr(c, "commit", lambda: None)
        yield c
        c.rollback()


def gl(lei, name, category="GENERAL"):
    return {lei: {"lei": lei, "name": name, "country": "DE", "category": category, "city": "Dortmund", "flags": []}}


def test_store_creates_matches_ends_and_relists(conn, monkeypatch):
    monkeypatch.setattr(lu, "MIN_SHARE", 0.0)
    lei, isin, quiet = "T1TESTTESTTESTTEST01", "DE00TESTLU01", {"log": lambda *_: None}
    found = lu.issuers([rec(isin, lei)], TODAY)[0]
    g = gl(lei, "Testlistung Dortmund SE")
    n0 = conn.execute("select count(*) as n from companies").fetchone()["n"]
    assert lu.store(conn, found, {}, g, True, **quiet)["created"] == 1
    row = conn.execute("select id, name, country_code, listing_status, listing_basis from companies where lei = %s", (lei,)).fetchone()
    assert (row["name"], row["country_code"], row["listing_status"]) == ("Testlistung Dortmund SE", "DE", "listed") and isin in row["listing_basis"]
    again = lu.store(conn, found, {}, g, True, **quiet)            # the same register again: nothing new
    assert again.get("lei") == 1 and "created" not in again
    assert conn.execute("select count(*) as n from companies").fetchone()["n"] == n0 + 1
    other = lu.issuers([rec("DE00TESTLU02", "T1TESTTESTTESTTEST02")], TODAY)[0]
    g2 = gl("T1TESTTESTTESTTEST02", "Zweite Testlistung AG")
    lu.store(conn, other, {}, g2, False, **quiet)                  # a venue failed: nothing is ended
    q = "select status, ended_on, match_method from company_listings where isin = %s"
    assert conn.execute(q, (isin,)).fetchone()["status"] == "active"
    both = {**other, **lu.issuers([rec("DE00TESTLU03", "T1TESTTESTTESTTEST03")], TODAY)[0]}
    lu.store(conn, both, {isin: date(2026, 11, 25)}, {**g2, **gl("T1TESTTESTTESTTEST03", "Dritte Testlistung AG")}, True, **quiet)
    assert conn.execute(q, (isin,)).fetchone() == {"status": "ended", "ended_on": date(2026, 11, 25), "match_method": "created"}
    assert conn.execute("select listing_status from companies where id = %s", (row["id"],)).fetchone()["listing_status"] == "delisted"
    lu.store(conn, {**both, **found}, {}, {**g, **g2, **gl("T1TESTTESTTESTTEST03", "Dritte Testlistung AG")}, True, **quiet)
    assert conn.execute(q, (isin,)).fetchone()["status"] == "active"


def test_matching_by_isin_name_and_index_name_makes_no_duplicates(conn):
    quiet = {"log": lambda *_: None}
    ins = "insert into companies (slug, name, country_code, lei) values (%s, %s, 'DE', %s) returning id"
    nolei = conn.execute(ins, ("t-lu-a", "Luxtest Anlagenbau AG", None)).fetchone()["id"]
    sub = conn.execute(ins, ("t-lu-b", "Luxtest Bank AG", "T1TESTTESTTESTTEST12")).fetchone()["id"]
    byisin = conn.execute(ins, ("t-lu-c", "Luxtest Reederei AG", "T1TESTTESTTESTTEST13")).fetchone()["id"]
    conn.execute("insert into filings (company_id, source_id, source_filing_id, filing_type_id, source_url, title, released_at) "
                 "select %s, (select id from sources limit 1), 'lu-test', (select id from filing_types limit 1), 'https://luxtest.example/r.pdf', 'x', now()", (byisin,))
    conn.execute("insert into company_identifiers (company_id, scheme, value) values (%s, 'isin', 'DE00TESTLU13')", (byisin,))
    conn.execute("insert into indices (code, name, region) values ('SDAX', 'SDAX', 'DE') on conflict do nothing")
    conn.execute("insert into index_members (index_code, company_id, name_as_listed, match_method, match_confidence, as_of) "
                 "values ('SDAX', %s, 'Luxtest Versicherung SE', 'name', 0.8, current_date)", (sub,))
    docs = [rec("DE00TESTLU11", "T1TESTTESTTESTTEST21"), rec("DE00TESTLU12", "T1TESTTESTTESTTEST22"), rec("DE00TESTLU13", "T1TESTTESTTESTTEST23"),
            rec("DE00TESTLU14", "T1TESTTESTTESTTEST24")]
    g = {**gl("T1TESTTESTTESTTEST21", "LUXTEST Anlagenbau Aktiengesellschaft"), **gl("T1TESTTESTTESTTEST22", "Luxtest Versicherung SE"),
         **gl("T1TESTTESTTESTTEST23", "Luxtest Reederei Holding SE"), **gl("T1TESTTESTTESTTEST24", "Luxtest Invest", "FUND")}
    n0 = conn.execute("select count(*) as n from companies").fetchone()["n"]
    st = lu.store(conn, lu.issuers(docs, TODAY)[0], {}, g, False, **quiet)
    assert conn.execute("select count(*) as n from companies").fetchone()["n"] == n0
    assert (st["name"], st["index name"], st["isin"], st["lei_conflict"], st["rejected"]) == (1, 1, 1, 2, 1)
    assert conn.execute("select lei from companies where id = %s", (nolei,)).fetchone()["lei"] == "T1TESTTESTTESTTEST21"
    assert conn.execute("select lei from companies where id = %s", (sub,)).fetchone()["lei"] == "T1TESTTESTTESTTEST12"  # left as it is
    assert conn.execute("select flags from company_listings where company_id = %s", (byisin,)).fetchone()["flags"] == ["lei_conflict"]


def test_a_short_answer_of_the_register_ends_nothing(conn):
    quiet = {"log": lambda *_: None}
    leis = [f"T1TESTTESTTESTTEST5{i}" for i in range(5)]
    g = {k: v for i, x in enumerate(leis) for k, v in gl(x, f"Luxtest Kurz{i} AG").items()}
    full = lu.issuers([rec(f"DE00TESTLU5{i}", x) for i, x in enumerate(leis)], TODAY)[0]
    lu.store(conn, full, {}, g, False, **quiet)
    assert "ended" not in lu.store(conn, {leis[0]: full[leis[0]]}, {}, g, True, **quiet)


def test_listing_status_uses_the_german_register():
    r = dict.fromkeys(["gleif_entity_status", "dereg_form", "last_periodic", "ref_date", "last_bar", "cik", "index_code", "ticker", "figi_result",
                       "sec_meta", "esef", "ua_ifrs"])
    assert derive({**r, "de_active": True, "de_isin": "DE000A0Z23Q5", "de_seen": TODAY}, None, TODAY)[0] == "listed"
    assert derive({**r, "de_ended": TODAY}, None, TODAY)[0] == "delisted"
    assert derive(r, None, TODAY)[0] == "unknown"


# ── the jobs that read the list ─────────────────────────────────

def test_discovery_takes_index_companies_first_and_a_bounded_number_of_others():
    jobs = [({"lei": f"L{i}", "name": f"N{i}", "index": "SDAX" if i in (3, 7) else None},) for i in range(10)]
    misses = {"L0": {"tried": "2026-12-02"}, "L1": {"tried": "2026-11-20"}}
    run, later = dr.plan(jobs, misses, 7)
    assert [j[0]["lei"] for j in run] == ["L3", "L7", "L2", "L4", "L5", "L6", "L8", "L9", "L1"] and later == 1


def test_a_standalone_statement_is_no_annual_report():
    assert dr.NOT_AR_RX.search("Nagarro SE standalone 2022_EN.pdf") and not dr.NOT_AR_RX.search("Annual_report_2025_en.pdf")


def test_discovery_reads_a_listed_company_that_left_its_index(conn):
    c = conn.execute("insert into companies (slug, name, country_code, lei) values ('t-lu-d', 'Luxtest Software SE', 'DE', 'T1TESTTESTTESTTEST31') "
                     "returning id").fetchone()["id"]
    assert not any(x["lei"] == "T1TESTTESTTESTTEST31" for x in dr.companies_to_check(conn, {}))
    conn.execute("insert into company_listings (isin, company_id, lei, cfi, status, match_method) "
                 "values ('DE00TESTLU31', %s, 'T1TESTTESTTESTTEST31', 'ESVUFR', 'active', 'created')", (c,))
    got = next(x for x in dr.companies_to_check(conn, {}) if x["lei"] == "T1TESTTESTTESTTEST31")
    assert got["isin"] == "DE00TESTLU31" and got["index"] is None and got["status"] == "listed"


def test_the_other_jobs_take_listed_companies_after_index_members(conn):
    from app import news
    from app.consensus.discover import load_companies
    from app.guidance.run import companies as guided
    from app.identifiers import queue
    from app.issuer_notices.__main__ import never_read
    from app.issuer_notices.ir import companies as notice_sites
    from app.prices.__main__ import candidates
    u = uuid.uuid4().hex[:8].upper()      # own names every time: the database may hold real companies or an earlier run
    isin, lei, ticker = f"DE00{u}", f"T1TEST{u}000041", f"LX{u[:4]}"
    before = never_read(conn, ["DAX"], True)
    c = str(conn.execute("insert into companies (slug, name, country_code, lei, homepage_url) values (%s, 'Luxtest Optik SE', 'DE', "
                         "%s, 'https://luxtest.example') returning id", (f"t-lu-{u.lower()}", lei)).fetchone()["id"])
    conn.execute("insert into company_listings (isin, company_id, lei, cfi, status, match_method) "
                 "values (%s, %s, %s, 'ESVUFR', 'active', 'created')", (isin, c, lei))
    conn.execute("insert into company_identifiers (company_id, scheme, value, mic, is_primary) values (%s, 'isin', %s, null, true), "
                 "(%s, 'ticker', %s, 'XETR', true)", (c, isin, c, ticker))
    assert never_read(conn, ["DAX"], True) == before + 1
    assert any(x["id"] == c for x in notice_sites(conn, ["DAX"], None, 30, True))
    assert not any(x["id"] == c for x in notice_sites(conn, ["DAX"], None, 30))
    row = next(x for x in load_companies(conn) if x["company_id"] == c)
    assert row["index"] is None and "https://luxtest.example" in row["starts"]
    assert any(str(x["id"]) == c for x in guided(conn, [], [], True))
    assert any(x["id"] == c for x in queue(conn, None))
    assert any(x["company_id"] == c for x in candidates(conn, 100_000, None))
    targets = news.select_targets(conn, None, 10_000)
    pos = [x["id"] for x in targets].index(c)
    assert not any(x["indexed"] for x in targets[pos:])


def test_consensus_checks_companies_in_no_index_last():
    cs = [{"name": "A", "lei": "1", "index": None, "starts": ["u"]}, {"name": "B", "lei": "2", "index": "SX5E", "starts": ["u"]},
          {"name": "C", "lei": "3", "index": "DAX", "starts": ["u"]}]
    assert [c["name"] for c in due(cs, {}, datetime(2026, 12, 3, tzinfo=UTC))] == ["C", "B", "A"]


def test_schedule_runs_the_universe_weekly_and_fills_new_companies_after_it(monkeypatch):
    nxt = {label: n for label, n, _ in worker.SCHEDULE}["listed universe"]
    sat = nxt(datetime(2026, 12, 3, 12, tzinfo=UTC))
    assert sat == datetime(2026, 12, 5, 23, 40, tzinfo=UTC) and nxt(sat).day == 12
    ran = []
    monkeypatch.setattr(worker, "run_job", lambda n: ran.append(n) or True)
    worker.listed_chain()
    assert ran[:3] == ["listed_universe", "wikidata", "identifiers"]
    ran.clear()
    monkeypatch.setattr(worker, "run_job", lambda n: ran.append(n) and False)
    worker.listed_chain()
    assert ran == ["listed_universe"]       # the register failed: nothing to fill
    assert worker.SCHEDULE[0][0] == "listed universe"
