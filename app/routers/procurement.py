"""Public procurement per company (app/procurement: USAspending, TED).

    GET /v1/companies/{key}/procurement   awarded contracts of the company's linked suppliers: per year (with the share of
                                          revenue), per agency/buyer, per category, the latest awards, the supplier names
    GET /v1/procurement/top               companies ranked by awarded value (EUR at the ECB rate), a calendar year or the last 365 days
    GET /v1/procurement/review            suppliers not linked because the name fits several companies (the review list)
"""
from __future__ import annotations

from fastapi import APIRouter, Query

from app.db import connect
from app.main import _company_id
from app.procurement import SOURCES, report

router = APIRouter(tags=["procurement"])
SOURCE_PATTERN = "^(" + "|".join(SOURCES) + ")$"


@router.get("/v1/companies/{key}/procurement")
def company_procurement(key: str, recent: int = Query(50, ge=0, le=200)):
    """Contracts awarded to the company (and to suppliers linked to it by an unambiguous key). A company without
    linked suppliers gets empty lists, not an error."""
    with connect() as conn:
        return report.company(conn, _company_id(conn, key), recent=recent)


@router.get("/v1/procurement/top")
def procurement_top(year: int | None = Query(None, ge=2000, le=2100), source: str | None = Query(None, pattern=SOURCE_PATTERN),
                    limit: int = Query(25, ge=1, le=200)):
    with connect() as conn:
        return report.top(conn, year, source, limit)


@router.get("/v1/procurement/review")
def procurement_review(source: str | None = Query(None, pattern=SOURCE_PATTERN),
                       reason: str | None = Query(None, pattern="^(several_companies|several_parents|other_country|name_prefix)$"),
                       limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)):
    with connect() as conn:
        return report.review(conn, source, reason, limit, offset)
