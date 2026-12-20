"""Basiszinssatz (base rate) for German valuations from the Deutsche Bundesbank yield curve (IDW S 1 Tz. 116-117).

Method (as commonly applied following the IDW FAUB):
  1. Daily Svensson parameters (beta0..beta3, tau1, tau2) of the yield curve for listed German federal securities,
     Deutsche Bundesbank time series BBSIS.D.I.ZST.{B0,B1,B2,B3,T1,T2}.EUR.S1311.B.A604._Z.R.A.A._Z._Z.A
     (open data, https://api.statistiken.bundesbank.de).
  2. Zero-coupon spot rate for maturity T (in years), continuously compounded, in percent:
       z(T) = b0 + b1 * f1 + b2 * (f1 - e1) + b3 * (f2 - e2)
       with f_i = (1 - exp(-T/tau_i)) / (T/tau_i), e_i = exp(-T/tau_i).
     Annually compounded: r(T) = exp(z(T)/100) - 1.
  3. Average the parameters' resulting spot rates over the three months before the valuation date (smooths daily noise).
  4. Uniform (present-value equivalent) rate i: the single rate that gives the same present value as the full curve
     for an infinite cash-flow stream growing at g (default 0): sum_t (1+g)^(t-1)/(1+r_t)^t = 1/(i-g).
     Spot rates are taken from the curve up to `horizon` years (default 120; the Svensson curve converges to b0),
     the rate at the horizon is held constant afterwards.
  5. Round to 1/4 percentage point (to 0.1 pp when the unrounded rate is below 1%; FAUB practice since 2016 —
     an assumption to verify for the valuation date).
"""
from __future__ import annotations

import csv
import io
import json
import math
import time
from datetime import date, timedelta
from pathlib import Path

import httpx

from app.i18n import tl

SERIES = "BBSIS/D.I.ZST..EUR.S1311.B.A604._Z.R.A.A._Z._Z.A"
API = "https://api.statistiken.bundesbank.de/rest/data/" + SERIES
SOURCE = ("Deutsche Bundesbank, yield curve for listed Federal securities, Svensson parameters "
          "(BBSIS.D.I.ZST.*.EUR.S1311.B.A604._Z.R.A.A._Z._Z.A), daily")
SOURCE_DE = ("Deutsche Bundesbank, Zinsstruktur am Markt für börsennotierte Bundeswertpapiere, Svensson-Parameter "
             "(BBSIS.D.I.ZST.*.EUR.S1311.B.A604._Z.R.A.A._Z._Z.A), täglich")
CACHE = Path(__file__).resolve().parents[2] / "data" / "reference" / "bundesbank_svensson.json"
UA = "opencompanyfacts/0.1 (open-source research project)"
PARAM_KEYS = {"B0": "b0", "B1": "b1", "B2": "b2", "B3": "b3", "T1": "tau1", "T2": "tau2"}


def spot_rate(t: float, p: dict) -> float:
    """Continuously compounded zero rate in percent for maturity t (years)."""
    x1, x2 = t / p["tau1"], t / p["tau2"]
    e1, e2 = math.exp(-x1), math.exp(-x2)
    f1, f2 = (1 - e1) / x1, (1 - e2) / x2
    return p["b0"] + p["b1"] * f1 + p["b2"] * (f1 - e1) + p["b3"] * (f2 - e2)


def annual_spot(t: float, p: dict) -> float:
    return math.exp(spot_rate(t, p) / 100) - 1


def uniform_rate(spots: list[float], growth: float = 0.0) -> float:
    """Present-value-equivalent flat rate for spot rates r_1..r_H (annual, decimals), the last held constant after H."""
    h = len(spots)
    pv = sum((1 + growth) ** (t - 1) / (1 + r) ** t for t, r in enumerate(spots, start=1))
    r_h = spots[-1]
    if r_h <= growth:
        raise ValueError(tl("long-end spot rate must exceed the growth rate", "der langfristige Kassazins muss die Wachstumsrate übersteigen"))
    # tail after H: sum_{t>H} (1+g)^(t-1)/(1+r_h)^t = (1+g)^H / (1+r_h)^H / (r_h - g)
    pv += (1 + growth) ** h / (1 + r_h) ** h / (r_h - growth)
    # solve 1/(i-g) = pv  ->  i = g + 1/pv
    return growth + 1 / pv


def round_base_rate(x: float) -> float:
    step = 0.001 if x < 0.01 else 0.0025
    return round(round(x / step) * step, 6)


def base_rate(param_days: list[dict], growth: float = 0.0, horizon: int = 120) -> dict:
    """param_days: list of {date, b0..tau2}. Spot rates per maturity are averaged over the days, then flattened."""
    if not param_days:
        raise ValueError("no Svensson parameters")
    avg_spots = [sum(annual_spot(t, p) for p in param_days) / len(param_days) for t in range(1, horizon + 1)]
    raw = uniform_rate(avg_spots, growth)
    dates = sorted(p["date"] for p in param_days)
    return {"unrounded": raw, "rounded": round_base_rate(raw), "days": len(param_days), "from": dates[0], "to": dates[-1],
            "growth": growth, "horizon_years": horizon,
            "spot_1y": avg_spots[0], "spot_10y": avg_spots[9], "spot_30y": avg_spots[29],
            "rounding": tl("0.1 pp (rate below 1%)", "0,1 Pp. (Zins unter 1 %)") if raw < 0.01 else tl("1/4 pp", "1/4 Pp."),
            "source": tl(SOURCE, SOURCE_DE)}


def _fetch(start: date, end: date) -> list[dict]:
    r = httpx.get(API, params={"startPeriod": start.isoformat(), "endPeriod": end.isoformat()},
                  headers={"Accept": "text/csv", "User-Agent": UA}, timeout=60)
    r.raise_for_status()
    by_day: dict[str, dict] = {}
    for row in csv.DictReader(io.StringIO(r.text.lstrip("﻿")), delimiter=";"):
        sid = row.get("BBK_ID") or ""
        key = sid.split(".")[4] if sid.count(".") > 4 else None
        val = (row.get("OBS_VALUE") or "").replace(",", ".")
        if key not in PARAM_KEYS or not val or val == ".":
            continue
        by_day.setdefault(row["TIME_PERIOD"], {"date": row["TIME_PERIOD"]})[PARAM_KEYS[key]] = float(val)
    return [d for d in by_day.values() if all(k in d for k in PARAM_KEYS.values())]


def load_params(valuation_date: date | None = None, months: int = 3) -> list[dict]:
    """Svensson parameters for the `months` before the valuation date (cached for 24 h per date window)."""
    end = valuation_date or date.today()
    start = end - timedelta(days=round(months * 30.5))
    key = f"{start.isoformat()}_{end.isoformat()}"
    cache = {}
    if CACHE.exists():
        try:
            cache = json.loads(CACHE.read_text())
        except ValueError:
            cache = {}
    hit = cache.get(key)
    if hit and (valuation_date or time.time() - hit["ts"] < 24 * 3600):
        return hit["days"]
    try:
        days = _fetch(start, end)
    except httpx.HTTPError:
        if hit:
            return hit["days"]
        raise
    cache[key] = {"ts": time.time(), "days": days}
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(dict(list(cache.items())[-20:])))
    return days
