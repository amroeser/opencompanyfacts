"""Marktsicht: what the same plan is worth before investor taxes, plus multiples and stored analyst estimates.

Kept apart from the value following IDW S 1. Nothing here feeds back into that value. Pure functions except consensus()."""
from __future__ import annotations

from statistics import median

from app.valuation import capital_market, standards

SPREAD = 3.0
GROWTH = standards.KPMG_2024["values"]["terminal_growth"]["value"]      # survey average of sustainable growth rates, named source


def dcf(rows: list[dict], *, base_rate: float, beta: float, mrp_before: float, growth: float = GROWTH, days: int = 0, non_operating: float | None = None,
        other_parts: float | None = None, shares: float | None = None) -> dict | None:
    """Flow to equity before investor taxes: earnings minus the equity kept for growth plus amortisation that is not replaced."""
    k = base_rate + beta * mrp_before
    if k - growth < 0.01 or rows[-1]["earnings"] <= 0:
        return None
    flows = [r["earnings"] - r["need"] + r.get("cash_adj", 0.0) for r in rows]
    pv = sum(f / (1 + k) ** t for t, f in enumerate(flows, start=1))
    last, n = rows[-1], len(rows)
    tv_flow = (last["earnings"] + last.get("lasting_adj", 0.0)) * (1 + growth) - growth * max(0.0, last.get("capital", last["equity"]))
    pv_tv = tv_flow / (k - growth) / (1 + k) ** n
    value = (pv + pv_tv) * (1 + k) ** (max(0, days) / 365) + (non_operating or 0.0) + (other_parts or 0.0)
    if value <= 0 or pv + pv_tv <= 0:
        return None
    return {"k": k, "growth": growth, "mrp": mrp_before, "equity_value": value, "per_share": value / shares if shares else None, "tv_share": pv_tv / (pv + pv_tv)}


def multiples(peers: list[dict], target: dict, shares: float | None, net_debt: float | None, minimum: int = 4) -> dict:
    """Median and middle half per multiple. EV multiples only when the net debt of the target is stored. target: net_income, equity, ebit, nci."""
    from app.valuation.multiples import aggregate, peer_values
    out: dict = {}
    vals = [(p["name"], peer_values(p), p) for p in peers]
    for k, code in (("pe", "net_income"), ("pb", "equity"), ("ev_ebit", "ebit")):
        x = target.get(code)
        if not x or x <= 0 or not shares or (k == "ev_ebit" and net_debt is None):
            continue
        a = aggregate({n: (v.get(k) if k != "ev_ebit" or p.get("net_debt") is not None else None) for n, v, p in vals}, "median", multiple=k)
        if not a.get("value") or a["n"] < minimum:
            continue
        if a["low"] <= 0 or a["high"] / a["low"] > SPREAD:      # the peers do not agree: their median says nothing
            continue
        less = (net_debt or 0.0) + (target.get("nci") or 0.0) if k == "ev_ebit" else 0.0
        ps = [(q * x - less) / shares for q in (a["value"], a["low"], a["high"])]
        if ps[0] > 0:
            out[k] = {"median": a["value"], "low": a["low"], "high": a["high"], "n": a["n"], "per_share": ps[0], "ps_low": ps[1], "ps_high": ps[2]}
    return out


def consensus(conn, cid: str, base: int, pe: float | None, price: float | None) -> dict | None:
    """Stored consensus earnings per share of the next year, and that times the peers' price-earnings ratio."""
    r = conn.execute("""select v.median::float as med, v.mean::float as mean, v.n, v.unit, s.as_of::text as on, s.source_url as url from consensus_values v
                        join consensus_snapshots s on s.id = v.snapshot_id where s.company_id = %s and v.metric = 'eps' and v.fiscal_year = %s
                        and v.period = 'FY' and s.as_of > current_date - 270 order by s.as_of desc limit 1""", (cid, base + 1)).fetchone()
    eps = r and (r["med"] or r["mean"])
    if not eps or eps <= 0 or (price and not 2 <= price / eps <= 120):
        return None
    return {"eps": eps, "year": base + 1, "n": r["n"], "on": r["on"], "url": r["url"], "pe_at_price": price / eps if price else None, "per_share": eps * pe if pe else None}


def summary(view: dict) -> dict | None:
    """Range over the methods that gave a number."""
    xs = [view["dcf"]["per_share"]] if view.get("dcf") else []
    xs += [a["per_share"] for a in (view.get("multiples") or {}).values()]
    xs = [x for x in xs if x and x > 0]
    return {"low": min(xs), "high": max(xs), "mid": median(xs), "n": len(xs)} if xs else None


def mrp_before(on) -> float:
    return capital_market.mrp(on, after_tax=False)
