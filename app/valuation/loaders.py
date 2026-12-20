"""Database loaders for the valuation workbench: target figures with citations, peers, prices, market returns."""
from __future__ import annotations

from datetime import date, timedelta

from app.analysis import cashflow as cf
from app.analysis import loaders as aload
from app.i18n import tl

PEER_CODES = ["revenue", "ebitda", "ebit", "operating_income", "net_income", "net_income_parent", "total_equity", "equity_parent",
              "operating_cash_flow", "total_debt", "cash", "nci", "shares_outstanding", "shares_weighted_diluted",
              "depreciation_amortisation", "cf_depreciation_amortisation", "noncurrent_lease_liabilities",
              "current_lease_liabilities", "pension_liabilities"]


def load_target(conn, cid: str) -> dict:
    c = conn.execute(
        """select c.id::text, c.slug, c.name, c.country_code, co.name as country_name, c.oics_code, c.industry_label,
                  c.fiscal_year_end_mmdd, c.description, c.homepage_url, c.listing_status
           from companies c left join countries co on co.alpha_2 = c.country_code where c.id = %s""", (cid,)).fetchone()
    series, cur = aload.load_series(conn, cid)
    return {"company": dict(c), "series": series, "currency": cur}


def fy_end_month(company: dict) -> int:
    mmdd = company.get("fiscal_year_end_mmdd") or "1231"
    try:
        return int(str(mmdd).zfill(4)[:2]) or 12
    except ValueError:
        return 12


def target_metrics(series: cf.Series, year: int) -> dict:
    v = lambda c: cf.val(series, c, year)  # noqa: E731
    ebit, _ = cf.first(series, ["ebit", "operating_income"], year)
    ebitda = v("ebitda")
    if ebitda is None and ebit is not None:
        da, _ = cf.d_and_a(series, year)
        ebitda = ebit + da if da is not None else None
    rev = v("revenue")
    prev = cf.val(series, "revenue", year - 1)
    shares, _ = cf.first(series, ["shares_outstanding", "shares_weighted_diluted", "shares_weighted_basic"], year)
    return {"year": year, "revenue": rev, "ebitda": ebitda, "ebit": ebit,
            "net_income": v("net_income_parent") or v("net_income"), "book_equity": v("equity_parent") or v("total_equity"),
            "operating_cash_flow": v("operating_cash_flow"), "shares": shares,
            "ebit_margin": ebit / rev if ebit is not None and rev else None,
            "growth": rev / prev - 1 if rev and prev else None}


def net_debt_values(series: cf.Series, year: int) -> tuple[dict, dict]:
    v = lambda c: cf.val(series, c, year)  # noqa: E731
    parts = [v(c) for c in ("noncurrent_borrowings", "current_borrowings", "current_portion_lt_borrowings")]
    fin = sum(p for p in parts if p is not None) if any(p is not None for p in parts) else None
    fin_src = tl("noncurrent + current borrowings", "lang- + kurzfristige Finanzverbindlichkeiten")
    total_debt = v("total_debt")
    leases = [v("noncurrent_lease_liabilities"), v("current_lease_liabilities")]
    lease = sum(x for x in leases if x is not None) if any(x is not None for x in leases) else None
    if fin is None and total_debt is not None:
        # total_debt (standardised) may already include leases: then do not add them twice
        fin, fin_src = (total_debt - (lease or 0.0)), tl("total debt minus lease liabilities", "Finanzverbindlichkeiten gesamt abzüglich Leasingverbindlichkeiten")
    assoc = v("equity_method_investments") or v("x_investment_accounted_for_using_equity_method")
    values = {"financial_debt": fin, "lease_liabilities": lease, "pension_liabilities": v("pension_liabilities"),
              "cash": v("cash"), "other_financial_assets": v("other_current_financial_assets"), "minorities": v("nci"),
              "associates": assoc}
    sources = {k: cf.src(series, code, year) for k, code in (
        ("lease_liabilities", "noncurrent_lease_liabilities"), ("pension_liabilities", "pension_liabilities"), ("cash", "cash"),
        ("other_financial_assets", "other_current_financial_assets"), ("minorities", "nci"),
        ("associates", "equity_method_investments"))}
    sources["financial_debt"] = {"basis": fin_src, **(cf.src(series, "noncurrent_borrowings", year) or cf.src(series, "total_debt", year) or {})}
    return values, sources


def price_info(conn, cid: str, reporting_currency: str | None = None) -> dict | None:
    """Latest close, 3-month average, 52-week range via the StoredPrices provider: minor units, FX conversion
    to the reporting currency and the ADR guard come from there. Opt-in data, never exported."""
    from app.analysis.prices import StoredPrices

    sp = StoredPrices(conn, cid, reporting_currency)
    if not sp.available:
        return None
    last = sp.latest()
    if not last:
        return None
    if last.get("price") is None:
        return {"date": last["date"], "close": None, "currency": last.get("currency"), "note": last.get("note"), "usable": False}
    end = date.fromisoformat(last["date"])
    pts = sp.history(start=end - timedelta(days=366), end=end, weekly=False)
    c3 = [p.price for p in pts if p.day >= end - timedelta(days=91)]
    c52 = [p.price for p in pts]
    return {"date": last["date"], "close": last["price"], "currency": last.get("currency"), "usable": True,
            "avg_3m": sum(c3) / len(c3) if c3 else None, "low_52w": min(c52) if c52 else None,
            "high_52w": max(c52) if c52 else None, "provider": last.get("provider"), "symbol": last.get("symbol"),
            "fx": {k: last[k] for k in ("converted_from", "fx_factor", "fx_basis") if k in last} or None,
            "note": tl("Prices from the opt-in provider (personal/educational use); never part of exports.",
                       "Kurse vom optionalen Anbieter (private und Lehrzwecke); nie Teil der Exporte.")}


def daily_prices(conn, cid: str, since: date) -> list[tuple[date, float]]:
    """Daily closes (total return: adjusted for splits and dividends) for beta regressions, via StoredPrices."""
    from app.analysis.prices import StoredPrices

    sp = StoredPrices(conn, cid)
    return [(p.day, p.price) for p in sp.history(start=since, weekly=False, total_return=True)] if sp.available else []


def index_memberships(conn, cid: str) -> list[str]:
    try:
        return [r["index_code"] for r in conn.execute("select index_code from index_members where company_id = %s", (cid,)).fetchall()]
    except Exception:
        return []


def market_series(conn, index_code: str | None, since: date, region: str) -> tuple[list[tuple[date, float]] | dict[str, float], str]:
    """Index levels when loaded (weekly or monthly beta), else Fama-French market returns (monthly only)."""
    if index_code:
        rows = conn.execute("select date, close from index_levels where index_code = %s and date >= %s order by date",
                            (index_code, since)).fetchall()
        if len(rows) > 60:
            return [(r["date"], float(r["close"])) for r in rows if r["close"]], tl(f"index levels {index_code}", f"Indexstände {index_code}")
    rows = conn.execute(
        """select date, mkt_rf, rf from factor_returns where region = %s and freq = 'monthly' and date >= %s order by date""",
        (region, since)).fetchall()
    return ({f"{r['date'].year}-{r['date'].month:02d}": float(r["mkt_rf"]) + float(r["rf"]) for r in rows},
            tl(f"Fama-French {region} market return (Mkt-RF + RF), monthly",
               f"Fama-French-Marktrendite {'USA' if region == 'us' else 'Europa' if region == 'europe' else region} (Mkt-RF + RF), monatlich"))


def peer_candidates(conn, cid: str, company: dict, limit: int = 12, add: list[str] | None = None,
                    remove: list[str] | None = None) -> tuple[list[dict], str]:
    """Peers by OICS (same industry -> group -> sector), then industry label, then country; with latest-FY metrics."""
    remove = set(remove or [])
    code = company.get("oics_code") or ""
    levels = []
    if code:
        parts = code.split(".")
        for n in range(len(parts), 0, -1):
            levels.append((".".join(parts[:n]), f"OICS {'.'.join(parts[:n])}"))
    basis = None
    picked: list[str] = []
    for prefix, label in levels:
        rows = conn.execute(
            """select c.id::text from companies c join company_latest_fy l on l.company_id = c.id
                 left join company_metrics m on m.company_id = c.id and m.fiscal_year = l.fiscal_year and m.code = 'revenue'
               where c.merged_into_id is null and c.id <> %s and (c.oics_code = %s or c.oics_code like %s)
               order by abs(ln(greatest(coalesce(m.value, 1), 1)) - ln(greatest(coalesce(%s, 1), 1))) limit %s""",
            (cid, prefix, prefix + ".%", _target_revenue(conn, cid), limit * 2)).fetchall()
        if len(rows) >= 5 or prefix == levels[-1][0]:
            picked, basis = [r["id"] for r in rows], label
            break
    if not picked and company.get("industry_label"):
        rows = conn.execute(
            """select c.id::text from companies c join company_latest_fy l on l.company_id = c.id
               where c.merged_into_id is null and c.id <> %s and c.industry_label = %s limit %s""",
            (cid, company["industry_label"], limit * 2)).fetchall()
        picked, basis = [r["id"] for r in rows], tl(f"industry: {company['industry_label']}", f"Branche: {company['industry_label']}")
    if not picked:
        rows = conn.execute(
            """select c.id::text from companies c join company_latest_fy l on l.company_id = c.id
               where c.merged_into_id is null and c.id <> %s and c.country_code = %s limit %s""",
            (cid, company.get("country_code"), limit * 2)).fetchall()
        picked, basis = [r["id"] for r in rows], tl(f"country: {company.get('country_code')}", f"Land: {company.get('country_code')}")
    ids = [i for i in picked if i not in remove]
    # prefer peers with prices (multiples need a market value), then keep size order
    with_price = {r["cid"] for r in conn.execute("select company_id::text as cid from price_symbols where status = 'ok' and company_id = any(%s::uuid[])",
                                                 (ids,)).fetchall()} if ids else set()
    ids = sorted(ids, key=lambda i: (i not in with_price, ids.index(i)))[:limit]
    for a in add or []:
        if a not in ids and a != cid:
            ids.append(a)
    return [peer_row(conn, i) for i in ids], basis or tl("none", "keine")


def _target_revenue(conn, cid: str) -> float | None:
    r = conn.execute("""select m.value from company_metrics m join company_latest_fy l on l.company_id = m.company_id
                        and l.fiscal_year = m.fiscal_year where m.company_id = %s and m.code = 'revenue'""", (cid,)).fetchone()
    return float(r["value"]) if r and r["value"] is not None else None


def peer_row(conn, pid: str) -> dict:
    """Figures and market value of one company, from app.current: the last four quarters where they exist, else the last fiscal year."""
    from app import current
    c = conn.execute("select id::text, slug, name, country_code, oics_code from companies where id = %s", (pid,)).fetchone()
    k = current.load(conn, pid)
    v = k.values
    ebit = v.get("ebit") if v.get("ebit") is not None else v.get("operating_income")
    nd = v.get("net_debt")
    if nd is None and v.get("total_debt") is not None:
        nd = v["total_debt"] - (v.get("cash") or 0.0)
    price = price_info(conn, pid, k.currency) if k.fy else None
    mc, pe, pb, ev_ebitda, note = None, None, None, None, None
    if price and not price.get("usable"):
        note, price = price.get("note") or tl("price not usable", "Kurs nicht verwendbar"), None
    elif price and k.shares:
        why = current.implausible(k, price["close"])
        if why:
            note = why
        else:
            r = current.ratios(k, price["close"])
            mc, pe, pb, ev_ebitda = (r[x]["value"] for x in ("market_cap", "pe", "pb", "ev_ebitda"))
    else:
        note = tl("no price (opt-in provider)", "kein Kurs (optionaler Anbieter)") if not price else tl("no share count", "keine Aktienzahl")
    rev, prev = v.get("revenue"), None
    if k.basis == "ttm":
        prev = k.prior.get("revenue")
    elif k.fy:
        p = conn.execute("""select value::float8 as v from financial_values where company_id = %s and fiscal_year = %s and fiscal_period = 'FY' and known_to is null
                            and line_item_code = 'revenue' limit 1""", (pid, k.fy - 1)).fetchone()
        prev = p["v"] if p else None
    return {"company_id": c["id"], "slug": c["slug"], "name": c["name"], "country_code": c["country_code"], "oics_code": c["oics_code"], "fiscal_year": k.fy,
            "basis": k.basis, "period_end": k.period_end.isoformat() if k.period_end else None, "currency": k.currency, "revenue": rev, "ebitda": v.get("ebitda"), "ebit": ebit,
            "net_income": v.get("net_income_parent") if v.get("net_income_parent") is not None else v.get("net_income"),
            "book_equity": v.get("equity_parent") if v.get("equity_parent") is not None else v.get("total_equity"),
            "operating_cash_flow": v.get("operating_cash_flow"), "net_debt": nd, "minorities": v.get("nci") or 0.0, "shares": k.shares, "market_cap": mc, "pe": pe, "pb": pb,
            "ev_ebitda": ev_ebitda, "price": price, "market_note": note, "ebit_margin": ebit / rev if ebit is not None and rev else None,
            "growth": rev / prev - 1 if rev and prev else None}
