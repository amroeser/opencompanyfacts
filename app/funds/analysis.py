"""Fund analysis from the stored N-PORT history: what the fund holds over time, how it performed, what flowed in and out,
how risky it is, which funds hold the same, and what the companies it holds earn and cost.

    gather(conn, fund_id) -> dict      (the API's /v1/funds/{id}/analysis and the fund report read the same dictionary)

Every figure is computed from the filings, nothing is looked up in a list kept by hand. Pure helpers (tested):
return_stats, calendar_years, drawdown, regression, change, weighted_fundamentals, weighted_median."""
from __future__ import annotations

import math
from datetime import date

SOURCE = "U.S. SEC, Form N-PORT data sets (public domain); company figures: own records from filings"
# multiples: harmonic mean (the fund's price for one unit of its companies' earnings); ratios: weighted median (robust to outliers)
FUNDAMENTALS = {"pe": "harmonic", "pb": "harmonic", "ev_ebitda": "harmonic", "dividend_yield": "mean", "fcf_yield": "mean",
                "roe": "median", "operating_margin": "median", "net_margin": "median", "revenue_growth": "median", "eps_growth": "median",
                "net_debt_to_ebitda": "median", "equity_ratio": "median"}
SCORES = ("quality", "piotroski", "altman")


# ---------- pure helpers ----------

def _ann(total: float, months: int) -> float | None:
    return ((1 + total) ** (12 / months) - 1) if months >= 12 and total > -1 else None


def drawdown(rets: list[float]) -> tuple[float, int | None, int | None]:
    """Largest fall from a high, as a negative fraction, and the indices of high and low. rets: monthly decimals. Pure."""
    level, peak, peak_i, worst, w_hi, w_lo = 1.0, 1.0, -1, 0.0, None, None
    for i, r in enumerate(rets):
        level *= 1 + r
        if level > peak:
            peak, peak_i = level, i
        dd = level / peak - 1
        if dd < worst:
            worst, w_hi, w_lo = dd, peak_i, i
    return worst, w_hi, w_lo


def regression(y: list[float], x: list[float]) -> tuple[float, float, float] | None:
    """Least squares y = a + b x: (alpha a, beta b, r²). Pure."""
    n = len(y)
    if n < 12:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((v - mx) ** 2 for v in x)
    syy = sum((v - my) ** 2 for v in y)
    if sxx <= 0 or syy <= 0:
        return None
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    b = sxy / sxx
    return my - b * mx, b, sxy * sxy / (sxx * syy)


def return_stats(months: list[date], rets: list[float], rf: dict[tuple[int, int], float] | None = None,
                 market: dict[tuple[int, int], float] | None = None) -> dict:
    """months ascending, rets monthly decimals. Cumulative and annualised returns, volatility, Sharpe ratio (excess over the
    risk-free rate of the month), largest fall, beta and alpha against the market (both in excess of the risk-free rate). Pure."""
    n = len(rets)
    if not n:
        return {"months": 0}

    def total(k: int) -> float | None:
        if n < k:
            return None
        t = 1.0
        for r in rets[-k:]:
            t *= 1 + r
        return t - 1
    mean = sum(rets) / n
    sd = math.sqrt(sum((r - mean) ** 2 for r in rets) / (n - 1)) if n > 1 else None
    out = {"months": n, "first": months[0].isoformat(), "last": months[-1].isoformat(),
           "r_3m": total(3), "r_6m": total(6), "r_1y": total(12), "r_3y_ann": _ann(total(36), 36) if n >= 36 else None,
           "r_5y_ann": _ann(total(60), 60) if n >= 60 else None, "r_all_ann": _ann(total(n), n) if n >= 12 else None, "r_all": total(n),
           "vol_ann": sd * math.sqrt(12) if sd else None, "best": max(rets), "worst": min(rets),
           "positive_share": sum(1 for r in rets if r > 0) / n}
    dd, hi, lo = drawdown(rets)
    out["max_drawdown"] = dd
    out["drawdown_from"] = (months[hi] if hi is not None and hi >= 0 else months[0]).isoformat() if lo is not None else None   # the month of the high
    out["drawdown_to"] = months[lo].isoformat() if lo is not None else None
    if rf:
        ex = [r - rf.get((m.year, m.month), 0.0) for m, r in zip(months, rets)]
        me = sum(ex) / n
        sde = math.sqrt(sum((e - me) ** 2 for e in ex) / (n - 1)) if n > 1 else None
        out["sharpe"] = me / sde * math.sqrt(12) if sde and n >= 12 else None
        if market:
            pairs = [(e, market[(m.year, m.month)]) for m, e in zip(months, ex) if (m.year, m.month) in market]
            reg = regression([p[0] for p in pairs], [p[1] for p in pairs])
            if reg:
                out["alpha_ann"], out["beta"], out["r2"], out["regression_months"] = reg[0] * 12, reg[1], reg[2], len(pairs)
    return out


def calendar_years(months: list[date], rets: list[float]) -> list[dict]:
    """Return of each calendar year; a year with fewer than 12 months is marked partial. Pure."""
    by: dict[int, list[float]] = {}
    for m, r in zip(months, rets):
        by.setdefault(m.year, []).append(r)
    out = []
    for y in sorted(by):
        t = 1.0
        for r in by[y]:
            t *= 1 + r
        out.append({"year": y, "return": t - 1, "months": len(by[y]), "partial": len(by[y]) < 12})
    return out


def change(a_keys, a_pct, b_keys, b_pct) -> float | None:
    """Share of the portfolio exchanged between two filings, in %: half the sum of absolute weight differences of the long
    positions, each portfolio scaled to 100. 0 = the same, 100 = nothing in common. Pure."""
    da = {k: w for k, w in zip(a_keys, a_pct) if w > 0}
    db = {k: w for k, w in zip(b_keys, b_pct) if w > 0}
    sa, sb = sum(da.values()), sum(db.values())
    if sa <= 0 or sb <= 0:
        return None
    return 50 * sum(abs(da.get(k, 0) / sa - db.get(k, 0) / sb) for k in set(da) | set(db))


def weighted_median(pairs: list[tuple[float, float]]) -> float | None:
    """(value, weight) pairs; the value at half the weight. Pure."""
    pairs = sorted((v, w) for v, w in pairs if w > 0 and v is not None and math.isfinite(v))
    tot = sum(w for _, w in pairs)
    if not tot:
        return None
    acc = 0.0
    for v, w in pairs:
        acc += w
        if acc >= tot / 2:
            return v
    return pairs[-1][0]


def weighted_fundamentals(holdings: list[dict], equity_pct: float) -> dict:
    """holdings: [{pct, metrics: {code: value}}] of the companies stored here. Per code: the value for the fund and the part of
    the equity it rests on. A P/E for the whole fund: weights / sum(weight / P/E), only companies with earnings (P/E > 0). Pure."""
    out = {}
    for code, how in FUNDAMENTALS.items():
        have = [(h["metrics"][code], h["pct"]) for h in holdings if h["pct"] > 0 and h["metrics"].get(code) is not None]
        if how == "harmonic":
            pos = [(v, w) for v, w in have if v > 0]
            wsum = sum(w for _, w in pos)
            val = wsum / sum(w / v for v, w in pos) if pos else None
            cov = wsum
        elif how == "mean":
            wsum = sum(w for _, w in have)
            val = sum(v * w for v, w in have) / wsum if wsum else None
            cov = wsum
        else:
            val, cov = weighted_median(have), sum(w for _, w in have)
        if val is not None:
            out[code] = {"value": val, "covered_pct": round(cov, 2), "of_equity": round(cov / equity_pct, 3) if equity_pct > 0 else None, "method": how}
    return out


# ---------- from the database ----------

def _series_filings(conn, fid: str) -> tuple[dict, list[dict]]:
    f = conn.execute("""select f.id::text, f.series_id, f.name, f.registrant, f.filer_cik, f.is_etf, f.report_date, f.total_net_assets, f.total_assets,
                               f.total_liabilities, f.accession from funds f where f.id = %s""", (fid,)).fetchone()
    if not f:
        return None, []
    if f["series_id"]:
        rows = conn.execute("""select distinct on (f.report_date) f.id::text, f.report_date, f.total_net_assets, f.total_assets, f.total_liabilities, f.name,
                                      p.positions, p.issuers, p.top10_pct, p.hhi, p.effective_n, p.matched_pct, p.asset_mix, p.issuer_mix, p.country_mix, p.top, p.risk, p.debt
                               from funds f join fund_profiles p on p.fund_id = f.id where f.series_id = %s and f.report_date is not null
                               order by f.report_date, f.filing_date desc nulls last, f.accession desc""", (f["series_id"],)).fetchall()
    else:
        rows = conn.execute("""select f.id::text, f.report_date, f.total_net_assets, f.total_assets, f.total_liabilities, f.name, p.positions, p.issuers, p.top10_pct,
                                      p.hhi, p.effective_n, p.matched_pct, p.asset_mix, p.issuer_mix, p.country_mix, p.top, p.risk, p.debt
                               from funds f join fund_profiles p on p.fund_id = f.id where f.id = %s""", (fid,)).fetchall()
    return f, rows


def _rf_market(conn) -> tuple[dict, dict]:
    rf, mkt = {}, {}
    for r in conn.execute("select date, rf, mkt_rf from factor_returns where region = 'us' and freq = 'monthly' and date >= '2015-01-01'").fetchall():
        rf[(r["date"].year, r["date"].month)] = r["rf"] or 0.0
        if r["mkt_rf"] is not None:
            mkt[(r["date"].year, r["date"].month)] = r["mkt_rf"]
    return rf, mkt


def _returns(conn, series_id: str | None, fid: str) -> dict:
    """Monthly returns of each share class, the newest filing's figure for a month (amendments and later filings win)."""
    rows = conn.execute("""select distinct on (r.class_id, r.month) r.class_id, r.month, r.return_pct
                           from fund_returns r join funds f on f.id = r.fund_id
                           where (f.series_id = %s or (%s::text is null and f.id = %s))
                           order by r.class_id, r.month, f.report_date desc, f.filing_date desc nulls last""", (series_id, series_id, fid)).fetchall()
    by: dict[str, list[tuple[date, float]]] = {}
    for r in rows:
        by.setdefault(r["class_id"], []).append((r["month"], r["return_pct"] / 100))
    return by


def _contiguous(pts: list[tuple[date, float]]) -> list[tuple[date, float]]:
    """The newest run of consecutive months: a gap (a quarter not loaded) must not join two months that are not neighbours."""
    pts = sorted(pts)
    out = [pts[-1]] if pts else []
    for m, r in reversed(pts[:-1]):
        prev = out[-1][0]
        if (prev.year * 12 + prev.month) - (m.year * 12 + m.month) != 1:
            break
        out.append((m, r))
    return list(reversed(out))


def _sectors(conn, fund_ids: list[str]) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for r in conn.execute("""select h.fund_id::text as f, coalesce(n.name, 'not classified') as s, sum(h.pct_of_nav) as pct
                             from fund_holdings h join companies c on c.id = h.company_id left join oics_nodes n on n.code = split_part(c.oics_code, '.', 1)
                             where h.fund_id = any(%s::uuid[]) group by 1, 2""", (fund_ids,)).fetchall():
        out.setdefault(r["f"], {})[r["s"]] = round(r["pct"] or 0.0, 4)
    return out


def _fundamentals(conn, fid: str, equity_pct: float) -> dict:
    hold = conn.execute("""select h.company_id::text as id, c.name, c.slug, sum(h.pct_of_nav) as pct from fund_holdings h join companies c on c.id = h.company_id
                           where h.fund_id = %s group by 1, 2, 3""", (fid,)).fetchall()
    if not hold:
        return {"rows": {}, "companies": 0}
    ids = [h["id"] for h in hold]
    met: dict[str, dict] = {h["id"]: {} for h in hold}
    for r in conn.execute("""select distinct on (company_id, code) company_id::text as id, code, value from company_metrics
                             where company_id = any(%s::uuid[]) and kind = 'ratio' and code = any(%s) order by company_id, code, fiscal_year desc""",
                          (ids, [c for c in FUNDAMENTALS])).fetchall():
        met[r["id"]][r["code"]] = r["value"]
    for r in conn.execute("select company_id::text as id, code, value from market_metrics where company_id = any(%s::uuid[]) and code = any(%s)",
                          (ids, ["pe", "pb", "ev_ebitda", "dividend_yield", "fcf_yield"])).fetchall():
        met[r["id"]][r["code"]] = r["value"]
    scores: dict[str, dict] = {}
    for r in conn.execute("""select distinct on (company_id, score) company_id::text as id, score, value from company_scores
                             where company_id = any(%s::uuid[]) and applicable and value is not null order by company_id, score, fiscal_year desc""", (ids,)).fetchall():
        scores.setdefault(r["id"], {})[r["score"]] = r["value"]
    hs = [{"pct": h["pct"] or 0.0, "metrics": {**met[h["id"]], **scores.get(h["id"], {})}} for h in hold]
    rows = weighted_fundamentals(hs, equity_pct)
    for s in SCORES:
        have = [(h["metrics"][s], h["pct"]) for h in hs if h["metrics"].get(s) is not None and h["pct"] > 0]
        if have:
            rows[s] = {"value": weighted_median(have), "covered_pct": round(sum(w for _, w in have), 2), "method": "median",
                       "of_equity": round(sum(w for _, w in have) / equity_pct, 3) if equity_pct > 0 else None}
    return {"rows": rows, "companies": len(hold)}


def _top_changes(prev: list[dict], cur: list[dict]) -> list[dict]:
    """Largest weight changes among the 25 largest issuers of two filings (new, sold, more, less)."""
    def key(t):
        return t.get("company_id") or t.get("lei") or (t.get("cusip") or "")[:6] or (t.get("name") or "").lower()
    a, b = {key(t): t for t in prev}, {key(t): t for t in cur}
    out = []
    for k in set(a) | set(b):
        pa, pb = (a.get(k) or {}).get("pct"), (b.get(k) or {}).get("pct")
        t = b.get(k) or a.get(k)
        out.append({"name": t["name"], "company_id": t.get("company_id"), "before": pa, "after": pb,
                    "delta": (pb or 0) - (pa or 0), "kind": "new" if pa is None else "out" if pb is None else "up" if pb > pa else "down"})
    return sorted(out, key=lambda x: -abs(x["delta"]))[:12]


def gather(conn, fid: str) -> dict | None:
    f, hist = _series_filings(conn, fid)
    if not f:
        return None
    if not hist:
        return {"fund": f, "history": [], "why": "no portfolio stored for this fund"}
    last = hist[-1]
    ids = [h["id"] for h in hist]
    sectors = _sectors(conn, ids)
    weights = {r["fund_id"]: r for r in conn.execute("select fund_id::text, keys, pct from fund_weights where fund_id = any(%s::uuid[])", (ids,)).fetchall()}
    history = []
    prev = None
    for h in hist:
        w = weights.get(h["id"])
        ch = change(prev["keys"], prev["pct"], w["keys"], w["pct"]) if prev and w else None
        eq = sum(v for k, v in (h["asset_mix"] or {}).items() if k in ("EC", "EP"))
        history.append({"date": h["report_date"].isoformat(), "fund_id": h["id"], "net_assets": h["total_net_assets"], "positions": h["positions"],
                        "issuers": h["issuers"], "top10_pct": h["top10_pct"], "effective_n": h["effective_n"], "equity_pct": round(eq, 2),
                        "matched_pct": h["matched_pct"], "asset_mix": h["asset_mix"], "issuer_mix": h["issuer_mix"], "country_mix": h["country_mix"],
                        "sectors": sectors.get(h["id"], {}), "change_pct": round(ch, 2) if ch is not None else None, "debt": h["debt"],
                        "leverage": round(h["total_assets"] / h["total_net_assets"], 3) if h["total_assets"] and h["total_net_assets"] else None})
        prev = w or prev
    # returns: every class; the main class is the one with the longest unbroken record
    rf, mkt = _rf_market(conn)
    classes = _returns(conn, f["series_id"], fid)
    meta = {r["class_id"]: r for r in conn.execute("""select class_id, ticker, name, expense_ratio, expense_gross, management_fee, max_sales_load, fees_as_of::text, fees_source
                                                      from fund_classes where class_id = any(%s)""", (list(classes),)).fetchall()}
    cls = []
    for cid, pts in classes.items():
        run = _contiguous(pts)
        st = return_stats([m for m, _ in run], [r for _, r in run], rf, mkt)
        m = meta.get(cid) or {}
        cls.append({"class_id": cid, "ticker": m.get("ticker"), "name": m.get("name"), "expense_ratio": m.get("expense_ratio"), "expense_gross": m.get("expense_gross"),
                    "management_fee": m.get("management_fee"), "max_sales_load": m.get("max_sales_load"), "fees_as_of": m.get("fees_as_of"), "stats": st,
                    "series": [{"month": mm.isoformat(), "r": r} for mm, r in run]})
    cls.sort(key=lambda c: (-c["stats"]["months"], c["ticker"] is None, c["class_id"]))
    main = cls[0] if cls else None
    years = calendar_years([date.fromisoformat(p["month"]) for p in main["series"]], [p["r"] for p in main["series"]]) if main else []
    span = [k for k in sorted(mkt) if main and main["series"][0]["month"] <= date(*k, 1).isoformat() <= main["series"][-1]["month"]]
    bench_years = calendar_years([date(*k, 1) for k in span], [mkt[k] + rf.get(k, 0.0) for k in span])   # US stock market (Fama/French), same months
    # flows: the newest filing's figure for a month
    flows = conn.execute("""select distinct on (m.month) m.month, m.sales, m.reinvestment, m.redemption, m.realized, m.unrealized
                            from fund_months m join funds f on f.id = m.fund_id where (f.series_id = %s or (%s::text is null and f.id = %s))
                            order by m.month, f.report_date desc, f.filing_date desc nulls last""", (f["series_id"], f["series_id"], fid)).fetchall()
    flow_rows = [{"month": r["month"].isoformat(), "sales": r["sales"], "reinvestment": r["reinvestment"], "redemption": r["redemption"],
                  "net": (r["sales"] or 0) + (r["reinvestment"] or 0) - (r["redemption"] or 0), "realized": r["realized"], "unrealized": r["unrealized"]} for r in flows]
    last12 = flow_rows[-12:]
    net12 = sum(x["net"] for x in last12) if len(last12) == 12 else None
    peers = conn.execute("""select p.peer_id::text as id, g.name, g.registrant, g.is_etf, g.total_net_assets, g.report_date::text, p.overlap_pct, p.common
                            from fund_peers p join funds g on g.id = p.peer_id
                            where p.fund_id = (select id from funds where series_id = %s and is_latest limit 1) or p.fund_id = %s order by p.rank""",
                         (f["series_id"], fid)).fetchall()
    for p in peers:
        pc = _returns(conn, conn.execute("select series_id from funds where id = %s", (p["id"],)).fetchone()["series_id"], p["id"])
        best = max(pc.values(), key=len) if pc else []
        run = _contiguous(best)
        st = return_stats([m for m, _ in run], [r for _, r in run], rf)
        p.update({"r_1y": st.get("r_1y"), "r_3y_ann": st.get("r_3y_ann"), "vol_ann": st.get("vol_ann"), "sharpe": st.get("sharpe")})
    eq_last = history[-1]["equity_pct"]
    return {"fund": {**{k: f[k] for k in ("id", "series_id", "name", "registrant", "filer_cik", "is_etf")}, "report_date": last["report_date"].isoformat(),
                     "net_assets": last["total_net_assets"], "index": (last["risk"] or {}).get("index"), "latest_id": last["id"]},
            "history": history, "classes": cls, "main_class": main["class_id"] if main else None, "calendar_years": years, "market_years": bench_years,
            "flows": {"months": flow_rows, "net_12m": net12, "net_12m_pct": net12 / last["total_net_assets"] * 100 if net12 is not None and last["total_net_assets"] else None},
            "risk": last["risk"], "debt": last["debt"], "top": last["top"], "changes": _top_changes(hist[-2]["top"] or [], last["top"] or []) if len(hist) > 1 else [],
            "changes_from": hist[-2]["report_date"].isoformat() if len(hist) > 1 else None,
            "fundamentals": _fundamentals(conn, last["id"], eq_last), "peers": peers, "source": SOURCE}
