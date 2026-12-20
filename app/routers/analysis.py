"""Analysis routes: cash-flow quality analysis and DCF valuation. Method: docs/methods/analysis.md."""
from __future__ import annotations

from typing import Literal

import httpx
from fastapi import APIRouter, Body, HTTPException, Query
from pydantic import BaseModel, Field

from app.analysis import cashflow as cf
from app.analysis import dcf, loaders, suitability
from app.analysis import reference as ref
from app.db import connect
from app.i18n import tl
from app.main import _company_id

router = APIRouter(tags=["analysis"])


class DcfOverrides(BaseModel):
    """Every field optional; omitted fields fall back to the company's history or public reference data."""
    base_year: int | None = None
    years: int | None = Field(None, ge=3, le=10)
    growth_start: float | None = Field(None, ge=-0.5, le=1.0)
    terminal_growth: float | None = Field(None, ge=-0.02, le=0.06)
    margin_start: float | None = Field(None, ge=-1.0, le=1.0)
    margin_target: float | None = Field(None, ge=-1.0, le=1.0)
    tax_rate: float | None = Field(None, ge=0.0, le=0.6)
    capex_pct: float | None = Field(None, ge=0.0, le=1.0)
    da_pct: float | None = Field(None, ge=0.0, le=1.0)
    nwc_pct: float | None = Field(None, ge=-1.0, le=1.0)
    wacc: float | None = Field(None, ge=0.01, le=0.3)
    risk_free: float | None = Field(None, ge=-0.02, le=0.2)
    erp: float | None = Field(None, ge=0.0, le=0.2)
    unlevered_beta: float | None = Field(None, ge=0.1, le=3.0)
    industry: str | None = None
    debt_to_equity: float | None = Field(None, ge=0.0, le=10.0)
    credit_spread: float | None = Field(None, ge=0.0, le=0.2)
    cost_of_debt: float | None = Field(None, ge=0.0, le=0.3)
    ronic: float | None = Field(None, ge=0.01, le=1.0)
    terminal_method: Literal["gordon", "multiple"] | None = None
    exit_multiple: float | None = Field(None, ge=1.0, le=60.0)
    mid_year: bool | None = None
    net_debt: float | None = None
    include_pensions: bool | None = None
    shares: float | None = Field(None, gt=0)
    price: float | None = Field(None, gt=0, description="price per share in the reporting currency; overrides the stored price")
    use_market: bool | None = Field(None, description="false: ignore stored prices (book-value weights, as before)")


def _load(key: str):
    with connect() as conn:
        cid = _company_id(conn, key)
    company, series, cur = loaders.load(cid)
    if not series:
        raise HTTPException(404, tl("No standardised figures for this company yet", "Für dieses Unternehmen gibt es noch keine standardisierten Kennzahlen"))
    return company, series, cur


@router.get("/v1/companies/{key}/analysis/cashflow")
def cashflow_analysis(key: str, years: int = Query(10, ge=2, le=20)):
    """Cash-flow quality per year (oldest first): cash conversion, FCF, FCF margin, capex/D&A, Sloan accruals, ΔNWC, ROIC, flags."""
    company, series, cur = _load(key)
    out = cf.analyse(series, max_years=years)
    if not out["rows"]:
        raise HTTPException(404, tl("Not enough cash-flow data for this company",
                                    "Für dieses Unternehmen gibt es nicht genug Cashflow-Daten"))
    return {"company": {"id": company["id"], "slug": company["slug"], "name": company["name"]}, "currency": cur,
            "is_financial": bool(suitability.kind(company, series)), **out,
            "method": "docs/methods/analysis.md#cash-flow-analysis"}


def _market(company: dict, cur: str | None, price: float | None = None, use_market: bool | None = None) -> dict | None:
    """User price > stored price (opt-in provider, converted to the reporting currency) > None."""
    if price:
        return {"price": float(price), "source": "user", "currency": cur, "date": None,
                "note": tl("price entered by the user; not stored", "vom Nutzer eingegebener Kurs; nicht gespeichert")}
    if use_market is False:
        return None
    from app.analysis.prices import market_snapshot
    with connect() as conn:
        snap = market_snapshot(conn, company["id"], cur)
        if snap and snap.get("price"):
            from app import current
            c = current.load(conn, company["id"])
            if c.currency == cur:
                snap["current"] = c
        return snap


def _run_dcf(key: str, overrides: DcfOverrides) -> dict:
    company, series, cur = _load(key)
    if why := suitability.not_applicable(company, series):
        raise HTTPException(422, why)
    o = overrides.model_dump(exclude_none=True)
    market = _market(company, cur, o.pop("price", None), o.pop("use_market", None))
    try:
        inp, assumptions, notes = loaders.build_inputs(series, cur, company, o, market=market)
        val = dcf.valuation(inp)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return {"company": {"id": company["id"], "slug": company["slug"], "name": company["name"], "country": company["country_code"]},
            "currency": cur, "base_year": inp.base_year, "overrides": o, "notes": notes, "assumptions": assumptions,
            "history_fcff": loaders.history_fcff(series, inp.tax_rate), **val,
            "market": loaders.market_block(market, val, inp, series),
            "method": "docs/methods/analysis.md#dcf-valuation"}


@router.get("/v1/companies/{key}/analysis/dcf")
def dcf_get(key: str,
            years: int | None = None, growth_start: float | None = None, terminal_growth: float | None = None,
            margin_start: float | None = None, margin_target: float | None = None, tax_rate: float | None = None,
            capex_pct: float | None = None, da_pct: float | None = None, nwc_pct: float | None = None,
            wacc: float | None = None, risk_free: float | None = None, erp: float | None = None,
            unlevered_beta: float | None = None, industry: str | None = None, debt_to_equity: float | None = None,
            credit_spread: float | None = None, cost_of_debt: float | None = None, ronic: float | None = None,
            terminal_method: Literal["gordon", "multiple"] | None = None, exit_multiple: float | None = None,
            mid_year: bool | None = None, net_debt: float | None = None, include_pensions: bool | None = None,
            shares: float | None = None, base_year: int | None = None, price: float | None = None,
            use_market: bool | None = None):
    """DCF with default assumptions; any assumption can be overridden via query parameters (decimals: 0.02 = 2%)."""
    params = {k: v for k, v in locals().items() if k != "key"}
    try:
        overrides = DcfOverrides(**params)
    except Exception as e:  # pydantic validation -> 422 with readable message
        raise HTTPException(422, str(e)) from e
    return _run_dcf(key, overrides)


@router.post("/v1/companies/{key}/analysis/dcf")
def dcf_post(key: str, overrides: DcfOverrides = Body(default_factory=DcfOverrides)):
    """Same as GET, with assumptions in a JSON body."""
    return _run_dcf(key, overrides)


@router.post("/v1/companies/{key}/analysis/cashflow")
def cashflow_post(key: str, body: dict = Body(default_factory=dict)):
    return cashflow_analysis(key, int(body.get("years", 10)))


@router.get("/v1/reference/rates")
def reference_rates(currency: str = "EUR", country: str | None = Query(None, description="ISO alpha-2, e.g. DE")):
    """Risk-free rate (ECB / US Treasury), equity risk premium and tax rate (Damodaran), default unlevered beta."""
    name = None
    if country:
        with connect() as conn:
            row = conn.execute("select name from countries where alpha_2 = upper(%s)", (country,)).fetchone()
            name = row["name"] if row else None
    snap = ref.snapshot(currency, name, country)
    for v in snap.values():
        if isinstance(v, dict):
            v.pop("_fetched_ts", None)
    return snap


@router.get("/v1/reference/industries")
def reference_industries():
    data = ref.industries()
    return {"as_of": data.get("as_of"), "source": ref.label(data["label"]), "url": data["url"],
            "industries": [{"name": k, **v} for k, v in sorted(data["industries"].items())]}


# ───────────────────────── fair value history + reverse DCF ─────────────────────────
from app.analysis import fair_value as fv  # noqa: E402


@router.get("/v1/companies/{key}/analysis/fair-value-history")
def fair_value_history(key: str, points: int = Query(10, ge=2, le=15),
                       terminal_growth: float | None = Query(None, ge=-0.02, le=0.06),
                       margin_target: float | None = Query(None, ge=-1.0, le=1.0),
                       wacc: float | None = Query(None, ge=0.01, le=0.3),
                       years: int | None = Query(None, ge=3, le=10)):
    """Point-in-time DCF per fiscal year: only figures published by the report date and that day's risk-free rate.
    Optional overrides apply to every point. Values: bear / base / bull per share (or equity / enterprise value)."""
    with connect() as conn:
        cid = _company_id(conn, key)
        versions, cur = fv.load_all_versions(conn, cid)
        company = loaders.load_company(conn, cid)
    if not versions:
        raise HTTPException(404, tl("No standardised figures for this company yet", "Für dieses Unternehmen gibt es noch keine standardisierten Kennzahlen"))
    try:
        out = fv.history(company, versions, cur, {"terminal_growth": terminal_growth, "margin_target": margin_target,
                                                  "wacc": wacc, "years": years}, max_points=points)
    except httpx.HTTPError as e:
        raise HTTPException(503, tl("A reference rate source is not reachable; try again later",
                                    "Eine Quelle für Referenzzinsen ist nicht erreichbar; bitte später erneut versuchen")) from e
    if out.get("not_applicable"):
        return {"company": {"id": company["id"], "slug": company["slug"], "name": company["name"]}, **out, "stored_prices": None}
    if not any(p.get("plotted") for p in out["points"]):
        raise HTTPException(404, tl("Not enough annual figures for a fair value history",
                                    "Nicht genug Jahreszahlen für einen Verlauf des fairen Werts"))
    return {"company": {"id": company["id"], "slug": company["slug"], "name": company["name"]}, **out,
            "stored_prices": _stored_price_line(cid, cur, out["points"])}


def _stored_price_line(cid: str, cur: str | None, points: list[dict]) -> dict | None:
    """Weekly closes in the reporting currency from the first plotted point on (opt-in data, never exported)."""
    from datetime import date as _date

    from app.analysis.prices import StoredPrices
    dates = [p.get("date") for p in points if p.get("date")]
    start = _date.fromisoformat(min(dates)[:10]) if dates else None
    with connect() as conn:
        sp = StoredPrices(conn, cid, cur)
        if not sp.available:
            return None
        pts = sp.history(start=start)
        last = sp.latest()
    if not pts:
        return {"points": [], "note": (last or {}).get("note") or tl("No stored prices in the chart period.",
                                                                     "Keine gespeicherten Kurse im Zeitraum des Diagramms.")}
    return {"points": [{"date": x.day.isoformat(), "price": round(x.price, 4)} for x in pts], "currency": pts[0].currency,
            "basis": tl("close (split-adjusted, not dividend-adjusted), weekly",
                        "Schlusskurs (um Splits bereinigt, nicht um Dividenden), wöchentlich"), "latest": last,
            "note": tl("Stored end-of-day prices from the opt-in provider; personal and educational use, not exported.",
                       "Gespeicherte Tagesschlusskurse des optionalen Kursanbieters; nur für private Zwecke und "
                       "Bildungszwecke, kein Export.")}


class ReverseDcfBody(BaseModel):
    price: float | None = Field(None, gt=0, description="price per share in the company's reporting currency; "
                                                       "omitted: the latest stored close (opt-in provider) is used")
    market_cap: float | None = Field(None, gt=0, description="market capitalisation (when no share count is reported)")
    solve_for: Literal["growth_start", "margin_target", "both"] = "both"
    overrides: DcfOverrides = Field(default_factory=DcfOverrides)


@router.post("/v1/companies/{key}/analysis/reverse-dcf")
def reverse_dcf(key: str, body: ReverseDcfBody = Body(...)):
    """Which revenue growth (or target margin) justifies a given price, all other DCF inputs unchanged?"""
    company, series, cur = _load(key)
    if why := suitability.not_applicable(company, series):
        raise HTTPException(422, why)
    o = body.overrides.model_dump(exclude_none=True)
    o.pop("price", None)
    price, source = body.price, tl("user-supplied (nothing is stored)", "vom Nutzer angegeben (nichts wird gespeichert)")
    # the price being tested also sets the market-value WACC weights, as in the DCF with `price`
    market = _market(company, cur, price) if price else None
    if price is None and body.market_cap is None:
        market = _market(company, cur, None, o.pop("use_market", None))
        if not market or not market.get("price"):
            raise HTTPException(422, (market or {}).get("note") or
                                tl("No price given and no stored price for this company: enter a price or a market capitalisation.",
                                   "Kein Kurs angegeben und kein gespeicherter Kurs für dieses Unternehmen: einen Kurs oder "
                                   "eine Marktkapitalisierung eingeben."))
        price = market["price"]
        src = market.get('attribution') or market.get('provider')
        source = tl(f"latest stored close {market['date']} ({src}; opt-in, not exported)",
                    f"letzter gespeicherter Schlusskurs {market['date']} ({src}; optional, kein Export)")
    o.pop("use_market", None)
    try:
        inp, assumptions, _notes = loaders.build_inputs(series, cur, company, o, market=market)
        res = fv.reverse_dcf(inp, assumptions, price=price, market_cap=body.market_cap, solve_for=body.solve_for)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return {"company": {"id": company["id"], "slug": company["slug"], "name": company["name"]}, "currency": cur,
            "price_source": source, "price_used": price if body.market_cap is None else None, "market": market, **res}


@router.get("/v1/companies/{key}/analysis/reverse-dcf")
def reverse_dcf_get(key: str, price: float | None = Query(None, gt=0), market_cap: float | None = Query(None, gt=0),
                    solve_for: Literal["growth_start", "margin_target", "both"] = "both",
                    years: int | None = None, growth_start: float | None = None, terminal_growth: float | None = None,
                    margin_target: float | None = None, wacc: float | None = None, net_debt: float | None = None):
    """Same as the POST variant, with the price and the main overrides as query parameters (a simple request:
    browsers send it without a CORS preflight)."""
    try:
        o = DcfOverrides(years=years, growth_start=growth_start, terminal_growth=terminal_growth,
                         margin_target=margin_target, wacc=wacc, net_debt=net_debt)
    except Exception as e:
        raise HTTPException(422, str(e)) from e
    return reverse_dcf(key, ReverseDcfBody(price=price, market_cap=market_cap, solve_for=solve_for, overrides=o))
