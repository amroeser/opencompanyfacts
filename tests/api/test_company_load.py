"""Loading one company on request or at night (app.company_load) and the daily completeness check (app.completeness)."""
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import company_load as cl
from app import completeness as cp
from app import discover_reports as dr
from app import queue, worker
from app.db import connect
from app.main import app

client = TestClient(app)
LEI = "T1ONDEMANDTEST000001"
BOT = {"user-agent": "Mozilla/5.0 (compatible; Googlebot/2.1)"}


@pytest.fixture
def company():
    with connect() as c:
        cid = str(c.execute("insert into companies (slug, name, country_code, lei) values ('t-ondemand', 'Ladetest Maschinen AG', 'DE', %s) returning id", (LEI,)).fetchone()["id"])
        c.execute("insert into company_listings (isin, company_id, lei, cfi, status, match_method) values ('DE00TESTOD01', %s, %s, 'ESVUFR', 'active', 'created')", (cid, LEI))
        c.commit()
        yield cid
        c.rollback()
        c.execute("delete from jobs where payload->>'company_id' = %s", (cid,))
        c.execute("delete from report_pdf_jobs where company_id = %s", (cid,))
        c.execute("delete from companies where id = %s", (cid,))
        c.commit()


def test_a_click_queues_one_load_and_a_second_click_joins_it(company):
    a = client.post("/v1/companies/t-ondemand/load")
    b = client.post(f"/v1/companies/{company}/load")
    assert a.status_code == b.status_code == 202 and a.json()["id"] == b.json()["id"] and a.json()["status"] == "queued"
    with connect() as c:
        j = c.execute("select kind, priority from jobs where payload->>'company_id' = %s", (company,)).fetchall()
    assert j == [{"kind": "load_company", "priority": 2000}]


def test_page_views_and_crawlers_start_nothing(company):
    for p in ("/v1/companies/t-ondemand", "/v1/companies/t-ondemand/load", "/v1/companies/t-ondemand/data-status"):
        assert client.get(p).status_code == 200
    assert client.post("/v1/companies/t-ondemand/load", headers=BOT).status_code == 403
    r = client.post("/v1/companies/t-ondemand/report-pdf", json={}, headers=BOT)
    assert r.json().get("status") != "loading"
    with connect() as c:
        assert not c.execute("select 1 from company_loads where company_id = %s", (company,)).fetchone()


def test_a_company_not_listed_in_germany_is_not_loaded():
    with connect() as c:
        slug = c.execute("""select slug from companies x where merged_into_id is null and not exists (select 1 from de_listed l where l.company_id = x.id)
                            and not exists (select 1 from index_members m where m.company_id = x.id and m.index_code = any(%s)) limit 1""", (list(dr.DE_INDICES),)).fetchone()["slug"]
    assert client.post(f"/v1/companies/{slug}/load").status_code == 409


def test_daily_limit_and_cooldown(company, monkeypatch):
    monkeypatch.setattr(cl, "MAX_USER_PER_DAY", 0)
    assert client.post("/v1/companies/t-ondemand/load").status_code == 429
    monkeypatch.setattr(cl, "MAX_USER_PER_DAY", 30)
    with connect() as c:
        c.execute("insert into company_loads (company_id, origin, status, finished_at) values (%s, 'click', 'done', now() - interval '1 hour')", (company,))
        c.commit()
    assert client.post("/v1/companies/t-ondemand/load").status_code == 409
    r = client.post("/v1/companies/t-ondemand/report-pdf", json={})  # just loaded: the report is made with what is there
    assert r.status_code == 202 and r.json()["status"] == "queued" and r.json()["id"]


def test_a_report_request_loads_first_and_makes_the_report_afterwards(company):
    r = client.post("/v1/companies/t-ondemand/report-pdf", json={"events_overlay": True, "language": "en"}).json()
    assert r["status"] == "loading" and r["id"] is None
    calls = []

    def call(module, args, limit):
        calls.append((module, args))
        return module != "app.prices", "x" if module != "app.prices" else "no data"
    with connect() as c:
        row = cl.perform(c, r["load_id"], call, log=lambda *a, **k: None)
        job = c.execute("select options from report_pdf_jobs where id = %s", (row["report_job_id"],)).fetchone()
    assert row["status"] == "done" and job["options"]["events_overlay"] is True
    assert job["options"]["language"] == "en" and job["options"]["presentation"] is True
    by = {s["key"]: s["status"] for s in row["steps"]}
    assert len(by) == len(cl.STEPS) and by["prices"] == "failed" and by["read"] == "done"     # a failing step stops nothing
    assert ("app.discover_reports", ["--lei", LEI, "--threads", "1", "--max-minutes", "20"]) in calls
    assert ("app.pipeline_de", ["--company", "t-ondemand"]) in calls
    assert all("t-ondemand" in a or LEI in a for _, a in calls)                                # no step runs for all companies
    p = client.get(f"/v1/company-loads/{r['load_id']}").json()
    assert p["done_steps"] == p["total_steps"] and p["report_job_id"] and any(m["key"] == "reports" and "not searched" in m["why"] for m in p["missing"])


def test_a_report_asked_for_during_a_load_is_kept(company):
    with connect() as c:
        load = cl.enqueue(c, company, "nightly")
        seen = []

        def call(module, args, limit):
            if not seen:
                seen.append(client.post("/v1/companies/t-ondemand/report-pdf", json={}).json())
            return True, ""
        row = cl.perform(c, str(load["id"]), call, log=lambda *a, **k: None)
    assert seen[0]["load_id"] == str(load["id"]) and row["report_job_id"]


def test_steps_with_nothing_to_do_are_skipped():
    prices = next(s for s in cl.STEPS if s[0] == "prices")
    assert not cl.needed(prices, {"reports"}) and cl.needed(prices, {"prices"})
    assert cl.needed(next(s for s in cl.STEPS if s[0] == "scores"), set())


def test_only_one_load_runs_at_a_time_and_waiting_costs_no_attempt(company):
    with connect() as c, connect() as other:
        load = cl.enqueue(c, company, "click")
        other.execute("select pg_advisory_lock(hashtext(%s))", (cl.LOCK,))
        with pytest.raises(queue.Busy):
            cl.handle(c, {"load_id": str(load["id"])})
        job = queue.claim(c, "load_company")
        queue.busy(c, job, 60)
        c.commit()
        j = c.execute("select status, attempts, run_after > now() as later from jobs where id = %s", (job["id"],)).fetchone()
        assert j == {"status": "queued", "attempts": 0, "later": True}


def test_user_loads_run_before_nightly_ones():
    assert cl.PRIORITY["report"] > 1000 > cl.PRIORITY["nightly"] > 100


# ── completeness ────────────────────────────────────────────────

ROW = dict(id="x", slug="x", name="X", lei=LEI, wikidata_id=None, homepage_url=None, oics_code=None, industry_label=None, mmdd=None, idx=None, listed=True, flags=None,
           years=None, texts=0, text_error=None, last_fy=None, last_price=None, price_status=None, price_symbol=None, ticker=False, ticker_result=None, shares=False,
           chunks=False, chunks_open=False, guidance=False, people=False, news=False, news_note=None, instruments=False)
DAY = date(2026, 12, 3)


def why(row, **kw):
    return {i["key"]: i["why"] for i in cp.items({**ROW, **row}, kw.get("figures", set()), kw.get("miss"), kw.get("docs", 0), DAY, kw.get("maps", []))}


def test_every_item_names_its_reason_and_its_job():
    its = cp.items(ROW, set(), None, 0, DAY, [])
    assert all(i["why"] and i["job"] and i["when"] for i in its) and {i["job"].split(",")[0] for i in its} <= set(worker.JOBS)
    assert why({})["reports"].startswith("2025 not searched yet") and why({}, miss={"tried": "2026-12-01"})["reports"].startswith("2025 not found, searched 2026-12-01")
    assert why({}, docs=2)["reports"] == "report address found, not read in yet" and "no LEI" in why({"lei": None})["reports"]
    assert "no data for AB.DE" in why({"ticker": True, "price_status": "no_data", "price_symbol": "AB.DE"})["prices"]
    assert "no text layer" in why({"years": [2025], "text_error": "no text layer; OCR needed"})["text"]
    assert "balance check" in why({"years": [2025], "texts": 1, "last_fy": 2025}, figures={"revenue"}, maps=["2025: balance check failed"])["figures"]


def test_a_complete_company_misses_nothing():
    full = {"wikidata_id": "Q1", "homepage_url": "u", "oics_code": "IN", "years": [2024, 2025], "texts": 2, "last_fy": 2025, "last_price": DAY - timedelta(days=2),
            "ticker": True, "shares": True, "chunks": True, "guidance": True, "people": True, "news": True, "instruments": True}
    assert not [k for k, v in why(full, figures=set(cp.KEY_FIGURES)).items() if v]


def test_daily_check_stores_the_result_and_queues_a_bounded_number(company, monkeypatch):
    monkeypatch.setattr(cp, "NIGHTLY_LOADS", 1)
    st = cp.run()
    assert st["checked"] >= 1 and st["queued"] <= 1
    body = client.get("/v1/data-status/listed?missing=reports").json()
    me = next(x for x in body["items"] if x["slug"] == "t-ondemand")
    assert not me["complete"] and any(m["key"] == "reports" for m in me["missing"]) and body["counts"]["reports"]["companies"] >= 1
    with connect() as c:
        c.execute("delete from jobs where kind = 'load_company'")
        c.execute("delete from company_loads")
        c.commit()


# ── discovery file shared by two runs ───────────────────────────

def test_two_runs_do_not_overwrite_each_others_findings():
    d = lambda u, lei: {"document_url": u, "lei": lei}  # noqa: E731
    mine = {"documents": [d("a", "L1")], "misses": {"L1": {"tried": "new"}, "L2": {"tried": "old"}}, "websites": {"Q1": 1}}
    stored = {"documents": [d("a", "L1"), d("b", "L2"), d("c", None)], "misses": {"L1": {"tried": "old"}, "L2": {"tried": "newer"}, "L3": {"tried": "x"}}, "websites": {"Q2": 2}}
    out = dr.merge(mine, stored, {"L1"})
    assert [x["document_url"] for x in out["documents"]] == ["a", "b"]
    assert out["misses"] == {"L1": {"tried": "new"}, "L2": {"tried": "newer"}, "L3": {"tried": "x"}} and out["websites"] == {"Q1": 1, "Q2": 2}
    assert "L1" not in dr.merge({**mine, "misses": {}}, stored, {"L1"})["misses"]          # found now: the old miss goes


def test_steps_accept_a_company_filter():
    import inspect

    from app import convert_pdf, identifiers, industry, ingest_ir, pipeline_de, wikidata_enrich
    from app.financials_pdf import run as fin
    for m in (convert_pdf, identifiers, industry, wikidata_enrich, pipeline_de, fin):
        assert '"--company"' in inspect.getsource(m)
    assert '"--lei"' in inspect.getsource(ingest_ir)
    assert pipeline_de.company_keys("no-such-company") == (None, None, [])
    assert worker.JOBS["completeness"].module == "app.completeness" and "completeness" in {label for label, _, _ in worker.SCHEDULE}


# ── gaps the first loads showed ─────────────────────────────────

def test_share_count_in_german_word_order():
    from app.financials_pdf.shares import shares_from_text
    md = "<!-- page 74 -->\n\nZum 31. Dezember 2025 beträgt das Grundkapital der Muster AG 12.917.048,00 € und ist in 12.917.048 auf den Inhaber lautende Stückaktien eingeteilt."
    assert shares_from_text(md)[:2] == (12917048, 74)
    assert shares_from_text("<!-- page 1 -->\n\nDas bedingte Kapital ist in 1.500.000 neue Stückaktien eingeteilt.") is None


def test_staffing_firms_have_a_text_rule():
    from app.oics.__main__ import best_text_rule, node_map, text_rules
    r = next(r for r in text_rules() if r["oics_code"] == "IN.BS.APS.HRS")
    assert r["oics_code"] in node_map() and best_text_rule([(r, 321, 1141)]) and not best_text_rule([(r, 76, 1674)])


def test_people_in_signature_blocks():
    from app.people import people_in_text
    t = "Der Aufsichtsrat\nGert-Maria Freimuth\nVorsitzender des Aufsichtsrats\n\nRobert von Wülfing Monika Wiederhold Dennis Gerlitzki\nVorstandsvorsitzender (CEO) Chief Operating Officer (COO)"
    assert [(p["name"], p["role"]) for p in people_in_text(t)] == [("Gert-Maria Freimuth", "Chair of the supervisory board")]
    assert people_in_text("Thomas Jessulat\nVorsitzender des Vorstands\n")[0]["name"] == "Thomas Jessulat"
    assert people_in_text("Sebastian Roll Jan-Henrik Pollitt\nVorstandsvorsitzender (CEO) Finanzvorstand (CFO)") == []  # two people on one line
