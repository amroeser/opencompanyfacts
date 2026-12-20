"""Database loaders and default-assumption builder for the analysis engine."""
from __future__ import annotations

from typing import Any

from app.analysis import cashflow as cf
from app.analysis import reference as ref
from app.analysis.dcf import DcfInputs, WaccInputs
from app.analysis.prices import implausible_market_cap
from app.db import connect
from app.i18n import lang, tl


def load_company(conn, cid: str) -> dict:
    return conn.execute(
        """select c.id::text, c.slug, c.name, c.country_code, co.name as country_name, c.oics_code
           from companies c left join countries co on co.alpha_2 = c.country_code where c.id = %s""", (cid,)).fetchone()


def load_series(conn, cid: str) -> tuple[cf.Series, str | None]:
    rows = conn.execute(
        """select fv.line_item_code, fv.fiscal_year, fv.value, fv.currency, fv.method, fv.source_page,
                  fv.source_filing_id::text, f.title as filing_title,
                  case when x.id is not null then x.taxonomy || ':' || x.concept end as concept
           from financial_values fv
           left join xbrl_facts x on x.id = fv.source_fact_id
           left join filings f on f.id = fv.source_filing_id
           where fv.company_id = %s and fv.known_to is null and fv.fiscal_period = 'FY'""", (cid,)).fetchall()
    series: cf.Series = {}
    currencies: dict[str, int] = {}
    for r in rows:
        series.setdefault(r["line_item_code"], {})[r["fiscal_year"]] = {
            "value": float(r["value"]), "method": r["method"], "page": r["source_page"],
            "source_filing_id": r["source_filing_id"], "filing_title": r["filing_title"], "concept": r["concept"]}
        if r["currency"] and r["currency"].strip() not in ("N/A", ""):
            currencies[r["currency"].strip()] = currencies.get(r["currency"].strip(), 0) + 1
    cur = max(currencies, key=currencies.get) if currencies else None
    return fill_shares(series), cur


def fill_shares(series: cf.Series) -> cf.Series:
    """Years without any share count get net income of the owners / basic EPS, named as derived (BMW prints an EPS per class
    and no count): an estimate of the weighted average, used only while no report gives the count. Changes series."""
    from app.share_units import implied_shares

    counts = ("shares_outstanding", "shares_weighted_basic", "shares_weighted_diluted")
    for y, e in (series.get("eps_basic") or {}).items():
        if any(cf.val(series, c, y) for c in counts):
            continue
        ni = cf.val(series, "net_income_parent", y)
        n = implied_shares(ni, e.get("value"))
        if n:
            series.setdefault("shares_weighted_basic", {})[y] = {
                **{k: e.get(k) for k in ("page", "source_filing_id", "filing_title")}, "value": n, "method": "derived",
                "concept": "net income attributable to owners / basic EPS"}
    # one share count far from all others of the company is no share count
    for c in counts:
        vals = sorted(p["value"] for k in counts for p in (series.get(k) or {}).values() if p.get("value"))
        mid = vals[len(vals) // 2] if len(vals) >= 3 else None
        for y in [y for y, p in (series.get(c) or {}).items() if not p.get("value") or p["value"] < 1e5 or mid and not 1 / 50 < p["value"] / mid < 50]:
            del series[c][y]
        if c in series and not series[c]:
            del series[c]
    return series


def _avg(xs: list[float | None]) -> float | None:
    v = [x for x in xs if x is not None]
    return sum(v) / len(v) if v else None


def _clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _p(x: float) -> str:
    """A percentage in text, in the request's language (2.50% / 2,50 %)."""
    return f"{x:.2%}" if lang() != "de" else f"{x * 100:.2f} %".replace(".", ",")


def _n(x: float) -> str:
    """A whole amount in text, in the request's language (1,234,567 / 1.234.567)."""
    return f"{x:,.0f}" if lang() != "de" else f"{x:,.0f}".replace(",", ".")


def _assume(value: Any, source: str, detail: str | None = None) -> dict:
    return {"kind": "assumption", "value": value, "basis": source, **({"detail": detail} if detail else {})}


def build_inputs(series: cf.Series, currency: str | None, company: dict, overrides: dict | None = None,
                 market: dict | None = None) -> tuple[DcfInputs, dict, list[str]]:
    """Default DCF assumptions from the company's own history + public reference data. Returns (inputs, assumptions, notes).

    `market`: optional latest price in the reporting currency (app.analysis.prices.market_snapshot). With a price and a
    share count, D/E and the WACC weights use the market value of equity instead of book values."""
    o = {k: v for k, v in (overrides or {}).items() if v is not None}
    notes: list[str] = []
    years = [y for y in cf.years_available(series) if cf.val(series, "revenue", y) is not None]
    if not years:
        raise LookupError(tl("No revenue history: a DCF needs at least one fiscal year with revenue.",
                             "Keine Umsatzhistorie: ein DCF braucht mindestens ein Geschäftsjahr mit Umsatzerlösen."))
    base_year = int(o.get("base_year") or years[-1])
    hist = [y for y in years if y <= base_year][-5:]
    last3 = hist[-3:]
    rev = cf.val(series, "revenue", base_year)
    S: dict[str, Any] = {"revenue": cf.src(series, "revenue", base_year)}

    # growth: revenue CAGR over the available history (max 5y), clipped to a sensible band
    g_hist = cf.cagr(cf.val(series, "revenue", hist[0]), rev, base_year - hist[0]) if len(hist) >= 2 else None
    growth_start = o.get("growth_start", _clip(g_hist, -0.10, 0.25) if g_hist is not None else 0.03)
    S["growth_start"] = _assume(growth_start, tl(f"revenue CAGR {hist[0]}–{base_year}", f"durchschnittliches jährliches "
                                                 f"Umsatzwachstum (CAGR) {hist[0]}–{base_year}") if g_hist is not None
                                else tl("default 3%", "Standardwert 3 %"),
                                tl(f"historical {_p(g_hist)}", f"historisch {_p(g_hist)}") if g_hist is not None else None)

    margins = [cf.div(cf.first(series, ["ebit", "operating_income"], y)[0], cf.val(series, "revenue", y)) for y in last3]
    m_hist = _avg(margins)
    margin_start = o.get("margin_start", m_hist if m_hist is not None else 0.10)
    margin_target = o.get("margin_target", margin_start)
    S["margin_start"] = _assume(margin_start, tl(f"average EBIT margin {last3[0]}–{last3[-1]}",
                                                 f"durchschnittliche EBIT-Marge {last3[0]}–{last3[-1]}") if m_hist is not None
                                else tl("default 10%", "Standardwert 10 %"))

    country = ref.country_data(company.get("country_name"), company.get("country_code"))
    eff = _avg([cf.effective_tax_rate(series, y) for y in last3])
    tax = o.get("tax_rate", _clip(eff, 0.10, 0.35) if eff is not None else (country.get("tax_rate") or 0.25))
    S["tax_rate"] = _assume(tax, tl("average effective tax rate (income tax / profit before tax)",
                                    "durchschnittliche effektive Steuerquote (Ertragsteuern / Ergebnis vor Steuern)") if eff is not None
                            else tl("statutory rate (Damodaran)", "gesetzlicher Steuersatz (Damodaran)"))

    def pct_of_rev(fn) -> float | None:
        return _avg([cf.div(fn(y), cf.val(series, "revenue", y)) for y in last3])
    capex_pct = o.get("capex_pct", pct_of_rev(lambda y: cf.capex_total(series, y)[0]) or 0.04)
    da_pct = o.get("da_pct", pct_of_rev(lambda y: cf.d_and_a(series, y)[0]) or capex_pct * 0.8)
    # NWC intensity anchored on the base year: avoids an artificial working-capital jump in forecast year 1
    nwc_now = cf.div(cf.operating_nwc(series, base_year), rev)
    nwc_pct = o.get("nwc_pct", nwc_now if nwc_now is not None else (pct_of_rev(lambda y: cf.operating_nwc(series, y)) or 0.0))
    S["capex_pct"] = _assume(capex_pct, tl(f"average capex / revenue {last3[0]}–{last3[-1]}",
                                           f"durchschnittliche Investitionen / Umsatzerlöse {last3[0]}–{last3[-1]}"))
    S["da_pct"] = _assume(da_pct, tl(f"average D&A / revenue {last3[0]}–{last3[-1]}",
                                     f"durchschnittliche Abschreibungen / Umsatzerlöse {last3[0]}–{last3[-1]}"))
    S["nwc_pct"] = _assume(nwc_pct, tl(f"operating NWC / revenue in {base_year} (inventories + receivables − payables ± contract balances)",
                                       f"operatives Nettoumlaufvermögen / Umsatzerlöse {base_year} (Vorräte + Forderungen − "
                                       "Verbindlichkeiten aus Lieferungen und Leistungen ± Vertragssalden)"))

    rf = ref.risk_free(currency or "EUR")
    risk_free = o.get("risk_free", rf["value"])
    S["risk_free"] = {"kind": "reference", "value": risk_free, "basis": rf["label"], "as_of": rf.get("as_of"), "url": rf.get("url"),
                      **({"note": rf["note"]} if rf.get("note") else {})}
    erp = o.get("erp", country["erp"])
    S["erp"] = {"kind": "reference", "value": erp, "basis": f"{country['label']}: {country.get('country') or tl('mature market', 'entwickelter Markt')}",
                "as_of": country.get("as_of"), "url": country.get("url")}
    ib = ref.industry_beta(o.get("industry"))
    beta_u = o.get("unlevered_beta", ib["unlevered_beta"])
    S["unlevered_beta"] = {"kind": "reference", "value": beta_u, "basis": f"{ib['label']}: {ib['industry']}", "as_of": ib.get("as_of"),
                           "url": ib.get("url"), **({"note": ib["note"]} if ib.get("note") else {})}

    debt = cf.val(series, "total_debt", base_year)
    if debt is None:
        parts = [cf.val(series, c, base_year) for c in ("noncurrent_borrowings", "current_borrowings", "current_portion_lt_borrowings",
                                                         "noncurrent_lease_liabilities", "current_lease_liabilities")]
        debt = sum(p for p in parts if p is not None) if any(p is not None for p in parts) else None
    equity_book = cf.val(series, "total_equity", base_year)
    if debt is None:
        # never treat missing debt as zero: fall back to the industry's D/E and leave net debt unknown
        ind_de = (ref.industries()["industries"].get(ib["industry"] or "", {}) or {}).get("debt_to_equity") or 0.2
        de = o.get("debt_to_equity", ind_de)
        S["debt_to_equity"] = _assume(de, tl(f"industry average D/E ({ib['industry']}), because no borrowings were extracted for {base_year}",
                                             f"Branchendurchschnitt Verschuldungsgrad ({ib['industry']}), weil für {base_year} "
                                             "keine Finanzverbindlichkeiten erfasst wurden"))
        notes.append(tl(f"No borrowings found in the {base_year} figures: net debt is unknown. Enter `net_debt` to get an equity value.",
                        f"Keine Finanzverbindlichkeiten in den Zahlen {base_year}: die Nettoverschuldung ist unbekannt. Mit einer "
                        "eingegebenen Nettoverschuldung (`net_debt`) ergibt sich ein Eigenkapitalwert."))
    else:
        de_book = (debt / equity_book) if equity_book and equity_book > 0 else 0.5
        mcap = _market_cap(series, base_year, market, o)
        if mcap and mcap > 0 and "debt_to_equity" not in o:
            de = debt / mcap
            S["debt_to_equity"] = {"kind": "market", "value": de,
                                   "basis": tl("market values: total debt (book) / market capitalisation (latest close × shares)",
                                               "Marktwerte: Finanzverbindlichkeiten (Buchwert) / Marktkapitalisierung (letzter "
                                               "Schlusskurs × Aktienzahl)"),
                                   "detail": tl(f"debt {debt:,.0f}, market cap {mcap:,.0f}; book D/E would be {de_book:.2f}",
                                                f"Finanzverbindlichkeiten {_n(debt)}, Marktkapitalisierung {_n(mcap)}; der "
                                                f"Verschuldungsgrad zu Buchwerten wäre {f'{de_book:.2f}'.replace('.', ',')}"),
                                   "price": market}
        else:
            de = o.get("debt_to_equity", de_book)
            S["debt_to_equity"] = _assume(de, tl("user input", "Eingabe") if "debt_to_equity" in o else
                                          tl("book values: total debt / total equity (no usable market price)",
                                             "Buchwerte: Finanzverbindlichkeiten / Eigenkapital (kein verwendbarer Marktpreis)"),
                                          tl(f"debt {debt:,.0f}, equity {equity_book:,.0f}",
                                             f"Finanzverbindlichkeiten {_n(debt)}, Eigenkapital {_n(equity_book)}") if equity_book else None)
    if not (market and market.get("price")):
        notes.append(tl("No market price used: market capitalisation and market D/E are unavailable; weights use book values or your "
                        "target D/E. Enter a price, or enable the opt-in price provider.",
                        "Kein Marktpreis verwendet: Marktkapitalisierung und Verschuldungsgrad zu Marktwerten fehlen; die "
                        "Gewichte beruhen auf Buchwerten oder dem eingegebenen Ziel-Verschuldungsgrad. Einen Kurs eingeben "
                        "oder den optionalen Kursanbieter einschalten."))

    interest = cf.val(series, "interest_paid", base_year) or cf.val(series, "interest_expense", base_year)
    implied_kd = (abs(interest) / debt) if interest and debt and debt > 0 else None
    cost_of_debt = o.get("cost_of_debt")
    spread = o.get("credit_spread", 0.015)
    S["cost_of_debt"] = _assume(cost_of_debt if cost_of_debt is not None else risk_free + spread,
                                tl("user input", "Eingabe") if cost_of_debt is not None
                                else tl(f"risk-free + {spread:.2%} credit spread", f"risikoloser Zins + {_p(spread)} Kreditaufschlag"),
                                tl(f"implied from interest paid / debt: {implied_kd:.2%}",
                                   f"implizit aus gezahlten Zinsen / Finanzverbindlichkeiten: {_p(implied_kd)}") if implied_kd else None)

    tg = o.get("terminal_growth", min(0.02, risk_free))
    S["terminal_growth"] = _assume(tg, tl("long-run nominal growth, capped at 2% and at the risk-free rate",
                                          "langfristiges nominales Wachstum, höchstens 2 % und höchstens der risikolose Zins"))

    cash = cf.val(series, "cash", base_year) or 0.0
    net_debt = o.get("net_debt", (debt - cash) if debt is not None else None)
    S["net_debt"] = {"kind": "derived", "value": net_debt, "basis": tl("total debt − cash", "Finanzverbindlichkeiten − Zahlungsmittel"), "inputs": [cf.src(series, "cash", base_year),
                                                                                                   cf.src(series, "total_debt", base_year)]}
    minorities = cf.val(series, "nci", base_year) or 0.0
    pensions = cf.val(series, "pension_liabilities", base_year) or 0.0
    S["minorities"], S["pensions"] = cf.src(series, "nci", base_year), cf.src(series, "pension_liabilities", base_year)
    shares, sh_code = cf.first(series, ["shares_weighted_diluted", "shares_outstanding", "shares_weighted_basic"], base_year)
    shares = o.get("shares", shares)
    S["shares"] = cf.src(series, sh_code, base_year) if sh_code else None
    if not shares:
        notes.append(tl("No share count reported: results are shown as equity value, not per share.",
                        "Keine Aktienzahl berichtet: die Ergebnisse werden als Eigenkapitalwert gezeigt, nicht je Aktie."))

    nwc_base = cf.operating_nwc(series, base_year)
    ebitda = cf.val(series, "ebitda", base_year)
    if ebitda is None:
        ebit, _ = cf.first(series, ["ebit", "operating_income"], base_year)
        da, _ = cf.d_and_a(series, base_year)
        ebitda = ebit + da if ebit is not None and da is not None else None

    wacc_override = o.get("wacc")
    inp = DcfInputs(
        base_year=base_year, revenue=rev, growth_start=growth_start, terminal_growth=tg, margin_start=margin_start,
        margin_target=margin_target, tax_rate=tax, capex_pct=capex_pct, da_pct=da_pct, nwc_pct=nwc_pct, nwc_base=nwc_base,
        years=int(o.get("years", 5)), mid_year=bool(o.get("mid_year", False)), wacc=wacc_override,
        wacc_inputs=WaccInputs(risk_free=risk_free, erp=erp, unlevered_beta=beta_u, debt_to_equity=de, tax_rate=tax,
                               credit_spread=spread, cost_of_debt=cost_of_debt),
        ronic=o.get("ronic"), terminal_method=o.get("terminal_method", "gordon"), exit_multiple=o.get("exit_multiple"),
        net_debt=net_debt, minorities=minorities, pensions=pensions, include_pensions=bool(o.get("include_pensions", True)),
        shares=shares, ebitda_base=ebitda, net_income_base=cf.val(series, "net_income_parent", base_year) or cf.val(series, "net_income", base_year),
        equity_book=cf.val(series, "equity_parent", base_year) or equity_book, sources=S)
    if not (0.0 <= margin_start <= 0.8):
        notes.append(tl("Historical EBIT margin is outside 0–80%: check the inputs before trusting the result.",
                        "Die historische EBIT-Marge liegt außerhalb von 0–80 %: die Eingaben prüfen, bevor dem Ergebnis "
                        "vertraut wird."))
    return inp, S, notes


def _market_cap(series: cf.Series, base_year: int, market: dict | None, o: dict) -> float | None:
    """Latest price × shares (outstanding, else diluted weighted) of the base year."""
    if not market or not market.get("price"):
        return None
    shares = o.get("shares") or cf.first(series, ["shares_outstanding", "shares_weighted_diluted", "shares_weighted_basic"], base_year)[0]
    mcap = market["price"] * shares if shares else None
    if mcap and market.get("source") != "user":
        why = implausible_market_cap(mcap, cf.val(series, "net_income_parent", base_year) or cf.val(series, "net_income", base_year),
                                     cf.val(series, "revenue", base_year),
                                     cf.val(series, "equity_parent", base_year) or cf.val(series, "total_equity", base_year),
                                     market["price"], cf.val(series, "eps_diluted", base_year))
        if why:
            market["implausible"] = why
            return None
    return mcap


def market_block(market: dict | None, val: dict, inp: DcfInputs, series: cf.Series) -> dict | None:
    """Compare the model with the market: upside, market multiples and FCF yield (all in the reporting currency)."""
    if not market or not market.get("price"):
        return market and {"price": None, **{k: v for k, v in market.items() if k not in ("price", "current")}}
    price = market["price"]
    shares = inp.shares or cf.first(series, ["shares_outstanding", "shares_weighted_diluted"], inp.base_year)[0]
    mcap = price * shares if shares else None
    why = market.get("implausible") or (implausible_market_cap(mcap, inp.net_income_base, inp.revenue, inp.equity_book,
                                                               price, cf.val(series, "eps_diluted", inp.base_year))
                                        if market.get("source") != "user" else None)
    if why:
        return {**{k: v for k, v in market.items() if k != "current"}, "price": None, "price_quoted": price, "note": why}
    ev_m = mcap + inp.net_debt + inp.minorities if mcap is not None and inp.net_debt is not None else None
    per_share = val["base"]["per_share"]
    from app import current
    c = market.pop("current", None)
    now = current.ratios(c, price) if c is not None else {}
    fcf = cf.val(series, "free_cash_flow", inp.base_year)
    if fcf is None:
        ocf, cx = cf.val(series, "operating_cash_flow", inp.base_year), cf.capex_total(series, inp.base_year)[0]
        fcf = ocf - cx if ocf is not None and cx is not None else None

    def r(a, b):
        return a / b if a is not None and b not in (None, 0) else None
    given = {k: x["value"] for k, x in now.items() if k in ("market_cap", "pe", "pb", "ev_ebitda", "fcf_yield")}
    if given:
        given["basis"], given["basis_end"] = c.basis, c.period_end.isoformat() if c.period_end else None
    return {**market, "shares": c.shares if c is not None else shares, "enterprise_value_market": ev_m,
            "value_per_share": per_share,
            "upside": (per_share / price - 1) if per_share is not None and price else None,
            "market_cap": mcap, "pe": r(mcap, inp.net_income_base) if inp.net_income_base and inp.net_income_base > 0 else None,
            "pb": r(mcap, inp.equity_book) if inp.equity_book and inp.equity_book > 0 else None,
            "ev_ebitda": r(ev_m, inp.ebitda_base) if inp.ebitda_base and inp.ebitda_base > 0 else None,
            "ev_revenue": r(ev_m, inp.revenue),
            "fcf_yield": r(fcf, mcap) if mcap else None, **given,
            "formulas": {"market_cap": tl("latest close × shares", "letzter Schlusskurs × Aktienzahl"),
                         "upside": tl("DCF value per share / price − 1", "DCF-Wert je Aktie / Kurs − 1"),
                         "enterprise_value_market": tl("market cap + net debt + minorities",
                                                       "Marktkapitalisierung + Nettoverschuldung + Minderheitsanteile"),
                         "fcf_yield": tl("free cash flow / market cap", "Freier Cashflow / Marktkapitalisierung")}}


def history_fcff(series: cf.Series, tax: float, years: int = 8) -> list[dict]:
    """Historical FCFF = EBIT × (1 − t) − (capex − D&A + ΔNWC), for the chart's history segment."""
    out = []
    ys = [y for y in cf.years_available(series) if cf.val(series, "revenue", y) is not None][-years:]
    for y in ys:
        ebit, _ = cf.first(series, ["ebit", "operating_income"], y)
        cx, _ = cf.capex_total(series, y)
        da, _ = cf.d_and_a(series, y)
        n1, n0 = cf.operating_nwc(series, y), cf.operating_nwc(series, y - 1)
        if ebit is None or cx is None or da is None:
            continue
        dn = (n1 - n0) if n1 is not None and n0 is not None else 0.0
        out.append({"year": y, "fcff": ebit * (1 - tax) - (cx - da + dn), "revenue": cf.val(series, "revenue", y),
                    "fcf_reported": cf.val(series, "free_cash_flow", y)})
    return out


def is_financial(series: cf.Series) -> bool:
    return any(code in series for code in ("x_insurance_service_result", "x_revenue_from_interest", "x_interest_revenue_expense"))


def load(cid: str) -> tuple[dict, cf.Series, str | None]:
    with connect() as conn:
        company = load_company(conn, cid)
        series, cur = load_series(conn, cid)
    return company, series, cur
