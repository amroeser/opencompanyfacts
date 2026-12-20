"""Workbench assembly: default drivers from the company's history, all valuation methods, football field.

Every default is returned with its basis so the student can see and override it (DVFA: inputs must be published).
"""
from __future__ import annotations

from datetime import date, timedelta
from statistics import median

from app.analysis import cashflow as cf
from app.analysis import reference as ref
from app.i18n import tl
from app.valuation import basiszins, beta as betam, bridge, eva, idw, loaders, model, multiples, standards


def _pct(x: float, nd: int = 1) -> str:
    """0.123 -> '12,3 %' for German texts."""
    return f"{x * 100:.{nd}f}".replace(".", ",") + " %"


def _num(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _clip(x, lo, hi):
    return max(lo, min(hi, x))


def _avg(xs):
    v = [x for x in xs if x is not None]
    return sum(v) / len(v) if v else None


def default_drivers(series: cf.Series, base: int, years: int, terminal_growth: float) -> tuple[model.Drivers, dict]:
    hist = [y for y in cf.years_available(series) if cf.val(series, "revenue", y) is not None and y <= base]
    last3 = hist[-3:]
    rev = lambda y: cf.val(series, "revenue", y)  # noqa: E731
    basis: dict[str, str] = {}
    g_hist = cf.cagr(rev(hist[-4] if len(hist) >= 4 else hist[0]), rev(base), base - (hist[-4] if len(hist) >= 4 else hist[0])) if len(hist) >= 2 else None
    g0 = _clip(g_hist, -0.10, 0.15) if g_hist is not None else 0.03
    growth = [g0 + (terminal_growth - g0) * i / max(1, years - 1) for i in range(years)]
    basis["growth"] = (tl(f"revenue CAGR to {base} ({g_hist:.1%}, clipped to -10%..15%), fading linearly to terminal growth",
                          f"Umsatz-CAGR bis {base} ({_pct(g_hist)}, begrenzt auf -10 %..15 %), linear abschmelzend auf das Wachstum im Endwert")
                       if g_hist is not None else tl("default 3%, fading to terminal growth", "Vorgabe 3 %, abschmelzend auf das Wachstum im Endwert"))

    def ratio(fn):
        return _avg([cf.div(fn(y), rev(y)) for y in last3])

    def ebitda_of(y):
        e = cf.val(series, "ebitda", y)
        if e is not None:
            return e
        ebit, _ = cf.first(series, ["ebit", "operating_income"], y)
        da, _ = cf.d_and_a(series, y)
        return ebit + da if ebit is not None and da is not None else None

    margin = ratio(ebitda_of)
    da_pct = ratio(lambda y: cf.d_and_a(series, y)[0])
    capex_pct = ratio(lambda y: cf.capex_total(series, y)[0])
    cogs_pct = ratio(lambda y: abs(cf.val(series, "cost_of_sales", y)) if cf.val(series, "cost_of_sales", y) is not None else None)
    r = rev(base) or 1.0
    rec, inv, pay = (cf.val(series, c, base) for c in ("trade_receivables", "inventories", "trade_payables"))
    cogs_base = r * cogs_pct if cogs_pct else r
    tax = _avg([cf.effective_tax_rate(series, y) for y in last3])
    div_paid = _avg([cf.div(abs(cf.val(series, "dividends_paid", y)) if cf.val(series, "dividends_paid", y) is not None else None,
                            cf.val(series, "net_income_parent", y) or cf.val(series, "net_income", y)) for y in last3])
    debt = cf.val(series, "total_debt", base)
    interest = cf.val(series, "interest_expense", base) or cf.val(series, "interest_paid", base)
    cash = cf.val(series, "cash", base)
    nci_share = cf.div(cf.val(series, "net_income_nci", base), cf.val(series, "net_income", base))
    d = model.Drivers(
        years=years, growth=growth,
        ebitda_margin=margin if margin is not None else 0.15, da_pct=da_pct if da_pct is not None else 0.04,
        capex_pct=capex_pct if capex_pct is not None else (da_pct or 0.04) * 1.1,
        dso=(rec / r * 365) if rec is not None else 45.0, dio=(inv / cogs_base * 365) if inv is not None else 0.0,
        dpo=(pay / cogs_base * 365) if pay is not None else 30.0, cogs_pct=cogs_pct,
        tax_rate=_clip(tax, 0.10, 0.35) if tax is not None else 0.28,
        payout=_clip(div_paid, 0.0, 1.0) if div_paid is not None else 0.4,
        interest_debt=_clip(abs(interest) / debt, 0.01, 0.12) if interest and debt else 0.04, interest_cash=0.01,
        min_cash_pct=_clip(cash / r, 0.01, 0.10) if cash is not None else 0.03,
        minority_share=_clip(nci_share, 0.0, 0.5) if nci_share is not None else 0.0)
    cogs_word = tl("cost of sales", "Umsatzkosten") if cogs_pct else tl("revenue", "Umsatz")
    basis.update({
        "ebitda_margin": tl(f"average EBITDA / revenue {last3[0]}-{last3[-1]}", f"durchschnittliches EBITDA / Umsatz {last3[0]}-{last3[-1]}")
                         if margin is not None else tl("default 15%", "Vorgabe 15 %"),
        "da_pct": tl("average D&A / revenue (3 years)", "durchschnittliche Abschreibungen / Umsatz (3 Jahre)"),
        "capex_pct": tl("average capex / revenue (3 years)", "durchschnittliche Investitionen / Umsatz (3 Jahre)"),
        "dso": tl(f"trade receivables / revenue x 365 ({base})", f"Forderungen aus Lieferungen und Leistungen / Umsatz x 365 ({base})"),
        "dio": tl(f"inventories / {cogs_word} x 365 ({base})", f"Vorräte / {cogs_word} x 365 ({base})"),
        "dpo": tl(f"trade payables / {cogs_word} x 365 ({base})", f"Verbindlichkeiten aus Lieferungen und Leistungen / {cogs_word} x 365 ({base})"),
        "tax_rate": tl("average effective tax rate (clipped 10-35%)", "durchschnittliche effektive Steuerquote (begrenzt auf 10-35 %)")
                    if tax is not None else tl("default 28%", "Vorgabe 28 %"),
        "payout": tl("average dividends paid / net income (3 years)", "durchschnittlich gezahlte Dividenden / Jahresüberschuss (3 Jahre)")
                  if div_paid is not None else tl("default 40%", "Vorgabe 40 %"),
        "interest_debt": tl(f"interest expense / total debt ({base})", f"Zinsaufwand / Finanzverbindlichkeiten ({base})")
                         if interest and debt else tl("default 4%", "Vorgabe 4 %"),
        "min_cash_pct": tl(f"cash / revenue ({base}), clipped 1-10%", f"Zahlungsmittel / Umsatz ({base}), begrenzt auf 1-10 %"),
        "minority_share": tl("minorities' share of net income", "Anteil der Minderheiten am Jahresüberschuss"),
    })
    return d, basis


def opening_balance(series: cf.Series, base: int) -> tuple[model.Opening | None, dict]:
    v = lambda c: cf.val(series, c, base)  # noqa: E731
    ta, te = v("total_assets"), v("total_equity")
    if ta is None or te is None:
        return None, {"error": tl(f"total assets or equity missing for {base}: the three-statement model needs both",
                                  f"Bilanzsumme oder Eigenkapital fehlt für {base}: das Drei-Abschluss-Modell braucht beides")}
    fixed = sum(x for x in (v("ppe"), v("intangible_assets"), v("goodwill"), v("right_of_use_assets")) if x is not None)
    cash, rec, inv, pay = v("cash") or 0.0, v("trade_receivables") or 0.0, v("inventories") or 0.0, v("trade_payables") or 0.0
    nd_vals, _ = loaders.net_debt_values(series, base)
    debt = (nd_vals["financial_debt"] or 0.0) + (nd_vals["lease_liabilities"] or 0.0)
    pens = v("pension_liabilities") or 0.0
    other_a = ta - cash - rec - inv - fixed
    other_l = ta - pay - debt - pens - te
    cos = v("cost_of_sales")
    o = model.Opening(year=base, revenue=v("revenue"), cash=cash, receivables=rec, inventories=inv, fixed_assets=fixed,
                      other_assets=other_a, payables=pay, debt=debt, pensions=pens, other_liabilities=other_l, equity=te,
                      cost_of_sales=abs(cos) if cos is not None else None)
    return o, {"plugs": {"other_assets": other_a, "other_liabilities": other_l},
               "note": tl("Other assets and other liabilities are balancing items (total minus the modelled lines); held constant.",
                          "Sonstige Vermögenswerte und sonstige Schulden sind Ausgleichsposten (Summe abzüglich der modellierten "
                          "Zeilen); konstant gehalten.")}


def cost_of_capital(conn, cid: str, company: dict, series: cf.Series, base: int, currency: str | None, price: dict | None,
                    peers: list[dict], o: dict) -> dict:
    """Entity WACC with every component published (DVFA Leitfaden 6.2)."""
    rf = ref.risk_free(currency or "EUR")
    country = ref.country_data(company.get("country_name"), company.get("country_code"))
    tax = o.get("tax_rate", 0.28)
    risk_free = o.get("risk_free", rf["value"])
    erp = o.get("mrp", country["erp"])
    # beta candidates
    betas = beta_analysis(conn, cid, company, peers, tax)
    debt_book = (loaders.net_debt_values(series, base)[0]["financial_debt"] or 0.0) + (loaders.net_debt_values(series, base)[0]["lease_liabilities"] or 0.0)
    eq_book = cf.val(series, "total_equity", base)
    shares, _ = cf.first(series, ["shares_outstanding", "shares_weighted_diluted", "shares_weighted_basic"], base)
    mcap = price["close"] * shares if price and shares else None
    if o.get("target_de") is not None:
        de, weights_basis = o["target_de"], tl("target capital structure (user input)", "Zielkapitalstruktur (eigene Eingabe)")
    elif mcap:
        de, weights_basis = debt_book / mcap, tl("actual: market value of equity, book value of debt",
                                                 "Ist: Marktwert des Eigenkapitals, Buchwert des Fremdkapitals")
    else:
        de, weights_basis = (debt_book / eq_book if eq_book else 0.5), tl("actual: book values (no market price)", "Ist: Buchwerte (kein Börsenkurs)")
    src = o.get("beta_source") or ("peers" if betas.get("peer_median_unlevered") else "own" if betas.get("own") else "damodaran")
    ib = ref.industry_beta(company.get("industry_label"))
    if o.get("beta") is not None:
        beta_l, beta_note = o["beta"], tl("user input (levered)", "eigene Eingabe (verschuldet)")
    elif src == "own" and betas.get("own"):
        beta_l, beta_note = betas["own"]["blume"], tl(f"own regression ({betas['own']['basis']}), Blume-adjusted, equity beta",
                                                      f"eigene Regression ({betas['own']['basis']}), nach Blume angepasst, Eigenkapital-Beta")
    elif src == "peers" and betas.get("peer_median_unlevered"):
        beta_l = betam.relever(betas["peer_median_unlevered"], de, tax)
        pm = betas["peer_median_unlevered"]
        beta_note = tl(f"median unlevered peer beta {pm:.2f} relevered (Hamada) at D/E {de:.2f}",
                       f"Median der unverschuldeten Betas der Vergleichsunternehmen {_num(pm)}, wieder verschuldet (Hamada) bei FK/EK {_num(de)}")
    else:
        beta_l = betam.relever(ib["unlevered_beta"], de, tax)
        beta_note = tl(f"Damodaran industry asset beta {ib['unlevered_beta']:.2f} ({ib['industry']}) relevered (Hamada) at D/E {de:.2f}",
                       f"Damodaran-Branchen-Asset-Beta {_num(ib['unlevered_beta'])} ({ib['industry']}), wieder verschuldet (Hamada) bei FK/EK {_num(de)}")
    ke = risk_free + beta_l * erp
    interest = cf.val(series, "interest_expense", base) or cf.val(series, "interest_paid", base)
    implied_kd = abs(interest) / debt_book if interest and debt_book else None
    spread = o.get("credit_spread")
    if o.get("cost_of_debt") is not None:
        kd, kd_note = o["cost_of_debt"], tl("user input", "eigene Eingabe")
    elif implied_kd is not None and risk_free <= implied_kd <= risk_free + 0.08 and spread is None:
        kd, kd_note = implied_kd, tl(f"implied: interest expense / debt {base} ({implied_kd:.2%}) = risk-free + {implied_kd - risk_free:.2%} spread",
                                     f"implizit: Zinsaufwand / Finanzverbindlichkeiten {base} ({_pct(implied_kd, 2)}) = risikoloser Zins + "
                                     f"{_pct(implied_kd - risk_free, 2)} Spread")
    else:
        spread = spread if spread is not None else 0.015
        kd, kd_note = risk_free + spread, tl(f"risk-free + {spread:.2%} credit spread", f"risikoloser Zins + {_pct(spread, 2)} Credit Spread") + (
            tl(f" (implied rate {implied_kd:.2%} outside the plausible band)", f" (impliziter Zins {_pct(implied_kd, 2)} außerhalb der plausiblen Bandbreite)")
            if implied_kd else tl(" (no interest data)", " (keine Zinsdaten)"))
    we, wd = 1 / (1 + de), de / (1 + de)
    wacc = we * ke + wd * kd * (1 - tax)
    return {
        "approach": tl("Entity WACC (DVFA 6.1.3); flow-to-equity discounts with the cost of equity",
                       "Entity-WACC (DVFA 6.1.3); der Flow-to-Equity-Ansatz diskontiert mit den Eigenkapitalkosten"),
        "risk_free": {"value": risk_free, "basis": rf["label"], "as_of": rf.get("as_of"),
                      "type": tl("spot rate at the reference date", "Kassazins zum Stichtag"), "url": rf.get("url")},
        "mrp": {"value": erp, "basis": f"{country['label']}: {country.get('country') or tl('mature market', 'reifer Markt')}", "as_of": country.get("as_of"),
                "type": tl("current implied estimate (Damodaran), not a historical average",
                           "aktuelle implizite Schätzung (Damodaran), kein historischer Durchschnitt"), "url": country.get("url")},
        "beta": {"value": beta_l, "kind": tl("equity (levered) beta", "Eigenkapital-Beta (verschuldet)"), "basis": beta_note, "source_choice": src},
        "cost_of_equity": ke, "cost_of_debt": {"pre_tax": kd, "after_tax": kd * (1 - tax), "basis": kd_note,
                                               "non_interest_bearing": tl("pensions are treated as debt-like in net debt; "
                                                                          "other provisions and advance payments as operating liabilities",
                                                                          "Pensionen gelten in der Nettofinanzverschuldung als schuldenähnlich; "
                                                                          "sonstige Rückstellungen und Anzahlungen als operative Verbindlichkeiten")},
        "tax_rate": tax, "debt_to_equity": de, "weights": {"equity": we, "debt": wd, "basis": weights_basis},
        "wacc": wacc, "betas": betas,
    }


def beta_analysis(conn, cid: str, company: dict, peers: list[dict], tax: float) -> dict:
    region = "us" if company.get("country_code") == "US" else "europe"
    since = date.today() - timedelta(days=5 * 366 + 40)
    out: dict = {"damodaran": None, "own": None, "own_weekly": None, "peer_median_unlevered": None, "peers": []}
    ib = ref.industry_beta(company.get("industry_label"))
    out["damodaran"] = {"unlevered": ib["unlevered_beta"], "industry": ib["industry"], "source": ib["label"]}
    idx = (loaders.index_memberships(conn, cid) or [None])[0]
    mkt, basis = loaders.market_series(conn, idx, since, region)
    own = loaders.daily_prices(conn, cid, since)
    if len(own) > 300:
        out["own"] = _regress(own, mkt, basis, "monthly", 60)
        if isinstance(mkt, list):
            out["own_weekly"] = _regress(own, mkt, basis, "weekly", 104)
    unlevered = []
    for p in peers[:15]:
        if not p.get("price"):
            continue
        pr = loaders.daily_prices(conn, p["company_id"], since)
        if len(pr) < 300:
            continue
        r = _regress(pr, mkt, basis, "monthly", 60)
        if not r:
            continue
        de = (p["net_debt"] or 0.0) / p["market_cap"] if p.get("market_cap") else 0.0
        bu = betam.unlever(r["blume"], max(de, 0.0), tax)
        unlevered.append(bu)
        out["peers"].append({"name": p["name"], "raw": r["beta"], "blume": r["blume"], "de": de, "unlevered": bu, "n": r["n"]})
    if unlevered:
        out["peer_median_unlevered"] = median(unlevered)
    out["market"] = basis
    return out


def _regress(prices, mkt, basis, freq, periods):
    s = betam.returns_from_prices(prices, freq)
    m = betam.returns_from_prices(mkt, freq) if isinstance(mkt, list) else mkt
    a, b, keys = betam.align(s, m, periods)
    if len(a) < 24:
        return None
    try:
        r = betam.ols_beta(a, b)
    except ValueError:
        return None
    freq_de = {"monthly": "Monatsrenditen", "weekly": "Wochenrenditen"}.get(freq, freq)
    return {**r, "blume": betam.blume(r["beta"]), "basis": tl(f"{len(keys)} {freq} returns vs {basis}", f"{len(keys)} {freq_de} gegen {basis}"),
            "from": keys[0], "to": keys[-1]}


def run(conn, cid: str, o: dict) -> dict:
    t = loaders.load_target(conn, cid)
    company, series, currency = t["company"], t["series"], t["currency"]
    years_av = [y for y in cf.years_available(series) if cf.val(series, "revenue", y) is not None]
    if not years_av:
        raise LookupError(tl("No revenue history: the workbench needs at least one fiscal year with revenue.",
                             "Keine Umsatzhistorie: die Bewertung braucht mindestens ein Geschäftsjahr mit Umsatz."))
    base = int(o.get("base_year") or years_av[-1])
    vdate = date.fromisoformat(o["valuation_date"]) if o.get("valuation_date") else date.today()
    notes: list[str] = []
    price = loaders.price_info(conn, cid, currency)
    if price and not price.get("usable"):
        notes.append(price.get("note") or tl("The stored share price cannot be used for this company.",
                                             "Der gespeicherte Aktienkurs ist für dieses Unternehmen nicht verwendbar."))
        price = None
    tm = loaders.target_metrics(series, base)
    if base == years_av[-1]:      # multiples of the target use the same period as those of the peers (app.current)
        from app import current
        now = current.load(conn, cid)
        if now.currency == currency and now.basis == "ttm":
            tm = {**tm, **{k: x for k, x in {"revenue": now.values.get("revenue"), "ebitda": now.values.get("ebitda"), "ebit": now.values.get("ebit"), "net_income": now.values.get("net_income_parent"),
                                             "book_equity": now.values.get("equity_parent"), "operating_cash_flow": now.values.get("operating_cash_flow"), "shares": now.shares}.items() if x is not None}, "basis": "ttm", "period_end": now.period_end.isoformat()}
    shares = o.get("shares") or tm["shares"]
    if price and shares:
        from app.analysis.prices import implausible_market_cap

        why = implausible_market_cap(price["close"] * shares, tm["net_income"], tm["revenue"], tm["book_equity"])
        if why:
            notes.append(why)
            price = None

    # net debt bridge
    nd_vals, nd_src = loaders.net_debt_values(series, base)
    nd = bridge.net_debt_bridge(nd_vals, include=o.get("net_debt_include") or {}, as_of=tl(f"FY{base} balance sheet date", f"Bilanzstichtag GJ {base}"),
                                sources=nd_src)
    if o.get("non_operating_assets"):
        nd["equity_adjustment"] -= o["non_operating_assets"]

    # forecast model
    tg = o.get("terminal_growth", 0.015)
    drivers, dbasis = default_drivers(series, base, int(o.get("years") or 5), tg)
    for k, val in (o.get("drivers") or {}).items():
        if hasattr(drivers, k) and val is not None:
            setattr(drivers, k, val)
            dbasis[k] = tl("user input", "eigene Eingabe")
    opening, ob = opening_balance(series, base)
    fm = model.build(opening, drivers) if opening else None
    if fm:
        fm["driver_basis"] = dbasis
        fm["opening_info"] = ob
        fm["history"] = _history(series, base)
    else:
        notes.append(ob["error"])

    # peers and multiples
    peers, peer_basis = loaders.peer_candidates(conn, cid, company, limit=int(o.get("peer_limit") or 10),
                                                add=o.get("add_peers") or [], remove=o.get("remove_peers") or [])
    tgt_for_cmp = {**tm, "oics_code": company.get("oics_code"), "country_code": company.get("country_code")}
    for p in peers:
        p["comparability"] = multiples.comparability_note(tgt_for_cmp, p)
    coc = cost_of_capital(conn, cid, company, series, base, currency, price, peers,
                          {**o, "tax_rate": drivers.tax_rate})
    mult = multiples_block(tm, peers, nd, shares, fm, vdate, base, loaders.fy_end_month(company), o, peer_basis)

    # DCF entity + FTE on the model; none of it, nor EVA, for a bank or an insurer (app.analysis.suitability)
    dcf_res = None
    from app.analysis import suitability
    unsuitable = suitability.not_applicable(company, series)
    if unsuitable:
        notes.insert(0, unsuitable)
    if fm and not unsuitable:
        try:
            dcf_res = model.dcf_from_model(fm, coc["wacc"], coc["cost_of_equity"], tg, nd["net_debt"],
                                           nd["equity_adjustment"], wacc_path=o.get("wacc_path"))
            if dcf_res["entity"]["equity_value"] is not None:
                dcf_res["entity"]["per_share"] = dcf_res["entity"]["equity_value"] / shares if shares else None
            dcf_res["fte"]["per_share"] = dcf_res["fte"]["equity_value"] / shares if shares else None
            dcf_res["terminal_growth"] = {"value": tg, "rationale": o.get("terminal_growth_rationale") or
                                          tl("default 1.5%: below long-run inflation expectations (KPMG 2024 survey average 1.3%); justify any change",
                                             "Vorgabe 1,5 %: unter den langfristigen Inflationserwartungen (Durchschnitt der KPMG-Studie 2024: "
                                             "1,3 %); jede Änderung begründen")}
        except ValueError as e:
            notes.append(str(e))

    # IDW S 1
    idw_res = None if unsuitable else idw_block(fm, coc, o, shares, price, nd, tg, vdate, currency)
    # EVA
    eva_res = None
    if fm and not unsuitable and nd["net_debt"] is not None:
        ic0 = opening.equity + nd["net_debt"] if opening else None
        rows = [{"year": y["year"], "nopat": y["nopat"], "reinvestment": y["capex"] - y["income_statement"]["d_and_a"] + y["delta_nwc"]}
                for y in fm["years"]]
        try:
            eva_res = eva.valuation(rows, coc["wacc"], ic0, tg, conversions=[
                {"item": tl("invested capital", "investiertes Kapital"),
                 "treatment": tl("book equity + net debt at the base year (financing view)",
                                 "Buchwert des Eigenkapitals + Nettofinanzverschuldung im Basisjahr (Finanzierungssicht)")},
                {"item": tl("R&D", "F&E"),
                 "treatment": tl("expensed as reported (no capitalisation); capitalisation changes ROIC, not value",
                                 "wie berichtet als Aufwand (keine Aktivierung); eine Aktivierung ändert den ROIC, nicht den Wert")},
                {"item": tl("leases", "Leasing"),
                 "treatment": tl("IFRS 16 lease liabilities already in net debt and invested capital",
                                 "Leasingverbindlichkeiten nach IFRS 16 bereits in Nettofinanzverschuldung und investiertem Kapital")}])
            eva_res["equity_value"] = bridge.equity_from_ev(eva_res["enterprise_value"], nd)
            eva_res["per_share"] = eva_res["equity_value"] / shares if shares and eva_res["equity_value"] is not None else None
        except ValueError as e:
            notes.append(f"EVA: {e}")

    sotp = None
    if o.get("segments"):
        sotp = bridge.sum_of_parts(o["segments"], nd["net_debt"], nd["equity_adjustment"], o.get("holding_discount", 0.0), shares)

    ff = football(dcf_res, idw_res, eva_res, mult, sotp, price, shares, o)
    bench = standards.benchmark_warnings({"wacc": coc["wacc"], "risk_free": coc["risk_free"]["value"], "mrp": coc["mrp"]["value"],
                                          "beta_levered": coc["beta"]["value"], "cost_of_debt": coc["cost_of_debt"]["pre_tax"],
                                          "terminal_growth": tg}, company.get("oics_code"))
    return {"company": {k: company[k] for k in ("id", "slug", "name", "country_code", "oics_code", "industry_label")},
            "currency": currency, "base_year": base, "valuation_date": vdate.isoformat(), "shares": shares, "price": price,
            "target": tm, "net_debt": nd, "model": fm, "cost_of_capital": coc, "dcf": dcf_res, "idw": idw_res, "eva": eva_res,
            "multiples": mult, "sotp": sotp, "football_field": ff, "benchmarks": {"rows": bench, "kpmg": standards.kpmg_2024(),
            "faub_mrp": standards.IDW_FAUB_MRP, "kpmg_sector": standards.kpmg_sector(company.get("oics_code"))},
            "notes": notes, "standards": [standards.DVFA_LEITFADEN, standards.DVFA_GRUNDSAETZE, standards.IDW_S1, standards.kpmg_2024()["source"]]}


def _history(series: cf.Series, base: int) -> list[dict]:
    out = []
    for y in [y for y in cf.years_available(series) if y <= base][-4:]:
        ebit, _ = cf.first(series, ["ebit", "operating_income"], y)
        out.append({"year": y, "revenue": cf.val(series, "revenue", y), "ebit": ebit,
                    "net_income": cf.val(series, "net_income", y), "total_assets": cf.val(series, "total_assets", y),
                    "total_equity": cf.val(series, "total_equity", y), "cash": cf.val(series, "cash", y),
                    "operating_cash_flow": cf.val(series, "operating_cash_flow", y),
                    "sources": {k: cf.src(series, k, y) for k in ("revenue", "net_income", "total_assets")}})
    return out


def multiples_block(tm, peers, nd, shares, fm, vdate, base, fy_month, o, peer_basis) -> dict:
    method = o.get("multiple_method") or "median"
    fyears = multiples.forecast_years(vdate, base, fy_month)
    forecast_metric: dict[int, dict] = {}
    if fm:
        for y in fm["years"]:
            i = y["income_statement"]
            forecast_metric[y["year"]] = {"revenue": i["revenue"], "ebitda": i["ebitda"], "ebit": i["ebit"],
                                          "net_income": i["net_income_parent"], "book_equity": y["balance_sheet"]["equity"],
                                          "operating_cash_flow": y["cash_flow"]["operating"]}
    priced = [p for p in peers if p.get("market_cap")]
    rows = []
    for p in peers:
        pv = multiples.peer_values(p)
        rows.append({"name": p["name"], "company_id": p["company_id"], "slug": p["slug"], "country_code": p["country_code"],
                     "fiscal_year": p["fiscal_year"], "currency": p["currency"], "market_cap": p.get("market_cap"),
                     "enterprise_value": pv.get("_ev"), "price_date": (p.get("price") or {}).get("date"),
                     "price": (p.get("price") or {}).get("close"), "multiples": {k: pv.get(k) for k in multiples.LABELS},
                     "comparability": p.get("comparability"), "note": p.get("market_note"),
                     "inputs": {k: p.get(k) for k in ("revenue", "ebitda", "ebit", "net_income", "book_equity",
                                                      "operating_cash_flow", "net_debt", "minorities", "shares")}})
    agg, implied = {}, {}
    for k in multiples.LABELS:
        vals = {r["name"]: r["multiples"][k] for r in rows}
        a = multiples.aggregate(vals, method, multiple=k)
        agg[k] = a
        tgt = {**tm, "net_debt": nd["net_debt"], "minorities": nd["equity_adjustment"]}
        imp = {"ltm": multiples.implied(k, a["value"], tgt, shares)}
        for fy in fyears:
            # peers' forward metric: mechanical extrapolation of each peer's metric with its own revenue growth
            fwd_vals = {}
            for p, r in zip(peers, rows):
                m = r["multiples"][k]
                g = p.get("growth") if p.get("growth") is not None else 0.0
                steps = max(1, fy - (p.get("fiscal_year") or base))
                fwd_vals[p["name"]] = m / (1 + _clip(g, -0.2, 0.3)) ** steps if m else None
            fa = multiples.aggregate(fwd_vals, method, multiple=k)
            ft = {**(forecast_metric.get(fy) or {}), "net_debt": nd["net_debt"], "minorities": nd["equity_adjustment"]}
            imp[str(fy)] = {**multiples.implied(k, fa["value"], ft, shares), "multiple": fa["value"], "n": fa["n"]}
        implied[k] = imp
    closest = multiples.closest_comparable({**tm}, [p for p in peers if p.get("revenue")])
    reason = None if len(priced) >= 5 else tl(f"Only {len(priced)} peers with a market value in this instance "
                                              "(prices are opt-in); add peers or explain the smaller group.",
                                              f"Nur {len(priced)} Vergleichsunternehmen mit Marktwert in dieser Instanz "
                                              "(Kurse sind optional); Vergleichsunternehmen ergänzen oder die kleinere Gruppe begründen.")
    return {"peer_basis": peer_basis, "peers": rows, "peer_count": len(priced), "peer_reason": reason,
            "central_measure": method, "forecast_years": fyears,
            "forecast_rule": tl("DVFA Leitfaden 3: Q1/Q2 -> current and next FY, Q3/Q4 -> next and the following FY",
                                "DVFA-Leitfaden 3: Q1/Q2 -> laufendes und nächstes GJ, Q3/Q4 -> nächstes und übernächstes GJ"),
            "forward_note": tl("Peer forward multiples are mechanical extrapolations (LTM metric grown at the peer's last revenue "
                               "growth); no consensus estimates are available in this instance.",
                               "Die Forward-Multiplikatoren der Vergleichsunternehmen sind mechanische Fortschreibungen (LTM-Größe mit "
                               "dem letzten Umsatzwachstum des Unternehmens fortgeschrieben); Konsensschätzungen gibt es in dieser Instanz nicht."),
            "aggregate": agg, "implied": implied, "closest_comparable": closest, "labels": multiples.labels(),
            "available": bool(priced),
            "note": None if priced else tl("No peer has a market value (enable the opt-in price provider): multiples cannot be computed.",
                                           "Kein Vergleichsunternehmen hat einen Marktwert (optionalen Kursanbieter aktivieren): "
                                           "Multiplikatoren lassen sich nicht berechnen.")}


def idw_block(fm, coc, o, shares, price, nd, tg, vdate, currency) -> dict | None:
    if not fm:
        return None
    res: dict = {"base_rate": None}
    if (currency or "EUR") == "EUR":
        try:
            days = basiszins.load_params(vdate if o.get("valuation_date") else None)
            res["base_rate"] = basiszins.base_rate(days, growth=0.0)
        except Exception as e:  # network or source change: fall back to the WACC risk-free rate, say so
            res["base_rate_error"] = tl(f"Bundesbank curve unavailable ({e.__class__.__name__}); using the risk-free rate above.",
                                        f"Bundesbank-Zinskurve nicht verfügbar ({e.__class__.__name__}); es gilt der risikolose Zins oben.")
    i = o.get("base_rate") or (res["base_rate"]["rounded"] if res.get("base_rate") else coc["risk_free"]["value"])
    personal = o.get("personal_taxes", True)
    lo, hi = standards.faub_range(vdate)["after_personal_tax" if personal else "before_personal_tax"]
    mrp = o.get("idw_mrp") or (lo + hi) / 2
    years = fm["years"]
    earn = [y["income_statement"]["net_income_parent"] for y in years]
    q = fm["drivers"]["payout"]
    # retained earnings not needed to finance the plan (FCFE above dividends) are attributed directly to the owners
    attr = []
    for e, y in zip(earn, years):
        ret = (1 - q) * e
        free = max(0.0, y["fcfe"] - q * e)
        attr.append(min(1.0, free / ret) if ret > 0 else 0.0)
    inp = idw.IdwInputs(earnings=earn, retained_attribution=attr, market_price_floor=bool(o.get("legal_compensation")),
                        payout=[q] * len(years), base_rate=i, beta=coc["beta"]["value"], mrp=mrp,
                        growth=o.get("growth_deduction", min(tg, 0.01)), payout_terminal=o.get("payout_terminal", 0.5),
                        equity_book_n=years[-1]["balance_sheet"]["equity"], personal_taxes=personal,
                        non_operating_assets=o.get("non_operating_assets") or 0.0, shares=shares,
                        liquidation_value=o.get("liquidation_value"),
                        market_value_3m_avg=price["avg_3m"] * shares if price and price.get("avg_3m") and shares else None,
                        year0=fm["opening"]["year"])
    try:
        r = idw.ertragswert(inp)
    except ValueError as e:
        return {**res, "error": str(e)}
    return {**res, **r, "inputs": {"base_rate": i, "mrp": mrp, "mrp_range": [lo, hi], "beta": coc["beta"]["value"],
                                   "growth_deduction": inp.growth, "payout_terminal": inp.payout_terminal,
                                   "personal_taxes": personal},
            "simplifications": [tl("Tax on value increases from growth retention is approximated via the capital-gains rate on "
                                   "directly attributed retentions only.",
                                   "Die Steuer auf Wertsteigerungen aus wachstumsbedingter Thesaurierung wird nur über den "
                                   "Kursgewinnsteuersatz auf direkt zugerechnete Thesaurierungen angenähert."),
                                tl("Detailed phase: retained earnings needed for the plan's investment stay in the company; the rest "
                                   "(free cash flow to equity above dividends) is attributed directly and taxed at the capital-gains rate.",
                                   "Detailplanungsphase: für die geplanten Investitionen nötige Thesaurierungen bleiben im Unternehmen; "
                                   "der Rest (Free Cashflow to Equity über den Dividenden) wird direkt zugerechnet und mit dem "
                                   "Kursgewinnsteuersatz besteuert."),
                                tl("The stock-market price is a plausibility check, applied as a floor only when legal_compensation is set.",
                                   "Der Börsenkurs dient der Plausibilisierung und gilt nur bei gesetztem legal_compensation als Untergrenze.")]}


def football(dcf_res, idw_res, eva_res, mult, sotp, price, shares, o) -> dict:
    unit = "per_share" if shares else "equity_value"
    ranges = []

    def val(d):
        return d.get(unit) if d else None
    pm10 = tl("±10% around the base value", "±10 % um den Basiswert")
    if dcf_res:
        e = val(dcf_res["entity"])
        if e is not None:
            ranges.append({"method": tl("DCF: entity (WACC)", "DCF: Entity (WACC)"), "low": e * 0.9, "high": e * 1.1, "mid": e, "basis": pm10})
        f = val(dcf_res["fte"])
        if f is not None:
            ranges.append({"method": tl("DCF: flow to equity", "DCF: Flow to Equity"), "low": f * 0.9, "high": f * 1.1, "mid": f, "basis": pm10})
    if idw_res and idw_res.get("value_after_checks") is not None:
        v = idw_res["per_share"] if unit == "per_share" else idw_res["value_after_checks"]
        if v is not None:
            ranges.append({"method": "IDW S 1: Ertragswert", "low": v * 0.9, "high": v * 1.1, "mid": v, "basis": pm10})
    if eva_res and val(eva_res) is not None:
        v = val(eva_res)
        ranges.append({"method": tl("Economic profit (EVA)", "Übergewinn (EVA)"), "low": v * 0.9, "high": v * 1.1, "mid": v, "basis": pm10})
    if mult and mult.get("available"):
        for k, imp in mult["implied"].items():
            a = mult["aggregate"][k]
            if a.get("value") is None or a.get("low") is None:
                continue
            tgt = imp["ltm"]
            if tgt.get(unit) is None:
                continue
            scale = tgt[unit] / a["value"]
            measure = mult["central_measure"]
            measure_de = {"median": "Median", "mean": "Mittelwert", "trimmed": "getrimmter Mittelwert", "iqr": "Mittelwert ohne IQR-Ausreißer"}.get(measure, measure)
            ranges.append({"method": tl(f"Multiples: {multiples.LABELS[k]} (LTM)", f"Multiplikatoren: {multiples.labels()[k]} (LTM)"),
                           "low": a["low"] * scale, "high": a["high"] * scale, "mid": tgt[unit],
                           "basis": tl(f"peer interquartile range, {measure} = {a['value']:.1f}x",
                                       f"Interquartilsabstand der Vergleichsunternehmen, {measure_de} = {_num(a['value'], 1)}x")})
    if sotp and sotp.get(unit) is not None:
        ranges.append({"method": tl("Sum of the parts", "Sum of the Parts"), "low": sotp[unit] * 0.95, "high": sotp[unit] * 1.05, "mid": sotp[unit],
                       "basis": tl("user segments", "eigene Segmente")})
    if price and unit == "per_share" and price.get("low_52w") is not None:
        ranges.append({"method": tl("Market: 52-week range", "Markt: 52-Wochen-Spanne"), "low": price["low_52w"], "high": price["high_52w"],
                       "mid": price["close"],
                       "basis": tl(f"close {price['close']:.2f} on {price['date']} (opt-in provider)",
                                   f"Schlusskurs {_num(price['close'])} am {price['date']} (optionaler Anbieter)")})
    chosen = {"low": o.get("chosen_low"), "high": o.get("chosen_high"), "rationale": o.get("rationale")} if o.get("chosen_low") is not None else None
    ff = bridge.football_field(ranges, chosen)
    ff["unit"] = unit
    return ff
