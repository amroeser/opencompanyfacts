"""Reference facts from published studies and standards (benchmarks only, never defaults hidden from the user).

Only numbers are recorded here, with their source and page; no text from the publications is reproduced.
Check the figures against the publication before citing them in a graded piece of work.
"""
from __future__ import annotations

from app.i18n import tl
from app.valuation import capital_market

KPMG_2024 = {
    "source": "KPMG AG Wirtschaftsprüfungsgesellschaft, Cost of Capital Study 2024 (Kapitalkostenstudie 2024), "
              "survey period 2023/2024; summary of findings p. 5, WACC by sector p. 26, sustainable growth p. 37-38",
    "survey_period": "2023/2024",
    "previous_period": "2022/2023",
    # value (2023/2024), previous (2022/2023); decimals
    "values": {
        "wacc": {"value": 0.083, "previous": 0.079, "label": "Average WACC after corporate taxes"},
        "risk_free": {"value": 0.025, "previous": 0.019, "label": "Average risk-free rate"},
        "mrp": {"value": 0.066, "previous": 0.069, "label": "Average market risk premium"},
        "beta_unlevered": {"value": 0.85, "previous": 0.85, "label": "Average unlevered beta"},
        "beta_levered": {"value": 1.06, "previous": 1.02, "label": "Average levered beta"},
        "cost_of_debt": {"value": 0.044, "previous": 0.038, "label": "Average cost of debt (pre-tax)"},
        "sales_growth": {"value": 0.052, "previous": 0.056, "label": "Average forecast sales growth p.a."},
        "ebit_growth": {"value": 0.091, "previous": 0.094, "label": "Average forecast EBIT growth p.a."},
        "terminal_growth": {"value": 0.013, "previous": 0.012, "label": "Average sustainable growth rate (terminal value)"},
    },
    # WACC after corporate taxes by sector, 2023/2024 (p. 26); financial services: not meaningful
    "sector_wacc": {
        "Automotive": 0.093, "Chemicals & Pharmaceuticals": 0.085, "Consumer Markets": 0.084,
        "Energy & Natural Resources": 0.066, "Health Care": 0.080, "Industrial Manufacturing": 0.090,
        "Media & Telecommunications": 0.071, "Real Estate": 0.066, "Technology": 0.089, "Transport & Leisure": 0.080,
    },
}

KPMG_SOURCE_DE = ("KPMG AG Wirtschaftsprüfungsgesellschaft, Kapitalkostenstudie 2024 (Cost of Capital Study 2024), "
                  "Befragungszeitraum 2023/2024; Zusammenfassung der Ergebnisse S. 5, WACC nach Branchen S. 26, nachhaltiges Wachstum S. 37-38")
KPMG_LABELS_DE = {
    "wacc": "Durchschnittlicher WACC nach Unternehmenssteuern",
    "risk_free": "Durchschnittlicher risikoloser Zins",
    "mrp": "Durchschnittliche Marktrisikoprämie",
    "beta_unlevered": "Durchschnittliches unverschuldetes Beta",
    "beta_levered": "Durchschnittliches verschuldetes Beta",
    "cost_of_debt": "Durchschnittliche Fremdkapitalkosten (vor Steuern)",
    "sales_growth": "Durchschnittliches prognostiziertes Umsatzwachstum p. a.",
    "ebit_growth": "Durchschnittliches prognostiziertes EBIT-Wachstum p. a.",
    "terminal_growth": "Durchschnittliche nachhaltige Wachstumsrate (Endwert)",
}


def kpmg_2024() -> dict:
    """KPMG_2024 with its source and labels in the request's language."""
    return {**KPMG_2024, "source": tl(KPMG_2024["source"], KPMG_SOURCE_DE),
            "values": {k: {**v, "label": tl(v["label"], KPMG_LABELS_DE.get(k, v["label"]))} for k, v in KPMG_2024["values"].items()}}


def _pct_de(x: float) -> str:
    """0.055 -> '5,5 %' (German decimal comma, no trailing zeros)."""
    return f"{x * 100:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " %"


# OICS sector code (first level) -> closest KPMG sector. A teaching approximation, not part of either taxonomy.
OICS_TO_KPMG = {
    "CE": "Consumer Markets", "CL": "Consumer Markets", "CM": "Media & Telecommunications",
    "EN": "Energy & Natural Resources", "HC": "Health Care", "IN": "Industrial Manufacturing",
    "MA": "Chemicals & Pharmaceuticals", "RE": "Real Estate", "TC": "Technology", "UT": "Energy & Natural Resources",
    # FI (Financials): KPMG reports no meaningful WACC for financial services -> no sector benchmark
}

# IDW FAUB market risk premium: dated, see capital_market.json. These two names give the recommendation for today.
def faub_range(on=None) -> dict:
    r = capital_market.faub_mrp(on)
    return {"source": tl(f"IDW FAUB recommendation on the market risk premium, {r['from']}, {r['url']}",
                         f"Empfehlung des IDW FAUB zur Marktrisikoprämie, {r['from']}, {r['url']}"), "from": r["from"], "url": r["url"],
            "before_personal_tax": tuple(r["before_personal_tax"]), "after_personal_tax": tuple(r["after_personal_tax"])}


def __getattr__(name: str):
    if name == "IDW_FAUB_MRP":
        return faub_range()
    raise AttributeError(name)


# Typified personal income tax for an objectified value (IDW S 1 Tz. 30-31, 43-45): German flat tax on capital
# income 25% plus 5.5% solidarity surcharge = 26.375%. Capital gains are commonly taxed at half that rate
# (effective rate, because gains are realised later). Both are parameters in the Ertragswert model.
TYPIFIED_TAX = {"dividends": 0.26375, "capital_gains": 0.131875,
                "source": "Abgeltungsteuer 25% + Solidaritätszuschlag 5.5% (§ 32d EStG, SolZG); effective gains rate = 50% (common practice)"}

DVFA_LEITFADEN = "DVFA, Leitfaden für Unternehmensbewertungen im Aktienresearch (Oct 2018)"
DVFA_GRUNDSAETZE = "DVFA, Deutsche Grundsätze für Finanzresearch (2018)"
IDW_S1 = "IDW S 1 i.d.F. 2008, Grundsätze zur Durchführung von Unternehmensbewertungen"


def kpmg_sector(oics_code: str | None) -> str | None:
    return OICS_TO_KPMG.get((oics_code or "")[:2]) if oics_code else None


def benchmark_warnings(inputs: dict, oics_code: str | None = None, personal_tax: bool = False) -> list[dict]:
    """Compare a user's cost-of-capital inputs with the KPMG 2024 averages and the IDW FAUB MRP range.

    inputs keys (decimals, all optional): wacc, risk_free, mrp, beta_levered, beta_unlevered, cost_of_debt, terminal_growth.
    Returns one row per comparable input: {input, value, benchmark, low, high, status, note}.
    Tolerances are teaching heuristics: outside them the input needs a written justification (DVFA 6.2), not a change.
    """
    v = KPMG_2024["values"]
    src = kpmg_2024()["source"]
    out: list[dict] = []

    def row(key: str, value: float | None, bench: float, lo: float, hi: float, src: str, note: str) -> None:
        if value is None:
            return
        status = "ok" if lo <= value <= hi else "justify"
        out.append({"input": key, "value": value, "benchmark": bench, "low": lo, "high": hi, "status": status,
                    "source": src, "note": note if status == "justify" else None})

    sector = kpmg_sector(oics_code)
    w_bench = KPMG_2024["sector_wacc"].get(sector, v["wacc"]["value"]) if sector else v["wacc"]["value"]
    row("wacc", inputs.get("wacc"), w_bench, w_bench - 0.02, w_bench + 0.02, src,
        tl(f"WACC differs by more than 2 pp from the KPMG average{' for ' + sector if sector else ''}: explain why.",
           f"Der WACC weicht um mehr als 2 Pp. vom KPMG-Durchschnitt{' für ' + sector if sector else ''} ab: bitte begründen."))
    rf = v["risk_free"]["value"]
    row("risk_free", inputs.get("risk_free"), rf, rf - 0.01, rf + 0.01, src,
        tl("Risk-free rate differs by more than 1 pp from the survey average: state the reference date and source.",
           "Der risikolose Zins weicht um mehr als 1 Pp. vom Studiendurchschnitt ab: Stichtag und Quelle angeben."))
    faub = faub_range()
    lo, hi = faub["after_personal_tax"] if personal_tax else faub["before_personal_tax"]
    row("mrp", inputs.get("mrp"), v["mrp"]["value"], lo, hi, faub["source"],
        tl(f"Market risk premium outside the IDW FAUB range {lo:.1%}-{hi:.1%} ({'after' if personal_tax else 'before'} personal taxes).",
           f"Marktrisikoprämie außerhalb der IDW-FAUB-Bandbreite {_pct_de(lo)}–{_pct_de(hi)} "
           f"({'nach' if personal_tax else 'vor'} persönlichen Steuern)."))
    bl = v["beta_levered"]["value"]
    row("beta_levered", inputs.get("beta_levered"), bl, 0.5, 1.8, src,
        tl("Levered beta outside 0.5-1.8: check the regression (period, index, liquidity) and the peer group.",
           "Verschuldetes Beta außerhalb von 0,5–1,8: Regression (Zeitraum, Index, Liquidität) und Peergroup prüfen."))
    kd = v["cost_of_debt"]["value"]
    row("cost_of_debt", inputs.get("cost_of_debt"), kd, kd - 0.02, kd + 0.03, src,
        tl("Cost of debt far from the survey average: justify the credit spread (rating, interest coverage).",
           "Fremdkapitalkosten weit vom Studiendurchschnitt entfernt: den Credit Spread begründen (Rating, Zinsdeckung)."))
    tg = v["terminal_growth"]["value"]
    row("terminal_growth", inputs.get("terminal_growth"), tg, 0.0, 0.025, src,
        tl("Terminal growth outside 0-2.5%: a positive rate must be justified (DVFA 6.2.5), e.g. by inflation pass-through.",
           "Wachstum im Endwert außerhalb von 0–2,5 %: eine positive Rate ist zu begründen (DVFA 6.2.5), z. B. mit der "
           "Weitergabe der Inflation."))
    return out
