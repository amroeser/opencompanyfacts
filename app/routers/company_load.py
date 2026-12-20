"""Load one company on request, and what is missing per listed company.

    POST /v1/companies/{key}/load        queue a load (a click; page views never do this)
    GET  /v1/companies/{key}/load        latest load and what is missing now
    GET  /v1/company-loads/{id}          progress of a load
    GET  /v1/data-status/listed          daily completeness check of all listed German companies
"""
from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Query, Request

from app import company_load, completeness
from app.db import connect
from app.i18n import tl
from app.main import _company_id, _uuid_or_none

router = APIRouter(tags=["companies"])
CRAWLER = re.compile(r"bot\b|bot/|crawl|spider|slurp|preview|facebookexternal|monitor|headless|lighthouse", re.I)


def no_crawler(request: Request) -> None:
    if CRAWLER.search(request.headers.get("user-agent") or ""):
        raise HTTPException(403, tl("Automated visitors cannot start a load.", "Automatisierte Besucher können keinen Ladevorgang starten."))


def _cid(conn, key: str) -> str:
    cid = _company_id(conn, key)
    if not cid:
        raise HTTPException(404, tl("Company not found", "Unternehmen nicht gefunden"))
    return str(cid)


@router.post("/v1/companies/{key}/load", status_code=202)
def start(key: str, request: Request):
    """Queue a load of this company. Joins the open load if there is one. 409: loaded recently; 429: daily limit."""
    no_crawler(request)
    with connect() as conn:
        cid = _cid(conn, key)
        if not company_load.eligible(conn, cid):
            raise HTTPException(409, tl("Only companies listed in Germany can be loaded on request.",
                                        "Nur in Deutschland börsennotierte Unternehmen lassen sich auf Anfrage laden."))
        try:
            row = company_load.enqueue(conn, cid, "click")
        except company_load.Refused as e:
            raise HTTPException(429 if e.reason == "limit" else 409, str(e)) from e
        return company_load.public(conn, row)


@router.get("/v1/companies/{key}/load")
def latest(key: str):
    with connect() as conn:
        cid = _cid(conn, key)
        c = completeness.check(conn, cid)
        row = company_load.last_load(conn, cid)
        return {"eligible": company_load.eligible(conn, cid), "missing": [completeness.localize(m) for m in completeness.missing(c)],
                "items": [completeness.localize(i) for i in c["items"]],
                "load": company_load.public(conn, row) if row else None}


@router.get("/v1/company-loads/{load_id}")
def progress(load_id: str):
    with connect() as conn:
        row = conn.execute("select * from company_loads where id = %s", (load_id,)).fetchone() if _uuid_or_none(load_id) else None
        if not row:
            raise HTTPException(404, tl("Load not found", "Ladevorgang nicht gefunden"))
        return company_load.public(conn, row)


@router.get("/v1/data-status/listed")
def listed(missing: str | None = Query(None, max_length=30, description="only companies that miss this item, e.g. reports"),
           limit: int = Query(500, ge=1, le=1000)):
    with connect() as conn:
        rows = conn.execute(
            """select c.slug, c.name, k.checked_at, k.complete, k.items,
                      (select string_agg(distinct index_code, ', ') from index_members m where m.company_id = c.id and m.index_code in ('DAX', 'MDAX', 'SDAX', 'TECDAX')) as indices,
                      (select status from company_loads l where l.company_id = c.id order by created_at desc limit 1) as load
               from company_completeness k join companies c on c.id = k.company_id order by k.complete, c.name""").fetchall()
    out = [{"slug": r["slug"], "name": r["name"], "indices": r["indices"], "complete": r["complete"], "load": r["load"],
            "missing": [completeness.localize({k: i.get(k) for k in ("key", "label", "why", "why_de", "job", "when", "advisory")})
                        for i in r["items"] if not i["ok"]]} for r in rows]
    counts = {}
    for r in out:
        for m in r["missing"]:
            counts.setdefault(m["key"], {"label": m["label"], "advisory": m["advisory"], "companies": 0})["companies"] += 1
    if missing:
        out = [r for r in out if any(m["key"] == missing for m in r["missing"])]
    return {"checked_at": max((r["checked_at"] for r in rows), default=None), "companies": len(rows), "complete": sum(r["complete"] for r in rows),
            "counts": counts, "items": out[:limit]}
