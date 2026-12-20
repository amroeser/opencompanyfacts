"""Open Company Facts API (vertical slice). Run: .venv/bin/uvicorn app.main:app --port 8765 --reload

Routes follow (subset for build step 1):
  GET /v1/companies/autocomplete   F01 / S01
  GET /v1/companies/{id_or_slug}   S03a
  GET /v1/companies/{id}/filings   S03a / S03b
  GET /v1/filings/{id}             S05
  GET /v1/filings/{id}/markdown    S05 (windowed)
  GET /v1/filings/{id}/document    S05 (original, streamed from storage)
  GET /v1/search                   F05 (full-text over chunks; vectors later)
"""
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel

from app.core import errors as _errors
from app.core import pagination
from app.core.headers import content_disposition
from app.core.config import settings as _settings
from app.deprecation import deprecated as _deprecated
from app.db import connect
from app.i18n import lang, pick, tl

OBJECTS = Path(__file__).resolve().parent.parent / "data" / "objects"

API_DESCRIPTION = """
Open filings, financial statements and market context for teaching and research. Everything here is
read-only and comes from public, licence-checked sources (each record names its source and licence).

## Access and limits
* **Anonymous** use is allowed with a lower rate limit (default 120 requests per minute per client).
* **API keys** raise the limit by tier (`standard` 1,200, `research` 3,000, `enterprise` 6,000 per minute)
  and can carry a daily quota. Send the key in the `X-API-Key` header (or `Authorization: Bearer of_…`).
  Keys in the query string are refused with `400`, because URLs end up in logs.
* Every response carries `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset` (seconds) and
  `RateLimit-Policy`; a `429` adds `Retry-After`.

## Errors
All errors are [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) problem details
(`application/problem+json`) with `type`, `title`, `status`, `detail` (always a string), `instance` and
`request_id`. Validation errors add an `errors` list. Quote the `X-Request-ID` header when you report a problem.

## Caching and pagination
`GET` responses carry a weak `ETag`; send it back as `If-None-Match` to get `304 Not Modified`. `Cache-Control`
depends on how often the data changes (60 s for prices, moves, news and health; 5 min for company pages; 1 h for filed
documents), with `stale-while-revalidate` and `stale-if-error`; answers to requests with an API key are `private`.
List endpoints use `limit`/`offset`; `/v1/filings` also returns an opaque `next_cursor` for stable
keyset paging (pass it back as `cursor`).

## Versioning
The major version is in the path (`/v1`). Within `v1`, changes are additive only: new endpoints, new
optional parameters, new response fields. Clients must ignore unknown fields. A breaking change ships as
`/v2`; the `/v1` endpoint it replaces is marked `deprecated` here and answers with `Deprecation` (RFC 9745) and
`Sunset` (RFC 8594) headers (and a `Link` to its successor) for at least 6 months before removal; after the sunset
date it answers `410 Gone`. A deprecated response field is named in the `Deprecated-Fields` header. The full list
is `GET /v1/deprecations`. The build version is in the `X-API-Version` header.
"""

TAGS = [
    {"name": "companies", "description": "Company directory, profiles, identifiers, peers and logos."},
    {"name": "filings", "description": "Filings (annual and interim reports, notices), their text, documents and tables."},
    {"name": "search", "description": "Full-text and semantic search over filing text."},
    {"name": "financials", "description": "Standardised financial statements, ratios and segments."},
    {"name": "analysis", "description": "Teaching models: cash-flow analysis, DCF, reverse DCF, scores."},
    {"name": "market", "description": "Holders, insiders, dividends and market context (prices are display-only, never exported)."},
    {"name": "keys", "description": "API keys: admin management (ADMIN_TOKEN) and the calling key's own usage."},
    {"name": "meta", "description": "Coverage statistics, health and service metadata."},
]

app = FastAPI(
    title="Open Company Facts API",
    version=_settings().version,
    summary="Open-source filings and financial data for teaching and research.",
    description=API_DESCRIPTION,
    openapi_tags=TAGS,
    contact={"name": "Open Company Facts research project", "url": "https://github.com/amroeser/opencompanyfacts"},
    license_info={"name": "AGPL-3.0-only", "identifier": "AGPL-3.0-only"},
    servers=[{"url": "/", "description": "This server"}],
    docs_url="/v1/docs",
    redoc_url="/v1/redoc",
    openapi_url="/v1/openapi.json",
)
_errors.install(app)


class CompanyHit(BaseModel):
    id: str
    slug: str
    name: str
    country_code: str | None
    lei: str | None
    meta: str
    logo_url: str | None = None


class Industry(BaseModel):
    label: str
    code: str | None = None
    scheme: str | None = None      # sic | wikidata | isic5 | nace2
    source: str | None = None      # e.g. "SEC EDGAR (SIC)", "Wikidata (CC0)"
    url: str | None = None         # where the classification can be checked
    as_of: str | None = None       # date of the reading, when known (Wikidata)


class CompanySource(BaseModel):
    key: str
    name: str
    role: str                      # "filings" or "entity data" / "classification"
    filings: int = 0
    licence: str | None = None
    url: str | None = None


class Logo(BaseModel):
    url: str
    licence: str | None = None
    attribution: str | None = None
    source_url: str | None = None


class Listing(BaseModel):
    ticker: str
    mic: str | None = None
    is_primary: bool = False


class RegistryId(BaseModel):
    """An identifier of the company's home register (Companies House number, EDINET code, DART corp code …)."""
    scheme: str
    label: str
    value: str
    url: str | None = None


REGISTRY_IDS = {  # scheme -> ((label, German label), record URL template or None)
    "uk_company_number": (("Companies House number", "Companies-House-Nummer"), "https://find-and-update.company-information.service.gov.uk/company/{v}"),
    "edinet_code": (("EDINET code", "EDINET-Code"), None),
    "jp_corporate_number": (("Corporate number (Japan)", "Unternehmensnummer (Japan)"), None),
    "dart_corp_code": (("DART corp code", "DART-Unternehmenscode"), None),
    "kr_corporate_number": (("Corporate registration number (Korea)", "Handelsregisternummer (Korea)"), None),
}

# German texts of the filing types and categories (the English is in the database, from the migrations), by code / key
FILING_TYPES_DE = {
    "AR": ("Geschäftsbericht", "Geprüfter Jahresfinanzbericht: Abschluss, Lagebericht, Bestätigungsvermerk des Abschlussprüfers."),
    "IR": ("Zwischenbericht", "Quartals- oder Halbjahresfinanzbericht (verkürzter Zwischenabschluss und Zwischenlagebericht)."),
    "ER": ("Ergebnisveröffentlichung", "Pressemitteilung oder Quartalsmitteilung zu den Ergebnissen eines Berichtszeitraums."),
    "CR": ("Ad-hoc-Bericht", "Bericht über ein wesentliches Ereignis (US-Formular 8-K außer Ergebnissen, Formular 6-K)."),
    "SR": ("Nachhaltigkeitsbericht", "Nachhaltigkeitserklärung oder -bericht: Angaben zu Umwelt, Sozialem und Unternehmensführung "
           "(CSRD-/ESRS-Erklärung, eigenständiger Nachhaltigkeits- oder Klimabericht)."),
    "REM": ("Vergütungsbericht", "Bericht über die Vergütung von Vorstand und Aufsichtsrat (in Deutschland nach § 162 AktG; zehn Jahre "
            "auf der Website des Emittenten vorzuhalten)."),
    "CGS": ("Erklärung zur Unternehmensführung", "Erklärung oder Bericht zur Unternehmensführung, einschließlich der Entsprechenserklärung "
            "zum Corporate-Governance-Kodex."),
    "AGM-INV": ("Einberufung der Hauptversammlung", "Einberufung der Hauptversammlung mit Tagesordnung und Beschlussvorschlägen."),
    "AGM-RES": ("Abstimmungsergebnisse der Hauptversammlung", "Ergebnisse der Abstimmungen zu jedem Tagesordnungspunkt der Hauptversammlung."),
    "DIRS": ("Directors' Dealings", "Geschäfte von Organmitgliedern und Führungskräften in Wertpapieren des Emittenten (US-Formular 4)."),
    "MAJ": ("Bedeutende Beteiligungen", "Mitteilung über eine bedeutende Beteiligung (US Schedule 13D / 13G)."),
    "IP": ("Investorenpräsentation", "Folien oder Factsheet für Investoren und Analysten (Ergebnis-Call, Kapitalmarkttag, Investoren-Factsheet)."),
}
FILING_CATEGORIES_DE = {
    "financial_reporting": "Finanzberichte", "meetings": "Hauptversammlungen", "governance": "Unternehmensführung",
    "equity": "Eigenkapital und Kapitalmaßnahmen", "ownership": "Beteiligungen und Insider", "esg": "Nachhaltigkeit",
    "investor_communication": "Investorenkommunikation", "other": "Sonstiges",
}


def _type_texts(r: dict) -> dict:
    """A filing row (FILING_SQL) with the type name and description in the request's language."""
    de = FILING_TYPES_DE.get(r.get("type_code") or "") if lang() == "de" else None
    return {**r, "type_name": de[0], "type_description": de[1]} if de else r


class Company(BaseModel):
    id: str
    slug: str
    name: str
    legal_name: str | None
    country_code: str | None
    country_name: str | None
    lei: str | None
    cik: str | None
    description: str | None
    listing_status: str
    filings_count: int
    filings_by_year: dict[str, int]
    latest_annual_report_id: str | None
    industry: Industry | None = None
    sources: list[CompanySource] = []
    ticker: str | None = None            # primary ticker
    mic: str | None = None               # exchange of the primary ticker
    isins: list[str] = []
    figi: str | None = None
    composite_figi: str | None = None
    listings: list[Listing] = []
    registry_ids: list[RegistryId] = []
    homepage_url: str | None = None
    homepage_source: str | None = None
    homepage_as_of: str | None = None      # date of the reading, when known (Wikidata)
    logo: Logo | None = None
    oics_code: str | None = None
    oics_confidence: float | None = None
    oics_method: str | None = None
    oics_basis: str | None = None


class Filing(BaseModel):
    id: str
    company_id: str
    company_name: str
    company_slug: str
    title: str
    type_code: str | None
    type_name: str | None
    type_description: str | None
    released_at: str
    fiscal_year: int | None
    fiscal_period: str | None
    period_end: str | None
    status: str
    source_name: str
    source_licence: str
    source_url: str
    has_text: bool
    char_count: int | None
    file_format: str | None = None      # PDF, XHTML (iXBRL), ESEF (iXBRL), HTML, ZIP …
    file_extension: str | None = None   # pdf, xhtml, htm, zip …
    file_size: int | None = None        # bytes, when we hold the original


class SearchHit(BaseModel):
    chunk_id: str
    filing_id: str
    filing_title: str
    company_name: str
    company_slug: str
    section_path: list[str]
    char_start: int
    page_from: int | None = None
    page_to: int | None = None
    snippet: str
    rank: float


def _uuid_or_none(v: str) -> str | None:
    try:
        return str(uuid.UUID(v))
    except ValueError:
        return None


FILING_SQL = r"""
select f.id::text, f.company_id::text, c.name as company_name, c.slug as company_slug, f.title,
       t.code as type_code, t.name as type_name, t.description as type_description,
       to_char(f.released_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI"Z"') as released_at,
       f.fiscal_year, f.fiscal_period, f.period_end::text, f.status,
       s.name as source_name, s.licence as source_licence, f.source_url,
       (ft.id is not null) as has_text, ft.char_count,
       coalesce(
         case when d.mime_type = 'application/pdf' then 'PDF'
              when d.mime_type like '%%xhtml%%' then 'XHTML (iXBRL)'
              when d.mime_type = 'application/zip' then 'ESEF package (ZIP)'
              when d.mime_type = 'text/html' then 'HTML' end,
         case when fm.filing_id is not null then 'ESEF (iXBRL)' end,
         case when sm.primary_document ~* '\.pdf$' then 'PDF'
              when sm.primary_document ~* '\.(htm|html)$' and sm.form ~ '^(10-K|10-Q|20-F|40-F)' then 'HTML (iXBRL)'
              when sm.primary_document ~* '\.(htm|html)$' then 'HTML'
              when sm.primary_document ~* '\.txt$' then 'Text'
              when sm.primary_document ~* '\.xml$' then 'XML' end
       ) as file_format,
       lower(coalesce(substring(d.original_name from '\.([A-Za-z0-9]+)$'),
                      case when fm.filing_id is not null then 'xhtml' end,
                      substring(sm.primary_document from '\.([A-Za-z0-9]+)$'))) as file_extension,
       d.size_bytes as file_size
from filings f
join companies c on c.id = f.company_id
join sources s on s.id = f.source_id
left join filing_types t on t.id = f.filing_type_id
left join filing_texts ft on ft.filing_id = f.id and ft.is_current
left join lateral (select mime_type, size_bytes, original_name from filing_documents
                   where filing_id = f.id and role = 'main' order by created_at limit 1) d on true
left join fxo_filing_meta fm on fm.filing_id = f.id
left join sec_filing_meta sm on sm.filing_id = f.id
"""


@app.get("/v1/companies/autocomplete", response_model=list[CompanyHit], tags=["companies"])
def autocomplete(q: str = Query(min_length=1, max_length=100), limit: int = Query(8, le=10)):
    """Prefix, trigram and identifier match over names, LEIs and other identifiers."""
    q = q.strip()
    with connect() as conn:
        rows = conn.execute(
            r"""select c.id::text, c.slug, c.name, c.country_code, c.lei, c.industry_label,
                      coalesce(co.name, c.country_code, '') as country_name,
                      greatest(similarity(c.name, %(q)s), case when c.name ilike %(prefix)s then 1 else 0 end,
                               case when c.lei = upper(%(q)s) then 2 else 0 end) as score
               from companies c left join countries co on co.alpha_2 = c.country_code
               where c.merged_into_id is null and (c.name ilike %(contains)s or c.name %% %(q)s or c.lei = upper(%(q)s)
                  or exists (select 1 from company_identifiers i where i.company_id = c.id and i.value ilike %(prefix)s))
               order by score desc,
                        (lower(c.name) ~ ('^' || regexp_replace(lower(%(q)s), '[^a-z0-9 ]', '', 'g') || '( |,|\.|$)')) desc,
                        (select count(*) from filings f where f.company_id = c.id) desc, c.name
               limit %(limit)s""",
            {"q": q, "prefix": f"{q}%", "contains": f"%{q}%", "limit": limit},
        ).fetchall()
    return [CompanyHit(id=r["id"], slug=r["slug"], name=r["name"], country_code=r["country_code"], lei=r["lei"],
                       meta=" · ".join(x for x in [r["country_name"], r.get("industry_label") or (f"LEI {r['lei']}" if r["lei"] else None)] if x),
                       logo_url=f"/logos/{r['id']}.png" if r.get("logo_path") else None)
            for r in rows]


@app.get("/v1/companies/{key}", response_model=Company, tags=["companies"])
def company(key: str):
    with connect() as conn:
        c = conn.execute(
            """select c.*, c.id::text as id, co.name as country_name from companies c
               left join countries co on co.alpha_2 = c.country_code
               where c.slug = %s or c.id = %s""",
            (key, _uuid_or_none(key)),
        ).fetchone()
        if not c:
            raise HTTPException(404, tl("Company not found", "Unternehmen nicht gefunden"))
        years = conn.execute(
            "select coalesce(fiscal_year, extract(year from released_at)::int) as y, count(*) as n from filings where company_id = %s and withdrawn_at is null group by 1 order by 1 desc",
            (c["id"],),
        ).fetchall()
        latest_ar = conn.execute(
            """select f.id::text from filings f join filing_types t on t.id = f.filing_type_id
               where f.company_id = %s and t.code = 'AR'
               -- same period: the report readers can open (text loaded) wins over a metadata-only copy (ASML 20-F vs ESEF)
               order by f.period_end desc nulls last,
                        exists (select 1 from filing_texts ft where ft.filing_id = f.id and ft.is_current) desc,
                        f.released_at desc limit 1""",
            (c["id"],),
        ).fetchone()
        src_rows = conn.execute(
            """select s.key, s.name, s.licence, s.url, count(*)::int as n from filings f join sources s on s.id = f.source_id
               where f.company_id = %s and f.withdrawn_at is null group by s.key, s.name, s.licence, s.url order by n desc""",
            (c["id"],),
        ).fetchall()
    sources = [CompanySource(key=r["key"], name=r["name"], role=tl("filings", "Berichte"), filings=r["n"], licence=r["licence"], url=r["url"])
               for r in src_rows]
    if c["lei"]:
        sources.append(CompanySource(key="gleif", name=tl("GLEIF LEI record", "GLEIF-LEI-Datensatz"), role=tl("entity data", "Stammdaten"),
                                     licence="CC0 1.0", url=f"https://search.gleif.org/#/record/{c['lei']}"))
    if c["cik"] and not any(s.key == "sec_edgar" for s in sources):
        sources.append(CompanySource(key="sec_edgar", name=tl("SEC EDGAR company record", "Unternehmensdatensatz bei SEC EDGAR"),
                                     role=tl("entity data", "Stammdaten"), licence=tl("US public domain", "Gemeinfrei (US-Bundesbehörde)"), url=f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={c['cik']}"))
    with connect() as conn:
        idents = conn.execute(
            """select scheme, value, mic, is_primary from company_identifiers
               where company_id = %s and (valid_to is null or valid_to >= current_date)
               order by is_primary desc, scheme, value""", (c["id"],)).fetchall()
    isins = [r["value"] for r in idents if r["scheme"] == "isin"]
    tickers = [r for r in idents if r["scheme"] == "ticker"]
    listings = [Listing(ticker=r["value"], mic=r["mic"], is_primary=r["is_primary"]) for r in tickers]
    primary = next((r for r in tickers if r["is_primary"]), tickers[0] if tickers else None)
    figi = next((r["value"] for r in idents if r["scheme"] == "figi" and r["is_primary"]), next((r["value"] for r in idents if r["scheme"] == "figi"), None))
    cfigi = next((r["value"] for r in idents if r["scheme"] == "composite_figi"), None)
    registry_ids = [RegistryId(scheme=r["scheme"], label=pick(REGISTRY_IDS[r["scheme"]][0]), value=r["value"],
                               url=REGISTRY_IDS[r["scheme"]][1].format(v=r["value"]) if REGISTRY_IDS[r["scheme"]][1] else None)
                    for r in idents if r["scheme"] in REGISTRY_IDS]
    if any(r["scheme"] in ("figi", "composite_figi") for r in idents):
        sources.append(CompanySource(key="openfigi", name=tl("OpenFIGI (identifiers)", "OpenFIGI (Kennungen)"), role=tl("identifiers", "Kennungen"),
                                     licence=tl("see OpenFIGI terms", "siehe Nutzungsbedingungen von OpenFIGI"), url="https://www.openfigi.com"))
    industry = None
    if c.get("industry_label"):
        scheme, ref = c.get("industry_scheme"), c.get("industry_ref")
        url = (f"https://www.wikidata.org/wiki/{ref}" if scheme == "wikidata" and ref else
               f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&SIC={c.get('industry_code')}" if scheme == "sic" else
               f"https://de.wikipedia.org/wiki/{ref}" if ref and (c.get("industry_source") or "").startswith("Wikipedia") else None)
        industry = Industry(label=c["industry_label"], code=c.get("industry_code"), scheme=scheme, source=c.get("industry_source"), url=url,
                            as_of=str(c["industry_as_of"]) if c.get("industry_as_of") else None)
        if scheme == "wikidata":
            sources.append(CompanySource(key="wikidata", name=tl("Wikidata (industry)", "Wikidata (Branche)"), role=tl("classification", "Klassifikation"),
                                         licence="CC0 1.0", url=url))
    return Company(
        id=c["id"], slug=c["slug"], name=c["name"], legal_name=c["legal_name"], country_code=c["country_code"],
        country_name=c["country_name"], lei=c["lei"], cik=c["cik"], description=c["description"],
        listing_status=c["listing_status"], filings_count=sum(r["n"] for r in years),
        filings_by_year={str(r["y"]): r["n"] for r in years}, latest_annual_report_id=latest_ar["id"] if latest_ar else None,
        industry=industry, sources=sources, ticker=primary["value"] if primary else None, mic=primary["mic"] if primary else None,
        isins=isins, figi=figi, composite_figi=cfigi, listings=listings, registry_ids=registry_ids,
        homepage_url=c.get("homepage_url"), homepage_source=c.get("homepage_source"),
        homepage_as_of=str(c["homepage_as_of"]) if c.get("homepage_as_of") else None,
        oics_code=c.get("oics_code"), oics_confidence=float(c["oics_confidence"]) if c.get("oics_confidence") is not None else None,
        oics_method=c.get("oics_method"), oics_basis=c.get("oics_basis"),
        logo=Logo(url=f"/logos/{c['id']}.png", licence=c.get("logo_licence"), attribution=c.get("logo_attribution"),
                  source_url=c.get("logo_source_url")) if c.get("logo_path") else None,
    )


@app.get("/v1/companies/{company_id}/filings", response_model=list[Filing], tags=["filings"])
def company_filings(company_id: str, year: int | None = None, limit: int = Query(50, le=200)):
    cid = _uuid_or_none(company_id)
    if not cid:
        raise HTTPException(400, tl("company_id must be a UUID", "company_id muss eine UUID sein"))
    with connect() as conn:
        rows = conn.execute(
            FILING_SQL + " where f.company_id = %s and (%s::int is null or f.fiscal_year = %s) and f.withdrawn_at is null order by f.released_at desc limit %s",
            (cid, year, year, limit),
        ).fetchall()
    return [Filing(**_type_texts(r)) for r in rows]


@app.get("/v1/filings/{filing_id}", response_model=Filing, tags=["filings"])
def filing(filing_id: str):
    fid = _uuid_or_none(filing_id)
    with connect() as conn:
        r = conn.execute(FILING_SQL + " where f.id = %s", (fid,)).fetchone() if fid else None
    if not r:
        raise HTTPException(404, tl("Filing not found", "Bericht nicht gefunden"))
    return Filing(**_type_texts(r))


@app.get("/v1/filings/{filing_id}/markdown", tags=["filings"], response_class=Response,
         responses={200: {"content": {"text/markdown": {}}}})
def filing_markdown(filing_id: str, offset: int = Query(0, ge=0), limit: int = Query(200_000, ge=1, le=200_000)):
    """Markdown window. Headers: X-Total-Chars, X-Next-Offset (absent at the end)."""
    fid = _uuid_or_none(filing_id)
    with connect() as conn:
        t = conn.execute("select storage_key, status from filing_texts ft join filings f on f.id = ft.filing_id where ft.filing_id = %s and ft.is_current", (fid,)).fetchone() if fid else None
    if not t:
        raise HTTPException(404, tl("No text for this filing yet", "Für diesen Bericht liegt noch kein Text vor"))
    from app.storage import read_text
    try:
        text = read_text(t["storage_key"])  # .md or .md.gz
    except FileNotFoundError:
        raise HTTPException(404, tl("Text file missing on this instance", "Die Textdatei fehlt auf dieser Instanz")) from None
    part = text[offset: offset + limit]
    headers = {"X-Total-Chars": str(len(text))}
    if offset + limit < len(text):
        headers["X-Next-Offset"] = str(offset + limit)
    return Response(part, media_type="text/markdown; charset=utf-8", headers=headers)


@app.get("/v1/filings/{filing_id}/document", tags=["filings"])
def filing_document(filing_id: str):
    """Original file as a download, for every filing whose original is stored here or at an allowed public source
    (filings.xbrl.org, SEC EDGAR). Streamed, never a redirect, so no client header goes to another host.
    To view an HTML original, use the sandboxed copy from GET /v1/filings/{id}/original instead."""
    from app import originals

    orig = originals.resolve(filing_id) if _uuid_or_none(filing_id) else None
    if not orig:
        raise HTTPException(404, tl("No original document for this filing", "Kein Originaldokument zu diesem Bericht"))
    disposition = {"Content-Disposition": content_disposition(orig.name)}
    if orig.path is not None:
        # served as a download: filings are untrusted HTML and must not render on our origin
        return FileResponse(orig.path, media_type="application/octet-stream", filename=orig.name)
    # disk-safe policy: re-downloadable originals are not kept; stream them from the public source
    import httpx
    from fastapi.responses import StreamingResponse
    client = httpx.Client(timeout=60, follow_redirects=False, headers={"User-Agent": originals.DOCUMENT_UA})
    upstream = client.send(client.build_request("GET", orig.url), stream=True)
    if upstream.status_code != 200:
        upstream.close()
        client.close()
        raise HTTPException(502, tl(f"Source returned {upstream.status_code}", f"Die Quelle antwortete mit {upstream.status_code}"))

    def body():
        try:
            yield from upstream.iter_bytes(1 << 16)
        finally:
            upstream.close()
            client.close()
    return StreamingResponse(body(), media_type="application/octet-stream", headers=disposition)


DOCUMENT_SOURCE_HOSTS = {"filings.xbrl.org", "www.sec.gov"}
from app.core.source_keys import get_key as _source_key  # noqa: E402  (Settings › Data sources, else env / .env)

DOCUMENT_UA = _source_key("SEC_USER_AGENT") or "opencompanyfacts-selfhosted (set SEC_USER_AGENT in .env)"  # the operator's contact; SEC fair access asks for one


# ───────────────────────── v2 routes ─────────────────────────

class Stats(BaseModel):
    filings: int
    companies: int
    countries: int
    sources: int
    latest_filing_at: str | None


class CompanyList(BaseModel):
    total: int
    items: list[CompanyHit]


class FilingListItem(Filing):
    country_code: str | None


class FilingList(BaseModel):
    total: int
    items: list[FilingListItem]
    next_cursor: str | None = None  # opaque; pass back as ?cursor= for stable keyset paging


class FilingType(BaseModel):
    code: str
    name: str
    description: str
    category_key: str
    category_name: str


class CategoryCount(BaseModel):
    key: str
    name: str
    count: int


class FinValue(BaseModel):
    value: float
    source_filing_id: str
    concept: str | None
    qc_flags: list[str]


class FinRow(BaseModel):
    code: str
    label: str
    statement: str
    depth: int
    values: dict[str, FinValue]


class FinSource(BaseModel):
    fiscal_year: int
    filing_id: str
    title: str
    released_at: str


class Financials(BaseModel):
    currency: str | None
    years: list[int]
    rows: list[FinRow]
    sources: list[FinSource]


class KeyFigure(BaseModel):
    code: str
    label: str
    value: float
    source_filing_id: str
    concept: str | None
    method: str | None = None   # xbrl | pdf_table | derived ... ("explain this number")
    page: int | None = None     # PDF page of the statement line, when extracted from a PDF
    report_year: int | None = None      # fiscal year of the report the value is from
    from_later_report: bool = False     # the comparative figure of a later report, which may have restated it
    report_title: str | None = None     # that later report


class KeyFigures(BaseModel):
    fiscal_year: int
    period_end: str
    currency: str
    items: list[KeyFigure]


class NeighborRef(BaseModel):
    id: str
    title: str


class Neighbors(BaseModel):
    previous: NeighborRef | None
    next: NeighborRef | None


def _hit(r) -> CompanyHit:
    return CompanyHit(id=r["id"], slug=r["slug"], name=r["name"], country_code=r["country_code"], lei=r["lei"],
                      meta=" · ".join(x for x in [r.get("country_name"), f"LEI {r['lei']}" if r["lei"] else None] if x))


def _company_id(conn, key: str) -> str:
    row = conn.execute("select id::text from companies where slug = %s or id = %s", (key, _uuid_or_none(key))).fetchone()
    if not row:   # a slug the company had before (app.slug_alias: renamed by the transliteration rule)
        row = conn.execute("""select company_id::text as id from slug_aliases where slug = %s
                              and to_regclass('slug_aliases') is not null""", (key,)).fetchone() if _has_slug_aliases(conn) else None
    if not row:
        raise HTTPException(404, tl("Company not found", "Unternehmen nicht gefunden"))
    return row["id"]


def _has_slug_aliases(conn) -> bool:
    from app.slug_alias import _has_aliases
    return _has_aliases(conn)


_STATS_CACHE: dict = {}  # {"at": monotonic seconds, "value": Stats}
STATS_TTL_S = 60  # five counts over the filings table (~0.25 s of database time); the numbers move slowly


@app.get("/v1/stats", response_model=Stats, tags=["meta"])
def stats():
    hit = _STATS_CACHE.get("value")
    if hit is not None and time.monotonic() - _STATS_CACHE["at"] < STATS_TTL_S:
        return hit
    value = _stats_uncached()
    _STATS_CACHE.update(at=time.monotonic(), value=value)
    return value


def _stats_uncached() -> Stats:
    with connect() as conn:
        r = conn.execute(
            """select (select count(*) from filings where withdrawn_at is null) as filings,
                      (select count(*) from companies) as companies,
                      (select count(distinct country_code) from companies where country_code is not null) as countries,
                      (select count(distinct source_id) from filings) as sources,
                      (select to_char(max(released_at) at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI"Z"') from filings) as latest_filing_at""",
        ).fetchone()
    return Stats(**r)


class CompanyRow(BaseModel):
    id: str
    slug: str
    name: str
    country_code: str | None
    country_name: str | None
    lei: str | None
    industry: str | None
    filings: int
    latest_filing_at: str | None
    has_financials: bool
    has_text: bool
    ticker: str | None = None
    logo_url: str | None = None


class CompanyPage(BaseModel):
    total: int
    items: list[CompanyRow]


class Facet(BaseModel):
    value: str
    label: str
    count: int


class CompanyFacets(BaseModel):
    countries: list[Facet]
    industries: list[Facet]


COMPANY_SORT = {
    "name": "c.name asc",
    "filings": "filings desc, c.name asc",
    "latest": "latest_filing_at desc nulls last, c.name asc",
}


@app.get("/v1/companies", response_model=CompanyPage, tags=["companies"])
def companies(q: str | None = Query(None, max_length=100), country: list[str] | None = Query(None),
              industry: list[str] | None = Query(None), oics: str | None = Query(None, max_length=40),
              has_financials: bool | None = None, has_text: bool | None = None,
              index: str | None = Query(None, max_length=20, description="Index code, e.g. DAX, SDAX, SPX"),
              sort: str = Query("filings", pattern="^(name|filings|latest)$"),
              limit: int = Query(50, le=200), offset: int = Query(0, ge=0, le=100_000)):
    """Company directory with filters. Merged duplicates are hidden. `country`/`industry` may repeat or be comma lists."""
    params = {"q": q, "countries": _split(country, upper=True), "industries": _split(industry),
              "oics": oics.upper() if oics else None, "index": index, "limit": limit, "offset": offset}
    where = """ where c.merged_into_id is null
        and (%(q)s::text is null or c.name ilike '%%' || %(q)s || '%%' or c.lei = upper(%(q)s) or c.cik = lpad(%(q)s, 10, '0'))
        and (%(countries)s::text[] is null or c.country_code = any(%(countries)s::text[]))
        and (%(industries)s::text[] is null or c.industry_label = any(%(industries)s::text[]))
        and (%(oics)s::text is null or c.oics_code = %(oics)s or c.oics_code like %(oics)s || '.%%')
        and (%(index)s::text is null or exists (select 1 from index_members im where im.company_id = c.id and im.index_code = upper(%(index)s))) """
    if has_financials is not None:
        where += (" and " if has_financials else " and not ") + "exists (select 1 from financial_values v where v.company_id = c.id and v.known_to is null)"
    if has_text is not None:
        where += (" and " if has_text else " and not ") + "exists (select 1 from filing_texts ft join filings f2 on f2.id = ft.filing_id where f2.company_id = c.id and ft.is_current)"
    with connect() as conn:
        total = conn.execute("select count(*) as n from companies c" + where, params).fetchone()["n"]
        rows = conn.execute(
            """select c.id::text, c.slug, c.name, c.country_code, co.name as country_name, c.lei, c.industry_label as industry,
                      coalesce(fs.n, 0)::int as filings,
                      to_char(fs.latest at time zone 'UTC', 'YYYY-MM-DD') as latest_filing_at,
                      exists (select 1 from financial_values v where v.company_id = c.id and v.known_to is null) as has_financials,
                      exists (select 1 from filing_texts ft join filings f2 on f2.id = ft.filing_id where f2.company_id = c.id and ft.is_current) as has_text,
                      (select i.value from company_identifiers i where i.company_id = c.id and i.scheme = 'ticker'
                        order by i.is_primary desc limit 1) as ticker,
                      case when c.logo_path is not null then '/logos/' || c.id::text || '.png' end as logo_url
               from companies c
               left join countries co on co.alpha_2 = c.country_code
               left join lateral (select count(*) as n, max(released_at) as latest from filings f
                                  where f.company_id = c.id and f.withdrawn_at is null) fs on true"""
            + where + f" order by {COMPANY_SORT[sort]} limit %(limit)s offset %(offset)s", params).fetchall()
    return CompanyPage(total=total, items=[CompanyRow(**r) for r in rows])


@app.get("/v1/company-facets", response_model=CompanyFacets, tags=["companies"])
def company_facets():
    """Countries and industries with company counts, for the directory filters."""
    with connect() as conn:
        countries = conn.execute(
            """select c.country_code as value, coalesce(co.name, c.country_code) as label, count(*)::int as count
               from companies c left join countries co on co.alpha_2 = c.country_code
               where c.merged_into_id is null and c.country_code is not null
               group by 1, 2 order by count desc""").fetchall()
        industries = conn.execute(
            """select industry_label as value, industry_label as label, count(*)::int as count from companies
               where merged_into_id is null and industry_label is not null
               group by 1 order by count desc limit 200""").fetchall()
    return CompanyFacets(countries=[Facet(**r) for r in countries], industries=[Facet(**r) for r in industries])


def _split(values: list[str] | None, upper: bool = False) -> list[str] | None:
    """?x=a&x=b and ?x=a,b both work."""
    out = [v.strip() for raw in (values or []) for v in raw.split(",") if v.strip()]
    if not out:
        return None  # no filter (an empty array would match nothing)
    return [v.upper() for v in out] if upper else out


FORMAT_SQL = {  # file-format filter on the original document (see file_format in FILING_SQL)
    "pdf": r"""(exists (select 1 from filing_documents d2 where d2.filing_id = f.id and d2.mime_type = 'application/pdf')
                or exists (select 1 from sec_filing_meta s2 where s2.filing_id = f.id and s2.primary_document ~* '\.pdf$'))""",
    "esef": r"""(exists (select 1 from fxo_filing_meta m2 where m2.filing_id = f.id)
                 or exists (select 1 from filing_documents d2 where d2.filing_id = f.id and (d2.mime_type like '%%xhtml%%' or d2.mime_type = 'application/zip')))""",
    "html": r"""(exists (select 1 from filing_documents d2 where d2.filing_id = f.id and d2.mime_type = 'text/html')
                 or exists (select 1 from sec_filing_meta s2 where s2.filing_id = f.id and s2.primary_document ~* '\.html?$'))""",
}


def _format_where(formats: list[str] | None) -> str:
    formats = _split(formats)
    unknown = [x for x in (formats or []) if x.lower() not in FORMAT_SQL]
    if unknown:
        raise HTTPException(422, tl(f"unknown format {', '.join(unknown)}; use one of: {', '.join(FORMAT_SQL)}",
                                   f"unbekanntes Format {', '.join(unknown)}; möglich sind: {', '.join(FORMAT_SQL)}"))
    parts = [FORMAT_SQL[x.lower()] for x in (formats or [])]
    return f" and ({' or '.join(parts)}) " if parts else ""


@app.get("/v1/filings", response_model=FilingList, tags=["filings"])
def filings_list(country: list[str] | None = Query(None), type: list[str] | None = Query(None),
                 category: list[str] | None = Query(None), format: list[str] | None = Query(None),
                 from_: str | None = Query(None, alias="from"), to: str | None = None,
                 company_q: str | None = Query(None, max_length=100),
                 limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0, le=50_000),
                 cursor: str | None = Query(None, max_length=200, description="`next_cursor` of the previous page; overrides offset.")):
    """All filings, newest first. `country`, `type` (filing type codes), `category` (category keys) and
    `format` (pdf | esef | html) may repeat (?type=AR&type=SR) or be comma-separated.

    Paging: `offset` works as before; `next_cursor` (keyset) stays stable while new filings arrive."""
    cur = pagination.decode(cursor)
    cursor_id = _uuid_or_none(str(cur["id"])) if cur else None
    if cur and not cursor_id:
        raise HTTPException(400, tl("Invalid cursor; pass the next_cursor value from the previous page unchanged.",
                                    "Ungültiger Cursor; den next_cursor-Wert der vorigen Seite unverändert übergeben."))
    countries = _split(country, upper=True)
    types = _split(type, upper=True)
    cats = _split(category)
    where = """ where f.withdrawn_at is null
                and (%(countries)s::text[] is null or c.country_code = any(%(countries)s::text[]))
                and (%(types)s::text[] is null or t.code = any(%(types)s::text[]))
                and (%(cats)s::text[] is null or t.category_id in (select id from filing_categories where key = any(%(cats)s::text[])))
                and (%(from)s::date is null or f.released_at >= %(from)s::date)
                and (%(to)s::date is null or f.released_at < %(to)s::date + 1)
                and (%(cq)s::text is null or c.name ilike '%%' || %(cq)s || '%%' or c.lei = upper(%(cq)s)) """ + _format_where(format)
    params = {"countries": countries, "types": types, "cats": cats, "from": from_, "to": to, "cq": company_q, "limit": limit,
              "offset": 0 if cursor_id else offset, "cid": cursor_id}
    # keyset: rows after the cursor row in (released_at desc, id asc) order
    keyset = """ and (f.released_at < (select released_at from filings where id = %(cid)s::uuid)
                      or (f.released_at = (select released_at from filings where id = %(cid)s::uuid) and f.id > %(cid)s::uuid)) """ if cursor_id else ""
    with connect() as conn:
        total = conn.execute(
            "select count(*) as n from filings f join companies c on c.id = f.company_id left join filing_types t on t.id = f.filing_type_id" + where,
            params).fetchone()["n"]
        rows = conn.execute(
            FILING_SQL.replace("select f.id::text,", "select c.country_code, f.id::text,", 1) + where + keyset
            + " order by f.released_at desc, f.id limit %(limit)s offset %(offset)s", params).fetchall()
    nxt = pagination.encode({"id": rows[-1]["id"]}) if len(rows) == limit else None
    return FilingList(total=total, items=[FilingListItem(**_type_texts(r)) for r in rows], next_cursor=nxt)


@app.get("/v1/filing-types", response_model=list[FilingType], tags=["filings"])
def filing_types():
    with connect() as conn:
        rows = conn.execute(
            """select t.code, t.name, t.description, c.key as category_key, c.name as category_name
               from filing_types t join filing_categories c on c.id = t.category_id order by c.sort_order, t.name""").fetchall()
    if lang() == "de":
        out = []
        for r in rows:
            name, description = FILING_TYPES_DE.get(r["code"]) or (r["name"], r["description"])
            out.append({**r, "name": name, "description": description,
                        "category_name": FILING_CATEGORIES_DE.get(r["category_key"], r["category_name"])})
        rows = out
    return [FilingType(**r) for r in rows]


@app.get("/v1/companies/{key}/filing-categories", response_model=list[CategoryCount], tags=["filings"])
def filing_categories(key: str):
    with connect() as conn:
        cid = _company_id(conn, key)
        rows = conn.execute(
            """select cat.key, cat.name, count(*)::int as count from filings f
               join filing_types t on t.id = f.filing_type_id join filing_categories cat on cat.id = t.category_id
               where f.company_id = %s and f.withdrawn_at is null group by cat.key, cat.name, cat.sort_order order by cat.sort_order""",
            (cid,)).fetchall()
    total = sum(r["count"] for r in rows)
    de = lang() == "de"
    return [CategoryCount(key="all", name=tl("All", "Alle"), count=total)] + [
        CategoryCount(key=r["key"], name=FILING_CATEGORIES_DE.get(r["key"], r["name"]) if de else r["name"], count=r["count"]) for r in rows]


def _company_filings_v2(company_id: str, category: str | None, type: list[str] | None, from_: str | None, to: str | None,
                        year: int | None, limit: int, formats: list[str] | None = None) -> list[Filing]:
    with connect() as conn:
        cid = _company_id(conn, company_id)
        rows = conn.execute(
            FILING_SQL + """ left join filing_categories cat on cat.id = t.category_id
               where f.company_id = %(cid)s and f.withdrawn_at is null
                 and (%(cat)s::text is null or %(cat)s = 'all' or cat.key = %(cat)s)
                 and (%(types)s::text[] is null or t.code = any(%(types)s::text[]))
                 and (%(from)s::date is null or f.released_at >= %(from)s::date)
                 and (%(to)s::date is null or f.released_at < %(to)s::date + 1)
                 and (%(year)s::int is null or coalesce(f.fiscal_year, extract(year from f.released_at)::int) = %(year)s)"""
            + _format_where(formats) + """
               order by f.released_at desc limit %(limit)s""",
            {"cid": cid, "cat": category, "types": _split(type, upper=True), "from": from_, "to": to, "year": year, "limit": limit}).fetchall()
    return [Filing(**_type_texts(r)) for r in rows]


# replace the slice version of /v1/companies/{id}/filings with the filtered one (same path, more params)
app.router.routes = [r for r in app.router.routes if getattr(r, "path", None) != "/v1/companies/{company_id}/filings"]


@app.get("/v1/companies/{company_id}/filings", response_model=list[Filing], tags=["filings"])
def company_filings_v2(company_id: str, category: str | None = None, type: list[str] | None = Query(None),
                       format: list[str] | None = Query(None),
                       from_: str | None = Query(None, alias="from"), to: str | None = None,
                       year: int | None = None, limit: int = Query(50, le=200)):
    """A company's filings, newest first, filterable by category key, type code, date range and fiscal year."""
    return _company_filings_v2(company_id, category, type, from_, to, year, limit, format)


@app.get("/v1/companies/{key}/peers", response_model=list[CompanyHit], tags=["companies"])
@_deprecated(since="2026-11-01", sunset="2027-05-01", successor="/v1/companies/{key}/peers/industry",
             reason=("Same-country companies are no peers; use the industry peers.",
                     "Unternehmen desselben Landes sind keine Vergleichsunternehmen; bitte die Branchen-Peers verwenden."))
def peers(key: str, limit: int = Query(10, le=50)):
    """Deprecated: same-country companies. Use `/v1/companies/{key}/peers/industry` (industry peers).
    Answers with `Deprecation`, `Sunset` and `Link` headers until removal (app.deprecation)."""

    with connect() as conn:
        cid = _company_id(conn, key)
        rows = conn.execute(
            """select c.id::text, c.slug, c.name, c.country_code, c.lei, co.name as country_name
               from companies c left join countries co on co.alpha_2 = c.country_code
               where c.country_code = (select country_code from companies where id = %s) and c.id <> %s
               order by c.name limit %s""", (cid, cid, limit)).fetchall()
    return [_hit(r) for r in rows]


@app.get("/v1/filings/{filing_id}/neighbors", response_model=Neighbors, tags=["filings"])
def neighbors(filing_id: str):
    fid = _uuid_or_none(filing_id)
    if not fid:
        raise HTTPException(404, tl("Filing not found", "Bericht nicht gefunden"))
    with connect() as conn:
        f = conn.execute("select company_id, released_at, id from filings where id = %s", (fid,)).fetchone()
        if not f:
            raise HTTPException(404, tl("Filing not found", "Bericht nicht gefunden"))
        prev = conn.execute(
            """select id::text, title from filings where company_id = %s and withdrawn_at is null and (released_at, id) < (%s, %s)
               order by released_at desc, id desc limit 1""", (f["company_id"], f["released_at"], f["id"])).fetchone()
        nxt = conn.execute(
            """select id::text, title from filings where company_id = %s and withdrawn_at is null and (released_at, id) > (%s, %s)
               order by released_at, id limit 1""", (f["company_id"], f["released_at"], f["id"])).fetchone()
    return Neighbors(previous=NeighborRef(**prev) if prev else None, next=NeighborRef(**nxt) if nxt else None)


# ───────────────────────── pluggable routers (app/routers/*.py, each exposes `router`) ─────────────────────────
import importlib  # noqa: E402
import pkgutil  # noqa: E402

import app.routers as _routers  # noqa: E402

_before = len(app.router.routes)
for _m in sorted(pkgutil.iter_modules(_routers.__path__), key=lambda m: m.name):
    _mod = importlib.import_module(f"app.routers.{_m.name}")
    if hasattr(_mod, "router"):
        app.include_router(_mod.router)
    if hasattr(_mod, "mount"):
        _mod.mount(app)
# router routes first: specific paths (e.g. /v1/filings/feed.atom) must win over /v1/filings/{filing_id}
_new = app.router.routes[_before:]
app.router.routes[:] = _new + app.router.routes[:_before]
from app import deprecation as _deprecation  # noqa: E402

_deprecation.install(app)  # routes and fields marked @deprecated: headers, OpenAPI flags, /v1/deprecations


# ───────────────────────── health, metrics, middleware ─────────────────────────
from app.core import auth as _auth  # noqa: E402
from app.core.metering import meter as _meter  # noqa: E402
from app.core.middleware import ETag as _ETag  # noqa: E402
from app.core.middleware import Gateway as _Gateway  # noqa: E402
from app.core.middleware import SelectiveGZip as _SelectiveGZip  # noqa: E402
from app.core.observability import setup_logging as _setup_logging  # noqa: E402
from app.core.observability import setup_tracing as _setup_tracing  # noqa: E402


class Health(BaseModel):
    status: str
    version: str


class Ready(Health):
    checks: dict[str, str]


@app.get("/healthz", response_model=Health, tags=["meta"], summary="Liveness (process is up; no dependencies checked)")
def healthz():
    return Health(status="ok", version=_settings().version)


@app.get("/readyz", response_model=Ready, tags=["meta"], summary="Readiness (database reachable)",
         responses={503: {"description": "A dependency is down"}})
def readyz():
    checks = {}
    try:
        with connect() as conn:
            conn.execute("select 1").fetchone()
        checks["database"] = "ok"
    except Exception:  # noqa: BLE001
        checks["database"] = "unavailable"
    ok = all(v == "ok" for v in checks.values())
    body = Ready(status="ok" if ok else "degraded", version=_settings().version, checks=checks)
    return body if ok else JSONResponse(body.model_dump(), status_code=503)


@app.get("/metrics", tags=["meta"], include_in_schema=False)
def metrics(request: Request):
    """Prometheus exposition. Open to trusted IPs, the admin token, or everyone with METRICS_PUBLIC=1."""
    cfg = _settings()
    client = request.client.host if request.client else ""
    if not (cfg.metrics_public or client in cfg.rate_trusted_ips or _auth.is_admin_token(request.headers)):
        raise HTTPException(401, tl("Metrics need the admin token or a trusted network.", "Metriken erfordern das Admin-Token oder ein vertrauenswürdiges Netz."))
    from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
    return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)


def _openapi():
    if app.openapi_schema:
        return app.openapi_schema
    from fastapi.openapi.utils import get_openapi
    schema = get_openapi(title=app.title, version=app.version, summary=app.summary, description=app.description,
                         routes=app.routes, tags=app.openapi_tags, contact=app.contact, license_info=app.license_info,
                         servers=app.servers)
    comps = schema.setdefault("components", {})
    comps.setdefault("securitySchemes", {}).update({
        "ApiKey": {"type": "apiKey", "in": "header", "name": "X-API-Key", "description": "Optional for public reads; raises rate limits."},
        "AdminToken": {"type": "http", "scheme": "bearer", "description": "ADMIN_TOKEN for /v1/admin/* (or a key with admin:keys)."},
    })
    comps.setdefault("schemas", {})["Problem"] = {
        "type": "object", "description": "RFC 9457 problem details",
        "properties": {"type": {"type": "string"}, "title": {"type": "string"}, "status": {"type": "integer"},
                       "detail": {"type": "string"}, "instance": {"type": "string"}, "request_id": {"type": "string"},
                       "errors": {"type": "array", "items": {"type": "object"}}},
        "required": ["type", "title", "status", "detail"]}
    schema["security"] = [{}, {"ApiKey": []}]
    problem_ref = {"application/problem+json": {"schema": {"$ref": "#/components/schemas/Problem"}}}
    for path, ops in schema.get("paths", {}).items():
        for op in ops.values():
            if not isinstance(op, dict):
                continue
            if path.startswith("/v1/admin"):
                op["security"] = [{"AdminToken": []}]
            elif path.startswith("/v1/me"):
                op["security"] = [{"ApiKey": []}]
            resp = op.setdefault("responses", {})
            if "422" in resp:
                resp["422"] = {"description": "Validation error", "content": problem_ref}
            resp.setdefault("429", {"description": "Rate limit or quota exceeded (see Retry-After)", "content": problem_ref})
            resp.setdefault("default", {"description": "Error (problem+json)", "content": problem_ref})
    _deprecation.annotate_openapi(schema)
    app.openapi_schema = schema
    return schema


app.openapi = _openapi

# outermost last: CORS -> Gateway (ids, auth, limits, headers, metrics) -> GZip -> ETag -> routes
_cfg = _settings()
from app.ai.gate import Middleware as _AiGate  # noqa: E402

app.add_middleware(_AiGate)  # innermost: a page view can never reach a model
from app.slug_alias import Middleware as _SlugAlias  # noqa: E402

app.add_middleware(_SlugAlias)  # old company slugs (the name as a slug) reach the company under its current slug
app.add_middleware(_deprecation.Middleware)  # Deprecation / Sunset / Link headers of deprecated routes, 410 after the sunset
from app.i18n import Middleware as _Language  # noqa: E402

app.add_middleware(_Language)  # the language of the texts the server writes (app.i18n)
app.add_middleware(_ETag)
app.add_middleware(_SelectiveGZip)
app.add_middleware(_Gateway)
app.add_middleware(CORSMiddleware, allow_origins=_cfg.cors_origins, allow_origin_regex=_cfg.cors_origin_regex,
                   allow_methods=["GET", "POST", "DELETE"], allow_headers=["*"], max_age=600,
                   expose_headers=["X-Total-Chars", "X-Next-Offset", "X-Request-ID", "X-API-Version", "ETag",
                                   "RateLimit-Limit", "RateLimit-Remaining", "RateLimit-Reset", "RateLimit-Policy",
                                   "Retry-After", "Deprecation", "Sunset", "Link", "Deprecated-Fields"])
_setup_logging()
_setup_tracing(app)
from app.core.lifespan import add_lifespan_hooks  # noqa: E402  (Starlette 1.x has no add_event_handler)

add_lifespan_hooks(app, _meter.start, _meter.stop)
