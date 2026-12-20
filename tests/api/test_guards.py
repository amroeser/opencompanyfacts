"""Guards against the flaws the report reading test found: at the source (PDF years, names, classes), in the database
(migration 0071), in every printed report and in the nightly run (app.guards, report_audit)."""
from __future__ import annotations

import psycopg
import pytest

from app import guards
from app.financials_pdf.run import plausible_years
from app.oics.__main__ import best_text_rule, vote
from app.people import plausible_name
from app.report_pdf import audit
from app.report_pdf.worker import _reading_test


def test_a_maturity_column_is_not_a_fiscal_year():
    assert plausible_years([2024, 2023], 2024) == [2024, 2023]
    assert plausible_years([2024, 2031, 2035], 2024) == [2024, None, None]       # Dermapharm 2024, page 51
    assert plausible_years([2025, 1990], 2025) == [2025, None]
    assert plausible_years([2031], None) == [2031]                               # no own year: nothing to judge by


def test_headings_are_not_people_but_short_real_names_are():
    for bad in ("Mandate Mandate", "Weitere Mandate", "Remuneration Committee", "Other Information", "Vorstands Klaus Rosenfeld"):
        assert not plausible_name(bad), bad
    for good in ("Li Li", "Chen Chen", "Andreas Klein", "Dr. Kathrin Köhling"):
        assert plausible_name(good), good


def test_neighbour_vote_takes_the_finest_shared_level():
    codes = ["HC.PH.PHA.RXB"] * 3 + ["HC.PH.BIO.CMB"] * 2 + ["IN.EQ.MCH.IMC"] * 3
    assert vote(codes, 5) == "HC.PH"
    assert vote(codes, 6) is None
    assert vote(["TC.IT.ITS.ITC"] * 5, 5) == "TC.IT.ITS.ITC"


def test_a_weak_class_gives_way_to_clear_report_text():
    it = {"oics_code": "TC.IT.ITS.ITC", "min_share": "0.12"}
    lease = {"oics_code": "FI.BK.NBL.LEA", "min_share": "0.2"}
    counts = [(it, 55, 785), (lease, 32, 785)]                 # GFT: 7 % IT-services passages, rule threshold 12 %
    assert best_text_rule(counts) is None
    assert best_text_rule(counts, 0.5)[0] is it                 # half the threshold, and 55 >= 1.5 x 32
    assert best_text_rule([(it, 55, 785), (lease, 40, 785)], 0.5) is None      # a rival below its own threshold still counts


def test_hard_findings_and_the_check_before_printing():
    found = [{"key": "placeholder", "text": "None"}, {"key": "long_sentence", "text": "x"}]
    assert [f["key"] for f in audit.hard(found)] == ["placeholder"]
    page = '<html><body><section class="page text" id="p3"><div class="body"><p>Geschäftsjahr None, Kennzahl net_income.</p></div></section></body></html>'
    r = _reading_test(page, {"language": "de", "company": {"slug": "x"}})
    assert {h["key"] for h in r["hard"]} >= {"placeholder", "raw_code"} and r["score"] > 0


def test_guard_queries_run_and_the_database_refuses_known_flaws():
    from app.db import connect
    with connect() as conn:
        for c in guards.CHECKS:
            assert isinstance(guards.breaches(conn, c), list), c.name
        if not conn.execute("select 1 from pg_constraint where conname = 'filings_title_no_none'").fetchone():
            pytest.skip("migration 0071 not applied")
        f = conn.execute("select id from filings limit 1").fetchone()
        v = conn.execute("select id from financial_values where known_to is null limit 1").fetchone()
        if f:
            with pytest.raises(psycopg.errors.CheckViolation):
                conn.execute("update filings set title = 'Annual report None' where id = %s", (f["id"],))
            conn.rollback()
        if v:
            with pytest.raises(psycopg.errors.CheckViolation):
                conn.execute("update financial_values set fiscal_year = extract(year from created_at)::int + 5 where id = %s", (v["id"],))
            conn.rollback()
