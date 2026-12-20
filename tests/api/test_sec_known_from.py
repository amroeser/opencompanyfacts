"""known_from of SEC values is the publication of the source filing (app.ingest_edgar.published, app.sec_known_from)."""
from datetime import datetime, timezone

import pytest

from app import sec_known_from
from app.db import connect
from app.financials_us.mapping import US_MAPPING_VERSION
from app.ingest_edgar import published


def test_published_is_the_acceptance_time():
    acc = datetime(2025, 2, 3, 21, 5, tzinfo=timezone.utc)
    assert published(acc, "2025-02-03") == acc


def test_published_without_acceptance_time_is_the_end_of_the_filing_day():
    got = published(None, "2025-02-03")
    assert got == datetime(2025, 2, 3, 23, 59, 59, tzinfo=timezone.utc)


def test_published_without_any_date_is_now():
    assert abs((published(None, None) - datetime.now(timezone.utc)).total_seconds()) < 60


def test_backfill_moves_known_from_to_the_publication_and_is_idempotent():
    with connect() as conn:
        ids = sec_known_from.companies(conn)
        if not ids:
            pytest.skip("no SEC values in this database")
        ids = ids[:50]
        sec_known_from.fix_batch(conn, ids)
        late = conn.execute(
            """select count(*) n from financial_values v join filings f on f.id = v.source_filing_id
               join sources s on s.id = f.source_id
               where v.company_id = any(%s::uuid[]) and v.mapping_version = %s and v.method = 'xbrl' and s.key = 'sec_edgar'
                 and f.released_at is not null and v.known_from <> f.released_at
                 and (v.known_to is null or f.released_at < v.known_to)""", (ids, US_MAPPING_VERSION)).fetchone()["n"]
        assert late == 0
        early = conn.execute(
            """select count(*) n from financial_values v
               where v.company_id = any(%s::uuid[]) and v.mapping_version = %s and v.method = 'derived'
                 and v.known_from < (select f.released_at from filings f where f.id = v.source_filing_id)""",
            (ids, US_MAPPING_VERSION)).fetchone()["n"]
        assert early == 0  # a derived value is never known before its source filing
        assert sec_known_from.fix_batch(conn, ids) == (0, 0)  # second run: nothing left to change
        conn.rollback()
