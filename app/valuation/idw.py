"""IDW S 1 Ertragswertverfahren (capitalised earnings value), pure functions.

Objectified value from the perspective of a typified domestic shareholder (IDW S 1 Tz. 29-31):
  Detailed planning phase t = 1..N (Tz. 75-81): net income E_t, payout ratio q_t.
     dividends D_t = q_t * E_t, taxed at the typified dividend rate s_d.
     retained R_t = (1 - q_t) * E_t: by default reinvested inside the plan (its effect is already in later E_t),
     optionally attributed directly to the owners ("fiktive unmittelbare Zurechnung") and taxed at the effective
     capital-gains rate s_g (share `retained_attribution` in [0, 1]).
     flow_t = D_t (1 - s_d) + a * R_t (1 - s_g)
  Terminal phase (Tz. 37, 78): E_TV = E_N (1 + g) (or a sustainable level given by the user),
     growth retention G = g * book equity_N (keeps equity growing with g; not paid out),
     payout q_TV of the rest (peer-like, Tz. 37), the remaining retained part attributed directly:
     flow_TV = (E_TV - G) [q_TV (1 - s_d) + (1 - q_TV)(1 - s_g)]
     TV_N = flow_TV / (k - g)   (g = growth deduction / Wachstumsabschlag, Tz. 98-100)
  Cost of equity (Tz. 114-123):
     with personal taxes (Tax-CAPM): k = i (1 - s_d) + beta * MRP_after_tax
     without personal taxes (CAPM):   k = i + beta * MRP_before_tax
     i = Basiszinssatz (uniform rate from the Bundesbank yield curve, see basiszins.py).
  Value = sum flow_t / (1 + k)^t + TV_N / (1 + k)^N + non-operating assets (valued separately, Tz. 59-63).
  Lower-bound checks (explained, not mixed into the value):
     liquidation value (Tz. 140-142): if it exceeds the going-concern value and the company is not continued;
     stock-market price (Tz. 14-16; for legal compensation: BVerfG 1999 "DAT/Altana", BGH 2010 "Stollwerck",
     3-month volume-weighted average before announcement) as a lower bound in squeeze-out style cases.
Simplification: tax on value increases from growth retention is not modelled separately (only via s_g on the
directly attributed part); state this when using the result.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.i18n import tl


@dataclass
class IdwInputs:
    earnings: list[float]                 # E_1..E_N (net income attributable to shareholders)
    payout: list[float]                   # q_1..q_N
    base_rate: float                      # i
    beta: float                           # levered beta
    mrp: float                            # after personal tax if personal_taxes else before
    growth: float = 0.01                  # g (growth deduction)
    payout_terminal: float = 0.5          # q_TV
    equity_book_n: float | None = None    # book equity at end of N (for growth retention)
    earnings_terminal: float | None = None  # sustainable E_TV; default E_N (1 + g)
    personal_taxes: bool = True
    tax_dividends: float = 0.26375
    tax_gains: float = 0.131875
    retained_attribution: float | list[float] = 0.0  # share of detailed-phase retention attributed directly (per year or one value)
    non_operating_assets: float = 0.0
    shares: float | None = None
    liquidation_value: float | None = None
    market_value_3m_avg: float | None = None   # market cap from 3-month average price (lower-bound check)
    market_price_floor: bool = False      # apply the market price as a floor (legal compensation cases only)
    tax_growth_gains: bool = False        # tax on the value growth g of the terminal phase (effective gains rate)
    year0: int = 0
    notes: list[str] = field(default_factory=list)


def cost_of_equity(inp: IdwInputs) -> dict:
    if inp.personal_taxes:
        rf_after = inp.base_rate * (1 - inp.tax_dividends)
        k = rf_after + inp.beta * inp.mrp
        return {"k": k, "risk_free_after_tax": rf_after, "risk_premium": inp.beta * inp.mrp,
                "formula": tl("i x (1 - s_d) + beta x MRP(after tax)  [Tax-CAPM]", "i x (1 - s_d) + Beta x MRP(nach Steuern)  [Tax-CAPM]")}
    return {"k": inp.base_rate + inp.beta * inp.mrp, "risk_free_after_tax": None, "risk_premium": inp.beta * inp.mrp,
            "formula": tl("i + beta x MRP(before tax)  [CAPM]", "i + Beta x MRP(vor Steuern)  [CAPM]")}


def ertragswert(inp: IdwInputs) -> dict:
    if len(inp.earnings) != len(inp.payout) or not inp.earnings:
        raise ValueError(tl("earnings and payout must have the same, non-zero length",
                            "Ergebnisse und Ausschüttungsquoten müssen dieselbe Länge (nicht null) haben"))
    ke = cost_of_equity(inp)
    k = ke["k"]
    if k - inp.growth < 0.005:
        raise ValueError(tl("cost of equity must exceed the growth deduction by at least 0.5 pp",
                            "die Eigenkapitalkosten müssen den Wachstumsabschlag um mindestens 0,5 Pp. übersteigen"))
    sd, sg = (inp.tax_dividends, inp.tax_gains) if inp.personal_taxes else (0.0, 0.0)
    rows, pv_sum = [], 0.0
    for t, (e, q) in enumerate(zip(inp.earnings, inp.payout), start=1):
        div, ret = q * e, (1 - q) * e
        a = inp.retained_attribution[t - 1] if isinstance(inp.retained_attribution, list) else inp.retained_attribution
        flow = div * (1 - sd) + a * ret * (1 - sg)
        df = 1 / (1 + k) ** t
        pv_sum += flow * df
        rows.append({"year": inp.year0 + t, "earnings": e, "payout": q, "dividends": div, "retained": ret, "attributed": a * ret,
                     "tax_dividends": div * sd, "flow_to_owners": flow, "discount_factor": df, "pv": flow * df})
    n = len(inp.earnings)
    e_tv = inp.earnings_terminal if inp.earnings_terminal is not None else inp.earnings[-1] * (1 + inp.growth)
    g_ret = max(0.0, inp.growth * inp.equity_book_n) if inp.equity_book_n else 0.0
    distributable = e_tv - g_ret
    flow_tv = distributable * (inp.payout_terminal * (1 - sd) + (1 - inp.payout_terminal) * (1 - sg))
    # the value itself grows with g; with investor taxes the gain is taxed at the effective rate: TV (1 + k) = flow + TV (1 + g (1 - s_g))
    tv = flow_tv / (k - inp.growth * (1 - (sg if inp.tax_growth_gains else 0.0)))
    pv_tv = tv / (1 + k) ** n
    value_operating = pv_sum + pv_tv
    value = value_operating + inp.non_operating_assets
    checks = []
    if inp.liquidation_value is not None:
        checks.append({"check": tl("liquidation value", "Liquidationswert"), "value": inp.liquidation_value,
                       "binding": inp.liquidation_value > value,
                       "explanation": tl("IDW S 1 Tz. 140-142: if selling the assets separately yields more than continuing, "
                                         "and continuation is not required, the liquidation value is the lower bound.",
                                         "IDW S 1 Tz. 140-142: bringt die Einzelveräußerung der Vermögenswerte mehr als die "
                                         "Fortführung und ist die Fortführung nicht geboten, ist der Liquidationswert die Untergrenze.")})
    if inp.market_value_3m_avg is not None:
        checks.append({"check": tl("stock-market price (3-month average)", "Börsenkurs (3-Monats-Durchschnitt)"), "value": inp.market_value_3m_avg,
                       "binding": inp.market_price_floor and inp.market_value_3m_avg > value,
                       "exceeds_value": inp.market_value_3m_avg > value,
                       "explanation": tl("IDW S 1 Tz. 14-16: the market price is a plausibility check; in legal compensation "
                                         "cases (squeeze-out, domination agreements) courts treat it as the lower bound "
                                         "(BVerfG 1999 DAT/Altana; BGH 2010 Stollwerck: 3-month volume-weighted average).",
                                         "IDW S 1 Tz. 14-16: der Börsenkurs dient der Plausibilisierung; in Abfindungsfällen "
                                         "(Squeeze-out, Beherrschungsverträge) sehen ihn die Gerichte als Untergrenze "
                                         "(BVerfG 1999 DAT/Altana; BGH 2010 Stollwerck: umsatzgewichteter 3-Monats-Durchschnitt).")})
    final = max([value] + [c["value"] for c in checks if c["binding"]])
    return {"cost_of_equity": ke, "rows": rows, "pv_detailed": pv_sum, "terminal": {
                "earnings": e_tv, "growth_retention": g_ret, "distributable": distributable, "payout": inp.payout_terminal,
                "flow_to_owners": flow_tv, "value_at_n": tv, "pv": pv_tv, "growth": inp.growth,
                "share_of_value": pv_tv / value_operating if value_operating else None},
            "value_operating": value_operating, "non_operating_assets": inp.non_operating_assets, "value": value,
            "lower_bound_checks": checks, "value_after_checks": final,
            "per_share": final / inp.shares if inp.shares else None,
            "taxes": {"personal_taxes": inp.personal_taxes, "dividends": sd, "capital_gains": sg}}
