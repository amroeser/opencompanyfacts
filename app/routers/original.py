"""Where the web viewer finds the sandboxed original of a filing.

  GET /v1/filings/{id}/original   {renderable, sandbox_url, name, mime, stored, reason}

The URL points at the sandbox origin (app/sandbox.py, SANDBOX_ORIGIN), never at this API: third-party HTML
must not run on our origin.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from app import originals
from app.core.config import settings

router = APIRouter()


class OriginalInfo(BaseModel):
    renderable: bool
    sandbox_url: str | None
    name: str
    mime: str
    stored: bool
    reason: str | None = None


@router.get("/v1/filings/{filing_id}/original", response_model=OriginalInfo, tags=["filings"])
async def filing_original(filing_id: str) -> OriginalInfo:
    """The sandboxed original: a URL on the separate sandbox origin, or why it cannot be shown inline."""
    orig = await run_in_threadpool(originals.resolve, filing_id)
    if not orig:
        raise HTTPException(404, "No original document for this filing")
    url = f"{settings().sandbox_origin}/f/{filing_id}/{orig.name}" if orig.renderable else None
    return OriginalInfo(
        renderable=orig.renderable, sandbox_url=url, name=orig.name, mime=orig.mime, stored=orig.path is not None,
        reason=None if orig.renderable else "Only HTML and XHTML originals are shown inline; download PDFs instead.",
    )
