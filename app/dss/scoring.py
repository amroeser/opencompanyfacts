"""Scoring layer (Röser 2026, section 3.2.3): one score per category k in [0, 100], weighted total.

S_total = Σ_k w_k · S_k with Σ w_k = 1; weights depend on the risk profile P. Categories without data are left
out and the remaining weights are rescaled to sum to 1 (the response lists what was left out).
Every score reads "higher = more favourable for a cautious investor"; for the risk category that means lower risk.

The dissertation names the six categories and the weighted-sum rule but does not publish the criteria and
weights, so the ones below are Open Company Facts' documented choices (docs/methods/decision-support.md, assumption A-DSS).
Criteria map linearly between two anchors and are clipped to [0, 100] (`lin`).
"""
from __future__ import annotations

from app.dss.profile import PROFILES
from app.i18n import pick, tl

# names of the profiles and categories in German text (the English text uses the keys themselves)
PROFILE_DE = {"averse": "risikoscheu", "neutral": "risikoneutral", "seeking": "risikofreudig"}
CATEGORY_DE = {"fundamentals": "Fundamentaldaten", "risk": "Risiko", "performance": "Wertentwicklung",
               "hedging": "Absicherung", "sentiment": "Stimmung", "esg": "ESG"}

CATEGORIES = ("fundamentals", "risk", "performance", "hedging", "sentiment", "esg")
WEIGHTS = {
    "averse": {"fundamentals": 0.25, "risk": 0.30, "performance": 0.10, "hedging": 0.15, "sentiment": 0.05, "esg": 0.15},
    "neutral": {"fundamentals": 0.25, "risk": 0.20, "performance": 0.20, "hedging": 0.15, "sentiment": 0.10, "esg": 0.10},
    "seeking": {"fundamentals": 0.25, "risk": 0.10, "performance": 0.30, "hedging": 0.10, "sentiment": 0.15, "esg": 0.10},
}
BANDS = ((70, "strong"), (50, "moderate"), (0, "weak"))


def lin(x: float | None, at0: float, at100: float) -> float | None:
    """Linear map: x = at0 gives 0, x = at100 gives 100, clipped. Works for falling scales (at0 > at100)."""
    if x is None:
        return None
    v = (x - at0) / (at100 - at0) * 100
    return max(0.0, min(100.0, v))


def _crit(name, value, points, weight) -> dict:
    """A criterion: `name` stays the English key, `label` is the name in the request's language."""
    return {"name": name[0] if isinstance(name, tuple) else name, "label": pick(name), "value": value,
            "points": None if points is None else round(points, 1), "weight": weight}


def combine(parts: list[tuple[str | tuple[str, str], float | None, float | None, float]]) -> dict | None:
    """parts: (criterion as (English, German), raw value, points 0-100 or None, weight). Missing points are reweighted."""
    have = [(n, v, p, w) for n, v, p, w in parts if p is not None]
    if not have:
        return None
    tw = sum(w for *_, w in have)
    score = sum(p * w for _, _, p, w in have) / tw
    return {"score": round(score, 1),
            "criteria": [_crit(n, v, p, w) for n, v, p, w in parts]}


def fundamentals(scores: dict) -> dict | None:
    """scores: {'quality': {value}, 'piotroski': {value}, 'altman': {zone}, 'beneish': {zone}} (latest fiscal year)."""
    q = (scores.get("quality") or {}).get("value")
    f = (scores.get("piotroski") or {}).get("value")
    z = (scores.get("altman") or {}).get("zone")
    out = combine([
        (("quality score (0-100)", "Qualitätsscore (0-100)"), q, q, 0.5),
        (("Piotroski F-score (0-9)", "Piotroski-F-Score (0-9)"), f, None if f is None else f / 9 * 100, 0.3),
        (("Altman Z zone", "Altman-Z-Zone"), z, {"safe": 100.0, "grey": 50.0, "distress": 0.0}.get(z), 0.2),
    ])
    if out and (scores.get("beneish") or {}).get("zone") == "possible manipulator":
        out["score"] = max(0.0, out["score"] - 15)
        out["criteria"].append(_crit(("Beneish M-score flag (−15)", "Beneish-M-Score-Warnung (−15)"), "possible manipulator", -15, None))
    return out


def risk(r: dict) -> dict | None:
    if not r.get("available"):
        return None
    vol = r["volatility"]["annual_rolling_252"]
    var99 = r["egarch"]["var"]["0.99"]
    mdd = r["performance"]["full"]["max_drawdown"]
    out = combine([
        (("annualised volatility (252 days)", "annualisierte Volatilität (252 Tage)"), vol, lin(vol, 0.60, 0.15), 1 / 3),
        (("EGARCH 1-day VaR 99%", "EGARCH-1-Tages-VaR 99 %"), var99, lin(var99, 0.08, 0.02), 1 / 3),
        (("maximum drawdown", "maximaler Kursrückgang"), mdd, lin(mdd, 0.70, 0.20), 1 / 3),
    ])
    kp = r["backtest"]["levels"]["0.99"]["egarch"]["kupiec"]["p_value"]
    if out and kp < 0.05:
        out["score"] = max(0.0, out["score"] - 10)
        out["criteria"].append(_crit(("VaR backtest rejected at 5% (−10)", "VaR-Backtest auf 5-%-Niveau abgelehnt (−10)"), kp, -10, None))
    return out


def performance(r: dict) -> dict | None:
    if not r.get("available"):
        return None
    full, one = r["performance"]["full"], r["performance"]["one_year"]
    return combine([
        (("Sharpe ratio (full period)", "Sharpe-Ratio (gesamter Zeitraum)"), full["sharpe"], lin(full["sharpe"], -0.5, 1.5), 0.5),
        (("Sortino ratio (full period)", "Sortino-Ratio (gesamter Zeitraum)"), full["sortino"], lin(full["sortino"], -0.5, 2.0), 0.25),
        (("return, last 12 months", "Rendite der letzten 12 Monate"), one["annual_return"], lin(one["annual_return"], -0.30, 0.30), 0.25),
    ])


def hedging(h: dict) -> dict | None:
    reg = h.get("regression") or {}
    if not reg.get("available"):
        return None
    flagged = [k for k, v in reg["flags"].items() if v]
    pts = max(0.0, 100.0 - 30.0 * len(flagged))
    return {"score": pts, "criteria": [
        _crit(("factors with a significant link to the share price (−30 each)",
               "Faktoren mit signifikantem Zusammenhang zum Aktienkurs (je −30)"), flagged, pts, 1.0)]}


def sentiment(s: dict) -> dict | None:
    c = s.get("combined") or {}
    if not c.get("n"):
        return None
    out = combine([(("recency-weighted 7-day sentiment (−1..1)", "nach Aktualität gewichtete 7-Tage-Stimmung (−1..1)"),
                     c["score"], 50 + 50 * c["score"], 1.0)])
    if out and c["n"] < 3:
        out["note"] = tl(f"only {c['n']} item(s) in the window: low confidence",
                         f"nur {c['n']} Meldung(en) im Zeitraum: geringe Verlässlichkeit")
    return out


CORE_ESG = ("ghg_scope1", "ghg_scope2_market", "ghg_scope2_location", "ghg_scope3", "energy_total",
            "energy_renewable_share", "recordable_injury_rate", "women_top_management")


def esg(values: list[dict]) -> dict | None:
    """values: [{code, fiscal_year, value}] from esg_values. Coverage, GHG trend and renewable energy share."""
    if not values:
        return None
    codes = {v["code"] for v in values}
    coverage = len(codes & set(CORE_ESG)) / len(CORE_ESG)
    ghg: dict[int, float] = {}
    for v in values:
        if v["code"] in ("ghg_scope1", "ghg_scope2_market") and v["value"] is not None:
            ghg[v["fiscal_year"]] = ghg.get(v["fiscal_year"], 0.0) + float(v["value"])
    years = sorted(ghg)
    trend = None if len(years) < 2 else (ghg[years[-1]] - ghg[years[-2]]) / ghg[years[-2]] if ghg[years[-2]] else None
    ren = next((float(v["value"]) for v in sorted(values, key=lambda x: -x["fiscal_year"])
                if v["code"] == "energy_renewable_share" and v["value"] is not None), None)
    return combine([
        (("share of core ESG metrics reported", "Anteil der berichteten ESG-Kernkennzahlen"), coverage, coverage * 100, 0.4),
        (("change in scope 1+2 emissions, latest year", "Veränderung der Scope-1+2-Emissionen, letztes Jahr"), trend,
         lin(trend, 0.10, -0.10), 0.4),
        (("renewable share of energy use (%)", "Anteil erneuerbarer Energie am Energieverbrauch (%)"), ren, ren, 0.2),
    ])


def band(total: float) -> str:
    return next(b for lim, b in BANDS if total >= lim)


def total(categories: dict[str, dict | None], profile: str) -> dict:
    if profile not in PROFILES:
        raise ValueError("profile must be averse, neutral or seeking")
    w = WEIGHTS[profile]
    have = {k: v for k, v in categories.items() if v is not None}
    missing = [k for k in CATEGORIES if k not in have]
    if not have:
        return {"score": None, "band": None, "weights": {}, "missing": missing}
    tw = sum(w[k] for k in have)
    eff = {k: w[k] / tw for k in have}
    s = sum(eff[k] * have[k]["score"] for k in have)
    return {"score": round(s, 1), "band": band(s), "weights": {k: round(v, 4) for k, v in eff.items()},
            "nominal_weights": w, "missing": missing,
            "note": tl(f"left out for lack of data: {', '.join(missing)}; weights rescaled",
                       f"mangels Daten nicht berücksichtigt: {', '.join(CATEGORY_DE[k] for k in missing)}; Gewichte neu skaliert")
            if missing else None}


def risk_fit(company_class: str | None, profile: str) -> dict:
    """Does the share's volatility class fit profile P? Fits when the class is not riskier than P."""
    if company_class is None:
        return {"fits": None, "text": tl("Without share prices the risk class cannot be determined.",
                                         "Ohne Aktienkurse lässt sich die Risikoklasse nicht bestimmen.")}
    fits = PROFILES.index(company_class) <= PROFILES.index(profile)
    return {"fits": fits, "company_class": company_class, "profile": profile,
            "text": (tl(f"The share's volatility class ({company_class}) is within the {profile} profile.",
                        f"Die Volatilitätsklasse der Aktie ({PROFILE_DE[company_class]}) liegt innerhalb des Profils "
                        f"{PROFILE_DE[profile]}.") if fits else
                     tl(f"The share's volatility class ({company_class}) is riskier than the {profile} profile allows.",
                        f"Die Volatilitätsklasse der Aktie ({PROFILE_DE[company_class]}) ist riskanter, als das Profil "
                        f"{PROFILE_DE[profile]} zulässt."))}
