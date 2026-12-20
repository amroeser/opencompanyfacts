"""Discounted cash flow (FCFF) valuation, pure functions.

Model (all rates as decimals, amounts in full currency units):
  revenue_t     = revenue_{t-1} * (1 + g_t),  g fades linearly from `growth_start` to `terminal_growth` over the horizon
  ebit_t        = revenue_t * margin_t,       margin moves linearly from `margin_start` to `margin_target`
  nopat_t       = ebit_t * (1 - tax_rate)
  reinvestment  = capex_t - d_and_a_t + delta_nwc_t
                  capex_t = revenue_t * capex_pct, d_and_a_t = revenue_t * da_pct, nwc_t = revenue_t * nwc_pct
  fcff_t        = nopat_t - reinvestment_t
  discount      = (1 + wacc) ** (t - 0.5 if mid_year else t)
  terminal (Gordon)   TV_N = fcff_{N+1} / (wacc - g),  fcff_{N+1} = nopat_{N+1} * (1 - g / ronic)
                       (value-driver formula: reinvestment consistent with growth; ronic defaults to wacc = no excess returns)
  terminal (multiple) TV_N = EBITDA_N * exit_multiple
  enterprise value = sum PV(fcff) + PV(TV)
  equity value     = EV - net debt - minorities - pensions (pensions optional)
  per share        = equity value / shares

WACC:
  levered beta  = unlevered beta * (1 + (1 - tax) * D/E)          (Hamada)
  cost of equity = rf + levered beta * ERP                        (CAPM)
  cost of debt   = rf + credit spread, after tax = kd * (1 - tax)
  wacc = E/(D+E) * ke + D/(D+E) * kd_after_tax                     (weights: target or book values; no market prices)
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass, field, replace
from typing import Any

from app.i18n import lang, tl


@dataclass
class WaccInputs:
    risk_free: float
    erp: float
    unlevered_beta: float
    debt_to_equity: float
    tax_rate: float
    credit_spread: float = 0.015
    cost_of_debt: float | None = None        # pre-tax; overrides rf + spread when given


@dataclass
class DcfInputs:
    base_year: int
    revenue: float
    growth_start: float
    terminal_growth: float
    margin_start: float
    margin_target: float
    tax_rate: float
    capex_pct: float
    da_pct: float
    nwc_pct: float
    nwc_base: float | None
    years: int = 5
    mid_year: bool = False
    wacc: float | None = None                # overrides the computed WACC
    wacc_inputs: WaccInputs | None = None
    ronic: float | None = None               # return on new invested capital in the terminal period; None = wacc
    terminal_method: str = "gordon"          # gordon | multiple
    exit_multiple: float | None = None       # EV / EBITDA
    net_debt: float | None = 0.0          # None = unknown (no borrowings extracted): equity value not computed
    minorities: float = 0.0
    pensions: float = 0.0
    include_pensions: bool = True
    shares: float | None = None
    ebitda_base: float | None = None
    net_income_base: float | None = None
    equity_book: float | None = None
    sources: dict[str, Any] = field(default_factory=dict)


def wacc_of(w: WaccInputs) -> dict:
    de = max(w.debt_to_equity, 0.0)
    beta_l = w.unlevered_beta * (1 + (1 - w.tax_rate) * de)
    ke = w.risk_free + beta_l * w.erp
    kd = w.cost_of_debt if w.cost_of_debt is not None else w.risk_free + w.credit_spread
    kd_at = kd * (1 - w.tax_rate)
    we, wd = 1 / (1 + de), de / (1 + de)
    return {"levered_beta": beta_l, "cost_of_equity": ke, "cost_of_debt": kd, "cost_of_debt_after_tax": kd_at,
            "weight_equity": we, "weight_debt": wd, "wacc": we * ke + wd * kd_at}


def _lerp(a: float, b: float, i: int, n: int) -> float:
    return b if n <= 1 else a + (b - a) * (i / (n - 1))


def project(inp: DcfInputs, wacc: float) -> dict:
    n = max(1, int(inp.years))
    rows, rev, nwc_prev = [], inp.revenue, inp.nwc_base if inp.nwc_base is not None else inp.revenue * inp.nwc_pct
    pv_sum = 0.0
    for i in range(n):
        t = i + 1
        g = _lerp(inp.growth_start, inp.terminal_growth, i, n)
        m = _lerp(inp.margin_start, inp.margin_target, i, n)
        rev = rev * (1 + g)
        ebit = rev * m
        nopat = ebit * (1 - inp.tax_rate)
        capex, da = rev * inp.capex_pct, rev * inp.da_pct
        nwc = rev * inp.nwc_pct
        dnwc = nwc - nwc_prev
        nwc_prev = nwc
        fcff = nopat - (capex - da + dnwc)
        df = (1 + wacc) ** (t - 0.5 if inp.mid_year else t)
        pv = fcff / df
        pv_sum += pv
        rows.append({"year": inp.base_year + t, "t": t, "growth": g, "margin": m, "revenue": rev, "ebit": ebit, "nopat": nopat,
                     "capex": capex, "d_and_a": da, "nwc": nwc, "delta_nwc": dnwc, "fcff": fcff,
                     "ebitda": ebit + da, "discount_factor": 1 / df, "pv_fcff": pv})
    last = rows[-1]
    g = inp.terminal_growth
    if inp.terminal_method == "multiple" and inp.exit_multiple:
        tv = last["ebitda"] * inp.exit_multiple
        tv_note = tl(f"EBITDA {last['year']} x {inp.exit_multiple:.1f}",
                     f"EBITDA {last['year']} x {inp.exit_multiple:.1f}".replace(".", ","))
    else:
        if wacc - g < 0.005:
            raise ValueError(tl("WACC must exceed terminal growth by at least 0.5 percentage points",
                                "Die WACC muss das Wachstum in der ewigen Rente um mindestens 0,5 Prozentpunkte übersteigen"))
        ronic = inp.ronic if inp.ronic else wacc
        nopat_next = last["nopat"] * (1 + g)
        fcff_next = nopat_next * (1 - g / ronic)
        tv = fcff_next / (wacc - g)
        tv_note = tl(f"FCFF {last['year'] + 1} / (WACC - g), reinvestment rate g / RONIC = {g / ronic:.1%}",
                     f"FCFF {last['year'] + 1} / (WACC - g), Reinvestitionsquote g / RONIC = "
                     f"{g / ronic * 100:.1f} %".replace(".", ","))
    n_disc = (n - 0.5) if inp.mid_year else n
    pv_tv = tv / (1 + wacc) ** n_disc
    ev = pv_sum + pv_tv
    pensions = inp.pensions if inp.include_pensions else 0.0
    equity = None if inp.net_debt is None else ev - inp.net_debt - inp.minorities - pensions
    per_share = equity / inp.shares if inp.shares and equity is not None else None
    implied = {
        "ev_to_ebitda": ev / inp.ebitda_base if inp.ebitda_base else None,
        "ev_to_revenue": ev / inp.revenue if inp.revenue else None,
        "price_to_earnings": equity / inp.net_income_base if equity is not None and inp.net_income_base and inp.net_income_base > 0 else None,
        "price_to_book": equity / inp.equity_book if equity is not None and inp.equity_book and inp.equity_book > 0 else None,
        "terminal_value_share_of_ev": pv_tv / ev if ev else None,
    }
    return {"wacc": wacc, "rows": rows, "pv_fcff_sum": pv_sum, "terminal_value": tv, "pv_terminal_value": pv_tv,
            "terminal_note": tv_note, "enterprise_value": ev, "net_debt": inp.net_debt, "minorities": inp.minorities,
            "pensions": pensions, "equity_value": equity, "per_share": per_share, "implied": implied}


def resolve_wacc(inp: DcfInputs) -> tuple[float, dict | None]:
    if inp.wacc is not None:
        return inp.wacc, None
    if inp.wacc_inputs is None:
        raise ValueError("Either wacc or wacc_inputs is required")
    w = wacc_of(inp.wacc_inputs)
    return w["wacc"], w


SCENARIO_DELTAS = {
    "bear": {"growth_start": -0.03, "margin_target": -0.02, "wacc": +0.01, "terminal_growth": -0.005},
    "base": {},
    "bull": {"growth_start": +0.03, "margin_target": +0.02, "wacc": -0.01, "terminal_growth": +0.005},
}


def scenario_inputs(inp: DcfInputs, name: str, base_wacc: float, deltas: dict | None = None) -> tuple[DcfInputs, float]:
    d = deltas if deltas is not None else SCENARIO_DELTAS[name]
    s = replace(inp)
    for k in ("growth_start", "margin_target", "terminal_growth"):
        if k in d:
            setattr(s, k, getattr(s, k) + d[k])
    w = base_wacc + d.get("wacc", 0.0)
    return s, w


def sensitivity(inp: DcfInputs, base_wacc: float, wacc_step: float = 0.005, g_step: float = 0.005,
                n_wacc: int = 9, n_g: int = 5) -> dict:
    waccs = [round(base_wacc + (i - n_wacc // 2) * wacc_step, 6) for i in range(n_wacc)]
    gs = [round(inp.terminal_growth + (j - n_g // 2) * g_step, 6) for j in range(n_g)]
    metric = "per_share" if inp.shares and inp.net_debt is not None else ("equity_value" if inp.net_debt is not None else "enterprise_value")
    grid = []
    for w in waccs:
        row = []
        for g in gs:
            s = replace(inp, terminal_growth=g, terminal_method="gordon")
            try:
                row.append(project(s, w)[metric])
            except ValueError:
                row.append(None)
        grid.append(row)
    return {"metric": metric, "wacc": waccs, "terminal_growth": gs, "values": grid,
            "base": {"wacc": base_wacc, "terminal_growth": inp.terminal_growth}}


def valuation(inp: DcfInputs) -> dict:
    """Full valuation: base case, 3 scenarios, sensitivity grid, football field, calculation trace."""
    base_wacc, wacc_detail = resolve_wacc(inp)
    base = project(inp, base_wacc)
    scenarios = {}
    for name in ("bear", "base", "bull"):
        s_inp, w = scenario_inputs(inp, name, base_wacc)
        try:
            r = project(s_inp, w)
        except ValueError as e:
            scenarios[name] = {"error": str(e)}
            continue
        scenarios[name] = {"assumptions": {"growth_start": s_inp.growth_start, "margin_target": s_inp.margin_target,
                                           "terminal_growth": s_inp.terminal_growth, "wacc": w},
                           "enterprise_value": r["enterprise_value"], "equity_value": r["equity_value"],
                           "per_share": r["per_share"], "fcff": [x["fcff"] for x in r["rows"]]}
    sens = sensitivity(inp, base_wacc)
    metric = sens["metric"]
    football = []
    vals = [scenarios[n].get(metric) for n in ("bear", "base", "bull") if scenarios[n].get(metric) is not None]
    if vals:
        football.append({"method": tl("DCF scenarios (bear to bull)", "DCF-Szenarien (pessimistisch bis optimistisch)"), "low": min(vals), "high": max(vals), "base": base[metric]})
    flat = [v for row in sens["values"] for v in row if v is not None]
    if flat:
        football.append({"method": tl("DCF sensitivity (WACC ±2 pp, g ±1 pp)", "DCF-Sensitivität (WACC ±2 Pp., g ±1 Pp.)"), "low": min(flat), "high": max(flat), "base": base[metric]})
    if inp.ebitda_base and metric != "enterprise_value":
        for lo_m, hi_m in ((8.0, 14.0),):
            evs = [inp.ebitda_base * m for m in (lo_m, hi_m)]
            eq = [e - inp.net_debt - inp.minorities - (inp.pensions if inp.include_pensions else 0) for e in evs]
            conv = [x / inp.shares for x in eq] if inp.shares else eq
            football.append({"method": tl(f"EV/EBITDA {lo_m:.0f}x to {hi_m:.0f}x (illustrative, no peer prices)",
                                          f"EV/EBITDA {lo_m:.0f}x bis {hi_m:.0f}x (zur Veranschaulichung, ohne Kurse von "
                                          "Vergleichsunternehmen)"),
                             "low": min(conv), "high": max(conv), "base": None})
    return {"metric": metric, "wacc": base_wacc, "wacc_detail": wacc_detail, "base": base, "scenarios": scenarios,
            "scenario_deltas": SCENARIO_DELTAS, "sensitivity": sens, "football_field": football,
            "bridge": bridge(base), "trace": trace(inp, base, wacc_detail), "inputs": _inputs_dict(inp)}


def bridge(r: dict) -> list[dict]:
    """Waterfall steps from PV of cash flows to equity value."""
    steps = [{"label": tl("PV of forecast FCFF", "Barwert der prognostizierten FCFF"), "value": r["pv_fcff_sum"], "kind": "add"},
             {"label": tl("PV of terminal value", "Barwert des Endwerts"), "value": r["pv_terminal_value"], "kind": "add"},
             {"label": tl("Enterprise value", "Unternehmenswert"), "value": r["enterprise_value"], "kind": "total"}]
    if r["net_debt"] is None:
        return steps
    steps.append({"label": tl("Net cash", "Nettofinanzmittel") if r["net_debt"] < 0 else tl("Net debt", "Nettoverschuldung"), "value": -r["net_debt"], "kind": "subtract"})
    if r["minorities"]:
        steps.append({"label": tl("Minority interests", "Minderheitsanteile"), "value": -r["minorities"], "kind": "subtract"})
    if r["pensions"]:
        steps.append({"label": tl("Pension liabilities", "Pensionsrückstellungen"), "value": -r["pensions"], "kind": "subtract"})
    steps.append({"label": tl("Equity value", "Eigenkapitalwert"), "value": r["equity_value"], "kind": "total"})
    return steps


def _inputs_dict(inp: DcfInputs) -> dict:
    d = asdict(inp)
    d.pop("sources", None)
    return d


def trace(inp: DcfInputs, r: dict, w: dict | None) -> list[dict]:
    S = inp.sources
    t: list[dict] = []
    if w:
        wi = inp.wacc_inputs
        t += [
            {"step": "Levered beta", "formula": "βu × (1 + (1 − tax) × D/E)", "value": w["levered_beta"],
             "inputs": {"βu": wi.unlevered_beta, "tax": wi.tax_rate, "D/E": wi.debt_to_equity},
             "sources": [S.get("unlevered_beta"), S.get("tax_rate"), S.get("debt_to_equity")]},
            {"step": "Cost of equity", "formula": "rf + βL × ERP", "value": w["cost_of_equity"],
             "inputs": {"rf": wi.risk_free, "βL": w["levered_beta"], "ERP": wi.erp}, "sources": [S.get("risk_free"), S.get("erp")]},
            {"step": "Cost of debt (after tax)", "formula": "(rf + spread) × (1 − tax)" if wi.cost_of_debt is None else "kd × (1 − tax)",
             "value": w["cost_of_debt_after_tax"], "inputs": {"kd": w["cost_of_debt"], "tax": wi.tax_rate},
             "sources": [S.get("cost_of_debt")]},
            {"step": "WACC", "formula": "E/(D+E) × ke + D/(D+E) × kd(1 − t)", "value": w["wacc"],
             "inputs": {"E/(D+E)": w["weight_equity"], "D/(D+E)": w["weight_debt"]}, "sources": [S.get("debt_to_equity")]},
        ]
    else:
        t.append({"step": "WACC", "formula": tl("user input", "Eingabe"), "value": r["wacc"], "inputs": {}, "sources": [{"kind": "user"}]})
    for x in r["rows"]:
        t.append({"step": f"FCFF {x['year']}", "formula": "EBIT × (1 − t) − (capex − D&A + ΔNWC)", "value": x["fcff"],
                  "inputs": {"revenue": x["revenue"], "growth": x["growth"], "margin": x["margin"], "nopat": x["nopat"],
                             "capex": x["capex"], "D&A": x["d_and_a"], "ΔNWC": x["delta_nwc"], "PV": x["pv_fcff"]},
                  "sources": [S.get("revenue"), S.get("growth_start"), S.get("margin_start"), S.get("capex_pct"),
                              S.get("da_pct"), S.get("nwc_pct")]})
    t += [
        {"step": "Terminal value", "formula": r["terminal_note"], "value": r["terminal_value"],
         "inputs": {"g": inp.terminal_growth, "WACC": r["wacc"], "PV": r["pv_terminal_value"]}, "sources": [S.get("terminal_growth")]},
        {"step": "Enterprise value", "formula": "Σ PV(FCFF) + PV(TV)", "value": r["enterprise_value"], "inputs": {}, "sources": []},
        {"step": "Equity value", "formula": "EV − net debt − minorities − pensions", "value": r["equity_value"],
         "inputs": {"net debt": inp.net_debt, "minorities": inp.minorities, "pensions": r["pensions"]},
         "sources": [S.get("net_debt"), S.get("minorities"), S.get("pensions")]},
    ]
    if r["equity_value"] is None:
        t[-1]["value"] = None
        t[-1]["formula"] += tl(" (net debt unknown)", " (Nettoverschuldung unbekannt)")
    if r["per_share"] is not None:
        t.append({"step": "Value per share", "formula": "equity value / shares", "value": r["per_share"],
                  "inputs": {"shares": inp.shares}, "sources": [S.get("shares")]})
    for step in t:
        step["sources"] = [deepcopy(s) for s in step["sources"] if s]
        # `step` stays the English key (clients compare against it); `label` is the step's name in the request's language
        step["label"] = tl(step["step"], _STEP_DE.get(step["step"], step["step"]))
        if lang() == "de":
            step["formula"] = _formula_de(step["formula"])
    return t


_STEP_DE = {"Levered beta": "Verschuldetes Beta", "Cost of equity": "Eigenkapitalkosten",
            "Cost of debt (after tax)": "Fremdkapitalkosten (nach Steuern)", "WACC": "WACC", "Terminal value": "Endwert",
            "Enterprise value": "Unternehmenswert", "Equity value": "Eigenkapitalwert", "Value per share": "Wert je Aktie"}


def _formula_de(f: str) -> str:
    """The words in a trace formula in German (symbols and abbreviations stay)."""
    for en, de in (("EV − net debt − minorities − pensions", "UW − Nettoverschuldung − Minderheitsanteile − Pensionen"),
                   ("equity value / shares", "Eigenkapitalwert / Aktienzahl"), ("(1 − tax)", "(1 − Steuer)"),
                   ("(rf + spread)", "(rf + Aufschlag)"), ("(capex − D&A + ΔNWC)", "(Investitionen − Abschreibungen + ΔNUV)")):
        f = f.replace(en, de)
    return f
