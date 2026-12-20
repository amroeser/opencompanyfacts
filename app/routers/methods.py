"""Method pages and the public correction log.

    GET /v1/methods                     every metric with its kind, label and a short definition (filter: kind, category, q)
    GET /v1/methods/{code}              one metric: definition, formula, inputs, sources, point in time, known limitations
    GET /v1/known-limitations           the global known limitations and the metrics each affects
    GET /v1/corrections                 the correction log (restatements, corrected readings, withdrawn values, method changes),
                                        newest first, filterable by company, kind, line item and date

Notes: app/methodology.py (app/kpis/catalog.yaml, app/methodology.yaml). Log: app/corrections.py.
Method: docs/methods/methods-and-corrections.md.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Query

from app import methodology
from app.corrections import COMPONENTS, KINDS
from app.db import connect
from app.i18n import lang, pick, tl
from app.main import _company_id

router = APIRouter(tags=["meta"])

KIND_TEXT = {
    "restatement": (("Restated by the issuer", "Vom Emittenten angepasst"),
                    ("A later report of the company shows a different figure for the same year (or the value is flagged restated).",
                     "Ein späterer Bericht des Unternehmens zeigt für dasselbe Jahr eine andere Zahl (oder der Wert ist als angepasst markiert).")),
    "extraction_fix": (("Reading corrected", "Auslesung korrigiert"),
                       ("The same document was read again and gave another value (unit, scale, sign, row or mapping corrected).",
                        "Dasselbe Dokument wurde erneut gelesen und ergab einen anderen Wert (Einheit, Skalierung, Vorzeichen, Zeile oder Zuordnung korrigiert).")),
    "source_change": (("Other source preferred", "Andere Quelle bevorzugt"),
                      ("Another document of the same or an earlier date now provides the value (for example tagged XBRL instead of a PDF table).",
                       "Ein anderes Dokument gleichen oder früheren Datums liefert jetzt den Wert (z. B. getaggtes XBRL statt einer PDF-Tabelle).")),
    "withdrawn": (("Value withdrawn", "Wert zurückgezogen"),
                  ("The value was removed and nothing replaced it (implausible, duplicate or wrong; the checks that flagged it are named).",
                   "Der Wert wurde entfernt und nicht ersetzt (unplausibel, doppelt oder falsch; die auslösenden Prüfungen sind genannt).")),
    "manual": (("Corrected by hand", "Von Hand korrigiert"),
               ("The new value was entered by a maintainer (method 'manual').", "Der neue Wert wurde von einer betreuenden Person eingetragen (Methode 'manual').")),
    "method_change": (("Method or mapping changed", "Methode oder Zuordnung geändert"),
                      ("A new version of a mapping or catalog took effect; values read under it may differ from earlier readings.",
                       "Eine neue Version einer Zuordnung oder eines Katalogs gilt; damit gelesene Werte können von früheren abweichen.")),
}


@router.get("/v1/methods")
def methods_index(kind: str | None = Query(None, pattern="^(line_item|ratio|score|market|reported)$"),
                  category: str | None = Query(None, max_length=40), q: str | None = Query(None, max_length=80)):
    """Every metric with a method note: code, kind, label, category, unit and the first sentence of its definition.
    Kinds: line_item (standardised statements), ratio, score, market (opt-in prices), reported (KPIs as companies report them)."""
    items = methodology.methods(lang())
    if kind:
        items = [e for e in items if e["kind"] == kind]
    if category:
        items = [e for e in items if e.get("category") == category]
    if q:
        ql = q.lower()
        items = [e for e in items if ql in e["code"].lower() or ql in (e["label"] or "").lower()]
    keep = ("code", "kind", "label", "category", "unit", "page", "also")
    out = [{**{k: e.get(k) for k in keep}, "summary": (e.get("definition") or e.get("formula") or "").split(". ")[0][:240],
            "limitations": len(e["limitations"]) + len(e["known_limitations"])} for e in items]
    kinds = {k: sum(1 for e in out if e["kind"] == k) for k in methodology.KINDS}
    return {"total": len(out), "kinds": kinds, "items": out}


@router.get("/v1/methods/{code}")
def method_detail(code: str, kind: str | None = Query(None, pattern="^(line_item|ratio|score|market|reported)$")):
    """Method note of one metric: definition, formula (as computed), inputs, sources, the point in time a value stands for,
    its own known limitations and the global ones that affect it (ids link to /v1/known-limitations). A code that exists
    in two kinds answers with the computed one; `also` names the other (ask with ?kind=)."""
    e = methodology.method(code, lang(), kind)
    if e is None:
        raise HTTPException(404, tl(f"No method note for {code!r}", f"Keine Methodik für {code!r}"))
    return e


@router.get("/v1/known-limitations")
def known_limitations():
    """Known limitations of the data and methods: what is affected, why, how to notice it, and how it is handled.
    `affects` uses selectors: * (everything), kind:<kind>, cat:<category>, code:<metric>, family:<unit family>."""
    return {"items": methodology.known_limitations(lang())}


def _item(r: dict, labels: dict[str, str]) -> dict:
    k = r["kind"]
    comp = COMPONENTS.get(r["component"] or "")
    return {
        "id": r["id"], "kind": k, "kind_label": pick(KIND_TEXT[k][0]), "effective_at": r["effective_at"].isoformat(),
        "company": {"slug": r["slug"], "name": r["company_name"]} if r["slug"] else None,
        "line_item_code": r["line_item_code"],
        "line_item_label": labels.get(r["line_item_code"] or "", (r["line_item_code"] or "").removeprefix("x_").replace("_", " ") or None),
        "fiscal_year": r["fiscal_year"], "fiscal_period": r["fiscal_period"], "consolidation": r["consolidation"],
        "old_value": float(r["old_value"]) if r["old_value"] is not None else None,
        "new_value": float(r["new_value"]) if r["new_value"] is not None else None,
        "old_currency": r["old_currency"], "new_currency": r["new_currency"], "rel_change": r["rel_change"],
        "old_filing": {"id": str(r["old_filing_id"]), "title": r["old_title"], "released": r["old_released"].date().isoformat() if r["old_released"] else None}
        if r["old_filing_id"] else None,
        "new_filing": {"id": str(r["new_filing_id"]), "title": r["new_title"], "released": r["new_released"].date().isoformat() if r["new_released"] else None}
        if r["new_filing_id"] else None,
        "old_method": r["old_method"], "new_method": r["new_method"],
        "old_mapping_version": r["old_mapping_version"], "new_mapping_version": r["new_mapping_version"],
        "component": r["component"], "component_label": pick(comp) if comp else r["component"],
        "version_from": r["version_from"], "version_to": r["version_to"], "values_affected": r["values_affected"],
        "note": r["note"], "method_page": f"/methods/{r['line_item_code']}" if r["line_item_code"] else None,
    }


@router.get("/v1/corrections")
def corrections(company: str | None = Query(None, max_length=120, description="company slug, LEI or id; global method changes are included unless global=false"),
                kind: list[str] | None = Query(None, description="restatement | extraction_fix | source_change | withdrawn | manual | method_change"),
                line_item: str | None = Query(None, max_length=80),
                fiscal_year: int | None = Query(None, ge=1950, le=2100),
                since: str | None = Query(None, description="ISO date or time: effective at or after"),
                until: str | None = Query(None, description="ISO date or time: effective before"),
                min_change: float | None = Query(None, ge=0, description="only value changes of at least this share, e.g. 0.05 = 5 %"),
                include_global: bool = Query(True, alias="global"),
                limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0, le=100000)):
    """The public correction log, newest first. Written automatically (job `corrections`) from the point-in-time
    history of the standardised values: a value replaced by a different one (>= 0.5 % or another currency), or
    withdrawn without replacement, plus every version change of the mappings and catalogs. Unchanged re-reads are not
    listed. Each item names both values, both source filings, the methods and mapping versions, and why (kind)."""
    bad = [k for k in kind or [] if k not in KINDS]
    if bad:
        raise HTTPException(422, tl(f"unknown kind {bad[0]!r}", f"unbekannte Art {bad[0]!r}"))

    def ts(s: str | None, name: str):
        if not s:
            return None
        try:
            return datetime.fromisoformat(s if "T" in s else s + "T00:00:00+00:00")
        except ValueError as e:
            raise HTTPException(422, tl(f"{name} must be an ISO date", f"{name} muss ein ISO-Datum sein")) from e

    p = {"kinds": kind or None, "code": line_item, "fy": fiscal_year, "since": ts(since, "since"), "until": ts(until, "until"),
         "min": min_change, "glob": include_global, "limit": limit, "offset": offset}
    with connect() as conn:
        p["cid"] = _company_id(conn, company) if company else None
        where = """(%(cid)s::uuid is null or vc.company_id = %(cid)s::uuid or (%(glob)s and vc.company_id is null))
                   and (%(cid)s::uuid is not null or %(glob)s or vc.company_id is not null)
                   and (%(code)s::text is null or vc.line_item_code = %(code)s)
                   and (%(fy)s::int is null or vc.fiscal_year = %(fy)s)
                   and (%(since)s::timestamptz is null or vc.effective_at >= %(since)s)
                   and (%(until)s::timestamptz is null or vc.effective_at < %(until)s)
                   and (%(min)s::float8 is null or vc.kind in ('withdrawn', 'method_change') or vc.rel_change is null
                        or abs(vc.rel_change) >= %(min)s)"""
        rows = conn.execute(
            f"""select vc.*, c.slug, c.name as company_name, fo.title as old_title, fo.released_at as old_released,
                       fn.title as new_title, fn.released_at as new_released
                from value_corrections vc
                left join companies c on c.id = vc.company_id
                left join filings fo on fo.id = vc.old_filing_id
                left join filings fn on fn.id = vc.new_filing_id
                where {where} and (%(kinds)s::text[] is null or vc.kind = any(%(kinds)s::text[]))
                order by vc.effective_at desc, vc.id desc limit %(limit)s offset %(offset)s""", p).fetchall()
        counts = {r["kind"]: r["n"] for r in conn.execute(
            f"select vc.kind, count(*) as n from value_corrections vc where {where} group by 1", p).fetchall()}
        status = conn.execute("select scanned_to, updated_at from correction_scan_state").fetchone()
    from app.financials.template import CORE, DERIVED, LABEL_DE
    labels = {c[0]: (LABEL_DE.get(c[0], c[1]) if lang() == "de" else c[1]) for c in CORE}
    labels.update({d[0]: d[1] for d in DERIVED})
    total = sum(v for k, v in counts.items() if not kind or k in kind)
    return {
        "total": total, "counts": {k: counts.get(k, 0) for k in KINDS},
        "kinds": [{"kind": k, "label": pick(KIND_TEXT[k][0]), "explanation": pick(KIND_TEXT[k][1])} for k in KINDS],
        "scanned_to": status["scanned_to"].isoformat() if status else None,
        "updated_at": status["updated_at"].isoformat() if status else None,
        "items": [_item(r, labels) for r in rows],
        "next_offset": offset + limit if offset + limit < total else None,
    }
