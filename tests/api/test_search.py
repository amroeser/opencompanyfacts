"""Search smoke and relevance tests. Runs against the live dev API (default http://localhost:8765).

    .venv/bin/python -m pytest tests/api/test_search.py -q
"""
import os

import httpx
import pytest

API = os.environ.get("OPENCOMPANYFACTS_API", "http://localhost:8765")


@pytest.fixture(scope="module")
def client():
    with httpx.Client(base_url=API, timeout=60) as c:
        try:
            c.get("/v1/stats").raise_for_status()
        except httpx.HTTPError as e:  # pragma: no cover
            pytest.skip(f"API not reachable at {API}: {e}")
        yield c


def search(client, **params):
    r = client.get("/v1/search", params=params)
    assert r.status_code == 200, r.text
    return r.json()


# The CI fixture carries report text of SEC EDGAR filings only (Apple, Microsoft 10-K; SAP 20-F): tools/make_fixture.py
def test_backwards_compatible_fields(client):
    hits = search(client, q="iPhone", k=3)
    assert hits
    for key in ("chunk_id", "filing_id", "filing_title", "company_name", "company_slug", "section_path",
                "char_start", "snippet", "rank", "page_from", "page_to"):
        assert key in hits[0]
    for key in ("score", "mode", "filing_type", "released_at"):
        assert key in hits[0]


@pytest.mark.parametrize("mode", ["hybrid", "text", "vector"])
def test_cloud_platform_finds_microsoft(client, mode):
    hits = search(client, q="Azure cloud services", mode=mode, k=5)
    assert any(h["company_name"].upper().startswith("MICROSOFT") for h in hits), [h["company_name"] for h in hits]


def test_hybrid_is_default_and_fuses(client):
    hits = search(client, q="semiconductor demand", k=10)
    assert hits[0]["mode"] in ("hybrid", "text")
    if hits[0]["mode"] == "hybrid":
        assert any(h["text_rank"] and h["vector_rank"] for h in hits)
        scores = [h["score"] for h in hits]
        assert scores == sorted(scores, reverse=True)


def test_german_query_finds_german_report(client):
    # German annual reports from issuer IR sites (Siemens, Allianz, Telekom, Bayer, Infineon, Mercedes, BASF)
    hits = search(client, q="Konzernabschluss Umsatzerlöse", k=10)
    if not hits:
        pytest.skip("no German report text in this corpus (the CI fixture holds regulator data only, tools/make_fixture.py)")
    # any German issuer counts (the corpus grows: DAX/MDAX/SDAX reports from IR sites)
    countries = {client.get(f"/v1/companies/{h['company_slug']}").json().get("country_code") for h in hits}
    assert "DE" in countries, [h["company_name"] for h in hits]


def test_cross_language_vector(client):
    # semantic search: an English question should reach German/English reports about the same topic
    hits = search(client, q="share buyback programme", mode="vector", k=10)
    assert len(hits) == 10
    # vector mode ranks only by the vector retriever (snippets may still highlight a matching word)
    assert all(h["mode"] == "vector" and h["vector_rank"] and h["text_rank"] is None for h in hits)


def test_filters(client):
    apple = client.get("/v1/companies/autocomplete", params={"q": "Apple"}).json()[0]
    hits = search(client, q="revenue", company=apple["id"], k=5)
    assert hits and all(h["company_slug"] == apple["slug"] for h in hits)
    de = search(client, q="revenue", country="DE", k=10)     # SAP's 20-F
    assert de and all(client.get(f"/v1/companies/{h['company_slug']}").json().get("country_code") == "DE" for h in de)
    ar = search(client, q="revenue", type="AR", k=5)
    assert all(h["filing_type"] == "AR" for h in ar)
    none = search(client, q="revenue", **{"from": "2100-01-01"})
    assert none == []


@pytest.mark.live  # needs annual reports from issuer websites, which the CI fixture leaves out (not redistributable)
def test_page_citations_for_pdf_reports(client):
    hits = search(client, q="Siemens Xcelerator", mode="text", k=5)
    assert hits
    assert any(h["page_from"] for h in hits), "PDF-based chunks should carry page numbers"


def test_validation(client):
    assert client.get("/v1/search", params={"q": "a"}).status_code == 422
    assert client.get("/v1/search", params={"q": "revenue", "mode": "magic"}).status_code == 422
    assert client.get("/v1/search", params={"q": "revenue", "k": 500}).status_code == 422


def test_chunk_context(client):
    hit = search(client, q="iPhone", k=1)[0]
    r = client.get(f"/v1/chunks/{hit['chunk_id']}", params={"context": 1})
    assert r.status_code == 200
    body = r.json()
    assert body["chunk"]["id"] == hit["chunk_id"]
    assert body["chunk"]["content"]
    assert len(body["previous"]) <= 1 and len(body["next"]) <= 1
    assert client.get("/v1/chunks/not-a-uuid").status_code == 404
    assert client.get("/v1/chunks/00000000-0000-0000-0000-000000000000").status_code == 404
