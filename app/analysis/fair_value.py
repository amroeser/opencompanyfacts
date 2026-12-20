"""Point-in-time fair value history and reverse DCF.

Fair value history
------------------
For every fiscal year Y with reported revenue, the valuation is redone *as it could have been done on the day
the annual report for Y was published* (``known_at``):

  - figures: only values whose source filing was released on or before ``known_at``; when a value was later
    restated, the version known at that date is used (all rows of ``financial_values`` incl. superseded ones);
  - risk-free rate: the official 10-year rate observed on ``known_at`` (ECB AAA curve for EUR, U.S. Treasury
    par curve for USD; ``reference.risk_free_at``);
  - everything else: the same default rules as today's DCF (``loaders.build_inputs``) with base year Y.
    The equity risk premium and industry beta are today's Damodaran values (historical archives are not wired;
    stated in every response).

Optional overrides (terminal growth, target margin, WACC, forecast years) are applied to every point, so a
student can see how one assumption would have changed the whole history.

Reverse DCF
-----------
Given a price per share (or a market capitalisation), solve the DCF for the assumption that justifies it, keeping
all other inputs fixed: the starting revenue growth (fading to terminal growth as in the model) or the target
EBIT margin. Solved by bisection on a bounded interval; if the price lies outside what the interval can produce,
the bound is returned with an explanation instead of an invented number.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import replace
from datetime import date, datetime, timedelta

from app.analysis import cashflow as cf
from app.analysis import dcf
from app.analysis import loaders
from app.analysis import reference as ref
from app.i18n import lang, tl


def _pc(x: float, d: int = 1) -> str:
    """A percentage in text, in the request's language (12.5% / 12,5 %)."""
    return f"{x:.{d}%}" if lang() != "de" else f"{x * 100:.{d}f} %".replace(".", ",")

FALLBACK_DELAY_DAYS = 120  # filing date unknown: assume the report was public ~4 months after period end
MAX_REPORT_LAG_DAYS = 400  # a year first published later than this after its period end came only as a comparative


def load_all_versions(conn, cid: str) -> tuple[list[dict], str | None]:
    """Every annual value ever recorded for the company (current and superseded), with the release date of its filing."""
    rows = conn.execute(
        """select fv.line_item_code, fv.fiscal_year, fv.value::float8 as value, fv.currency, fv.method, fv.source_page,
                  fv.period_end, fv.known_from, fv.source_filing_id::text, f.title as filing_title,
                  f.released_at,
                  case when x.id is not null then x.taxonomy || ':' || x.concept end as concept
           from financial_values fv
           left join filings f on f.id = fv.source_filing_id
           left join xbrl_facts x on x.id = fv.source_fact_id
           where fv.company_id = %s and fv.fiscal_period = 'FY'
             -- a SEC value of another accounting basis (app.basis), a figure withheld as implausible (app.plausible)
             and not (fv.qc_flags && array['other_basis', 'implausible']::text[])
             -- a superseded PDF value counts only while the last reading of its report still prints it: a value of a wrong
             -- page or column is no earlier version of the figure
             and (fv.known_to is null or fv.method <> 'pdf_table' or exists (
                   select 1 from statement_roles r join statement_lines l on l.role_id = r.id
                   where r.filing_id = fv.source_filing_id and r.source = 'pdf' and l.line_item_code = fv.line_item_code
                     and abs((l."values" ->> (fv.fiscal_year || '-FY'))::numeric) = abs(fv.value)))""", (cid,)).fetchall()
    out, currencies = [], Counter()
    for r in rows:
        rel = r["released_at"]
        public = rel.date() if isinstance(rel, datetime) else (
            r["period_end"] + timedelta(days=FALLBACK_DELAY_DAYS) if r["period_end"] else None)
        out.append({**r, "public_on": public, "public_estimated": rel is None})
        if r["currency"] and r["currency"].strip() not in ("", "N/A"):
            currencies[r["currency"].strip()] += 1
    return out, (currencies.most_common(1)[0][0] if currencies else None)


def series_as_of(versions: list[dict], known_at: date) -> cf.Series:
    """The figures a reader could have seen on `known_at`: latest published version per line item and year."""
    best: dict[tuple[str, int], dict] = {}
    for v in versions:
        if v["public_on"] is None or v["public_on"] > known_at:
            continue
        k = (v["line_item_code"], v["fiscal_year"])
        cur = best.get(k)
        if cur is None or (v["public_on"], v["known_from"]) > (cur["public_on"], cur["known_from"]):
            best[k] = v
    series: cf.Series = {}
    for (code, year), v in best.items():
        series.setdefault(code, {})[year] = {"value": v["value"], "method": v["method"], "page": v["source_page"],
                                             "source_filing_id": v["source_filing_id"], "filing_title": v["filing_title"],
                                             "concept": v["concept"]}
    return loaders.fill_shares(series)


def report_dates(versions: list[dict]) -> dict[int, dict]:
    """Fiscal year -> first publication of its revenue figure (the annual report that made the year known)."""
    out: dict[int, dict] = {}
    for v in versions:
        if v["line_item_code"] != "revenue" or v["public_on"] is None:
            continue
        y = v["fiscal_year"]
        if y not in out or v["public_on"] < out[y]["public_on"]:
            out[y] = {"public_on": v["public_on"], "estimated": v["public_estimated"], "period_end": v["period_end"],
                      "filing": {"id": v["source_filing_id"], "title": v["filing_title"],
                                 "released_at": v["released_at"].isoformat() if v["released_at"] else None}}
    return out


def _metric_value(r: dict, metric: str) -> float | None:
    return r.get(metric)


def history(company: dict, versions: list[dict], currency: str | None, overrides: dict | None = None,
            max_points: int = 10) -> dict:
    """Point-in-time DCF per fiscal year (oldest first), bear / base / bull, with inputs and sources."""
    o = {k: v for k, v in (overrides or {}).items() if v is not None}
    from app.analysis import suitability
    if why := suitability.not_applicable(company, {v["line_item_code"]: 1 for v in versions}):
        return {"metric": None, "currency": currency, "overrides": o, "points": [], "splits": [], "not_applicable": why,
                "method": {"summary": why, "doc": "docs/methods/analysis.md#fair-value"}}
    dates = report_dates(versions)
    years = sorted(dates)[-max_points:]
    points, metrics = [], Counter()
    for y in years:
        known_at = dates[y]["public_on"]
        series = series_as_of(versions, known_at)
        if cf.val(series, "revenue", y) is None:
            continue
        rf = ref.risk_free_at(currency or "EUR", known_at)
        pe = dates[y].get("period_end")
        backfilled = bool(pe and (known_at - pe).days > MAX_REPORT_LAG_DAYS)
        point = {"fiscal_year": y, "date": known_at.isoformat(), "date_estimated": dates[y]["estimated"],
                 "backfilled": backfilled,
                 "filing": dates[y]["filing"],
                 "risk_free": {"value": rf.get("value"), "as_of": rf.get("as_of"), "basis": rf.get("label"),
                               "url": rf.get("url"), **({"note": rf["note"]} if rf.get("note") else {})}}
        try:
            inp, assumptions, notes = loaders.build_inputs(
                series, currency, company, {**o, "base_year": y, "risk_free": rf.get("value")})
            val = dcf.valuation(inp)
        except (LookupError, ValueError) as e:
            point["error"] = str(e)
            points.append(point)
            continue
        metric = val["metric"]
        metrics[metric] += 1
        sc = val["scenarios"]
        point.update({
            "metric": metric,
            "base": _metric_value(val["base"], metric),
            "bear": sc["bear"].get(metric) if "error" not in sc["bear"] else None,
            "bull": sc["bull"].get(metric) if "error" not in sc["bull"] else None,
            "enterprise_value": val["base"]["enterprise_value"],
            "equity_value": val["base"]["equity_value"],
            "per_share": val["base"]["per_share"],
            "inputs": {"growth_start": inp.growth_start, "margin_start": inp.margin_start, "margin_target": inp.margin_target,
                       "terminal_growth": inp.terminal_growth, "wacc": val["wacc"], "tax_rate": inp.tax_rate,
                       "years": inp.years},
            "shares": {"value": inp.shares, "source": assumptions.get("shares")},
            "net_debt": inp.net_debt,
            "notes": [n for n in notes if "Market capitalisation" not in n],
        })
        points.append(point)
    metric = metrics.most_common(1)[0][0] if metrics else None
    if metric == "per_share":
        _split_adjust(points)
    # keep the series comparable: a point valued on a different basis is reported but not plotted
    for p in points:
        if p.get("backfilled"):
            p["plotted"] = False
            p.setdefault("notes", []).append(
                tl("This year is known here only as a comparative figure in a later report, so it is not a point-in-time value: shown in the table only.",
                   "Dieses Jahr ist hier nur als Vorjahreszahl eines späteren Berichts bekannt und daher kein Wert zum "
                   "damaligen Zeitpunkt: nur in der Tabelle gezeigt."))
        elif "metric" in p and p["metric"] != metric:
            p["plotted"] = False
            names = {"per_share": "Wert je Aktie", "equity_value": "Eigenkapitalwert", "enterprise_value": "Unternehmenswert"}
            p.setdefault("notes", []).append(tl(
                f"Valued as {p['metric'].replace('_', ' ')}, not {metric.replace('_', ' ')}: shown in the table only.",
                f"Bewertet als {names.get(p['metric'], p['metric'])}, nicht als {names.get(metric, metric)}: nur in der "
                "Tabelle gezeigt."))
        else:
            p["plotted"] = "error" not in p
    return {
        "metric": metric, "currency": currency, "overrides": o, "points": points,
        "splits": detect_splits(points) if metric == "per_share" else [],
        "method": {
            "summary": tl("Each point repeats the DCF with only the figures published by that date and the risk-free rate of that day.",
                          "Jeder Punkt wiederholt den DCF nur mit den bis zu diesem Datum veröffentlichten Zahlen und dem "
                          "risikolosen Zins dieses Tages."),
            "figures": tl("latest version of each value whose filing was released on or before the point's date",
                          "jeweils die letzte Fassung jedes Werts, deren Bericht bis zum Datum des Punkts veröffentlicht war"),
            "risk_free": tl("ECB euro area AAA 10-year spot rate (EUR) or U.S. Treasury 10-year par yield (USD) on that date",
                            "10-jähriger AAA-Kassazins des Euroraums der EZB (EUR) oder 10-jährige Par-Rendite von "
                            "US-Staatsanleihen (USD) an diesem Tag"),
            "held_constant": tl("equity risk premium and industry beta: today's Damodaran values (historical archives not wired)",
                                "Marktrisikoprämie und Branchen-Beta: heutige Werte von Damodaran (historische Archive "
                                "nicht angebunden)"),
            "doc": "docs/methods/analysis.md#fair-value",
        },
    }


SPLIT_RATIOS = (1.5, 2, 3, 4, 5, 7, 8, 10, 15, 20, 1 / 2, 1 / 3, 1 / 4, 1 / 5, 1 / 10)


def detect_splits(points: list[dict]) -> list[dict]:
    """Share-count jumps between consecutive fiscal years that match a common split ratio (±6%).

    Ordinary buybacks or issuance change the count by a few percent; a 4-for-1 split multiplies it by ~4.
    No split table is used (none in this instance), so every detected split is reported in the response."""
    out = []
    pts = [p for p in points if (p.get("shares") or {}).get("value")]
    for a, b in zip(pts, pts[1:], strict=False):
        r = b["shares"]["value"] / a["shares"]["value"]
        for s in SPLIT_RATIOS:
            if abs(r / s - 1) <= 0.06 and abs(r - 1) > 0.3:
                out.append({"between": [a["fiscal_year"], b["fiscal_year"]], "ratio": s, "observed": r})
                break
    return out


def _split_adjust(points: list[dict]) -> None:
    """Express every per-share value on today's share basis (adds `*_adjusted` fields and a note)."""
    splits = detect_splits(points)
    for p in points:
        if p.get("base") is None:
            continue
        factor = 1.0
        for s in splits:
            if p["fiscal_year"] <= s["between"][0]:
                factor *= s["ratio"]
        p["split_factor"] = factor
        for k in ("base", "bear", "bull"):
            if p.get(k) is not None:
                p[f"{k}_reported_basis"] = p[k]
                p[k] = p[k] / factor
        if factor != 1.0:
            p.setdefault("notes", []).append(
                tl(f"Per-share values divided by {factor:g} for later share splits (detected from the share count), "
                   "so the line is comparable with today's shares.",
                   f"Werte je Aktie durch {f'{factor:g}'.replace('.', ',')} geteilt wegen späterer Aktiensplits (erkannt an "
                   "der Aktienzahl), damit die Linie mit der heutigen Aktienzahl vergleichbar ist."))


# ───────────────────────── reverse DCF ─────────────────────────

SOLVE_BOUNDS = {"growth_start": (-0.30, 0.60), "margin_target": (-0.20, 0.70)}


def _value(inp: dcf.DcfInputs, wacc: float, metric: str) -> float | None:
    try:
        return dcf.project(inp, wacc)[metric]
    except ValueError:
        return None


def solve(inp: dcf.DcfInputs, wacc: float, target: float, field: str, metric: str, tol: float = 1e-6) -> dict:
    """Bisection for `field` such that the DCF metric equals `target`. Monotone in both fields for positive margins."""
    lo, hi = SOLVE_BOUNDS[field]
    f = lambda x: (_value(replace(inp, **{field: x}), wacc, metric) or float("nan")) - target  # noqa: E731
    f_lo, f_hi = f(lo), f(hi)
    if f_lo != f_lo or f_hi != f_hi:  # NaN: model undefined at a bound
        return {"field": field, "value": None, "status": "undefined", "bounds": [lo, hi]}
    if f_lo > 0:
        return {"field": field, "value": lo, "status": "below_range", "bounds": [lo, hi]}
    if f_hi < 0:
        return {"field": field, "value": hi, "status": "above_range", "bounds": [lo, hi]}
    for _ in range(100):
        mid = (lo + hi) / 2
        fm = f(mid)
        if abs(fm) <= tol * max(1.0, abs(target)) or hi - lo < 1e-7:
            break
        if fm < 0:
            lo = mid
        else:
            hi = mid
    return {"field": field, "value": (lo + hi) / 2, "status": "solved", "bounds": list(SOLVE_BOUNDS[field])}


def reverse_dcf(inp: dcf.DcfInputs, assumptions: dict, price: float | None = None, market_cap: float | None = None,
                solve_for: str = "both") -> dict:
    """What growth (or margin) does the market price imply? Everything else stays at the model's inputs."""
    if inp.net_debt is None:
        raise ValueError(tl("Net debt is unknown for this company, so a price cannot be translated into an enterprise value. "
                            "Enter net debt in the assumptions first.",
                            "Die Nettoverschuldung dieses Unternehmens ist unbekannt, daher lässt sich ein Kurs nicht in "
                            "einen Unternehmenswert umrechnen. Zuerst die Nettoverschuldung in den Annahmen eingeben."))
    if price is not None:
        if not inp.shares:
            raise ValueError(tl("No share count is reported, so a price per share cannot be used. Enter a market capitalisation instead.",
                                "Es ist keine Aktienzahl berichtet, daher lässt sich ein Kurs je Aktie nicht verwenden. "
                                "Stattdessen eine Marktkapitalisierung eingeben."))
        metric, target = "per_share", float(price)
    elif market_cap is not None:
        metric, target = "equity_value", float(market_cap)
    else:
        raise ValueError(tl("Give a price per share or a market capitalisation.",
                            "Einen Kurs je Aktie oder eine Marktkapitalisierung angeben."))
    wacc, _ = dcf.resolve_wacc(inp)
    model_value = _value(inp, wacc, metric)
    fields = ["growth_start", "margin_target"] if solve_for == "both" else [solve_for]
    results = {f: solve(inp, wacc, target, f, metric) for f in fields}
    hist_growth = assumptions.get("growth_start", {}).get("detail")
    explanations = []
    g = results.get("growth_start")
    if g and g["status"] == "solved":
        explanations.append(tl(
            f"The price implies revenue growth starting at {g['value']:.1%} a year, fading to {inp.terminal_growth:.1%} over "
            f"{inp.years} years, with the target EBIT margin held at {inp.margin_target:.1%} and WACC at {wacc:.1%}."
            + (f" For comparison: {hist_growth}." if hist_growth else ""),
            f"Der Kurs impliziert ein Umsatzwachstum von anfangs {_pc(g['value'])} pro Jahr, das über {inp.years} Jahre "
            f"auf {_pc(inp.terminal_growth)} abklingt, bei einer unveränderten Ziel-EBIT-Marge von {_pc(inp.margin_target)} "
            f"und einer WACC von {_pc(wacc)}." + (f" Zum Vergleich: {hist_growth}." if hist_growth else "")))
    elif g:
        if g["status"] in ("above_range", "below_range"):
            explanations.append(tl(
                "Even {} growth of {:.0%} a year cannot reach the price with the other inputs unchanged.".format(
                    "the highest tested" if g["status"] == "above_range" else "the lowest tested", g["value"]),
                "Selbst das {} Wachstum von {} pro Jahr erreicht den Kurs bei sonst unveränderten Eingaben nicht.".format(
                    "höchste geprüfte" if g["status"] == "above_range" else "niedrigste geprüfte", _pc(g["value"], 0))))
        else:
            explanations.append(tl("Growth cannot be solved with these inputs.",
                                   "Mit diesen Eingaben lässt sich kein Wachstum bestimmen."))
    m = results.get("margin_target")
    if m and m["status"] == "solved":
        explanations.append(tl(
            f"Alternatively, keeping growth at {inp.growth_start:.1%}, the price implies a target EBIT margin of {m['value']:.1%} "
            f"(today {inp.margin_start:.1%}).",
            f"Alternativ impliziert der Kurs bei einem Wachstum von {_pc(inp.growth_start)} eine Ziel-EBIT-Marge von "
            f"{_pc(m['value'])} (heute {_pc(inp.margin_start)})."))
    elif m:
        explanations.append(tl("A target margin within the tested range cannot reach the price with growth unchanged.",
                               "Keine Zielmarge im geprüften Bereich erreicht den Kurs bei unverändertem Wachstum."))
    return {
        "metric": metric, "target": target, "model_value": model_value,
        "margin_of_safety": (model_value - target) / model_value if model_value else None,
        "wacc": wacc, "years": inp.years, "terminal_growth": inp.terminal_growth,
        "held": {"growth_start": inp.growth_start, "margin_start": inp.margin_start, "margin_target": inp.margin_target,
                 "tax_rate": inp.tax_rate, "capex_pct": inp.capex_pct, "da_pct": inp.da_pct, "nwc_pct": inp.nwc_pct,
                 "net_debt": inp.net_debt, "shares": inp.shares},
        "implied": results, "explanation": " ".join(explanations),
        "method": tl("Bisection on one assumption with all others fixed; bounds growth −30%…60%, margin −20%…70%. docs/methods/analysis.md#fair-value",
                     "Bisektion auf einer Annahme bei festen übrigen Annahmen; Grenzen Wachstum −30 %…60 %, Marge −20 %…70 %. "
                     "docs/methods/analysis.md#fair-value"),
    }
