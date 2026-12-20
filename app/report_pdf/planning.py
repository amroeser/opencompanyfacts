"""Planning calculation and capitalised earnings value following IDW S 1 (pure functions).

The report must not guess. Every input is either a reported figure (with its source), a parameter published by a named
source, or a stated convention. Inputs that are missing are named; if a required one is missing there is no value.

Planning (extrapolation, unless the user supplies planning figures):
  revenue       growth of the last three years (compound) or of the outlook, fading linearly to the growth deduction g. A company
                that grows more than one point faster than g gets ten years: five planned and a transition phase of five (IDW S 1
                i. d. F. 2026 asks for a transition phase and forbids simply extending the last planning year). Others: five years.
  EBIT          revenue x average EBIT margin of the last three years; a year whose impairments stand out is adjusted for them
  finance       average net finance result of the last years in percent of revenue (constant leverage)
  taxes         average effective tax rate of the last three years; one more than TAX_GAP above the statutory rate moves in equal
                steps to the statutory rate over the plan; the lasting result carries at least the minimum tax
  minorities    average share of net income of the last three years
  reinvestment  growth costs capital: operating assets per unit of revenue (property, intangibles, leases, working capital) x growth of
                revenue x equity share of the capital; at least the part of capex above depreciation, which fades with growth
  payout        average dividends / net income, cut when the reinvestment needs more; what is left is attributed to the owners
  lasting result  depreciation above capex plus lease renewals (acquisition amortisation) is not replaced and does not burden it
Value: app.valuation.idw.ertragswert at the end of the base year, compounded to the valuation date with the cost of equity.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from statistics import mean, median

from app.report_pdf.lang import L
from app.valuation import idw

YEARS = 5
GROWTH_CAP = 0.15      # above this, half of the excess is planned for the first year and it halves every year (growth persists little:
GROWTH_MAX = 0.40      # Chan, Karceski, Lakonishok 2003, "The Level and Persistence of Growth Rates"); never above GROWTH_MAX
TRANSITION = 5         # further years for companies that grow clearly faster than the growth deduction
FAST = 0.01
PAYOUT_CONVENTION = 0.5   # same convention as in the terminal phase, used (and named) only when dividends are not stored
TAX_GAP = 0.05      # own tax rate this far above the statutory one: losses without relief, not a lasting rate
CAPEX_FLOOR = 0.25   # capex below a quarter of depreciation over three years: the stored capex is incomplete, not used


class Period(int):
    """A year key with its own name: the last four quarters, or a plan year that does not end with the fiscal year."""
    label: str

    def __new__(cls, n: int, label: str):
        x = super().__new__(cls, n)
        x.label = label
        return x

    def __str__(self) -> str:
        return self.label

    def __format__(self, spec: str) -> str:
        return format(self.label, spec)


def twelve_months(end: date) -> str:
    return f"LTM {end.month:02d}/{end.year}"


@dataclass
class Hist:
    """Reported figures by code and fiscal year; costs as positive numbers. `ltm`: the last key holds the last four quarters:
    {end, frac (part of a year since the last fiscal year end), py: the four quarters a year before}."""
    years: list[int]
    v: dict[str, dict[int, float]]
    ltm: dict | None = None

    def time(self, y: int) -> float:
        return y - 1 + self.ltm["frac"] if self.ltm and y == self.years[-1] else float(y)

    def growth(self, code: str, y: int) -> float | None:
        """Change to twelve months earlier."""
        if self.ltm and y == self.years[-1]:
            a = self.ltm["py"].get(code)
        else:
            a = self.get(code, y - 1)
        b = self.get(code, y)
        return b / a - 1 if a and b is not None and a > 0 else None

    def get(self, code: str, y: int) -> float | None:
        return (self.v.get(code) or {}).get(y)


@dataclass
class Params:
    base_rate: float | None
    mrp: float | None
    beta: float | None
    growth: float = 0.01
    payout_terminal: float = 0.5
    personal_taxes: bool = True
    tax_dividends: float = 0.26375
    tax_gains: float = 0.131875
    shares: float | None = None
    fy_end: date | None = None
    valuation_date: date | None = None
    non_operating_assets: float | None = None
    other_parts: float | None = None      # value of a separately valued part (finance arm), at the valuation date
    minimum_tax: float | None = None      # floor of the lasting tax rate; None: not applied
    statutory_tax: float | None = None    # used, and named, when the own rate is not usable


@dataclass
class Result:
    ok: bool
    missing: list[str] = field(default_factory=list)      # codes of required inputs that are missing
    limits: list[str] = field(default_factory=list)       # codes of optional inputs that are missing (named, effect stated)
    drivers: dict = field(default_factory=dict)
    plan: list[dict] = field(default_factory=list)
    value: dict | None = None
    user_plan: bool = False


def _avg(xs: list[float | None]) -> float | None:
    xs = [x for x in xs if x is not None]
    return mean(xs) if xs else None


def _div(a: float | None, b: float | None) -> float | None:
    return a / b if a is not None and b else None


def drivers(h: Hist, growth: float, statutory_tax: float | None = None, captive: bool = False) -> tuple[dict, list[str], list[str]]:
    """(drivers, missing required inputs, missing optional inputs)."""
    missing: list[str] = []
    limits: list[str] = []
    if len(h.years) < 2:
        return {}, ["history"], []
    base, last3 = h.years[-1], h.years[-3:]
    if len(last3) == 2:
        limits.append("short_history")
    if last3 != list(range(base - len(last3) + 1, base + 1)):
        missing.append("gap_in_years")
    first = h.years[-4] if len(h.years) >= 4 else h.years[0]
    rev0, rev1 = h.get("revenue", first), h.get("revenue", base)
    if not rev0 or not rev1:
        missing.append("revenue")
        g0 = None
    else:
        g0 = trend_growth(h, first, base)
        g0 = first_year_growth(g0) if len(h.years) >= 3 else max(-0.05, min(0.05, g0))      # one growth rate says little
    basis = "ebit"
    one_off = impairment_years(h)
    margins = [_div(None if h.get("ebit", y) is None else h.get("ebit", y) + one_off.get(y, 0.0), h.get("revenue", y)) for y in last3]
    if any(m is None for m in margins) or h.get("profit_before_tax", base) is None:
        # planned one line further down: profit before tax already contains the finance result
        alt = [_div(None if h.get("profit_before_tax", y) is None else h.get("profit_before_tax", y) + one_off.get(y, 0.0), h.get("revenue", y)) for y in last3]
        if all(m is not None for m in alt):
            basis, margins = "pbt", alt
            limits.append("ebit")
        elif sum(m is not None for m in margins) >= 2 and margins[-1] is not None and h.get("profit_before_tax", base) is not None:
            limits.append("margin_years")       # two of three years, the base year among them
        elif sum(m is not None for m in alt) >= 2 and alt[-1] is not None:
            basis, margins = "pbt", alt
            limits += ["ebit", "margin_years"]
        else:
            missing.append("ebit")
    taxes = [_div(h.get("income_tax", y), h.get("profit_before_tax", y)) for y in last3]
    usable = [t for t in taxes if t is not None and 0 <= t <= 0.6]
    if len(usable) < 2:
        if statutory_tax is None:
            missing.append("tax")
        else:
            usable = [statutory_tax]
            if "tax_statutory" not in limits:
                limits.append("tax_statutory")
    tax0 = mean(usable) if usable else None
    tax = tax0
    if tax0 is not None and statutory_tax is not None and tax0 > statutory_tax + TAX_GAP:
        # a rate far above the statutory one comes from losses without tax relief and costs that are not deductible; their weight
        # falls as profit grows. The plan moves to the statutory rate in equal steps; the lasting result carries it.
        tax = statutory_tax
        limits.append("tax_converges")
    if h.get("net_income_parent", base) is None:
        missing.append("net_income_parent")
    fp = [_div(h.get("profit_before_tax", y) - h.get("ebit", y), h.get("revenue", y)) for y in last3
          if h.get("profit_before_tax", y) is not None and h.get("ebit", y) is not None]
    fin = 0.0 if basis == "pbt" else (mean(fp) * rev1 if fp and rev1 else None)
    ii, ie = h.get("interest_income", base), h.get("interest_expense", base)
    if fin and fin > 0:      # gains on investments are not planned: only interest comes back every year
        cap = (ii or 0.0) - abs(ie or 0.0) if ii is not None or ie is not None else None
        if cap is not None and fin > max(cap, 0.0):
            fin = max(cap, 0.0)
            limits.append("finance_gains")
    if h.get("equity_parent", base) is None:
        missing.append("equity")
    payout = _avg([_div(h.get("dividends_paid", y), h.get("net_income_parent", y)) for y in last3])
    if payout is None or h.get("dividends_paid", base) is None:
        limits.append("dividends")   # only the split between taxed dividends and attributed retentions depends on it
        payout = PAYOUT_CONVENTION
    ni, nip = h.get("net_income", base), h.get("net_income_parent", base)
    both = [(h.get("net_income", y), h.get("net_income_parent", y)) for y in last3 if h.get("net_income", y) is not None and h.get("net_income_parent", y) is not None]
    total = sum(a for a, _ in both)
    minority = 1 - sum(b for _, b in both) / total if total > 0 else (1 - nip / ni if ni and nip is not None else 0.0)
    da = _avg([_div(h.get("d_and_a", y), h.get("revenue", y)) for y in last3])
    cxs = [x for y in h.years[-5:] if (x := _div(h.get("capex", y), h.get("revenue", y))) is not None]
    capex = median(cxs) if len(cxs) >= 4 else _avg(cxs)      # one year with a purchase in it must not set the level
    if da is None or capex is None or capex < CAPEX_FLOOR * da:
        limits.append("capex")
        da = capex = None
    nwc = None
    parts = [h.get(c, base) for c in ("trade_receivables", "inventories", "trade_payables")]
    if any(p is None for p in (parts[0], parts[2])):
        limits.append("working_capital")
    else:
        nwc = (parts[0] + (parts[1] or 0.0) - parts[2]) / rev1 if rev1 else None
    # the whole operating working capital: customers, contracts and staff also lend money. Only with a complete short-term balance sheet.
    ca, cl, cb = (h.get(c, base) for c in ("total_current_assets", "total_current_liabilities", "current_borrowings"))
    if None not in (ca, cl, cb) and rev1 and h.get("cash", base) is not None and nwc is not None:
        full = (ca - h.get("cash", base) - (h.get("other_current_financial_assets", base) or 0.0)) - (cl - cb - (h.get("current_lease_liabilities", base) or 0.0))
        nwc = min(nwc, max(0.0, full / rev1))
    yoy = [g + 1 for y in h.years[1:] if (g := h.growth("revenue", y)) is not None]
    ms = [m for y in h.years if (m := _div(h.get("ebit" if basis == "ebit" else "profit_before_tax", y), h.get("revenue", y))) is not None]
    cx = [x for y in h.years if (x := _div(h.get("capex", y), h.get("revenue", y))) is not None] if capex is not None else []
    assets, gw = None, h.get("goodwill", base) or 0.0
    if h.get("ppe", base) is not None and rev1:
        op = h.get("ppe", base) + (h.get("right_of_use_assets", base) or 0.0) + (h.get("intangible_assets", base) or 0.0)
        assets = max(0.0, op / rev1 + (nwc or 0.0))
        limits = [x for x in limits if x not in ("capex",)] + (["capex_cross"] if "capex" in limits else [])
    eq, debt = h.get("equity_parent", base), h.get("total_debt", base)
    if debt is not None:      # what cash and securities already cover does not finance growth
        debt = max(0.0, debt - sum(h.get(c, base) or 0.0 for c in ("cash", "other_current_financial_assets", "other_noncurrent_financial_assets")))
    eq_share = max(0.3, min(1.0, eq / (eq + debt))) if eq and eq > 0 and debt is not None and debt >= 0 else 1.0
    lease = _avg([_div(h.get("lease_payments", y) if h.get("lease_payments", y) is not None else h.get("current_lease_liabilities", y), h.get("revenue", y)) for y in last3])
    excess = 0.0
    if da is not None and capex is not None and gw > 0 and h.get("intangible_assets", base) and rev1 and (lease is not None or h.get("right_of_use_assets", base) == 0):
        excess = max(0.0, min(da - capex - (lease or 0.0), 0.15 * h.get("intangible_assets", base) / rev1))
    margin, why = margin_level(margins, ms)
    if why:
        limits.append(why)
    rules = [why] if why else []
    d = {"rules": rules, "assets_pct": assets, "equity_share": eq_share, "goodwill": gw, "excess_da": excess, "lease_pct": lease, "captive": captive, "one_off": one_off, "yoy": [x - 1 for x in yoy], "all_margins": ms, "all_capex": cx, "basis": basis, "base": base, "first": first, "g0": g0, "g_end": growth, "margin": margin, "margin0": margins[-1] if margins[-1] is not None else margin, "growth_now": h.growth("revenue", base), "margins": dict(zip(last3, margins)),
         "tax": tax, "tax0": tax0, "finance": fin, "payout": max(0.0, min(1.0, payout)) if payout is not None else None,
         "minority": max(0.0, min(0.5, minority)), "da_pct": da, "capex_pct": capex, "nwc_pct": nwc}
    return d, missing, limits


def trend_growth(h: Hist, first: int, base: int) -> float:
    """Compound growth since `first`. A fall from a peak is not a trend: not faster than over all stored years, never turned into growth.
    Growth that has more than halved in the last year (a recovery that has ended): the middle of both."""
    rev = h.get("revenue", base)
    g = (rev / h.get("revenue", first)) ** (1 / (h.time(base) - h.time(first))) - 1
    whole = h.get("revenue", h.years[0])
    if g < 0 and whole:
        return max(g, min(0.0, (rev / whole) ** (1 / (h.time(base) - h.time(h.years[0]))) - 1))
    last = h.growth("revenue", base)
    if g > 0 and last is not None and first < base - 1 and last < g / 2:
        return (g + last) / 2
    run = [x for y in h.years[-4:] if (x := h.growth("revenue", y)) is not None]
    if g > 0 and len(run) >= 4 and all(b < a for a, b in zip(run, run[1:])) and run[-1] > 0:
        return min(g, run[-1])           # growth that has slowed down four times in a row does not start again at its average
    return g


def first_year_growth(g: float) -> float:
    """Planned growth of the first year from a past growth rate. Pure."""
    if g <= GROWTH_CAP:
        return max(-0.10, g)
    return min(GROWTH_MAX, GROWTH_CAP + 0.5 * (g - GROWTH_CAP))


def growth_path(g0: float, g_end: float, years: int) -> list[float]:
    """Linear to the growth deduction; what lies above the cap halves every year."""
    low, excess = min(g0, GROWTH_CAP), max(0.0, g0 - GROWTH_CAP)
    return [low + (g_end - low) * i / max(1, years - 1) + (excess * 0.5 ** i if i < years - 1 else 0.0) for i in range(years)]


def margin_level(margins: list[float | None], stored: list[float]) -> tuple[float | None, str | None]:
    """(margin of the plan, rule). Average of the last three years. A margin that moved in one direction over the last three years
    (one-off impairments taken out): the last year, because the average of a trend lies behind it; it is not extended. An unusual level or loss years
    without a trend: the middle of the average and the median of all stored years. All rules work in both directions."""
    m = _avg(margins)
    known = [x for x in margins if x is not None]
    steps = [b - a for a, b in zip(known, known[1:])]
    if m is not None and len(known) == 3 and (all(s > 0 for s in steps) or all(s < 0 for s in steps)) and abs(known[-1] - m) > 0.1 * abs(m):
        return known[-1], "margin_trend"
    if m is not None and len(stored) >= 6:
        usual = median(stored)
        if usual > 0 and (m < 0.5 * usual or m > 1.5 * usual or (m < usual and min(known) < 0)):
            return (max(m, 0.0) + usual) / 2, "margin_cycle"
    return m, None


def unreliable(d: dict, v: dict, limits: list[str]) -> list[str]:
    """Reasons from the company's own figures why a value would only look exact. Empty: none."""
    out = []
    ms = [m for m in d["margins"].values() if m is not None]
    if len(ms) >= 2 and ms[-1] <= 0:
        out.append("loss_year")
    elif len(ms) >= 2 and "margin_trend" not in limits:
        swing = (max(ms) - min(ms)) / abs(mean(ms)) if mean(ms) else 9.0
        if min(ms) < 0 < max(ms) or swing > (0.5 if "pbt_estimated" in limits else 1.0):
            out.append("margin_swing")
    if v["paid_in"] * v["factor"] > 0.25 * max(v["equity_value"], 1.0):
        out.append("paid_in")
    return out


NEAR = (0.2, 2.0)      # a value below a fifth or above twice the price is not shown: one of the inputs cannot be right for this company


def far_from_price(value: float, price: float | None) -> bool:
    return bool(price) and not NEAR[0] <= value / price <= NEAR[1]


def bridge(h: Hist, d: dict, rows: list[dict]) -> dict | None:
    """From the owners' earnings of the base period to the first plan year, one cause at a time. The steps add up exactly."""
    b = d["base"]
    rev, pbt, ni, nip, e0 = (h.get(c, b) for c in ("revenue", "profit_before_tax", "net_income", "net_income_parent", "net_income_parent"))
    op = h.get("ebit", b) if d["basis"] == "ebit" else pbt
    if None in (rev, op, pbt, e0) or not rows or not rev:
        return None
    first = rows[0]
    t0 = 1 - ni / pbt if ni is not None and pbt else d["tax"]
    mi0 = 1 - nip / ni if ni else d["minority"]
    fin0, fin1 = pbt - op, d["finance"] if d["basis"] == "ebit" else 0.0
    one = (d.get("one_off") or {}).get(b, 0.0)

    def e(r, m, fin, t, mi):
        x = r * m + fin
        n = x - (x * t if x > 0 else 0.0)
        return n * (1 - mi)
    m0, m1 = op / rev, first["ebit"] / first["revenue"]
    t1 = first.get("tax_rate", d["tax"])
    seq = [(L("Letzte zwölf Monate", "Last twelve months") if h.ltm else L(f"Geschäftsjahr {b}", f"Fiscal year {b}"), e0),
           (L("Finanzergebnis: ohne Gewinne aus Anlagen, Schnitt der Jahre", "Financial result: without gains on investments, average of the years"), e(rev, m0, fin1, t0, mi0)),
           (L("Steuerquote: Schnitt der Jahre", "Tax rate: average of the years"), e(rev, m0, fin1, t1, mi0)),
           (L("Anteil anderer Gesellschafter: Schnitt der Jahre", "Share of minority shareholders: average of the years"), e(rev, m0, fin1, t1, d["minority"])),
           (L("Einmalige Wertminderung heraus", "One-off impairment taken out"), e(rev, m0 + one / rev, fin1, t1, d["minority"])),
           (L("Marge: ein Schritt zur dauerhaften Marge", "Margin: one step towards the lasting margin"), e(rev, m1, fin1, t1, d["minority"])), (L("Umsatzwachstum", "Revenue growth"), first["earnings"])]
    steps = [{"text": seq[0][0], "value": seq[0][1]}] + [{"text": t, "value": y - x} for (_, x), (t, y) in zip(seq, seq[1:]) if abs(y - x) > 0.0005 * abs(e0 or 1.0)]
    return {"steps": steps, "start": e0, "end": first["earnings"], "change": first["earnings"] / e0 - 1 if e0 else None, "fin_before": fin0, "rest": first["earnings"] - sum(s["value"] for s in steps)}


def impairment_years(h: Hist) -> dict[int, float]:
    """Impairments that stand out: more than twice the median of the other years and more than a tenth of the result. Added back
    above that median only, so the usual level of impairments stays a cost."""
    xs = {y: abs(h.get("impairment_loss", y)) for y in h.years[-6:] if h.get("impairment_loss", y) is not None}
    out = {}
    if len(xs) < 4:
        return out
    for y, x in xs.items():
        usual = median([z for k, z in xs.items() if k != y])
        ref = h.get("ebit", y) if h.get("ebit", y) is not None else h.get("profit_before_tax", y)
        if ref is not None and x > 2 * usual and x > 0.10 * abs(ref + x) and x < 0.5 * abs(h.get("revenue", y) or 0):
            out[y] = x - usual
    return out


def horizon(d: dict) -> int:
    return YEARS + TRANSITION if d["g0"] > d["g_end"] + FAST else YEARS


def capital_need(d: dict, rev: float, new: float, g: float, equity: float) -> float:
    """Equity that has to stay in the company for the growth of one year."""
    if d.get("captive"):
        return max(0.0, g * equity)           # the balance sheet is the business: equity grows with it
    if d.get("assets_pct") is not None:
        need = d["assets_pct"] * (new - rev) * d["equity_share"]
    else:
        need = g * max(equity - d.get("goodwill", 0.0), 0.5 * equity, 0.0)
    if d["capex_pct"] is not None and d["da_pct"] is not None:
        fade = max(0.0, min(1.0, g / d["g0"])) if d["g0"] > d["g_end"] and d["g0"] > 0 else 1.0
        need = max(need, (d["capex_pct"] - d["da_pct"]) * new * fade + (d["nwc_pct"] or 0.0) * (new - rev))
    return max(0.0, need)


def tax_rate(d: dict, i: int, years: int) -> float:
    """Tax rate of plan year i (0-based): from the company's own average in equal steps to the lasting rate."""
    t0 = d.get("tax0") if d.get("tax0") is not None else d["tax"]
    return t0 + (d["tax"] - t0) * (i + 1) / years


def plan(h: Hist, d: dict, years: int | None = None) -> list[dict]:
    rev, equity = h.get("revenue", d["base"]), h.get("equity_parent", d["base"])
    years = years or horizon(d)
    rev0 = rev
    path = growth_path(d["g0"], d["g_end"], years)
    m0 = d.get("margin0") if d.get("margin0") is not None else d["margin"]
    end = h.ltm["end"] if h.ltm and d["base"] == h.years[-1] else None
    out = []
    for i in range(years):
        g = path[i]
        new = rev * (1 + g)
        # from the margin of the last twelve months in equal steps to the lasting one: a change of level needs time
        ebit = new * (m0 + (d["margin"] - m0) * (i + 1) / years)
        fin = d["finance"] * new / (d.get("finance_rev") or rev0)
        ebt = ebit + fin
        t = tax_rate(d, i, years)
        tax = ebt * t if ebt > 0 else 0.0
        ni = ebt - tax
        mi = ni * d["minority"]
        e = ni - mi
        need = capital_need(d, rev, new, g, equity)
        div = min(max(e, 0.0) * d["payout"], max(0.0, e - need))
        # what the lasting result carries differently: amortisation that is not replaced, and at least the minimum tax
        adj = d.get("excess_da", 0.0) * new * (1 - t) * (1 - d["minority"])
        floor = d.get("minimum_tax")
        if floor and d["tax"] < floor and ebt > 0:
            adj -= (floor - d["tax"]) * ebt * (1 - d["minority"])
        attributed = max(0.0, e - div - need)
        equity = equity + e - div - attributed
        year = d["base"] + i + 1
        out.append({"year": Period(year, L(f"bis {end.month:02d}/{end.year + i + 1}", f"to {end.month:02d}/{end.year + i + 1}")) if end else int(year), "growth": g, "revenue": new, "ebit": ebit, "finance": fin, "ebt": ebt,
                    "tax": tax, "tax_rate": t, "net_income": ni, "minorities": mi, "earnings": e, "dividends": div, "reinvestment": min(need, max(0.0, e - div)),
                    "attributed": attributed, "equity": equity, "need": need, "lasting_adj": adj,
                    "cash_adj": d.get("excess_da", 0.0) * new * (1 - t) * (1 - d["minority"]),
                    "capital": max(equity, (d["assets_pct"] or 0.0) * new * d["equity_share"]) if d.get("assets_pct") is not None else equity})
        rev = new
    return out


def user_plan_rows(h: Hist, d: dict, rows: list[dict]) -> list[dict]:
    """Planning figures supplied by the user ([{year, revenue, ebit}]) replace revenue and EBIT; the rest follows the drivers."""
    rev, equity, out = h.get("revenue", d["base"]), h.get("equity_parent", d["base"]), []
    for i, r in enumerate(sorted(rows, key=lambda x: x["year"])):
        if r["year"] != d["base"] + i + 1:
            raise ValueError(f"planning figures must cover the years from {d['base'] + 1} without gaps")
        t = tax_rate(d, i, len(rows))
        dd = {**d, "g0": r["revenue"] / rev - 1, "g_end": r["revenue"] / rev - 1, "margin": r["ebit"] / r["revenue"], "margin0": r["ebit"] / r["revenue"], "base": d["base"] + i, "finance_rev": h.get("revenue", d["base"]),
              "tax": t, "tax0": t}
        hh = Hist([d["base"] + i], {"revenue": {d["base"] + i: rev}, "equity_parent": {d["base"] + i: equity}})
        row = plan(hh, dd, 1)[0]
        out.append(row)
        rev, equity = row["revenue"], row["equity"]
    return out


def value(rows: list[dict], p: Params) -> dict:
    """Capitalised earnings value from planning rows; raises ValueError when the rate is too close to the growth."""
    earnings = [r["earnings"] for r in rows]
    payout = [_div(r["dividends"], r["earnings"]) or 0.0 for r in rows]
    attr = [(_div(r["attributed"], r["earnings"] - r["dividends"]) or 0.0) if r["earnings"] > r["dividends"] else 0.0 for r in rows]
    inp = idw.IdwInputs(earnings=earnings, payout=payout, retained_attribution=attr, base_rate=p.base_rate, beta=p.beta, mrp=p.mrp,
                        growth=p.growth, payout_terminal=p.payout_terminal, equity_book_n=rows[-1].get("capital", rows[-1]["equity"]),
                        earnings_terminal=(rows[-1]["earnings"] + rows[-1].get("lasting_adj", 0.0)) * (1 + p.growth), tax_growth_gains=True,
                        personal_taxes=p.personal_taxes, tax_dividends=p.tax_dividends, tax_gains=p.tax_gains,
                        year0=rows[0]["year"] - 1)
    r = idw.ertragswert(inp)
    k = r["cost_of_equity"]["k"]
    days = (p.valuation_date - p.fy_end).days if p.valuation_date and p.fy_end else 0
    factor = (1 + k) ** (max(0, days) / 365)
    # years in which growth needs more equity than the company earns: the owners pay in the difference
    paid_in = sum(max(0.0, x.get("need", 0.0) - max(x["earnings"], 0.0)) / (1 + k) ** t for t, x in enumerate(rows, start=1))
    operating = (r["value_operating"] - paid_in) * factor
    total = operating + (p.non_operating_assets or 0.0) + (p.other_parts or 0.0)
    return {**r, "technical_value": r["value_operating"], "paid_in": paid_in, "days": max(0, days), "factor": factor, "operating": operating,
            "non_operating": p.non_operating_assets, "other_parts": p.other_parts, "equity_value": total, "per_share": total / p.shares if p.shares else None, "k": k}


def run(h: Hist, p: Params, user_rows: list[dict] | None = None) -> Result:
    d, missing, limits = drivers(h, p.growth, p.statutory_tax)
    d["minimum_tax"] = p.minimum_tax
    for code, val in (("base_rate", p.base_rate), ("mrp", p.mrp), ("beta", p.beta), ("shares", p.shares)):
        if val is None:
            missing.append(code)
    if p.fy_end is None:
        limits.append("fy_end")
    if p.non_operating_assets is None:
        limits.append("non_operating")
    if missing:
        return Result(False, missing, limits, d)
    rows = user_plan_rows(h, d, user_rows) if user_rows else plan(h, d)
    if rows[-1]["earnings"] <= 0:
        return Result(False, ["negative_earnings"], limits, d, rows, None, bool(user_rows))
    try:
        v = value(rows, p)
    except ValueError:
        return Result(False, ["rate_below_growth"], limits, d, rows, None, bool(user_rows))
    return Result(True, [], limits, d, rows, v, bool(user_rows))


def sensitivity(rows: list[dict], p: Params, dk: tuple[float, ...] = (-0.01, -0.005, 0.0, 0.005, 0.01),
                gs: tuple[float, ...] = (0.0, 0.005, 0.01, 0.015, 0.02)) -> dict:
    """Value per share for changes of the base rate (pp) and of the growth deduction. Planning rows stay unchanged."""
    grid = []
    for x in dk:
        line = []
        for g in gs:
            try:
                line.append(value(rows, Params(**{**p.__dict__, "base_rate": p.base_rate + x / ((1 - p.tax_dividends) if p.personal_taxes else 1), "growth": g}))["per_share"])
            except ValueError:
                line.append(None)
        grid.append(line)
    return {"dk": list(dk), "gs": list(gs), "grid": grid}


def drivers_of_value(h: Hist, d: dict, p: Params, base: float) -> list[dict]:
    """Value per share when one input changes; sorted by effect (tornado)."""
    def val(dd: dict, pp: Params) -> float | None:
        try:
            return value(plan(h, dd), pp)["per_share"]
        except ValueError:
            return None

    out = []
    def moved(key: str, x: float) -> dict:
        return {**d, key: d[key] + x, **({"margin0": (d.get("margin0") if d.get("margin0") is not None else d["margin"]) + x} if key == "margin" else {})}

    for key, lo, hi in (("margin", -0.02, 0.02), ("g0", -0.02, 0.02)):
        out.append({"key": key, "low": val(moved(key, lo), p), "high": val(moved(key, hi), p)})
    for key, lo, hi in (("beta", 0.2, -0.2), ("mrp", 0.0075, -0.0075), ("base_rate", 0.005, -0.005), ("growth", -0.005, 0.005)):
        a, b = (Params(**{**p.__dict__, key: getattr(p, key) + x}) for x in (lo, hi))
        out.append({"key": key, "low": val(d, a), "high": val(d, b)})
    out = [o for o in out if o["low"] is not None and o["high"] is not None]
    return sorted(out, key=lambda o: -abs(o["high"] - o["low"]))


def gap_analysis(h: Hist, d: dict, p: Params, per_share: float, price: float) -> dict:
    """What the market price would need, one lever at a time: the implied cost of equity, growth deduction and EBIT margin."""
    def solve(f, lo: float, hi: float) -> float | None:
        a, b = f(lo), f(hi)
        if a is None or b is None or (a - price) * (b - price) > 0:
            return None
        for _ in range(80):
            m = (lo + hi) / 2
            v = f(m)
            if v is None:
                return None
            if (a - price) * (v - price) <= 0:
                hi = m
            else:
                lo, a = m, v
        return (lo + hi) / 2

    def safe(fn):
        def g(x):
            try:
                return fn(x)
            except ValueError:
                return None
        return g

    rows = plan(h, d)
    k = value(rows, p)["k"]
    tax = (1 - p.tax_dividends) if p.personal_taxes else 1.0
    by_k = safe(lambda x: value(rows, Params(**{**p.__dict__, "base_rate": p.base_rate + (x - k) / tax}))["per_share"])
    by_g = safe(lambda x: value(rows, Params(**{**p.__dict__, "growth": x}))["per_share"])
    by_m = safe(lambda x: value(plan(h, {**d, "margin": x, "margin0": x}), p)["per_share"])
    g0 = safe(lambda x: value(plan(h, {**d, "g0": x}), p)["per_share"])
    return {"price": price, "per_share": per_share, "deviation": per_share / price - 1, "k": k,
            "implied_k": solve(by_k, p.growth + 0.0075, 0.25), "implied_g": solve(by_g, -0.02, k - 0.006),
            "implied_margin": solve(by_m, 0.005, 0.6), "implied_g0": solve(g0, -0.1, 0.4)}

# ───────────────────────── scenarios ─────────────────────────

SCENARIOS = ("down", "base", "up")
EDITABLE = {"g0": (-0.30, 0.50), "margin": (-0.2, 0.7), "capex_pct": (0.0, 0.6), "beta": (0.1, 3.0), "base_rate": (0.0, 0.12),
            "mrp": (0.02, 0.12), "growth": (-0.01, 0.035)}


def quantile(xs: list[float], q: float) -> float:
    s = sorted(xs)
    pos = (len(s) - 1) * q
    i = int(pos)
    return s[i] + (s[min(i + 1, len(s) - 1)] - s[i]) * (pos - i)


def scenario_inputs(d: dict, p: Params, beta_se: float | None, outlook: dict | None = None) -> dict[str, dict]:
    """Drivers of the three scenarios by rule. `outlook`: {low, mid, high, kind} growth of the first planning year from the
    company's guidance or a stored consensus; else the company's own history (quartiles of the yearly values)."""
    yoy, ms, cx = d["yoy"], d["all_margins"], d["all_capex"]
    g = outlook["mid"] if outlook else d["g0"]
    g_lo = min(g, outlook["low"] if outlook else (quantile(yoy, 0.25) if len(yoy) >= 3 else g - 0.02))
    g_hi = max(g, outlook["high"] if outlook else (quantile(yoy, 0.75) if len(yoy) >= 3 else g + 0.02))
    if outlook and g_hi - g_lo < 0.005:      # a point estimate: the spread comes from the company's history
        half = (quantile(yoy, 0.75) - quantile(yoy, 0.25)) / 2 if len(yoy) >= 3 else 0.02
        g_lo, g_hi = g - half, g + half
    clip = lambda x: max(-0.10, min(GROWTH_MAX, x))  # noqa: E731
    if not outlook:      # past rates span −10 % to +15 % (as the report says); the confident case is never below the base
        g_lo, g_hi = min(g, max(-0.10, g_lo)), max(g, min(GROWTH_CAP, g_hi))
    m = d["margin"]
    m_lo = min(m, quantile(ms, 0.25)) if len(ms) >= 4 else m - 0.01
    m_hi = max(m, quantile(ms, 0.75)) if len(ms) >= 4 else m + 0.01
    if d.get("margin0") is not None:      # the cautious and the confident case include what the last twelve months show
        m_hi, m_lo = max(m_hi, d["margin0"]), min(m_lo, d["margin0"])
    if {"margin_cycle", "margin_trend"} & set(d.get("rules") or []) and d.get("margin0") is not None and m_lo < 0.75 * m < m:
        m_lo = min(0.75 * m, d["margin0"])                # a level the company left years ago is not the cautious case of today
    if "margin_trend" in (d.get("rules") or []) and d.get("margin0") is not None and m > 0 and m_hi > m / 0.75:
        m_hi = max(m / 0.75, d["margin0"])                # nor, after years in one direction, the confident one
    c = d["capex_pct"]
    c_lo = min(c, quantile(cx, 0.25)) if c is not None and len(cx) >= 4 else c
    c_hi = max(c, quantile(cx, 0.75)) if c is not None and len(cx) >= 4 else c
    b = min(0.3, 2 / 3 * beta_se) if beta_se else 0.1   # one standard error of the regression, adjusted like the beta itself
    common = {"base_rate": p.base_rate, "mrp": p.mrp, "growth": p.growth}
    if m > 0 and m_lo < 0:      # a company that earns money in the base case: losses for ever are no scenario, they are another company
        m_lo = min(0.5 * m, max(d["margin0"], 0.0)) if d.get("margin0") is not None else 0.5 * m
    return {"down": {"g0": clip(g_lo), "margin": m_lo, "capex_pct": c_hi, "beta": p.beta + b, **common},
            "base": {"g0": clip(g), "margin": m, "capex_pct": c, "beta": p.beta, **common},
            "up": {"g0": clip(g_hi), "margin": m_hi, "capex_pct": c_lo, "beta": max(0.1, p.beta - b), **common}}


def clean_overrides(o: dict | None) -> dict[str, dict]:
    """User changes {scenario: {driver: value}}; unknown keys and values outside the allowed range raise ValueError."""
    out: dict[str, dict] = {}
    for sc, vals in (o or {}).items():
        if sc not in SCENARIOS:
            raise ValueError(f"unknown scenario {sc}")
        for k, v in (vals or {}).items():
            if v is None:
                continue
            if k not in EDITABLE:
                raise ValueError(f"unknown driver {k}")
            lo, hi = EDITABLE[k]
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
                raise ValueError(f"{k} must be between {lo} and {hi}")
            out.setdefault(sc, {})[k] = float(v)
    return out


def clean_probabilities(pr: dict | None) -> dict | None:
    """Probabilities exist only when the user sets all three and they add up to 100 %."""
    if not pr:
        return None
    if set(pr) != set(SCENARIOS) or any(not 0 <= v <= 1 for v in pr.values()) or abs(sum(pr.values()) - 1) > 0.001:
        raise ValueError("set all three probabilities; they must add up to 1")
    return dict(pr)


def scenarios(h: Hist, d: dict, p: Params, beta_se: float | None = None, outlook: dict | None = None,
              overrides: dict | None = None, probabilities: dict | None = None) -> dict:
    inputs = scenario_inputs(d, p, beta_se, outlook)
    over = clean_overrides(overrides)
    # where growth costs more than it brings (return below the cost of capital), the cautious case is the one with more growth
    def worth(x: dict) -> float:
        try:
            dd = {**d, "g0": x["g0"], "margin": x["margin"], "g_end": x["growth"], "capex_pct": x["capex_pct"] if d["da_pct"] is not None else None}
            return value(plan(h, dd), Params(**{**p.__dict__, **{k: x[k] for k in ("beta", "base_rate", "mrp", "growth")}}))["equity_value"]
        except ValueError:
            return float("-inf")

    # a growth rate that would turn the cautious case into the better one (or the confident one into the worse) is not used; growth stays at the base
    for s, best in (("down", min), ("up", max)):
        own, mid = ({**inputs[s], "g0": inputs[k]["g0"]} for k in (s, "base"))
        a, b = worth(own), worth(mid)
        inputs[s]["g0"] = own["g0"] if a > 0 and best(a, b) == a else mid["g0"]
    out: dict = {"items": {}, "changed": over, "probabilities": clean_probabilities(probabilities), "weighted": None}
    for sc in SCENARIOS:
        x = {**inputs[sc], **over.get(sc, {})}
        pp = Params(**{**p.__dict__, **{k: x[k] for k in ("beta", "base_rate", "mrp", "growth")}})
        # depreciation is planned as before; user-set investment needs a known depreciation
        dd = {**d, "g0": x["g0"], "margin": x["margin"], "g_end": x["growth"], **({"margin0": x["margin"]} if "margin" in over.get(sc, {}) else {}),
              "capex_pct": x["capex_pct"] if d["da_pct"] is not None else None}
        rows = plan(h, dd)
        try:
            v = value(rows, pp) if rows[-1]["earnings"] > 0 else None
        except ValueError:
            v = None
        if v and v["equity_value"] <= 0:      # the plan locks up more than it earns: not a value, and not shown as one
            v = None
        out["items"][sc] = {"drivers": x, "rows": rows, "k": v["k"] if v else None, "per_share": v["per_share"] if v else None,
                            "equity_value": v["equity_value"] if v else None, "params": pp, "d": dd, "value": v}
    ps = {sc: out["items"][sc]["per_share"] for sc in SCENARIOS}
    if out["probabilities"] and all(v is not None for v in ps.values()):
        out["weighted"] = sum(out["probabilities"][sc] * ps[sc] for sc in SCENARIOS)
    return out
