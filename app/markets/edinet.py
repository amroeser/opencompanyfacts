"""Japan: annual securities reports (有価証券報告書, Yūho) from EDINET, the FSA's disclosure system, via EDINET API v2.

    .venv/bin/python -m app.markets edinet [--limit N] [--days N] [--codes 7203,6758]

API (EDINET API仕様書 Version 2, FSA): `GET /api/v2/documents.json?date=YYYY-MM-DD&type=2&Subscription-Key=…` lists
the documents filed on one day; `GET /api/v2/documents/{docID}?type=5&Subscription-Key=…` returns the XBRL of a
document converted to CSV by EDINET itself (zip of tab-separated UTF-16 files). Every endpoint needs the free
Subscription-Key (EDINET_API_KEY); there is no keyless endpoint.

Terms (EDINET 利用規約, checked 2026-11-09): content may be reused under the Public Data License 1.0 (PDL1.0, compatible
with CC BY 4.0) with the credit "出典：EDINET" and a note when the content was edited; automated access only through
the API, no scraping, no burst traffic. Hence one request per second and the source licence on every filing.

Mapping: the primary statements of J-GAAP filers (jppfs_cor), IFRS filers (jpigp_cor; also ifrs-full elements through
the shared IFRS concept map) and the five-year summary of business results (jpcrp_cor:*SummaryOfBusinessResults) as a
fallback that also fills earlier years. Element names follow the FSA's 勘定科目リスト and 国際会計基準タクソノミ要素リスト;
the version string in MAPPING_VERSION changes whenever the map changes.
"""
from __future__ import annotations

import csv
import io
import sys
import zipfile
from datetime import date, datetime, timedelta, timezone

from app.db import connect
from app.markets import (Issuer, Throttle, Value, client, finish_filing, gleif_lei, missing_key, source_id,
                         store_values, upsert_filing, upsert_issuer)

API = "https://api.edinet-fsa.go.jp/api/v2"
KEY = "EDINET_API_KEY"
JST = timezone(timedelta(hours=9))
DOC_TYPE_ANNUAL = "120"      # 有価証券報告書 (annual securities report); 130 = its amendment
ORDINANCE_DISCLOSURE = "010"  # 企業内容等の開示に関する内閣府令 (company disclosure ordinance; not funds)

# Sample: large Japanese issuers by market value (securities codes as on the TSE), roughly the TOPIX Core 30.
# It is a sample to start coverage, not an index membership list.
SAMPLE = {
    "7203": "Toyota Motor", "6758": "Sony Group", "8306": "Mitsubishi UFJ Financial Group", "6861": "Keyence",
    "9432": "NTT", "9433": "KDDI", "9984": "SoftBank Group", "8035": "Tokyo Electron", "4063": "Shin-Etsu Chemical",
    "6501": "Hitachi", "6098": "Recruit Holdings", "9983": "Fast Retailing", "7974": "Nintendo",
    "4502": "Takeda Pharmaceutical", "6367": "Daikin Industries", "7267": "Honda Motor", "8031": "Mitsui & Co.",
    "8058": "Mitsubishi Corporation", "8001": "ITOCHU", "8316": "Sumitomo Mitsui Financial Group",
    "8411": "Mizuho Financial Group", "8766": "Tokio Marine Holdings", "4661": "Oriental Land",
    "3382": "Seven & i Holdings", "4519": "Chugai Pharmaceutical", "4568": "Daiichi Sankyo", "6981": "Murata Manufacturing",
    "6902": "Denso", "6954": "Fanuc", "2914": "Japan Tobacco",
}

# element -> line item, in priority order within each line item (primary statements first, summary last)
JPPFS = {  # J-GAAP primary statements
    "NetSales": "revenue", "OperatingRevenue1": "revenue", "CostOfSales": "cost_of_sales", "GrossProfit": "gross_profit",
    "SellingGeneralAndAdministrativeExpenses": "selling_general_admin", "OperatingIncome": "operating_income",
    "IncomeBeforeIncomeTaxes": "profit_before_tax", "IncomeTaxes": "income_tax", "ProfitLoss": "net_income",
    "ProfitLossAttributableToOwnersOfParent": "net_income_parent", "Assets": "total_assets",
    "CurrentAssets": "total_current_assets", "NoncurrentAssets": "total_noncurrent_assets", "Liabilities": "total_liabilities",
    "CurrentLiabilities": "total_current_liabilities", "NoncurrentLiabilities": "total_noncurrent_liabilities",
    "NetAssets": "total_equity", "LiabilitiesAndNetAssets": "total_equity_and_liabilities", "Goodwill": "goodwill",
    "CashAndCashEquivalents": "cash", "NetCashProvidedByUsedInOperatingActivities": "operating_cash_flow",
    "NetCashProvidedByUsedInInvestmentActivities": "investing_cash_flow",
    "NetCashProvidedByUsedInFinancingActivities": "financing_cash_flow",
    "DepreciationAndAmortizationOpeCF": "cf_depreciation_amortisation",
}
JPIGP = {  # IFRS filers (EDINET IFRS taxonomy)
    "RevenueIFRS": "revenue", "NetSalesIFRS": "revenue", "OperatingRevenueIFRS": "revenue",
    "CostOfSalesIFRS": "cost_of_sales", "GrossProfitIFRS": "gross_profit",
    "SellingGeneralAndAdministrativeExpensesIFRS": "selling_general_admin", "OperatingProfitLossIFRS": "operating_income",
    "ProfitLossBeforeTaxIFRS": "profit_before_tax", "IncomeTaxExpenseIFRS": "income_tax", "ProfitLossIFRS": "net_income",
    "ProfitLossAttributableToOwnersOfParentIFRS": "net_income_parent", "BasicEarningsLossPerShareIFRS": "eps_basic",
    "AssetsIFRS": "total_assets", "CurrentAssetsIFRS": "total_current_assets", "NonCurrentAssetsIFRS": "total_noncurrent_assets",
    "LiabilitiesIFRS": "total_liabilities", "TotalCurrentLiabilitiesIFRS": "total_current_liabilities",
    "NonCurrentLiabilitiesIFRS": "total_noncurrent_liabilities", "EquityIFRS": "total_equity",
    "EquityAttributableToOwnersOfParentIFRS": "equity_parent", "LiabilitiesAndEquityIFRS": "total_equity_and_liabilities",
    "GoodwillIFRS": "goodwill", "CashAndCashEquivalentsIFRS": "cash",
    "NetCashProvidedByUsedInOperatingActivitiesIFRS": "operating_cash_flow",
    "NetCashProvidedByUsedInInvestingActivitiesIFRS": "investing_cash_flow",
    "NetCashProvidedByUsedInFinancingActivitiesIFRS": "financing_cash_flow",
}
SUMMARY = {  # 主要な経営指標等の推移: five years, used where the statements give nothing
    "NetSalesSummaryOfBusinessResults": "revenue", "RevenueIFRSSummaryOfBusinessResults": "revenue",
    "RevenuesUSGAAPSummaryOfBusinessResults": "revenue",
    "ProfitLossBeforeTaxIFRSSummaryOfBusinessResults": "profit_before_tax",
    "ProfitLossAttributableToOwnersOfParentSummaryOfBusinessResults": "net_income_parent",
    "ProfitLossAttributableToOwnersOfParentIFRSSummaryOfBusinessResults": "net_income_parent",
    "NetIncomeLossAttributableToOwnersOfParentUSGAAPSummaryOfBusinessResults": "net_income_parent",
    "TotalAssetsSummaryOfBusinessResults": "total_assets", "TotalAssetsIFRSSummaryOfBusinessResults": "total_assets",
    "TotalAssetsUSGAAPSummaryOfBusinessResults": "total_assets",
    "NetAssetsSummaryOfBusinessResults": "total_equity",
    "EquityAttributableToOwnersOfParentIFRSSummaryOfBusinessResults": "equity_parent",
    "EquityAttributableToOwnersOfParentUSGAAPSummaryOfBusinessResults": "equity_parent",
    "BasicEarningsLossPerShareSummaryOfBusinessResults": "eps_basic",
    "BasicEarningsLossPerShareIFRSSummaryOfBusinessResults": "eps_basic",
    "NetCashProvidedByUsedInOperatingActivitiesSummaryOfBusinessResults": "operating_cash_flow",
    "CashFlowsFromUsedInOperatingActivitiesIFRSSummaryOfBusinessResults": "operating_cash_flow",
    "NetCashProvidedByUsedInInvestingActivitiesSummaryOfBusinessResults": "investing_cash_flow",
    "CashFlowsFromUsedInInvestingActivitiesIFRSSummaryOfBusinessResults": "investing_cash_flow",
    "NetCashProvidedByUsedInFinancingActivitiesSummaryOfBusinessResults": "financing_cash_flow",
    "CashFlowsFromUsedInFinancingActivitiesIFRSSummaryOfBusinessResults": "financing_cash_flow",
    "CashAndCashEquivalentsSummaryOfBusinessResults": "cash", "CashAndCashEquivalentsIFRSSummaryOfBusinessResults": "cash",
}
# CSV contexts: CurrentYear / Prior{n}Year, Duration or Instant; "_NonConsolidatedMember" marks standalone figures.
YEAR_OFFSET = {"CurrentYear": 0, "Prior1Year": 1, "Prior2Year": 2, "Prior3Year": 3, "Prior4Year": 4}
NIL = {"", "－", "―", "-", "—"}
COLUMNS = ("要素ID", "項目名", "コンテキストID", "相対年度", "連結・個別", "期間・時点", "ユニットID", "単位", "値")


def parse_csv_zip(data: bytes) -> list[dict]:
    """Rows of the main report CSV in the type=5 zip (XBRL_TO_CSV/jpcrp…-asr-….csv): UTF-16, tab-separated, quoted."""
    rows: list[dict] = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".csv") and "jpcrp" in n.lower() and "-asr-" in n.lower()]
        if not names:  # older or unusual packages: take every CSV (audit reports carry no figures and are ignored)
            names = [n for n in z.namelist() if n.lower().endswith(".csv")]
        for name in names:
            text = z.read(name).decode("utf-16")
            reader = csv.DictReader(io.StringIO(text), delimiter="\t")
            rows.extend(dict(r) for r in reader)
    return rows


def _context(ctx: str) -> tuple[int, bool] | None:
    """(years back, consolidated) for the plain statement contexts; None for segment, member or other contexts."""
    base, _, member = ctx.partition("_")
    if member and member != "NonConsolidatedMember":
        return None
    for prefix, back in YEAR_OFFSET.items():
        if base in (prefix + "Duration", prefix + "Instant"):
            return back, not member
    return None


def _ifrs_full_map() -> dict[str, str]:
    """ifrs-full concepts already mapped for ESEF (shared map), for EDINET IFRS filers tagging ifrs-full elements."""
    with connect() as conn:
        rows = conn.execute(
            """select distinct on (concept) concept, line_item_code from concept_mappings
               where taxonomy = 'ifrs-full' order by concept, priority""").fetchall()
    return {r["concept"]: r["line_item_code"] for r in rows}


def rows_to_values(rows: list[dict], period_end: date, ifrs_full: dict[str, str] | None = None) -> tuple[list[Value], str]:
    """Map CSV rows to values for the report year and the comparatives it contains. Returns (values, standard)."""
    elements = {r.get("要素ID", "") for r in rows}
    standard = ("ifrs" if any(e.startswith("jpigp_cor:") for e in elements)
                else "us_gaap" if any("USGAAP" in e for e in elements) else "local_gaap")
    ranked: list[tuple[int, Value]] = []
    for r in rows:
        element = r.get("要素ID", "")
        prefix, _, local = element.partition(":")
        code, rank = None, 9
        if prefix == "jppfs_cor" and local in JPPFS:
            code, rank = JPPFS[local], 0
        elif prefix == "jpigp_cor" and local in JPIGP:
            code, rank = JPIGP[local], 0
        elif prefix == "ifrs-full" and ifrs_full and local in ifrs_full:
            code, rank = ifrs_full[local], 1
        elif prefix == "jpcrp_cor" and local in SUMMARY:
            code, rank = SUMMARY[local], 2
        if not code:
            continue
        ctx = _context(r.get("コンテキストID", ""))
        raw = (r.get("値") or "").strip().replace(",", "")
        if ctx is None or raw in NIL:
            continue
        try:
            amount = float(raw)
        except ValueError:
            continue
        back, consolidated = ctx
        try:
            pe = period_end.replace(year=period_end.year - back)
        except ValueError:  # 29 February
            pe = period_end.replace(year=period_end.year - back, day=28)
        unit = (r.get("ユニットID") or "JPY").split("Per")[0]
        ranked.append((rank, Value(code=code, fiscal_year=pe.year, period_end=pe, value=amount,
                                   currency=unit if len(unit) == 3 else "JPY", standard=standard, concept=element,
                                   consolidated=consolidated)))
    ranked.sort(key=lambda t: (t[0], not t[1].consolidated))
    return [v for _, v in ranked], standard


def list_documents(http, throttle: Throttle, key: str, day: date) -> list[dict]:
    throttle.wait()
    r = http.get(f"{API}/documents.json", params={"date": day.isoformat(), "type": 2, "Subscription-Key": key})
    r.raise_for_status()
    body = r.json()
    status = str((body.get("metadata") or {}).get("status", body.get("StatusCode", "200")))
    if status not in ("200",):
        raise RuntimeError(f"EDINET documents.json {day}: status {status} {body.get('message') or body.get('metadata')}")
    return body.get("results") or []


def annual_reports(docs: list[dict], codes: set[str]) -> list[dict]:
    """Annual securities reports of listed companies in `codes` (4-digit securities codes); withdrawn ones skipped."""
    out = []
    for d in docs:
        sec = (d.get("secCode") or "")[:4]
        if (d.get("docTypeCode") == DOC_TYPE_ANNUAL and d.get("ordinanceCode") == ORDINANCE_DISCLOSURE and sec in codes
                and d.get("withdrawalStatus", "0") == "0" and d.get("csvFlag") == "1"):
            out.append(d)
    return out


def download_csv(http, throttle: Throttle, key: str, doc_id: str) -> bytes:
    throttle.wait()
    r = http.get(f"{API}/documents/{doc_id}", params={"type": 5, "Subscription-Key": key})
    r.raise_for_status()
    if "zip" not in r.headers.get("content-type", "") and not r.content.startswith(b"PK"):
        raise RuntimeError(f"EDINET document {doc_id}: no zip returned ({r.headers.get('content-type')})")
    return r.content


def ingest_document(conn, http, doc: dict, data: bytes, ifrs_full: dict[str, str]) -> dict:
    src = source_id(conn, "jp_edinet")
    period_end = date.fromisoformat(doc["periodEnd"])
    released = datetime.strptime(doc["submitDateTime"], "%Y-%m-%d %H:%M").replace(tzinfo=JST)
    sec4 = doc["secCode"][:4]
    lei = gleif_lei(http, registered_as=doc.get("JCN"), country="JP")
    issuer = Issuer(name=SAMPLE.get(sec4) or doc.get("filerName") or doc["edinetCode"], country="JP",
                    scheme="edinet_code", code=doc["edinetCode"], lei=lei, ticker=sec4, mic="XTKS",
                    extra=(("jp_corporate_number", doc.get("JCN") or ""),) if doc.get("JCN") else (),
                    fiscal_year_end_mmdd=period_end.strftime("%m%d"))
    cid = upsert_issuer(conn, issuer, src)
    fid = upsert_filing(conn, company_id=cid, src=src, source_filing_id=doc["docID"],
                        url=f"{API}/documents/{doc['docID']}?type=2",
                        title=f"Annual securities report (有価証券報告書), period ended {period_end}",
                        released_at=released, fiscal_year=period_end.year, period_end=period_end,
                        form=doc.get("formCode"), language="ja")
    values, standard = rows_to_values(parse_csv_zip(data), period_end, ifrs_full)
    n = store_values(conn, company_id=cid, filing_id=fid, values=values, known_from=released,
                     own_fiscal_year=period_end.year)
    finish_filing(conn, fid, cid, n, f"EDINET CSV (type=5): {n} values, {standard}; source: EDINET (PDL1.0)")
    return {"company": issuer.name, "filing": doc["docID"], "values": n, "standard": standard}


def run(limit: int | None = None, days: int = 400, codes: list[str] | None = None) -> dict:
    if missing_key(KEY, "EDINET (Japan)"):
        return {"skipped": f"no {KEY}"}
    from app.core.source_keys import get_key
    key = get_key(KEY)
    wanted = set(codes or SAMPLE)
    throttle = Throttle(1.0)
    stats = {"days": 0, "reports": 0, "values": 0, "errors": 0}
    ifrs_full = _ifrs_full_map()
    done: set[str] = set()
    with client() as http, connect() as conn:
        known = {r["source_filing_id"] for r in conn.execute(
            "select f.source_filing_id from filings f join sources s on s.id = f.source_id where s.key = 'jp_edinet'")}
        day = date.today()
        for _ in range(days):
            day -= timedelta(days=1)
            stats["days"] += 1
            try:
                docs = annual_reports(list_documents(http, throttle, key, day), wanted)
            except Exception as e:  # noqa: BLE001 - one bad day must not stop the backfill
                print(f"  {day}: {e}")
                stats["errors"] += 1
                continue
            for d in docs:
                sec4 = d["secCode"][:4]
                if d["docID"] in known or sec4 in done:
                    done.add(sec4)
                    continue
                try:
                    res = ingest_document(conn, http, d, download_csv(http, throttle, key, d["docID"]), ifrs_full)
                    conn.commit()
                except Exception as e:  # noqa: BLE001
                    conn.rollback()
                    print(f"  {d.get('filerName')} {d['docID']}: {e}")
                    stats["errors"] += 1
                    continue
                done.add(sec4)
                stats["reports"] += 1
                stats["values"] += res["values"]
                print(f"  {res['company']}: {res['values']} values ({res['standard']}), document {res['filing']}")
                if limit and stats["reports"] >= limit:
                    return stats
            if done >= wanted:
                break
    return stats


if __name__ == "__main__":
    from app.markets.__main__ import main
    main(["edinet", *sys.argv[1:]])
