"""Filing sections, people and governing bodies, red flags.

    GET /v1/filings/{id}/sections               table of contents: key, title, level, standard key, pages, character range
    GET /v1/filings/{id}/sections/{key}         text of one section (by key or standard key), with citation
    GET /v1/companies/{key}/people              management, boards and officers, each with its sources
    GET /v1/companies/{key}/red-flags           red flags of one company, each with rule, explanation and source
    GET /v1/red-flags/screen                    companies by red flag (signals for further reading, not accusations)
"""
from __future__ import annotations

from typing import Literal, get_args

from fastapi import APIRouter, HTTPException, Query

from app.db import connect
from app.i18n import pick, tl
from app.main import _company_id, _uuid_or_none

router = APIRouter()

MAX_SECTION_CHARS = 100_000


def _section_out(s: dict) -> dict:
    return {"key": s["key"], "title": s["title"], "level": s["level"], "std_key": s["std_key"],
            "char_start": s["char_start"], "char_end": s["char_end"], "chars": s["char_end"] - s["char_start"],
            "page_from": s["page_from"], "page_to": s["page_to"], "method": s["method"]}


def _filing_or_404(filing_id: str):
    if not _uuid_or_none(filing_id):
        raise HTTPException(404, tl("Filing not found", "Dokument nicht gefunden"))


@router.get("/v1/filings/{filing_id}/sections", tags=["filings"])
def filing_sections(filing_id: str):
    """Table of contents of the filing's current text. Standard keys (risk_factors, mdna, outlook, remuneration,
    auditor_report, segments, related_parties, governance, ...) mark sections found in 10-K/20-F items or by their
    heading in German and English reports."""
    from app.sections import STD_LABELS, sections_for

    _filing_or_404(filing_id)
    with connect() as conn:
        f, secs = sections_for(conn, filing_id)
    if not f:
        raise HTTPException(404, tl("Filing not found", "Dokument nicht gefunden"))
    return {"filing": {"id": f["id"], "title": f["title"], "company": f["company"], "company_slug": f["slug"],
                       "has_text": bool(f["text_id"])},
            "sections": [_section_out(s) for s in secs],
            "standard": {k: next((s["key"] for s in secs if s["std_key"] == k), None) for k in STD_LABELS},
            "standard_labels": {k: pick(v) for k, v in STD_LABELS.items()}}


@router.get("/v1/filings/{filing_id}/sections/{key}", tags=["filings"])
def filing_section(filing_id: str, key: str, offset: int = Query(0, ge=0, description="Characters into the section"),
                   max_chars: int = Query(20_000, ge=500, le=MAX_SECTION_CHARS)):
    """Text of one section, by its key or by a standard key. Long sections come in parts: pass next_offset as offset."""
    from app.sections import sections_for, text_of

    _filing_or_404(filing_id)
    with connect() as conn:
        f, secs = sections_for(conn, filing_id)
        if not f:
            raise HTTPException(404, tl("Filing not found", "Dokument nicht gefunden"))
        s = next((x for x in secs if x["key"] == key), None) or next((x for x in secs if x["std_key"] == key), None)
        if not s:
            raise HTTPException(404, tl(f"No section '{key}' in this filing", f"Kein Abschnitt '{key}' in diesem Dokument"))
        chunks = conn.execute("select ordinal, char_start, char_end, page_from, content from filing_chunks where filing_id = %s "
                              "and char_end > %s and char_start < %s order by ordinal", (filing_id, s["char_start"], s["char_end"])).fetchall()
    text, complete = text_of(f, chunks)
    start = s["char_start"] + offset
    end = min(s["char_end"], start + max_chars)
    nxt = end - s["char_start"] if end < s["char_end"] else None
    return {"filing": {"id": f["id"], "title": f["title"], "company": f["company"], "company_slug": f["slug"]},
            "section": _section_out(s), "offset": offset, "next_offset": nxt, "truncated": nxt is not None,
            "complete_text": complete, "text": text[start:end],
            "citation": {"filing_id": f["id"], "filing_title": f["title"], "company": f["company"], "page": s["page_from"],
                         "char_start": start, "viewer_url": f"/filings/{f['id']}?at={start}"}}


@router.get("/v1/companies/{key}/people", tags=["companies"])
def company_people(key: str, include_former: bool = Query(False, description="Also people no longer in office")):
    """Management board, supervisory board / board of directors and officers, merged from SEC Forms 3/4/5, the
    annual report and Wikidata. Each person lists every source that names them."""
    from app.people import people_of

    with connect() as conn:
        cid = _company_id(conn, key)
        return people_of(conn, cid, include_former)


@router.get("/v1/companies/{key}/red-flags", tags=["companies"])
def company_red_flags(key: str):
    """Red flags of one company: each with severity, rule, explanation and evidence linking to the source.
    Signals for further reading, not accusations."""
    from app.red_flags import NOTE, flags_of

    with connect() as conn:
        cid = _company_id(conn, key)
        flags = flags_of(conn, cid)
    return {"company_id": cid, "note": pick(NOTE), "count": len(flags), "flags": flags}


FLAGS = Literal["beneish_m", "altman_distress", "non_reliance_8k", "auditor_change_8k", "auditor_change", "going_concern",
                "amended_annual_report", "restated_values", "qc_flags", "late_annual_report", "annual_report_overdue",
                "sanctions_listed", "sanctions_subsidiary", "sanctions_partner"]
FLAG_COUNT = len(get_args(FLAGS))   # the min_flags bound follows the flags that exist


@router.get("/v1/red-flags/screen", tags=["screener"])
def red_flag_screen(flag: list[FLAGS] | None = Query(None, description="Only companies with these flags (any of them)"),
                    severity: Literal["high", "medium", "low"] | None = Query(None, description="Minimum severity"),
                    min_flags: int = Query(1, ge=1, le=FLAG_COUNT), index: str | None = Query(None, max_length=20),
                    country: str | None = Query(None, min_length=2, max_length=2),
                    limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    """Companies with red flags, most severe first. Signals for further reading, not accusations."""
    from app.red_flags import NOTE, localized

    sev = {"high": ["high"], "medium": ["high", "medium"], "low": ["high", "medium", "low"]}[severity or "low"]
    params = {"flags": flag, "sev": sev, "min": min_flags, "index": index, "country": country.upper() if country else None,
              "limit": limit, "offset": offset}
    where = """r.severity = any(%(sev)s) and (%(flags)s::text[] is null or r.flag = any(%(flags)s::text[]))
               and (%(country)s::text is null or c.country_code = %(country)s)
               and (%(index)s::text is null or exists (select 1 from index_members im where im.company_id = c.id
                                                       and im.index_code = upper(%(index)s)))"""
    with connect() as conn:
        rows = conn.execute(
            f"""select c.id::text as company_id, c.slug, c.name, c.country_code, count(*) as n,
                       count(*) filter (where r.severity = 'high') as high, count(*) filter (where r.severity = 'medium') as medium,
                       array_agg(json_build_object('flag', r.flag, 'severity', r.severity, 'title', r.title, 'fiscal_year',
                                 nullif(r.fiscal_year, 0), 'evidence', r.evidence) order by case r.severity when 'high' then 0 when 'medium' then 1 else 2 end) as flags,
                       count(*) over () as total
                from red_flags r join companies c on c.id = r.company_id
                where {where}
                group by c.id having count(*) >= %(min)s
                order by count(*) filter (where r.severity = 'high') desc, count(*) filter (where r.severity = 'medium') desc,
                         count(*) desc, c.name
                limit %(limit)s offset %(offset)s""", params).fetchall()
        totals = conn.execute("select flag, count(*) as n from red_flags group by flag order by n desc").fetchall()
    def _flags(fs: list[dict]) -> list[dict]:      # titles in the request's language; the evidence only served for that
        return [{k: v for k, v in localized(f).items() if k != "evidence"} for f in fs]

    return {"note": pick(NOTE), "total": rows[0]["total"] if rows else 0,
            "items": [{k: (_flags(v) if k == "flags" else v) for k, v in r.items() if k != "total"} for r in rows],
            "flag_counts": {r["flag"]: r["n"] for r in totals}}
