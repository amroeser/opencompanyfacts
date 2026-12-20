"""document types beyond annual reports (migration 0005 + issuer-IR documents).
Runs in-process against the dev database.

    .venv/bin/python -m pytest tests/api/test_doc_types.py -q
"""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import app

client = TestClient(app)
SOURCES = json.loads((Path(__file__).resolve().parents[2] / "app" / "ir_sources.json").read_text())
NEW_TYPES = {"SR", "REM", "CGS", "AGM-INV", "AGM-RES", "ER", "IP"}


def test_migration_types_and_categories():
    types = {t["code"]: t for t in client.get("/v1/filing-types").json()}
    assert NEW_TYPES <= set(types), "apply app/migrations/0005_doc_types.sql"
    assert types["SR"]["category_key"] == "esg"
    assert types["REM"]["category_key"] == types["CGS"]["category_key"] == "governance"
    assert types["AGM-INV"]["category_key"] == types["AGM-RES"]["category_key"] == "meetings"
    assert types["IP"]["category_key"] == "investor_communication"
    assert types["IR"]["category_key"] == "financial_reporting"


def test_sources_file_is_well_formed():
    known = set(t["code"] for t in client.get("/v1/filing-types").json())
    urls = set()
    for d in SOURCES["documents"]:
        assert d.get("type", "AR") in known, d
        assert d["document_url"].startswith("https://"), d["document_url"]
        assert d["document_url"] not in urls, f"duplicate {d['document_url']}"
        urls.add(d["document_url"])
        assert isinstance(d["fiscal_year"], int)
        assert len(d["lei"]) == 20
    assert any(x["name"] == "SAP SE" for x in SOURCES["excluded"]), "SAP stays excluded (robots.txt)"


def _counts(slug: str) -> dict[str, int]:
    r = client.get(f"/v1/companies/{slug}/filing-categories")
    assert r.status_code == 200
    return {c["key"]: c["count"] for c in r.json()}


@pytest.mark.live  # needs annual reports from issuer websites, which the CI fixture leaves out (not redistributable)
@pytest.mark.parametrize("slug", ["siemens-aktiengesellschaft", "mercedes-benz-group-ag"])
def test_companies_have_governance_esg_or_meetings(slug):
    counts = _counts(slug)
    assert counts.get("governance", 0) >= 1, counts
    assert counts.get("meetings", 0) >= 1, counts
    assert counts["all"] > counts.get("financial_reporting", 0)


@pytest.mark.live  # needs annual reports from issuer websites, which the CI fixture leaves out (not redistributable)
def test_category_filter_returns_only_that_category():
    rows = client.get("/v1/companies/mercedes-benz-group-ag/filings?category=meetings").json()
    assert rows and all(r["type_code"] in ("AGM-INV", "AGM-RES") for r in rows)


@pytest.mark.live  # needs annual reports from issuer websites, which the CI fixture leaves out (not redistributable)
def test_new_documents_have_text():
    with connect() as conn:
        n = conn.execute(
            """select count(*) as n from filings f join filing_types t on t.id = f.filing_type_id
               join filing_texts x on x.filing_id = f.id and x.is_current where t.code = any(%s)""",
            (list(NEW_TYPES | {"IR"}),),
        ).fetchone()["n"]
    assert n >= 15, f"only {n} new-type documents have text; run python -m app.convert_pdf"


@pytest.mark.live  # needs annual reports from issuer websites, which the CI fixture leaves out (not redistributable)
@pytest.mark.parametrize("q", ["remuneration of the Management Board", "Vergütung Vorstand"])
def test_search_finds_remuneration_text(q):
    hits = client.get("/v1/search", params={"q": q, "k": 20}).json()
    assert hits, q
    types = {h.get("filing_type") for h in hits}
    titles = " ".join(h["filing_title"].lower() for h in hits)
    assert "REM" in types or "remuneration" in titles or "vergütung" in titles, (q, types)
