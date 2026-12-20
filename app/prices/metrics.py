"""Market metrics from price + our fundamentals (pure functions, each with its formula)."""
from __future__ import annotations

from app.i18n import tl


def safe_div(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or b == 0:
        return None
    return a / b


def market_metrics(close: float | None, shares: float | None, f: dict[str, float | None]) -> list[dict]:
    """`f`: latest annual fundamentals (net_income_parent or net_income, equity_parent or total_equity,
    net_debt, total_debt, cash, ebitda, dividends_per_share, eps_diluted). Returns metric dicts."""
    mcap = close * shares if close is not None and shares else None
    ni = f.get("net_income_parent") if f.get("net_income_parent") is not None else f.get("net_income")
    eq = f.get("equity_parent") if f.get("equity_parent") is not None else f.get("total_equity")
    nd = f.get("net_debt")
    if nd is None and f.get("total_debt") is not None and f.get("cash") is not None:
        nd = f["total_debt"] - f["cash"]
    ev = mcap + nd if mcap is not None and nd is not None else None
    eps = f.get("eps_diluted")
    pe = safe_div(close, eps) if eps and eps > 0 else (safe_div(mcap, ni) if ni and ni > 0 else None)
    out = [
        {"code": "market_cap", "label": tl("Market cap", "Marktkapitalisierung"), "value": mcap, "unit": "currency",
         "formula": tl("close × shares outstanding", "Schlusskurs × ausstehende Aktien")},
        {"code": "pe", "label": tl("P/E", "KGV"), "value": pe, "unit": "x",
         "formula": tl("close / diluted EPS (or market cap / net income attributable to owners); only when earnings > 0",
                       "Schlusskurs / verwässertes Ergebnis je Aktie (oder Marktkapitalisierung / den Eigentümern zurechenbarer "
                       "Jahresüberschuss); nur bei Gewinn > 0")},
        {"code": "pb", "label": tl("P/B", "KBV"), "value": safe_div(mcap, eq) if eq and eq > 0 else None, "unit": "x",
         "formula": tl("market cap / equity attributable to owners", "Marktkapitalisierung / den Eigentümern zurechenbares Eigenkapital")},
        {"code": "ev", "label": tl("Enterprise value", "Unternehmenswert (EV)"), "value": ev, "unit": "currency",
         "formula": tl("market cap + net debt", "Marktkapitalisierung + Nettofinanzverschuldung")},
        {"code": "ev_ebitda", "label": "EV/EBITDA", "value": safe_div(ev, f.get("ebitda")) if f.get("ebitda") and f["ebitda"] > 0 else None,
         "unit": "x", "formula": tl("enterprise value / EBITDA", "Unternehmenswert / EBITDA")},
        {"code": "dividend_yield", "label": tl("Dividend yield", "Dividendenrendite"), "value": safe_div(f.get("dividends_per_share"), close), "unit": "ratio",
         "formula": tl("dividends per share (last fiscal year) / close", "Dividende je Aktie (letztes Geschäftsjahr) / Schlusskurs")},
    ]
    return out


# line items read in addition to the direct inputs, for derive_inputs()
DERIVED_CODES = ["eps_basic", "shares_weighted_basic", "ebit", "operating_income", "depreciation_amortisation",
                 "cf_depreciation_amortisation", "net_income_nci"]
PER_SHARE_CODES = {"shares_outstanding", "shares_weighted_diluted", "shares_weighted_basic", "eps_diluted", "eps_basic",
                   "dividends_per_share"}


def derive_inputs(f: dict[str, float | None]) -> tuple[dict[str, float | None], float | None, list[str]]:
    """Fill inputs the standardised figures lack from figures they have (reports read from PDF often give basic EPS
    and operating income but no share count or EBITDA line). Returns (figures, shares, notes naming each derivation)."""
    g = dict(f)
    notes = []
    if g.get("eps_diluted") is None and g.get("eps_basic") is not None:
        g["eps_diluted"] = g["eps_basic"]
        notes.append(tl("P/E uses basic EPS: diluted EPS is not in the standardised figures.",
                        "Das KGV beruht auf dem unverwässerten Ergebnis je Aktie: das verwässerte fehlt in den standardisierten Werten."))
    if g.get("net_income_parent") is None and g.get("net_income") is not None and g.get("net_income_nci") is not None:
        # net income less the non-controlling interests' share is the owners' share (an identity of the statement)
        g["net_income_parent"] = g["net_income"] - g["net_income_nci"]
        notes.append(tl("Net income attributable to owners = net income − non-controlling interests' share.",
                        "Den Eigentümern zurechenbarer Jahresüberschuss = Jahresüberschuss − Anteil nicht beherrschender Gesellschafter."))
    shares = g.get("shares_outstanding") or g.get("shares_weighted_diluted") or g.get("shares_weighted_basic")
    if not shares:
        ni, eps = g.get("net_income_parent"), g.get("eps_basic")
        if ni and eps and ni / eps > 0:
            shares = ni / eps
            notes.append(tl("Shares estimated as net income attributable to owners / basic EPS (weighted average shares of "
                            "the fiscal year): the share count is not in the standardised figures.",
                            "Aktienzahl geschätzt als den Eigentümern zurechenbarer Jahresüberschuss / unverwässertes Ergebnis je "
                            "Aktie (gewichteter Durchschnitt des Geschäftsjahres): die Aktienzahl fehlt in den standardisierten Werten."))
    if g.get("ebitda") is None:
        ebit = g.get("ebit") if g.get("ebit") is not None else g.get("operating_income")
        da = g.get("depreciation_amortisation") if g.get("depreciation_amortisation") is not None else g.get("cf_depreciation_amortisation")
        if ebit is not None and da is not None:
            g["ebitda"] = ebit + abs(da)
            notes.append(tl("EBITDA = operating result + depreciation and amortisation: no EBITDA line in the standardised figures.",
                            "EBITDA = Betriebsergebnis + Abschreibungen: keine EBITDA-Zeile in den standardisierten Werten."))
    return g, shares, notes


def range_52w(bars: list[tuple[str, float]]) -> tuple[float | None, float | None]:
    """bars: (iso date, close) for the last 52 weeks."""
    closes = [c for _, c in bars if c is not None]
    return (min(closes), max(closes)) if closes else (None, None)


def split_factors(years: dict[int, dict[str, float | None]]) -> dict[int, float]:
    """{fiscal year: factor} to put each year's per-share figures on today's share basis (prices are split-adjusted, the
    figures as first published are not). A split shows in the data itself: the share count jumps between two fiscal years
    by close to a whole factor n >= 2 (or 1/n, a reverse split) while net income moves far less, and EPS falls by about
    the same factor. Buy-backs and issues move the count by a few per cent a year, never by a whole multiple. Pure."""
    def shares(f):
        return f.get("shares_weighted_diluted") or f.get("shares_outstanding") or f.get("shares_weighted_basic")
    ys = sorted(y for y, f in years.items() if shares(f))
    step: dict[int, float] = {}
    for a, b in zip(ys, ys[1:]):
        fa, fb = years[a], years[b]
        r = shares(fb) / shares(fa)
        k = r if r >= 1 else 1 / r
        n = round(k)
        if n < 2 or abs(k / n - 1) > 0.12:
            continue
        ni_a, ni_b = fa.get("net_income_parent") or fa.get("net_income"), fb.get("net_income_parent") or fb.get("net_income")
        if ni_a and ni_b and not (0.5 <= ni_b / ni_a <= 2) :
            continue                      # earnings moved as much as the count: a merger or an issue, not a split
        eps_a, eps_b = fa.get("eps_diluted") or fa.get("eps_basic"), fb.get("eps_diluted") or fb.get("eps_basic")
        if eps_a and eps_b and eps_a > 0 and eps_b > 0:
            e = eps_a / eps_b if r >= 1 else eps_b / eps_a
            if not (n / 2 <= e <= n * 2):
                continue                  # EPS did not move with the count
        step[b] = float(n) if r >= 1 else 1 / n
    out, f = {}, 1.0
    for y in sorted(years, reverse=True):
        out[y] = f
        f *= step.get(y, 1.0)            # a split between y-1 and y applies to y-1 and earlier
    return out


def on_today_basis(f: dict[str, float | None], factor: float) -> dict[str, float | None]:
    """Per-share figures divided, share counts multiplied by the split factor. Pure."""
    if factor == 1:
        return f
    g = dict(f)
    for k, v in f.items():
        if v is None:
            continue
        if k.startswith("eps") or k.endswith("_per_share") or k == "dps":
            g[k] = v / factor
        elif k.startswith("shares_"):
            g[k] = v * factor
    return g
