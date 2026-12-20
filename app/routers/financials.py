"""Financials routes. Owner: financials (financials section).

Backwards compatible with the v2 response (currency, years, rows[].values[year], sources, key-figures shape).
"""
import re
from collections import defaultdict
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import psycopg
from fastapi import APIRouter, HTTPException, Query

from app.db import connect
from app.financials import linkbase as lb
from app.financials.ratios import compute as compute_ratios
from app.financials.ratios import label as ratio_label
from app.financials.template import MAPPING_VERSION
from app.financials.template import label as item_label
from app.i18n import tl
from app.main import KeyFigure, KeyFigures, _company_id

router = APIRouter(tags=["financials"])
PKG_CACHE = Path(__file__).resolve().parents[2] / "data" / "objects" / "esef-packages"
STATEMENT_ORDER = {"IS": 0, "CI": 1, "BS": 2, "CF": 3, "EQ": 4, "SUP": 5}
PERIOD_ORDER = {"FY": 9, "H2": 8, "Q4": 7, "9M": 6, "Q3": 5, "H1": 4, "Q2": 3, "Q1": 2}


def _pkey(fy: int, fp: str, annual_only: bool) -> str:
    return str(fy) if annual_only and fp == "FY" else f"{fy}-{fp}"


def _as_of(as_of: str | None) -> datetime | None:
    if not as_of:
        return None
    try:
        return datetime.fromisoformat(as_of if "T" in as_of else as_of + "T23:59:59+00:00")
    except ValueError as e:
        raise HTTPException(400, tl("as_of must be ISO date or datetime", "as_of muss ein ISO-Datum oder ein ISO-Zeitpunkt sein")) from e


def tree_path(defs: dict[str, tuple[int | None, str | None]], code: str) -> tuple:
    """A line's place in its statement as the path from the top: (parent's order, code), (own order, code). A line's
    sort_order counts among its siblings, so Cost of sales (10, under Revenue) comes after Revenue (10), never before. Pure."""
    path, seen = [], set()
    while code and code not in seen:
        seen.add(code)
        order, parent = defs.get(code, (None, None))
        path.append((order or 0, code))
        code = parent
    return tuple(reversed(path))


def tree_order(conn) -> dict[str, tuple]:
    defs = {r["code"]: (r["sort_order"], r["parent_code"]) for r in conn.execute("select code, sort_order, parent_code from line_item_definitions").fetchall()}
    return {c: tree_path(defs, c) for c in defs}


def _values(conn, cid: str, period: str, from_year: int | None, to_year: int | None, as_of: datetime | None,
            statement: str | None = None) -> list[dict]:
    return conn.execute(
        """select fv.line_item_code as code, d.name as label, d.statement, d.depth, d.parent_code, d.sort_order, d.unit_kind,
                  d.is_derived, d.is_core, fv.fiscal_year, fv.fiscal_period, fv.period_end::text, fv.value, fv.currency,
                  fv.source_filing_id::text, fv.method, fv.qc_flags, fv.is_restated, fv.source_page,
                  coalesce(x.taxonomy || ':' || x.concept, d.concept) as concept,
                  to_char(fv.known_from at time zone 'UTC', 'YYYY-MM-DD') as known_from
           from financial_values fv join line_item_definitions d on d.code = fv.line_item_code
           left join xbrl_facts x on x.id = fv.source_fact_id
           where fv.company_id = %(cid)s
             and (case when %(asof)s::timestamptz is null then fv.known_to is null
                       else fv.known_from <= %(asof)s::timestamptz and (fv.known_to is null or fv.known_to > %(asof)s::timestamptz) end)
             and ((%(period)s = 'annual' and fv.fiscal_period = 'FY') or (%(period)s = 'interim' and fv.fiscal_period <> 'FY') or %(period)s = 'all')
             and (%(fy0)s::int is null or fv.fiscal_year >= %(fy0)s) and (%(fy1)s::int is null or fv.fiscal_year <= %(fy1)s)
             and (%(st)s::text is null or d.statement = %(st)s)""",
        {"cid": cid, "asof": as_of, "period": period, "fy0": from_year, "fy1": to_year, "st": statement}).fetchall()


def _report_years(conn, cid: str) -> dict[str, dict]:
    """The report each current value is from: {filing id: its own fiscal year (the latest year it gives figures for) and title}."""
    return {r["fid"]: r for r in conn.execute(
        """select g.fid::text as fid, g.y, f.title from (
             select source_filing_id as fid, max(fiscal_year)::int as y from financial_values
             where company_id = %s and known_to is null and fiscal_period = 'FY'
               and line_item_code in ('revenue', 'net_income', 'total_assets', 'total_equity') group by 1) g join filings f on f.id = g.fid""", (cid,)).fetchall()}


def _report(reports: dict[str, dict], fid: str, fy: int, period: str = "FY") -> dict:
    """Fields that say whether a value is the comparative figure of a later report (possibly restated), and of which one."""
    r = reports.get(fid)
    later = bool(r and period == "FY" and r["y"] > fy)
    return {"report_year": r["y"] if r and period == "FY" else None, "from_later_report": later, "report_title": r["title"] if later else None}


@router.get("/v1/companies/{key}/financials")
def financials(
    key: str,
    view: Literal["standardized", "as_reported"] = "standardized",
    statement: Literal["IS", "BS", "CF", "CI", "EQ", "SUP", "all"] = "all",
    period: Literal["annual", "interim", "all"] = "annual",
    from_year: int | None = None,
    to_year: int | None = None,
    include: str | None = Query(None, description="comma list: ratios, segments, revisions"),
    as_of: str | None = Query(None, description="point in time (ISO date): values as known then"),
    filing: str | None = Query(None, description="as_reported: filing id (default latest annual or interim filing)"),
) -> dict[str, Any]:
    """Standardised figures (every value names filing, concept and method) or the issuer's own statements."""
    inc = {s.strip() for s in (include or "").split(",") if s.strip()}
    with connect() as conn:
        cid = _company_id(conn, key)
        if view == "as_reported":
            return _as_reported(conn, cid, statement, period, filing)
        when = _as_of(as_of)
        rows = _values(conn, cid, period, from_year, to_year, when, None if statement == "all" else statement)
        periods_raw = sorted({(r["fiscal_year"], r["fiscal_period"], r["period_end"]) for r in rows},
                             key=lambda p: (p[0], PERIOD_ORDER.get(p[1], 0)), reverse=True)
        annual_only = period == "annual"
        reports = _report_years(conn, cid)
        out_rows: dict[str, dict] = {}
        place = tree_order(conn)
        for r in sorted(rows, key=lambda r: (STATEMENT_ORDER.get(r["statement"], 9), place.get(r["code"], ((r["sort_order"] or 0, r["code"]),)))):
            row = out_rows.setdefault(r["code"], {
                "code": r["code"], "label": item_label(r["code"], r["label"]), "statement": r["statement"], "depth": r["depth"],
                "parent_code": r["parent_code"], "unit_kind": r["unit_kind"], "is_derived": r["is_derived"], "is_core": r["is_core"], "values": {}})
            row["values"][_pkey(r["fiscal_year"], r["fiscal_period"], annual_only)] = {
                "value": float(r["value"]), "source_filing_id": r["source_filing_id"], "concept": r["concept"], "method": r["method"],
                "qc_flags": list(r["qc_flags"] or []), "is_restated": r["is_restated"], "known_from": r["known_from"], "page": r["source_page"],
                **_report(reports, r["source_filing_id"], r["fiscal_year"], r["fiscal_period"])}
        if "revisions" in inc:
            revs = conn.execute(
                """select line_item_code as code, fiscal_year, fiscal_period, value, source_filing_id::text,
                          to_char(known_from at time zone 'UTC','YYYY-MM-DD') as known_from, to_char(known_to at time zone 'UTC','YYYY-MM-DD') as known_to
                   from financial_values where company_id = %s and known_to is not null order by known_from""", (cid,)).fetchall()
            for v in revs:
                row = out_rows.get(v["code"])
                k = _pkey(v["fiscal_year"], v["fiscal_period"], annual_only)
                if row and k in row["values"]:
                    row["values"][k].setdefault("revisions", []).append(
                        {"value": float(v["value"]), "source_filing_id": v["source_filing_id"], "known_from": v["known_from"], "known_to": v["known_to"]})
        srcs = conn.execute(
            """select distinct f.fiscal_year, f.id::text as filing_id, f.title, to_char(f.released_at at time zone 'UTC', 'YYYY-MM-DD') as released_at,
                      f.period_end::text, t.code as type_code
               from financial_values fv join filings f on f.id = fv.source_filing_id left join filing_types t on t.id = f.filing_type_id
               where fv.company_id = %s and fv.known_to is null order by released_at desc""", (cid,)).fetchall()
        currency = next((r["currency"] for r in rows if r["unit_kind"] == "monetary" and r["currency"] not in (None, "N/A")), None)
        resp: dict[str, Any] = {
            "currency": currency, "template": "industrial", "mapping_version": MAPPING_VERSION, "view": "standardized", "period": period,
            "years": sorted({p[0] for p in periods_raw if p[1] == "FY"}, reverse=True) if period != "interim" else sorted({p[0] for p in periods_raw}, reverse=True),
            "periods": [{"key": _pkey(fy, fp, annual_only), "fiscal_year": fy, "fiscal_period": fp, "period_end": pe} for fy, fp, pe in periods_raw],
            "rows": list(out_rows.values()),
            "sources": [{"fiscal_year": s["fiscal_year"], "filing_id": s["filing_id"], "title": s["title"], "released_at": s["released_at"],
                         "period_end": s["period_end"], "type_code": s["type_code"]} for s in srcs if s["fiscal_year"] is not None],
        }
        if "ratios" in inc:
            resp["ratios"] = _ratios(conn, cid, from_year, to_year, when)["ratios"]
        if "segments" in inc:
            resp["segments"] = _segments(conn, cid, None, None)["axes"]
        return resp


def _as_reported(conn, cid: str, statement: str, period: str, filing: str | None) -> dict[str, Any]:
    avail = conn.execute(
        """select f.id::text, f.title, f.period_end::text, t.code as type_code, f.fiscal_year
           from filings f join filing_types t on t.id = f.filing_type_id
           where f.company_id = %s and exists (select 1 from statement_roles r where r.filing_id = f.id)
           order by f.period_end desc, f.released_at desc""", (cid,)).fetchall()
    if not avail:
        return {"view": "as_reported", "filing": None, "filings": [], "statements": []}
    if filing:
        chosen = next((a for a in avail if a["id"] == filing), None)
        if not chosen:
            raise HTTPException(404, tl("No as-reported statements for this filing", "Zu dieser Veröffentlichung gibt es keine Abschlüsse in Originalform"))
    else:
        want = "IR" if period == "interim" else "AR"
        chosen = next((a for a in avail if a["type_code"] == want), avail[0])
    roles = conn.execute(
        """select id, role_uri, statement, title, source, source_pages from statement_roles
           where filing_id = %s and (%s = 'all' or statement = %s) order by sort_order""",
        (chosen["id"], statement, statement)).fetchall()
    facts = conn.execute(
        """select taxonomy, concept, period_start, period_end, value, unit from xbrl_facts
           where filing_id = %s and dimensions = '{}'::jsonb""", (chosen["id"],)).fetchall()
    by_concept: dict[str, dict[tuple, float]] = defaultdict(dict)
    for f in facts:
        by_concept[f"{f['taxonomy']}:{f['concept']}"][(f["period_start"], f["period_end"])] = float(f["value"])
    statements = []
    pdf_currency = None
    for r in roles:
        lines = conn.execute(
            """select line_order, taxonomy, concept, label, depth, is_abstract, is_total, negated, line_item_code,
                      values, section, source_page
               from statement_lines where role_id = %s order by line_order""", (r["id"],)).fetchall()
        if r["source"] == "pdf":
            # PDF tables: numbers live on the line (full units, keys like "2025-FY"); never expose a 'pdf' taxonomy
            keys = sorted({k for ln in lines for k in (ln["values"] or {})}, key=lambda k: (int(k.split("-")[0]), PERIOD_ORDER.get(k.split("-")[1], 0) if "-" in k else 9), reverse=True)
            periods = [{"key": k, "start": None, "end": None, "months": 12 if k.endswith("-FY") else None,
                        "fiscal_year": int(k.split("-")[0]), "fiscal_period": k.split("-")[1] if "-" in k else "FY"} for k in keys]
            for ln in lines:
                if pdf_currency is None and ln["section"] and re.search(r"euro|eur\b|€", ln["section"], re.I):
                    pdf_currency = "EUR"
            statements.append({
                "role": r["role_uri"], "statement": r["statement"], "title": r["title"], "source": "pdf",
                "pages": list(r["source_pages"] or []), "periods": periods,
                "lines": [{"order": ln["line_order"], "concept": None if ln["taxonomy"] == "pdf" else f"{ln['taxonomy']}:{ln['concept']}",
                           "label": ln["label"], "depth": ln["depth"], "is_abstract": ln["is_abstract"], "is_total": ln["is_total"],
                           "negated": ln["negated"], "is_extension": False, "line_item_code": ln["line_item_code"],
                           "method": "pdf_table", "page": ln["source_page"],
                           "values": {k: float(v) for k, v in (ln["values"] or {}).items() if v is not None}} for ln in lines]})
            continue
        # columns: periods present on this statement, newest first; instants for BS, durations otherwise
        cols: set[tuple] = set()
        for ln in lines:
            cols.update(by_concept.get(f"{ln['taxonomy']}:{ln['concept']}", {}).keys())
        dur = r["statement"] not in ("BS",)
        cols = {c for c in cols if (c[0] is not None) == dur or r["statement"] == "EQ"}
        # keep columns that carry the statement (>= 30% of the value lines), newest first
        value_lines = [ln for ln in lines if not ln["is_abstract"]] or lines
        cover = {c: sum(1 for ln in value_lines if c in by_concept.get(f"{ln['taxonomy']}:{ln['concept']}", {})) for c in cols}
        cols = {c for c in cols if cover[c] >= max(1, 0.3 * len(value_lines))} or cols
        ordered = sorted(cols, key=lambda c: (c[1], -(c[1] - c[0]).days if c[0] else 0), reverse=True)[:6]
        periods = [{"key": f"{c[0].isoformat() + '/' if c[0] else ''}{c[1].isoformat()}", "start": c[0].isoformat() if c[0] else None,
                    "end": c[1].isoformat(), "months": round(((c[1] - c[0]).days + 1) / 30.44) if c[0] else None} for c in ordered]
        out_lines = []
        for ln in lines:
            vals = by_concept.get(f"{ln['taxonomy']}:{ln['concept']}", {})
            out_lines.append({
                "order": ln["line_order"], "concept": f"{ln['taxonomy']}:{ln['concept']}", "label": ln["label"], "depth": ln["depth"],
                "is_abstract": ln["is_abstract"], "is_total": ln["is_total"], "negated": ln["negated"],
                "is_extension": ln["taxonomy"] != "ifrs-full", "line_item_code": ln["line_item_code"], "method": "xbrl", "page": None,
                "values": {p["key"]: vals.get(c) for p, c in zip(periods, ordered, strict=True) if vals.get(c) is not None}})
        statements.append({"role": r["role_uri"], "statement": r["statement"], "title": r["title"], "source": "xbrl",
                           "periods": periods, "lines": out_lines})
    unit = next((f["unit"] for f in facts if re.fullmatch(r"[A-Z]{3}", f["unit"] or "")), None) or pdf_currency
    if unit is None:  # fall back to the currency of the company's standardised values
        cur = conn.execute(
            """select currency from financial_values where company_id = %s and known_to is null and currency ~ '^[A-Z]{3}$'
               group by currency order by count(*) desc limit 1""", (cid,)).fetchone()
        unit = cur["currency"] if cur else None
    return {"view": "as_reported", "currency": unit,
            "filing": {"id": chosen["id"], "title": chosen["title"], "period_end": chosen["period_end"], "type_code": chosen["type_code"]},
            "filings": [{"id": a["id"], "title": a["title"], "period_end": a["period_end"], "type_code": a["type_code"]} for a in avail],
            "statements": statements}


def _ratios(conn, cid: str, from_year: int | None, to_year: int | None, when: datetime | None) -> dict[str, Any]:
    rows = _values(conn, cid, "annual", None, None, when)
    by_year: dict[int, dict[str, float]] = defaultdict(dict)
    for r in rows:
        by_year[r["fiscal_year"]][r["code"]] = float(r["value"])
    ratios = compute_ratios(dict(by_year))
    years = sorted((y for y in by_year if (from_year is None or y >= from_year) and (to_year is None or y <= to_year)), reverse=True)
    for rt in ratios:
        rt["label"] = ratio_label(rt["code"], rt["label"])
        rt["values"] = {k: v for k, v in rt["values"].items() if int(k) in years}
    used = {c for rt in ratios for v in rt["values"].values() for c in (v.get("inputs") or {})}
    sources, filings = input_sources(conn, [r for r in rows if r["code"] in used])
    return {"years": years, "ratios": ratios, "sources": sources, "filings": filings}


def input_sources(conn, rows: list[dict]) -> tuple[dict[str, dict[str, dict]], dict[str, dict]]:
    """Provenance of every standardised input value ("explain this number", fix:trust): fiscal year -> line item ->
    filing, extraction method, PDF page or XBRL concept; plus a short label per source filing for the viewer link."""
    out: dict[str, dict[str, dict]] = defaultdict(dict)
    for r in rows:
        out[str(r["fiscal_year"])][r["code"]] = {
            "value": float(r["value"]), "label": item_label(r["code"], r["label"]), "filing_id": r["source_filing_id"], "method": r["method"],
            "page": r["source_page"], "concept": r["concept"] or None, "period_end": r["period_end"],
            "known_from": r["known_from"], "qc_flags": list(r["qc_flags"] or [])}
    ids = sorted({r["source_filing_id"] for r in rows if r["source_filing_id"]})
    filings = {}
    if ids:
        for f in conn.execute(
                """select f.id::text, f.title, f.released_at::date::text as released, t.code as type_code, s.name as source
                   from filings f left join filing_types t on t.id = f.filing_type_id left join sources s on s.id = f.source_id
                   where f.id = any(%s::uuid[])""", (ids,)).fetchall():
            filings[f["id"]] = {"title": f["title"], "released": f["released"], "type_code": f["type_code"], "source": f["source"]}
    return dict(out), filings


@router.get("/v1/companies/{key}/ratios")
def ratios(key: str, from_year: int | None = None, to_year: int | None = None, as_of: str | None = None) -> dict[str, Any]:
    """Ratios with formula, inputs and null reasons, from standardised annual values."""
    with connect() as conn:
        cid = _company_id(conn, key)
        return _ratios(conn, cid, from_year, to_year, _as_of(as_of))


@lru_cache(maxsize=64)
def _filing_labels(fxo_id: str) -> dict[str, str]:
    d = PKG_CACHE / fxo_id
    if not d.exists():
        return {}
    tx = lb.parse_members({p.name: p.read_bytes() for p in d.iterdir() if p.is_file() and p.suffix in (".xml", ".xsd")})
    return {q: (lb.label_for(tx, q) or "") for q in tx.labels}


def _segments(conn, cid: str, year: int | None, axis: str | None) -> dict[str, Any]:
    from app.financials.extract import std_label  # IFRS labels (cached in-process)

    facts = conn.execute(
        """select x.concept, x.taxonomy, x.dimensions, x.value, x.unit, f.fiscal_year, f.source_filing_id
           from xbrl_facts x join filings f on f.id = x.filing_id join filing_types t on t.id = f.filing_type_id
           where x.company_id = %(cid)s and t.code = 'AR' and x.period_end = f.period_end and x.period_start is not null
             and x.dimensions <> '{}'::jsonb and (%(year)s::int is null or f.fiscal_year = %(year)s)
             and exists (select 1 from jsonb_object_keys(x.dimensions) k
                         where k ~* '(segment|geograph|productsandservices|majorcustomers)[a-z]*axis$')""",
        {"cid": cid, "year": year}).fetchall()
    axes: dict[str, dict] = {}
    for f in facts:
        dims = f["dimensions"]
        if len(dims) != 1:
            continue  # one axis at a time: cross-sections are left out of the summary
        ax, member = next(iter(dims.items()))
        if axis and ax != axis:
            continue
        labels = _filing_labels(f["source_filing_id"])
        a = axes.setdefault(ax, {"axis": ax, "label": labels.get(ax) or std_label(ax), "members": {}})
        m = a["members"].setdefault(member, {"member": member, "label": labels.get(member) or (std_label(member) if member.startswith("ifrs-full:") else lb.humanize(member)), "values": {}})
        metric = f"{f['taxonomy']}:{f['concept']}"
        mlabel = labels.get(metric) or std_label(metric)
        m["values"].setdefault(metric, {"label": mlabel, "unit": f["unit"], "years": {}})["years"][str(f["fiscal_year"])] = float(f["value"])
    if not axes:
        return {"axes": _report_segments(conn, cid, year, axis)}
    return {"axes": [{**a, "members": list(a["members"].values())} for a in axes.values()]}


def _report_segments(conn, cid: str, year: int | None, axis: str | None) -> list[dict]:
    """Breakdowns read from PDF report text (app.financials_pdf.segments), in the XBRL axes' shape plus their source."""
    try:
        rows = conn.execute(
            """select axis, axis_label, axis_kind, member, metric, value::float8 as value, currency, fiscal_year,
                      filing_id::text, source_page, check_method
               from report_segments where company_id = %(cid)s and (%(year)s::int is null or fiscal_year = %(year)s)
                 and (%(axis)s::text is null or axis = %(axis)s)
               order by fiscal_year desc, axis, sort_order""", {"cid": cid, "year": year, "axis": axis}).fetchall()
    except psycopg.errors.UndefinedTable:  # migration 0048 not applied yet
        conn.rollback()
        return []
    axes: dict[str, dict] = {}
    for r in rows:
        a = axes.setdefault(r["axis"], {"axis": r["axis"], "label": r["axis_label"], "kind": r["axis_kind"], "members": {},
                                        "source": {"method": "pdf_text", "filing_id": r["filing_id"], "page": r["source_page"],
                                                   "check": r["check_method"]}})
        m = a["members"].setdefault(r["member"], {"member": r["member"], "label": r["member"], "values": {}})
        m["values"].setdefault(r["metric"], {"label": tl("Revenue", "Umsatzerlöse"), "unit": r["currency"], "years": {}})["years"][str(r["fiscal_year"])] = r["value"]
    return [{**a, "members": list(a["members"].values())} for a in axes.values()]


@router.get("/v1/companies/{key}/segments")
def segments(key: str, year: int | None = None, axis: str | None = None) -> dict[str, Any]:
    """Business, geographic and product breakdowns from dimensional XBRL facts (annual reports)."""
    with connect() as conn:
        cid = _company_id(conn, key)
        return _segments(conn, cid, year, axis)


@router.get("/v1/companies/{key}/key-figures", response_model=KeyFigures)
def key_figures(key: str):
    wanted = ["revenue", "operating_income", "net_income", "total_assets", "total_equity", "operating_cash_flow", "free_cash_flow"]  # monetary only (the web formats these in millions)
    with connect() as conn:
        cid = _company_id(conn, key)
        latest = conn.execute(
            "select max(fiscal_year) as y from financial_values where company_id = %s and known_to is null and fiscal_period = 'FY' and line_item_code = 'revenue'",
            (cid,)).fetchone()["y"] or conn.execute(
            "select max(fiscal_year) as y from financial_values where company_id = %s and known_to is null and fiscal_period = 'FY'", (cid,)).fetchone()["y"]
        if latest is None:
            raise HTTPException(404, tl("No standardised figures for this company yet", "Für dieses Unternehmen gibt es noch keine standardisierten Kennzahlen"))
        rows = conn.execute(
            """select fv.line_item_code as code, d.name as label, fv.value, fv.currency, fv.period_end::text,
                      fv.source_filing_id::text, coalesce(x.taxonomy || ':' || x.concept, d.description) as concept,
                      fv.method, fv.source_page
               from financial_values fv join line_item_definitions d on d.code = fv.line_item_code
               left join xbrl_facts x on x.id = fv.source_fact_id
               where fv.company_id = %s and fv.fiscal_year = %s and fv.fiscal_period = 'FY' and fv.known_to is null and fv.line_item_code = any(%s)
               order by array_position(%s, fv.line_item_code)""", (cid, latest, wanted, wanted)).fetchall()
        reports = _report_years(conn, cid)
    if not rows:
        raise HTTPException(404, tl("No standardised figures for this company yet", "Für dieses Unternehmen gibt es noch keine standardisierten Kennzahlen"))
    currency = next((r["currency"] for r in rows if r["currency"] not in (None, "N/A")), "EUR")
    return KeyFigures(fiscal_year=latest, period_end=rows[0]["period_end"], currency=currency,
                      items=[KeyFigure(code=r["code"], label=item_label(r["code"], r["label"]), value=float(r["value"]), source_filing_id=r["source_filing_id"], concept=r["concept"],
                                       method=r["method"], page=r["source_page"], **_report(reports, r["source_filing_id"], latest))
                             for r in rows])
