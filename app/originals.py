"""Where the original document of a filing lives, and whether it can be rendered in the sandbox.

Used by the sandbox origin (app/sandbox.py) and by GET /v1/filings/{id}/original. Order of lookup:

1. filing_documents (role 'main'): a stored local file, else its public source URL
2. filings.xbrl.org report URL (fxo_filing_meta.report_url)
3. SEC primary document (sec_filing_meta.primary_doc_url)

Remote originals are fetched only from DOCUMENT_SOURCE_HOSTS. Assets (images, stylesheets) that a document
references relatively are resolved against the document's own folder and must stay inside it.
"""
from __future__ import annotations

import posixpath
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse

from app.core.source_keys import get_key as _source_key
from app.db import connect

OBJECTS = Path(__file__).resolve().parent.parent / "data" / "objects"
DOCUMENT_SOURCE_HOSTS = {"filings.xbrl.org", "www.sec.gov"}
# the operator's declared contact (SEC fair access); same rule as app.main.DOCUMENT_UA
DOCUMENT_UA = _source_key("SEC_USER_AGENT") or "opencompanyfacts-selfhosted (set SEC_USER_AGENT in .env)"
FXO_BASE = "https://filings.xbrl.org"

RENDERABLE = {"application/xhtml+xml", "text/html"}
ASSET_TYPES = {  # the only files a sandboxed document may load next to itself
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
    ".webp": "image/webp", ".svg": "image/svg+xml", ".css": "text/css",
}


@dataclass(frozen=True)
class Original:
    name: str  # file name of the main document
    mime: str
    path: Path | None = None  # local file (stored)
    url: str | None = None  # remote file (public source)

    @property
    def renderable(self) -> bool:
        return self.mime in RENDERABLE


def mime_for(name: str, given: str | None = None) -> str:
    low = name.lower()
    if low.endswith(".xhtml"):
        return "application/xhtml+xml"
    if low.endswith((".htm", ".html")):
        return "text/html"
    if low.endswith(".pdf"):
        return "application/pdf"
    return given or "application/octet-stream"


def _allowed(url: str | None) -> bool:
    return bool(url) and urlparse(url).scheme == "https" and urlparse(url).hostname in DOCUMENT_SOURCE_HOSTS


def resolve(filing_id: str) -> Original | None:
    try:
        fid = str(uuid.UUID(filing_id))
    except ValueError:
        return None
    with connect() as conn:
        d = conn.execute(
            """select storage_key, original_name, mime_type, stored, source_url from filing_documents
               where filing_id = %s and role = 'main' limit 1""", (fid,)).fetchone()
        if d:
            name = d["original_name"] or Path(d["storage_key"] or "document").name
            path = OBJECTS / d["storage_key"] if d["storage_key"] else None
            if d["stored"] and path and path.exists() and path.resolve().is_relative_to(OBJECTS.resolve()):
                return Original(name=name, mime=mime_for(name, d["mime_type"]), path=path)
            if _allowed(d["source_url"]):
                return Original(name=name, mime=mime_for(name, d["mime_type"]), url=d["source_url"])
        x = conn.execute("select report_url from fxo_filing_meta where filing_id = %s", (fid,)).fetchone()
        if x and x["report_url"]:
            url = urljoin(FXO_BASE, x["report_url"])
            if _allowed(url):
                name = posixpath.basename(urlparse(url).path)
                return Original(name=name, mime=mime_for(name), url=url)
        s = conn.execute("select primary_document, primary_doc_url from sec_filing_meta where filing_id = %s", (fid,)).fetchone()
        if s and _allowed(s["primary_doc_url"]):
            name = s["primary_document"] or posixpath.basename(urlparse(s["primary_doc_url"]).path)
            return Original(name=name, mime=mime_for(name), url=s["primary_doc_url"])
    return None


def asset_location(orig: Original, rel: str) -> tuple[str, Path | str] | None:
    """('local', Path) or ('remote', url) for an asset next to the document, or None if not allowed."""
    rel = rel.replace("\\", "/")
    if not rel or rel.startswith("/") or "://" in rel:
        return None
    norm = posixpath.normpath(rel)
    if norm.startswith("..") or norm == ".":
        return None
    if posixpath.splitext(norm)[1].lower() not in ASSET_TYPES:
        return None
    if orig.path is not None:
        base = orig.path.parent.resolve()
        p = (base / norm).resolve()
        return ("local", p) if p.is_relative_to(base) and p.is_file() else None
    if orig.url:
        url = urljoin(orig.url, norm)
        base_dir = posixpath.dirname(urlparse(orig.url).path) + "/"
        if _allowed(url) and urlparse(url).hostname == urlparse(orig.url).hostname and urlparse(url).path.startswith(base_dir):
            return ("remote", url)
    return None
