"""Filing sections, people and governing bodies, red flags: extractors (pure) and API (dev database or CI fixture)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import people as P
from app import red_flags as R
from app import sections as S
from app.db import connect
from app.main import app

client = TestClient(app, client=("127.0.0.1", 50000))


# ───────────────────────── sections ─────────────────────────

TEN_K = (
    "Table of Contents\n| Item 1. | Business | 1 |\n| Item 1A. | Risk Factors | 5 |\n"
    "PART I\nItem 1.    BusinessThe Company designs phones. " + "x" * 3000 +
    "\nItem 1A.  Risk FactorsThe following risks apply. For details see Item 7 of this Form 10-K. " + "y" * 5000 +
    "\nItem 7. Management’s Discussion and Analysis of Financial Condition and Results of Operations Revenue grew. " + "z" * 4000 +
    "\nItem 8. Financial Statements and Supplementary Data " + "w" * 2000
)


def test_sec_items_skip_table_of_contents_and_cross_references():
    secs = S.sec_items(TEN_K, "10-K")
    assert [s["title"].split(".")[0] for s in secs] == ["Item 1", "Item 1A", "Item 7", "Item 8"]
    rf = next(s for s in secs if s["std_key"] == "risk_factors")
    assert TEN_K[rf["char_start"]:rf["char_end"]].startswith("Item 1A.") and "Item 7. Management" not in TEN_K[rf["char_start"]:rf["char_end"]]
    assert next(s for s in secs if s["std_key"] == "mdna")["title"].startswith("Item 7. Management’s Discussion")


def test_twenty_f_items_map_to_standard_keys():
    text = "Item 3. Key Information " + "a" * 800 + "\nItem 5. Operating and Financial Review and Prospects " + "b" * 800
    keys = {s["std_key"] for s in S.sec_items(text, "20-F")}
    assert {"risk_factors", "mdna"} <= keys


def test_keyword_sections_in_a_german_pdf_text_with_pages():
    text = ("<!-- page 1 -->\nInhalt\nPrognosebericht 45\nRisikobericht 50\n<!-- page 45 -->\n"
            "Prognosebericht\nWir erwarten für 2026 ein Umsatzwachstum. " + "p" * 1500 +
            "\n<!-- page 50 -->\nRisiko- und Chancenbericht\nDie wesentlichen Risiken sind … " + "r" * 1500 +
            "\n<!-- page 80 -->\nVergütungsbericht\n" + "v" * 900)
    secs = S.build(text, None, [])
    by = {s["std_key"]: s for s in secs}
    assert by["outlook"]["page_from"] == 45 and by["risk_factors"]["page_from"] == 50 and by["remuneration"]["page_from"] == 80
    assert all(s["title"] not in ("Prognosebericht 45", "Risikobericht 50") for s in secs), "table-of-contents lines are not headings"
    assert len({s["key"] for s in secs}) == len(secs)


def test_sections_from_chunk_paths():
    chunks = [{"section_path": ["3 Risk factors"], "char_start": 0, "char_end": 100, "page_from": 7},
              {"section_path": ["3 Risk factors", "3.1 Market risks"], "char_start": 100, "char_end": 300, "page_from": 8},
              {"section_path": ["4 Outlook"], "char_start": 300, "char_end": 400, "page_from": 9}]
    secs = S.build("." * 400, None, chunks)
    top = [s for s in secs if s["level"] == 1]
    assert [s["std_key"] for s in top] == ["risk_factors", "outlook"]
    assert top[0]["char_end"] == 300 and top[0]["page_from"] == 7


# ───────────────────────── people ─────────────────────────

def test_people_in_annual_report_text():
    t = ("Dem Vorstand gehörten an: Dr. Roland Busch, Vorsitzender des Vorstands; Ralf P. Thomas (Finanzvorstand). "
         "Board of Management Tim Scharwath, Member of the Board of Management. German Stock Corporation Act, Chief Executive Officer.")
    got = {(h["name"], h["role"]) for h in P.people_in_text(t)}
    assert ("Dr. Roland Busch", "Chief Executive Officer") in got
    assert ("Ralf P. Thomas", "Chief Financial Officer") in got
    assert ("Tim Scharwath", "Member of the management board") in got
    assert not any("Stock" in n for n, _ in got), "a law's name is not a person"


def test_sec_relationship_and_name_order():
    assert P.sec_roles("Director,Officer (Chief Executive Officer)") == [("Director", "board_of_directors"),
                                                                         ("Chief Executive Officer", "executive")]
    assert P.sec_roles("TenPercentOwner") == []
    assert P.display_from_sec("COOK TIMOTHY D") == "Timothy D Cook"
    assert P.person_key("Arthur D. Levinson") == P.person_key("LEVINSON ARTHUR D")


@pytest.fixture
def company():
    with connect() as conn:
        r = conn.execute("select id::text, slug from companies where slug = 'sap-se'").fetchone()
    if not r:
        pytest.skip("company not in this database")
    return r


def test_people_api_merges_sources_and_respects_erasures(company):
    key = "person testperson zz"
    with connect() as conn:
        conn.execute("delete from company_people where person_key like 'person testperson%'")
        conn.execute("delete from people_erasures where person_key like 'person testperson%'")
        P._upsert(conn, [
            (company["id"], key, "Zz Testperson", "Zz Testperson", "Chief Executive Officer", "management_board", None, None,
             "named in the annual report", "annual_report", None, 12, 100, None, 0.6),
            (company["id"], key, "Zz Testperson", "Zz Testperson", "Chief Executive Officer", "executive", None, None,
             "Wikidata", "wikidata", None, None, None, "Q1", 0.9),
        ])
        conn.execute("insert into people_erasures (person_key, company_id, note) values ('person testperson yy', null, 'test')")
        P._upsert(conn, [(company["id"], "person testperson yy", "Yy Testperson", "Yy Testperson", "Director", "board_of_directors",
                          None, None, None, "wikidata", None, None, None, "Q2", 0.9)])
    try:
        d = client.get(f"/v1/companies/{company['slug']}/people").json()
        mine = [p for g in d["groups"] for p in g["people"] if p["name"].endswith("Testperson")]
        assert len(mine) == 1, "one entry per person across sources and bodies"
        assert mine[0]["body"] == "management_board" and {s["kind"] for s in mine[0]["sources"]} == {"annual_report", "wikidata"}
        assert not any(p["name"] == "Yy Testperson" for g in d["groups"] for p in g["people"]), "erased people are not added again"
    finally:
        with connect() as conn:
            conn.execute("delete from company_people where person_key like 'person testperson%'")
            conn.execute("delete from people_erasures where person_key like 'person testperson%'")
            conn.commit()


# ───────────────────────── red flags ─────────────────────────

def test_going_concern_only_when_stated_as_fact():
    assert not R.going_concern_in("These events could raise substantial doubt about our ability to continue as a going concern.")[0]
    assert R.going_concern_in("These conditions raise substantial doubt about the Company’s ability to continue as a going concern.")[0]
    assert R.going_concern_in("Material uncertainty related to going concern\nWe draw attention to Note 2.")[0]
    assert not R.going_concern_in("The auditor evaluates whether a material uncertainty related to going concern exists.")[0]


def test_annual_report_overdue_respects_a_newer_report_without_period_end():
    from datetime import date
    today = date(2026, 12, 1)
    assert R.is_overdue(date(2024, 12, 31), 122, date(2025, 5, 13), today)       # only the 2024 report: overdue
    assert not R.is_overdue(date(2024, 12, 31), 122, date(2026, 3, 25), today)   # 2025 report released (no period end stored)
    assert not R.is_overdue(date(2025, 12, 31), 122, None, today)


def test_auditor_named_in_report():
    assert R.auditor_in("Auditor Name: Ernst & Young LLP Auditor Location: San Jose")[0] == "EY"
    text = "Bestätigungsvermerk des unabhängigen Abschlussprüfers ... KPMG AG Wirtschaftsprüfungsgesellschaft ... KPMG AG"
    assert R.auditor_in(text)[0] == "KPMG"
    assert R.auditor_in("Deloitte once, PwC once")[0] is None, "no firm without a clear majority"


def test_red_flags_run_and_api(company):
    out = R.run([company["id"]], skip_signals=True)
    assert out["signals"] == 0
    d = client.get(f"/v1/companies/{company['slug']}/red-flags").json()
    assert d["note"].startswith("Signals for further reading")
    for f in d["flags"]:
        assert f["rule"] and f["explanation"] and f["severity"] in ("high", "medium", "low")
    s = client.get("/v1/red-flags/screen", params={"severity": "high", "limit": 5})
    assert s.status_code == 200
    j = s.json()
    assert all(any(x["severity"] == "high" for x in i["flags"]) for i in j["items"])
    assert client.get("/v1/red-flags/screen", params={"flag": "not_a_flag"}).status_code == 422


def test_sections_api_for_a_filing_with_text():
    with connect() as conn:
        r = conn.execute("""select f.id::text from filings f join filing_texts ft on ft.filing_id = f.id and ft.is_current
                            join filing_types t on t.id = f.filing_type_id join companies c on c.id = f.company_id
                            where t.code = 'AR' and c.slug = 'apple-inc' order by f.released_at desc limit 1""").fetchone()
    if not r:
        pytest.skip("no annual report with text")
    d = client.get(f"/v1/filings/{r['id']}/sections").json()
    assert d["filing"]["has_text"] and d["sections"]
    keys = [s["key"] for s in d["sections"]]
    assert len(keys) == len(set(keys))
    first = d["sections"][0]
    body = client.get(f"/v1/filings/{r['id']}/sections/{first['key']}", params={"max_chars": 500}).json()
    assert body["citation"]["viewer_url"].startswith(f"/filings/{r['id']}?at=")
    assert len(body["text"]) <= 500
    assert client.get(f"/v1/filings/{r['id']}/sections/no-such-section").status_code == 404
    assert client.get("/v1/filings/not-a-uuid/sections").status_code == 404


@pytest.mark.live  # needs the full 10-K text under data/objects; the CI fixture keeps the first 200 chunks only
def test_apple_10k_has_standard_sections():
    with connect() as conn:
        r = conn.execute("""select f.id::text from filings f join filing_types t on t.id = f.filing_type_id
                            join companies c on c.id = f.company_id where t.code = 'AR' and c.slug = 'apple-inc'
                            order by f.released_at desc limit 1""").fetchone()
    d = client.get(f"/v1/filings/{r['id']}/sections").json()
    assert d["standard"]["risk_factors"] and d["standard"]["mdna"] and d["standard"]["financial_statements"]
    rf = client.get(f"/v1/filings/{r['id']}/sections/risk_factors", params={"max_chars": 2000}).json()
    assert "Risk Factors" in rf["text"][:200]
