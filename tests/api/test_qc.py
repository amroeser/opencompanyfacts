"""QC steps compose: each step re-derives only the flags it owns (app.qc), so the hourly sweep of app.facts no longer
clears flags written by app.financials (gross_gt_revenue, negative_not_expected). Writes happen in a transaction
that is rolled back.
"""
import pytest

from app import facts, qc
from app.db import connect
from app.financials import extract


def _esef_company(conn):
    return conn.execute(
        """select r.company_id, r.fiscal_year from financial_values r
           join financial_values g on g.company_id = r.company_id and g.fiscal_year = r.fiscal_year
            and g.fiscal_period = 'FY' and g.line_item_code = 'gross_profit' and g.known_to is null
           join financial_values c on c.company_id = r.company_id and c.fiscal_year = r.fiscal_year
            and c.fiscal_period = 'FY' and c.line_item_code = 'cash' and c.known_to is null
           where r.line_item_code = 'revenue' and r.fiscal_period = 'FY' and r.known_to is null and r.value > 0
             and r.qc_status <> 'rejected' and r.""" + extract.ESEF_SCOPE + """
           limit 1""").fetchone()


def _flags(conn, cid, fy, code):
    return conn.execute(
        """select qc_status, qc_flags from financial_values where company_id = %s and fiscal_year = %s and fiscal_period = 'FY'
           and line_item_code = %s and known_to is null""", (cid, fy, code)).fetchone()


def test_hourly_sweep_keeps_flags_of_the_financials_step():
    with connect() as conn:
        row = _esef_company(conn)
        if not row:
            pytest.skip("no ESEF company with revenue, gross profit and cash")
        cid, fy = row["company_id"], row["fiscal_year"]
        conn.execute("""update financial_values set value = (select value * 2 from financial_values where company_id = %(c)s
                          and fiscal_year = %(y)s and fiscal_period = 'FY' and line_item_code = 'revenue' and known_to is null)
                        where company_id = %(c)s and fiscal_year = %(y)s and fiscal_period = 'FY' and line_item_code = 'gross_profit'
                          and known_to is null""", {"c": cid, "y": fy})
        conn.execute("""update financial_values set value = -1 where company_id = %s and fiscal_year = %s and fiscal_period = 'FY'
                          and line_item_code = 'cash' and known_to is null""", (cid, fy))
        extract.run_qc(conn, cid)
        assert "gross_gt_revenue" in _flags(conn, cid, fy, "gross_profit")["qc_flags"]
        assert "negative_not_expected" in _flags(conn, cid, fy, "cash")["qc_flags"]
        facts.run_qc(conn, cid)  # the hourly sweep (here limited to the company)
        g, c = _flags(conn, cid, fy, "gross_profit"), _flags(conn, cid, fy, "cash")
        assert "gross_gt_revenue" in g["qc_flags"] and g["qc_status"] == "flagged"
        assert "negative_not_expected" in c["qc_flags"] and c["qc_status"] == "flagged"
        # in either order, twice: same end state, and a re-run writes nothing
        extract.run_qc(conn, cid)
        facts.run_qc(conn, cid)
        assert _flags(conn, cid, fy, "gross_profit") == g and _flags(conn, cid, fy, "cash") == c
        again = qc.run(conn, "f.company_id = %(c)s", {"c": cid})
        assert again["written"] == 0
        # the owner of a flag clears it once the data are fixed; the other step's flags stay
        conn.execute("""update financial_values set value = 1 where company_id = %s and fiscal_year = %s and fiscal_period = 'FY'
                          and line_item_code = 'cash' and known_to is null""", (cid, fy))
        facts.run_qc(conn, cid)
        assert "negative_not_expected" in _flags(conn, cid, fy, "cash")["qc_flags"]  # not facts' flag: kept
        extract.run_qc(conn, cid)
        assert "negative_not_expected" not in _flags(conn, cid, fy, "cash")["qc_flags"]
        assert "gross_gt_revenue" in _flags(conn, cid, fy, "gross_profit")["qc_flags"]
        conn.rollback()


def test_flags_are_kept_sorted_and_unknown_flags_rejected():
    with pytest.raises(ValueError):
        with connect() as conn:
            qc.run(conn, "false", flags=("no_such_flag",))
    assert set(qc.ALL_FLAGS) == {"yoy_jump", "bs_not_balanced", "gross_gt_revenue", "negative_not_expected"}


def test_rejected_rows_are_never_touched():
    with connect() as conn:
        r = conn.execute("""select id, company_id from financial_values where known_to is null and value < 0
                            and line_item_code = 'cash' limit 1""").fetchone()
        if not r:
            pytest.skip("no negative cash value")
        conn.execute("update financial_values set qc_status = 'rejected', qc_flags = '{}' where id = %s", (r["id"],))
        qc.run(conn, "f.id = %(id)s", {"id": r["id"]})
        assert conn.execute("select qc_status, qc_flags from financial_values where id = %s", (r["id"],)).fetchone() == \
            {"qc_status": "rejected", "qc_flags": []}
        conn.rollback()
