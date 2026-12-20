"""Risk metrics: volatility, EGARCH(1,1,1) Value-at-Risk and its backtest (Röser 2026, sections 4.1.3 and 4.2.2).

- daily log returns r_t = ln(P_t / P_{t-1}) of adjusted closes
- volatility: 252-day rolling standard deviation, annualised with √252
- EGARCH(1,1,1) with Student-t innovations (Nelson 1991): ln σ²_t = ω + α(|z_{t-1}| − E|z|) + γ z_{t-1} + β ln σ²_{t-1};
  γ < 0 is the leverage effect (bad news raises volatility more than good news)
- 1-day VaR at 95 / 99 / 99.9 %: VaR = −(μ + σ_{t+1} · q_α), q_α the standardised Student-t quantile.
  Parametric (normal, 250-day window) VaR is reported next to it for comparison, as in the dissertation
- backtest over the last 250 trading days with parameters estimated on the data before that window:
  exceedance counts, Kupiec proportion-of-failures test and Christoffersen independence/conditional-coverage tests

All VaR figures are positive loss fractions (0.023 = 2.3 % one-day loss). Prices come from the opt-in price
provider (app.prices); without enough prices every function returns None with a reason.
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np

from app.i18n import tl


class _LazyStats:
    """scipy.stats loads on first use: importing it costs ~65 MB in every API process, most of which never run a risk report."""

    def __getattr__(self, name):
        from scipy import stats as _stats

        return getattr(_stats, name)


stats = _LazyStats()


def xlogy(x, y):
    from scipy.special import xlogy as _xlogy

    return _xlogy(x, y)

LEVELS = (0.95, 0.99, 0.999)
TRADING_DAYS = 252
BACKTEST_DAYS = 250
MIN_OBS = 500  # two trading years: EGARCH needs a long sample to estimate four variance parameters
# volatility classes (annualised): our assumption, the dissertation names the classes but not the cut-offs
VOL_CLASS = ((0.20, "averse"), (0.35, "neutral"), (math.inf, "seeking"))


def log_returns(prices: np.ndarray) -> np.ndarray:
    p = np.asarray(prices, dtype=float)
    return np.diff(np.log(p))


def rolling_vol(r: np.ndarray, window: int = TRADING_DAYS) -> np.ndarray:
    """Annualised rolling standard deviation (ddof=1); NaN until the window is full."""
    r = np.asarray(r, dtype=float)
    out = np.full(r.shape, np.nan)
    if len(r) < window:
        return out
    c1 = np.concatenate([[0.0], np.cumsum(r)])
    c2 = np.concatenate([[0.0], np.cumsum(r * r)])
    s1 = c1[window:] - c1[:-window]
    s2 = c2[window:] - c2[:-window]
    var = (s2 - s1 * s1 / window) / (window - 1)
    out[window - 1:] = np.sqrt(np.maximum(var, 0.0) * TRADING_DAYS)
    return out


def parametric_var(r: np.ndarray, level: float) -> float:
    """Normal VaR from the sample mean and standard deviation (ddof=1)."""
    mu, sd = float(np.mean(r)), float(np.std(r, ddof=1))
    return -(mu + sd * stats.norm.ppf(1 - level))


def t_quantile(level: float, nu: float) -> float:
    """Quantile of a Student-t scaled to unit variance (needs nu > 2)."""
    return float(stats.t.ppf(1 - level, nu) * math.sqrt((nu - 2) / nu))


def kupiec(exceed: int, n: int, level: float) -> dict:
    """Kupiec (1995) proportion-of-failures test. H0: exceedance rate = 1 − level."""
    p = 1 - level
    phat = exceed / n
    ll0 = xlogy(n - exceed, 1 - p) + xlogy(exceed, p)
    ll1 = xlogy(n - exceed, 1 - phat) + xlogy(exceed, phat)
    lr = float(-2 * (ll0 - ll1))
    return {"lr": lr, "p_value": float(stats.chi2.sf(lr, 1)), "expected": n * p, "observed": exceed}


def christoffersen(hits: np.ndarray, level: float) -> dict:
    """Christoffersen (1998): independence of exceedances (LR_ind, df 1) and conditional coverage (LR_cc, df 2)."""
    h = np.asarray(hits, dtype=int)
    a, b = h[:-1], h[1:]
    n00 = int(np.sum((a == 0) & (b == 0)))
    n01 = int(np.sum((a == 0) & (b == 1)))
    n10 = int(np.sum((a == 1) & (b == 0)))
    n11 = int(np.sum((a == 1) & (b == 1)))
    pi0 = n01 / (n00 + n01) if n00 + n01 else 0.0
    pi1 = n11 / (n10 + n11) if n10 + n11 else 0.0
    pi = (n01 + n11) / (n00 + n01 + n10 + n11)
    l_null = xlogy(n00 + n10, 1 - pi) + xlogy(n01 + n11, pi)
    l_alt = xlogy(n00, 1 - pi0) + xlogy(n01, pi0) + xlogy(n10, 1 - pi1) + xlogy(n11, pi1)
    lr_ind = float(-2 * (l_null - l_alt))
    lr_cc = lr_ind + kupiec(int(h.sum()), len(h), level)["lr"]
    return {"lr_ind": lr_ind, "p_ind": float(stats.chi2.sf(lr_ind, 1)), "lr_cc": lr_cc,
            "p_cc": float(stats.chi2.sf(lr_cc, 2)), "transitions": {"n00": n00, "n01": n01, "n10": n10, "n11": n11}}


def max_drawdown(prices: np.ndarray) -> float:
    p = np.asarray(prices, dtype=float)
    peak = np.maximum.accumulate(p)
    return float(np.max(1 - p / peak))


def performance(prices: np.ndarray, risk_free: float = 0.0) -> dict:
    """Annualised return (geometric), volatility, Sharpe and Sortino ratios, maximum drawdown."""
    r = log_returns(prices)
    ann_ret = math.exp(float(np.mean(r)) * TRADING_DAYS) - 1
    ann_vol = float(np.std(r, ddof=1)) * math.sqrt(TRADING_DAYS)
    downside = math.sqrt(float(np.mean(np.minimum(r, 0.0) ** 2))) * math.sqrt(TRADING_DAYS)
    return {"annual_return": ann_ret, "annual_volatility": ann_vol,
            "sharpe": (ann_ret - risk_free) / ann_vol if ann_vol else None,
            "sortino": (ann_ret - risk_free) / downside if downside else None,
            "max_drawdown": max_drawdown(prices), "risk_free": risk_free,
            "daily_mean": float(np.mean(r)), "daily_sd": float(np.std(r, ddof=1))}


def vol_class(annual_vol: float) -> str:
    return next(c for lim, c in VOL_CLASS if annual_vol <= lim)


def egarch_fit(r: np.ndarray):
    """Fit EGARCH(1,1,1), constant mean, Student-t; returns are scaled to percent for numerical stability."""
    from arch import arch_model

    model = arch_model(np.asarray(r) * 100, mean="Constant", vol="EGARCH", p=1, o=1, q=1, dist="t", rescale=False)
    return model, model.fit(disp="off", show_warning=False)


def egarch_var(r: np.ndarray) -> dict:
    """One-day-ahead EGARCH VaR at the three levels, plus the parameters and the backtest."""
    r = np.asarray(r, dtype=float)
    _, res = egarch_fit(r)
    pr = res.params
    mu, nu = float(pr["mu"]), float(pr["nu"])
    sigma = float(math.sqrt(res.forecast(horizon=1, reindex=False).variance.values[-1, 0]))
    var = {f"{lv:g}": -(mu + sigma * t_quantile(lv, nu)) / 100 for lv in LEVELS}
    return {"var": var, "sigma_next": sigma / 100,
            "params": {"mu": mu / 100, "omega": float(pr["omega"]), "alpha": float(pr["alpha[1]"]),
                       "gamma": float(pr["gamma[1]"]), "beta": float(pr["beta[1]"]), "nu": nu},
            "leverage_effect": float(pr["gamma[1]"]) < 0, "converged": int(res.convergence_flag) == 0}


def backtest(r: np.ndarray, days: int = BACKTEST_DAYS) -> dict:
    """Out-of-sample backtest: EGARCH parameters from the sample before the window, then fixed while the
    conditional volatility is filtered through the window (σ_t uses information up to t−1). The parametric
    comparison uses a rolling 250-day normal VaR."""
    from arch import arch_model

    r = np.asarray(r, dtype=float)
    n = len(r)
    est = r[: n - days]
    _, res = egarch_fit(est)
    full = arch_model(r * 100, mean="Constant", vol="EGARCH", p=1, o=1, q=1, dist="t", rescale=False)
    fixed = full.fix(res.params.values)
    sig = np.asarray(fixed.conditional_volatility)[n - days:] / 100
    mu, nu = float(res.params["mu"]) / 100, float(res.params["nu"])
    window = r[n - days:]
    out = {"days": days, "levels": {}}
    series_var99, series_par99 = [], []
    for lv in LEVELS:
        eg = -(mu + sig * t_quantile(lv, nu))
        par = np.array([parametric_var(r[n - days + i - 250: n - days + i], lv) for i in range(days)])
        hits_eg = (window < -eg).astype(int)
        hits_par = (window < -par).astype(int)
        out["levels"][f"{lv:g}"] = {
            "expected": days * (1 - lv),
            "egarch": {"exceedances": int(hits_eg.sum()), "kupiec": kupiec(int(hits_eg.sum()), days, lv),
                       "christoffersen": christoffersen(hits_eg, lv)},
            "parametric": {"exceedances": int(hits_par.sum()), "kupiec": kupiec(int(hits_par.sum()), days, lv)},
        }
        if lv == 0.99:
            series_var99, series_par99 = eg, par
    return {**out, "var99_egarch": series_var99, "var99_parametric": series_par99, "returns": window}


def analyse(dates: list[date], prices: list[float], volumes: list[float | None] | None = None,
            risk_free: float = 0.0) -> dict:
    """Full risk block for one price series (oldest first). Returns {'available': False, 'reason': …} if too short."""
    if len(prices) < MIN_OBS + 1:
        return {"available": False, "reason": tl(f"needs at least {MIN_OBS + 1} daily prices, found {len(prices)}",
                                                 f"braucht mindestens {MIN_OBS + 1} Tageskurse, gefunden {len(prices)}")}
    p = np.asarray(prices, dtype=float)
    r = log_returns(p)
    rv = rolling_vol(r)
    perf = performance(p, risk_free)
    one_year = performance(p[-TRADING_DAYS - 1:], risk_free)
    try:
        eg = egarch_var(r)
        bt = backtest(r)
    except Exception as e:  # noqa: BLE001 - optimiser failures are reported, never raised to the user
        return {"available": False, "reason": tl(f"EGARCH estimation failed: {e}", f"EGARCH-Schätzung fehlgeschlagen: {e}")}
    vol_cv = None
    if volumes:
        v = np.asarray([x for x in volumes[-TRADING_DAYS:] if x], dtype=float)
        if len(v) > 50 and v.mean() > 0:
            vol_cv = float(v.std(ddof=1) / v.mean())
    bt_dates = dates[-BACKTEST_DAYS:]
    current_vol = float(rv[-1])
    return {
        "available": True,
        "observations": len(r), "from": dates[0].isoformat(), "to": dates[-1].isoformat(),
        "volatility": {"annual_rolling_252": current_vol, "class": vol_class(current_vol),
                       "series": [{"date": dates[i + 1].isoformat(), "value": float(rv[i])}
                                  for i in range(TRADING_DAYS - 1, len(rv), 5)]},
        "volume_cv_252": vol_cv,
        "performance": {"full": perf, "one_year": one_year},
        "egarch": eg,
        "parametric_var": {f"{lv:g}": parametric_var(r[-250:], lv) for lv in LEVELS},
        "backtest": {
            "days": bt["days"], "levels": bt["levels"],
            "series": [{"date": d.isoformat(), "return": float(x), "var99_egarch": float(e), "var99_parametric": float(q),
                        "exceed": bool(x < -e)}
                       for d, x, e, q in zip(bt_dates, bt["returns"], bt["var99_egarch"], bt["var99_parametric"])],
        },
    }


def load_prices(conn, company_id: str, years: int = 10) -> tuple[list[date], list[float], list[float | None], str | None]:
    """Daily adjusted closes of the provider with the most rows (up to `years` years, oldest first)."""
    prov = conn.execute(
        "select provider, max(currency) as currency from price_bars where company_id = %s group by provider order by count(*) desc limit 1",
        (company_id,)).fetchone()
    if not prov:
        return [], [], [], None
    rows = conn.execute(
        """select date, coalesce(adj_close, close) as p, volume from price_bars
           where company_id = %s and provider = %s and date >= current_date - make_interval(years => %s)
             and coalesce(adj_close, close) > 0 order by date""",
        (company_id, prov["provider"], years)).fetchall()
    return [x["date"] for x in rows], [float(x["p"]) for x in rows], [x["volume"] for x in rows], prov["currency"]
