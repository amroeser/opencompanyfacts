"""Companies the API tests use, found by LEI.

A company's slug depends on the ingest that created it: the CI fixture (tools/make_fixture.py) holds
"siemens-aktiengesellschaft" and "mercedes-benz-group-ag" (ESEF names), an instance seeded from index lists holds
"siemens" and "mercedes-benz-group". The LEI is the same everywhere, so tests that need a particular company
look it up by LEI instead of hard-coding the fixture's slug.
"""
import pytest

from app.db import connect

SIEMENS = ("W38RGI023J3WT1HWRP32", "siemens-aktiengesellschaft")
MERCEDES = ("529900R27DL06UVNT076", "mercedes-benz-group-ag")


def slug_of(company: tuple[str, str]) -> str:
    """Slug of (lei, fixture slug); skips the test when the instance does not hold the company."""
    lei, fixture_slug = company
    with connect() as conn:
        row = conn.execute(
            """select slug from companies where (lei = %s or slug = %s) and merged_into_id is null
               order by slug = %s desc limit 1""", (lei, fixture_slug, fixture_slug)).fetchone()
    if not row:
        pytest.skip(f"{fixture_slug} (LEI {lei}) is not loaded in this instance")
    return row["slug"]
