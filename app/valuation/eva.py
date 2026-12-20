"""Economic profit (EVA-type) valuation, pure functions (DVFA Leitfaden 7).

  EP_t   = NOPAT_t - WACC x IC_{t-1}
  IC_t   = IC_{t-1} + reinvestment_t       (reinvestment = capex - D&A + change in NWC)
  Value  = IC_0 + sum PV(EP_t) + PV(TV_EP)
  TV_EP at N (Gordon, consistent with the FCFF value-driver terminal value):
         NOPAT_{N+1} (1 - WACC/RONIC) / (WACC - g) + NOPAT_{N+1}/RONIC - IC_N
With the same inputs this equals the FCFF DCF enterprise value (end-of-year discounting); the test suite checks it.

Conversions (adjustments to invested capital, DVFA 7 asks to disclose them): optional capitalisation of R&D
(straight-line amortisation over `rd_life` years, built from the R&D history), reported in `conversions`.
"""
from __future__ import annotations

from app.i18n import tl


def capitalised_rd(history: list[float], life: int) -> dict:
    """R&D asset from the last `life` years of expense (oldest first): sum of unamortised shares; amortisation this year."""
    h = history[-life:]
    n = len(h)
    asset = sum(x * (1 - (n - 1 - i) / life) for i, x in enumerate(h))
    amort = sum(x / life for x in h)
    return {"asset": asset, "amortisation": amort, "expense": h[-1] if h else 0.0}


def valuation(rows: list[dict], wacc: float, ic0: float, terminal_growth: float, ronic: float | None = None,
              conversions: list[dict] | None = None) -> dict:
    """rows: forecast years with nopat and reinvestment (capex - D&A + dNWC), e.g. dcf.project()['rows']."""
    ronic = ronic or wacc
    ic_prev, pv_sum, out = ic0, 0.0, []
    for t, r in enumerate(rows, start=1):
        reinv = r["capex"] - r["d_and_a"] + r["delta_nwc"] if "reinvestment" not in r else r["reinvestment"]
        ep = r["nopat"] - wacc * ic_prev
        pv = ep / (1 + wacc) ** t
        pv_sum += pv
        roic = r["nopat"] / ic_prev if ic_prev else None
        out.append({"year": r.get("year"), "nopat": r["nopat"], "invested_capital_open": ic_prev, "roic": roic,
                    "capital_charge": wacc * ic_prev, "economic_profit": ep, "pv": pv})
        ic_prev = ic_prev + reinv
    n = len(rows)
    g = terminal_growth
    if wacc - g < 0.005:
        raise ValueError(tl("WACC must exceed terminal growth by at least 0.5 percentage points",
                            "der WACC muss das Wachstum im Endwert um mindestens 0,5 Prozentpunkte übersteigen"))
    nopat_next = rows[-1]["nopat"] * (1 + g)
    tv = nopat_next * (1 - wacc / ronic) / (wacc - g) + nopat_next / ronic - ic_prev
    pv_tv = tv / (1 + wacc) ** n
    return {"rows": out, "invested_capital_0": ic0, "pv_economic_profit": pv_sum, "terminal_value": tv,
            "pv_terminal_value": pv_tv, "enterprise_value": ic0 + pv_sum + pv_tv, "wacc": wacc, "ronic": ronic,
            "conversions": conversions or []}
