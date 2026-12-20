"""Licensed analyst estimates for one company (consensus, ratings, price targets).

    GET /v1/companies/{key}/estimates            404 "No estimates provider configured" until the operator picks one
    GET /v1/companies/{key}/estimates?refresh=1  bypass the cache (admin only, the provider's quota is the operator's)

The provider and its credentials are set on Settings > Data sources & API keys. Values are licensed to this instance:
every response carries the attribution, and nothing is exported.
"""
from __future__ import annotations

import logging

import httpx
from fastapi import APIRouter, HTTPException, Query, Request

from app.core import auth
from app.db import connect
from app.estimates import EstimatesUnavailable, attribution, get_estimates, provider_name
from app.i18n import tl
from app.main import _company_id

log = logging.getLogger(__name__)
router = APIRouter(tags=["companies"])


def _is_admin(request: Request) -> bool:
    return auth.is_admin_token(request.headers)


@router.get("/v1/companies/{key}/estimates", summary="Analyst consensus, ratings and price targets (licensed provider)")
def company_estimates(key: str, request: Request, refresh: bool = Query(False, description="Bypass the cache (admin only)")):
    if refresh and not _is_admin(request):
        raise HTTPException(403, tl("refresh needs the admin token", "refresh braucht das Admin-Token"))
    with connect() as conn:
        cid = _company_id(conn, key)
    if not provider_name():
        # no open source for independent analyst estimates exists; the company-compiled consensus (issuer IR pages)
        # is served by /v1/companies/{key}/consensus
        raise HTTPException(404, tl("No estimates provider configured. Analyst estimates need a licensed provider; "
                                    f"a consensus compiled by the company itself may be available at /v1/companies/{key}/consensus",
                                    "Kein Anbieter für Analystenschätzungen eingerichtet. Analystenschätzungen brauchen einen lizenzierten "
                                    f"Anbieter; ein vom Unternehmen selbst zusammengestellter Konsens steht womöglich unter "
                                    f"/v1/companies/{key}/consensus bereit"))
    try:
        d = get_estimates(cid, refresh=refresh)
    except EstimatesUnavailable as e:
        status = 404 if e.code in ("no_provider", "no_symbol") else 503
        raise HTTPException(status, str(e)) from e
    except httpx.HTTPStatusError as e:
        log.warning("estimates provider error %s for %s", e.response.status_code, cid)
        raise HTTPException(502, tl(f"The estimates provider answered HTTP {e.response.status_code}",
                                    f"Der Schätzungsanbieter antwortete mit HTTP {e.response.status_code}")) from e
    except httpx.HTTPError as e:
        raise HTTPException(502, tl("The estimates provider could not be reached", "Der Schätzungsanbieter war nicht erreichbar")) from e
    return {"company_id": cid, **d, "attribution": attribution(d["provider"]),
            "licence": tl("Licensed to this instance. Shown here only; never exported or redistributed.",
                          "Für diese Instanz lizenziert. Nur hier gezeigt; nie exportiert oder weitergegeben.")}

