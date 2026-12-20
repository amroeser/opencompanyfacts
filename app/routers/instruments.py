"""Securities of a company and its subsidiaries from ESMA FIRDS (stored by app.instruments), and its debt maturity ladder.

    GET /v1/companies/{key}/instruments?asset_class=equity|debt&status=active|all
    GET /v1/companies/{key}/debt          active debt: totals per currency, maturity ladder, issuing entities
    GET /v1/instruments/{isin}            one instrument and the companies it is listed under

Amounts are issued nominal amounts as reported to FIRDS, in the currency of the instrument; they are never
converted or summed across currencies, and they do not reflect buy-backs or partial redemptions.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, HTTPException, Query

from app.db import connect
from app.i18n import pick, tl
from app.instruments import FIRDS_LIC, GLEIF_LIC
from app.main import _company_id

router = APIRouter(tags=["companies"])

# names and the note as (English, German), resolved per request by sources() and note(); the licences stay as the
# publishers word them
_SOURCES = [{"name": ("ESMA Financial Instruments Reference Data System (FIRDS)", "ESMA-Referenzdatensystem für Finanzinstrumente (FIRDS)"),
             "url": "https://registers.esma.europa.eu/publication/searchRegister?core=esma_registers_firds", "licence": FIRDS_LIC},
            {"name": ("GLEIF level-2 relationship data (issuing subsidiaries)", "GLEIF-Level-2-Beziehungsdaten (emittierende Tochtergesellschaften)"),
             "url": "https://www.gleif.org/en/lei-data/access-and-use-lei-data/level-2-data-who-owns-whom", "licence": GLEIF_LIC}]
_NOTE = ("Reference data as reported to ESMA by EU trading venues: issued nominal amount, coupon, maturity and seniority. "
         "Not included: prices, yields, ratings, buy-backs, call schedules, and bonds without an EU venue. "
         "Subsidiaries are the ultimate children of the company's LEI in GLEIF.",
         "Referenzdaten, wie EU-Handelsplätze sie an die ESMA melden: begebener Nennbetrag, Kupon, Fälligkeit und Rang. "
         "Nicht enthalten: Kurse, Renditen, Ratings, Rückkäufe, Kündigungstermine und Anleihen ohne EU-Handelsplatz. "
         "Tochtergesellschaften sind die untersten Töchter der LEI des Unternehmens bei GLEIF.")


def sources() -> list[dict]:
    return [{**s, "name": pick(s["name"])} for s in _SOURCES]


def note() -> str:
    return pick(_NOTE)
COLS = ("isin", "lei", "issuer_name", "issuer_relation", "full_name", "short_name", "cfi", "asset_class", "debt_type", "currency",
        "maturity_date", "fixed_rate", "floating", "seniority", "nominal_total", "nominal_unit", "first_trade_date", "termination_date",
        "venues", "status", "rca")


def _row(r: dict) -> dict:
    out = {k: r.get(k) for k in COLS}
    for k in ("maturity_date", "first_trade_date", "termination_date"):
        out[k] = out[k].isoformat() if out[k] else None
    for k in ("fixed_rate", "nominal_total", "nominal_unit"):
        out[k] = float(out[k]) if out[k] is not None else None
    return out


def maturity_ladder(items: list[dict], today: date) -> dict:
    """Active debt with a maturity on or after today -> per currency: totals, nominal-weighted coupon and remaining
    years, and amounts per maturity year. Items without nominal amount count, but add nothing to the amounts."""
    by: dict[str, dict] = {}
    for x in items:
        if x["asset_class"] != "debt" or x["status"] != "active":
            continue
        m = date.fromisoformat(x["maturity_date"]) if isinstance(x["maturity_date"], str) else x["maturity_date"]
        if m is not None and m < today:
            continue
        ccy = x["currency"] or "?"
        s = by.setdefault(ccy, {"currency": ccy, "count": 0, "nominal_total": 0.0, "perpetual_or_undated": 0, "years": {}, "_cw": 0.0, "_c": 0.0, "_yw": 0.0, "_y": 0.0})
        s["count"] += 1
        n = x["nominal_total"] or 0.0
        s["nominal_total"] += n
        if x["fixed_rate"] is not None and n:
            s["_cw"] += n
            s["_c"] += n * x["fixed_rate"]
        if m is None:
            s["perpetual_or_undated"] += 1
            continue
        yrs = (m - today).days / 365.25
        if n:
            s["_yw"] += n
            s["_y"] += n * yrs
        y = s["years"].setdefault(m.year, {"year": m.year, "count": 0, "nominal_total": 0.0})
        y["count"] += 1
        y["nominal_total"] += n
    out = []
    # most issues first: nominal amounts in different currencies (some legacy, e.g. ITL) cannot be compared
    for s in sorted(by.values(), key=lambda s: (-s["count"], -s["nominal_total"])):
        out.append({"currency": s["currency"], "count": s["count"], "nominal_total": s["nominal_total"],
                    "weighted_coupon_pct": round(s["_c"] / s["_cw"], 4) if s["_cw"] else None,
                    "weighted_years_to_maturity": round(s["_y"] / s["_yw"], 2) if s["_yw"] else None,
                    "perpetual_or_undated": s["perpetual_or_undated"], "ladder": [s["years"][k] for k in sorted(s["years"])]})
    return {"as_of": today.isoformat(), "by_currency": out}


def _load(conn, key: str, asset_class: str | None, status: str) -> tuple[dict, dict | None, list[dict]]:
    cid = _company_id(conn, key)
    c = conn.execute("select id::text, slug, name, lei from companies where id = %s", (cid,)).fetchone()
    lk = conn.execute("select looked_at, leis, records, instruments, truncated from instrument_lookups where company_id = %s", (cid,)).fetchone()
    rows = conn.execute(
        """select * from instruments where company_id = %s and (%s::text is null or asset_class = %s) and (%s = 'all' or status = 'active')
           order by asset_class desc, maturity_date nulls last, isin""", (cid, asset_class, asset_class, status)).fetchall()
    lookup = None if not lk else {**lk, "looked_at": lk["looked_at"].isoformat()}
    return c, lookup, [_row(r) for r in rows]


@router.get("/v1/companies/{key}/instruments")
def instruments(key: str, asset_class: str | None = Query(None, pattern="^(equity|debt|other)$"), status: str = Query("active", pattern="^(active|all)$")):
    with connect() as conn:
        c, lookup, items = _load(conn, key, asset_class, status)
    return {"company": c, "lookup": lookup, "count": len(items), "items": items, "sources": sources(), "note": note()}


@router.get("/v1/companies/{key}/debt")
def debt(key: str):
    with connect() as conn:
        c, lookup, items = _load(conn, key, "debt", "all")
    issuers: dict[str, dict] = {}
    for x in (x for x in items if x["status"] == "active"):
        i = issuers.setdefault(x["lei"], {"lei": x["lei"], "name": x["issuer_name"] or c["name"], "relation": x["issuer_relation"], "count": 0})
        i["count"] += 1
    # not matured, but no EU venue trades it any more (called, bought back, or delisted): counted, not in the ladder
    gone = sum(1 for x in items if x["status"] == "terminated")
    return {"company": c, "lookup": lookup, **maturity_ladder(items, date.today()), "terminated_before_maturity": gone,
            "issuers": sorted(issuers.values(), key=lambda i: (i["relation"] != "self", -i["count"])), "sources": sources(), "note": note()}


@router.get("/v1/instruments/{isin}")
def instrument(isin: str):
    isin = isin.strip().upper()
    with connect() as conn:
        rows = conn.execute(
            """select i.*, c.id::text cid, c.slug, c.name from instruments i join companies c on c.id = i.company_id
               where i.isin = %s order by (i.issuer_relation = 'self') desc, c.name""", (isin,)).fetchall()
    if not rows:
        raise HTTPException(404, tl(f"{isin} is not among the instruments loaded for companies of this instance",
                                   f"{isin} gehört nicht zu den Instrumenten, die für Unternehmen dieser Instanz geladen sind"))
    return {**_row(rows[0]), "companies": [{"id": r["cid"], "slug": r["slug"], "name": r["name"], "relation": r["issuer_relation"]} for r in rows],
            "sources": sources()}
