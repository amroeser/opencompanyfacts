"""Stateless portfolio analytics (positions come in the request; nothing is stored server-side).

Value per position: latest close from price_bars (provider as configured) or the user's price.
Risk (monthly returns, last 60 months of overlap, min 12): annualised volatility, beta to the market factor,
4-factor exposures (Kenneth R. French Data Library, 'developed' region unless all holdings are US or all Europe),
and the correlation matrix of holdings. Missing inputs give null with a reason, never a guess.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date

from app.factors import CITATION, monthly_returns, ols, region_for
from app.i18n import tl


def _latest_close(conn, company_id: str) -> tuple[float | None, str | None, str | None]:
    r = conn.execute(
        "select close, currency, date::text from price_bars where company_id = %s and close is not null order by date desc limit 1",
        (company_id,)).fetchone()
    return (float(r["close"]), r["currency"], r["date"]) if r else (None, None, None)


def _corr(a: list[float], b: list[float]) -> float | None:
    n = len(a)
    if n < 3:
        return None
    ma, mb = sum(a) / n, sum(b) / n
    sa = math.sqrt(sum((x - ma) ** 2 for x in a))
    sb = math.sqrt(sum((x - mb) ** 2 for x in b))
    if not sa or not sb:
        return None
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb)


def analytics(conn, positions: list[dict]) -> dict:
    holdings, notes = [], []
    for p in positions:
        key = str(p.get("company") or p.get("company_id") or "").strip()
        c = conn.execute(
            """select c.id::text, c.slug, c.name, c.country_code, c.industry_label from companies c
               where (c.slug = %s or c.id::text = %s) and c.merged_into_id is null limit 1""", (key, key)).fetchone()
        if not c:
            notes.append(tl(f"unknown company {key!r} skipped", f"unbekanntes Unternehmen {key!r} übersprungen"))
            continue
        shares = float(p.get("shares") or 0)
        close, ccy, asof = _latest_close(conn, c["id"])
        price = close if close is not None else (float(p["price"]) if p.get("price") is not None else None)
        source = "price_bars" if close is not None else ("user" if price is not None else None)
        holdings.append({**c, "shares": shares, "price": price, "price_source": source, "price_date": asof, "currency": ccy,
                         "buy_price": p.get("buy_price"), "value": price * shares if price is not None else None})
    total = sum(h["value"] or 0 for h in holdings)
    for h in holdings:
        h["weight"] = (h["value"] / total) if total and h["value"] is not None else None
        bp = h.get("buy_price")
        h["return_since_buy"] = (h["price"] / float(bp) - 1) if h["price"] and bp else None
    by_country, by_industry = defaultdict(float), defaultdict(float)
    for h in holdings:
        if h["weight"]:
            by_country[h["country_code"] or "unknown"] += h["weight"]
            by_industry[h["industry_label"] or "unknown"] += h["weight"]
    if any(h["currency"] and h["currency"] != holdings[0]["currency"] for h in holdings if h["currency"]):
        notes.append(tl("holdings are in different currencies; values are summed without FX conversion",
                         "die Positionen lauten auf verschiedene Währungen; die Werte sind ohne Währungsumrechnung summiert"))

    # risk
    rets = {h["id"]: monthly_returns(conn, h["id"]) for h in holdings if h["weight"]}
    with_px = {k: v for k, v in rets.items() if v}
    risk: dict = {"source": CITATION}
    if not with_px:
        risk.update({"result": None, "null_reason": tl("no stock prices for these holdings", "keine Aktienkurse für diese Positionen")})
    else:
        common = sorted(set.intersection(*[set(v) for v in with_px.values()]))[-60:]
        if len(common) < 12:
            risk.update({"result": None, "null_reason": tl(f"only {len(common)} common months of prices (need 12)",
                                                                    f"nur {len(common)} gemeinsame Monate mit Kursen (nötig: 12)")})
        else:
            wsum = sum(h["weight"] for h in holdings if h["id"] in with_px)
            w = {h["id"]: h["weight"] / wsum for h in holdings if h["id"] in with_px}
            port = [sum(w[k] * with_px[k][d] for k in w) for d in common]
            mean = sum(port) / len(port)
            vol = math.sqrt(sum((x - mean) ** 2 for x in port) / (len(port) - 1)) * math.sqrt(12)
            countries = {h["country_code"] for h in holdings if h["id"] in with_px}
            region = "us" if countries == {"US"} else "europe" if countries and all(region_for(c) == "europe" for c in countries) else "developed"
            fac = {r["date"]: r for r in conn.execute(
                "select date, mkt_rf, smb, hml, rf, mom from factor_returns where region = %s and freq = 'monthly'", (region,)).fetchall()}
            fd = [d for d in common if d in fac and fac[d]["mom"] is not None]
            factors = None
            beta = None
            if len(fd) >= 12:
                y = [port[common.index(d)] - fac[d]["rf"] for d in fd]
                factors = ols(y, [[fac[d]["mkt_rf"], fac[d]["smb"], fac[d]["hml"], fac[d]["mom"]] for d in fd], ["mkt_rf", "smb", "hml", "mom"])
                capm = ols(y, [[fac[d]["mkt_rf"]] for d in fd], ["mkt_rf"])
                beta = capm["coefficients"]["mkt_rf"]["value"]
            ids = list(w)
            corr = [[_corr([with_px[a][d] for d in common], [with_px[b][d] for d in common]) for b in ids] for a in ids]
            risk.update({
                "result": {
                    "window": {"from": common[0].isoformat(), "to": common[-1].isoformat(), "months": len(common)},
                    "volatility_annualised": vol, "beta_market": beta, "factor_region": region, "factor_model": factors,
                    "correlation": {"companies": [next(h["name"] for h in holdings if h["id"] == i) for i in ids], "matrix": corr},
                },
                "null_reason": None,
            })
            missing = [h["name"] for h in holdings if h["weight"] and h["id"] not in with_px]
            if missing:
                notes.append(tl(f"no prices for {', '.join(missing)}; excluded from risk figures",
                                f"keine Kurse für {', '.join(missing)}; bei den Risikokennzahlen nicht berücksichtigt"))
    return {
        "as_of": date.today().isoformat(),
        "total_value": total or None,
        "positions": holdings,
        "breakdown": {"country": dict(by_country), "industry": dict(by_industry)},
        "risk": risk,
        "notes": notes,
    }
