"""Dividend per share history, computed on demand from XBRL facts already in `xbrl_facts`.

    .venv/bin/python -m app.dividends          # coverage report

Concepts (priority per standard):
  us-gaap   CommonStockDividendsPerShareDeclared, then CommonStockDividendsPerShareCashPaid
            (annual = duration 330-380 days; if only quarters exist, the four quarters of a fiscal year are summed)
  ifrs-full DividendsProposedOrDeclaredBeforeFinancialStatementsAuthorisedForIssueButNotRecognisedAsDistributionToOwnersPerShare
            (dividend proposed FOR the fiscal year) and DividendsRecognisedAsDistributionsToOwnersPerShare
            (dividend PAID during the fiscal year, i.e. usually for the previous year)
Years without such facts are filled, in this order, from
  - the standardised line item dividends_per_share (financial_values, e.g. read from the annual report PDF), as the
    dividend FOR the fiscal year;
  - cash dividends by ex-date from the opt-in price provider (price_dividends, yfinance only, see app.prices), summed
    per calendar year of the ex-date, as the dividend PAID in that year. These carry the provider's attribution and,
    like prices, are shown only and never exported. German issuers file ESEF reports with the Unternehmensregister,
    which is not automated (ADR-0004), so for most of them this is the only per-share history available.
Payout ratio = dividend per share / basic EPS of the same fiscal year (standardised value), when both exist.
Yield needs a share price: we have no licensed price source, so the web asks the user for a price.
"""
from collections import defaultdict
from datetime import date

from app.db import connect
from app.i18n import pick, tl

US = ("CommonStockDividendsPerShareDeclared", "CommonStockDividendsPerShareCashPaid")
IFRS_FOR_YEAR = "DividendsProposedOrDeclaredBeforeFinancialStatementsAuthorisedForIssueButNotRecognisedAsDistributionToOwnersPerShare"
IFRS_PAID = "DividendsRecognisedAsDistributionsToOwnersPerShare"
ATTRIBUTION = {
    "xbrl": ("Dividends: XBRL facts of the company's filings", "Dividenden: XBRL-Angaben aus den Berichten des Unternehmens"),
    "standardised": ("Dividends: standardised figures from the company's reports",
                     "Dividenden: standardisierte Kennzahlen aus den Berichten des Unternehmens"),
    "yfinance": ("Dividends: Yahoo Finance via yfinance (ex-dates, split-adjusted) — personal/educational use; not redistributed",
                 "Dividenden: Yahoo Finance über yfinance (Ex-Tage, um Splits bereinigt) — nur für private Zwecke und "
                 "Bildungszwecke; keine Weitergabe"),
}


def dividend_history(conn, company_id: str) -> dict:
    facts = conn.execute(
        """select x.taxonomy, x.concept, x.period_start, x.period_end, x.value::float8 as value, x.unit,
                  x.filing_id::text, f.released_at
           from xbrl_facts x join filings f on f.id = x.filing_id
           where x.company_id = %s and x.dimensions = '{}'::jsonb and x.value is not null
             and x.concept = any(%s)
           order by f.released_at""",
        (company_id, list(US) + [IFRS_FOR_YEAR, IFRS_PAID])).fetchall()
    # latest filing wins for the same period (restatements, comparatives)
    best: dict[tuple, dict] = {}
    for r in facts:
        best[(r["concept"], r["period_start"], r["period_end"])] = r
    years: dict[int, dict] = defaultdict(dict)
    quarters: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for (concept, start, end), r in best.items():
        days = (end - start).days if start else None
        ccy = (r["unit"] or "").split("/")[0].replace("iso4217:", "") or None
        point = {"value": r["value"], "currency": ccy, "source_filing_id": r["filing_id"], "concept": f"{r['taxonomy']}:{concept}",
                 "period_end": end.isoformat()}
        if days is not None and 330 <= days <= 380:
            key = "for_year" if concept in (US[0], IFRS_FOR_YEAR) else "paid_in_year"
            if concept == US[1]:
                key = "paid_in_year"
            years[end.year].setdefault(key, point)
        elif days is not None and 80 <= days <= 100 and concept in US:
            quarters[(concept, end.year)].append(point)
    # US quarterly-only reporters: sum four quarters of a calendar year as a fallback
    for (concept, yr), qs in quarters.items():
        key = "for_year" if concept == US[0] else "paid_in_year"
        if key not in years[yr] and len(qs) == 4:
            years[yr][key] = {**qs[-1], "value": round(sum(q["value"] for q in qs), 6),
                              "method": tl("sum of 4 quarters", "Summe von 4 Quartalen")}
    sources = {"xbrl"} if any(years.values()) else set()
    std = conn.execute(
        """select fiscal_year, period_end, value::float8 as value, currency, method, source_filing_id::text
           from financial_values where company_id = %s and line_item_code = 'dividends_per_share'
             and fiscal_period = 'FY' and known_to is null and value > 0""", (company_id,)).fetchall()
    for r in std:
        if not years[r["fiscal_year"]].get("for_year"):
            years[r["fiscal_year"]]["for_year"] = {
                "value": r["value"], "currency": r["currency"], "source_filing_id": r["source_filing_id"],
                "concept": "standardised:dividends_per_share", "period_end": r["period_end"].isoformat(),
                "method": r["method"]}
            sources.add("standardised")
    has_table = conn.execute("select to_regclass('price_dividends') is not null as ok").fetchone()["ok"]  # migration 0050
    events = [] if not has_table else conn.execute(
        """select d.ex_date, d.amount::float8 as amount, d.currency, d.provider from price_dividends d
           join price_symbols s on s.company_id = d.company_id and s.provider = d.provider and s.status = 'ok'
           where d.company_id = %s order by d.ex_date""", (company_id,)).fetchall()
    for yr, point in provider_years(events, date.today()).items():
        if not years[yr].get("for_year") and not years[yr].get("paid_in_year"):
            years[yr]["paid_in_year"] = point
            sources.add(point["provider"])
    years = {y: v for y, v in years.items() if v}
    eps = {r["fiscal_year"]: float(r["value"]) for r in conn.execute(
        """select fiscal_year, value from financial_values where company_id = %s and line_item_code = 'eps_basic'
           and fiscal_period = 'FY' and known_to is null""", (company_id,)).fetchall()}
    out = []
    for yr in sorted(years):
        y = years[yr]
        dps = (y.get("for_year") or y.get("paid_in_year") or {}).get("value")
        payout = round(dps / eps[yr], 4) if dps is not None and eps.get(yr) and eps[yr] > 0 else None
        out.append({"fiscal_year": yr, "dividend_for_year": y.get("for_year"), "dividend_paid_in_year": y.get("paid_in_year"),
                    "eps_basic": eps.get(yr), "payout_ratio": payout})
    # growth of the per-share dividend (for-year series, else paid-in-year)
    series = [(r["fiscal_year"], (r["dividend_for_year"] or r["dividend_paid_in_year"] or {}).get("value")) for r in out]
    series = [(y, v) for y, v in series if v]
    # values are not split-adjusted: start the growth series after the last drop of more than 40 % (likely split)
    split_hint = None
    for i in range(1, len(series)):
        if series[i][1] < 0.6 * series[i - 1][1]:
            split_hint = series[i][0]
    if split_hint:
        series = [(y, v) for y, v in series if y >= split_hint]
    cagr = None
    if len(series) >= 2 and series[0][1] > 0:
        n = series[-1][0] - series[0][0]
        if n > 0:
            cagr = round((series[-1][1] / series[0][1]) ** (1 / n) - 1, 4)
    return {"years": out, "dividend_cagr": cagr, "cagr_span": [series[0][0], series[-1][0]] if cagr is not None else None,
            "possible_split_year": split_hint, "sources": sorted(sources),
            "attribution": [pick(ATTRIBUTION[s]) for s in sorted(sources) if s in ATTRIBUTION],
            "note": tl("Per-share values as reported (not split-adjusted; price-provider values are adjusted by the provider). "
                       "Yield needs a share price; enter one in the web app. Payout = dividend per share / basic EPS.",
                       "Werte je Aktie wie berichtet (nicht um Splits bereinigt; Werte des Kursanbieters bereinigt der Anbieter). "
                       "Für die Rendite wird ein Aktienkurs gebraucht; er lässt sich in der Web-App eingeben. "
                       "Ausschüttungsquote = Dividende je Aktie / unverwässertes Ergebnis je Aktie.")}


def provider_years(events: list[dict], today: date) -> dict[int, dict]:
    """Cash dividends by ex-date -> one point per calendar year (sum of the year's payments). The current year is
    marked partial: further payments may follow."""
    by_year: dict[int, list[dict]] = defaultdict(list)
    for e in events:
        if e["amount"] and e["amount"] > 0:
            by_year[e["ex_date"].year].append(e)
    out = {}
    for yr, es in sorted(by_year.items()):
        out[yr] = {"value": round(sum(e["amount"] for e in es), 6), "currency": (es[-1]["currency"] or "").strip() or None,
                   "source_filing_id": None, "concept": f"{es[-1]['provider']}:cash_dividends",
                   "period_end": es[-1]["ex_date"].isoformat(), "provider": es[-1]["provider"],
                   "method": tl(f"sum of {len(es)} cash dividend(s) with ex-date in {yr}",
                                f"Summe von {len(es)} Bardividende(n) mit Ex-Tag in {yr}"),
                   "ex_dates": [e["ex_date"].isoformat() for e in es], "partial": yr >= today.year}
    return out


def main() -> None:
    with connect() as conn:
        ids = [r["company_id"] for r in conn.execute(
            "select distinct company_id::text from xbrl_facts where concept = any(%s)", (list(US) + [IFRS_FOR_YEAR, IFRS_PAID],)).fetchall()]
        with_data = sum(1 for cid in ids if dividend_history(conn, cid)["years"])
    print(f"companies with dividend facts: {len(ids)}, with a usable history: {with_data}")


if __name__ == "__main__":
    main()
