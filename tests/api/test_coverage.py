"""full filings.xbrl.org coverage + priority queue. Runs against the dev database.

    .venv/bin/python -m pytest tests/api/test_coverage.py -q
"""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.ingest_fxo_all import annual_day, slugify
from app.main import app
from app.queue import claim, enqueue, finish

client = TestClient(app)


def test_annual_day_prefers_most_years_then_december():
    # Novo-like: interims every year at 06-30 and annual at 12-31 -> tie on years, December wins
    assert annual_day(["2024-06-30", "2024-12-31", "2025-06-30", "2025-12-31"]) == "12-31"
    # non-December fiscal year end with no interims
    assert annual_day(["2023-09-30", "2024-09-30", "2025-09-30"]) == "09-30"
    # annual every year, interim only once
    assert annual_day(["2023-03-31", "2024-03-31", "2024-09-30"]) == "03-31"


def test_slugify():
    assert slugify("Koninklijke Philips N.V.") == "koninklijke-philips-n-v"
    assert slugify("!!!") == "company"


def test_all_iso_countries_present():
    with connect() as conn:
        n = conn.execute("select count(*) as n from countries").fetchone()["n"]
        de = conn.execute("select name from countries where alpha_2 = 'DE'").fetchone()
    assert n >= 249
    assert de is not None


def test_fxo_coverage_is_complete_enough():
    """After `python -m app.ingest_fxo_all` every filings.xbrl.org filing is in the DB as metadata."""
    with connect() as conn:
        meta = conn.execute("select count(*) as n from fxo_filing_meta").fetchone()["n"]
        companies = conn.execute("select count(distinct lei) as n from fxo_filing_meta").fetchone()["n"]
        orphans = conn.execute(
            """select count(*) as n from fxo_filing_meta m left join filings f on f.id = m.filing_id where f.id is null""").fetchone()["n"]
    if meta < 1000:
        pytest.skip("full ingest has not run on this database yet")
    assert companies > 1000
    assert orphans == 0


def test_every_fxo_filing_has_a_company_with_lei():
    with connect() as conn:
        bad = conn.execute(
            """select count(*) as n from fxo_filing_meta m join filings f on f.id = m.filing_id
               join companies c on c.id = f.company_id where c.lei is distinct from m.lei""").fetchone()["n"]
    assert bad == 0


def test_coverage_view_columns():
    with connect() as conn:
        row = conn.execute("select * from company_coverage limit 1").fetchone()
    assert row is not None
    assert {"filings", "annual_reports", "filings_with_text", "has_financials", "has_facts"} <= set(row)


def test_stats_reflect_coverage():
    s = client.get("/v1/stats").json()
    with connect() as conn:
        n = conn.execute("select count(*) as n from companies").fetchone()["n"]
    assert s["companies"] == n


def test_queue_enqueue_dedupe_priority_and_backoff():
    key = f"test:{uuid.uuid4()}"
    kind = "test_kind"
    with connect() as conn:
        try:
            assert enqueue(conn, kind, {"x": 1}, key, priority=10) == 1
            assert enqueue(conn, kind, {"x": 1}, key, priority=500) == 0  # dedupe, but priority raised
            assert conn.execute("select priority from jobs where dedupe_key = %s", (key,)).fetchone()["priority"] == 500
            job = claim(conn, kind)
            assert job is not None and job["attempts"] == 1
            finish(conn, job["id"], False, job["attempts"], "boom")
            row = conn.execute("select status, run_after > now() as later from jobs where id = %s", (job["id"],)).fetchone()
            assert row["status"] == "failed" and row["later"]  # backoff
            assert claim(conn, kind) is None  # not runnable before run_after
            conn.execute("update jobs set run_after = now() where id = %s", (job["id"],))
            job2 = claim(conn, kind)
            finish(conn, job2["id"], True, job2["attempts"])
            assert conn.execute("select status from jobs where id = %s", (job["id"],)).fetchone()["status"] == "done"
            assert enqueue(conn, kind, {"x": 1}, key) == 0  # done jobs are not repeated
        finally:
            conn.rollback()


def test_queue_jobs_planned_for_companies():
    with connect() as conn:
        n = conn.execute("select count(*) as n from jobs where kind in ('extract_facts', 'fetch_text')").fetchone()["n"]
        meta = conn.execute("select count(*) as n from fxo_filing_meta").fetchone()["n"]
    if meta < 1000:
        pytest.skip("full ingest has not run on this database yet")
    assert n > 1000
