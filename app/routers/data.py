"""Data routes: line items, raw XBRL facts, QC flags, bulk exports, Atom feeds.
Owner:
"""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.db import connect
from app.financials.template import describe as li_description, label as li_name
from app.i18n import pick, tl
from app.main import _company_id

# the same folder as app.exports.EXPORTS; not imported from there, which would load duckdb + pyarrow (~50 MB) into
# every API process for a path
EXPORTS = Path(__file__).resolve().parent.parent.parent / "data" / "exports"

router = APIRouter()
WEB_BASE = (os.environ.get("WEB_BASE_URL") or "http://localhost:3000").rstrip("/")
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
FILE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")


# ───────────────────────── line items ─────────────────────────

class ConceptMapping(BaseModel):
    taxonomy: str
    concept: str
    priority: int
    mapping_version: str


class LineItem(BaseModel):
    code: str
    name: str
    statement: str
    parent_code: str | None
    depth: int
    sort_order: int
    template: str
    description: str
    mappings: list[ConceptMapping]


@router.get("/v1/line-items", response_model=list[LineItem], tags=["financials"])
def line_items(statement: str | None = Query(None, pattern="^(IS|BS|CF|SUP)$")):
    """The open standard line items and the XBRL concepts mapped to each (public, versioned)."""
    with connect() as conn:
        rows = conn.execute(
            """select d.code, d.name, d.statement, d.parent_code, d.depth, d.sort_order, d.template, d.description,
                      coalesce(json_agg(json_build_object('taxonomy', m.taxonomy, 'concept', m.concept, 'priority', m.priority,
                               'mapping_version', m.mapping_version) order by m.priority) filter (where m.id is not null), '[]') as mappings
               from line_item_definitions d left join concept_mappings m on m.line_item_code = d.code
               where (%s::text is null or d.statement = %s)
               group by d.code order by d.sort_order, d.code""",
            (statement, statement),
        ).fetchall()
    return [LineItem(**{**r, "name": li_name(r["code"], r["name"]), "description": li_description(r["description"]) or ""})
            for r in rows]


# ───────────────────────── raw facts ─────────────────────────

class Fact(BaseModel):
    taxonomy: str
    concept: str
    period_start: str | None
    period_end: str
    instant: bool
    dimensions: dict
    unit: str
    value: float | None
    decimals: int | None
    is_extension: bool
    filing_id: str


@router.get("/v1/companies/{key}/facts", response_model=list[Fact], tags=["financials"])
def facts(key: str, concept: str | None = Query(None, max_length=200), taxonomy: str | None = Query(None, max_length=60),
          year: int | None = Query(None, ge=1990, le=2100), limit: int = Query(1000, ge=1, le=5000)):
    """Raw XBRL facts as filed. `concept` accepts `Revenue` or `ifrs-full:Revenue`."""
    if concept and ":" in concept:
        taxonomy, concept = concept.split(":", 1)
    with connect() as conn:
        cid = _company_id(conn, key)
        rows = conn.execute(
            """select x.taxonomy, x.concept, x.period_start::text, x.period_end::text, x.instant, x.dimensions, x.unit,
                      x.value::float8 as value, x.decimals, x.is_extension, x.filing_id::text
               from xbrl_facts x
               where x.company_id = %(cid)s
                 and (%(concept)s::text is null or x.concept = %(concept)s)
                 and (%(tax)s::text is null or x.taxonomy = %(tax)s)
                 and (%(year)s::int is null or extract(year from x.period_end) = %(year)s)
               order by x.period_end desc, x.taxonomy, x.concept limit %(limit)s""",
            {"cid": cid, "concept": concept, "tax": taxonomy, "year": year, "limit": limit},
        ).fetchall()
    return [Fact(**r) for r in rows]


# ───────────────────────── QC flags ─────────────────────────

class QCFlagItem(BaseModel):
    company_id: str
    company_name: str
    company_slug: str
    line_item_code: str
    line_item_name: str
    fiscal_year: int
    fiscal_period: str
    value: float
    currency: str
    flags: list[str]
    reasons: list[str]
    source_filing_id: str
    source_page: int | None


REASONS = {
    "yoy_jump": ("Changes by more than 60% against the previous year; check the source.",
                 "Ändert sich um mehr als 60 % gegenüber dem Vorjahr; bitte die Quelle prüfen."),
    "bs_not_balanced": ("Total assets differ from liabilities plus equity by more than 1%.",
                        "Die Bilanzsumme weicht um mehr als 1 % von Schulden plus Eigenkapital ab."),
    "margin_out_of_range": ("Margin outside the plausible range.", "Marge außerhalb des plausiblen Bereichs."),
    "sign": ("Unexpected sign for this line item.", "Unerwartetes Vorzeichen für diesen Posten."),
    "calc_mismatch": ("Does not add up with its components.", "Stimmt nicht mit der Summe seiner Bestandteile überein."),
}


@router.get("/v1/qc/flags", response_model=list[QCFlagItem], tags=["financials"])
def qc_flags(company: str | None = None, limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0)):
    """Standardised values that failed a plausibility check. They are shown with a warning, never silently corrected."""
    with connect() as conn:
        cid = _company_id(conn, company) if company else None
        rows = conn.execute(
            """select fv.company_id::text, c.name as company_name, c.slug as company_slug, fv.line_item_code,
                      d.name as line_item_name, fv.fiscal_year, fv.fiscal_period, fv.value::float8 as value, fv.currency,
                      fv.qc_flags as flags, fv.source_filing_id::text, fv.source_page
               from financial_values fv join companies c on c.id = fv.company_id
               join line_item_definitions d on d.code = fv.line_item_code
               where fv.known_to is null and fv.qc_status = 'flagged' and (%s::uuid is null or fv.company_id = %s::uuid)
               order by c.name, fv.fiscal_year desc, d.sort_order limit %s offset %s""",
            (cid, cid, limit, offset),
        ).fetchall()
    out = []
    for r in rows:
        flags = list(r["flags"] or [])
        out.append(QCFlagItem(**{**r, "line_item_name": li_name(r["line_item_code"], r["line_item_name"]), "flags": flags,
                                 "reasons": [pick(REASONS.get(f, f)) for f in flags]}))
    return out


# ───────────────────────── exports ─────────────────────────

class ExportFile(BaseModel):
    name: str
    table: str | None
    format: str
    rows: int | None
    bytes: int
    sha256: str
    url: str


class ExportSnapshot(BaseModel):
    date: str
    generated_at: str
    licence: str
    notes: str | None = None
    files: list[ExportFile]


def _listed(f: dict) -> bool:
    """Snapshots built before the exporter left out empty and internal tables (app.exports) are shown by the same rule."""
    from app.exports import INTERNAL_SUFFIXES
    t = f.get("table")
    return not t or (f.get("rows") != 0 and not t.endswith(INTERNAL_SUFFIXES))


@router.get("/v1/exports", response_model=list[ExportSnapshot], tags=["data"])
def exports():
    """Bulk snapshots (Parquet per table + one DuckDB file), newest first."""
    out = []
    if EXPORTS.exists():
        for d in sorted((p for p in EXPORTS.iterdir() if p.is_dir() and DAY_RE.match(p.name)), reverse=True):
            mf = d / "manifest.json"
            if not mf.exists():
                continue
            m = json.loads(mf.read_text(encoding="utf-8"))
            files = [ExportFile(**{k: f.get(k) for k in ("name", "table", "format", "rows", "bytes", "sha256")}, url=f"/exports/{d.name}/{f['name']}")
                     for f in m["files"] if _listed(f)]
            out.append(ExportSnapshot(date=m["date"], generated_at=m["generated_at"], licence=m["licence"], notes=m.get("notes"), files=files))
    return out


@router.get("/exports/{day}/{file}", tags=["data"])
def export_file(day: str, file: str):
    """Serve one export file. Only names listed in that day's manifest are served (no path tricks)."""
    if not DAY_RE.match(day) or not FILE_RE.match(file) or ".." in file:
        raise HTTPException(404, tl("Not found", "Nicht gefunden"))
    # the path is built only from names found on disk and in the manifest, never from the request itself
    folder = next((d for d in EXPORTS.iterdir() if d.is_dir() and d.name == day), None) if EXPORTS.is_dir() else None
    mf = folder / "manifest.json" if folder else None
    if not mf or not mf.is_file():
        raise HTTPException(404, tl("Not found", "Nicht gefunden"))
    listed = [f["name"] for f in json.loads(mf.read_text(encoding="utf-8"))["files"]] + ["manifest.json"]
    name = next((n for n in listed if n == file and FILE_RE.match(n)), None)
    target = (folder / name).resolve() if name else None
    if not target or not target.is_relative_to(EXPORTS.resolve()) or not target.is_file():
        raise HTTPException(404, tl("Not found", "Nicht gefunden"))
    media = {"parquet": "application/vnd.apache.parquet", "duckdb": "application/octet-stream", "csv": "text/csv",
             "txt": "text/plain", "json": "application/json"}.get(name.rsplit(".", 1)[-1], "application/octet-stream")
    return FileResponse(target, media_type=media, filename=name)


# ───────────────────────── Atom feeds ─────────────────────────

ATOM = "http://www.w3.org/2005/Atom"
ET.register_namespace("", ATOM)


def _atom(feed_id: str, title: str, self_url: str, alt_url: str, entries: list[dict]) -> Response:
    def el(parent, tag, text=None, **attrs):
        e = ET.SubElement(parent, f"{{{ATOM}}}{tag}", attrs)
        if text is not None:
            e.text = text
        return e

    feed = ET.Element(f"{{{ATOM}}}feed")
    el(feed, "id", feed_id)
    el(feed, "title", title)
    updated = max((e["updated"] for e in entries), default=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    el(feed, "updated", updated)
    el(feed, "link", rel="self", type="application/atom+xml", href=self_url)
    el(feed, "link", rel="alternate", type="text/html", href=alt_url)
    author = el(feed, "author")
    el(author, "name", "opencompanyfacts")
    el(feed, "generator", "opencompanyfacts")
    for e in entries:
        entry = el(feed, "entry")
        el(entry, "id", f"urn:uuid:{e['id']}")
        el(entry, "title", e["title"])
        el(entry, "updated", e["updated"])
        el(entry, "published", e["updated"])
        el(entry, "link", rel="alternate", type="text/html", href=f"{WEB_BASE}/filings/{e['id']}")
        el(entry, "link", rel="related", href=e["source_url"], title=tl("Original at source", "Original bei der Quelle"))
        el(entry, "summary", e["summary"])
        if e.get("category"):
            el(entry, "category", term=e["category"])
    body = ET.tostring(feed, encoding="utf-8", xml_declaration=True)
    return Response(body, media_type="application/atom+xml; charset=utf-8")


FEED_SQL = """
select f.id::text as id, c.name || ': ' || f.title as title, c.name as company_name, f.title as filing_title,
       to_char(f.released_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') as updated, f.source_url,
       t.code as type_code, t.name as type_name, s.name as source_name, c.country_code
from filings f join companies c on c.id = f.company_id join sources s on s.id = f.source_id
left join filing_types t on t.id = f.filing_type_id
where f.withdrawn_at is null
"""


def _entries(rows) -> list[dict]:
    return [{"id": r["id"], "title": r["title"], "updated": r["updated"], "source_url": r["source_url"],
             "summary": tl(f"{r['type_name'] or 'Filing'} from {r['company_name']} ({r['country_code'] or 'unknown country'}). Source: {r['source_name']}.",
                           f"{r['type_name'] or 'Veröffentlichung'} von {r['company_name']} ({r['country_code'] or 'Land unbekannt'}). Quelle: {r['source_name']}."),
             "category": r["type_code"]} for r in rows]


@router.get("/v1/companies/{key}/feed.atom", tags=["feeds"], response_class=Response,
            responses={200: {"content": {"application/atom+xml": {}}}})
def company_feed(key: str, limit: int = Query(50, ge=1, le=200)):
    """Atom feed of one company's filings (newest first)."""
    with connect() as conn:
        cid = _company_id(conn, key)
        c = conn.execute("select name, slug from companies where id = %s", (cid,)).fetchone()
        rows = conn.execute(FEED_SQL + " and f.company_id = %s order by f.released_at desc limit %s", (cid, limit)).fetchall()
    return _atom(f"urn:uuid:{cid}", tl(f"{c['name']}: filings on Open Company Facts", f"{c['name']}: Veröffentlichungen auf Open Company Facts"), f"{WEB_BASE.replace(':3000', ':8765')}/v1/companies/{c['slug']}/feed.atom",
                 f"{WEB_BASE}/companies/{c['slug']}", _entries(rows))


# `/v1/filings/feed.atom` is shadowed by `/v1/filings/{filing_id}` (declared earlier in app.main) until main
# includes routers first or constrains filing_id to UUIDs; `/v1/feeds/filings.atom` always works.
@router.get("/v1/feeds/filings.atom", tags=["feeds"], response_class=Response,
            responses={200: {"content": {"application/atom+xml": {}}}})
@router.get("/v1/filings/feed.atom", tags=["feeds"], response_class=Response, include_in_schema=False)
def filings_feed(country: str | None = Query(None, max_length=60), type: str | None = Query(None, max_length=20),
                 limit: int = Query(50, ge=1, le=200)):
    """Atom feed of new filings, filterable by country (comma-separated ISO codes) and filing type code."""
    countries = [x.strip().upper() for x in country.split(",") if x.strip()] if country else None
    with connect() as conn:
        rows = conn.execute(
            FEED_SQL + " and (%s::text[] is null or c.country_code = any(%s::text[])) and (%s::text is null or t.code = %s)"
            " order by f.released_at desc limit %s",
            (countries, countries, type, type, limit),
        ).fetchall()
    label = " · ".join(x for x in [", ".join(countries) if countries else None, type] if x)
    return _atom("urn:opencompanyfacts:filings" + (f":{label}" if label else ""), tl("New filings on Open Company Facts", "Neue Veröffentlichungen auf Open Company Facts") + (f" ({label})" if label else ""),
                 f"{WEB_BASE.replace(':3000', ':8765')}/v1/feeds/filings.atom", f"{WEB_BASE}/filings", _entries(rows))
