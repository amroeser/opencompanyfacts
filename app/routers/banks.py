"""Bank supervision metrics (EBA transparency exercise, FDIC call reports).

    GET /v1/companies/{key}/prudential   capital, leverage, credit quality of a bank (no entities when not a covered bank)
    GET /v1/banks                        covered banks with their latest metrics (search, source filter)
    GET /v1/banks/compare                side by side for up to 10 banks (?lei=, ?cert=, ?company= slug or eba:<id> / fdic:<cert>)
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.banks import LICENCES
from app.db import connect
from app.i18n import pick, tl
from app.main import _company_id

router = APIRouter(tags=["banks"])

METRICS = ("cet1_ratio", "tier1_ratio", "total_capital_ratio", "cet1_ratio_fully_loaded", "leverage_ratio", "npl_ratio",
           "rwa", "total_assets", "cet1_capital", "own_funds", "gross_loans", "total_equity")
LABELS = {  # (English, German)
    "cet1_ratio": ("CET1 ratio", "Harte Kernkapitalquote (CET1)"), "tier1_ratio": ("Tier 1 ratio", "Kernkapitalquote (Tier 1)"),
    "total_capital_ratio": ("Total capital ratio", "Gesamtkapitalquote"),
    "cet1_ratio_fully_loaded": ("CET1 ratio (fully loaded)", "Harte Kernkapitalquote (CET1, voll umgesetzt)"),
    "leverage_ratio": ("Leverage ratio", "Verschuldungsquote"),
    "npl_ratio": ("Non-performing loans ratio", "Quote notleidender Kredite"),
    "rwa": ("Risk-weighted assets", "Risikogewichtete Aktiva"), "total_assets": ("Total assets", "Bilanzsumme"),
    "cet1_capital": ("CET1 capital", "Hartes Kernkapital (CET1)"), "own_funds": ("Own funds", "Eigenmittel"),
    "gross_loans": ("Gross loans and advances", "Kredite und Darlehen (brutto)"),
    "total_equity": ("Total equity", "Eigenkapital"),
}
NOTE = ("Supervisory data, not the annual report: EBA values are consolidated per banking group; FDIC values are for "
        "the FDIC-insured bank, not its holding company. Liquidity ratios (LCR, NSFR) are not published in these datasets.",
        "Aufsichtsdaten, nicht der Geschäftsbericht: EBA-Werte sind je Bankengruppe konsolidiert; FDIC-Werte gelten für "
        "die bei der FDIC versicherte Bank, nicht für ihre Holding. Liquiditätskennzahlen (LCR, NSFR) werden in diesen "
        "Datensätzen nicht veröffentlicht.")


def _licences() -> dict[str, str]:
    return {k: pick(v) for k, v in LICENCES.items()}


class Metric(BaseModel):
    metric: str
    label: str
    value: float
    unit: str
    ref_date: date


class BankEntity(BaseModel):
    source: str
    entity_id: str
    entity_name: str
    lei: str | None = None
    holding_name: str | None = None
    match_method: str | None = None
    source_url: str
    licence: str
    ref_date: date
    metrics: list[Metric]
    history: dict[str, list[tuple[date, float]]]


class Prudential(BaseModel):
    company: dict
    entities: list[BankEntity]
    note: str


def _entities(conn, where: str, params: tuple, history: bool = True) -> list[BankEntity]:
    rows = conn.execute(
        f"""select source, entity_id, entity_name, lei, holding_name, match_method, source_url, ref_date, metric,
                   value::float8 as value, unit
            from bank_metrics where {where} order by source, entity_id, ref_date""", params).fetchall()
    by: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        by.setdefault((r["source"], r["entity_id"]), []).append(r)
    out = []
    for (src, eid), rs in by.items():
        latest = max(r["ref_date"] for r in rs)
        last = {r["metric"]: r for r in rs if r["ref_date"] == latest}
        hist: dict[str, list] = {}
        if history:
            for r in rs:
                hist.setdefault(r["metric"], []).append((r["ref_date"], r["value"]))
        first = rs[-1]
        out.append(BankEntity(
            source=src, entity_id=eid, entity_name=first["entity_name"], lei=first["lei"],
            holding_name=first["holding_name"], match_method=first["match_method"], source_url=first["source_url"],
            licence=pick(LICENCES[src]), ref_date=latest,
            metrics=[Metric(metric=m, label=pick(LABELS.get(m, m)), value=last[m]["value"], unit=last[m]["unit"], ref_date=latest)
                     for m in METRICS if m in last],
            history=hist))
    # the consolidated group (EBA, matched by LEI) first, then the largest insured bank of a holding
    def order(e: BankEntity) -> tuple:
        size = next((m.value for m in e.metrics if m.metric == "total_assets"), 0.0)
        return (e.source != "eba", -size)
    return sorted(out, key=order)


@router.get("/v1/companies/{key}/prudential", response_model=Prudential)
def prudential(key: str):
    with connect() as conn:
        cid = _company_id(conn, key)
        c = conn.execute("select id::text, slug, name, lei from companies where id = %s", (cid,)).fetchone()
        ents = _entities(conn, "company_id = %s or (lei is not null and lei = %s)", (cid, c["lei"]))
    # a known company that is not a covered bank: an empty list, not an error (every company page asks)
    return Prudential(company=dict(c), entities=ents, note=pick(NOTE))


class BankRow(BaseModel):
    source: str
    entity_id: str
    entity_name: str
    lei: str | None = None
    company: dict | None = None
    ref_date: date
    metrics: dict[str, float]
    units: dict[str, str]


class BankList(BaseModel):
    total: int
    items: list[BankRow]
    note: str
    licences: dict[str, str]


def _rows(conn, where: str, params: list, limit: int, offset: int) -> tuple[int, list[BankRow]]:
    rows = conn.execute(
        f"""with latest as (select source, entity_id, max(ref_date) as d from bank_metrics group by 1, 2)
            select b.source, b.entity_id, b.entity_name, b.lei, b.ref_date, b.metric, b.value::float8 as value, b.unit,
                   co.id::text as cid, co.slug, co.name as cname
            from bank_metrics b join latest l on l.source = b.source and l.entity_id = b.entity_id and l.d = b.ref_date
            left join companies co on co.id = b.company_id
            where {where}""", params).fetchall()
    by: dict[tuple[str, str], BankRow] = {}
    for r in rows:
        k = (r["source"], r["entity_id"])
        if k not in by:
            by[k] = BankRow(source=r["source"], entity_id=r["entity_id"], entity_name=r["entity_name"], lei=r["lei"],
                            company={"id": r["cid"], "slug": r["slug"], "name": r["cname"]} if r["cid"] else None,
                            ref_date=r["ref_date"], metrics={}, units={})
        by[k].metrics[r["metric"]] = r["value"]
        by[k].units[r["metric"]] = r["unit"]
    items = sorted(by.values(), key=lambda b: (b.units.get("total_assets") != "eur_m", -(b.metrics.get("total_assets") or 0)))
    return len(items), items[offset:offset + limit]


@router.get("/v1/banks", response_model=BankList)
def banks(q: str | None = Query(None, max_length=100), source: str | None = Query(None, pattern="^(eba|fdic)$"),
          limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)):
    where, params = ["true"], []
    if q:
        where.append("(b.entity_name ilike %s or co.name ilike %s or b.lei = %s)")
        params += [f"%{q}%", f"%{q}%", q.upper()]
    if source:
        where.append("b.source = %s")
        params.append(source)
    with connect() as conn:
        total, items = _rows(conn, " and ".join(where), params, limit, offset)
    return BankList(total=total, items=items, note=pick(NOTE), licences=_licences())


@router.get("/v1/banks/compare", response_model=BankList)
def compare(lei: list[str] = Query([], max_length=10), cert: list[str] = Query([], max_length=10),
            company: list[str] = Query([], max_length=10)):
    if not (lei or cert or company):
        raise HTTPException(422, tl("Give at least one lei, cert or company", "Mindestens eine LEI, Cert oder ein Unternehmen angeben"))
    if len(lei) + len(cert) + len(company) > 10:
        raise HTTPException(422, tl("At most 10 banks", "Höchstens 10 Banken"))
    # a bank without a company page is picked as "eba:<LEI or group code>" / "fdic:<cert>" (the web app's compare list)
    keyed = [k.partition(":") for k in company]
    lei = [*lei, *(e for s, _, e in keyed if s == "eba" and e)]
    cert = [*cert, *(e for s, _, e in keyed if s == "fdic" and e)]
    company = [k for k in company if k.partition(":")[0] not in ("eba", "fdic") or not k.partition(":")[2]]
    with connect() as conn:
        cids = [_company_id(conn, k) for k in company]
        where = ["false"]
        params: list = []
        if lei:
            where.append("(b.source = 'eba' and b.entity_id = any(%s))")
            params.append([x.upper() for x in lei])
        if cert:
            where.append("(b.source = 'fdic' and b.entity_id = any(%s))")
            params.append(cert)
        if cids:
            where.append("b.company_id = any(%s::uuid[])")
            params.append(cids)
        total, items = _rows(conn, "(" + " or ".join(where) + ")", params, 50, 0)
    return BankList(total=total, items=items, note=pick(NOTE), licences=_licences())
