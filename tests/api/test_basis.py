"""One accounting basis per company and year (app.basis) and its neighbours. DB parts roll back."""
from datetime import date

from app import basis
from app.financials.extract import annual_types
from app.financials_pdf import run
from app.financials_pdf.locate import wrong_page
from app.financials_pdf.parse import ParsedPage, page_scale
from app.ingest_edgar import select_values

M = 1e6


def v(x, cur="EUR", scale=M):
    return (x * M, cur, scale)


def test_rounded_tag_is_recognised():
    assert basis.is_rounding_of(1_440_000 * M, 1_435_067 * M)
    assert not basis.is_rounding_of(1_435_067 * M, 1_440_000 * M)
    assert not basis.is_rounding_of(82_285 * M, 80_203 * M)
    assert not basis.is_rounding_of(-1_440_000 * M, 1_435_067 * M)


def test_deutsche_bank_two_bases():
    home = {2025: {"net_income": v(7139), "total_assets": v(1_435_067), "total_equity": v(80_203)},
            2023: {"net_income": v(4892)}, 2018: {"profit_before_tax": v(1330)}}
    sec = {2025: {"total_assets": v(1_440_000), "total_equity": v(82_285)}, 2023: {"net_income": v(6452)},
           2018: {"net_income": v(341), "total_assets": v(1_348_137)}}
    own = {(2025, "net_income"), (2025, "total_assets"), (2025, "total_equity")}
    d = basis.decide(home, sec, own)
    assert d["differ"] and d["barred"] == {2025, 2023} and d["strays"] == {2018}


def test_same_basis_fills_and_restated_comparatives_prove_nothing():
    home = {2025: {"net_income": v(1000), "total_assets": v(5000)}, 2024: {"profit_before_tax": v(1211), "net_income": v(900)}}
    sec = {2025: {"net_income": v(1000.4), "total_assets": v(5000)}, 2024: {"profit_before_tax": v(1490), "net_income": v(900)}}
    d = basis.decide(home, sec, {(2025, "net_income"), (2025, "total_assets")})
    assert not d["differ"] and not d["barred"] and not d["strays"]


def test_other_standard_or_currency_never_mixes():
    home = {2025: {"net_income": v(437, "USD")}}
    assert basis.decide(home, {}, set(), True)["barred"] == {2025}
    assert basis.decide(home, {2025: {"net_income": v(437, "EUR")}}, {(2025, "net_income")})["barred"] == {2025}


def test_sec_only_issuer_is_untouched():
    assert basis.decide({}, {2025: {"net_income": v(7326)}}, set()) == {
        "differ": False, "barred": set(), "strays": set(), "conflict": set()}


def test_exact_tag_beats_rounded_sentence_in_the_same_filing():
    def rec(val):
        return {"val": val, "end": "2025-12-31", "accn": "a-1", "fy": 2025, "fp": "FY", "form": "20-F", "filed": "2026-03-12"}
    for recs in ([rec(1_440_000 * M), rec(1_437_512 * M)], [rec(1_437_512 * M), rec(1_440_000 * M)]):
        chosen, _ = select_values({"facts": {"ifrs-full": {"Assets": {"units": {"EUR": recs}}}}})
        assert chosen[("total_assets", 2025, "FY")]["value"] == 1_437_512 * M


def test_nine_month_reports_are_interim():
    spans = [("a", date(2024, 12, 31), "IR", 366, date(2024, 1, 1)), ("b", date(2024, 9, 30), "AR", 274, date(2024, 1, 1)),
             ("c", date(2025, 9, 30), "AR", 273, date(2025, 1, 1))]
    assert annual_types(spans) == {"a": "AR", "b": "IR", "c": "IR"}
    # a single shortened fiscal year (change of year end) stays an annual report
    assert annual_types([("x", date(2023, 12, 31), "AR", 365, date(2023, 1, 1)), ("y", date(2024, 9, 30), "AR", 274, date(2024, 1, 1))]) == {}


class _Row:
    def __init__(self, label, values, unlabelled=False):
        self.label, self.values, self.unlabelled = label, values, unlabelled


def test_total_equity_row():
    page = type("P", (), {"rows": [_Row("Total shareholders’ equity", [66933.0, 66276.0]), _Row("Noncontrolling interests", [1562.0, 1448.0]),
                                   _Row("Total equity", [80203.0, 79432.0])]})()
    assert run.total_equity_row([page]).values == [80203.0, 79432.0]
    assert run.total_equity_row([type("P", (), {"rows": [_Row("Shareholders’ equity", [92231.0])]})()]) is None
    assert run.near([66933.0], [80203.0]) and not run.near([3.0, 19.0], [54805.0, 48991.0])


def test_wrong_pages():
    assert wrong_page("Bilanz der X AG (Kurzfassung)\nForderungen und sonstige Vermögensgegenstände\nRechnungsabgrenzungsposten")
    assert wrong_page("Überleitung der Konzern-Gewinn- und Verlustrechnung\nIFRS Bereinigungseffekte Operativ")
    assert wrong_page("Konzernbilanz\nSachanlagen\nBilanzgewinn\nRechnungsabgrenzungsposten\nGewinnvortrag") is None
    assert wrong_page("Consolidated balance sheet\nAssets\nInventories") is None


def test_unit_in_eur_1000():
    assert page_scale("Consolidated statement of financial position.\nin EUR 1,000 Notes 31.12.2024") == 1_000
    assert page_scale("in EUR million 2025 2024") == 1_000_000
    assert ParsedPage  # imported for the fixtures above


def test_automatic_codes_do_not_change_the_fingerprint():
    f = {"id": "1", "company_id": "2", "fiscal_year": 2025, "sha256": "a"}
    assert run.fingerprint(f, {}, {"revenue"}) == run.fingerprint(f, {}, {"revenue", "x_some_new_auto_code"})


def test_merge_keeps_the_home_value():
    from app.db import connect
    from app.dedupe import retire_colliding_values

    class Stop(Exception):
        pass

    try:
        with connect() as conn:
            conn.execute("create temp table companies (id text, country_code text)")
            conn.execute("create temp table sec_filing_meta (filing_id uuid)")
            conn.execute("create temp table financial_values (company_id text, line_item_code text, fiscal_year int, fiscal_period text, "
                         "consolidation text, method text, currency text, known_to timestamptz, value int, source_filing_id uuid)")
            conn.execute("insert into companies values ('c', 'DE')")
            sec, home = "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002"
            conn.execute("insert into sec_filing_meta values (%s)", (sec,))
            for c, m, val, f in (("c", "pdf_table", 1, home), ("d", "xbrl", 2, sec)):
                conn.execute("insert into financial_values values (%s,'net_income',2025,'FY','consolidated',%s,'EUR',null,%s,%s)", (c, m, val, f))
            retire_colliding_values(conn, "c", "d")
            assert [r["value"] for r in conn.execute("select value from financial_values where known_to is null")] == [1]
            raise Stop
    except Stop:
        pass
