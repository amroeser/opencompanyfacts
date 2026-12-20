"""Value of companies whose debt is part of the business (banks, insurers, finance arms) or whose balance sheet is the business
(property at fair value, holdings). Pure functions.

  equity_t   = equity_{t-1} (1 + g): the balance sheet grows with g, so the equity must (regulatory capital, constant leverage)
  earnings_t = ROE_t x equity_{t-1}; a ROE above the cost of equity before investor taxes fades to it in a straight line after `YEARS` years. Reason: competition removes excess returns (Penman, residual income
               models with fading persistence). No excess return is capitalised for ever. A ROE
               below the cost of equity stays where it is: an improvement nobody has shown is not valued.
  owners     = earnings_t - growth of the equity
Two views, never mixed:
  idw     typified German investor: flows after investor taxes, discounted with the Tax-CAPM rate (IDW S 1 logic)
  market  residual income before investor taxes: equity + sum (ROE_t - k) x equity_{t-1} / (1 + k)^t
"""
from __future__ import annotations

from app.valuation import idw

YEARS = 10
GROWTH = 0.01


def run(equity: float, roe: float, *, base_rate: float, beta: float, mrp_after: float, mrp_before: float, payout: float,
        growth: float = GROWTH, years: int = YEARS, tax_dividends: float = 0.26375, tax_gains: float = 0.131875) -> dict:
    if equity <= 0:
        raise ValueError("equity must be positive")
    k = base_rate + beta * mrp_before
    if k - growth < 0.01:
        raise ValueError("cost of equity must exceed growth by at least 1 pp")
    b, rows, pv = equity, [], 0.0
    for t in range(1, years + 1):
        r = roe + (k - roe) * t / years if roe > k else roe
        e, new = r * b, b * (1 + growth)
        pv += (r - k) * b / (1 + k) ** t
        rows.append({"t": t, "roe": r, "equity_open": b, "earnings": e, "retained": new - b, "to_owners": e - (new - b)})
        b = new
    last = min(roe, k)
    if last <= growth:
        raise ValueError("return on equity does not cover the growth of the balance sheet")
    pv += (last - k) * b / (k - growth) / (1 + k) ** years
    earnings = [x["earnings"] for x in rows]
    if equity + pv <= 0:
        return {"market": None, "idw": None, "k_before": k, "k_after": None, "rows": rows, "growth": growth, "roe": roe}
    q = [min(max(payout, 0.0), max(0.0, x["to_owners"] / x["earnings"])) for x in rows]
    attr = [max(0.0, (x["to_owners"] - p * x["earnings"]) / ((1 - p) * x["earnings"])) if p < 1 else 0.0 for x, p in zip(rows, q)]
    v = idw.ertragswert(idw.IdwInputs(earnings=earnings, payout=q, retained_attribution=attr, base_rate=base_rate, beta=beta, mrp=mrp_after,
                                      growth=growth, payout_terminal=payout, equity_book_n=b, earnings_terminal=last * b,
                                      tax_dividends=tax_dividends, tax_gains=tax_gains, tax_growth_gains=True))
    return {"market": equity + pv, "idw": v["value"], "k_before": k, "k_after": v["cost_of_equity"]["k"], "rows": rows, "growth": growth, "roe": roe}


def scenarios(equity: float, roes: list[float], window: int = 3, **kw) -> dict | None:
    """Base: average of the last years (window). Down and up: lower and upper quarter of all stored years."""
    if len(roes) < 3 or equity <= 0:
        return None
    s = sorted(roes)

    def q(p: float) -> float:
        pos = (len(s) - 1) * p
        i = int(pos)
        return s[i] + (s[min(i + 1, len(s) - 1)] - s[i]) * (pos - i)

    mid = sum(roes[-window:]) / len(roes[-window:])
    out = {}
    for name, r in (("down", min(mid, q(0.25))), ("base", mid), ("up", max(mid, q(0.75)))):
        try:
            out[name] = run(equity, r, **kw)
        except ValueError:
            out[name] = {"market": None, "idw": None, "roe": r}
    return out if out["base"]["market"] else None
