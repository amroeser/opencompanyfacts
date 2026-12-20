"""ESG routes. GET /v1/companies/{id}/esg (latest fiscal year, or ?year=)."""
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.db import connect
from app.esg.mapping import LABELS_DE, UNITS_DE
from app.i18n import lang, pick, tl
from app.main import _company_id

router = APIRouter(tags=["esg"])


class EsgItem(BaseModel):
    code: str
    label: str
    value: float
    unit: str
    source_filing_id: str
    concept: str | None
    method: str
    page: int | None = None
    char_offset: int | None = None
    evidence: str | None = None
    reported_value: str | None = None
    reported_unit: str | None = None
    confidence: float


class EsgData(BaseModel):
    fiscal_year: int
    years: list[int]
    items: list[EsgItem]
    note: str


NOTE = ("Values come from ESRS XBRL tags where issuers provide them (method 'xbrl'), otherwise from ESRS tables "
        "in the report text (method 'text_table', with the source row as evidence). Check the source before use.",
        "Die Werte stammen aus ESRS-XBRL-Tags, wo Emittenten sie liefern (Methode 'xbrl'), sonst aus ESRS-Tabellen im Berichtstext "
        "(Methode 'text_table', mit der Quellzeile als Beleg). Vor Verwendung die Quelle prüfen.")      # (English, German)


@router.get("/v1/companies/{key}/esg", response_model=EsgData)
def esg(key: str, year: int | None = Query(None, ge=2000, le=2100)):
    with connect() as conn:
        cid = _company_id(conn, key)
        years = [r["fiscal_year"] for r in conn.execute(
            "select distinct fiscal_year from esg_values where company_id = %s order by 1 desc", (cid,)).fetchall()]
        if not years:
            raise HTTPException(404, tl("No sustainability figures for this company yet", "Noch keine Nachhaltigkeitskennzahlen für dieses Unternehmen"))
        fy = year if year in years else years[0]
        rows = conn.execute(
            """select distinct on (code) code, label, value::float8 as value, unit, source_filing_id::text, concept, method,
                      source_page as page, source_char as char_offset, evidence, reported_value, reported_unit, confidence
               from esg_values where company_id = %s and fiscal_year = %s and dimension = '{}'::jsonb
               order by code, (method = 'xbrl') desc, confidence desc""", (cid, fy)).fetchall()
    order = {c: i for i, c in enumerate([
        "ghg_scope1", "ghg_scope2_location", "ghg_scope2_market", "ghg_scope3", "ghg_total_location", "ghg_total_market",
        "ghg_intensity_revenue", "energy_total", "energy_renewable_share", "water_consumption", "waste_total", "headcount",
        "gender_pay_gap", "women_top_management", "employee_turnover", "fatalities", "recordable_injury_rate",
        "taxonomy_turnover_aligned", "taxonomy_capex_aligned", "taxonomy_opex_aligned"])}
    if lang() == "de":      # our own labels and unit words in German; values, codes and reported units stay
        rows = [{**r, "label": LABELS_DE.get(r["code"], r["label"]), "unit": UNITS_DE.get(r["unit"], r["unit"])} for r in rows]
    items = sorted((EsgItem(**r) for r in rows), key=lambda x: order.get(x.code, 99))
    return EsgData(fiscal_year=fy, years=years, items=items, note=pick(NOTE))
