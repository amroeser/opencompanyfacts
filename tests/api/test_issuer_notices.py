"""EU issuer notices (app.issuer_notices): MAR Art. 19 managers' transactions and voting-rights notifications.

Parsers are tested on synthetic notices in the layouts the issuers publish (EQS HTML one cell per line, PDF one row per
line, the AFM register exports). No network, no database.

    .venv/bin/python -m pytest tests/api/test_issuer_notices.py -q
"""
from __future__ import annotations

from datetime import date

import pytest

from app.issuer_notices import parse as P

# ── helpers ──────────────────────────────────────────────────────────────────

def test_parse_date_formats():
    assert P.parse_date("09.09.2026; UTC+2") == date(2026, 9, 9)
    assert P.parse_date("2026-11-13") == date(2026, 11, 13)
    assert P.parse_date("01 Sep 2026") == date(2026, 9, 1)
    assert P.parse_date("1. Juni 2026") == date(2026, 6, 1)
    assert P.parse_date("June 02, 2026") == date(2026, 6, 2)
    assert P.parse_date("12/09/2025") == date(2025, 9, 12)  # European notices: day first
    assert P.parse_date("no date here") is None


def test_parse_numbers_and_percentages():
    assert P.parse_num("1.774.226,04") == 1774226.04
    assert P.parse_num("1,774,226.04") == 1774226.04
    assert P.parse_num("259.795.875") == 259795875
    assert P.parse_num("53.612,20 EUR") == 53612.2
    assert P.parse_num("1.000", decimal=",") == 1000
    assert P.parse_pct("2,998 %") == 2.998
    assert P.parse_pct("5.16 %") == 5.16
    assert P.parse_pct("n/a") is None and P.parse_pct("/") is None


# ── managers' transactions ──────────────────────────────────────────────────

DD_DE = """
Meldung und öffentliche Bekanntgabe der Geschäfte von Personen, die Führungsaufgaben wahrnehmen
09.09.2026 / 16:24 CET/CEST
1. Angaben zu den Personen, die Führungsaufgaben wahrnehmen, sowie zu den in enger Beziehung zu ihnen stehenden Personen
a) Name
Titel:
Dr.
Vorname:
Erika
Nachname(n):
Musterfrau
2. Grund der Meldung
a) Position / Status
Position:
Aufsichtsrat
b) Erstmeldung
3. Angaben zum Emittenten, zum Teilnehmer am Markt für Emissionszertifikate, zur Versteigerungsplattform, zum Versteigerer oder zur Auktionsaufsicht
a) Name
Beispiel SE
b) LEI
529900ABCDEFGHIJKL12
4. Angaben zum Geschäft/zu den Geschäften
a) Beschreibung des Finanzinstruments, Art des Instruments, Kennung
Art:
Aktie
ISIN:
DE000A0AAAA1
b) Art des Geschäfts
Kauf
c) Preis(e) und Volumen
Preis(e)
Volumen
74,05 EUR
53.612,20 EUR
74,15 EUR
5.042,20 EUR
d) Aggregierte Informationen
Preis
Aggregiertes Volumen
74,0629 EUR
58.654,4000 EUR
e) Datum des Geschäfts
09.09.2026; UTC+2
f) Ort des Geschäfts
Name:
XETRA
MIC:
XETR
09.09.2026 CET/CEST Die EQS Distributionsservices umfassen gesetzliche Meldepflichten
Sprache: Deutsch
"""

DD_EN_ASSOCIATED = """
1. Details of the person discharging managerial responsibilities / person closely associated
a) Name
Name and legal form: Example Holding GmbH
2. Reason for the notification
a) Position / status
Person closely associated with:
Title: Dr.
First name: Hans
Last name(s): Beispiel
Position: Member of the administrative or supervisory body
b) Initial notification
3. Details of the issuer, emission allowance market participant, auction platform, auctioneer or auction monitor
a) Name
Example AG
b) LEI
529900ABCDEFGHIJKL12
4. Details of the transaction(s)
a) Description of the financial instrument, type of instrument, identification code
Type: Share
ISIN: DE000A0AAAA1
b) Nature of the transaction
Sale
c) Price(s) and volume(s)
Price(s) Volume(s)
10.50 EUR 1000
d) Aggregated information
Price Aggregated volume
10.5000 EUR 1000
e) Date of the transaction
2026-03-04; UTC+1
f) Place of the transaction
Outside a trading venue
Language: English
"""


def test_dd_german_eqs_layout():
    [t] = P.parse_dd(DD_DE)
    assert t["person_name"] == "Dr. Erika Musterfrau" and t["position"] == "Aufsichtsrat"
    assert t["issuer_lei"] == "529900ABCDEFGHIJKL12" and t["isin"] == "DE000A0AAAA1"
    assert t["nature"] == "Kauf" and t["code"] == "P" and t["acquired_disposed"] == "A"
    assert t["price"] == pytest.approx(74.0629) and t["value"] == pytest.approx(58654.4) and t["currency"] == "EUR"
    assert t["shares"] == 792  # volume in EUR / price
    assert t["transaction_date"] == date(2026, 9, 9)
    assert t["venue"] == "XETRA (XETR)" and not t["is_derivative"]


def test_dd_english_closely_associated_legal_person_with_share_volume():
    [t] = P.parse_dd(DD_EN_ASSOCIATED)
    assert t["person_name"] == "Example Holding GmbH"
    assert t["closely_associated_with"] == "Dr. Hans Beispiel"
    assert P.relationship(t) == "Closely associated with Dr. Hans Beispiel (Member of the administrative or supervisory body)"
    assert t["code"] == "S" and t["acquired_disposed"] == "D"
    assert t["shares"] == 1000 and t["price"] == 10.5 and t["value"] == 10500
    assert t["transaction_date"] == date(2026, 3, 4) and t["venue"] == "Outside a trading venue"


def test_dd_same_notice_in_two_languages_has_one_key():
    de = P.parse_dd(DD_DE)[0]
    en = dict(de, nature="Purchase", position="Supervisory board")
    assert P.dd_key("c1", de) == P.dd_key("c1", en)
    assert P.dd_key("c1", de) != P.dd_key("c2", de)


def test_dd_fragment_without_transaction_gives_no_row():
    # the AFM PDF form has the same section titles but a table layout: no row rather than a wrong one
    text = ("1. Details of the person discharging managerial responsibilities (PDMR)/person closely associated "
            "Name of the PDMR [3]Jane Doe 2. Reason for Notification CEO 3.Details of the issuer Entity Name [6]X N.V. "
            "4.Details of the transaction(s) Nr. Financial Instrument [8] 1 Performance stock unit NL0000000001 Acquisition")
    assert P.parse_dd(text) == []


@pytest.mark.parametrize("nature,code,ad", [("Kauf", "P", "A"), ("Verkauf", "S", "D"), ("Sale", "S", "D"),
                                            ("Zuteilung von Aktien", "A", "A"), ("Exercise of options", "M", None),
                                            ("Schenkung", "G", "D"), ("Verpfändung von Aktien", "J", None),
                                            ("Zeichnung", "J", "A"), ("Koop", "P", "A"), ("Something else", "J", None)])
def test_nature_codes(nature, code, ad):
    assert P.nature_code(nature) == (code, ad)


# ── voting-rights notifications ─────────────────────────────────────────────

VR_EN_HTML = """
Notification of Major Holdings
1. Details of issuer
Name:
Example AG
Street:
Musterstraße 1
Postal code:
69120
City:
Heidelberg
Germany
Legal Entity Identifier (LEI):
529900ABCDEFGHIJKL12
2. Reason for notification
X
Acquisition/disposal of shares with voting rights
3. Details of person subject to the notification obligation
Legal entity: Example Capital, Inc.
City of registered office, country: Wilmington, Delaware, United States of America (USA)
4. Names of shareholder(s)
holding directly 3% or more voting rights, if different from 3.
5. Date on which threshold was crossed or reached:
01 Sep 2026
6. Total positions
% of voting rights attached to shares (total of 7.a.)
% of voting rights through instruments (total of 7.b.1 + 7.b.2)
Total of both in % (7.a. + 7.b.)
Total number of voting rights pursuant to Sec. 41 WpHG
New
5.16 %
0.06 %
5.22 %
176365065
Previous notification
4.92 %
0.10 %
5.02 %
/
7. Details on total positions
a. Voting rights attached to shares (Sec. 33, 34 WpHG)
"""

VR_DE_PDF = """
Betreff: Example AG: Veröffentlichung gemäß § 40 Abs. 1 WpHG mit dem Ziel der europaweiten Verbreitung
Angaben zum Emittenten
Name: Example Aktiengesellschaft
Straße, Hausnr.: Musterstraße 1 - 9
Legal Entity Identifier (LEI): 529900ABCDEFGHIJKL12
Grund der Mitteilung: Erwerb bzw. Veräußerung von Aktien mit Stimmrechten
Angaben zum Mitteilungspflichtigen: Example Financial Services Company
.
Boston, Massachusetts
.
Vereinigte Staaten von Amerika
Namen der Aktionäre:
Datum der Schwellenberührung: 2026-11-13
Gesamtstimmrechtsanteile
Anteil Stimmrechte Anteil Instrumente Summe Anteile Gesamtzahl der
zu den Stimmrechtsbeständen a.) zu den Stimmrechtsbeständen b.1.+b.2.) zu den Stimmrechtsbeständen a. + b.) nach § 41 WpHG
Neu 2,96 % 0,00 % 2,96 % 238000000
Letzte Mitteilung 3,00071 % 0 % 3,00071 %
Einzelheiten zu den Stimmrechtsbeständen
"""

VR_EN_PDF_UNLABELLED = """
Notification of Major Holdings
1. Details of issuer (name, address)
Name Example AG & Co. KGaA
Legal Entity Identifier (LEI) 529900ABCDEFGHIJKL12
3. Details of person subject to the notification obligation
Natural person
First name Surname Date of birth
Legal entity
Name including legal form (entity) City of registered office Country
Example Capital, Inc. Wilmington, Delaware United States of America (the)
4. Name(s) of shareholder(s) holding directly 3% or more voting rights, if different from 3.
5. Date on which threshold was crossed or reached
12/09/2025
6. Total positions
New 2,998 % 0,03 % 3,03 % 259.795.875
Previous 3,01 % 0,03 % 3,04 % -
notification
7. Details on total positions
"""

VR_DE_NATURAL_PERSON = """
Stimmrechtsmitteilung
1. Angaben zum Emittenten
Name: Example SE
Legal Entity Identifier (LEI): 529900ABCDEFGHIJKL12
3. Angaben zum Mitteilungspflichtigen
Natürliche Person (Vorname, Nachname): Herr Max Mustermann, 10.01.1942
Registrierter Sitz und Staat:
4. Namen der Aktionäre
5. Datum der Schwellenberührung:
08.11.2017
6. Gesamtstimmrechtsanteile
neu 10,02 % 0,00 % 10,02 % 153125000
letzte Mitteilung 9,98 % 0,00 % 9,98 % /
7. Einzelheiten zu den Stimmrechtsbeständen
"""


def test_vr_english_eqs_layout():
    [r] = P.parse_vr(VR_EN_HTML)
    assert r["holder_name"] == "Example Capital, Inc."
    assert r["holder_seat"] == "Wilmington, Delaware, United States of America (USA)"
    assert r["issuer_lei"] == "529900ABCDEFGHIJKL12" and r["issuer_name"] == "Example AG"
    assert r["threshold_date"] == date(2026, 9, 1)
    assert (r["voting_rights_pct"], r["instruments_pct"], r["total_pct"]) == (5.16, 0.06, 5.22)
    assert r["total_voting_rights"] == 176365065 and r["previous_total_pct"] == 5.02
    P.with_threshold(r)
    assert (r["threshold_crossed"], r["direction"]) == (5.0, "up")


def test_vr_german_pdf_rows():
    [r] = P.parse_vr(VR_DE_PDF)
    assert r["holder_name"] == "Example Financial Services Company"
    assert r["holder_seat"].startswith("Boston, Massachusetts")
    assert r["threshold_date"] == date(2026, 11, 13)
    assert r["total_pct"] == 2.96 and r["previous_total_pct"] == 3.00071 and r["total_voting_rights"] == 238000000
    P.with_threshold(r)
    assert (r["threshold_crossed"], r["direction"]) == (3.0, "down")


def test_vr_unlabelled_pdf_row_splits_name_at_legal_form():
    [r] = P.parse_vr(VR_EN_PDF_UNLABELLED)
    assert r["holder_name"] == "Example Capital, Inc."
    assert r["holder_seat"].startswith("Wilmington")
    assert r["threshold_date"] == date(2025, 9, 12)
    assert (r["voting_rights_pct"], r["total_pct"], r["previous_total_pct"]) == (2.998, 3.03, 3.04)
    assert r["total_voting_rights"] == 259795875


def test_vr_natural_person_without_birth_date():
    [r] = P.parse_vr(VR_DE_NATURAL_PERSON)
    assert r["holder_name"] == "Max Mustermann"  # no title, no date of birth
    assert r["holder_seat"] is None
    assert P.with_threshold(r)["threshold_crossed"] == 10.0


def test_vr_key_ignores_language():
    a = P.parse_vr(VR_EN_HTML)[0]
    b = dict(a, holder_seat="Wilmington, Delaware, Vereinigte Staaten von Amerika")
    assert P.vr_key("c", a) == P.vr_key("c", b)


def test_crossed_threshold():
    th = P.THRESHOLDS["WpHG"]
    assert P.crossed_threshold(5.22, 4.9, th) == (5.0, "up")
    assert P.crossed_threshold(2.9, 5.1, th) == (3.0, "down")  # fell through 5 and 3: the lowest one counts
    assert P.crossed_threshold(11.0, 9.0, th) == (10.0, "up")
    assert P.crossed_threshold(5.3, 5.1, th) == (None, "up")
    assert P.crossed_threshold(4.0, None, th) == (3.0, "up")
    assert P.crossed_threshold(None, 3.0, th) == (None, None)


def test_not_a_notice():
    assert P.parse_vr("Voting rights at the AGM: 99.1 % of the votes cast approved the dividend.") == []
    assert P.parse_dd("Directors' dealings: no notifications were received in fiscal year 2025.") == []


# ── finding the pages ────────────────────────────────────────────────────────

HOME = "https://www.example.com/"
HOME_HTML = """
<nav><a href="/en/investors">Investors</a><a href="https://twitter.com/share?u=x">Voting rights</a>
<a href="/en/investors/ir-news/managers-transactions/">Managers&#039; Transactions</a>
<a href="/de/investoren/stimmrechtsmitteilungen">Stimmrechtsmitteilungen</a>
<a href="https://other.example.org/voting-rights">Voting rights elsewhere</a>
<a href="/files/closed-periods-managers-transactions.pdf">Closed periods</a></nav>
"""


def test_listing_candidates_same_site_only():
    found = P.listing_candidates(HOME_HTML, HOME, HOME)
    assert found["dd"] == ["https://www.example.com/en/investors/ir-news/managers-transactions/"]
    assert found["vr"] == ["https://www.example.com/de/investoren/stimmrechtsmitteilungen"]
    assert P.ir_pages(HOME_HTML, HOME, HOME)[0] == "https://www.example.com/en/investors"  # landing page first


def test_doc_links_detail_pages_and_pdfs():
    base = "https://www.example.com/en/investors/voting-rights/"
    html = """
    <a href="/en/investors/voting-rights/">Voting rights</a>
    <a href="/de/investoren/stimmrechte/">DE</a>
    <a href="/en/investors/voting-rights/detail/123/">Read the announcement</a>
    <a href="/en/node/524852">To the report</a>
    <a href="/files/2026-11-19-voting-rights-notification.pdf">Release in accordance with sec. 40 para. 1 WpHG</a>
    <a href="/files/annual-report-2025.pdf">Annual report</a>
    <a href="/en/investors/voting-rights/?year=2024">2024</a>
    <a href="/en/contact">Contact</a>
    """
    docs = P.doc_links(html, base, "vr", nav={"https://www.example.com/en/contact"}, listings={base})
    assert docs == ["https://www.example.com/en/investors/voting-rights/detail/123/", "https://www.example.com/en/node/524852",
                    "https://www.example.com/files/2026-11-19-voting-rights-notification.pdf"]


def test_site_and_same_site():
    assert P.site("https://investor-relations.db.com/x") == "db.com"
    assert P.site("https://www.example.co.uk/") == "example.co.uk"
    assert P.same_site("https://ir.example.com/a", "https://www.example.com/")


# ── AFM registers ────────────────────────────────────────────────────────────

AFM_XML = b"""<register name="transacties-leidinggevenden-mar19-"><vermelding><meldingid>20261125ABC</meldingid>
<transactiedatum>11/25/2026 12:00:00 AM</transactiedatum><uitgevendeinstelling>Example N.V.</uitgevendeinstelling>
<meldingsplichtige>Doe J.</meldingsplichtige><meldingsplichtigeachternaam>Doe</meldingsplichtigeachternaam>
<nauwgelieerdaan></nauwgelieerdaan><functie>CFO</functie><lei>7245000ABCDEFGHIJK12</lei>
<vermelding>Example N.V. - Doe J. - </vermelding></vermelding></register>"""

AFM_DETAIL = """<main><h1>Doe J.</h1> Transactions <table><tr><th>Instrument type</th><th>ISIN</th><th>Transaction category</th>
<th>Transaction type</th><th>Stock option program</th><th>Trading place</th><th>Price</th><th>Quantity</th><th>Unit</th></tr>
<tr><td>Instrument type</td><td>Gewoon aandeel</td><td>ISIN</td><td>NL0000000001</td><td>Transaction category</td><td>Vervreemding</td>
<td>Transaction type</td><td>Verkoop</td><td>Stock option program</td><td>Nee</td><td>Trading place</td><td>EURONEXT - EURONEXT AMSTERDAM</td>
<td>Price</td><td>1.063,57</td><td>Quantity</td><td>37,00</td><td>Unit</td><td>EUR</td></tr>
<tr><td>Instrument type</td><td>Optie</td><td>ISIN</td><td></td><td>Transaction category</td><td>Verwerving</td>
<td>Transaction type</td><td>Toekenning</td><td>Stock option program</td><td>Ja</td><td>Trading place</td><td>OTC</td>
<td>Price</td><td>0,00</td><td>Quantity</td><td>1.000,00</td><td>Unit</td><td>EUR</td></tr></table>
Aggregated information Instrument type ISIN ...</main>"""

AFM_CSV = (
    '"Datum meldingsplicht";"Uitgevende instelling";"Meldingsplichtige";"Kvk-nr";"Plaats";"Soort aandeel";"Kapitaalbelang";'
    '"Stemrecht";"Wijze van beschikken";"Aantal aandelen";"Aantal stemmen";"Aantal equivalente aandelen";"Soort aandeel ENG";'
    '"Toelichting";"Soort aandeel procentuele verdeling";"Totale deelneming";"Rechtstreeks reëel";"Rechtstreeks potentieel";'
    '"Middellijk reëel";"Middellijk potentieel";"Totaal kapitaalbelang";"Rechtstreeks";"Middellijk"\r\n'
    '"2026-11-27 00:00:00";"Example SE";"Big Holder Inc.";"1";"Leiden";"Gewoon aandeel";"Reëel";"Reëel";"Middellijk";"0";"9458";"";'
    '"Ordinary share";"";"Kapitaalbelang";"5,45 %";"0,00 %";"0,00 %";"5,11 %";"0,34 %";"";"";""\r\n'
    '"2026-11-27 00:00:00";"Example SE";"Big Holder Inc.";"1";"Leiden";"Gewoon aandeel";"Reëel";"Reëel";"Middellijk";"0";"9458";"";'
    '"Ordinary share";"";"Stemrecht";"6,27 %";"0,00 %";"0,00 %";"5,82 %";"0,45 %";"";"";""\r\n'
    '"2026-01-05 00:00:00";"Example SE";"Big Holder Inc.";"1";"Leiden";"Gewoon aandeel";"Reëel";"Reëel";"Middellijk";"0";"9";"";'
    '"Ordinary share";"";"Stemrecht";"4,90 %";"0,00 %";"0,00 %";"4,50 %";"0,40 %";"";"";""\r\n'
    '"1999-01-05 00:00:00";"Old N.V.";"Someone";"";"";"";"";"";"";"";"";"";"";"";"";"";"";"";"";"";"";"";""\r\n')


def test_afm_mar19_export():
    [n] = P.afm_mar19_xml(AFM_XML)
    assert n == {"id": "20261125ABC", "transaction_date": date(2026, 11, 25), "issuer_name": "Example N.V.", "person_name": "Doe J.",
                 "closely_associated_with": None, "position": "CFO", "issuer_lei": "7245000ABCDEFGHIJK12"}


def test_afm_mar19_detail_rows_skip_header():
    rows = P.afm_mar19_detail(AFM_DETAIL)
    assert len(rows) == 2
    a, b = rows
    assert a["instrument"] == "Gewoon aandeel" and a["isin"] == "NL0000000001" and a["venue"] == "EURONEXT - EURONEXT AMSTERDAM"
    assert a["code"] == "S" and a["acquired_disposed"] == "D" and a["nature"] == "Verkoop (Vervreemding)"
    assert a["price"] == 1063.57 and a["shares"] == 37 and a["value"] == pytest.approx(39352.09) and a["currency"] == "EUR"
    assert b["code"] == "A" and b["is_derivative"] and b["shares"] == 1000


def test_afm_substantial_export_and_previous():
    recs = P.with_previous(P.afm_substantial_csv(AFM_CSV))
    assert len(recs) == 2  # pre-2007 rows without percentages are skipped
    new = next(r for r in recs if r["threshold_date"] == date(2026, 11, 27))
    assert (new["total_pct"], new["voting_rights_pct"], new["instruments_pct"], new["capital_pct"]) == (6.27, 5.82, 0.45, 5.45)
    assert new["previous_total_pct"] == 4.9 and new["holder_seat"] == "Leiden"
    assert P.with_threshold(new, "Wft")["threshold_crossed"] == 5.0


# ── API row mapping ──────────────────────────────────────────────────────────

def test_insider_item_eu_row_links_the_notice_not_a_cik():
    from decimal import Decimal

    from app.routers.market import insider_item
    eu = {"regulator": "MAR", "source": "issuer_ir", "source_url": "https://www.example.com/notice/1", "accession": None,
          "source_row": "mar19:abc", "issuer_cik": None, "person_name": "Erika Musterfrau", "relationship": "Aufsichtsrat",
          "form": "MAR Art. 19", "filed_on": date(2026, 9, 9), "transaction_date": date(2026, 9, 9), "transaction_code": "P",
          "security_title": "Aktie", "shares": Decimal("792"), "price": Decimal("74.0629"), "acquired_disposed": "A",
          "shares_after": None, "is_derivative": False, "isin": "DE000A0AAAA1", "currency": "EUR", "volume": Decimal("58654.40"),
          "venue": "XETRA (XETR)", "nature": "Kauf"}
    i = insider_item(eu)
    assert i.filing_url == "https://www.example.com/notice/1" and i.accession == "mar19:abc"
    assert i.value == 58654.4 and i.code_label == "Kauf" and i.regulator == "MAR" and i.currency == "EUR"
    sec = dict(eu, regulator="SEC", source="sec_form345", issuer_cik="0000320193", accession="0000320193-26-000001",
               volume=None, nature=None)
    s = insider_item(sec)
    assert s.filing_url == "https://www.sec.gov/Archives/edgar/data/320193/000032019326000001/0000320193-26-000001-index.htm"
    assert s.code_label == "Open-market purchase" and s.value == pytest.approx(792 * 74.0629)
    old = {k: v for k, v in sec.items() if k not in ("regulator", "source", "source_url", "isin", "currency", "volume", "venue", "nature")}
    assert insider_item(old).regulator == "SEC"  # rows from before migration 0053

def test_known_ir_pages_are_read_when_the_homepage_links_ir_only_by_script(monkeypatch):
    """issuer_notices discovery starts from the IR pages the application knows, not only the homepage's links."""
    import time

    from app.issuer_notices import ir
    pages = {
        "https://www.example.com/": "<html><body><div id='menu' data-src='/menu.json'></div></body></html>",
        "https://www.example.com/en/investors": (
            "<html><body><a href='/en/investors/managers-transactions'>Managers' transactions</a>"
            "<a href='/en/investors/voting-rights-notifications'>Voting rights notifications</a></body></html>"),
    }
    monkeypatch.setattr(ir, "get_html", lambda u: pages.get(u, "<html></html>"))
    monkeypatch.setattr(ir, "sitemap_urls", lambda home: [])
    company = {"homepage_url": "https://www.example.com/", "ir_starts": ["https://www.example.com/en/investors"]}
    res = ir.discover(company, time.monotonic() + 60)
    assert res.status == "found"
    assert {k for k, _, _ in res.listings} == {"dd", "vr"}
    assert ir.discover({"homepage_url": "https://www.example.com/"}, time.monotonic() + 60).status == "none"


def test_ir_starts_from_the_applications_addresses(monkeypatch):
    from app.consensus import discover as cd
    from app.issuer_notices import ir

    class Conn:
        def commit(self):
            pass

        def rollback(self):
            pass
    monkeypatch.setattr(cd, "load_companies", lambda conn: [
        {"company_id": "c1", "homepage_url": "https://www.example.com/",
         "starts": ["https://www.example.com/en/investors", "https://www.example.com", "https://www.example.com/en/careers"]}])
    assert ir.ir_starts(Conn()) == {"c1": ["https://www.example.com/en/investors"]}


# ── managers' transactions listed as a table (static or rendered page) ───────

DD_TABLE_DE = """<table>
<tr><th>Status</th><th>Handelstag/ Handelsplatz</th><th>Vor- und Zuname/Firma</th><th>Wertpapier/ ISIN/WKN</th><th>Geschäftsart</th>
<th>Stückzahl</th><th>Kurs in Euro</th><th>Gesamtvolumen in Euro</th><th>Erläuterungen</th></tr>
<tr><td>Mitglied des Vorstands</td><td>10.11.2026 Außerhalb eines Handelsplatzes</td><td>Tom Alzin</td><td>DBAG-Aktie/ DE000A1TNUT7</td>
<td>Kauf</td><td>1.000</td><td>20,28</td><td>20.277,30</td><td>keine</td></tr>
<tr><td>Mitglied des Aufsichtsrats</td><td>31.8.2026 Xetra</td><td>Erika Muster</td><td>DBAG-Aktie/ DE000A1TNUT7</td>
<td>Verkauf</td><td>2.500</td><td>21,20</td><td>53.000,00</td><td>keine</td></tr>
<tr><td>Mitglied des Vorstands</td><td>19.03.2008 Xetra</td><td>Old Row</td><td>DBAG-Aktie</td><td>Kauf</td><td>10.000</td><td>15,84</td><td>158.400,00</td><td></td></tr>
</table>"""

DD_TABLE_EN = """<table><thead><tr><th>Date</th><th>Name</th><th>Position</th><th>Type</th><th>No of Items</th><th>Price</th><th>Total</th></tr></thead>
<tbody><tr><td>June 15, 2026</td><td>Cord Example</td><td>Member of the Management</td><td>Sale</td><td>120,000</td><td>EUR 4.81</td><td>EUR 576,720.00</td></tr>
<tr><td>May 4, 2026</td><td>Paul Example</td><td>Member of the Management</td><td>Restricted shares granted as bonus</td><td>15,510</td><td>EUR 5.46</td><td>EUR 84,622.81</td></tr>
<tr><td>May 3, 2026</td><td>Misread Row</td><td>Member of the Management</td><td>Purchase</td><td>1,000</td><td>EUR 5.00</td><td>EUR 9,999.00</td></tr>
</tbody></table>"""


def test_dd_table_german_layout():
    rows = P.parse_dd_table(DD_TABLE_DE)
    assert [(r["person_name"], r["transaction_date"]) for r in rows] == [("Tom Alzin", date(2026, 11, 10)), ("Erika Muster", date(2026, 8, 31))]
    a, b = rows
    assert (a["shares"], a["price"], a["value"], a["currency"]) == (1000, 20.28, 20277.30, "EUR")
    assert a["isin"] == "DE000A1TNUT7" and a["venue"] == "Außerhalb eines Handelsplatzes" and a["position"] == "Mitglied des Vorstands"
    assert (a["code"], a["acquired_disposed"]) == ("P", "A") and (b["code"], b["acquired_disposed"]) == ("S", "D")
    assert b["venue"] == "Xetra" and all(r["from_table"] for r in rows)  # the 2008 row (§ 15a WpHG, before MAR) is left out


def test_dd_table_english_layout_and_misread_rows():
    rows = P.parse_dd_table(DD_TABLE_EN)
    assert [r["person_name"] for r in rows] == ["Cord Example", "Paul Example"]  # 1,000 x 5.00 is not 9,999.00: dropped
    assert (rows[0]["shares"], rows[0]["price"], rows[0]["value"]) == (120000, 4.81, 576720.0)
    assert rows[0]["transaction_date"] == date(2026, 6, 15) and rows[0]["venue"] is None
    assert rows[1]["code"] == "A"


def test_dd_table_slash_dates_only_when_the_order_is_clear():
    us = ("<table><tr><th>Name</th><th>Function</th><th>Date and place of transaction</th><th>Type of transaction</th>"
          "<th>Quantity/ nominal</th><th>Share price in €</th><th>Total volume in €</th></tr>"
          "<tr><td>Dr. A Example</td><td>CFO</td><td>09/04/2024 XETRA</td><td>Purchase</td><td>4,000</td><td>20.4975</td><td>81,989.80</td></tr>"
          "<tr><td>Dr. A Example</td><td>CFO</td><td>06/21/2024 XETRA</td><td>Purchase</td><td>6,000</td><td>25.4669</td><td>152,801.50</td></tr></table>")
    rows = P.parse_dd_table(us)
    assert [r["transaction_date"] for r in rows] == [date(2024, 9, 4), date(2024, 6, 21)]  # 06/21: month first
    assert rows[0]["venue"] == "XETRA" and rows[0]["currency"] == "EUR"
    ambiguous = us.replace("06/21/2024", "06/11/2024")
    assert P.parse_dd_table(ambiguous) == []  # 09/04 and 06/11 could be either order: not read


def test_dd_table_header_cells_without_a_row():
    html = ("<table><thead></th> <th>Datum</th><th>Name</th><th>Funktion</th><th>Transaktionsart</th><th>Stückzahl</th>"
            "<th>Kurs/Preis</th><th>Volumen</th></thead><tbody><tr><td>19.06.2026</td><td>Dr. Kristian Example</td>"
            "<td>Aufsichtsrat</td><td>Verkauf</td><td>3.880</td><td>29,17</td><td>113.169,05</td></tr></tbody></table>")
    rows = P.parse_dd_table(html)
    assert [(r["person_name"], r["shares"], r["price"], r["value"], r["acquired_disposed"]) for r in rows] == [
        ("Dr. Kristian Example", 3880, 29.17, 113169.05, "D")]


def test_tables_that_are_not_transaction_lists_are_ignored():
    links_only = ("<table><tr><th>Transaktion</th><th>Datum</th><th>Art des Geschäfts</th><th>Finanzinstrument</th><th>Link</th></tr>"
                  "<tr><td>X AG: Sara Example</td><td>20.11.2026</td><td>Acquisition</td><td>Share</td><td>PDF</td></tr></table>")
    assert P.parse_dd_table(links_only) == []  # no person column, no quantity or volume
    assert P.parse_dd_table("<table><tr><td>Revenue</td><td>2026</td></tr></table>") == []
    volume_only = ("<table><tr><th>Date</th><th>Name</th><th>Type</th><th>Volume in EUR</th></tr>"
                   "<tr><td>25.06.2026</td><td>A Example Chief Executive Officer</td><td>Purchase</td><td>101,000.00</td></tr></table>")
    assert P.parse_dd_table(volume_only) == []  # no quantity: the linked notices are read instead
    assert P.parse_dd_table("") == []


def test_table_rows_of_notices_already_stored_are_not_stored_again():
    from app.issuer_notices import ir

    class Cur:
        def execute(self, sql, params):
            self.params = params
            return self

        def fetchall(self):  # stored earlier from the notice PDF
            return [{"person_name": "Tom  ALZIN", "transaction_date": date(2026, 11, 10), "shares": 1000.0}]

    table = [("https://www.issuer.example/dd", tx) for tx in P.parse_dd_table(DD_TABLE_DE)]
    notice = ("https://www.issuer.example/n.pdf", {"person_name": "Other Person", "transaction_date": date(2026, 1, 2), "shares": 5})
    cur = Cur()
    kept = ir.without_known(cur, "c1", table + [notice])
    assert [tx["person_name"] for _, tx in kept] == ["Erika Muster", "Other Person"]
    assert cur.params == ("c1", ["https://www.issuer.example/dd"])
    assert ir.without_known(None, "c1", [notice]) == [notice]  # no table rows: no query
