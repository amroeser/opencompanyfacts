"""13F VALUE sent in thousands (Baupost, Duquesne showed a $5 bn book as $5 m): found by the price per share against the
other filers of the quarter, at ingest and in stored rows (app.guards)."""
from __future__ import annotations

import io
import zipfile

from app.holdings.load import repair_value_units, unit_factor, value_unit_factors

HEAD = "ACCESSION_NUMBER\tCUSIP\tVALUE\tSSHPRNAMT\tSSHPRNAMTTYPE\tPUTCALL\n"


def _zip(lines: list[str]) -> zipfile.ZipFile:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("INFOTABLE.tsv", HEAD + "".join(lines))
    return zipfile.ZipFile(buf)


def test_unit_factor_only_for_a_thousandth():
    assert unit_factor([0.001, 0.00098, 0.0011]) == 1000
    assert unit_factor([1.0, 0.98, 1.05]) == 1
    assert unit_factor([0.01]) == 1            # a tenth of a decade off is not a unit
    assert unit_factor([1000.0]) == 1          # shares in thousands are not fixed by scaling the value
    assert unit_factor([]) == 1


def test_a_filing_in_thousands_is_scaled_and_dollar_filers_are_not():
    period = "2026-06-30"
    chosen = {f"A{i}": ("000000000" + str(i), period) for i in range(5)}
    lines = []
    for i in range(4):                          # four filers in dollars: AAPL-like at $200, a second at $50
        lines += [f"A{i}\tC1\t{200 * 1000}\t1000\tSH\t\n", f"A{i}\tC2\t{50 * 500}\t500\tSH\t\n"]
    lines += ["A4\tC1\t200\t1000\tSH\t\n", "A4\tC2\t25\t500\tSH\t\n",     # Baupost-style: thousands
              "A4\tC2\t9\t1\tSH\tPut\n"]                                 # options do not vote
    f = value_unit_factors(_zip(lines), chosen)
    assert f == {"A4": 1000}


def test_stored_thousands_are_repaired_with_the_summary():
    from app.db import connect
    with connect() as conn:
        try:
            cid = conn.execute("select id from companies where merged_into_id is null limit 1").fetchone()["id"]
            period = "1999-03-31"
            for i in range(5):
                conn.execute("insert into managers_13f (cik, name) values (%s, %s) on conflict do nothing", (f"T{i:09d}", f"Test {i}"))
            for i in range(4):
                conn.execute("""insert into holdings_13f (manager_cik, period_end, cusip, issuer_name, value_usd, shares, share_type, company_id, accession)
                                values (%s, %s, 'TESTCUSIP', 'X', 200000, 1000, 'SH', %s, %s)""", (f"T{i:09d}", period, cid, f"T-{i}"))
            conn.execute("""insert into holdings_13f (manager_cik, period_end, cusip, issuer_name, value_usd, shares, share_type, company_id, accession)
                            values ('T000000004', %s, 'TESTCUSIP', 'X', 200, 1000, 'SH', %s, 'T-4')""", (period, cid))
            conn.execute("""insert into holdings_13f_summary (company_id, period_end, holders, value_usd, shares) values (%s, %s, 5, 800200, 5000)
                            on conflict (company_id, period_end) do update set value_usd = 800200""", (cid, period))
            assert repair_value_units(conn) >= 1
            assert conn.execute("select value_usd from holdings_13f where accession = 'T-4'").fetchone()["value_usd"] == 200000
            assert conn.execute("select value_usd from holdings_13f_summary where company_id = %s and period_end = %s",
                                (cid, period)).fetchone()["value_usd"] == 1000000
            assert repair_value_units(conn) == 0          # idempotent: repaired filings agree with the consensus
        finally:
            conn.rollback()


def test_manager_names_in_capitals_are_shown_readable():
    from app.db import connect
    from app.routers import market
    with connect() as conn:
        market._FORMS.clear()
        assert market._manager_name(conn, "BAUPOST GROUP LLC/MA").startswith("Baupost Group")
        assert market._manager_name(conn, "Pershing Square Capital Management, L.P.") == "Pershing Square Capital Management, L.P."
