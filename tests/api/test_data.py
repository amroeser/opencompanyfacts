"""line items, raw facts, QC flags, exports, Atom feeds. Runs in-process against the dev database.

    .venv/bin/python -m pytest tests/api/test_data.py -q
"""
import xml.etree.ElementTree as ET

import pytest
from fastapi.testclient import TestClient

from app.exports import EXPORTS
from app.main import app

client = TestClient(app)
ATOM = "{http://www.w3.org/2005/Atom}"


def test_line_items_have_mappings():
    r = client.get("/v1/line-items")
    assert r.status_code == 200
    items = r.json()
    assert items, "line items seeded by app.facts"
    revenue = next(i for i in items if i["code"] == "revenue")
    assert revenue["statement"] == "IS"
    assert any(m["concept"] in ("Revenue", "RevenueFromContractsWithCustomers") for m in revenue["mappings"])


def test_line_items_statement_filter_and_validation():
    assert all(i["statement"] == "BS" for i in client.get("/v1/line-items?statement=BS").json())
    assert client.get("/v1/line-items?statement=XX").status_code == 422


def test_facts_accept_prefixed_concept():
    r = client.get("/v1/companies/asml-holding-n-v/facts", params={"concept": "ifrs-full:Assets", "limit": 5})
    assert r.status_code == 200
    rows = r.json()
    assert rows and all(x["concept"] == "Assets" and x["taxonomy"] == "ifrs-full" for x in rows)
    assert all(x["filing_id"] for x in rows)


def test_facts_unknown_company_404():
    assert client.get("/v1/companies/does-not-exist/facts").status_code == 404


def test_qc_flags_shape():
    r = client.get("/v1/qc/flags")
    assert r.status_code == 200
    for item in r.json():
        assert item["flags"] and len(item["reasons"]) == len(item["flags"])


@pytest.fixture(scope="module")
def snapshot():
    snaps = client.get("/v1/exports").json()
    if not snaps:
        pytest.skip("no export yet: run python -m app.exports")
    return snaps[0]


def test_exports_manifest(snapshot):
    names = {f["name"] for f in snapshot["files"]}
    for required in ("companies.parquet", "filings.parquet", "financial_values.parquet", "xbrl_facts.parquet",
                     "filing_chunks.parquet", "opencompanyfacts.duckdb", "sources.csv", "LICENSE.txt"):
        assert required in names
    assert not {"users.parquet", "api_keys.parquet", "jobs.parquet"} & names, "personal/ops tables must not be exported"
    assert all(len(f["sha256"]) == 64 for f in snapshot["files"])


def test_export_file_served_and_matches_manifest(snapshot):
    f = next(f for f in snapshot["files"] if f["name"] == "sources.csv")
    r = client.get(f["url"])
    assert r.status_code == 200
    assert len(r.content) == f["bytes"]


def test_chunks_export_has_no_embedding_column(snapshot):
    import pyarrow.parquet as pq
    schema = pq.read_schema(EXPORTS / snapshot["date"] / "filing_chunks.parquet")
    assert "embedding" not in schema.names and "tsv" not in schema.names


@pytest.mark.parametrize("path", [
    "/exports/2026-11-07/..%2F..%2F..%2Fapp%2Fdb.py",
    "/exports/2026-11-07/%2e%2e%2f%2e%2e%2fapp%2fdb.py",
    "/exports/..%2F..%2Fapp/db.py",
    "/exports/2026-11-07/.hidden",
    "/exports/not-a-date/companies.parquet",
    "/exports/2026-11-07/unlisted.parquet",
])
def test_export_path_traversal_blocked(path):
    assert client.get(path).status_code in (404, 422)


def test_company_feed_is_valid_atom():
    r = client.get("/v1/companies/nokia-oyj/feed.atom?limit=3")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/atom+xml")
    root = ET.fromstring(r.content)
    assert root.tag == f"{ATOM}feed"
    for tag in ("id", "title", "updated"):
        assert root.find(f"{ATOM}{tag}") is not None
    entries = root.findall(f"{ATOM}entry")
    assert 0 < len(entries) <= 3
    for e in entries:
        assert e.find(f"{ATOM}id").text.startswith("urn:uuid:")
        assert e.find(f"{ATOM}link[@rel='alternate']").get("href").startswith("http://localhost:3000/filings/")


def test_filings_feed_country_filter():
    r = client.get("/v1/feeds/filings.atom?country=NL,FI&limit=50")
    root = ET.fromstring(r.content)
    summaries = [e.find(f"{ATOM}summary").text for e in root.findall(f"{ATOM}entry")]
    assert summaries and all("(NL)" in s or "(FI)" in s for s in summaries)
