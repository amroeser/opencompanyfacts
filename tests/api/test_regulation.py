"""Regulation radar: topic rules, applicability rules, adapters' text cleaning, API contract."""
from fastapi.testclient import TestClient

from app.main import app
from app.regulation.adapters import TEASER_MAX, clean
from app.regulation.applicability import applicable
from app.regulation.sources import SOURCES
from app.regulation.topics import classify

client = TestClient(app)


def topics(title, teaser=None):
    return {k for k, _, _ in classify(title, teaser)}


def test_classify_reporting_topics():
    assert "sustainability" in topics("ESMA publishes final report on ESRS digital taxonomy")
    assert "digital_reporting" in topics("ESMA publishes final report on ESRS digital taxonomy")
    assert "ifrs" in topics("IASB issues amendments to IFRS 9 and IFRS 7")
    assert "prudential_banks" in topics("EBA publishes final draft RTS on CRR own funds and Pillar 3 disclosures")
    assert "insurance" in topics("EIOPA updates risk-free rate technical documentation for Solvency II")
    assert "market_disclosure" in topics("Leitlinien zu Insiderinformationen und Ad-hoc-Publizität")
    assert "tax" in topics("Gesetz zur Umsetzung der globalen Mindeststeuer (Pillar Two)")


def test_classify_ignores_noise():
    assert topics("Call for papers - annual research workshop") == set()
    assert topics("Invitation to bid – Federal Treasury discount paper") == set()


def test_classify_records_matched_rules():
    res = classify("SEC adopts amendments to Form 10-K cybersecurity disclosure")
    sec = next(r for r in res if r[0] == "sec_reporting")
    assert sec[1] >= 1.0 and any("10-?k" in m for m in sec[2])


def test_clean_limits_teaser_and_strips_html():
    t = clean("<p>Hello&nbsp;<b>world</b></p> " + "x " * 400)
    assert t.startswith("Hello world") and len(t) <= TEASER_MAX


def test_applicability_eu_listed_bank_in_germany():
    p = {"country_code": "DE", "eea": True, "eu_listed": True, "us_filer": False, "bank": True, "insurer": False}
    a = {x["topic"]: x for x in applicable(p)}
    assert {"ifrs", "digital_reporting", "market_disclosure", "sustainability", "prudential_banks", "tax"} <= set(a)
    assert "DE" in a["prudential_banks"]["jurisdictions"] and "EU" in a["prudential_banks"]["jurisdictions"]
    assert all(r for x in a.values() for r in x["reasons"])  # every topic explains itself


def test_applicability_us_only_filer():
    p = {"country_code": None, "eea": False, "eu_listed": False, "us_filer": True, "bank": False, "insurer": False}
    a = {x["topic"]: x for x in applicable(p)}
    assert "sec_reporting" in a and "market_disclosure" not in a and "sustainability" not in a


def test_disabled_sources_say_why():
    for s in SOURCES:
        if not s.enabled:
            assert s.status_if_disabled in ("robots_blocked", "bot_protection", "no_feed", "pending") and s.detail


def test_api_list_and_filters():
    r = client.get("/v1/regulation", params={"limit": 5})
    assert r.status_code == 200
    body = r.json()
    assert body["total"] >= 0 and len(body["items"]) <= 5
    for it in body["items"]:
        assert it["url"].startswith("http") and it["jurisdiction"] in ("INT", "EU", "DE", "US")
        assert it["teaser"] is None or len(it["teaser"]) <= TEASER_MAX
    r2 = client.get("/v1/regulation", params={"jurisdiction": "EU", "limit": 20})
    assert all(i["jurisdiction"] == "EU" for i in r2.json()["items"])


def test_api_topics_and_sources():
    t = client.get("/v1/regulation/topics").json()
    assert {x["key"] for x in t} >= {"ifrs", "sustainability", "sec_reporting"}
    s = client.get("/v1/regulation/sources").json()
    assert any(x["key"] == "bafin" and x["status"] == "robots_blocked" for x in s)


def test_api_company_regulation():
    r = client.get("/v1/companies/asml-holding-n-v/regulation")
    assert r.status_code == 200
    body = r.json()
    keys = {a["topic"] for a in body["applicable"]}
    assert {"ifrs", "digital_reporting", "sustainability"} <= keys
    assert "not legal advice" in body["note"]
    assert client.get("/v1/companies/no-such-company-xyz/regulation").status_code == 404
