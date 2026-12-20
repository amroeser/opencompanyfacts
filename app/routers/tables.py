"""Extracted report tables and KPIs matched from them ("as reported").

GET /v1/filings/{id}/tables            tables of one filing (page, caption, header, rows)
GET /v1/tables/{id}                    one table
GET /v1/tables/search?q=&company=&year= full-text search over table captions and row labels
GET /v1/companies/{id}/kpis-reported   best value per KPI and year, with source table/page and confidence
"""
from __future__ import annotations

from collections import defaultdict

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.db import connect
from app.i18n import pick, tl
from app.kpis.match import catalog
from app.main import _company_id, _uuid_or_none

router = APIRouter(tags=["tables"])

# KPI codes that have a standardised XBRL counterpart (financial_values.line_item_code) for cross-checking
XBRL_CHECK = {
    "revenue_reported": "revenue", "net_income_reported": "net_income", "ebit_reported": "operating_income",
    "operating_cash_flow_reported": "operating_cash_flow", "eps_reported": "eps_basic", "ebitda_reported": "ebitda",
}


class DocTable(BaseModel):
    id: str
    filing_id: str
    ordinal: int
    page: int | None
    char_offset: int | None
    caption: str | None
    unit_text: str | None
    currency: str | None
    n_rows: int
    n_cols: int
    header: list[list[str]]
    rows: list[list[str]] | None = None
    method: str
    quality: float
    kpis: list[str] = []


class TableHit(BaseModel):
    id: str
    filing_id: str
    filing_title: str
    company_name: str
    company_slug: str
    page: int | None
    caption: str | None
    rank: float


class KpiCell(BaseModel):
    value: float
    unit: str
    reported_value: str
    reported_unit: str | None
    row_label: str
    page: int | None
    filing_id: str
    table_id: str
    confidence: float
    check_source: bool
    alternatives: int               # other distinct values found for the same KPI and year
    xbrl_check: str | None = None   # match | differs | None (no XBRL counterpart)


class KpiRow(BaseModel):
    code: str
    label: str
    category: str
    values: dict[str, KpiCell]


class KpisReported(BaseModel):
    catalog_version: str
    years: list[int]
    items: list[KpiRow]


def _table(r, with_rows: bool) -> DocTable:
    return DocTable(id=str(r["id"]), filing_id=str(r["filing_id"]), ordinal=r["ordinal"], page=r["page"], char_offset=r["char_offset"],
                    caption=r["caption"], unit_text=r["unit_text"], currency=r["currency"], n_rows=r["n_rows"], n_cols=r["n_cols"],
                    header=r["header"], rows=r["rows"] if with_rows else None, method=r["method"], quality=r["quality"],
                    kpis=r.get("kpis") or [])


@router.get("/v1/filings/{filing_id}/tables", response_model=list[DocTable])
def filing_tables(filing_id: str, with_rows: bool = True, min_quality: float = Query(0.5, ge=0, le=1), limit: int = Query(200, le=1000)):
    fid = _uuid_or_none(filing_id)
    if not fid:
        raise HTTPException(404, tl("Filing not found", "Dokument nicht gefunden"))
    with connect() as conn:
        rows = conn.execute(
            """select dt.*, coalesce((select array_agg(distinct k.kpi_code) from kpi_values k where k.source_table_id = dt.id), '{}') as kpis
               from doc_tables dt where dt.filing_id = %s and dt.quality >= %s order by dt.ordinal limit %s""",
            (fid, min_quality, limit)).fetchall()
    return [_table(r, with_rows) for r in rows]


@router.get("/v1/tables/search", response_model=list[TableHit])
def search_tables(q: str = Query(min_length=2, max_length=200), company: str | None = None, year: int | None = None, k: int = Query(20, le=100)):
    with connect() as conn:
        cid = _company_id(conn, company) if company else None
        rows = conn.execute(
            """select dt.id::text, dt.filing_id::text, f.title as filing_title, c.name as company_name, c.slug as company_slug,
                      dt.page, dt.caption, ts_rank(dt.search_tsv, websearch_to_tsquery('simple', %(q)s)) as rank
               from doc_tables dt join filings f on f.id = dt.filing_id join companies c on c.id = dt.company_id
               where dt.search_tsv @@ websearch_to_tsquery('simple', %(q)s)
                 and (%(cid)s::uuid is null or dt.company_id = %(cid)s::uuid)
                 and (%(year)s::int is null or f.fiscal_year = %(year)s)
               order by rank desc, dt.quality desc limit %(k)s""",
            {"q": q, "cid": cid, "year": year, "k": k}).fetchall()
    return [TableHit(**r) for r in rows]


@router.get("/v1/tables/{table_id}", response_model=DocTable)
def get_table(table_id: str):
    tid = _uuid_or_none(table_id)
    with connect() as conn:
        r = conn.execute(
            """select dt.*, coalesce((select array_agg(distinct k.kpi_code) from kpi_values k where k.source_table_id = dt.id), '{}') as kpis
               from doc_tables dt where dt.id = %s""", (tid,)).fetchone() if tid else None
    if not r:
        raise HTTPException(404, tl("Table not found", "Tabelle nicht gefunden"))
    return _table(r, True)


@router.get("/v1/companies/{key}/kpis-reported", response_model=KpisReported)
def kpis_reported(key: str, code: list[str] | None = Query(None), from_year: int | None = None, to_year: int | None = None):
    """Best value per KPI and fiscal year. Several tables often show the same KPI (summary, notes, multi-year
    overview); the value printed most often wins, ties go to higher confidence. Where a standardised XBRL value
    exists, a matching candidate wins and the cross-check result is reported."""
    version, kpis = catalog()
    meta = {k["code"]: k for k in kpis}
    with connect() as conn:
        cid = _company_id(conn, key)
        rows = conn.execute(
            """select kpi_code, fiscal_year, value::float8 as value, unit, reported_value, reported_unit, row_label, page,
                      source_filing_id::text as filing_id, source_table_id::text as table_id, confidence
               from kpi_values where company_id = %(cid)s
                 and (%(codes)s::text[] is null or kpi_code = any(%(codes)s::text[]))
                 and (%(fy)s::int is null or fiscal_year >= %(fy)s) and (%(ty)s::int is null or fiscal_year <= %(ty)s)""",
            {"cid": cid, "codes": code, "fy": from_year, "ty": to_year}).fetchall()
        xbrl = {(r["line_item_code"], r["fiscal_year"]): float(r["value"]) for r in conn.execute(
            """select line_item_code, fiscal_year, value from financial_values
               where company_id = %s and known_to is null and fiscal_period = 'FY' and line_item_code = any(%s)""",
            (cid, list(set(XBRL_CHECK.values())))).fetchall()}
    groups: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for r in rows:
        groups[(r["kpi_code"], r["fiscal_year"])].append(r)
    items: dict[str, KpiRow] = {}
    years: set[int] = set()
    for (kc, fy), cands in groups.items():
        # cluster equal values (0.5 % tolerance)
        clusters: list[list[dict]] = []
        for c in sorted(cands, key=lambda x: -x["confidence"]):
            for cl in clusters:
                ref = cl[0]["value"]
                if (ref == 0 and c["value"] == 0) or (ref and abs(c["value"] - ref) / abs(ref) <= 0.005):
                    cl.append(c)
                    break
            else:
                clusters.append([c])
        check = None
        ref = xbrl.get((XBRL_CHECK.get(kc), fy)) if kc in XBRL_CHECK else None
        if ref is not None:
            matching = [cl for cl in clusters if ref and abs(cl[0]["value"] - ref) / abs(ref) <= 0.01]
            if matching:
                clusters = matching + [cl for cl in clusters if cl not in matching]
                check = "match"
            else:
                check = "differs"
                clusters.sort(key=lambda cl: (-len(cl), -max(x["confidence"] for x in cl)))
        else:
            clusters.sort(key=lambda cl: (-len(cl), -max(x["confidence"] for x in cl)))
        best = max(clusters[0], key=lambda x: x["confidence"])
        conf = best["confidence"] if len(clusters) == 1 or check == "match" else round(max(0.6, best["confidence"] - 0.1), 2)
        cell = KpiCell(value=best["value"], unit=best["unit"], reported_value=best["reported_value"], reported_unit=best["reported_unit"],
                       row_label=best["row_label"], page=best["page"], filing_id=best["filing_id"], table_id=best["table_id"],
                       confidence=conf, check_source=conf < 0.8 or check == "differs", alternatives=len(clusters) - 1, xbrl_check=check)
        m = meta.get(kc, {})
        items.setdefault(kc, KpiRow(code=kc, label=pick((m["label"], m.get("label_de") or m["label"])) if "label" in m else kc, category=m.get("cat", ""), values={})).values[str(fy)] = cell
        years.add(fy)
    order = {k["code"]: i for i, k in enumerate(kpis)}
    return KpisReported(catalog_version=version, years=sorted(years), items=sorted(items.values(), key=lambda r: order.get(r.code, 9999)))
