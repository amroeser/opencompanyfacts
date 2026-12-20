"""KPI history: one standardised line item, ratio or score over time, with CAGR."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.db import connect
from app.i18n import tl
from app.main import _company_id
from app.routers.screener import Metric, catalog

router = APIRouter(tags=["financials"])


class KpiPoint(BaseModel):
    fiscal_year: int
    value: float
    yoy: float | None
    source_filing_id: str | None = None
    page: int | None = None


class Cagr(BaseModel):
    years: int
    value: float | None
    from_year: int | None
    to_year: int | None
    null_reason: str | None = None


class KpiHistory(BaseModel):
    metric: Metric
    currency: str | None
    points: list[KpiPoint]          # oldest first
    cagr: list[Cagr]


def cagr(points: list[tuple[int, float]], years: int) -> Cagr:
    """CAGR = (end / start)^(1/years) - 1, needs a value exactly `years` before the latest one; both > 0."""
    if not points:
        return Cagr(years=years, value=None, from_year=None, to_year=None, null_reason=tl("no data", "keine Daten"))
    end_y, end_v = points[-1]
    start = next((v for y, v in points if y == end_y - years), None)
    if start is None:
        return Cagr(years=years, value=None, from_year=end_y - years, to_year=end_y, null_reason=tl("no value for the start year", "kein Wert für das Anfangsjahr"))
    if start <= 0 or end_v <= 0:
        return Cagr(years=years, value=None, from_year=end_y - years, to_year=end_y, null_reason=tl("CAGR needs positive start and end values",
                                                                                                       "CAGR braucht positive Anfangs- und Endwerte"))
    return Cagr(years=years, value=(end_v / start) ** (1 / years) - 1, from_year=end_y - years, to_year=end_y)


@router.get("/v1/companies/{key}/kpis/{code}", response_model=KpiHistory)
def kpi_history(key: str, code: str):
    """Annual history of one metric (oldest first) with year-over-year change and CAGR over 3, 5 and 10 years.
    Line items carry their source filing (and PDF page where extracted from a PDF)."""
    with connect() as conn:
        cid = _company_id(conn, key)
        cat = catalog(conn)
        if code not in cat:
            raise HTTPException(404, tl(f"unknown metric {code!r}", f"unbekannte Kennzahl {code!r}"))
        if cat[code].kind == "line_item":
            rows = conn.execute(
                """select fiscal_year, value::float8 as value, source_filing_id::text as fid, source_page, currency from financial_values
                   where company_id = %s and line_item_code = %s and known_to is null and fiscal_period = 'FY' order by fiscal_year""",
                (cid, code)).fetchall()
        else:
            rows = conn.execute(
                """select fiscal_year, value, null as fid, null as source_page, currency from company_metrics
                   where company_id = %s and code = %s order by fiscal_year""", (cid, code)).fetchall()
    if not rows:
        raise HTTPException(404, tl("No values for this metric", "Keine Werte für diese Kennzahl"))
    pts, prev = [], None
    for r in rows:
        yoy = None if prev in (None, 0) or prev is None else (r["value"] - prev) / abs(prev)
        pts.append(KpiPoint(fiscal_year=r["fiscal_year"], value=r["value"], yoy=yoy, source_filing_id=r["fid"], page=r["source_page"]))
        prev = r["value"]
    series = [(p.fiscal_year, p.value) for p in pts]
    growth = [cagr(series, n) for n in (3, 5, 10)] if cat[code].kind == "line_item" else []
    return KpiHistory(metric=cat[code], currency=next((r["currency"] for r in rows if r["currency"]), None), points=pts, cagr=growth)
