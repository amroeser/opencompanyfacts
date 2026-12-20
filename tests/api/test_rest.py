"""Report years, figures of later reports, blank-grouped thousands, joined tables (rows cut from real report pages)."""
from app import verify_figures as vf
from app.financials_pdf import report_year as ry
from app.financials_pdf import textread as tr
from app.routers.financials import _report

COBA_IS = """Gewinn-und-Verlust-Rechnung
Mio. € Notes 1.1.-31.12.2024 1.1.-31.12.2023 Veränd. in %
Zinserträge (9) 21 215 18 263 16,2
Zinsaufwendungen (9) 12 884 9 895 30,2
Zinsüberschuss (9) 8 331 8 368 – 0,4
Risikoergebnis (11) – 743 – 618 20,2
Provisionserträge (12) 4 459 4 116 8,3
Provisionsüberschuss (12) 3 638 3 386 7,4
Sonstiges Ergebnis (17) – 1 011 – 1 055 – 4,1
Verwaltungsaufwendungen (18) 6 244 6 006 4,0
Pflichtbeiträge (19) 283 415 – 31,9
Wertminderungen auf Geschäfts- oder Firmenwerte (20) – – .
Restrukturierungsaufwendungen (21) 3 18 – 82,6
Ergebnis vor Steuern 3 833 3 403 12,7
Steuern vom Einkommen und vom Ertrag (22) 989 1 188 – 16,8
Konzernergebnis 2 845 2 214 28,5
Provisionen 4 459 4 116 8,3
Summe Erträge 11 106 10 461 6,2
"""


def test_blank_grouped_thousands():
    assert tr.spaced_thousands(COBA_IS)
    assert tr.regroup(["554", "646", "517", "166", "7,2"], 3) == ["554646", "517166", "7,2"]
    assert tr.regroup(["1", "393", "354", "–"], 3) == ["1393", "354", "–"]
    assert tr.regroup(["1", "252", "1", "252", "–"], 3) == ["1252", "1252", "–"]


def test_bank_income_needs_the_printed_total():
    md = "Erträge vor Risikoergebnis 6 135 4 973 – 2 11 106\nErträge vor Risikoergebnis 5 369 4 486 606 10 461\n"
    got = tr.read_pages({389: COBA_IS}, 2024, "IS", None, md)
    assert got["revenue"][0] == 11106e6 and got["net_income"][0] == 2845e6
    assert tr.read_pages({389: COBA_IS}, 2024, "IS", None, md, prior=True)["net_income"][0] == 2214e6
    assert "revenue" not in tr.read_pages({389: COBA_IS}, 2024, "IS", None, "")


def test_a_table_joined_into_one_line():
    line = ("in Mio € Anhang (Anmerkung) 2023 2022 angepasst¹ 2022 bisher Umsatz 4 22.299 21.532 40.840 Umsatzkosten -17.241 -16.129 -30.531 "
            "Bruttoergebnis vom Umsatz 5.058 5.403 10.309 Operatives Ergebnis (EBIT) 1.143 1.812 3.321 Ergebnis vor Ertragsteuern 715 1.597 2.814 "
            "Ertragsteuern 11 -477 -375 -697 Ergebnis aus dekonsolidierten Aktivitäten der FMC -1.938 895 n.a. "
            "Nicht beherrschende Anteile am Ergebnis aus dekonsolidierten Aktivitäten -991 677 n.a. "
            "Konzernergebnis (Ergebnis, das auf die Anteilseigner entfällt) -947 218 n.a. Ergebnis nach Ertragsteuern -1.700 2.117 2.117 "
            "Nicht beherrschende Anteile am Ergebnis nach Ertragsteuern -1.106 745 745 "
            "Konzernergebnis (Ergebnis, das auf die Anteilseigner entfällt) -594 1.372 1.372")
    got = tr.read_pages({262: "KONZERN-GEWINN- UND VERLUSTRECHNUNG\n" + line}, 2023, "IS", None)
    assert got["revenue"][0] == 22299e6 and got["net_income"][0] == -1700e6


ZALANDO = """Konzernbilanz
IN MIO. EUR Anhang 31.12.2021 31.12.2020
Langfristige Vermögenswerte 2.000,0 1.900,0
Kurzfristige Vermögenswerte 4.897,0 4.594,8
Bilanzsumme 6.897,0 6.494,8
Eigenkapital
Gezeichnetes Kapital 258,7 253,1
Kapitalrücklage 1.285,9 1.428,9
Sonstige Rücklagen –36,8 –7,3
Gewinnrücklagen 711,1 476,6
Eigenkapital der Aktionär*innen der ZALANDO SE 2.219,0 2.151,3
Nicht beherrschende Anteile –0,2 –0,2
(20.) 2.218,8 2.151,1
Langfristige Schulden 1.580,7 1.404,2
Kurzfristige Schulden 3.097,5 2.939,5
Bilanzsumme 6.897,0 6.494,8
"""


def test_the_owners_part_is_not_total_equity_however_close():
    assert tr.read_pages({155: ZALANDO}, 2021, "BS", None)["total_equity"][0] == 2218.8e6
    md = "<!-- page 155 -->\n" + ZALANDO
    assert vf.check(md, "total_equity", 2218.8e6, 2021, 155)["result"] == "confirmed"
    assert vf.check(md, "total_equity", 2219.0e6, 2021, 155)["result"] != "confirmed"


def test_prior_year_and_change_are_not_read_as_two_years():
    page = ("Consolidated balance sheet\nNotes 31.12.2024 Prev. year Change\n€m €m €m €m %\nTotal assets 286,515 273,793 12,722 4.6\nA. Equity\n"
            "Issued capital and capital reserve 7,422 7,424 –2 0.0\nRetained earnings 19,137 17,906 1,232 6.9\nOther reserves 397 –286 683 –\n"
            "Company equity holders 5,685 4,606 1,079 23.4\nNon-controlling interests 104 122 –18 –14.4\n32,746 29,772 2,973 10.0\n"
            "Subordinated liabilities 6,321 4,713 1,608 34.1\nTotal equity and liabilities 286,515 273,793 12,722 4.6\n")
    got = tr.read_pages({205: page}, 2024, "BS", None)
    assert got["total_equity"][0] == 32746e6
    lines = tr.page_lines(page, 205, 1)
    assert next(x for x in lines if x.cur == 29772).left


def test_result_names():
    L = lambda lab, full=None: tr.Line(lab, full or lab, 1.0, 1.0, 1, 0)  # noqa: E731
    assert not tr.NOT_RESULT.search(tr.result_label(L("profit for the financial year")))
    assert tr.result_label(L("beherrschenden anteilen", "konzernjahresfehlbetrag/- überschuss vor nicht beherrschenden anteilen")).startswith("konzernjahres")
    assert tr.DISCONTINUED.search("ergebnis aus dekonsolidierten aktivitäten")


def test_rents_among_other_sales_are_not_revenue():
    rows = [tr.Line(x, x, 100.0, 90.0, 1, 0) for x in ("umsätze aus vermietung", "mietergebnis", "umsätze aus verkauf von immobilien")]
    assert tr.rents_are_a_part(rows) and not tr.rents_are_a_part(rows[:2])


def test_report_year():
    text = "31. Dezember 2023 " * 15 + "31. Dezember 2022 " * 16 + "1. Januar 2023 " * 40
    assert ry.year_end(text) == (2023, "12-31")
    assert ry.decide(2021, (2023, "12-31")) == 2023 and ry.decide(None, (2026, "06-30")) == 2026
    assert ry.decide(2024, (2025, "09-30")) is None  # "2024/25": sources count from its start
    assert ry.decide(2023, (2023, "12-31")) is None and ry.year_end("31. Dezember 2023") is None
    assert ry.interim("<!-- page 1 -->\nKWS Group | Semiannual Report Fiscal Year 2020/2021\n") and not ry.interim("<!-- page 1 -->\nAnnual Report 2024\n")


def test_later_report():
    own = "<!-- page 100 -->\nConsolidated income statement\nEUR k 2023 2022\nRevenues 292,434 346,289\nIncome taxes -4,386 -13,506\nNet profit/ loss for the period -4,055 7,249\nEarnings per share 0.07 0.08\n"
    nxt = "<!-- page 180 -->\nKonzern-Gewinn- und Verlustrechnung\nTsd. EUR 2024 2023\nUmsatzerlöse 255.667 292.434\nErtragsteuern -1.031 -4.386\nKonzernjahresüberschuss/ -fehlbetrag 2.379 -15.637\nErgebnis je Aktie 0,15 -0,07\n"
    res = vf.check(own, "net_income", -15637e3, 2023)
    assert res["result"] == "mismatch"
    late = vf.from_later(nxt, "net_income", -15637e3, 180, res, 2024)
    assert late["result"] == "restated" and "-4,055" in late["own_report_prints"][1]
    assert vf.from_later(nxt, "net_income", -15637e3, 180, {"result": "no evidence"}, 2024)["result"] == "later report"
    assert vf.from_later(nxt, "net_income", 99e6, 180, res, 2024) is None


def test_api_names_the_later_report():
    reps = {"a": {"fid": "a", "y": 2024, "title": "Annual Report 2024"}}
    assert _report(reps, "a", 2023) == {"report_year": 2024, "from_later_report": True, "report_title": "Annual Report 2024"}
    assert _report(reps, "a", 2024) == {"report_year": 2024, "from_later_report": False, "report_title": None}
    assert _report(reps, "b", 2024)["from_later_report"] is False


def test_footnotes_stuck_to_numbers():
    page = "<!-- page 199 -->\nKonzernbilanz\nMio EUR 31.12.2023 31.12.2022\nVorräte 10 10\nSumme Aktiva111.707 8.096\nSumme Passiva111.707 8.096\n"
    assert vf.check(page, "total_assets", 11707e6, 2023, 199)["result"] == "confirmed"
    assert vf.check(page, "total_assets", 8096e6, 2023, 199)["result"] != "confirmed"
    assert vf.prints("55.0961", 55096e6)


def test_a_note_far_from_the_statements_is_no_statement():
    found = {"net_income": (107.8e6, 177, ""), "total_assets": (32335.3e6, 130, "")}
    assert set(tr.near_statements(found, {"IS": [127], "BS": [130, 131]})) == {"total_assets"}
    assert set(tr.near_statements({"net_income": (1.0, 120, "")}, None)) == {"net_income"}


def test_a_note_number_is_no_amount_left_of_the_columns():
    row = tr.page_lines("Revenue 5.1 6,018 6,254\nOther income 5.2 1,104 1,125\n", 1, 0)[0]
    assert row.cur == 6018 and not row.left
