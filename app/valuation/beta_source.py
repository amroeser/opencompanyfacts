"""Equity beta of a company with its source: own regression, else peers, else the market (1.0). Each source is named in the report.

Own regression: 60 monthly total returns in the currency of the share against a market return in the same currency. The
Kenneth R. French market returns are in US dollars, so they are converted with ECB rates first: a euro share against dollar
returns would mix the exchange rate into the beta."""
from __future__ import annotations

from datetime import date, timedelta
from statistics import median

from app.valuation import beta as betam
from app.valuation import loaders

MIN_T = 2.0
MIN_MONTHS = 36
MIN_PEERS = 5


def _fx_monthly(conn, currency: str, since: date) -> dict[str, float]:
    """Units of the currency per US dollar at the end of each month (ECB)."""
    rows = conn.execute("""select distinct on (currency, date_trunc('month', day)) currency, to_char(day, 'YYYY-MM') as m, rate::float as rate from fx_rates
                           where base = 'EUR' and currency = any(%s) and day >= %s order by currency, date_trunc('month', day), day desc""",
                        (["USD", currency], since - timedelta(days=62))).fetchall()
    by: dict[str, dict[str, float]] = {}
    for r in rows:
        by.setdefault(r["currency"].strip(), {})[r["m"]] = r["rate"]
    usd = by.get("USD", {})
    cur = {m: 1.0 for m in usd} if currency == "EUR" else by.get(currency, {})
    return {m: cur[m] / usd[m] for m in usd if m in cur}


def to_currency(mkt: dict[str, float], fx: dict[str, float]) -> dict[str, float]:
    """Dollar returns by month turned into returns of the currency fx is quoted in. Pure."""
    out = {}
    for m, r in mkt.items():
        y, mo = int(m[:4]), int(m[5:7])
        prev = f"{y - 1}-12" if mo == 1 else f"{y}-{mo - 1:02d}"
        if m in fx and prev in fx:
            out[m] = (1 + r) * fx[m] / fx[prev] - 1
    return out


def share_currency(conn, cid: str) -> str | None:
    r = conn.execute("select currency from price_symbols where company_id = %s and status = 'ok'", (cid,)).fetchone()
    c = ((r and r["currency"]) or "").strip()
    return {"GBp": "GBP", "GBX": "GBP", "ZAc": "ZAR", "ILA": "ILS"}.get(c, c) or None


_market: dict[tuple, tuple] = {}


def market(conn, region: str, currency: str, today: date) -> tuple[dict[str, float], str]:
    key = (region, currency, today)
    if key not in _market:
        since = today - timedelta(days=5 * 366 + 40)
        m, label = loaders.market_series(conn, None, since, region)
        if currency != "USD":
            m = to_currency(m, _fx_monthly(conn, currency, since))
            label = f"{label}, umgerechnet in {currency} (EZB-Kurse)"
        _market[key] = (m, label)
    return _market[key]


def own(conn, cid: str, country: str | None, today: date) -> dict | None:
    cur = share_currency(conn, cid)
    if not cur:
        return None
    prices = loaders.daily_prices(conn, cid, today - timedelta(days=5 * 366 + 40))
    if len(prices) <= 300 or (today - max(p[0] for p in prices)).days > 60:
        return None
    mkt, label = market(conn, "us" if country == "US" else "europe", cur, today)
    a, b, keys = betam.align(betam.returns_from_prices(prices, "monthly"), mkt, 60)
    if len(a) < MIN_MONTHS:
        return None
    try:
        r = betam.ols_beta(a, b)
    except ValueError:
        return None
    blume = betam.blume(r["beta"])
    return {"raw": r["beta"], "beta": blume, "se": r["se"], "t": r["t_stat"], "r2": r["r2"], "n": r["n"], "from": keys[0], "to": keys[-1], "market": label,
            "usable": bool(r["t_stat"] and r["t_stat"] >= MIN_T and 0.2 <= blume <= 2.5), "source": "own"}


_class: dict[tuple, tuple | None] = {}


def by_class(conn, code: str, today: date) -> tuple[float, int, str] | None:
    """Median asset beta of the companies of the class: (beta, companies, class). All companies with 36 months count, also those with
    a weak regression: leaving out the low ones would push the median up. Goes up one level at a time, not above two levels."""
    while code and code.count(".") >= 1:
        key = (code, today)
        if key not in _class:
            rows = conn.execute("""select c.id::text, c.country_code from companies c join price_symbols p on p.company_id = c.id and p.status = 'ok'
                                   join company_latest_fy l on l.company_id = c.id join company_metrics r on r.company_id = c.id and r.fiscal_year = l.fiscal_year and r.code = 'revenue'
                                   where c.merged_into_id is null and (c.oics_code = %s or c.oics_code like %s) order by r.value desc limit 20""", (code, code + ".%")).fetchall()
            betas = []
            for x in rows:
                b = own(conn, x["id"], x["country_code"], today)
                if not b:
                    continue
                p = loaders.peer_row(conn, x["id"])
                de = max(0.0, p["net_debt"]) / p["market_cap"] if p.get("net_debt") is not None and p.get("market_cap") else None
                if de is not None and de <= 3:
                    betas.append(betam.unlever(b["raw"], de, 0.0, "harris-pringle"))
            _class[key] = (median(betas), len(betas)) if len(betas) >= MIN_PEERS else None
        if _class[key]:
            return (*_class[key], code)
        code = code.rsplit(".", 1)[0]
    return None


def choose(conn, cid: str, company: dict, today: date, net_debt: float | None, market_cap: float | None) -> dict:
    """{beta, source: own|peers|market, ...}."""
    b = own(conn, cid, company.get("country_code"), today)
    if b and b["usable"]:
        return b
    c = by_class(conn, company.get("oics_code") or "", today)
    weak = {"own_weak": {k: b[k] for k in ("raw", "t", "n")} if b else None}
    none = {"se": None, "t": None, "r2": None, "from": None, "to": None, "usable": True}
    if c:
        asset, n, code = c
        de = min(2.0, max(0.0, net_debt) / market_cap) if net_debt is not None and market_cap else 0.0
        lev = betam.blume(betam.relever(asset, de, 0.0, "harris-pringle"))
        return {**none, "raw": asset, "beta": max(0.3, min(2.5, lev)), "n": n, "market": f"Median von {n} Unternehmen der Klasse {code}", "source": "peers", "de": de, **weak}
    return {**none, "raw": 1.0, "beta": 1.0, "n": 0, "market": "Marktdurchschnitt", "source": "market", **weak}
