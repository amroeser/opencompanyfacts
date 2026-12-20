"""Valuation workbench, research report builder and sector monitor. Method: docs/methods/valuation-standards.md."""
from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Body, HTTPException, Query
from pydantic import BaseModel, Field

from app.db import connect
from app.i18n import tl
from app.main import _company_id
from app.valuation import basiszins, monitor, report, research, standards, workbench

router = APIRouter(tags=["valuation"])


class Segment(BaseModel):
    name: str = Field(max_length=120)
    enterprise_value: float | None = None
    multiple: float | None = Field(None, ge=0, le=200)
    value_of_metric: float | None = None
    metric: str | None = Field(None, max_length=40)
    method: str | None = Field(None, max_length=200)


class WorkbenchInput(BaseModel):
    """All fields optional; omitted fields come from the company's history or public reference data (shown with their basis)."""
    valuation_date: date | None = None
    base_year: int | None = None
    years: int | None = Field(None, ge=2, le=10)
    terminal_growth: float | None = Field(None, ge=-0.02, le=0.05)
    terminal_growth_rationale: str | None = Field(None, max_length=1000)
    drivers: dict[str, float | list[float]] | None = Field(None, description="Forecast drivers, e.g. {'ebitda_margin': 0.18, 'dso': 55}")
    risk_free: float | None = Field(None, ge=-0.02, le=0.2)
    mrp: float | None = Field(None, ge=0.0, le=0.2)
    beta: float | None = Field(None, ge=0.1, le=4.0)
    beta_source: Literal["own", "peers", "damodaran"] | None = None
    target_de: float | None = Field(None, ge=0.0, le=10.0)
    cost_of_debt: float | None = Field(None, ge=0.0, le=0.3)
    credit_spread: float | None = Field(None, ge=0.0, le=0.2)
    wacc_path: list[float] | None = Field(None, max_length=10)
    net_debt_include: dict[str, bool] | None = None
    non_operating_assets: float | None = None
    shares: float | None = Field(None, gt=0)
    multiple_method: Literal["median", "mean", "trimmed", "iqr"] | None = None
    add_peers: list[str] | None = Field(None, max_length=20)
    remove_peers: list[str] | None = Field(None, max_length=50)
    peer_limit: int | None = Field(None, ge=3, le=25)
    base_rate: float | None = Field(None, ge=-0.02, le=0.15)
    idw_mrp: float | None = Field(None, ge=0.0, le=0.15)
    personal_taxes: bool | None = None
    growth_deduction: float | None = Field(None, ge=-0.02, le=0.05)
    payout_terminal: float | None = Field(None, ge=0.0, le=1.0)
    liquidation_value: float | None = None
    legal_compensation: bool | None = Field(None, description="Apply the 3-month average market price as a floor (squeeze-out style cases)")
    segments: list[Segment] | None = Field(None, max_length=20)
    holding_discount: float | None = Field(None, ge=0.0, le=0.5)
    chosen_low: float | None = None
    chosen_high: float | None = None
    rationale: str | None = Field(None, max_length=2000)


def _wb(key: str, body: dict) -> dict:
    with connect() as conn:
        cid = _company_id(conn, key)
        try:
            return workbench.run(conn, cid, {k: v for k, v in body.items() if v is not None})
        except LookupError as e:
            raise HTTPException(404, str(e)) from e


@router.get("/v1/companies/{key}/valuation/workbench")
def valuation_workbench(key: str, valuation_date: date | None = None, multiple_method: Literal["median", "mean", "trimmed", "iqr"] = "median",
                        beta_source: Literal["own", "peers", "damodaran"] | None = None, terminal_growth: float | None = Query(None, ge=-0.02, le=0.05)):
    """Standards-transparent valuation with default inputs: three-statement model, entity DCF and flow to equity,
    IDW S 1 Ertragswert (Bundesbank base rate, Tax-CAPM), economic profit, trading multiples with the DVFA forecast-year
    rule, betas, net-debt bridge, benchmarks (KPMG 2024, IDW FAUB) and a football field. POST the same path to override inputs."""
    body = {"valuation_date": valuation_date.isoformat() if valuation_date else None, "multiple_method": multiple_method,
            "beta_source": beta_source, "terminal_growth": terminal_growth}
    return _wb(key, body)


@router.post("/v1/companies/{key}/valuation/workbench")
def valuation_workbench_post(key: str, inp: WorkbenchInput = Body(default_factory=WorkbenchInput)):
    body = inp.model_dump(mode="json")
    if inp.segments:
        body["segments"] = [s.model_dump() for s in inp.segments]
    return _wb(key, body)


@router.get("/v1/valuation/base-rate")
def base_rate(valuation_date: date | None = None, growth: float = Query(0.0, ge=0.0, le=0.03)):
    """IDW Basiszinssatz from the Deutsche Bundesbank Svensson yield curve: 3-month average, present-value-equivalent
    uniform rate, rounded (1/4 pp; 0.1 pp below 1%)."""
    try:
        days = basiszins.load_params(valuation_date)
    except Exception as e:
        raise HTTPException(503, tl(f"Bundesbank yield-curve data unavailable ({e.__class__.__name__})",
                                    f"Zinsstrukturdaten der Bundesbank nicht verfügbar ({e.__class__.__name__})")) from e
    if not days:
        raise HTTPException(404, tl("No yield-curve parameters for this window", "Keine Parameter der Zinsstrukturkurve für diesen Zeitraum"))
    return {**basiszins.base_rate(days, growth), "valuation_date": (valuation_date or date.today()).isoformat()}


@router.get("/v1/valuation/benchmarks")
def benchmarks():
    """Reference benchmarks: KPMG Cost of Capital Study 2024 averages and IDW FAUB market risk premium range."""
    return {"kpmg_2024": standards.kpmg_2024(), "idw_faub_mrp": standards.IDW_FAUB_MRP, "typified_tax": standards.TYPIFIED_TAX,
            "oics_to_kpmg": standards.OICS_TO_KPMG}


# ───────────────────────── research report ─────────────────────────

@router.get("/v1/companies/{key}/research/prefill")
def research_prefill(key: str):
    """Material for a DVFA-style research report: facts and filing passages per section, each with its citation."""
    with connect() as conn:
        cid = _company_id(conn, key)
        return research.prefill(conn, cid)


@router.get("/v1/research/structure")
def research_structure():
    return {"sections": report.sections(), "meta_fields": report.META_FIELDS, "product_types": report.product_types(),
            "default_disclaimer": report.default_disclaimer()}


@router.post("/v1/research/checklist")
def research_checklist(rep: dict = Body(..., description="Report JSON as stored by the report builder")):
    """DVFA compliance checklist with a weighted completeness score (stateless: nothing is stored)."""
    if len(str(rep)) > 400_000:
        raise HTTPException(413, tl("Report too large", "Bericht zu groß"))
    return report.checklist(rep)


# ───────────────────────── sector monitor ─────────────────────────

@router.get("/v1/monitor/universes")
def monitor_universes():
    with connect() as conn:
        idx = conn.execute("""select i.code, i.name, count(m.company_id) as members from indices i
                              left join index_members m on m.index_code = i.code group by 1, 2, i.sort_order
                              order by i.sort_order nulls last, i.code""").fetchall()
        sectors = conn.execute("""select n.code, n.name, (select count(*) from companies c where c.oics_code like n.code || '%%'
                                  and c.merged_into_id is null) as companies from oics_nodes n where n.parent_code is null
                                  and n.version = (select max(version) from oics_nodes) order by n.code""").fetchall()
    return {"indices": idx, "sectors": sectors}


@router.get("/v1/monitor")
def sector_monitor(index: str | None = Query(None, max_length=20), oics: str | None = Query(None, max_length=20)):
    """Sector/index valuation monitor: per-company fundamentals and (with prices) multiples, medians, 10-year
    historical median multiples and equally weighted performance."""
    if not index and not oics:
        raise HTTPException(422, tl("Give index= or oics=", "index= oder oics= angeben"))
    with connect() as conn:
        try:
            return monitor.run(conn, (index or oics).upper() if index else oics, "index" if index else "oics")
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
