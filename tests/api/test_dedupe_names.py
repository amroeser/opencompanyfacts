"""Country guard of app.dedupe: the same German company name, nothing looser."""
from app.dedupe import same_foreign_name


def test_only_identical_german_names():
    db = "DEUTSCHE BANK AKTIENGESELLSCHAFT"
    assert same_foreign_name(db, "Deutsche Bank Aktiengesellschaft", "DE")
    assert not same_foreign_name("Merck", "Merck & Co., Inc.", "DE")
    assert not same_foreign_name("Merck", "Merck", "DE")
    assert not same_foreign_name(db, db, "US")


def test_colliding_values_keep_one_current():
    from app.db import connect
    from app.dedupe import retire_colliding_values

    class Stop(Exception):
        pass

    try:
        with connect() as conn:
            conn.execute("create temp table financial_values (company_id text, line_item_code text, fiscal_year int, "
                         "fiscal_period text, consolidation text, method text, currency text, known_to timestamptz, value int, "
                         "source_filing_id uuid)")
            for c, item, m, cur, v in (("c", "a", "pdf_table", "EUR", 1), ("d", "a", "xbrl", "EUR", 2),
                                       ("c", "b", "xbrl", "EUR", 3), ("d", "b", "xbrl", "EUR", 4),
                                       ("c", "e", "pdf_table", "EUR", 5), ("d", "e", "xbrl", "USD", 6)):
                conn.execute("insert into financial_values values (%s,%s,2025,'FY','consolidated',%s,%s,null,%s)", (c, item, m, cur, v))
            retire_colliding_values(conn, "c", "d")
            left = [r["value"] for r in conn.execute("select value from financial_values where known_to is null order by value")]
            assert left == [2, 3, 5]
            raise Stop
    except Stop:
        pass
