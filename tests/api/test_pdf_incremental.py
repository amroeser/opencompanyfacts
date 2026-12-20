"""Incremental PDF extraction (app.financials_pdf.state): a report is read again only when what its values depend on
changes, or when a value it printed lost its current value (prefer_xbrl interplay). DB parts roll back."""
import pytest

from app.db import connect
from app.financials_pdf import run, segments, state

FILING = {"id": "00000000-0000-0000-0000-000000000001", "company_id": "00000000-0000-0000-0000-000000000002",
          "fiscal_year": 2025, "storage_key": "raw/x/abc.pdf", "sha256": "a" * 64}
CFG = {"IS": [101], "BS": [102, 103], "CF": [104]}


def test_fingerprint_is_stable_and_covers_every_input():
    codes = {"revenue", "total_assets"}
    fp = run.fingerprint(FILING, CFG, codes)
    assert fp == run.fingerprint(dict(FILING), {"CF": [104], "BS": [102, 103], "IS": [101]}, set(codes))
    assert fp != run.fingerprint({**FILING, "sha256": "b" * 64}, CFG, codes)              # another PDF
    assert fp == run.fingerprint({**FILING, "storage_key": "raw/x/abc-copy.pdf"}, CFG, codes)  # same PDF, other name
    assert fp != run.fingerprint(FILING, {**CFG, "BS": [102]}, codes)                     # page map
    assert fp != run.fingerprint(FILING, CFG, codes | {"goodwill"})                       # template grew by a mapped item
    assert fp != run.fingerprint({**FILING, "fiscal_year": 2024}, CFG, codes)             # fiscal year
    seg = {"storage_key": "text/x.md", "fy": 2025, "company_id": FILING["company_id"]}
    assert segments.fingerprint(seg, "a" * 64, 1e9, "EUR") != segments.fingerprint(seg, "a" * 64, 1.1e9, "EUR")  # sum test
    assert segments.fingerprint(seg, "a" * 64, 1e9, "EUR") != segments.fingerprint({**seg, "storage_key": "text/y.md"}, "a" * 64, 1e9, "EUR")


def test_parser_version_follows_the_code(tmp_path):
    f = tmp_path / "parse.py"
    f.write_text("A = 1\n")
    v1 = state.code_version(f)
    f.write_text("A = 2\n")
    assert state.code_version(f) != v1 and len(v1) == 16


def _has_state(conn) -> bool:
    return conn.execute("select to_regclass('pdf_extract_state') is not null as ok").fetchone()["ok"]


def test_gaps_find_printed_values_without_a_current_value():
    with connect() as conn:
        if not _has_state(conn):
            pytest.skip("migration 0056 not applied")
        v = conn.execute("""select source_filing_id, line_item_code, fiscal_year from financial_values
                            where method = 'pdf_table' and known_to is null and fiscal_period = 'FY'
                              and consolidation = 'consolidated' limit 1""").fetchone()
        if not v:
            pytest.skip("no PDF values")
        fid = v["source_filing_id"]
        state.save(conn, fid, "test", "fp", [f"{v['line_item_code']}|{v['fiscal_year']}"])
        assert str(fid) not in state.gaps(conn, "test") and state.load(conn, "test")[str(fid)] == "fp"
        # the value is retired (e.g. by prefer_xbrl) and nothing else is current: a full run would write it again
        conn.execute("""update financial_values set known_to = now() where company_id = (select company_id from filings where id = %s)
                          and line_item_code = %s and fiscal_year = %s and fiscal_period = 'FY' and known_to is null""",
                     (fid, v["line_item_code"], v["fiscal_year"]))
        assert str(fid) in state.gaps(conn, "test")
        conn.rollback()
