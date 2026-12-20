"""Sector / index valuation monitor (own design; the layout idea follows common sell-side sector monitors).

Universe: an index (index_members) or an OICS code prefix. Per company (latest fiscal year): market cap, EV,
sales and EBITDA CAGR (3 years, historical), EBITDA margin, dividend yield, leverage (net debt / EBITDA), interest cover
(EBIT / interest expense), P/OCF, RoE, EV/Sales, EV/EBITDA, EV/EBIT, P/E. Aggregates: medians.
Historical multiples (up to 10 fiscal years): median EV/EBITDA and P/E at each fiscal year end, multiples above 50x
or non-positive excluded. Equally weighted performance: average of members' prices rebased to 100, monthly, 12 months.
Share count: reported shares, else derived as net income attributable to owners / EPS.
Price-dependent values use the opt-in provider only; they are never exported (price tables are excluded from exports).
"""
from __future__ import annotations

from datetime import date, timedelta
from statistics import median

from app.i18n import tl

CAP = 50.0
CODES = ["revenue", "ebitda", "ebit", "operating_income", "net_income", "net_income_parent", "total_equity", "equity_parent",
         "operating_cash_flow", "total_debt", "cash", "nci", "interest_expense", "dividends_per_share", "shares_outstanding",
         "shares_weighted_diluted", "shares_weighted_basic", "eps_diluted", "eps_basic", "depreciation_amortisation",
         "cf_depreciation_amortisation"]


def _div(a, b):
    return a / b if a is not None and b not in (None, 0) else None


def _cagr(a, b, n):
    return (b / a) ** (1 / n) - 1 if a and b and a > 0 and b > 0 and n > 0 else None


def company_row(m: dict[int, dict], fy: int, price: float | None, now=None) -> dict:
    cur = m.get(fy, {})
    ebit = cur.get("ebit", cur.get("operating_income"))
    da = cur.get("depreciation_amortisation") or cur.get("cf_depreciation_amortisation")
    ebitda = cur.get("ebitda") if cur.get("ebitda") is not None else (ebit + abs(da) if ebit is not None and da else None)
    ni = cur.get("net_income_parent", cur.get("net_income"))
    eq = cur.get("equity_parent", cur.get("total_equity"))
    nd = cur["total_debt"] - (cur.get("cash") or 0.0) if cur.get("total_debt") is not None else None
    shares = cur.get("shares_outstanding") or cur.get("shares_weighted_diluted") or cur.get("shares_weighted_basic")
    eps = cur.get("eps_diluted") or cur.get("eps_basic")
    if not shares and eps and eps > 0 and cur.get("net_income_parent"):
        shares = cur["net_income_parent"] / eps      # derived: net income attributable to owners / EPS
    mc = price * shares if price and shares else None
    ev = mc + (nd or 0.0) + (cur.get("nci") or 0.0) if mc else None
    old = m.get(fy - 3, {})
    old_ebit = old.get("ebit", old.get("operating_income"))
    old_da = old.get("depreciation_amortisation") or old.get("cf_depreciation_amortisation")
    old_ebitda = old.get("ebitda") if old.get("ebitda") is not None else (old_ebit + abs(old_da) if old_ebit is not None and old_da else None)

    def mult(num, den):
        v = _div(num, den)
        return v if v is not None and 0 < v <= CAP else None
    row = {
        "fiscal_year": fy, "market_cap": mc, "enterprise_value": ev,
        "sales_cagr_3y": _cagr(old.get("revenue"), cur.get("revenue"), 3), "ebitda_cagr_3y": _cagr(old_ebitda, ebitda, 3),
        "ebitda_margin": _div(ebitda, cur.get("revenue")),
        "dividend_yield": _div(cur.get("dividends_per_share"), price) if price else None,
        "leverage": _div(nd, ebitda) if ebitda and ebitda > 0 else None,
        "interest_cover": _div(ebit, abs(cur["interest_expense"])) if cur.get("interest_expense") else None,
        "p_ocf": mult(mc, cur.get("operating_cash_flow")), "roe": _div(ni, eq) if eq and eq > 0 else None,
        "ev_sales": _div(ev, cur.get("revenue")) if ev and cur.get("revenue") and cur["revenue"] > 0 else None,
        "ev_ebitda": mult(ev, ebitda), "ev_ebit": mult(ev, ebit), "pe": mult(mc, ni),
        "revenue": cur.get("revenue"),
    }
    if now is not None and price:      # what the company's own page shows today (app.current)
        from app import current
        rs = current.ratios(now, price)
        row.update(market_cap=rs["market_cap"]["value"], basis=now.basis, basis_end=now.period_end.isoformat() if now.period_end else None, dividend_yield=rs["dividend_yield"]["value"])
        for k in ("pe", "ev_ebitda"):
            x = rs[k]["value"]
            row[k] = x if x is not None and 0 < x <= CAP else None
        v, full = now.values, rs["market_cap"]["value"]
        if now.basis == "ttm" and full and rs["ev"]["value"] is not None:
            e = rs["ev"]["value"]
            row.update(enterprise_value=e, ev_sales=mult(e, v.get("revenue")), ev_ebit=mult(e, v.get("ebit")), p_ocf=mult(full, v.get("operating_cash_flow")))
    return row


COLUMNS = ["market_cap", "enterprise_value", "sales_cagr_3y", "ebitda_cagr_3y", "ebitda_margin", "dividend_yield", "leverage",
           "interest_cover", "p_ocf", "roe", "ev_sales", "ev_ebitda", "ev_ebit", "pe"]
PRICE_COLUMNS = {"market_cap", "enterprise_value", "dividend_yield", "p_ocf", "ev_sales", "ev_ebitda", "ev_ebit", "pe"}


def aggregate(rows: list[dict]) -> dict:
    out = {}
    for c in COLUMNS:
        xs = [r[c] for r in rows if r.get(c) is not None]
        out[c] = {"median": median(xs) if xs else None, "n": len(xs)}
    return out


def historical_multiples(per_company: list[dict]) -> list[dict]:
    """per_company: [{metrics: {fy: {...}}, year_end_price: {fy: price}}] -> median EV/EBITDA and P/E per fiscal year."""
    years = sorted({fy for c in per_company for fy in c["year_end_price"]})
    out = []
    for fy in years[-10:]:
        evs, pes = [], []
        for c in per_company:
            p = c["year_end_price"].get(fy)
            if p is None or fy not in c["metrics"]:
                continue
            r = company_row(c["metrics"], fy, p)
            if r["ev_ebitda"] is not None:
                evs.append(r["ev_ebitda"])
            if r["pe"] is not None:
                pes.append(r["pe"])
        out.append({"fiscal_year": fy, "ev_ebitda": median(evs) if evs else None, "pe": median(pes) if pes else None,
                    "n_ev_ebitda": len(evs), "n_pe": len(pes)})
    return out


def equal_weight_performance(series: dict[str, list[tuple[date, float]]], months: int = 12) -> list[dict]:
    """series: company -> [(date, close)] -> monthly equally weighted index rebased to 100."""
    monthly: dict[str, dict[str, float]] = {}
    for cid, pts in series.items():
        last: dict[str, float] = {}
        for d, p in sorted(pts):
            last[f"{d.year}-{d.month:02d}"] = p
        monthly[cid] = last
    keys = sorted({k for m in monthly.values() for k in m})[-(months + 1):]
    if not keys:
        return []
    out = []
    for k in keys:
        vals = [m[k] / m[keys[0]] * 100 for m in monthly.values() if k in m and keys[0] in m and m[keys[0]]]
        out.append({"month": k, "value": sum(vals) / len(vals) if vals else None, "n": len(vals)})
    return out


def run(conn, universe: str, kind: str) -> dict:
    if kind == "index":
        meta = conn.execute("select code, name, source_name, members_as_of::text from indices where code = %s", (universe,)).fetchone()
        if not meta:
            raise LookupError(tl("unknown index", "unbekannter Index"))
        ids = [r["cid"] for r in conn.execute(
            "select company_id::text as cid from index_members where index_code = %s and company_id is not null", (universe,)).fetchall()]
        label = meta["name"]
    else:
        meta = conn.execute("select code, name from oics_nodes where code = %s order by version desc limit 1", (universe,)).fetchone()
        if not meta:
            raise LookupError(tl("unknown OICS code", "unbekannter OICS-Code"))
        ids = [r["cid"] for r in conn.execute(
            """select c.id::text as cid from companies c
               where c.merged_into_id is null and (c.oics_code = %s or c.oics_code like %s)
                 and exists (select 1 from financial_values fv where fv.company_id = c.id and fv.known_to is null
                             and fv.line_item_code = 'revenue') limit 300""",
            (universe, universe + ".%")).fetchall()]
        label = f"OICS {meta['code']} {meta['name']}"
    if not ids:
        return {"universe": universe, "kind": kind, "label": label, "rows": [], "aggregate": aggregate([]), "history": [],
                "performance": [], "prices_available": False}
    names = {r["cid"]: r for r in conn.execute(
        "select id::text as cid, name, slug, country_code from companies where id = any(%s::uuid[])", (ids,)).fetchall()}
    # standardised annual figures straight from financial_values (company_metrics only holds what the scores job derived)
    metrics: dict[str, dict[int, dict]] = {}
    currency: dict[str, str] = {}
    for r in conn.execute("""select company_id::text as cid, fiscal_year, line_item_code as code, value, currency from financial_values
                             where company_id = any(%s::uuid[]) and known_to is null and fiscal_period = 'FY'
                               and line_item_code = any(%s)""", (ids, CODES)).fetchall():
        metrics.setdefault(r["cid"], {}).setdefault(r["fiscal_year"], {})[r["code"]] = float(r["value"]) if r["value"] is not None else None
        if r["code"] == "revenue" and r["currency"] and r["currency"].strip() not in ("", "N/A", "pdf"):
            currency[r["cid"]] = r["currency"].strip()
    latest = {cid: max((y for y, v in m.items() if v.get("revenue") is not None), default=None) for cid, m in metrics.items()}
    from app import current
    from app.analysis.prices import StoredPrices, implausible_market_cap

    rows, hist_in, perf_in = [], [], {}
    since = date(date.today().year - 11, 1, 1)
    for cid in ids:
        fy = latest.get(cid)
        if not fy or cid not in metrics:
            continue
        # prices via the StoredPrices provider: minor units, FX conversion to the reporting currency, ADR guard
        sp = StoredPrices(conn, cid, currency.get(cid))
        price, pts = None, []
        if sp.available:
            last = sp.latest()
            price = last["price"] if last else None
            if price is not None:
                pts = [(p.day, p.price) for p in sp.history(start=since, weekly=False)]
        now = current.load(conn, cid)
        r = company_row(metrics[cid], fy, price, now)
        cur = metrics[cid][fy]
        if r["market_cap"] and implausible_market_cap(r["market_cap"], cur.get("net_income_parent") or cur.get("net_income"),
                                                      cur.get("revenue"), cur.get("equity_parent") or cur.get("total_equity")):
            price, pts = None, []
            r = company_row(metrics[cid], fy, None)
        rows.append({"company_id": cid, "name": names[cid]["name"], "slug": names[cid]["slug"],
                     "country_code": names[cid]["country_code"], "currency": currency.get(cid), **r})
        if price is not None and pts:
            year_end: dict[int, float] = {}
            for d, px in pts:
                if d.month == 12:
                    year_end[d.year] = px          # last December close of each year (points are in date order)
            hist_in.append({"metrics": metrics[cid], "year_end_price": year_end})
            cut = date.today() - timedelta(days=400)
            perf_in[cid] = [(d, px) for d, px in pts if d >= cut]
    prices_available = bool(hist_in)
    rows.sort(key=lambda x: (x["market_cap"] is None, -(x["market_cap"] or x["revenue"] or 0)))
    return {"universe": universe, "kind": kind, "label": label, "rows": rows, "aggregate": aggregate(rows),
            "history": historical_multiples(hist_in) if prices_available else [],
            "performance": equal_weight_performance(perf_in) if prices_available else [],
            "prices_available": prices_available, "columns": COLUMNS, "price_columns": sorted(PRICE_COLUMNS), "cap": CAP,
            "notes": [tl("Medians across members; multiples above 50x or non-positive are excluded.",
                         "Mediane über die Mitglieder; Multiplikatoren über 50x oder nicht positive sind ausgeschlossen."),
                      tl("Forecast CAGRs need consensus estimates, which this instance does not have: historical 3-year CAGRs only.",
                         "Prognostizierte CAGRs bräuchten Konsensschätzungen, die diese Instanz nicht hat: nur historische 3-Jahres-CAGRs."),
                      tl("Price-based columns use the opt-in provider (personal/educational use) and are never exported.",
                         "Kursbasierte Spalten nutzen den optionalen Anbieter (private und Lehrzwecke) und werden nie exportiert."),
                      tl("Prices are converted to each company's reporting currency (ECB rates); US listings of foreign "
                         "reporters (likely ADRs) and implausible market values are not used. Absolute values stay in each "
                         "company's own currency.",
                         "Kurse werden in die Berichtswährung des jeweiligen Unternehmens umgerechnet (EZB-Kurse); US-Notierungen "
                         "ausländischer Unternehmen (wahrscheinlich ADRs) und unplausible Marktwerte werden nicht verwendet. "
                         "Absolute Werte bleiben in der eigenen Währung des Unternehmens.")]}
