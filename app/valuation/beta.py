"""Beta estimation and (un)levering, pure functions.

  raw beta      OLS slope of stock returns on market returns: cov(r_s, r_m) / var(r_m)
                (2 years weekly or 5 years monthly; DVFA 6.2.3 asks to state the variant and source)
  Blume         adjusted = 2/3 x raw + 1/3 x 1 (Blume 1971/1975: betas regress towards 1)
  Hamada        beta_u = beta_l / (1 + (1 - t) x D/E)      (debt fixed in amount, tax shield as risky as debt)
  Harris-Pringle beta_u = beta_l / (1 + D/E)               (debt rebalanced to a target ratio, debt beta 0)
"""
from __future__ import annotations

import math
from datetime import date


def ols_beta(stock: list[float], market: list[float]) -> dict:
    n = len(stock)
    if n != len(market) or n < 12:
        raise ValueError("need at least 12 paired returns")
    ms, mm = sum(stock) / n, sum(market) / n
    cov = sum((s - ms) * (m - mm) for s, m in zip(stock, market)) / (n - 1)
    var = sum((m - mm) ** 2 for m in market) / (n - 1)
    if var == 0:
        raise ValueError("market returns have no variance")
    beta = cov / var
    alpha = ms - beta * mm
    resid = [s - alpha - beta * m for s, m in zip(stock, market)]
    sse = sum(e * e for e in resid)
    sst = sum((s - ms) ** 2 for s in stock)
    se = math.sqrt(sse / (n - 2) / (var * (n - 1))) if n > 2 else None
    return {"beta": beta, "alpha": alpha, "r2": 1 - sse / sst if sst else None, "se": se,
            "t_stat": beta / se if se else None, "n": n}


def blume(beta: float) -> float:
    return 2 / 3 * beta + 1 / 3


def unlever(beta_l: float, de: float, tax: float, method: str = "hamada") -> float:
    return beta_l / (1 + (1 - tax) * de) if method == "hamada" else beta_l / (1 + de)


def relever(beta_u: float, de: float, tax: float, method: str = "hamada") -> float:
    return beta_u * (1 + (1 - tax) * de) if method == "hamada" else beta_u * (1 + de)


def returns_from_prices(points: list[tuple[date, float]], freq: str = "monthly") -> dict[str, float]:
    """Simple returns per period key ('2024-03' monthly, ISO 'YYYY-Www' weekly) from the last close of each period."""
    last: dict[str, float] = {}
    for d, p in sorted(points):
        if p is None or p <= 0:
            continue
        k = f"{d.year}-{d.month:02d}" if freq == "monthly" else "{}-W{:02d}".format(*d.isocalendar()[:2])
        last[k] = p
    keys = sorted(last)
    return {k: last[k] / last[prev] - 1 for prev, k in zip(keys, keys[1:])}


def align(a: dict[str, float], b: dict[str, float], periods: int) -> tuple[list[float], list[float], list[str]]:
    keys = sorted(set(a) & set(b))[-periods:]
    return [a[k] for k in keys], [b[k] for k in keys], keys
