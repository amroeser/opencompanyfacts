"""Company logo files (freely licensed, from Wikimedia Commons).

- GET /logos/{id}.png      PNG, fits 128 px (validated and re-encoded by app.wikidata_enrich)
- GET /logos/{id}@2x.png   PNG, fits 256 px (falls back to the 128 px file when no larger source exists)
- GET /v1/logos?ids=a,b    which of up to 200 companies have a logo, with versioned URLs

URLs carry ?v=<first 12 hex of sha256>. A request whose v matches the stored hash is served with
`Cache-Control: public, max-age=31536000, immutable`; unversioned requests get one day. ETag = the hash; If-None-Match -> 304.
"""
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse

from app.db import connect
from app.main import _uuid_or_none

OBJECTS = Path(__file__).resolve().parent.parent.parent / "data" / "objects"

router = APIRouter(tags=["companies"])


def logo_url(company_id: str, sha256: str | None) -> str:
    return f"/logos/{company_id}.png" + (f"?v={sha256[:12]}" if sha256 else "")


def _serve(company_id: str, request: Request, v: str | None, two_x: bool):
    cid = _uuid_or_none(company_id)
    if not cid:
        raise HTTPException(404, "Logo not found")
    with connect() as conn:
        row = conn.execute("select logo_path, logo_sha256, logo_has_2x from companies where id = %s", (cid,)).fetchone()
    if not row or not row["logo_path"]:
        raise HTTPException(404, "Logo not found")
    rel = row["logo_path"]
    if two_x and row["logo_has_2x"]:
        rel = rel.removesuffix(".png") + "@2x.png"
    root = OBJECTS.resolve()
    path = (OBJECTS / rel).resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(404, "Logo not found")
    sha = row["logo_sha256"]
    etag = f'"{sha[:16]}{"-2x" if two_x else ""}"' if sha else None
    versioned = bool(sha and v and sha.startswith(v) and len(v) >= 8)
    headers = {
        "Cache-Control": "public, max-age=31536000, immutable" if versioned else "public, max-age=86400",
        "X-Content-Type-Options": "nosniff",
        "Access-Control-Allow-Origin": "*",  # plain images; lets canvas/export use them
        "Cross-Origin-Resource-Policy": "cross-origin",
    }
    if etag:
        headers["ETag"] = etag
        inm = request.headers.get("if-none-match", "")
        if etag in [t.strip().removeprefix("W/") for t in inm.split(",")]:
            return Response(status_code=304, headers=headers)
    return FileResponse(path, media_type="image/png", headers=headers)


@router.get("/logos/{company_id}@2x.png", response_class=FileResponse, include_in_schema=False)
def logo_2x(company_id: str, request: Request, v: str | None = None):
    return _serve(company_id, request, v, True)


@router.get("/logos/{company_id}.png", response_class=FileResponse)
def logo(company_id: str, request: Request, v: str | None = None):
    """PNG logo (≤128 px; `@2x.png` for ≤256 px). Licence and attribution are in the company record."""
    return _serve(company_id, request, v, False)


@router.get("/v1/logos")
def logos_batch(ids: str = Query(..., description="Comma-separated company ids (max 200)")):
    """Logo URLs for many companies in one call (used by list views). Companies without a logo are omitted."""
    wanted = [c for c in (_uuid_or_none(x.strip()) for x in ids.split(",")[:200]) if c]
    if not wanted:
        return {"logos": {}}
    with connect() as conn:
        rows = conn.execute(
            """select id::text, logo_sha256, logo_licence from companies
               where id = any(%s::uuid[]) and logo_path is not null""", ([str(w) for w in wanted],)).fetchall()
    return {"logos": {r["id"]: {"url": logo_url(r["id"], r["logo_sha256"]), "licence": r["logo_licence"]} for r in rows}}
