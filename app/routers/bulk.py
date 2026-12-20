"""Bulk download of an index's annual reports for one fiscal year (fix:data-access). Logic: app/bulk_reports.py.

    GET /v1/indices/{code}/reports/summary                 fiscal years with report / text / figure counts
    GET /v1/indices/{code}/reports?fiscal_year=&content=   ZIP (manifest, financials.csv, markdown/) or the manifest as CSV

Never in a download: prices or anything derived from them. Issuer-website text (de_issuer_ir / eu_issuer_ir) only on
an instance whose operator enabled local research mode (OPENCOMPANYFACTS_LOCAL_RESEARCH=1); the ZIP is then labelled
"local research use only".
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Response

from app import bulk_reports as br
from app.db import connect
from app.prices import env

router = APIRouter(tags=["indices"])


def local_research() -> bool:
    return (env("OPENCOMPANYFACTS_LOCAL_RESEARCH") or "").strip().lower() in ("1", "true", "yes")


def _index(conn, code: str) -> dict:
    idx = conn.execute("select code, name from indices where code = upper(%s)", (code,)).fetchone()
    if not idx:
        raise HTTPException(404, "Unknown index")
    return idx


@router.get("/v1/indices/{code}/reports/summary")
def reports_summary(code: str):
    """Per fiscal year: members with an annual report, with converted text, with standardised figures, and how many
    of the reports may be passed on (source licence)."""
    with connect() as conn:
        idx = _index(conn, code)
        rows = conn.execute(
            """select f.fiscal_year, count(distinct f.company_id)::int as companies, count(*)::int as reports,
                      count(*) filter (where exists (select 1 from filing_texts ft where ft.filing_id = f.id and ft.is_current))::int as with_text,
                      count(*) filter (where exists (select 1 from financial_values fv where fv.source_filing_id = f.id and fv.known_to is null))::int as with_financials,
                      count(*) filter (where s.key <> all(%s))::int as redistributable
               from index_members im join filings f on f.company_id = im.company_id
               join filing_types t on t.id = f.filing_type_id join sources s on s.id = f.source_id
               where im.index_code = %s and t.code = 'AR' and f.fiscal_year is not null and f.withdrawn_at is null
               group by f.fiscal_year order by f.fiscal_year desc""", (list(br.RESTRICTED_SOURCES), idx["code"])).fetchall()
        members = conn.execute("select count(*)::int as n from index_members where index_code = %s", (idx["code"],)).fetchone()["n"]
    return {"index": idx["code"], "name": idx["name"], "members": members, "years": rows,
            "local_research": local_research(), "max_zip_members": br.MAX_ZIP_MEMBERS,
            "excluded": ["share prices and values derived from them",
                         "text of issuer-website reports unless local research mode is enabled"]}


@router.get("/v1/indices/{code}/reports", response_class=Response,
            responses={200: {"content": {"application/zip": {}, "text/csv": {}}}})
def reports_download(code: str, fiscal_year: int = Query(..., ge=1990, le=2100),
                     content: Literal["manifest", "financials", "markdown", "all"] = "all",
                     format: Literal["zip", "csv"] = "zip",
                     include_issuer_text: bool = Query(False, description="local research mode only")):
    """All annual reports of the index members for one fiscal year. `format=csv` returns the manifest alone."""
    if include_issuer_text and not local_research():
        raise HTTPException(403, "Issuer-website text is reproduced for research only. The operator can enable it for local "
                                 "use with OPENCOMPANYFACTS_LOCAL_RESEARCH=1, or use the CLI: python -m app.bulk_reports --include-issuer-text")
    with connect() as conn:
        idx = _index(conn, code)
        name = f"opencompanyfacts-{idx['code'].lower()}-{fiscal_year}"
        if format == "csv":
            rows = br.manifest_rows(br.reports(conn, idx["code"], fiscal_year))
            return Response(br._csv(rows, br.MANIFEST_FIELDS), media_type="text/csv; charset=utf-8",
                            headers={"Content-Disposition": f'attachment; filename="{name}-manifest.csv"'})
        members = conn.execute("select count(*)::int as n from index_members where index_code = %s", (idx["code"],)).fetchone()["n"]
        if content in ("markdown", "all") and members > br.MAX_ZIP_MEMBERS:
            raise HTTPException(413, f"{members} members are too many for one ZIP with text; use content=financials or the CLI "
                                     f"(python -m app.bulk_reports --index {idx['code']} --year {fiscal_year})")
        data, stats = br.build_zip(conn, idx["code"], fiscal_year, content, include_issuer_text)
    headers = {"Content-Disposition": f'attachment; filename="{name}.zip"',
               "X-Reports": str(stats["reports"]), "X-Texts": str(stats["texts"])}
    if include_issuer_text:
        headers["X-Usage"] = "local research use only; do not redistribute"
    return Response(data, media_type="application/zip", headers=headers)
