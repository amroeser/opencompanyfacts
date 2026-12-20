"""Everything the report states, read from the database: one JSON-ready dictionary per company. No network, no AI.

Company types
  full       enough reported figures for a planning calculation: full report with the valuation part and scenarios
  financial  bank, insurer, securities dealer, property or holding company: value from equity and return on equity, suitable ratios
  short      a required input is missing: company profile and figures, and the list of what is missing
Gaps are filled by the rules of app.report_pdf.inputs; every substitute is named in `limits`.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from statistics import mean

from app.analysis import cashflow as cf
from app.analysis import suitability
from app.report_pdf import inputs, market_view, shares_text
from app.report_pdf import planning as P
from app.report_pdf.lang import L, T
from app.valuation import basiszins, beta_source, capital_market, equity_model, finance_arm, loaders, multiples
from app.valuation import peers as peermod

TEMPLATE = "2026-12-04.2"      # part of the evidence hash: a changed layout makes new files

FIGURES = ["revenue", "gross_profit", "ebit", "profit_before_tax", "income_tax", "net_income", "net_income_parent", "operating_cash_flow", "capex",
           "d_and_a", "dividends_paid", "total_assets", "equity_parent", "cash", "trade_receivables", "inventories",
           "trade_payables", "research_development", "shares", "impairment_loss", "goodwill", "ppe", "intangible_assets", "right_of_use_assets", "total_debt",
           "lease_payments", "current_lease_liabilities", "interest_income", "interest_expense", "other_current_financial_assets", "other_noncurrent_financial_assets", "pension_liabilities", "raw_materials_used", "employee_benefits_expense",
           "total_current_assets", "total_current_liabilities", "current_borrowings", "noncurrent_borrowings", "noncurrent_lease_liabilities", "contract_liabilities"]
SOURCE_CODE = {"ebit": ["ebit", "operating_income"], "d_and_a": ["cf_depreciation_amortisation", "depreciation_amortisation"],
               "capex": ["capex_total", "capex", "capex_intangibles"], "equity_parent": ["equity_parent", "total_equity"],
               "shares": ["shares_outstanding", "shares_weighted_diluted", "shares_weighted_basic"],
               "net_income_parent": ["net_income_parent", "net_income"]}


def history(series: cf.Series, need: str = "revenue") -> tuple[P.Hist, dict[str, dict[int, dict]]]:
    """Figures by code and year (costs positive) and the source of each."""
    ys = [y for y in cf.years_available(series) if (cf.val(series, need, y) or 0) > 0]
    ys = ys[-8:]
    # only the last run of consecutive years: a gap would turn two years' growth into one
    while any(b != a + 1 for a, b in zip(ys, ys[1:])):
        ys = ys[next(i for i, (a, b) in enumerate(zip(ys, ys[1:])) if b != a + 1) + 1:]
    v: dict[str, dict[int, float]] = {k: {} for k in FIGURES}
    src: dict[str, dict[int, dict]] = {k: {} for k in FIGURES}

    def put(code: str, y: int, val: float | None, from_code: str | None) -> None:
        if val is None:
            return
        v[code][y] = float(val)
        s = cf.src(series, from_code, y) if from_code else None
        if s:
            src[code][y] = {"filing_id": s.get("source_filing_id"), "page": s.get("page"), "title": s.get("filing_title"), "method": s.get("method")}

    for y in ys:
        for code in FIGURES:
            if code == "capex":
                val, used = cf.capex_total(series, y)
                put(code, y, val, used[0] if used else None)
            elif code == "d_and_a":
                val, used = cf.d_and_a(series, y)
                put(code, y, val, used)
            elif code == "net_income_parent":
                val, used = cf.val(series, "net_income_parent", y), "net_income_parent"
                if val is None and not cf.val(series, "nci", y) and not cf.val(series, "net_income_nci", y):
                    val, used = cf.val(series, "net_income", y), "net_income"     # no minorities: the whole net income
                put(code, y, val, used)
            else:
                val, used = cf.first(series, SOURCE_CODE.get(code, [code]), y)
                put(code, y, abs(val) if val is not None and code in ("dividends_paid",) else val, used)
        if y not in v["total_debt"] and any(y in v[c] for c in ("noncurrent_borrowings", "current_borrowings")):
            v["total_debt"][y] = sum(abs(v[c].get(y, 0.0)) for c in ("noncurrent_borrowings", "current_borrowings", "noncurrent_lease_liabilities", "current_lease_liabilities"))
            src["total_debt"][y] = {**(src["noncurrent_borrowings"].get(y) or src["current_borrowings"].get(y) or {}), "method": "derived"}
        # an "EBIT" as large as the revenue is a misread total (banks), not a result
        if v["ebit"].get(y) is not None and (v["revenue"].get(y) or 0) > 0 and v["ebit"][y] >= 0.95 * v["revenue"][y]:
            del v["ebit"][y]
            src["ebit"].pop(y, None)
        # identity: profit before tax = net income + income tax (named as derived; no source of its own)
        if y not in v["profit_before_tax"] and y in v["net_income"] and y in v["income_tax"]:
            v["profit_before_tax"][y] = v["net_income"][y] + v["income_tax"][y]
            src["profit_before_tax"][y] = {**src["net_income"].get(y, {}), "method": "derived"}
    return P.Hist(ys, v), src


def add_ltm(conn, h: P.Hist, src: dict, cur) -> None:
    """The last four quarters as the newest period, when app.current has them. The balance sheet is the quarter's, or the last fiscal
    year's when the quarter's is not complete; it is never put together from both."""
    if cur.basis != "ttm" or not h.years or h.years[-1] != cur.fy or not (cur.values.get("revenue") or 0) > 0 or not cur.fy_end:
        return
    # a newest period that lacks what a plan needs would only take the value away: then the last full year stays, with its date
    if any(cur.on.get(c, ("fy",))[0] != "ttm" for c in ("profit_before_tax", "income_tax")) or not any(cur.on.get(c, ("fy",))[0] == "ttm" for c in ("net_income_parent", "net_income")):
        return
    fy, key = h.years[-1], P.Period(h.years[-1] + 1, P.twelve_months(cur.period_end))
    f = conn.execute("select id::text from filings where company_id = %s and source_filing_id = %s limit 1", (cur.company_id, cur.accession)).fetchone() if cur.accession else None
    quarter = cur.on.get("total_assets", ("fy",))[0] == "quarter"
    from app.current import FLOWS
    flow = {"ebit": ["ebit", "operating_income"], "d_and_a": ["cf_depreciation_amortisation", "depreciation_amortisation"]}
    for code in FIGURES:
        val = None
        if code == "shares":
            val = cur.shares
        elif code in flow or code in FLOWS:
            val = next((cur.values[c] for c in flow.get(code, [code]) if cur.on.get(c, ("fy",))[0] == "ttm"), None)
            if code == "capex" and val is not None:
                val = abs(val) + abs(cur.values.get("capex_intangibles") or 0.0)
        elif quarter:
            val = cur.values.get(code) if cur.on.get(code, ("fy",))[0] == "quarter" else None
            if code == "equity_parent" and val is None and cur.values.get("total_equity") is not None:
                val = cur.values["total_equity"] - (cur.values.get("nci") or 0.0)
        else:
            val = h.get(code, fy)
        if val is not None:
            h.v.setdefault(code, {})[key] = abs(float(val)) if code in ("dividends_paid", "capex", "impairment_loss", "interest_expense", "d_and_a") else float(val)
            src.setdefault(code, {})[key] = {"filing_id": f["id"] if f else None, "page": None, "title": None, "method": "ttm"}
    if h.get("ebit", key) is not None and h.get("ebit", key) >= 0.95 * h.get("revenue", key):
        del h.v["ebit"][key]
    h.years.append(key)
    h.ltm = {"end": cur.period_end, "frac": (cur.period_end - cur.fy_end).days / 365.25, "py": dict(cur.prior), "balance": "quarter" if quarter else "fy", "accession": cur.accession}


def fiscal_year_end(conn, cid: str, base: int, company: dict) -> date | None:
    """End of the base year: the annual report's period end when it lies before its publication, else the day and month
    of an earlier annual report, else the stored fiscal year end; None when unknown."""
    rows = conn.execute("""select f.fiscal_year, f.period_end, f.released_at::date as released from filings f
                           join filing_types t on t.id = f.filing_type_id where f.company_id = %s and t.code = 'AR'
                           and f.period_end is not null and f.withdrawn_at is null order by f.period_end desc limit 12""", (cid,)).fetchall()
    good = [r for r in rows if r["released"] is None or r["period_end"] < r["released"]]
    for r in good:
        if r["period_end"].year == base and (r["fiscal_year"] in (None, base)):
            return r["period_end"]
    for md in [(r["period_end"].month, r["period_end"].day) for r in good]:
        try:
            return date(base, *md)
        except ValueError:
            continue
    mmdd = str(company.get("fiscal_year_end_mmdd") or "")
    if len(mmdd) == 4 and mmdd.isdigit():
        try:
            return date(base, int(mmdd[:2]), int(mmdd[2:]))
        except ValueError:
            return None
    return None


CURVES = {"EUR": ("bbk_bund", ("Deutsche Bundesbank, Zinsstruktur börsennotierter Bundeswertpapiere (Nullkuponrenditen)",
                   "Deutsche Bundesbank, yield curve of listed federal securities (zero-coupon yields)"),
                  "https://www.bundesbank.de/de/statistiken/geld-und-kapitalmaerkte/zinssaetze-und-renditen"),
          "USD": ("ust_par", "U.S. Department of the Treasury, Daily Treasury Par Yield Curve Rates",
                  "https://home.treasury.gov/resource-center/data-chart-center/interest-rates")}


def base_rate(conn, currency: str, on: date) -> dict | None:
    """Uniform base rate from the stored government yield curve: mean of three months of spot rates, the 30-year rate held
    constant afterwards, present-value equivalent for a perpetuity, rounded to a quarter point (IDW FAUB practice)."""
    curve = CURVES.get(currency)
    if not curve:
        return None
    rows = conn.execute("""select tenor_months::float as t, avg(value)::float as v, count(distinct day) as n, min(day) as a, max(day) as b
                           from yield_curve_points where curve_id = %s and day > %s and day <= %s group by 1 order by 1""",
                        (curve[0], on - timedelta(days=92), on)).fetchall()
    pts = [(r["t"] / 12, r["v"] / 100) for r in rows if r["t"] >= 12 and r["v"] is not None]
    if len(pts) < 4 or pts[-1][0] < 30 or (on - rows[-1]["b"]).days > 45:
        return None

    def at(t: float) -> float:
        if t <= pts[0][0]:
            return pts[0][1]
        for (t0, r0), (t1, r1) in zip(pts, pts[1:]):
            if t <= t1:
                return r0 + (r1 - r0) * (t - t0) / (t1 - t0)
        return pts[-1][1]

    spots = [at(t) for t in range(1, 121)]
    raw = basiszins.uniform_rate(spots)
    return {"raw": raw, "rate": basiszins.round_base_rate(raw), "curve": curve[0], "label": T(curve[1]), "url": curve[2],
            "days": rows[-1]["n"], "from": rows[-1]["a"].isoformat(), "to": rows[-1]["b"].isoformat(),
            "points": [[t, r] for t, r in pts]}


# ten-year government yield by currency (monthly, OECD or Eurostat) for currencies without a stored curve
TEN_YEAR = {"GBP": "oecd.yield_10y.GB", "CHF": "oecd.yield_10y.CH", "SEK": "estat.yield_10y.SE", "NOK": "oecd.yield_10y.NO", "JPY": "oecd.yield_10y.JP",
            "CAD": "oecd.yield_10y.CA", "AUD": "oecd.yield_10y.AU", "PLN": "estat.yield_10y.PL", "CZK": "estat.yield_10y.CZ", "HUF": "estat.yield_10y.HU",
            "KRW": "oecd.yield_10y.KR", "INR": "oecd.yield_10y.IN", "BRL": "oecd.yield_10y.BR", "MXN": "oecd.yield_10y.MX", "ZAR": "oecd.yield_10y.ZA"}


def base_rate_substitute(conn, currency: str, on: date) -> dict | None:
    """Currency without a stored yield curve. Danish krone: the euro curve (fixed to the euro in ERM II). Others: ten-year government yield,
    mean of the last three stored months, plus the step from ten years to the uniform rate on the euro curve."""
    eur = base_rate(conn, "EUR", on)
    if not eur:
        return None
    if currency == "DKK":
        return {**eur, "substitute": "dkk"}
    sid = TEN_YEAR.get(currency)
    rows = conn.execute("select period, value from macro_observations where series_id = %s and period <= %s order by period desc limit 3", (sid, on)).fetchall() if sid else []
    if len(rows) < 3 or (on - rows[0]["period"]).days > 150:
        return None
    ten = next(r for t, r in eur["points"] if t >= 10)
    raw = mean(r["value"] for r in rows) / 100 + (eur["raw"] - ten)
    return {**eur, "raw": raw, "rate": basiszins.round_base_rate(raw), "curve": sid, "substitute": "ten_year", "label": L(f"Rendite zehnjähriger Staatsanleihen ({currency}), {sid.split('.')[0].upper()}", f"Yield of ten-year government bonds ({currency}), {sid.split('.')[0].upper()}"),
            "url": "https://data-explorer.oecd.org" if sid.startswith("oecd") else "https://ec.europa.eu/eurostat/databrowser/view/irt_lt_mcby_m",
            "from": rows[-1]["period"].isoformat(), "to": rows[0]["period"].isoformat(), "points": [[10.0, mean(r["value"] for r in rows) / 100]]}


def statutory_tax(company: dict) -> float | None:
    """Corporate tax rate of the home country (A. Damodaran, country table; stored reference)."""
    from app.analysis import reference
    try:
        return reference.country_data(company.get("country_name"), company.get("country_code")).get("tax_rate")
    except Exception:  # noqa: BLE001 - a missing reference file must not stop a report; the tax rate is then named as missing
        return None


def outlook_in_report(conn, cid: str, base: int) -> dict | None:
    """The same reader as the guidance job, on the newest annual report: the job may not have run since the report came. Only one clear
    group-wide range or number counts. The whole text is read, because the heading of the outlook decides what counts."""
    from app.guidance.extract import extract
    rows = conn.execute("""select c.content, f.id::text as fid, f.released_at::date::text as on, co.name from filing_chunks c join filings f on f.id = c.filing_id
                           join filing_types t on t.id = f.filing_type_id join companies co on co.id = c.company_id
                           where c.company_id = %s and t.code = 'AR' and f.fiscal_year = %s and f.withdrawn_at is null order by f.id, c.ordinal""", (cid, base)).fetchall()
    texts: dict[str, list[dict]] = {}
    for r in rows:
        texts.setdefault(r["fid"], []).append(r)
    found = []
    for fid, rs in texts.items():
        for x in extract("\n".join(r["content"] for r in rs), base, company=rs[0]["name"]):
            if x.get("metric") == "revenue_growth" and x.get("fiscal_year") == base + 1 and x.get("scope") in (None, "group") and x.get("unit") == "%" and x.get("kind") in ("range", "point") \
                    and x.get("low") is not None and x.get("high") is not None and (x.get("confidence") or 0) >= 0.8:
                found.append({"low": float(x["low"]), "high": float(x["high"]), "on": rs[0]["on"], "sentence": x["sentence"], "source_url": None, "filing_id": fid, "page": x.get("page")})
    return found[0] if found and len({(x["low"], x["high"]) for x in found}) == 1 else None


def outlook(conn, cid: str, base: int, revenue: float, cf_growth: dict | None = None) -> dict | None:
    """Revenue growth of the first planning year: the company's own guidance, else a stored consensus."""
    g = conn.execute("""select low::float, high::float, published_at::date::text as on, sentence, source_url, filing_id::text, page from guidance_statements
                        where company_id = %s and fiscal_year = %s and unit in ('percent', 'pct', '%%') and low is not null and high is not null
                          and metric in ('revenue_growth', 'organic_growth', 'sales_growth', 'revenue') and coalesce(fiscal_period, 'FY') = 'FY'
                          and kind in ('range', 'point') and coalesce(scope, 'group') = 'group' and confidence >= 0.8
                        order by published_at desc limit 1""", (cid, base + 1)).fetchone()
    if not g:
        g = outlook_in_report(conn, cid, base)
    if g and -20 <= g["low"] <= g["high"] <= 40:
        return {"kind": "guidance", "low": g["low"] / 100, "mid": (g["low"] + g["high"]) / 200, "high": g["high"] / 100, "on": g["on"],
                "text": (g["sentence"] or "")[:260], "url": g["source_url"], "filing_id": g["filing_id"], "page": g["page"]}
    c = conn.execute("""select v.median::float as median, v.mean::float as mean, v.low::float as low, v.high::float as high, v.n, v.unit, s.as_of::text as on, s.source_url
                        from consensus_values v join consensus_snapshots s on s.id = v.snapshot_id
                        where s.company_id = %s and v.metric = 'revenue' and v.fiscal_year = %s and v.period = 'FY' and s.as_of > current_date - 270
                        order by s.as_of desc limit 1""", (cid, base + 1)).fetchone()
    mid = c and (c["median"] or c["mean"])
    last = (cf_growth or {}).get(base)
    if mid:
        for scale in (1e6, 1e9, 1e3, 1.0):      # the unit text is free form; only a size close to last year's revenue is accepted
            r = mid * scale / revenue
            if 0.75 <= r <= 1.35:
                lo, hi = (c["low"] or mid) * scale / revenue - 1, (c["high"] or mid) * scale / revenue - 1
                if last is not None and abs(r - 1 - last) > 0.12:      # another scope (a sold business is in one of the two): not comparable
                    return None
                return {"kind": "consensus", "low": lo, "mid": r - 1, "high": hi, "on": c["on"], "n": c["n"], "url": c["source_url"], "text": "", "filing_id": None, "page": None}
    return None


def price_block(conn, cid: str, currency: str | None, shares: float | None, h: P.Hist, today: date) -> tuple[dict | None, str | None]:
    price = loaders.price_info(conn, cid, currency)
    if not price:
        return None, "no_price"
    if not price.get("usable") or price.get("close") is None:
        return None, "price_unusable"
    if (today - date.fromisoformat(price["date"])).days > 21:
        return None, "price_old"
    b = h.years[-1] if h.years else None
    if shares and b:
        from app.analysis.prices import implausible_market_cap
        if implausible_market_cap(price["close"] * shares, h.get("net_income_parent", b), h.get("revenue", b), h.get("equity_parent", b)):
            return None, "price_implausible"
    from app.analysis.prices import StoredPrices
    pts = StoredPrices(conn, cid, currency).history(start=today - timedelta(days=5 * 365), end=today, weekly=True)
    keep = ("date", "close", "currency", "avg_3m", "low_52w", "high_52w", "provider", "symbol")
    return {**{k: price.get(k) for k in keep}, "history": [[p.day.isoformat(), round(float(p.price), 4)] for p in pts]}, None


SECURITIES = ("other_current_financial_assets", "other_noncurrent_financial_assets")


def net_debt(series: cf.Series, base: int, h: P.Hist | None = None) -> float | None:
    """Financial debt plus leases and pensions minus cash and marketable securities; None when the debt is not stored."""
    if h is not None and h.ltm:
        b = h.years[-1]
        if h.get("total_debt", b) is None or h.get("cash", b) is None:
            return None
        return h.get("total_debt", b) + (h.get("pension_liabilities", b) or 0.0) - h.get("cash", b) - sum(h.get(c, b) or 0.0 for c in SECURITIES)
    v, _ = loaders.net_debt_values(series, base)
    if v["financial_debt"] is None or v["cash"] is None:
        return None
    return v["financial_debt"] + (v["lease_liabilities"] or 0.0) + (v["pension_liabilities"] or 0.0) - v["cash"] - sum(abs(cf.val(series, c, base) or 0.0) for c in SECURITIES)


OPERATING_CASH = 0.02     # cash of two percent of revenue counts as needed for the business (convention)


def surplus_cash(series: cf.Series, h: P.Hist, base: int) -> float | None:
    """Net cash above what the business needs (IDW S 1: assets not needed for the business are valued on their own)."""
    nd, rev = net_debt(series, base, h), h.get("revenue", base)
    return max(0.0, -nd - OPERATING_CASH * rev) if nd is not None and rev else None


def peers_block(conn, cid: str, company: dict, h: P.Hist, shares: float | None, currency: str | None, nd: float | None, nci: float | None) -> dict:
    """Peers with a reason each, and multiples of at least four of them."""
    b = h.years[-1]
    rev, ebit = h.get("revenue", b), h.get("ebit", b)
    sel = peermod.select(conn, cid, company, revenue=rev, margin=ebit / rev if ebit is not None and rev else None, currency=currency)
    rows = []
    for p in sel["rows"]:
        pv = multiples.peer_values(p)
        rows.append({"name": p["name"], "country": p["country_code"], "year": p["fiscal_year"], "market_cap": p["market_cap"], "currency": p["currency"],
                     "margin": p["ebit_margin"], "pe": pv.get("pe"), "pb": pv.get("pb"), "ev_ebit": pv.get("ev_ebit") if p.get("net_debt") is not None else None,
                     "ev_sales": pv.get("ev_sales"), "price_date": (p.get("price") or {}).get("date"), "reason": p["reason"]})
    agg = market_view.multiples(sel["rows"], {"net_income": h.get("net_income_parent", b), "equity": h.get("equity_parent", b), "ebit": ebit, "nci": nci}, shares, nd)
    return {"basis": sel["basis"], "class": sel["class"], "note": sel["note"], "excluded": sel["excluded"], "rows": rows, "agg": agg}


def segments(conn, cid: str, base: int) -> dict | None:
    rows = conn.execute("""select axis, axis_label, member, value::float, filing_id::text, source_page, fiscal_year from report_segments
                           where company_id = %s and fiscal_year = %s and metric = 'revenue' order by axis, sort_order""", (cid, base)).fetchall()
    if not rows:
        return None
    axis = rows[0]["axis"]
    rs = [r for r in rows if r["axis"] == axis and r["value"] > 0]
    if len(rs) < 2:
        return None
    return {"label": rs[0]["axis_label"], "items": [[r["member"], r["value"]] for r in rs], "filing_id": rs[0]["filing_id"], "page": rs[0]["source_page"], "year": base}


ESG = {"ghg_scope1": ("Treibhausgase Scope 1", "Greenhouse gases scope 1"), "ghg_scope2_market": ("Treibhausgase Scope 2 (marktbasiert)", "Greenhouse gases scope 2 (market-based)"),
       "ghg_scope3": ("Treibhausgase Scope 3", "Greenhouse gases scope 3"), "ghg_total_market": ("Treibhausgase gesamt (marktbasiert)", "Greenhouse gases total (market-based)"),
       "energy_total": ("Energieverbrauch", "Energy use"), "energy_renewable_share": ("Anteil erneuerbarer Energie", "Share of renewable energy"),
       "employees_total": ("Beschäftigte", "Employees"), "employee_turnover": ("Fluktuation", "Staff turnover"), "gender_pay_gap": ("Lohnlücke zwischen Frauen und Männern", "Pay gap between women and men"),
       "women_management": ("Frauen in Führungspositionen", "Women in management"), "water_consumption": ("Wasserverbrauch", "Water use"), "waste_total": ("Abfall", "Waste")}


def esg(conn, cid: str) -> list[dict]:
    rows = conn.execute("""select distinct on (code) code, label, value::float, unit, fiscal_year, source_filing_id::text as filing_id, source_page as page,
                                  (select title from filings f where f.id = e.source_filing_id) as title
                           from esg_values e where company_id = %s and code = any(%s) and confidence >= 0.6 and dimension = '{}'::jsonb
                           order by code, fiscal_year desc, confidence desc""", (cid, list(ESG))).fetchall()
    return [{**dict(r), "label": T(ESG[r["code"]])} for r in sorted(rows, key=lambda r: list(ESG).index(r["code"]))]


def filings_list(conn, cid: str, ids: set[str]) -> dict[str, dict]:
    if not ids:
        return {}
    rows = conn.execute("""select f.id::text, f.title, f.released_at::date::text as released, t.code, coalesce(f.source_url, '') as url
                           from filings f join filing_types t on t.id = f.filing_type_id where f.id = any(%s::uuid[])""", (list(ids),)).fetchall() \
        if _has_col(conn, "filings", "source_url") else \
        conn.execute("""select f.id::text, f.title, f.released_at::date::text as released, t.code, '' as url
                        from filings f join filing_types t on t.id = f.filing_type_id where f.id = any(%s::uuid[])""", (list(ids),)).fetchall()
    return {r["id"]: dict(r) for r in rows}


def _has_col(conn, table: str, col: str) -> bool:
    return bool(conn.execute("select 1 from information_schema.columns where table_schema = 'public' and table_name = %s and column_name = %s", (table, col)).fetchone())


def company_id(conn, key: str) -> str:
    r = conn.execute("select id::text from companies where slug = %s or id::text = %s", (key, key)).fetchone()
    if not r:
        raise LookupError(f"no company '{key}'")
    return r["id"]


def financial_ratios(conn, cid: str, h: P.Hist, shares: float | None, price: dict | None, last: int = 5) -> list[dict]:
    """Ratios that suit a bank or insurer: book value, return on equity, P/B, P/E, payout (and stored bank metrics)."""
    out = []
    for y in h.years[-last:]:
        ni, eq, div = h.get("net_income_parent", y), h.get("equity_parent", y), h.get("dividends_paid", y)
        prev = h.get("equity_parent", y - 1)
        out.append({"year": y, "net_income": ni, "equity": eq, "roe": ni / mean([eq, prev]) if ni is not None and eq and prev else None,
                    "payout": div / ni if div is not None and ni and ni > 0 else None, "total_assets": h.get("total_assets", y)})
    return out


def rate_for(conn, currency: str | None, today: date) -> dict | None:
    return (base_rate(conn, currency, today) or base_rate_substitute(conn, currency, today)) if currency else None


def equity_value(conn, cid: str, company: dict, h: P.Hist, series: cf.Series, currency: str | None, shares: float | None, price: dict | None,
                 today: date, m: dict) -> dict:
    """Value from equity and return on equity for companies without a meaningful margin plan. {missing: [...]} when an input is missing."""
    b = h.years[-1]
    if price is None and m.get("price_issue") == "price_implausible":
        shares = None
    roes = [x["roe"] for x in financial_ratios(conn, cid, h, shares, price, 8) if x["roe"] is not None]
    br = rate_for(conn, currency, today)
    eq = h.get("equity_parent", b)
    miss = [c for c, x in (("equity", eq), ("shares", shares), ("base_rate", br)) if not x] + ([] if len(roes) >= 3 else ["net_income_parent"])
    if miss:
        return {"missing": miss}
    mc = price["close"] * shares if price else None
    bt = beta_source.choose(conn, cid, company, today, None, mc)
    pay = [min(1.0, d / n) for y in h.years[-3:] if (d := h.get("dividends_paid", y)) is not None and (n := h.get("net_income_parent", y)) and n > 0]
    payout = mean(pay) if pay else P.PAYOUT_CONVENTION
    kw = dict(base_rate=br["rate"], beta=bt["beta"], mrp_after=capital_market.mrp(today), mrp_before=capital_market.mrp(today, after_tax=False), payout=payout)
    # revaluations swing over the years: property and holdings use the average of all stored years
    sc = equity_model.scenarios(eq, roes, window=len(roes) if m["financial"] in ("a property company", "a holding company") else 3, **kw)
    if not sc:
        return {"missing": ["no_value"]}
    fy_end = h.ltm["end"] if h.ltm else fiscal_year_end(conn, cid, b, company)
    days = max(0, (today - fy_end).days) if fy_end else 0
    items = {}
    for k, r in sc.items():
        items[k] = {"roe": r["roe"], "idw": r["idw"] * (1 + r["k_after"]) ** (days / 365) / shares if r.get("idw") and r["idw"] > 0 else None,
                    "market": r["market"] * (1 + r["k_before"]) ** (days / 365) / shares if r.get("market") and r["market"] > 0 else None}
    if price and items["base"]["idw"] and P.far_from_price(items["base"]["idw"], price["close"]):
        return {"missing": ["far_from_price"], "withheld": items["base"]["idw"]}
    pe = peers_block(conn, cid, company, h, shares, currency, None, None)
    pe["agg"].pop("ev_ebit", None)
    return {"missing": [], "items": items, "rows": sc["base"]["rows"], "k_after": sc["base"]["k_after"], "k_before": sc["base"]["k_before"], "growth": sc["base"]["growth"],
            "equity": eq, "payout": payout, "payout_stored": bool(pay), "beta": bt, "base_rate": br, "faub": capital_market.faub_mrp(today), "days": days, "peers": pe}


CAPTIVE = ("CL.GD.AUT", "IN.EQ.MCH.HVY")      # makers of vehicles and heavy machines, which finance their customers


def captive_split(conn, cid: str, h: P.Hist, series: cf.Series, base: int) -> tuple[P.Hist, dict] | None:
    """(figures of the industrial business, finance arm) when the group's own tables prove the split; None otherwise."""
    fa = finance_arm.read(conn, cid, base)
    if not fa:
        return None
    ys = [y for y in (base - 2, base - 1, base) if y in fa["years"]]
    g = fa["years"][base]["group_revenue"]
    total = cf.val(series, "total_equity", base) or h.get("equity_parent", base)
    if not total or abs(fa["equity"]["group"] / total - 1) > 0.02:       # the balance sheet must be the group's own
        return None
    if len(ys) < 2 or not h.get("revenue", base) or abs(g / h.get("revenue", base) - 1) > 0.02:
        return None
    v = {k: dict(x) for k, x in h.v.items()}
    for code, key in (("revenue", "revenue"), ("ebit", "ebit"), ("profit_before_tax", "pbt")):
        v[code] = {y: fa["years"][y][key] for y in ys if fa["years"][y][key] is not None}
    tax = [h.get("income_tax", y) / h.get("profit_before_tax", y) for y in ys if h.get("income_tax", y) is not None and (h.get("profit_before_tax", y) or 0) > 0]
    t = mean(x for x in tax if 0 <= x <= 0.6) if any(0 <= x <= 0.6 for x in tax) else None
    if t is None or h.get("equity_parent", base) is None:
        return None
    fs = {y: (fa["years"][y]["fs_pbt"] if fa["years"][y]["fs_pbt"] is not None else fa["years"][y]["fs_ebit"]) for y in ys}
    if any(x is None for x in fs.values()):
        return None
    for y in ys:       # taxes and earnings of the industrial part
        if h.get("income_tax", y) is not None:
            v["income_tax"][y] = h.get("income_tax", y) - fs[y] * t
        for code in ("net_income", "net_income_parent"):
            if h.get(code, y) is not None:
                v[code][y] = h.get(code, y) - fs[y] * (1 - t)
    if any(y not in v["profit_before_tax"] for y in ys):      # the split tables stop at the operating result: the rest of the group's profit is industrial
        v["profit_before_tax"] = {y: h.get("profit_before_tax", y) - fs[y] for y in ys if h.get("profit_before_tax", y) is not None}
    v["equity_parent"] = {base: h.get("equity_parent", base) - fa["equity"]["fs"]}
    v["total_debt"] = {}       # the debt belongs almost wholly to the finance business
    if v["equity_parent"][base] <= 0 or (v["net_income_parent"].get(base) or 0) <= 0:
        return None
    return P.Hist(ys, v), {"equity": fa["equity"]["fs"], "earnings": {y: fs[y] * (1 - t) for y in ys}, "revenue": fa["years"][base]["fs_revenue"], "tax": t, "sources": fa["sources"],
                           "roe": mean(fs.values()) * (1 - t) / fa["equity"]["fs"]}


def full(conn, cid: str, company: dict, h: P.Hist, src: dict, series: cf.Series, currency: str | None, shares: float | None, price: dict | None, today: date,
         m: dict, filled: list[str], stat: float | None, ids: set, overrides, probabilities, planning_rows) -> None:
    """Planning calculation, value following IDW S 1, scenarios, and the separate market view."""
    oics = company.get("oics_code") or ""
    split = None
    if oics.startswith(CAPTIVE):
        hf = P.Hist([y for y in h.years if not (h.ltm and y == h.years[-1])], h.v)
        split = captive_split(conn, cid, hf, series, hf.years[-1]) if hf.years else None
        if split and h.ltm:        # the split exists only for full years: the whole plan then rests on the year
            h = P.Hist(hf.years, {c: {y: x for y, x in s.items() if y in hf.years} for c, s in h.v.items()})
            m.update(years=h.years, v=h.v, base=h.years[-1], basis="fy")
            filled = [*filled, "fy_for_split"]
    base = h.years[-1]
    sb = base - 1 if h.ltm else base          # the last full year, for figures that only years have
    fy_end = h.ltm["end"] if h.ltm else fiscal_year_end(conn, cid, base, company)
    br = rate_for(conn, currency, today)
    nd = net_debt(series, base, h)
    mc = price["close"] * shares if price and shares else None
    bt = beta_source.choose(conn, cid, company, today, nd, mc)
    faub = capital_market.faub_mrp(today)
    lo, hi = faub["after_personal_tax"]
    # targets and estimates are made for fiscal years: they do not fit a plan that starts with the last four quarters
    ol = None if h.ltm else outlook(conn, cid, base, h.get("revenue", base), {base: h.growth("revenue", base)} if h.growth("revenue", base) is not None else None)
    rev = h.get("revenue", base)
    captive = False
    arm = None
    if oics.startswith(CAPTIVE):
        ta = h.get("total_assets", base)
        if split:
            hp, arm = split
        elif ta and rev and (ta - (h.get("goodwill", base) or 0.0) - (h.get("intangible_assets", base) or 0.0)) > 1.25 * rev:
            captive = True       # a balance sheet this long against revenue holds a finance business
    hp = hp if arm else h
    mt = capital_market.minimum_tax(today)
    p = P.Params(br["rate"] if br else None, capital_market.mrp(today), bt["beta"], shares=shares, fy_end=fy_end, valuation_date=today,
                 minimum_tax=mt["rate"] if mt and not oics.startswith("RE") and (rev or 0) >= mt["group_revenue_eur"] else None, statutory_tax=stat)
    d, missing, limits = P.drivers(hp, p.growth, stat, captive)
    d["minimum_tax"] = p.minimum_tax
    for x in filled:
        if x not in limits:
            limits.append(x)
    missing += [k for k, x in (("base_rate", p.base_rate), ("shares", p.shares)) if x is None]
    if h.ltm and conn.execute("select 1 from guidance_statements where company_id = %s and fiscal_year >= %s and kind in ('range', 'point') and metric = 'revenue_growth' limit 1", (cid, sb + 1)).fetchone():
        limits.append("outlook_not_used")
    limits += ["fy_end"] if fy_end is None else []
    if br and br.get("substitute"):
        limits.append("base_rate_substitute")
    if bt["source"] != "own":
        limits.append("beta_" + bt["source"])
    if captive:
        limits.append("captive")
    if shares and (h.ltm is None and cf.val(series, "shares_outstanding", base) is None) and not any(x.startswith("shares_") for x in limits):
        limits.append("shares_weighted")
    # amortisation that is not replaced: only when the investment in intangibles is part of the stored capex
    _, used = cf.capex_total(series, sb)
    if d and not (set(used) & {"capex_total", "capex_intangibles"} or company.get("country_code") == "US"):
        d["excess_da"] = 0.0
    surplus = surplus_cash(series, h, base) if not arm and not captive else None
    if surplus and d.get("finance") is not None:
        p.non_operating_assets = surplus
        d["finance"] = min(d["finance"], 0.0)      # its interest must not count twice
    if surplus is None:
        limits.append("non_operating")
    if arm and not missing:
        kw = dict(base_rate=p.base_rate, beta=p.beta, mrp_after=p.mrp, mrp_before=capital_market.mrp(today, after_tax=False), payout=d["payout"])
        try:
            r = equity_model.run(arm["equity"], arm["roe"], **kw)
            arm.update(idw=r["idw"], market=r["market"], k_after=r["k_after"], k_before=r["k_before"])
        except ValueError:
            r = None
        if not r or not r["idw"] or r["idw"] <= 0:
            missing.append("no_value")
        else:
            p.other_parts = r["idw"]
            limits.append("finance_arm")
    m.update(params={k: (x.isoformat() if isinstance(x, date) else x) for k, x in p.__dict__.items()}, base_rate=br, beta=bt, mrp_range=[lo, hi], faub=faub,
             idw_s1=capital_market.idw_s1(today), outlook=ol, drivers=d, missing=missing, limits=limits, finance_arm=arm, net_debt=nd)
    if not missing and ol and not arm:
        d["g0_history"], d["g0"] = d["g0"], max(-0.10, min(P.GROWTH_MAX, ol["mid"]))
    sc = None
    se = bt["se"]
    if not missing and not planning_rows:
        sc = P.scenarios(hp, d, p, se, None if arm else ol, overrides, probabilities)
        if sc["items"]["base"]["value"] is None:
            m["missing"] = missing = ["no_value"]
    elif not missing:
        rows = P.user_plan_rows(hp, d, planning_rows)
        v = P.value(rows, p)
        sc = P.scenarios(hp, d, p, se, None if arm else ol, overrides, probabilities)
        sc["items"]["base"].update(rows=rows, value=v, per_share=v["per_share"], equity_value=v["equity_value"], k=v["k"])
    if arm:      # the plan shows the industrial business alone: its balance sheet opens with that part's figures
        m["plan_v"] = {c: {base: hp.get(c, base)} for c in ("revenue", "equity_parent") if hp.get(c, base) is not None}
    nci = cf.val(series, "nci", sb)
    if not missing and not overrides and not planning_rows:
        b = sc["items"]["base"]
        why = P.unreliable(d, b["value"], limits)
        if not why and price and P.far_from_price(b["per_share"], price["close"]):
            why = ["far_from_price"]
        if why:
            m["withheld"] = {"per_share": b["per_share"], "reasons": why}     # for checks only, never printed
            m["missing"] = missing = why
    if missing:
        m["type"] = "short"
        if rev and shares:
            m["peers"] = peers_block(conn, cid, company, h, shares, currency, nd, nci)
        return
    m["type"] = "full"
    b = sc["items"]["base"]
    m["user_plan"] = bool(planning_rows)
    m["scenarios"] = {"changed": sc["changed"], "probabilities": sc["probabilities"], "weighted": sc["weighted"],
                      "items": {k: {x: it[x] for x in ("drivers", "rows", "k", "per_share", "equity_value")} for k, it in sc["items"].items()}}
    m["value"] = b["value"]
    m["bridge"] = None if planning_rows or arm else P.bridge(hp, b["d"], b["rows"])
    m["sensitivity"] = P.sensitivity(b["rows"], b["params"])
    m["tornado"] = P.drivers_of_value(hp, b["d"], b["params"], b["per_share"])
    m["gap"] = P.gap_analysis(hp, b["d"], b["params"], b["per_share"], price["close"]) if price and not planning_rows else         ({"price": price["close"], "per_share": b["per_share"], "deviation": b["per_share"] / price["close"] - 1, "k": b["k"], "implied_k": None,
          "implied_g": None, "implied_margin": None, "implied_g0": None} if price else None)
    m["peers"] = peers_block(conn, cid, company, h, shares, currency, nd, nci)
    mv = {"dcf": market_view.dcf(b["rows"], base_rate=p.base_rate, beta=p.beta, mrp_before=market_view.mrp_before(today), days=b["value"]["days"],
                                 non_operating=p.non_operating_assets, other_parts=arm["market"] if arm else None, shares=shares),
          "multiples": m["peers"]["agg"], "mrp_range": faub["before_personal_tax"]}
    if len(d["margins"]) > 1 and list(d["margins"].values())[-1] and not arm and not planning_rows:      # what a reader of the last report would extrapolate
        last = list(d["margins"].values())[-1]
        x = market_view.dcf(P.plan(hp, {**b["d"], "margin": last, "margin0": last}), base_rate=p.base_rate, beta=p.beta, mrp_before=market_view.mrp_before(today), days=b["value"]["days"],
                            non_operating=p.non_operating_assets, shares=shares)
        mv["dcf_last_margin"] = {"margin": last, "per_share": x["per_share"]} if x else None
    mv["consensus"] = None if h.ltm else market_view.consensus(conn, cid, base, (mv["multiples"].get("pe") or {}).get("median"), price["close"] if price else None)
    mv["summary"] = market_view.summary(mv)
    m["market_view"] = mv
    if "dividends" in limits:
        alt = [P.value(P.plan(hp, {**b["d"], "payout": q}), b["params"])["per_share"] for q in (0.0, 1.0)]
        m["payout_range"] = [min(alt), max(alt)]
    if ol and ol.get("filing_id"):
        ids.add(ol["filing_id"])
    for x in (arm or {}).get("sources", []):
        ids.add(x["filing_id"])


def build(conn, key: str, *, overrides: dict | None = None, probabilities: dict | None = None, planning_rows: list[dict] | None = None,
          today: date | None = None, narrative: dict | None = None, web: list[dict] | None = None) -> dict:
    today = today or date.today()
    cid = company_id(conn, key)
    t = loaders.load_target(conn, cid)
    company, series, currency = t["company"], t["series"], (t["currency"] or "").strip() or None
    h, src = history(series)
    base = h.years[-1] if h.years else None
    fin_kind = suitability.kind(company, series)
    oics = company.get("oics_code") or ""
    if not fin_kind and base is None:      # no revenue line: a bank or a holding still has equity and net income
        h2, src2 = history(series, "total_equity")
        if len(h2.years) >= 3 and all(h2.get("net_income", y) is not None or h2.get("net_income_parent", y) is not None for y in h2.years[-3:]):
            h, src, base, fin_kind = h2, src2, h2.years[-1], ("a holding company" if oics.startswith("FI") else None)
            if fin_kind is None:
                h, src, base = P.Hist([], {}), {}, None
    elif fin_kind:
        h2, src2 = history(series, "total_equity")
        if len(h2.years) > len(h.years):
            h, src = h2, src2
            base = h.years[-1]
    if not fin_kind and oics.startswith("RE") and company.get("country_code") != "US":
        fin_kind = "a property company"
    stat = statutory_tax(company)
    from app import current
    cur = current.load(conn, cid)
    fy_base = base
    if base and cur.currency == currency and not planning_rows:
        add_ltm(conn, h, src, cur)
        base = h.years[-1]

    def raw(c: str, y: int) -> float | None:
        if h.ltm and y == h.years[-1]:
            return cur.values.get(c) if cur.on.get(c, ("fy",))[0] in ("ttm", "quarter") else None
        return cf.val(series, c, y)
    filled = inputs.fill(h, src, raw, stat, (lambda: shares_text.read(conn, cid, fy_base)) if base else None)
    shares = h.get("shares", base) if base else None
    price, price_issue = price_block(conn, cid, currency, shares, h, today) if base else (None, "no_price")
    if price_issue == "price_implausible" and shares:      # price and figures do not fit: most likely the share count is wrong, so there is no value per share
        shares, price_issue = None, "price_implausible"
    idx = [r["index_code"] for r in conn.execute("select index_code from index_members where company_id = %s order by 1", (cid,)).fetchall()]
    isin = conn.execute("""select value from company_identifiers where company_id = %s and scheme = 'isin' order by is_primary desc limit 1""", (cid,)).fetchone()
    m: dict = {"template": TEMPLATE, "date": today.isoformat(), "company": {**{k: company.get(k) for k in ("id", "slug", "name", "country_code", "country_name", "oics_code",
               "industry_label", "description", "homepage_url")}, "isin": isin["value"] if isin else None, "indices": idx}, "currency": currency,
               "years": h.years, "v": h.v, "src": src, "base": base, "shares": shares, "price": price, "price_issue": price_issue,
               "fy_base": fy_base, "basis": "ttm" if h.ltm else "fy", "period_end": (h.ltm["end"] if h.ltm else cur.fy_end).isoformat() if (h.ltm or cur.fy_end) else None,
               "growth_now": h.growth("revenue", base) if base else None, "ltm": {"balance": h.ltm["balance"], "accession": h.ltm["accession"]} if h.ltm else None, "now": None, "financial": fin_kind, "narrative": narrative, "web": web or [], "missing": [], "limits": []}
    ids = {s.get("filing_id") for d in src.values() for s in d.values() if s.get("filing_id")}
    if price and cur.currency == currency and not current.implausible(cur, price["close"]):
        m["now"] = {k: {"value": x["value"], "basis": x["basis"], "end": x["end"].isoformat() if x["end"] else None} for k, x in current.ratios(cur, price["close"]).items()}
        m["now"]["eps"] = {"value": cur.values.get("eps_diluted"), "basis": cur.on.get("eps_diluted", ("fy",))[0], "end": m["period_end"]}
    m["segments"] = segments(conn, cid, fy_base) if base else None
    m["esg"] = esg(conn, cid)
    ids |= {e["filing_id"] for e in m["esg"] if e["filing_id"]}
    if m["segments"]:
        ids.add(m["segments"]["filing_id"])
    stale = base is not None and base < today.year - 2
    if fin_kind and base and not stale:
        m["type"] = "financial"
        m["ratios"] = financial_ratios(conn, cid, h, shares, price)
        m["limits"] = filled
        m["equity_value"] = equity_value(conn, cid, company, h, series, currency, shares, price, today, m)
    elif not base or stale:
        m["type"], m["missing"] = "short", (["stale"] if stale else ["history"])
        if fin_kind:
            m["financial"] = None
    else:
        full(conn, cid, company, h, src, series, currency, shares, price, today, m, filled, stat, ids, overrides, probabilities, planning_rows)
    from app.report_pdf import themes
    m["themes"] = themes.load(conn, cid)
    ids |= {r["passage"]["filing_id"] for r in (m["themes"] or {}).get("named", [])[:themes.MAX_ROWS] if r.get("passage")}
    m["filings"] = filings_list(conn, cid, ids)
    return m


def evidence_hash(m: dict, pictures: list[dict], page: str = "") -> str:
    """Same evidence, same pictures, same layout: same file. The report date is part of it (the value date is today).
    page: the rendered HTML, so that a new version of the layout code does not hand out the file the old one printed."""
    blob = json.dumps({"m": m, "p": [x.get("title") for x in pictures], "html": hashlib.sha256(page.encode()).hexdigest() if page else None}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:32]
