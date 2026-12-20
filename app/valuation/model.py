"""Closed three-statement forecast model (DVFA Grundsätze 3.9), pure functions.

Opening balance sheet (base year, from reported figures; two plugs make it balance and are shown):
  assets      cash, trade receivables, inventories, fixed assets (PP&E + intangibles + goodwill + right-of-use),
              other assets (plug = total assets - the rest)
  liabilities trade payables, financial debt, revolver (0), pensions, other liabilities (plug), equity (incl. minorities)
Drivers per year (constant unless a list is given): revenue growth, EBITDA margin, D&A % of revenue,
  capex % of revenue, DSO / DIO / DPO (days of revenue; inventories and payables on cost of sales when available),
  tax rate, payout ratio, interest rate on debt, interest rate on cash, debt change, minimum cash % of revenue,
  minorities' share of net income.
Per year:
  P&L   EBITDA - D&A = EBIT; interest on opening debt + revolver; interest income on opening cash; EBT; tax; NI
  CF    CFO = NI + D&A - dNWC; CFI = -capex; CFF = -dividends + debt change + revolver change
  BS    fixed assets += capex - D&A; equity += NI - dividends; cash from the cash flow statement;
        if cash would fall below minimum cash, the revolver draws the gap; excess cash first repays the revolver.
Interest uses opening balances, so the model has no circularity. Balance check: assets - liabilities - equity = 0.
Outputs FCFF = EBIT (1 - t) + D&A - capex - dNWC and FCFE = NI + D&A - capex - dNWC + net borrowing.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.i18n import tl


@dataclass
class Opening:
    year: int
    revenue: float
    cash: float
    receivables: float
    inventories: float
    fixed_assets: float
    other_assets: float
    payables: float
    debt: float
    pensions: float
    other_liabilities: float
    equity: float
    cost_of_sales: float | None = None


@dataclass
class Drivers:
    years: int = 5
    growth: float | list[float] = 0.03
    ebitda_margin: float | list[float] = 0.15
    da_pct: float = 0.04
    capex_pct: float = 0.045
    dso: float = 60.0
    dio: float = 45.0
    dpo: float = 40.0
    cogs_pct: float | None = None         # cost of sales / revenue (for DIO/DPO); None = days on revenue
    tax_rate: float = 0.30
    payout: float = 0.4
    interest_debt: float = 0.04
    interest_cash: float = 0.01
    debt_change: float | list[float] = 0.0
    min_cash_pct: float = 0.03
    minority_share: float = 0.0
    revolver_rate: float | None = None
    notes: list[str] = field(default_factory=list)


def _at(x: float | list[float], i: int) -> float:
    if isinstance(x, list):
        return x[min(i, len(x) - 1)]
    return x


def build(o: Opening, d: Drivers) -> dict:
    cash, rec, inv, fixed, other_a = o.cash, o.receivables, o.inventories, o.fixed_assets, o.other_assets
    pay, debt, rev_line, pens, other_l, eq = o.payables, o.debt, 0.0, o.pensions, o.other_liabilities, o.equity
    revenue = o.revenue
    years = []
    for i in range(d.years):
        y = o.year + i + 1
        revenue = revenue * (1 + _at(d.growth, i))
        ebitda = revenue * _at(d.ebitda_margin, i)
        da = revenue * d.da_pct
        ebit = ebitda - da
        interest_exp = debt * d.interest_debt + rev_line * (d.revolver_rate if d.revolver_rate is not None else d.interest_debt)
        interest_inc = max(cash, 0.0) * d.interest_cash
        ebt = ebit - interest_exp + interest_inc
        tax = ebt * d.tax_rate  # a loss creates a tax credit (simplified: no loss carry-forward schedule)
        ni = ebt - tax
        ni_min = ni * d.minority_share
        dividends = max(ni - ni_min, 0.0) * d.payout
        cogs_base = revenue * d.cogs_pct if d.cogs_pct else revenue
        rec_new = revenue * d.dso / 365
        inv_new = cogs_base * d.dio / 365
        pay_new = cogs_base * d.dpo / 365
        nwc_old, nwc_new = rec + inv - pay, rec_new + inv_new - pay_new
        dnwc = nwc_new - nwc_old
        capex = revenue * d.capex_pct
        dd = _at(d.debt_change, i)
        cfo = ni + da - dnwc
        cfi = -capex
        cash_pre = cash + cfo + cfi - dividends + dd
        min_cash = revenue * d.min_cash_pct
        if cash_pre < min_cash:
            draw = min_cash - cash_pre
        else:
            draw = -min(rev_line, cash_pre - min_cash)
        cff = -dividends + dd + draw
        cash_new = cash + cfo + cfi + cff
        fixed = fixed + capex - da
        debt = debt + dd
        rev_line = rev_line + draw
        eq = eq + ni - dividends
        rec, inv, pay, cash = rec_new, inv_new, pay_new, cash_new
        assets = cash + rec + inv + fixed + other_a
        liab_eq = pay + debt + rev_line + pens + other_l + eq
        fcff = ebit * (1 - d.tax_rate) + da - capex - dnwc
        fcfe = ni + da - capex - dnwc + dd + draw
        years.append({
            "year": y,
            "income_statement": {"revenue": revenue, "ebitda": ebitda, "d_and_a": da, "ebit": ebit,
                                 "interest_expense": interest_exp, "interest_income": interest_inc, "ebt": ebt,
                                 "tax": tax, "net_income": ni, "minorities": ni_min, "net_income_parent": ni - ni_min},
            "cash_flow": {"net_income": ni, "d_and_a": da, "change_nwc": -dnwc, "operating": cfo, "capex": -capex,
                          "investing": cfi, "dividends": -dividends, "debt_change": dd, "revolver_change": draw,
                          "financing": cff, "net_change_cash": cfo + cfi + cff},
            "balance_sheet": {"cash": cash, "receivables": rec, "inventories": inv, "fixed_assets": fixed,
                              "other_assets": other_a, "total_assets": assets, "payables": pay, "debt": debt,
                              "revolver": rev_line, "pensions": pens, "other_liabilities": other_l, "equity": eq,
                              "total_liabilities_equity": liab_eq},
            "balance_check": assets - liab_eq,
            "fcff": fcff, "fcfe": fcfe, "nopat": ebit * (1 - d.tax_rate), "capex": capex, "delta_nwc": dnwc,
            "net_borrowing": dd + draw, "nwc": nwc_new,
        })
    opening_check = (o.cash + o.receivables + o.inventories + o.fixed_assets + o.other_assets
                     - o.payables - o.debt - o.pensions - o.other_liabilities - o.equity)
    return {"opening": o.__dict__, "opening_check": opening_check, "drivers": {k: v for k, v in d.__dict__.items() if k != "notes"}, "years": years,
            "balanced": all(abs(x["balance_check"]) < 1e-6 * max(1.0, abs(x["balance_sheet"]["total_assets"])) for x in years),
            "notes": d.notes}


def dcf_from_model(m: dict, wacc: float, ke: float, terminal_growth: float, net_debt: float | None,
                   minorities: float = 0.0, wacc_path: list[float] | None = None) -> dict:
    """Entity (WACC) and flow-to-equity (FTE) values from the model's FCFF / FCFE.

    Entity: EV = sum FCFF_t / prod(1 + wacc_s) + TV, TV = FCFF_N (1 + g) / (wacc_N - g); equity = EV - net debt - minorities.
    FTE:    equity = sum FCFE_t / (1 + ke)^t + TV_e, TV_e = FCFE_N (1 + g) / (ke - g) (assumes steady-state borrowing).
    A `wacc_path` (one rate per year) is allowed but flagged: DVFA 6.2.1 requires a justification when the
    discount rate changes over time.
    """
    ys = m["years"]
    path = wacc_path if wacc_path else [wacc] * len(ys)
    if len(path) < len(ys):
        path = path + [path[-1]] * (len(ys) - len(path))
    df, pv_fcff, rows = 1.0, 0.0, []
    for y, w in zip(ys, path):
        df = df / (1 + w)
        pv_fcff += y["fcff"] * df
        rows.append({"year": y["year"], "fcff": y["fcff"], "wacc": w, "discount_factor": df, "pv": y["fcff"] * df})
    w_n = path[len(ys) - 1]
    if w_n - terminal_growth < 0.005 or ke - terminal_growth < 0.005:
        raise ValueError(tl("discount rates must exceed terminal growth by at least 0.5 pp",
                            "die Diskontierungssätze müssen das Wachstum im Endwert um mindestens 0,5 Pp. übersteigen"))
    tv = ys[-1]["fcff"] * (1 + terminal_growth) / (w_n - terminal_growth)
    pv_tv = tv * df
    ev = pv_fcff + pv_tv
    eq_entity = None if net_debt is None else ev - net_debt - minorities
    pv_fcfe = sum(y["fcfe"] / (1 + ke) ** t for t, y in enumerate(ys, start=1))
    tv_e = ys[-1]["fcfe"] * (1 + terminal_growth) / (ke - terminal_growth)
    pv_tv_e = tv_e / (1 + ke) ** len(ys)
    changes = len(set(round(w, 6) for w in path)) > 1
    return {"entity": {"rows": rows, "pv_fcff": pv_fcff, "terminal_value": tv, "pv_terminal_value": pv_tv,
                       "enterprise_value": ev, "equity_value": eq_entity,
                       "terminal_value_share": pv_tv / ev if ev else None},
            "fte": {"pv_fcfe": pv_fcfe, "terminal_value": tv_e, "pv_terminal_value": pv_tv_e,
                    "equity_value": pv_fcfe + pv_tv_e, "cost_of_equity": ke,
                    "terminal_value_share": pv_tv_e / (pv_fcfe + pv_tv_e) if (pv_fcfe + pv_tv_e) else None},
            "discount_rate_changes": changes,
            "flags": ([tl("The discount rate changes over the forecast period: justify each change (DVFA Leitfaden 6.2.1).",
                          "Der Diskontierungssatz ändert sich im Prognosezeitraum: jede Änderung begründen (DVFA-Leitfaden 6.2.1).")]
                      if changes else [])}
