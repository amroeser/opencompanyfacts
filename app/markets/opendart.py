"""Korea: annual business reports (사업보고서) and their K-IFRS statements from OpenDART, the FSS's open API.

    .venv/bin/python -m app.markets opendart [--limit N] [--years N] [--codes 005930,000660]

API (OpenDART 개발가이드): every request carries `crtfc_key` (40-character key, OPENDART_API_KEY).
- `corpCode.xml`: zip with CORPCODE.xml, every filer's 8-digit corp_code, name and 6-digit stock code;
- `company.json?corp_code=`: corporate registration number (jurir_no), English name, fiscal month (acc_mt);
- `list.json?corp_code=&bgn_de=&pblntf_detail_ty=A001`: annual business reports with receipt number and date;
- `fnlttSinglAcntAll.json?corp_code=&bsns_year=&reprt_code=11011&fs_div=CFS|OFS`: every account of the statements,
  with `account_id` (K-IFRS taxonomy, e.g. ifrs-full_Revenue, dart_OperatingIncomeLoss) and three years of amounts.
Status "000" is success, "013" means no data.

Terms (OpenDART 이용약관, checked 2026-11-09): free service with a daily request quota per key (the quota is posted on the
OpenDART site); each user registers a personal key; the FSS holds the copyright of the API service; excessive traffic
can lead to a block. Hence two requests per second at most.

Mapping: account ids with the ifrs-full prefix use the shared IFRS concept map (the same as for ESEF); DART extensions
(dart_…) have their own small map. The statement (sj_div) decides between a profit figure in the income statement and
the same concept in the cash-flow statement.
"""
from __future__ import annotations

import io
import sys
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, timedelta, timezone

from app.db import connect
from app.markets import (Issuer, Throttle, Value, client, finish_filing, gleif_lei, kr_common_isin, missing_key,
                         source_id, store_values, upsert_filing, upsert_issuer)

API = "https://opendart.fss.or.kr/api"
KEY = "OPENDART_API_KEY"
KST = timezone(timedelta(hours=9))
REPORT_ANNUAL = "11011"   # 사업보고서 (annual business report); 11012 half-year, 11013 Q1, 11014 Q3

# Sample: large KOSPI issuers by market value (6-digit KRX stock codes). A starting sample, not an index list.
SAMPLE = {
    "005930": "Samsung Electronics", "000660": "SK hynix", "373220": "LG Energy Solution",
    "207940": "Samsung Biologics", "005380": "Hyundai Motor", "000270": "Kia", "068270": "Celltrion",
    "005490": "POSCO Holdings", "035420": "NAVER", "105560": "KB Financial Group", "055550": "Shinhan Financial Group",
    "006400": "Samsung SDI", "051910": "LG Chem", "035720": "Kakao", "012330": "Hyundai Mobis", "028260": "Samsung C&T",
    "032830": "Samsung Life Insurance", "096770": "SK Innovation", "086790": "Hana Financial Group",
    "066570": "LG Electronics", "017670": "SK Telecom", "033780": "KT&G", "000810": "Samsung Fire & Marine Insurance",
    "329180": "HD Hyundai Heavy Industries", "015760": "Korea Electric Power", "316140": "Woori Financial Group",
    "009150": "Samsung Electro-Mechanics", "034730": "SK Inc.", "003550": "LG Corp.", "012450": "Hanwha Aerospace",
}
DART_MAP = {  # DART extension accounts
    "dart_OperatingIncomeLoss": "operating_income", "dart_TotalSellingGeneralAdministrativeExpenses": "selling_general_admin",
    "dart_CashAndCashEquivalentsAtEndOfPeriodCf": "cash",
}
STATEMENT_OF = {"BS": "BS", "IS": "IS", "CIS": "IS", "CF": "CF", "SCE": "SCE"}


def corp_codes(xml_zip: bytes) -> dict[str, dict]:
    """stock_code -> {corp_code, corp_name, corp_eng_name} for listed filers (CORPCODE.xml in the corpCode.xml zip)."""
    with zipfile.ZipFile(io.BytesIO(xml_zip)) as z:
        root = ET.fromstring(z.read(z.namelist()[0]))
    out = {}
    for e in root.iter("list"):
        stock = (e.findtext("stock_code") or "").strip()
        if stock:
            out[stock] = {"corp_code": (e.findtext("corp_code") or "").strip(),
                          "corp_name": (e.findtext("corp_name") or "").strip(),
                          "corp_eng_name": (e.findtext("corp_eng_name") or "").strip()}
    return out


def _amount(s: str | None) -> float | None:
    s = (s or "").strip().replace(",", "")
    if not s or s == "-":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _statement_maps() -> tuple[dict[str, str], dict[str, str]]:
    """(ifrs-full concept -> line item, line item -> statement) from the shared tables."""
    with connect() as conn:
        concepts = {r["concept"]: r["line_item_code"] for r in conn.execute(
            """select distinct on (concept) concept, line_item_code from concept_mappings
               where taxonomy = 'ifrs-full' order by concept, priority""")}
        statements = {r["code"]: r["statement"] for r in conn.execute("select code, statement from line_item_definitions")}
    return concepts, statements


def rows_to_values(rows: list[dict], fiscal_year: int, fy_month: int, consolidated: bool,
                   concepts: dict[str, str], statements: dict[str, str]) -> list[Value]:
    """fnlttSinglAcntAll rows -> values for the report year (thstrm) and the two comparatives (frmtrm, bfefrmtrm)."""
    out: list[Value] = []
    for r in rows:
        acc = (r.get("account_id") or "").strip()
        code = None
        if acc.startswith("ifrs-full_"):
            code = concepts.get(acc.removeprefix("ifrs-full_"))
        elif acc in DART_MAP:
            code = DART_MAP[acc]
        if not code:
            continue
        sj = STATEMENT_OF.get((r.get("sj_div") or "").strip())
        if statements.get(code) and sj and statements[code] != sj:
            continue  # e.g. ProfitLoss in the cash-flow statement is not the income-statement figure
        for col, back in (("thstrm_amount", 0), ("frmtrm_amount", 1), ("bfefrmtrm_amount", 2)):
            amount = _amount(r.get(col))
            if amount is None:
                continue
            year = fiscal_year - back
            end = _fy_end(year, fy_month)
            out.append(Value(code=code, fiscal_year=year, period_end=end, value=amount,
                             currency=(r.get("currency") or "KRW").strip() or "KRW", standard="ifrs",
                             concept=acc, consolidated=consolidated))
    return out


def _fy_end(year: int, month: int) -> date:
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    return nxt - timedelta(days=1)


class Dart:
    def __init__(self, http, key: str):
        self.http, self.key, self.throttle = http, key, Throttle(2.0)

    def get(self, path: str, **params) -> dict:
        self.throttle.wait()
        r = self.http.get(f"{API}/{path}", params={"crtfc_key": self.key, **params})
        r.raise_for_status()
        body = r.json()
        if body.get("status") not in ("000", "013"):
            raise RuntimeError(f"OpenDART {path}: {body.get('status')} {body.get('message')}")
        return body

    def corp_codes(self) -> dict[str, dict]:
        self.throttle.wait()
        r = self.http.get(f"{API}/corpCode.xml", params={"crtfc_key": self.key})
        r.raise_for_status()
        if not r.content.startswith(b"PK"):
            raise RuntimeError(f"OpenDART corpCode.xml: {r.text[:200]}")
        return corp_codes(r.content)


def ingest_company(conn, http, dart: Dart, stock: str, corp: dict, years: int,
                   concepts: dict[str, str], statements: dict[str, str]) -> dict:
    src = source_id(conn, "kr_opendart")
    info = dart.get("company.json", corp_code=corp["corp_code"])
    fy_month = int(info.get("acc_mt") or 12)
    jurir = (info.get("jurir_no") or "").strip()
    lei = gleif_lei(http, registered_as=jurir or None, country="KR",
                    name=info.get("corp_name_eng") or corp.get("corp_eng_name") or None)
    issuer = Issuer(name=SAMPLE.get(stock) or info.get("corp_name_eng") or corp["corp_name"], country="KR",
                    scheme="dart_corp_code", code=corp["corp_code"], lei=lei, isin=kr_common_isin(stock),
                    ticker=stock, mic="XKRX", extra=(("kr_corporate_number", jurir),) if jurir else (),
                    fiscal_year_end_mmdd=_fy_end(2025, fy_month).strftime("%m%d"))
    cid = upsert_issuer(conn, issuer, src)
    reports = dart.get("list.json", corp_code=corp["corp_code"], pblntf_detail_ty="A001", page_count=100,
                       bgn_de=(date.today() - timedelta(days=366 * years + 120)).strftime("%Y%m%d")).get("list") or []
    total = 0
    for rep in sorted(reports, key=lambda x: x["rcept_dt"]):
        if "[기재정정]" in rep.get("report_nm", "") or "정정" in rep.get("rm", ""):
            continue  # amendments: the original report carries the statements; corrections come later as restatements
        rcept_dt = datetime.strptime(rep["rcept_dt"], "%Y%m%d").replace(tzinfo=KST)
        # "사업보고서 (2024.12)" -> fiscal year of the report
        try:
            fy = int(rep["report_nm"].split("(")[1][:4])
        except (IndexError, ValueError):
            fy = rcept_dt.year - 1
        rows, consolidated = [], True
        for fs_div in ("CFS", "OFS"):
            body = dart.get("fnlttSinglAcntAll.json", corp_code=corp["corp_code"], bsns_year=fy,
                            reprt_code=REPORT_ANNUAL, fs_div=fs_div)
            rows = body.get("list") or []
            if rows:
                consolidated = fs_div == "CFS"
                break
        end = _fy_end(fy, fy_month)
        fid = upsert_filing(conn, company_id=cid, src=src, source_filing_id=rep["rcept_no"],
                            url=f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rep['rcept_no']}",
                            title=f"Annual business report (사업보고서), fiscal year {fy}",
                            released_at=rcept_dt, fiscal_year=fy, period_end=end, form=REPORT_ANNUAL,
                            language="ko", precision="day")
        values = rows_to_values(rows, fy, fy_month, consolidated, concepts, statements)
        n = store_values(conn, company_id=cid, filing_id=fid, values=values, known_from=rcept_dt, own_fiscal_year=fy)
        finish_filing(conn, fid, cid, n, f"OpenDART fnlttSinglAcntAll ({'CFS' if consolidated else 'OFS'}): {n} values")
        conn.commit()
        total += n
    return {"company": issuer.name, "reports": len(reports), "values": total}


def run(limit: int | None = None, years: int = 3, codes: list[str] | None = None) -> dict:
    if missing_key(KEY, "OpenDART (Korea)"):
        return {"skipped": f"no {KEY}"}
    from app.core.source_keys import get_key
    stats = {"companies": 0, "values": 0, "errors": 0}
    concepts, statements = _statement_maps()
    with client() as http, connect() as conn:
        dart = Dart(http, get_key(KEY))
        directory = dart.corp_codes()
        for stock in (codes or list(SAMPLE)):
            corp = directory.get(stock)
            if not corp:
                print(f"  {stock}: not in the OpenDART directory")
                continue
            try:
                res = ingest_company(conn, http, dart, stock, corp, years, concepts, statements)
            except Exception as e:  # noqa: BLE001 - one company must not stop the run
                conn.rollback()
                print(f"  {stock} {corp['corp_name']}: {e}")
                stats["errors"] += 1
                continue
            stats["companies"] += 1
            stats["values"] += res["values"]
            print(f"  {res['company']}: {res['reports']} reports, {res['values']} values")
            if limit and stats["companies"] >= limit:
                break
    return stats


if __name__ == "__main__":
    from app.markets.__main__ import main
    main(["opendart", *sys.argv[1:]])
