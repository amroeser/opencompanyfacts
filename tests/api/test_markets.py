"""Markets beyond EU/US (app.markets): EDINET (Japan), OpenDART (Korea), Companies House (UK).

The register APIs need personal keys, so the parsers are tested with SELF-WRITTEN FIXTURES that follow the formats in
the official documentation (EDINET API specification Version 2, type=5 CSV; OpenDART developer guide,
fnlttSinglAcntAll and corpCode.xml; inline XBRL 1.1). They are not real filings. The storage test writes to the dev
database under the market sources and removes its rows afterwards.
"""
from __future__ import annotations

import io
import uuid
import zipfile
from datetime import date, datetime, timezone

import pytest

from app import markets
from app.db import connect
from app.markets import edinet, opendart, uk

# ---------------------------------------------------------------- identifiers


def test_isin_check_digits():
    assert markets.isin_check_digit("US037833100") == "5"          # Apple, US0378331005
    assert markets.kr_common_isin("005930") == "KR7005930003"      # Samsung Electronics common shares
    assert markets.kr_common_isin("000660") == "KR7000660001"      # SK hynix
    assert markets.kr_common_isin("12345") is None
    assert markets.valid_isin("JP3633400001") and not markets.valid_isin("JP3633400002")


def test_companies_house_number_from_gleif_entity():
    assert uk.company_number({"registeredAt": {"id": "RA000585"}, "registeredAs": "48839"}) == "00048839"
    assert uk.company_number({"registeredAt": {"id": "RA000585"}, "registeredAs": "SC001731"}) == "SC001731"
    assert uk.company_number({"registeredAt": {"id": "RA000999"}, "registeredAs": "48839"}) is None


# ---------------------------------------------------------------- EDINET (fixture in the documented CSV format)

def _edinet_zip(rows: list[list[str]]) -> bytes:
    header = list(edinet.COLUMNS)
    text = "\n".join("\t".join(f'"{c}"' for c in r) for r in [header, *rows])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("XBRL_TO_CSV/jpcrp030000-asr-001_E99999-000_2025-03-31_01_2025-06-20.csv", text.encode("utf-16"))
        z.writestr("XBRL_TO_CSV/jpaud-aar-cn-001_E99999-000_2025-03-31_01_2025-06-20.csv", "".encode("utf-16"))
    return buf.getvalue()


JGAAP_ROWS = [  # element, label, context, relative year, consolidation, period/instant, unit id, unit, value
    ["jppfs_cor:NetSales", "売上高", "CurrentYearDuration", "当期", "連結", "期間", "JPY", "円", "1000000000"],
    ["jppfs_cor:NetSales", "売上高", "Prior1YearDuration", "前期", "連結", "期間", "JPY", "円", "900000000"],
    ["jppfs_cor:NetSales", "売上高", "CurrentYearDuration_NonConsolidatedMember", "当期", "個別", "期間", "JPY", "円", "400000000"],
    ["jppfs_cor:NetSales", "売上高", "CurrentYearDuration_jpcrp030000-asr_E99999-000AutoReportableSegmentMember",
     "当期", "連結", "期間", "JPY", "円", "600000000"],
    ["jppfs_cor:OperatingIncome", "営業利益", "CurrentYearDuration", "当期", "連結", "期間", "JPY", "円", "120000000"],
    ["jppfs_cor:Assets", "資産合計", "CurrentYearInstant", "当期末", "連結", "時点", "JPY", "円", "5000000000"],
    ["jppfs_cor:LiabilitiesAndNetAssets", "負債純資産合計", "CurrentYearInstant", "当期末", "連結", "時点", "JPY", "円", "5000000000"],
    ["jppfs_cor:Goodwill", "のれん", "CurrentYearInstant", "当期末", "連結", "時点", "JPY", "円", "－"],
    ["jpcrp_cor:NetSalesSummaryOfBusinessResults", "売上高", "Prior3YearDuration", "前々々期", "連結", "期間", "JPY", "円", "700000000"],
    ["jpcrp_cor:NetSalesSummaryOfBusinessResults", "売上高", "CurrentYearDuration", "当期", "連結", "期間", "JPY", "円", "999"],
]


def test_edinet_csv_jgaap_mapping_and_contexts():
    rows = edinet.parse_csv_zip(_edinet_zip(JGAAP_ROWS))
    values, standard = edinet.rows_to_values(rows, date(2025, 3, 31))
    assert standard == "local_gaap"
    got: dict = {}
    for v in values:  # first value per key wins, as in store_values
        got.setdefault((v.code, v.fiscal_year, v.consolidated), v.value)
    assert got[("revenue", 2025, True)] == 1_000_000_000
    assert got[("revenue", 2024, True)] == 900_000_000
    assert got[("revenue", 2025, False)] == 400_000_000          # standalone kept apart
    assert got[("revenue", 2022, True)] == 700_000_000           # summary fills an earlier year
    assert ("goodwill", 2025, True) not in got                   # nil value skipped
    assert 600_000_000 not in [v.value for v in values]          # segment context ignored
    # primary statement wins over the summary for the same year: first value per key is the statement's
    first = next(v for v in values if v.code == "revenue" and v.fiscal_year == 2025 and v.consolidated)
    assert first.concept == "jppfs_cor:NetSales"
    assert next(v for v in values if v.code == "total_assets").period_end == date(2025, 3, 31)


def test_edinet_csv_ifrs_filer():
    rows = edinet.parse_csv_zip(_edinet_zip([
        ["jpigp_cor:RevenueIFRS", "売上収益", "CurrentYearDuration", "当期", "連結", "期間", "JPY", "円", "48036704000000"],
        ["jpigp_cor:EquityAttributableToOwnersOfParentIFRS", "親会社の所有者に帰属する持分", "CurrentYearInstant",
         "当期末", "連結", "時点", "JPY", "円", "36878913000000"],
        ["jpigp_cor:BasicEarningsLossPerShareIFRS", "基本的1株当たり当期利益", "CurrentYearDuration", "当期", "連結", "期間",
         "JPYPerShares", "円", "359.56"],
        ["ifrs-full:Revenue", "Revenue", "Prior1YearDuration", "前期", "連結", "期間", "JPY", "円", "45095325000000"],
    ]))
    values, standard = edinet.rows_to_values(rows, date(2025, 3, 31), ifrs_full={"Revenue": "revenue"})
    assert standard == "ifrs"
    got = {(v.code, v.fiscal_year): v for v in values}
    assert got[("revenue", 2025)].value == 48_036_704_000_000
    assert got[("revenue", 2024)].value == 45_095_325_000_000    # ifrs-full element through the shared map
    assert got[("eps_basic", 2025)].value == pytest.approx(359.56) and got[("eps_basic", 2025)].currency == "JPY"


def test_edinet_document_filter():
    docs = [
        {"docID": "S1", "secCode": "72030", "docTypeCode": "120", "ordinanceCode": "010", "csvFlag": "1", "withdrawalStatus": "0"},
        {"docID": "S2", "secCode": "72030", "docTypeCode": "140", "ordinanceCode": "010", "csvFlag": "1", "withdrawalStatus": "0"},
        {"docID": "S3", "secCode": "99990", "docTypeCode": "120", "ordinanceCode": "010", "csvFlag": "1", "withdrawalStatus": "0"},
        {"docID": "S4", "secCode": "72030", "docTypeCode": "120", "ordinanceCode": "010", "csvFlag": "1", "withdrawalStatus": "1"},
    ]
    assert [d["docID"] for d in edinet.annual_reports(docs, {"7203"})] == ["S1"]


# ---------------------------------------------------------------- OpenDART (fixture in the documented JSON/XML format)

def test_opendart_rows_mapping_and_statement_guard():
    rows = [
        {"sj_div": "IS", "account_id": "ifrs-full_Revenue", "thstrm_amount": "300870903000000",
         "frmtrm_amount": "258935494000000", "bfefrmtrm_amount": "302231360000000", "currency": "KRW"},
        {"sj_div": "CIS", "account_id": "dart_OperatingIncomeLoss", "thstrm_amount": "32726000000000", "currency": "KRW"},
        {"sj_div": "IS", "account_id": "ifrs-full_ProfitLoss", "thstrm_amount": "34451000000000", "currency": "KRW"},
        {"sj_div": "CF", "account_id": "ifrs-full_ProfitLoss", "thstrm_amount": "1", "currency": "KRW"},
        {"sj_div": "BS", "account_id": "ifrs-full_Assets", "thstrm_amount": "514531948000000", "frmtrm_amount": "", "currency": "KRW"},
        {"sj_div": "BS", "account_id": "-표준계정코드 미사용-", "thstrm_amount": "5", "currency": "KRW"},
    ]
    concepts = {"Revenue": "revenue", "ProfitLoss": "net_income", "Assets": "total_assets"}
    statements = {"revenue": "IS", "net_income": "IS", "total_assets": "BS", "operating_income": "IS"}
    vals = opendart.rows_to_values(rows, 2024, 12, True, concepts, statements)
    got = {(v.code, v.fiscal_year): v.value for v in vals}
    assert got[("revenue", 2024)] == 300_870_903_000_000 and got[("revenue", 2022)] == 302_231_360_000_000
    assert got[("operating_income", 2024)] == 32_726_000_000_000
    assert got[("net_income", 2024)] == 34_451_000_000_000          # the cash-flow ProfitLoss row is not used
    assert ("total_assets", 2023) not in got                         # empty amount skipped
    assert next(v for v in vals if v.code == "total_assets").period_end == date(2024, 12, 31)


def test_opendart_corp_code_directory():
    xml = ("<result><list><corp_code>00126380</corp_code><corp_name>삼성전자</corp_name>"
           "<corp_eng_name>SAMSUNG ELECTRONICS CO,.LTD</corp_eng_name><stock_code>005930</stock_code>"
           "<modify_date>20250101</modify_date></list><list><corp_code>00000001</corp_code><corp_name>비상장</corp_name>"
           "<stock_code> </stock_code></list></result>").encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("CORPCODE.xml", xml)
    d = opendart.corp_codes(buf.getvalue())
    assert d == {"005930": {"corp_code": "00126380", "corp_name": "삼성전자", "corp_eng_name": "SAMSUNG ELECTRONICS CO,.LTD"}}
    assert opendart._fy_end(2024, 3) == date(2024, 3, 31)


# ---------------------------------------------------------------- inline XBRL (UK accounts)

IXBRL = b"""<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
      xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:ifrs-full="https://xbrl.ifrs.org/taxonomy/2023-03-23/ifrs-full"
      xmlns:core="http://xbrl.frc.org.uk/fr/2023-01-01/core" xmlns:iso4217="http://www.xbrl.org/2003/iso4217"
      xmlns:xbrldi="http://xbrl.org/2006/xbrldi"><body>
<ix:header><ix:resources>
 <xbrli:context id="FY"><xbrli:entity><xbrli:identifier scheme="http://www.companieshouse.gov.uk/">00012345</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:startDate>2024-04-01</xbrli:startDate><xbrli:endDate>2025-03-31</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:context id="END"><xbrli:entity><xbrli:identifier scheme="http://www.companieshouse.gov.uk/">00012345</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:instant>2025-03-31</xbrli:instant></xbrli:period></xbrli:context>
 <xbrli:context id="SEG"><xbrli:entity><xbrli:identifier scheme="http://www.companieshouse.gov.uk/">00012345</xbrli:identifier>
  <xbrli:segment><xbrldi:explicitMember dimension="x:Seg">x:A</xbrldi:explicitMember></xbrli:segment></xbrli:entity>
  <xbrli:period><xbrli:instant>2025-03-31</xbrli:instant></xbrli:period></xbrli:context>
 <xbrli:unit id="GBP"><xbrli:measure>iso4217:GBP</xbrli:measure></xbrli:unit>
</ix:resources></ix:header>
<p>Revenue <ix:nonFraction name="ifrs-full:Revenue" contextRef="FY" unitRef="GBP" decimals="-6" scale="6">1,234</ix:nonFraction></p>
<p>Loss <ix:nonFraction name="core:ProfitLoss" contextRef="FY" unitRef="GBP" decimals="0" sign="-">50</ix:nonFraction></p>
<p>Assets <ix:nonFraction name="ifrs-full:Assets" contextRef="END" unitRef="GBP" decimals="0">9,000</ix:nonFraction></p>
<p>Segment <ix:nonFraction name="ifrs-full:Assets" contextRef="SEG" unitRef="GBP" decimals="0">1</ix:nonFraction></p>
</body></html>"""


def test_parse_ixbrl_plain_contexts_scale_and_sign():
    vals = uk.parse_ixbrl(IXBRL, {"Revenue": "revenue", "Assets": "total_assets"})
    got = {v.code: v for v in vals}
    assert got["revenue"].value == 1_234_000_000 and got["revenue"].currency == "GBP"
    assert got["revenue"].period_start == date(2024, 4, 1) and got["revenue"].fiscal_year == 2025
    assert got["net_income"].value == -50 and got["net_income"].standard == "local_gaap"
    assert got["total_assets"].value == 9000 and len([v for v in vals if v.code == "total_assets"]) == 1


# ---------------------------------------------------------------- storage rules (dev database)

@pytest.fixture
def temp_issuer():
    code = f"E9{uuid.uuid4().hex[:4].upper()}"
    with connect() as conn:
        src = markets.source_id(conn, "jp_edinet")
        cid = markets.upsert_issuer(conn, markets.Issuer(name=f"Test Issuer {code}", country="JP", scheme="edinet_code",
                                                         code=code, ticker=None), src)
        conn.commit()
    yield cid, src
    with connect() as conn:
        conn.execute("delete from financial_values where company_id = %s", (cid,))
        conn.execute("delete from filings where company_id = %s", (cid,))
        conn.execute("delete from companies where id = %s", (cid,))
        conn.commit()


def test_store_values_known_from_qc_and_restatement(temp_issuer):
    cid, src = temp_issuer
    published = datetime(2025, 6, 20, 15, 0, tzinfo=timezone.utc)
    V = markets.Value
    with connect() as conn:
        fid = markets.upsert_filing(conn, company_id=cid, src=src, source_filing_id=f"S{uuid.uuid4().hex[:7]}", url="https://x",
                                    title="t", released_at=published, fiscal_year=2025, period_end=date(2025, 3, 31),
                                    form="030000", language="ja")
        vals = [V("total_assets", 2025, date(2025, 3, 31), 100.0, "JPY", "local_gaap", "a"),
                V("total_equity_and_liabilities", 2025, date(2025, 3, 31), 120.0, "JPY", "local_gaap", "b"),
                V("revenue", 2024, date(2024, 3, 31), 50.0, "JPY", "local_gaap", "c")]
        n = markets.store_values(conn, company_id=cid, filing_id=fid, values=vals, known_from=published, own_fiscal_year=2025)
        markets.finish_filing(conn, fid, cid, n, "test")
        rows = {r["line_item_code"]: r for r in conn.execute(
            "select line_item_code, known_from, qc_status, qc_flags, method from financial_values where company_id = %s and known_to is null",
            (cid,))}
        assert n == 3
        assert rows["total_assets"]["known_from"] == published                 # publication date, not ingest date
        assert rows["total_assets"]["qc_status"] == "flagged" and "bs_not_balanced" in rows["total_assets"]["qc_flags"]
        # a later report restates its own year; a comparative never overwrites
        fid2 = markets.upsert_filing(conn, company_id=cid, src=src, source_filing_id=f"S{uuid.uuid4().hex[:7]}", url="https://x",
                                     title="t2", released_at=datetime(2026, 6, 20, tzinfo=timezone.utc), fiscal_year=2026,
                                     period_end=date(2026, 3, 31), form="030000", language="ja")
        later = datetime(2026, 6, 20, tzinfo=timezone.utc)
        n2 = markets.store_values(conn, company_id=cid, filing_id=fid2, known_from=later, own_fiscal_year=2026,
                                  values=[V("total_assets", 2025, date(2025, 3, 31), 999.0, "JPY", "local_gaap", "a")])
        assert n2 == 0
        assert conn.execute("select status from filings where id = %s", (fid,)).fetchone()["status"] == "completed"
        conn.rollback()


def test_jobs_skip_without_key(monkeypatch):
    monkeypatch.setattr(markets, "get_key", lambda name: None)
    assert edinet.run() == {"skipped": "no EDINET_API_KEY"}
    assert opendart.run() == {"skipped": "no OPENDART_API_KEY"}
    assert uk.accounts() == {"skipped": "no COMPANIES_HOUSE_API_KEY"}


def test_keys_registered_and_worker_job():
    from app.core.source_keys import SPECS
    from app import worker
    for k in ("EDINET_API_KEY", "OPENDART_API_KEY", "COMPANIES_HOUSE_API_KEY"):
        assert k in SPECS and SPECS[k]["help_url"].startswith("https://")
    assert "markets" in worker.JOBS and any(label == "markets" for label, *_ in worker.SCHEDULE)


def test_company_profile_lists_registry_ids():
    from fastapi.testclient import TestClient
    from app.main import app
    with connect() as conn:
        row = conn.execute(
            """select c.slug, ci.value from companies c join company_identifiers ci on ci.company_id = c.id
               where ci.scheme = 'uk_company_number' and c.merged_into_id is null limit 1""").fetchone()
    if not row:
        pytest.skip("no UK company number linked yet (python -m app.markets uk link)")
    r = TestClient(app, client=("203.0.113.240", 40000)).get(f"/v1/companies/{row['slug']}")
    assert r.status_code == 200
    ids = {i["scheme"]: i for i in r.json()["registry_ids"]}
    assert ids["uk_company_number"]["value"] == row["value"]
    assert ids["uk_company_number"]["url"].endswith(f"/company/{row['value']}")
