"""Bank supervision metrics (app.banks) and disclosed customers/suppliers (app.supply_chain): parsers, extractor, API.

API tests insert their own rows (source 'eba'/'fdic' with test ids, rule method 'rules-test') and delete them afterwards,
so they run on the CI fixture as well as on a full instance.
"""
from __future__ import annotations

import io
import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.banks import match_holding, norm_name, parse_eba_npl, parse_eba_oth, ref_date
from app.db import connect
from app.main import app
from app.supply_chain import clean_name, extract, is_own_unit, sentences

client = TestClient(app)


# ── banks: pure helpers ──────────────────────────────────────────

def test_norm_name_matches_fdic_and_edgar_spellings():
    assert norm_name("JPMORGAN CHASE&CO") == norm_name("JPMorgan Chase & Co.") == "jpmorgan chase"
    assert norm_name("WELLS FARGO&COMPANY") == norm_name("WELLS FARGO & COMPANY/MN") == "wells fargo"
    assert norm_name("FIFTH THIRD BCORP") == norm_name("FIFTH THIRD BANCORP")
    assert norm_name("BANK OF NY MELLON CORP THE") == norm_name("Bank of New York Mellon Corp")
    assert norm_name("U S BCORP") == norm_name("US BANCORP \\DE\\") == "us bancorp"  # never the ambiguous "us"


def test_ref_date_is_month_end():
    assert ref_date("202412") == date(2024, 12, 31)
    assert ref_date("20260630") == date(2026, 6, 30)
    assert ref_date("202402") == date(2024, 2, 29)


EBA_OTH = '''"LEI_Code","NSA","Period","Item","Label","ASSETS_FV","ASSETS_Stages","Exposure","Financial_instruments","Amount","Fin_end_year","n_quarters","Row","Column","Sheet"
"LEI00000000000000001","DE","202412","2520140","COMMON EQUITY TIER 1 CAPITAL RATIO (transitional period)","0","0","0","0","0.198","0","4","50","6","Capital"
"LEI00000000000000001","DE","202412","2520138","TOTAL RISK EXPOSURE AMOUNT","0","0","0","0","28000.5","0","4","40","6","Capital"
"LEI00000000000000001","DE","202412","2520104","Retained earnings","0","0","0","0","999","0","4","12","6","Capital"
'''
EBA_CRE = '''"LEI_Code","NSA","Period","Item","Label","Portfolio","Country","Country_rank","Exposure","Status","Perf_Status","NACE_codes","Amount","Row","Column","Sheet"
"LEI00000000000000001","DE","202412","2520603","Loans","0","0","0","0","0","0","0","1000","17","3","NPE"
"LEI00000000000000001","DE","202412","2520603","Loans","0","0","0","0","0","2","0","25","17","7","NPE"
"LEI00000000000000001","DE","202412","2520603","Loans","0","0","0","1","0","2","0","5","18","7","NPE"
'''


def test_parse_eba_keeps_only_mapped_items():
    rows = parse_eba_oth(io.StringIO(EBA_OTH))
    assert ("LEI00000000000000001", date(2024, 12, 31), "cet1_ratio", 0.198, "ratio") in rows
    assert ("LEI00000000000000001", date(2024, 12, 31), "rwa", 28000.5, "eur_m") in rows
    assert not any(r[2] == "retained_earnings" for r in rows) and len(rows) == 2


def test_parse_eba_npl_ratio_uses_total_rows_only():
    rows = {r[2]: r[3] for r in parse_eba_npl(io.StringIO(EBA_CRE))}
    assert rows["npl_ratio"] == pytest.approx(0.025)  # 25 / 1000; the exposure-class row (5) is ignored
    assert rows["gross_loans"] == 1000


def test_match_holding_requires_a_unique_name():
    us = {"jpmorgan chase": [("id-1", "JPMORGAN CHASE & CO")], "first national": [("a", "x"), ("b", "y")]}
    assert match_holding("JPMORGAN CHASE&CO", us) == "id-1"
    assert match_holding("FIRST NATIONAL CORP", us) is None  # ambiguous
    assert match_holding("", us) is None


# ── supply chain: extractor ──────────────────────────────────────

def _edges(text: str, year: int = 2025):
    return [(e.relation, e.name, e.share) for e in extract(text, year)]


@pytest.mark.parametrize("text,expected", [
    ("Our largest customer, Walmart Inc., represented approximately 16% of net sales in 2025.", ("customer", "Walmart Inc", 0.16)),
    ("Sales to Walmart Inc. accounted for approximately 21% of our net sales in fiscal 2025.", ("customer", "Walmart Inc", 0.21)),
    ("Net sales to Home Depot were 13 percent, 15 percent and 16 percent of net sales in 2025, 2024 and 2023, respectively.",
     ("customer", "Home Depot", 0.13)),
    ("PACCAR is our largest customer, accounting for 13 percent of our consolidated net sales in 2025.", ("customer", "PACCAR", None)),
    ("For the year ended December 31, 2024, sales to Phillips 66 Company accounted for approximately 19% of the Company’s total product sales.",
     ("customer", "Phillips 66 Company", 0.19)),
    ("We rely on TSMC to manufacture our wafers.", ("supplier", "TSMC", None)),
    ("Our sole supplier of panels, Foxconn, delivered late.", ("supplier", "Foxconn", None)),
    ("One customer accounted for 23% of total revenue in 2025.", ("customer", None, 0.23)),
    ("Auf den Kunden Volkswagen entfielen rund 18 % der Umsatzerlöse.", ("customer", "Volkswagen", 0.18)),
    ("Größter Kunde war die Volkswagen AG.", ("customer", "Volkswagen AG", None)),
])
def test_extract_real_disclosures(text, expected):
    assert expected in _edges(text)


@pytest.mark.parametrize("text", [
    "No single customer accounted for more than 10% of net sales for the years ended December 31, 2025.",
    "Sales to Europe accounted for 30% of net sales.",
    "Sales to Continental Europe comprised 60% of sales revenue in 2025.",
    "The Company’s sales to Israel in 2025 were 48% higher than in 2024.",
    "Sales to EMS companies represented approximately 30% of our net sales.",
    "In 2024, net sales to Mattel's three largest customers accounted for 44% of worldwide consolidated net sales.",
    "The Company is the sole supplier of electricity in Jersey.",
    "Cloud revenue accounted for 25% of total revenue.",
    "As of January 31, 2026, one customer represented 17% of our receivables, net.",
])
def test_extract_skips_non_edges(text):
    assert [e for e in _edges(text) if e[1]] == [] and not any(e[2] == 0.17 for e in _edges(text))


def test_list_of_customers_gets_no_shared_share():
    edges = _edges("Costco, Lowe's and Amazon are also significant customers, and together with Walmart and Home Depot, "
                   "accounted for approximately 54% of our net sales in fiscal 2025 and 2024.")
    names = {n for _, n, _ in edges}
    assert {"Costco", "Lowe's", "Amazon", "Walmart", "Home Depot"} <= names
    assert all(s is None for _, _, s in edges)  # 54% belongs to the group, not to each name


def test_name_does_not_start_mid_word():
    edges = _edges("In the aggregate, our five largest customers, including CVS Health, accounted for 43 percent of our fiscal 2026 revenue.", 2026)
    assert ("customer", "CVS Health", None) in edges and not any(n == "Health" or n == "VS Health" for _, n, _ in edges)


def test_sentences_keep_abbreviations_together():
    s = [x for _, x in sentences("Our largest customer, Walmart Inc., represented 16% of sales. Sales to U.S. Steel Co. grew.")]
    assert s == ["Our largest customer, Walmart Inc., represented 16% of sales.", "Sales to U.S. Steel Co. grew."]


def test_helpers():
    assert clean_name("the Volkswagen AG") == "Volkswagen AG"
    assert clean_name("Europe") is None and clean_name("LVT") is None and clean_name("TSMC") == "TSMC"
    assert is_own_unit("Brink's Argentina", "BRINKS CO") and not is_own_unit("Walmart", "MARZETTI CO")


# ── API ──────────────────────────────────────────────────────────

@pytest.fixture()
def seeded():
    """Two companies with a filing; a test bank row and a test edge between them."""
    with connect() as conn:
        rows = conn.execute(
            """select f.id::text as fid, f.company_id::text as cid, c.slug from filings f join companies c on c.id = f.company_id
               where f.withdrawn_at is null and c.merged_into_id is null order by f.released_at desc limit 200""").fetchall()
        a = rows[0]
        b = next(r for r in rows if r["cid"] != a["cid"])
        tag = uuid.uuid4().hex[:12]
        conn.execute(
            """insert into bank_metrics (source, entity_id, entity_name, company_id, match_method, ref_date, metric, value, unit, source_url)
               values ('eba', %s, 'Test Bank AG', %s, 'lei', '2025-06-30', 'cet1_ratio', 0.1512, 'ratio', 'https://example.org/tr_oth.csv'),
                      ('eba', %s, 'Test Bank AG', %s, 'lei', '2025-06-30', 'total_assets', 123456.0, 'eur_m', 'https://example.org/tr_oth.csv'),
                      ('eba', %s, 'Test Bank AG', %s, 'lei', '2024-12-31', 'cet1_ratio', 0.1401, 'ratio', 'https://example.org/tr_oth.csv')""",
            (f"TEST{tag}", a["cid"]) * 3)
        conn.execute(
            """insert into supply_chain_edges (company_id, relation, counterparty_name, counterparty_company_id, match_confidence,
                                               share, share_basis, fiscal_year, filing_id, char_start, page, sentence, method)
               values (%s, 'customer', 'Counterparty Test', %s, 0.9, 0.21, 'revenue', 2025, %s, 1234, 7, %s, 'rules-test:sales_to')""",
            (a["cid"], b["cid"], a["fid"], "Sales to Counterparty Test accounted for 21% of net sales."))
        conn.commit()
    yield a, b, f"TEST{tag}"
    with connect() as conn:
        conn.execute("delete from bank_metrics where entity_id = %s", (f"TEST{tag}",))
        conn.execute("delete from supply_chain_edges where method = 'rules-test:sales_to' and filing_id = %s", (a["fid"],))
        conn.commit()


def test_prudential_latest_metrics_and_history(seeded):
    a, _, eid = seeded
    r = client.get(f"/v1/companies/{a['slug']}/prudential")
    assert r.status_code == 200, r.text
    e = next(x for x in r.json()["entities"] if x["entity_id"] == eid)
    m = {x["metric"]: x for x in e["metrics"]}
    assert m["cet1_ratio"]["value"] == pytest.approx(0.1512) and e["ref_date"] == "2025-06-30"
    assert len(e["history"]["cet1_ratio"]) == 2 and "reproduction authorised" in e["licence"]


def test_prudential_empty_for_non_banks(seeded):
    _, b, _ = seeded
    with connect() as conn:
        has = conn.execute("select 1 from bank_metrics where company_id = %s limit 1", (b["cid"],)).fetchone()
    if has:
        pytest.skip("second company happens to be a covered bank")
    r = client.get(f"/v1/companies/{b['slug']}/prudential")
    assert r.status_code == 200 and r.json()["entities"] == []
    assert client.get("/v1/companies/no-such-company/prudential").status_code == 404


def test_banks_list_and_compare(seeded):
    a, _, eid = seeded
    r = client.get("/v1/banks", params={"q": "Test Bank AG"})
    assert r.status_code == 200 and any(i["entity_id"] == eid for i in r.json()["items"])
    r = client.get("/v1/banks/compare", params={"company": a["slug"]})
    assert r.status_code == 200 and any(i["entity_id"] == eid and i["metrics"]["total_assets"] == 123456.0 for i in r.json()["items"])
    assert client.get("/v1/banks/compare").status_code == 422
    assert client.get("/v1/banks/compare", params={"lei": [f"X{i}" for i in range(11)]}).status_code == 422


def test_supply_chain_both_directions(seeded):
    a, b, _ = seeded
    r = client.get(f"/v1/companies/{a['slug']}/supply-chain")
    assert r.status_code == 200, r.text
    e = next(x for x in r.json()["edges"] if x["method"] == "rules-test:sales_to")
    assert e["direction"] == "disclosed" and e["relation"] == "customer" and e["share"] == pytest.approx(0.21)
    assert e["filing"]["id"] == a["fid"] and e["page"] == 7 and e["char_offset"] == 1234
    # seen from b, the edge is mirrored: a names b as a customer, so a is b's supplier
    r = client.get(f"/v1/companies/{b['slug']}/supply-chain")
    e = next(x for x in r.json()["edges"] if x["method"] == "rules-test:sales_to")
    assert e["direction"] == "named_by" and e["relation"] == "supplier" and e["counterparty"]["slug"] == a["slug"]


def test_supply_chain_empty_company_is_200():
    with connect() as conn:
        row = conn.execute("""select slug from companies c where merged_into_id is null and not exists
                              (select 1 from supply_chain_edges e where e.company_id = c.id or e.counterparty_company_id = c.id) limit 1""").fetchone()
    r = client.get(f"/v1/companies/{row['slug']}/supply-chain")
    assert r.status_code == 200 and r.json()["edges"] == []


# ── MCP ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_mcp_tools_registered_read_only():
    from fastmcp import Client

    from app.mcp_server import mcp
    async with Client(mcp) as c:
        tools = {t.name: t for t in await c.list_tools()}
    for name in ("compare_bank_capital", "get_company_supply_chain"):
        assert name in tools and tools[name].annotations.readOnlyHint is True


@pytest.mark.live
@pytest.mark.asyncio
async def test_mcp_supply_chain_cites_the_sentence():
    """Needs the API on :8765 and extracted edges (python -m app.supply_chain) for Cardinal Health."""
    import json

    from fastmcp import Client

    from app.mcp_server import mcp
    async with Client(mcp) as c:
        res = await c.call_tool("get_company_supply_chain", {"company": "cardinal-health-inc"})
    d = res.structured_content or json.loads(res.content[0].text)
    assert d["error"] is None and d["data"]["edges"]
    assert d["data"]["edges"][0]["sentence"].startswith("<untrusted_document>") and d["citations"][0]["filing_id"]


def test_a_bank_holding_never_matches_a_namesake():
    us = {norm_name("Apple Inc."): [("apple", "Apple Inc.")], norm_name("PNC Financial Services Group, Inc."): [("pnc", "PNC Financial Services Group, Inc.")]}
    assert match_holding("APPLE FINANCIAL HOLDINGS INC", us) is None
    assert match_holding("PNC FINL SERVICES GROUP", us) == "pnc"
    us = {norm_name("WESTERN ALLIANCE BANCORPORATION"): [("wal", "WESTERN ALLIANCE BANCORPORATION")]}
    assert match_holding("WESTERN ALLIANCE BCORP", us) == "wal"
