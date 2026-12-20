"""Registry of deprecated API routes and fields (app.deprecation): what goes away, since when, until when, and what replaces it."""
from fastapi import APIRouter

from app import deprecation
from app.i18n import lang

router = APIRouter(tags=["meta"])


@router.get("/v1/deprecations")
def deprecations():
    """Every deprecated route and response field with its deprecation date, sunset date, successor and status
    ("deprecated" until the sunset date, then "sunset"). The `Link: rel="deprecation"` header of a deprecated response
    points here (with the entry's anchor). Policy: docs/api-versioning.md."""
    items = [deprecation.describe(d, lang()) for d in sorted(deprecation.REGISTRY, key=lambda d: (d.since, d.path))]
    return {"policy": {"notice_months": 6, "headers": ["Deprecation (RFC 9745)", "Sunset (RFC 8594)", "Link rel=deprecation / sunset / successor-version",
                                                       "Deprecated-Fields"],
                       "after_sunset": "410 Gone (problem+json) for retired routes"},
            "items": items}
