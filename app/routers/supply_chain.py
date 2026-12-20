"""Customers and suppliers as disclosed in a company's annual reports, and who names the company as a counterparty.

    GET /v1/companies/{key}/supply-chain   ?year=  edges with the disclosing sentence, filing and page
"""
from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.db import connect
from app.i18n import pick
from app.main import _company_id

router = APIRouter(tags=["companies"])

NOTE = ("Extracted by rules from the annual report text (major-customer and supplier disclosures, e.g. ASC 280, "
        "IFRS 8.34). Only what the sentence says: a share is shown when the report states one. Unnamed counterparties "
        "(\"one customer\") show concentration without a name. Check each edge against its source sentence.",
        "Regelbasiert aus dem Text des Geschäftsberichts gewonnen (Angaben zu wesentlichen Kunden und Lieferanten, z. B. "
        "ASC 280, IFRS 8.34). Nur was der Satz aussagt: Ein Anteil erscheint nur, wenn der Bericht einen nennt. Ungenannte "
        "Gegenparteien („ein Kunde“) zeigen eine Konzentration ohne Namen. Jede Verbindung am Quellsatz prüfen.")


class Edge(BaseModel):
    relation: str
    direction: str            # 'disclosed' (this company names the counterparty) or 'named_by' (another company names this one)
    counterparty_name: str | None
    counterparty: dict | None  # linked company, when resolved
    match_confidence: float | None
    share: float | None
    share_basis: str | None
    fiscal_year: int | None
    filing: dict
    page: int | None
    char_offset: int | None
    sentence: str
    method: str


class SupplyChain(BaseModel):
    company: dict
    years: list[int]
    edges: list[Edge]
    note: str


def _dedupe(edges: list[Edge]) -> list[Edge]:
    """One edge per (direction, relation, counterparty, year): the latest filing wins, a stated share beats none."""
    best: dict[tuple, Edge] = {}
    for e in edges:
        who = (e.counterparty or {}).get("id") or (e.counterparty_name or "").lower().rstrip(". ") or f"unnamed:{e.share}"
        k = (e.direction, e.relation, who, e.fiscal_year)
        cur = best.get(k)
        if cur is None or (cur.share is None and e.share is not None) or \
                ((cur.share is None) == (e.share is None) and (e.filing.get("released_at") or "") > (cur.filing.get("released_at") or "")):
            best[k] = e
    return sorted(best.values(), key=lambda e: (-(e.fiscal_year or 0), e.direction, e.relation, -(e.share or 0)))


@router.get("/v1/companies/{key}/supply-chain", response_model=SupplyChain)
def supply_chain(key: str, year: int | None = Query(None, ge=2000, le=2100)):
    with connect() as conn:
        cid = _company_id(conn, key)
        c = conn.execute("select id::text, slug, name from companies where id = %s", (cid,)).fetchone()
        rows = conn.execute(
            """select e.*, case when e.company_id = %(c)s then 'disclosed' else 'named_by' end as direction,
                      f.title, f.released_at::text as released_at,
                      oc.id::text as oc_id, oc.slug as oc_slug, oc.name as oc_name,
                      fc.id::text as fc_id, fc.slug as fc_slug, fc.name as fc_name
               from supply_chain_edges e join filings f on f.id = e.filing_id
               left join companies oc on oc.id = e.counterparty_company_id
               join companies fc on fc.id = e.company_id
               where (e.company_id = %(c)s or e.counterparty_company_id = %(c)s)
                 and (%(y)s::int is null or e.fiscal_year = %(y)s)""", {"c": cid, "y": year}).fetchall()
    edges = []
    for r in rows:
        mine = r["direction"] == "disclosed"
        if mine:
            cp = {"id": r["oc_id"], "slug": r["oc_slug"], "name": r["oc_name"]} if r["oc_id"] else None
            name = r["counterparty_name"]
        else:  # the other company is the discloser; this company is its customer or supplier
            cp = {"id": r["fc_id"], "slug": r["fc_slug"], "name": r["fc_name"]}
            name = r["fc_name"]
        edges.append(Edge(
            relation=r["relation"] if mine else ("supplier" if r["relation"] == "customer" else "customer"),
            direction=r["direction"], counterparty_name=name, counterparty=cp,
            match_confidence=float(r["match_confidence"]) if r["match_confidence"] is not None else (1.0 if not mine else None),
            share=float(r["share"]) if r["share"] is not None else None, share_basis=r["share_basis"],
            fiscal_year=r["fiscal_year"],
            filing={"id": str(r["filing_id"]), "title": r["title"], "released_at": r["released_at"]},
            page=r["page"], char_offset=r["char_start"], sentence=r["sentence"], method=r["method"]))
    edges = _dedupe(edges)
    return SupplyChain(company=dict(c), years=sorted({e.fiscal_year for e in edges if e.fiscal_year}, reverse=True),
                       edges=edges, note=pick(NOTE))
