"""Trust and freshness helpers for the company pages (fix:freshness and fix:history).

    GET /v1/companies/{key}/freshness            how current the figures, filings, prices and news are, and the source lag
    GET /v1/companies/{key}/multiples-history    P/E, P/B and EV/EBITDA over time (stored prices, never exported)

Why: reviews of comparable tools complain about numbers that cannot be checked and about stale data shown without a
date. Every page that shows a figure can say "as of" and how long the source took to publish it.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, HTTPException, Query

from app import freshness as fresh
from app.db import connect
from app.i18n import tl
from app.main import _company_id
from app.prices.metrics import DERIVED_CODES, PER_SHARE_CODES, derive_inputs

router = APIRouter(tags=["companies"])


def _days(a, b) -> int | None:
    if a is None or b is None:
        return None
    a = a.date() if isinstance(a, datetime) else a
    b = b.date() if isinstance(b, datetime) else b
    return (b - a).days


def freshness_of(conn, cid: str) -> dict:
    fig = conn.execute(
        """select fv.fiscal_year, fv.period_end, f.id::text as filing_id, f.title, f.released_at, f.created_at, s.name as source
           from financial_values fv join filings f on f.id = fv.source_filing_id left join sources s on s.id = f.source_id
           where fv.company_id = %s and fv.known_to is null and fv.fiscal_period = 'FY'
           order by fv.period_end desc, f.released_at desc limit 1""", (cid,)).fetchone()
    last = conn.execute(
        """select f.id::text as filing_id, f.title, f.released_at, f.created_at, t.code as type_code, s.name as source
           from filings f left join filing_types t on t.id = f.filing_type_id left join sources s on s.id = f.source_id
           where f.company_id = %s and f.withdrawn_at is null order by f.released_at desc limit 1""", (cid,)).fetchone()
    px = None
    if conn.execute("select to_regclass('price_bars') is not null as x").fetchone()["x"]:
        px = conn.execute("select max(date) as d from price_bars where company_id = %s", (cid,)).fetchone()["d"]
    today = datetime.now(timezone.utc).date()
    figures = None
    if fig:
        figures = {"fiscal_year": fig["fiscal_year"], "period_end": fig["period_end"].isoformat(),
                   "filing_id": fig["filing_id"], "filing_title": fig["title"], "source": fig["source"],
                   "published": fig["released_at"].date().isoformat(),
                   # days from the end of the fiscal year until the issuer published the report
                   "report_lag_days": _days(fig["period_end"], fig["released_at"]),
                   "age_days": _days(fig["period_end"], today)}
    latest = None
    if last:
        latest = {"filing_id": last["filing_id"], "title": last["title"], "type_code": last["type_code"], "source": last["source"],
                  "published": last["released_at"].date().isoformat(),
                  # days from publication at the source until this instance had the filing
                  "ingest_lag_days": max(0, _days(last["released_at"], last["created_at"]) or 0),
                  "age_days": _days(last["released_at"], today)}
    stale = figures is not None and figures["age_days"] is not None and figures["age_days"] > 550  # > 18 months: a report is overdue
    return {"company_id": cid, "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "figures": figures, "latest_filing": latest, "prices_as_of": px.isoformat() if px else None,
            "stale": stale,
            # prices in trading days of the company's exchange, news against its rotation (app/freshness.py)
            "prices_freshness": fresh.company_prices(conn, cid, px), "news_freshness": fresh.company_news(conn, cid),
            "notes": [tl("Figures are as of the end of the latest fiscal year with standardised values.",
                         "Die Werte gelten zum Ende des letzten Geschäftsjahres mit standardisierten Werten."),
                      tl("Report lag = days from fiscal year end to publication; ingest lag = days from publication to this instance.",
                         "Berichtsverzug = Tage vom Geschäftsjahresende bis zur Veröffentlichung; Übernahmeverzug = Tage von der "
                         "Veröffentlichung bis zur Aufnahme in diese Instanz.")]}


@router.get("/v1/companies/{key}/freshness")
def freshness(key: str):
    """As-of date of the figures, the latest filing, the latest stored price date, and the source lags."""
    with connect() as conn:
        cid = _company_id(conn, key)
        if not cid:
            raise HTTPException(404, tl("Company not found", "Unternehmen nicht gefunden"))
        return freshness_of(conn, cid)


# ───────────────────────── multiples over time ─────────────────────────

MULT_CODES = ["net_income_parent", "net_income", "equity_parent", "total_equity", "net_debt", "total_debt", "cash", "ebitda",
              "eps_diluted", "shares_outstanding", "shares_weighted_diluted", "revenue", *DERIVED_CODES]


def multiples_history(conn, cid: str, years: int = 10) -> dict:
    """Weekly P/E, P/B and EV/EBITDA. Each week uses the latest annual figures published by then (point in time:
    a report counts from its publication date, not from its fiscal year end)."""
    from app.analysis.prices import StoredPrices, implausible_market_cap
    from app.prices.metrics import market_metrics

    rows = conn.execute(
        """select fv.fiscal_year, fv.line_item_code as code, fv.value::float8 as v, fv.currency, f.released_at::date as published
           from financial_values fv join filings f on f.id = fv.source_filing_id
           where fv.company_id = %s and fv.known_to is null and fv.fiscal_period = 'FY' and fv.line_item_code = any(%s)""",
        (cid, MULT_CODES)).fetchall()
    base = {"currency": None, "points": [], "fiscal_years": [], "exported": False,
            "basis": tl("weekly close (split-adjusted, not dividend-adjusted) in the reporting currency; latest annual figures published by that week",
                        "Wochenschlusskurs (um Aktiensplits bereinigt, nicht um Dividenden) in der Berichtswährung; jeweils die letzten "
                        "bis zu dieser Woche veröffentlichten Jahreswerte"),
            "formulas": {"pe": tl("close / diluted EPS (or market cap / net income to owners); only when earnings > 0",
                                  "Schlusskurs / verwässertes Ergebnis je Aktie (oder Marktkapitalisierung / den Eigentümern zurechenbarer "
                                  "Jahresüberschuss); nur bei positivem Ergebnis"),
                         "pb": tl("market cap / equity attributable to owners",
                                  "Marktkapitalisierung / den Eigentümern zurechenbares Eigenkapital"),
                         "ev_ebitda": tl("(market cap + net debt) / EBITDA; only when EBITDA > 0",
                                         "(Marktkapitalisierung + Nettofinanzverschuldung) / EBITDA; nur bei positivem EBITDA")},
            "notes": [tl("Prices come from the opt-in price provider of this instance; they are for personal and educational use and never exported.",
                         "Die Kurse stammen vom optional aktivierten Kursanbieter dieser Instanz; sie dienen nur der persönlichen Nutzung "
                         "und der Lehre und werden nie exportiert.")]}
    if not rows:
        return {**base, "reason": "no_figures"}
    by_year: dict[int, dict] = {}
    for r in rows:
        y = by_year.setdefault(r["fiscal_year"], {"f": {}, "published": r["published"], "currency": None})
        y["f"][r["code"]] = r["v"]
        y["published"] = min(y["published"], r["published"])
        if r["code"] not in PER_SHARE_CODES and r["currency"]:
            y["currency"] = y["currency"] or r["currency"]
    cur = next((y["currency"] for _, y in sorted(by_year.items(), reverse=True) if y["currency"]), None)
    sp = StoredPrices(conn, cid, cur)
    if not sp.available:
        return {**base, "currency": cur, "reason": "no_prices"}
    from app.prices.metrics import on_today_basis, split_factors
    factors = split_factors({y: info["f"] for y, info in by_year.items()})
    split_years = sorted(y for y, k in factors.items() if k != 1)
    for y, info in by_year.items():
        info["f"] = on_today_basis(info["f"], factors.get(y, 1.0))
    ordered = sorted(by_year.items(), key=lambda kv: kv[1]["published"])
    start = date(max(ordered[0][1]["published"].year, datetime.now(timezone.utc).year - years), 1, 1)
    pts = sp.history(start=start)
    if not pts:
        return {**base, "currency": cur, "reason": "no_prices"}
    out, skipped, used, missing, derived = [], 0, set(), set(), []
    for p in pts:
        known = [(y, info) for y, info in ordered if info["published"] <= p.day]
        if not known:
            continue
        y, info = max(known, key=lambda kv: kv[0])  # the newest fiscal year already published that week
        f, shares, dnotes = derive_inputs(info["f"])
        ms = {m["code"]: m["value"] for m in market_metrics(p.price, shares, f)}
        why = implausible_market_cap(ms.get("market_cap"), f.get("net_income_parent") or f.get("net_income"), f.get("revenue"),
                                     f.get("equity_parent") or f.get("total_equity"), p.price, f.get("eps_diluted"))
        if why:
            skipped += 1
            continue
        if all(ms.get(k) is None for k in ("pe", "pb", "ev_ebitda")):
            missing.update(k for k in ("shares_outstanding", "eps_diluted", "ebitda") if f.get(k) is None)
            continue
        used.add(y)
        derived += [n for n in dnotes if n not in derived]
        out.append({"date": p.day.isoformat(), "price": round(p.price, 4), "fiscal_year": y,
                    **{k: (round(ms[k], 3) if ms.get(k) is not None else None) for k in ("pe", "pb", "ev_ebitda")}})
    if out:      # the newest week shows what every other page shows: the current base figures
        from app import current
        c = current.load(conn, cid)
        last = sp.latest()
        if c.currency == cur and last and last.get("price") is not None and not current.implausible(c, last["price"]):
            rs = current.ratios(c, last["price"])
            out[-1] = {"date": last["date"], "price": round(last["price"], 4), "fiscal_year": c.fy, "basis": c.basis, "basis_end": c.period_end.isoformat() if c.period_end else None,
                       **{k: (round(rs[k]["value"], 3) if rs[k]["value"] is not None else None) for k in ("pe", "pb", "ev_ebitda")}}
    notes = list(base["notes"]) + derived
    if split_years:
        span = str(split_years[0]) if len(split_years) == 1 else f"{split_years[0]}–{split_years[-1]}"
        notes.append(tl(f"Per-share figures of {span} put on today's share basis: the share count shows a "
                        "stock split after them, and prices are split-adjusted.",
                        f"Je-Aktie-Werte von {span} auf die heutige Aktienzahl umgerechnet: Die Aktienzahl zeigt danach einen "
                        "Aktiensplit, und die Kurse sind um Splits bereinigt."))
    if skipped:
        notes.append(tl(f"{skipped} weeks left out: price and per-share figures do not match (split or another share class).",
                        f"{skipped} Wochen ausgelassen: Kurs und Je-Aktie-Werte passen nicht zusammen (Split oder andere Aktiengattung)."))
    if missing and not out:
        notes.append(tl("No multiple can be computed: missing " + ", ".join(sorted(missing)) + " in the standardised figures.",
                        "Kein Multiplikator berechenbar: In den standardisierten Werten fehlt " + ", ".join(sorted(missing)) + "."))
    reason = None if out else ("implausible" if skipped else "missing_inputs" if missing else "no_overlap")
    return {**base, "currency": cur, "points": out, "fiscal_years": sorted(used), "skipped_weeks": skipped,
            "reason": reason, "notes": notes}


@router.get("/v1/companies/{key}/multiples-history")
def multiples(key: str, years: int = Query(10, ge=1, le=25)):
    """P/E, P/B and EV/EBITDA per week from stored prices and point-in-time annual figures. Empty `points` with a
    `reason` (no_prices, no_figures, missing_inputs, implausible, no_overlap) when no series can be drawn."""
    with connect() as conn:
        cid = _company_id(conn, key)
        if not cid:
            raise HTTPException(404, tl("Company not found", "Unternehmen nicht gefunden"))
        return multiples_history(conn, cid, years)
