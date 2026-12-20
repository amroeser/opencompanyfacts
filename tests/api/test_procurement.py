"""Public procurement (app.procurement): parsers on recorded USAspending and TED answers, the attribution rules, the paced
client, one incremental run of each source against recorded answers (no live request), and the API.

DB tests insert their own companies (slugs zztest-procurement-*) and suppliers (names ZZTEST ...) and delete them, so they
run on the CI fixture as well as on a full instance.
"""
from __future__ import annotations

import json
import time
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import app
from app.procurement import Paced, get_state, sam, save_state, ted, usaspending
from app.procurement import match as M
from app.procurement import report

FIX = Path(__file__).parent / "fixtures" / "procurement"
ISO2 = {"USA": "US", "DEU": "DE", "LVA": "LV", "ESP": "ES", "POL": "PL", "FRA": "FR", "TUR": "TR", "BEL": "BE", "FIN": "FI"}
client = TestClient(app)


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text("utf-8"))


# ── normalised names ──────────────────────────────────────────────

@pytest.mark.parametrize("raw,norm", [
    ("LOCKHEED MARTIN CORPORATION", "lockheed martin"),
    ("Lockheed Martin Corp.", "lockheed martin"),
    ("Siemens Aktiengesellschaft", "siemens"),
    ("SIEMENS AG", "siemens"),
    ("FNK IT Sp. z o.o.", "fnk it"),
    ("Leonardo S.p.A.", "leonardo"),
    ("Thales S.A.", "thales"),
    ("WELLS FARGO & COMPANY/MN", "wells fargo"),
    ("Société Générale", "societe generale"),
    ("Agilent Technologies Finland Oy", "agilent technologies finland"),
    ("Aress Turizm Ltd. Şti. (Consortium Leader)", "aress turizm sti"),
    ("AB Ltd", "ab ltd"),                         # would shrink below three letters: keeps the legal form
])
def test_norm_name(raw, norm):
    assert M.norm_name(raw) == norm


# ── USAspending parsers ──────────────────────────────────────────

def test_parse_award_from_recorded_search():
    rows = load("usaspending_awards.json")["results"]
    s, a = usaspending.parse_award(rows[0], ISO2)
    assert s == {"source": "usaspending", "supplier_key": "MHBQULRMEEJ5", "name": "PFIZER INC", "name_norm": "pfizer",
                 "country_code": "US", "uei": "MHBQULRMEEJ5", "identifiers": ["515252d5-06e8-c533-c04f-cbeabd17d69f-C"]}
    assert a["award_date"] == date(2020, 12, 22) and a["currency"] == "USD" and a["amount_basis"] == "obligated"
    assert a["amount"] == pytest.approx(11110134065.68) and a["agency"] == "Department of Defense"
    assert a["category_scheme"] == "naics" and a["category_code"] == "325414"
    assert a["source_url"] == "https://www.usaspending.gov/award/CONT_AWD_W15QKN21C0012_9700_-NONE-_-NONE-"
    assert all(usaspending.parse_award(r, ISO2) for r in rows)
    assert usaspending.parse_award({"Recipient Name": "X"}, ISO2) is None


def test_parse_recipient_keeps_every_parent():
    sik = usaspending.parse_recipient(load("usaspending_recipient_sikorsky.json"), ISO2)
    assert sik["country_code"] == "US" and sik["parent_name"] == "RTX CORPORATION"
    assert [p["name"] for p in sik["parents"]] == ["RTX CORPORATION", "LOCKHEED MARTIN CORPORATION", "LOCKHEED MARTIN CORP"]
    pfe = usaspending.parse_recipient(load("usaspending_recipient_pfizer.json"), ISO2)
    assert pfe["parents"] == [{"name": "PFIZER INC", "uei": "MHBQULRMEEJ5"}]


# ── TED parser ────────────────────────────────────────────────────

def _by_pub(pub: str) -> dict:
    return next(n for n in load("ted_notices.json")["notices"] if n["publication-number"] == pub)


def test_parse_notice_single_winner_gets_the_value():
    [(s, a)] = ted.parse_notice(_by_pub("831832-2026"), ISO2)          # the same winner twice in the list: one award
    assert s["country_code"] == "LV" and s["supplier_key"] == "LV|" + s["name_norm"] and s["identifiers"] == ["40003016840"]
    assert a["amount"] == 243010 and a["currency"] == "EUR" and a["amount_basis"] == "notice_total" and a["winners"] == 1
    assert a["source_url"] == "https://ted.europa.eu/en/notice/-/detail/831832-2026" and a["category_scheme"] == "cpv"
    assert a["buyer_country"] == "LV" and a["award_date"] <= date(2026, 12, 1)


def test_parse_notice_several_winners_do_not_share_a_guessed_value():
    rows = ted.parse_notice(_by_pub("831851-2026"), ISO2)
    assert len(rows) == 3 and {s["country_code"] for s, _ in rows} == {"TR"}
    assert all(a["amount"] is None and a["amount_basis"] == "none" and a["winners"] == 3 for _, a in rows)
    assert all(a["notice_amount"] is None for _, a in rows)            # "1" is a placeholder, not a value
    assert [a["award_key"] for _, a in rows] == ["831851-2026#0", "831851-2026#1", "831851-2026#2"]


def test_parse_notice_placeholder_and_missing_values():
    [(_, a)] = ted.parse_notice(_by_pub("831844-2026"), ISO2)          # total-value 0
    assert a["amount"] is None and a["amount_basis"] == "none"
    [(_, b)] = ted.parse_notice(_by_pub("831853-2026"), ISO2)          # only the total value is given
    assert b["amount"] == 231800
    assert ted.parse_notice({"publication-number": "1-2026"}, ISO2) == []


def test_ted_query_reads_one_publication_day():
    assert ted.query(date(2026, 12, 1)).endswith("publication-date=20261201")
    assert ted.search_body(date(2026, 12, 1), "tok")["iterationNextToken"] == "tok"


# ── attribution rules ─────────────────────────────────────────────

LEI_A = "529900ZZTESTPROC0134"   # valid check digits (ISO 17442)
LEI_P = "529900ZZTESTPARNT209"


def _idx() -> M.CompanyIndex:
    rows = [
        {"id": "c-lm", "slug": "lm", "name": "Lockheed Martin Corp", "legal_name": None, "country_code": "US", "lei": None},
        {"id": "c-rtx", "slug": "rtx", "name": "RTX Corp", "legal_name": None, "country_code": "US", "lei": None},
        {"id": "c-sie", "slug": "sie", "name": "Siemens AG", "legal_name": "Siemens Aktiengesellschaft", "country_code": "DE", "lei": LEI_P},
        {"id": "c-ag", "slug": "ag", "name": "Agilent Technologies Inc", "legal_name": None, "country_code": "US", "lei": None},
        {"id": "c-t1", "slug": "t1", "name": "Twin Holding AG", "legal_name": None, "country_code": "DE", "lei": None},
        {"id": "c-t2", "slug": "t2", "name": "Twin GmbH", "legal_name": None, "country_code": "DE", "lei": None},
        {"id": "c-own", "slug": "own", "name": "Ownlei SE", "legal_name": None, "country_code": "FR", "lei": LEI_A},
    ]
    return M.CompanyIndex.from_rows(rows)


def _s(name, cc, **kw):
    return {"name": name, "name_norm": M.norm_name(name), "country_code": cc, **kw}


def test_rules_link_only_unambiguous_keys():
    idx = _idx()
    d = M.decide(_s("LOCKHEED MARTIN CORPORATION", "US"), idx)
    assert (d.status, d.company_id, d.method) == ("matched", "c-lm", "name_country")
    d = M.decide(_s("SIKORSKY AIRCRAFT CORPORATION", "US", parents=[{"name": "LOCKHEED MARTIN CORP"}]), idx)
    assert (d.status, d.company_id, d.method) == ("matched", "c-lm", "parent_name")
    # the recorded Sikorsky profile names RTX and Lockheed Martin: no guess
    d = M.decide(_s("SIKORSKY AIRCRAFT CORPORATION", "US", parents=[{"name": "RTX CORPORATION"}, {"name": "LOCKHEED MARTIN CORPORATION"}]), idx)
    assert d.status == "ambiguous" and d.reason == "several_parents" and {c["id"] for c in d.candidates} == {"c-lm", "c-rtx"}
    d = M.decide(_s("Twin GmbH", "DE"), idx)                       # "twin": two German companies
    assert d.status == "ambiguous" and d.reason == "several_companies" and len(d.candidates) == 2
    d = M.decide(_s("Siemens AG", "PL"), idx)                      # same name, other country
    assert d.status == "ambiguous" and d.reason == "other_country"
    d = M.decide(_s("Agilent Technologies Finland Oy", "FI"), idx)
    assert d.status == "ambiguous" and d.reason == "name_prefix" and d.candidates[0]["id"] == "c-ag"
    assert M.decide(_s("Some Local Bakery GmbH", "DE"), idx).status == "unmatched"


def test_lei_rules_win_and_gleif_parent_links_a_subsidiary():
    idx = _idx()
    d = M.decide(_s("Ownlei", "FR", identifiers=[f"SIREN 123, LEI {LEI_A}"]), idx)
    assert (d.status, d.company_id, d.method) == ("matched", "c-own", "lei")
    d = M.decide(_s("Siemens Mobility GmbH", "DE", parent_lei=LEI_P), idx)
    assert (d.status, d.company_id, d.method) == ("matched", "c-sie", "gleif_parent")
    assert M.decide(_s("X", "DE", identifiers=["XXXXXXXXXXXXXXXXXXXX"]), idx).status == "unmatched"   # no valid LEI


def test_parent_name_of_several_companies_is_not_a_link():
    idx = M.CompanyIndex.from_rows([
        {"id": "a", "slug": "a", "name": "Alpha Corp", "legal_name": None, "country_code": "US", "lei": None},
        {"id": "b", "slug": "b", "name": "Alpha Inc", "legal_name": None, "country_code": "CA", "lei": None},
        {"id": "c", "slug": "c", "name": "Alpha Ltd", "legal_name": None, "country_code": "GB", "lei": None}])
    d = M.decide(_s("ALPHA SUB LLC", "US", parents=[{"name": "ALPHA CORP"}]), idx)
    assert (d.status, d.company_id) == ("matched", "a")              # unique in the supplier's country
    d = M.decide(_s("ALPHA SUB LTD", "DE", parents=[{"name": "ALPHA CORP"}]), idx)
    assert d.status == "ambiguous" and d.reason == "several_companies"


# ── HTTP: pacing, retries, GLEIF, SAM.gov ─────────────────────────

def test_paced_client_retries_429_and_honours_retry_after():
    calls, slept = [], []

    def handler(req):
        calls.append(req.url.path)
        return httpx.Response(429, headers={"Retry-After": "7"}) if len(calls) == 1 else httpx.Response(200, json={"ok": 1})
    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        p = Paced(c, delay_s=0.0, sleep=slept.append)
        assert p.get("https://api.usaspending.gov/x").json() == {"ok": 1}
    assert len(calls) == 2 and 7.0 in slept and p.requests == 2


def test_gleif_lookup_reads_the_one_record_and_its_ultimate_parent():
    def handler(req):
        if req.url.path.endswith("/ultimate-parent"):
            return httpx.Response(200, json={"data": {"id": LEI_P}})
        assert req.url.params["filter[entity.legalName]"] == "Siemens Mobility GmbH"
        return httpx.Response(200, json={"data": [{"id": LEI_A, "relationships": {}}]})
    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        assert M.gleif_lookup(Paced(c, delay_s=0), "Siemens Mobility GmbH", "DE") == (LEI_A, LEI_P)

    def none(req):
        if req.url.path.endswith("/ultimate-parent"):
            return httpx.Response(404, json={"errors": []})
        return httpx.Response(200, json={"data": [{"id": LEI_A}]})
    with httpx.Client(transport=httpx.MockTransport(none)) as c:
        assert M.gleif_lookup(Paced(c, delay_s=0, tries=1), "X", "DE") == (LEI_A, None)


def test_gleif_step_marks_a_rejected_name_as_checked(clean_db):
    with connect() as conn:
        sid = usaspending.upsert_supplier(conn, {"source": "ted", "supplier_key": "PL|zztest gleif", "name": "ZZTEST GLEIF SPÓŁKA AKCYJNA,",
                                                 "name_norm": "zztest gleif", "country_code": "PL"})
        conn.execute("update procurement_suppliers set match_status = 'ambiguous', match_reason = 'name_prefix' where id = %s", (sid,))
        conn.commit()
        seen = []

        def handler(req):
            seen.append(req.url.params.get("filter[entity.legalName]"))
            return httpx.Response(400, json={"errors": []})
        with httpx.Client(transport=httpx.MockTransport(handler)) as c:
            out = M.gleif_step(conn, Paced(c, delay_s=0, tries=1), M.CompanyIndex(), limit=500)
        assert "ZZTEST GLEIF SPÓŁKA AKCYJNA" in seen and out["gleif_lei"] == 0
        assert conn.execute("select gleif_checked_at from procurement_suppliers where id = %s", (sid,)).fetchone()["gleif_checked_at"]


def test_sam_entity_parent_and_default_off(monkeypatch):
    payload = {"entityData": [{"coreData": {"entityHierarchyInformation": {
        "ultimateParentEntityInformation": {"legalBusinessName": "LOCKHEED MARTIN CORPORATION", "ueiSAM": "JSQTW5L2SSM1"}}}}]}
    assert sam.parse_entity(payload) == {"name": "LOCKHEED MARTIN CORPORATION", "uei": "JSQTW5L2SSM1"}
    assert sam.parse_entity({"entityData": []}) is None
    monkeypatch.setattr(sam, "api_key", lambda: None)
    assert sam.resolve(None, None, time.monotonic() + 5) == 0        # no key: nothing is asked


# ── one run of each source against recorded answers ─────────────

@pytest.fixture
def clean_db():
    with connect() as conn:
        before = {r["source"]: dict(r) for r in conn.execute("select * from procurement_state").fetchall()}
    yield
    with connect() as conn:
        conn.execute("delete from procurement_awards where award_key like 'zztest%%'")
        conn.execute("delete from procurement_suppliers where name like 'ZZTEST%%'")
        # suppliers the recorded answers created (real names) and that hold no award of their own
        conn.execute("delete from procurement_suppliers s where not exists (select 1 from procurement_awards a where a.supplier_id = s.id)")
        conn.execute("delete from company_metrics where company_id in (select id from companies where slug like 'zztest-procurement-%%')")
        conn.execute("delete from companies where slug like 'zztest-procurement-%%'")
        conn.execute("delete from procurement_state where source <> all(%s)", (list(before),))
        for src, st in before.items():
            conn.execute("update procurement_state set covered_from = %s, covered_to = %s where source = %s",
                         (st["covered_from"], st["covered_to"], src))
        conn.commit()


def _recorded(handler_log: list):
    awards, ted_page = load("usaspending_awards.json"), load("ted_notices.json")
    awards["page_metadata"]["hasNext"] = False
    for r in awards["results"]:
        r["generated_internal_id"] = "zztest-" + r["generated_internal_id"]
    for n in ted_page["notices"]:
        n["publication-number"] = "zztest-" + n["publication-number"]
    recips = {"515252d5-06e8-c533-c04f-cbeabd17d69f-C": load("usaspending_recipient_pfizer.json")}

    def handler(req):
        handler_log.append((req.method, req.url.host, req.url.path))
        if req.url.path.endswith("/search/spending_by_award/"):
            return httpx.Response(200, json=awards)
        if "/recipient/" in req.url.path:
            rid = req.url.path.rstrip("/").split("/")[-1]
            return httpx.Response(200, json=recips[rid]) if rid in recips else httpx.Response(404, json={})
        if req.url.host == "api.ted.europa.eu":
            return httpx.Response(200, json=ted_page)
        return httpx.Response(404)
    return handler


def test_incremental_runs_store_awards_and_move_the_cursor(clean_db):
    log: list = []
    today = date(2026, 12, 13)
    with connect() as conn, httpx.Client(transport=httpx.MockTransport(_recorded(log))) as c:
        http = Paced(c, delay_s=0)
        save_state(conn, "usaspending", covered_from=date(2024, 1, 1), covered_to=today)
        save_state(conn, "ted", covered_from=date(2024, 1, 1), covered_to=today - timedelta(days=2))
        us = usaspending.run(conn, http, date(2024, 1, 1), time.monotonic() + 60, today=today, details_limit=1)
        eu = ted.run(conn, http, date(2024, 1, 1), time.monotonic() + 60, today=today)
        assert us["incremental"] == 4 and us["backfill"] == 0 and us["details"] <= 1
        assert eu["incremental"] > 10 and eu["covered_to"] == (today - timedelta(days=1)).isoformat()
        assert get_state(conn, "ted")["covered_to"] == today - timedelta(days=1)
        n = conn.execute("select count(*) as n from procurement_awards where award_key like 'zztest%%'").fetchone()["n"]
        assert n == us["incremental"] + eu["incremental"]
        # a second run of the same day stores nothing twice
        usaspending.run(conn, http, date(2024, 1, 1), time.monotonic() + 60, today=today, details_limit=0)
        assert conn.execute("select count(*) as n from procurement_awards where award_key like 'zztest%%'").fetchone()["n"] == n
    assert {h for _, h, _ in log} <= {"api.usaspending.gov", "api.ted.europa.eu"}


# ── API ───────────────────────────────────────────────────────────

def _company(conn, slug, name, cc, fy_end="1231"):
    return conn.execute("""insert into companies (slug, name, country_code, fiscal_year_end_mmdd) values (%s, %s, %s, %s)
                           returning id::text as id""", (slug, name, cc, fy_end)).fetchone()["id"]


def test_company_endpoint_top_and_review(clean_db):
    with connect() as conn:
        cid = _company(conn, "zztest-procurement-aero", "Zztest Aerospace Corp", "US")
        _company(conn, "zztest-procurement-twin-a", "Zztest Twin AG", "DE")
        _company(conn, "zztest-procurement-twin-b", "Zztest Twin GmbH", "DE")
        conn.execute("""insert into company_metrics (company_id, fiscal_year, code, kind, value, currency, unit)
                        values (%s, 2025, 'revenue', 'line_item', 1000000000, 'USD', 'currency')""", (cid,))
        rows = load("usaspending_awards.json")["results"][:2]
        pairs = []
        for i, r in enumerate(rows):
            r = {**r, "Recipient Name": "ZZTEST AEROSPACE CORPORATION", "Recipient UEI": f"ZZTESTUEI{i}",
                 "generated_internal_id": f"zztest-us-{i}", "Award Amount": 25_000_000.0 * (i + 1), "Base Obligation Date": "2025-03-0%d" % (i + 1)}
            pairs.append(usaspending.parse_award(r, ISO2))
        twin = ted.parse_notice({**_by_pub("831845-2026"), "publication-number": "zztest-eu-1",
                                 "winner-name": {"deu": ["ZZTEST TWIN"]}, "winner-country": ["DEU"]}, ISO2)
        usaspending.store(conn, pairs + twin)
        sup = [dict(r) for r in conn.execute(f"select {M._COLS}, candidates from procurement_suppliers where name like 'ZZTEST%%'").fetchall()]
        counts = M.apply(conn, sup, M.CompanyIndex.load(conn))
        assert counts["matched"] == 2 and counts["ambiguous"] == 1

    body = client.get("/v1/companies/zztest-procurement-aero/procurement").json()
    assert [s["match_method"] for s in body["suppliers"]] == ["name_country", "name_country"]
    y = next(r for r in body["by_year"] if r["year"] == 2025)
    assert y["awards"] == 2 and y["parts"][0]["amount"] == pytest.approx(75_000_000)
    assert y["share_of_revenue"] == pytest.approx(0.075) and y["total_currency"] == "USD"
    assert any(a["agency"] == "Department of Defense" for a in body["by_agency"]) and body["awards"][0]["award_date"] == "2025-03-02"
    assert "USAspending" in body["licences"]["usaspending"]
    de = client.get("/v1/companies/zztest-procurement-aero/procurement", headers={"Accept-Language": "de"}).json()
    assert de["suppliers"][0]["method_label"] == "Eindeutiger Name im selben Land"

    top = client.get("/v1/procurement/top?year=2025&source=usaspending&limit=200").json()
    item = next(i for i in top["items"] if i["company"]["slug"] == "zztest-procurement-aero")
    assert item["awards"] == 2 and item["parts"][0]["amount"] == pytest.approx(75_000_000)

    rev = client.get("/v1/procurement/review?source=ted&reason=several_companies&limit=500").json()
    hit = next(i for i in rev["items"] if i["name"] == "ZZTEST TWIN")
    assert {c["slug"] for c in hit["candidates"]} == {"zztest-procurement-twin-a", "zztest-procurement-twin-b"}
    twin_a = client.get("/v1/companies/zztest-procurement-twin-a/procurement").json()
    assert twin_a["suppliers"] == [] and twin_a["review_candidates"] == 1 and twin_a["by_year"] == []
    assert client.get("/v1/procurement/top?source=sam").status_code == 422
    assert client.get("/v1/companies/zztest-procurement-none/procurement").status_code == 404


def test_report_skips_years_before_the_covered_range(clean_db):
    with connect() as conn:
        save_state(conn, "usaspending", covered_from=date(2026, 1, 1), covered_to=date(2026, 12, 1))
        assert "covered_from" in report._covered_sql()
        cov = report.coverage(conn)
        assert cov["usaspending"]["covered_from"] == date(2026, 1, 1)
