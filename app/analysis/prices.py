"""Share prices for the analysis engine: stored end-of-day prices (opt-in provider) and user-supplied prices.

Order of precedence: a price the user enters (URL parameter, pasted CSV, request body) > stored prices in
`price_bars` (only when an instance operator enabled a price provider, e.g. PRICES_PROVIDER=yfinance; personal and
educational use, never exported) > nothing. Stored prices in another currency than the reporting currency are
converted with ECB euro reference rates (cross rates via EUR); without a usable rate they are not used, and the
response says so.

A later licensed source plugs in by implementing `PriceProvider` and registering it in `PROVIDERS`:

    class MyVendor:
        key = "my_vendor"
        label = "My Vendor end-of-day prices"
        licence = "licensed, internal use only"
        def history(self, company: dict, start: date | None, end: date | None) -> list[PricePoint]: ...

The analysis endpoints accept prices as request input; a provider would only pre-fill them.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from app.i18n import pick, tl
from app.macro.sources import ECB_FX_COUNTRY


@dataclass(frozen=True)
class PricePoint:
    day: date
    price: float
    currency: str | None = None


class PriceProvider(Protocol):
    key: str
    label: str
    licence: str

    def history(self, company: dict, start: date | None = None, end: date | None = None) -> list[PricePoint]: ...


class ManualPrices:
    """User-supplied prices: parses `date,price` lines (ISO date; comma, semicolon or tab separated; header optional)."""

    key = "manual"
    label = "Prices entered by the user"
    licence = "user-supplied; not stored"

    def __init__(self, text: str = "", currency: str | None = None):
        self.points = self.parse(text, currency)

    @staticmethod
    def parse(text: str, currency: str | None = None, max_rows: int = 5000) -> list[PricePoint]:
        out: list[PricePoint] = []
        sample = text[:2000]
        delim = ";" if sample.count(";") > sample.count(",") else ("\t" if "\t" in sample else ",")
        for row in csv.reader(io.StringIO(text), delimiter=delim):
            if len(row) < 2:
                continue
            try:
                d = date.fromisoformat(row[0].strip()[:10])
                p = float(row[1].strip().replace(" ", ""))
            except ValueError:
                continue  # header or malformed line
            if p > 0:
                out.append(PricePoint(d, p, currency))
            if len(out) >= max_rows:
                break
        return sorted(out, key=lambda x: x.day)

    def history(self, company: dict, start: date | None = None, end: date | None = None) -> list[PricePoint]:
        return [p for p in self.points if (start is None or p.day >= start) and (end is None or p.day <= end)]


# ───────────────────────── stored prices (price_bars) ─────────────────────────

# ECB euro reference rates loaded by app.macro (series ecb.fx_vs_eur.<country>, app.macro.sources.FX)
# (ECB_FX_COUNTRY: currency -> country of the series, the one table of app.macro.sources)
# currencies the ECB does not publish but whose central bank holds a fixed peg to the US dollar (units per USD): the
# rate is the peg times the ECB's USD rate. Saudi riyal: SAMA peg 3.75 since 1986. Without a reference rate and
# without a peg (New Taiwan dollar) a price is not converted: blank, never a guess.
USD_PEGS = {"SAR": 3.75}
# minor units as providers quote them: pence (London), South African cents (Johannesburg), agorot (Tel Aviv)
MINOR_UNITS = {"GBp": ("GBP", 100.0), "GBX": ("GBP", 100.0), "ZAc": ("ZAR", 100.0), "ZAC": ("ZAR", 100.0),
               "ILA": ("ILS", 100.0)}


def normalise_currency(code: str | None) -> tuple[str | None, float]:
    """Quote currency -> (ISO currency, divisor). London quotes in pence ('GBp') become GBP / 100."""
    if not code:
        return None, 1.0
    if code in MINOR_UNITS:
        return MINOR_UNITS[code]
    return code.upper(), 1.0


def per_eur(conn, currency: str, on: date) -> tuple[float, date] | None:
    """Units of `currency` per EUR on or before `on` (ECB reference rate, latest observation <= on)."""
    if currency == "EUR":
        return 1.0, on
    if currency in USD_PEGS:
        usd = per_eur(conn, "USD", on)
        return (usd[0] * USD_PEGS[currency], usd[1]) if usd else None
    sid = "ecb.eurusd" if currency == "USD" else (f"ecb.fx_vs_eur.{ECB_FX_COUNTRY[currency]}" if currency in ECB_FX_COUNTRY else None)
    if not sid:
        return None
    r = conn.execute("select period, value::float8 as v from macro_observations where series_id = %s and period <= %s "
                     "order by period desc limit 1", (sid, on)).fetchone()
    if not r:  # rate history starts later than the price: use the earliest rate only if within 45 days
        r = conn.execute("select period, value::float8 as v from macro_observations where series_id = %s and period > %s "
                         "order by period limit 1", (sid, on)).fetchone()
        if not r or (r["period"] - on).days > 45:
            return None
    return r["v"], r["period"]


def fx_factor(conn, from_ccy: str, to_ccy: str, on: date) -> tuple[float, str] | None:
    """Multiply an amount in `from_ccy` by the factor to get `to_ccy` (cross rate via EUR). Returns (factor, basis)."""
    if from_ccy == to_ccy:
        return 1.0, "same currency"
    a, b = per_eur(conn, from_ccy, on), per_eur(conn, to_ccy, on)
    if not a or not b:
        return None
    return b[0] / a[0], f"ECB reference rates ({from_ccy}/EUR {a[1].isoformat()}, {to_ccy}/EUR {b[1].isoformat()})"


class StoredPrices:
    """End-of-day prices loaded by the opt-in price provider (`python -m app.prices`). Never exported."""

    key = "stored"
    label = "Stored end-of-day prices (opt-in provider)"
    licence = "provider terms (yfinance: personal and educational use); not redistributed"

    def __init__(self, conn, company_id: str, reporting_currency: str | None = None):
        self.conn, self.company_id, self.reporting_currency = conn, company_id, reporting_currency
        self.symbol = conn.execute(
            "select symbol, currency, provider from price_symbols where company_id = %s and status = 'ok'", (company_id,)).fetchone()

    @property
    def available(self) -> bool:
        return self.symbol is not None

    def _convert(self, price: float, quote_ccy: str | None, on: date) -> tuple[float | None, dict]:
        iso, div = normalise_currency(quote_ccy)
        price = price / div
        info = {"quote_currency": quote_ccy, "currency": iso}
        target = (self.reporting_currency or "").upper() or None
        if not iso or not target or iso == target:
            return price, info
        sym = (self.symbol or {}).get("symbol") or ""
        if iso == "USD" and "." not in sym:
            # a US quote for a company reporting in another currency is usually an ADR: one ADR can stand for several
            # (or a fraction of an) ordinary share, and the ratio is not in our data, so per-share comparisons would be wrong
            info["note"] = tl(f"{sym} is a US listing (likely an ADR) of a company reporting in {target}; the depositary ratio "
                              "is unknown, so the price is not used. Enter the home-market price instead.",
                              f"{sym} ist eine US-Notierung (wahrscheinlich ein ADR) eines Unternehmens, das in {target} "
                              "berichtet; das Umtauschverhältnis ist unbekannt, daher wird der Kurs nicht verwendet. "
                              "Stattdessen den Kurs am Heimatmarkt eingeben.")
            return None, info
        fx = fx_factor(self.conn, iso, target, on)
        if not fx:
            info["note"] = tl(f"Price is quoted in {iso}, figures are reported in {target}, and no ECB rate is available: price not used.",
                              f"Der Kurs notiert in {iso}, die Zahlen werden in {target} berichtet, und es gibt keinen "
                              "EZB-Referenzkurs: Kurs nicht verwendet.")
            return None, info
        info.update({"currency": target, "converted_from": iso, "fx_factor": fx[0], "fx_basis": fx[1]})
        return price * fx[0], info

    def latest(self) -> dict | None:
        """Latest close (converted to the reporting currency when needed) with its date and source."""
        if not self.symbol:
            return None
        r = self.conn.execute("select date, close::float8 as close from price_bars where company_id = %s and provider = %s "
                              "order by date desc limit 1", (self.company_id, self.symbol["provider"])).fetchone()
        if not r:
            return None
        from app.prices import ATTRIBUTION
        price, info = self._convert(r["close"], self.symbol["currency"], r["date"])
        return {"price": price, "close_quoted": r["close"], "date": r["date"].isoformat(), "symbol": self.symbol["symbol"],
                "provider": self.symbol["provider"], "attribution": pick(ATTRIBUTION.get(self.symbol["provider"])),
                "source": "stored", "exported": False, **info}

    def history(self, company: dict | None = None, start: date | None = None, end: date | None = None,
                weekly: bool = True, total_return: bool = False) -> list[PricePoint]:
        """Weekly closes. Default: close (split-adjusted by the provider, not dividend-adjusted), comparable with per-share
        values; total_return=True uses adj_close (splits and dividends)."""
        if not self.symbol:
            return []
        rows = self.conn.execute(
            f"""select date, {"coalesce(adj_close, close)" if total_return else "close"}::float8 as px from price_bars where company_id = %s and provider = %s
                 and (%s::date is null or date >= %s::date) and (%s::date is null or date <= %s::date) order by date""",
            (self.company_id, self.symbol["provider"], start, start, end, end)).fetchall()
        if weekly:
            last: dict[tuple[int, int], dict] = {}
            for r in rows:
                last[r["date"].isocalendar()[:2]] = r
            rows = list(last.values())
        out, cache = [], {}
        for r in rows:
            month = r["date"].replace(day=1)
            if month not in cache:  # one FX lookup per month keeps the history cheap
                cache[month] = self._convert(1.0, self.symbol["currency"], r["date"])[0]
            f = cache[month]
            if f is not None:
                out.append(PricePoint(r["date"], r["px"] * f, (self.reporting_currency or self.symbol["currency"])))
        return out


def market_snapshot(conn, company_id: str, reporting_currency: str | None) -> dict | None:
    """Latest stored price in the reporting currency, or None when this instance has no usable price for the company."""
    sp = StoredPrices(conn, company_id, reporting_currency)
    return sp.latest() if sp.available else None


PROVIDERS: dict[str, type] = {"manual": ManualPrices, "stored": StoredPrices}


def implausible_market_cap(market_cap: float | None, net_income: float | None = None, revenue: float | None = None,
                           equity: float | None = None, price: float | None = None, eps: float | None = None) -> str | None:
    """Reason string when price × shares cannot be right, else None.

    Typical causes: a stock split after the last fiscal year (post-split price × pre-split shares), a preferred or
    secondary share class as the listed symbol, or a share count reported in thousands. Bounds are deliberately
    wide (P/E 2–1000, P/S 0.01–200, P/B 0.02–500) so that only order-of-magnitude errors are caught."""
    if price and eps and eps > 0 and not (2 <= price / eps <= 1000):
        return tl(f"price / diluted EPS = {price / eps:.3g}, outside 2–1000: price and per-share figures do not match "
                  "(split after the fiscal year or another share class). Market values not used.",
                  f"Kurs / verwässertes Ergebnis je Aktie = {f'{price / eps:.3g}'.replace('.', ',')}, außerhalb von 2–1000: "
                  "Kurs und Werte je Aktie passen nicht zusammen (Aktiensplit nach dem Geschäftsjahr oder andere "
                  "Aktiengattung). Marktwerte nicht verwendet.")
    if not market_cap or market_cap <= 0:
        return None
    checks = [("P/E", net_income, 2, 1000, lambda x: x > 0), ("P/S", revenue, 0.01, 200, lambda x: x > 0),
              ("P/B", equity, 0.02, 500, lambda x: x > 0)]
    label_de = {"P/E": "KGV", "P/S": "KUV", "P/B": "KBV"}
    for label, base, lo, hi, ok in checks:
        if base is not None and ok(base):
            m = market_cap / base
            if m < lo or m > hi:
                return tl(f"price × shares gives {label} {m:.3g}, outside {lo}–{hi}: the share count probably does not match "
                          "the listed share (split after the fiscal year, other share class, or units). Market values not used.",
                          f"Kurs × Aktienzahl ergibt {label_de[label]} {f'{m:.3g}'.replace('.', ',')}, außerhalb von "
                          f"{str(lo).replace('.', ',')}–{hi}: die Aktienzahl passt wahrscheinlich nicht zur notierten Aktie "
                          "(Aktiensplit nach dem Geschäftsjahr, andere Aktiengattung oder Einheiten). Marktwerte nicht verwendet.")
    return None
