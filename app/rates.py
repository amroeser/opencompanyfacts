"""Daily FX reference rates and government yield curves from central banks and the US Treasury.

    .venv/bin/python -m app.rates                       # incremental (first run loads the full history)
    .venv/bin/python -m app.rates --only fx,ecb,bbk,ust  # a subset of the sources
    .venv/bin/python -m app.rates --since 2020-01-01     # reload from a date

What is stored
  fx_rates            ECB euro foreign exchange reference rates for every currency the ECB publishes (about 30),
                      daily since 1999 (published around 16:00 CET on TARGET working days). Rates against another
                      base (e.g. USD/JPY) are computed in the API from two euro rates; the ECB publishes only the
                      euro rates, and the API says so in every cross-rate response.
  yield_curves        one row per curve (source, URL, licence, kind)
  yield_curve_points  curve, day, tenor in months, value in per cent:
     ecb_aaa   euro area AAA-rated central government bonds, Svensson spot rates 3M..30Y (ECB YC, since 2004)
     ecb_all   euro area all central government bonds, same tenors
     bbk_bund  German Federal securities, zero-coupon yields from the Bundesbank term structure, 1Y..30Y
     ust_par   US Treasury daily par yield curve (CMT), 1M..30Y (since 1990)

Sources and terms (checked 2026-11-30)
  ECB Data Portal API (data-api.ecb.europa.eu)          reuse permitted with attribution "Source: ECB"; robots.txt allows /service/
  Deutsche Bundesbank time-series API                   free use with the source "Deutsche Bundesbank"; no robots.txt (404)
    (api.statistiken.bundesbank.de)
  US Department of the Treasury (home.treasury.gov)     US public domain
Requests go through app.regulation.fetch.get: robots.txt per host, at least 5 s between requests to one host,
backoff on 429/5xx, 401/403 stop the source. Each source fails on its own; the run prints what it stored.
Incremental runs re-read the last 40 days (late corrections are upserted). Parsers are pure functions (tests).
"""
from __future__ import annotations

import argparse
import csv
import io
import re
import sys
from datetime import date, timedelta

from app.db import connect

ECB_DATA = "https://data-api.ecb.europa.eu/service/data/{flow}/{key}?format=csvdata&detail=dataonly&startPeriod={start}"
BBK_DATA = "https://api.statistiken.bundesbank.de/rest/data/BBSIS/{key}?format=csv&lang=en&startPeriod={start}"
UST_CSV = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{year}/all"
           "?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv")

ECB_LIC = "ECB statistics, reuse permitted with attribution (Source: ECB)"
BBK_LIC = "Deutsche Bundesbank statistics, free use with source attribution (Source: Deutsche Bundesbank)"
PD_LIC = "US public domain"

ECB_TENORS = ("3M", "6M", "1Y", "2Y", "3Y", "5Y", "7Y", "10Y", "15Y", "20Y", "30Y")
BBK_YEARS = (1, 2, 3, 5, 7, 10, 15, 20, 30)

# id, label, source, source_url, licence, kind, currency, country, first day of the full history
CURVES = [
    ("ecb_aaa", "Euro area AAA government bonds (spot rates)", "European Central Bank",
     "https://data.ecb.europa.eu/data/datasets/YC", ECB_LIC, "spot", "EUR", "EA", date(2004, 9, 6)),
    ("ecb_all", "Euro area all government bonds (spot rates)", "European Central Bank",
     "https://data.ecb.europa.eu/data/datasets/YC", ECB_LIC, "spot", "EUR", "EA", date(2004, 9, 6)),
    ("bbk_bund", "German Federal securities (zero-coupon yields)", "Deutsche Bundesbank",
     "https://www.bundesbank.de/en/statistics/money-and-capital-markets/interest-rates-and-yields/term-structure-of-interest-rates",
     BBK_LIC, "zero", "EUR", "DE", date(1997, 8, 1)),
    ("ust_par", "US Treasury par yield curve (CMT)", "US Department of the Treasury",
     "https://home.treasury.gov/resource-center/data-chart-center/interest-rates", PD_LIC, "par", "USD", "US", date(1990, 1, 2)),
]
ECB_CURVE = {"G_N_A": "ecb_aaa", "G_N_C": "ecb_all"}
# German texts of the curves and licences above (the API shows them in the request's language, app.i18n)
CURVE_LABEL_DE = {
    "ecb_aaa": "Euroraum, Staatsanleihen mit AAA-Rating (Kassazinssätze)",
    "ecb_all": "Euroraum, alle Staatsanleihen (Kassazinssätze)",
    "bbk_bund": "Bundeswertpapiere (Nullkuponrenditen)",
    "ust_par": "US-Staatsanleihen, Par-Renditekurve (CMT)",
}
LICENCE_DE = {
    ECB_LIC: "EZB-Statistiken, Weiterverwendung mit Quellenangabe erlaubt (Quelle: EZB)",
    BBK_LIC: "Statistiken der Deutschen Bundesbank, freie Nutzung mit Quellenangabe (Quelle: Deutsche Bundesbank)",
    PD_LIC: "Gemeinfrei (USA)",
}
assert set(CURVE_LABEL_DE) == {c[0] for c in CURVES}
FX_SINCE = date(1999, 1, 4)
INCREMENTAL_DAYS = 40


# ---------------------------------------------------------------- pure parsers
def tenor_months(code: str) -> float | None:
    """'SR_10Y' / '10Y' -> 120, '3M' -> 3, '1 Mo' -> 1, '1.5 Month' -> 1.5, '30 Yr' -> 360, 'R05XX' -> 60."""
    if m := re.fullmatch(r"R(\d\d)XX", code.strip()):
        return float(int(m.group(1)) * 12)
    m = re.search(r"(\d+(?:\.\d+)?)\s*(M|Mo|Month|Months|Y|Yr|Year|Years)$", code.strip(), re.I)
    if not m:
        return None
    n = float(m.group(1))
    return n if m.group(2).lower().startswith("m") else n * 12


def parse_ecb_csv(text: str) -> dict[str, list[tuple[date, float]]]:
    """ECB csvdata (any detail level) -> {series key without the flow: [(day, value)]}; empty values are skipped."""
    out: dict[str, list[tuple[date, float]]] = {}
    for r in csv.DictReader(io.StringIO(text)):
        v = (r.get("OBS_VALUE") or "").strip()
        p = (r.get("TIME_PERIOD") or "").strip()
        if not v or not re.fullmatch(r"\d{4}-\d\d-\d\d", p):
            continue
        key = r["KEY"].split(".", 1)[1] if "." in r.get("KEY", "") else r.get("KEY", "")
        out.setdefault(key, []).append((date.fromisoformat(p), float(v)))
    return out


def fx_rows(series: dict[str, list[tuple[date, float]]]) -> list[tuple[str, date, float]]:
    """EXR keys 'D.USD.EUR.SP00.A' -> (currency, day, units per EUR)."""
    rows = []
    for key, obs in series.items():
        parts = key.split(".")
        if len(parts) == 5 and parts[0] == "D" and parts[2] == "EUR" and parts[3] == "SP00":
            rows += [(parts[1], d, v) for d, v in obs if v > 0]
    return rows


def ecb_curve_rows(series: dict[str, list[tuple[date, float]]]) -> list[tuple[str, date, float, float]]:
    """YC keys 'B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y' -> (curve id, day, tenor months, value)."""
    rows = []
    for key, obs in series.items():
        parts = key.split(".")
        if len(parts) != 7 or parts[4] not in ECB_CURVE or not parts[6].startswith("SR_"):
            continue
        t = tenor_months(parts[6][3:])
        if t is not None:
            rows += [(ECB_CURVE[parts[4]], d, t, v) for d, v in obs]
    return rows


def parse_bbk_csv(text: str) -> list[tuple[date, float]]:
    """Bundesbank CSV export of one series: metadata lines, then 'YYYY-MM-DD,value,flag'; '.' = no value."""
    out = []
    for row in csv.reader(io.StringIO(text.lstrip("﻿"))):
        if len(row) >= 2 and re.fullmatch(r"\d{4}-\d\d-\d\d", row[0].strip()):
            v = row[1].strip()
            if v and v != ".":
                out.append((date.fromisoformat(row[0].strip()), float(v)))
    return out


def parse_ust_csv(text: str) -> list[tuple[date, float, float]]:
    """Treasury daily par yield CSV -> (day, tenor months, value); columns like '1 Mo', '1.5 Month', '10 Yr'."""
    out = []
    for r in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        try:
            m, d, y = r["Date"].split("/")
            day = date(int(y), int(m), int(d))
        except (KeyError, ValueError):
            continue
        for col, v in r.items():
            if col == "Date" or not v or not v.strip() or v.strip() in ("N/A", "."):
                continue
            t = tenor_months(col)
            if t is not None:
                out.append((day, t, float(v)))
    return out


def cross_rate(per_eur_from: float, per_eur_to: float) -> float:
    """Units of 'to' per one unit of 'from', from two euro reference rates (EUR itself: 1.0)."""
    return per_eur_to / per_eur_from


# ---------------------------------------------------------------- fetch + store
def _get(url: str) -> str:
    from app.regulation.fetch import get
    return get(url).text


def _since(conn, sql: str, args: tuple, full: date, override: date | None) -> date:
    if override:
        return override
    last = conn.execute(sql, args).fetchone()
    last = last and next(iter(last.values()))
    return max(full, last - timedelta(days=INCREMENTAL_DAYS)) if last else full


def seed_curves(conn) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            """insert into yield_curves (id, label, source, source_url, licence, kind, currency, country)
               values (%s,%s,%s,%s,%s,%s,%s,%s)
               on conflict (id) do update set label = excluded.label, source = excluded.source, source_url = excluded.source_url,
                 licence = excluded.licence, kind = excluded.kind, currency = excluded.currency, country = excluded.country""",
            [c[:8] for c in CURVES])
    conn.commit()


def store_points(conn, rows: list[tuple[str, date, float, float]]) -> int:
    with conn.cursor() as cur:
        cur.executemany(
            """insert into yield_curve_points (curve_id, day, tenor_months, value) values (%s,%s,%s,%s)
               on conflict (curve_id, day, tenor_months) do update set value = excluded.value""", rows)
        cur.execute("update yield_curves set updated_at = now() where id = any(%s)", (sorted({r[0] for r in rows}),))
    conn.commit()
    return len(rows)


def run_fx(conn, since: date | None) -> int:
    start = _since(conn, "select max(day) from fx_rates where source = 'ecb'", (), FX_SINCE, since)
    rows = fx_rows(parse_ecb_csv(_get(ECB_DATA.format(flow="EXR", key="D..EUR.SP00.A", start=start.isoformat()))))
    with conn.cursor() as cur:
        cur.executemany(
            """insert into fx_rates (source, base, currency, day, rate) values ('ecb', 'EUR', %s, %s, %s)
               on conflict (source, base, currency, day) do update set rate = excluded.rate""", rows)
    conn.commit()
    return len(rows)


def run_ecb(conn, since: date | None) -> int:
    start = _since(conn, "select max(day) from yield_curve_points where curve_id = %s", ("ecb_aaa",), date(2004, 9, 6), since)
    key = "B.U2.EUR.4F.G_N_A+G_N_C.SV_C_YM." + "+".join(f"SR_{t}" for t in ECB_TENORS)
    return store_points(conn, ecb_curve_rows(parse_ecb_csv(_get(ECB_DATA.format(flow="YC", key=key, start=start.isoformat())))))


def run_bbk(conn, since: date | None) -> int:
    start = _since(conn, "select max(day) from yield_curve_points where curve_id = %s", ("bbk_bund",), date(1997, 8, 1), since)
    n = 0
    for y in BBK_YEARS:  # one series per request: the CSV export holds one series
        key = f"D.I.ZAR.ZI.EUR.S1311.B.A604.R{y:02d}XX.R.A.A._Z._Z.A"
        n += store_points(conn, [("bbk_bund", d, float(y * 12), v) for d, v in parse_bbk_csv(_get(BBK_DATA.format(key=key, start=start.isoformat())))])
    return n


def run_ust(conn, since: date | None) -> int:
    start = _since(conn, "select max(day) from yield_curve_points where curve_id = %s", ("ust_par",), date(1990, 1, 2), since)
    n = 0
    for year in range(start.year, date.today().year + 1):
        n += store_points(conn, [("ust_par", d, t, v) for d, t, v in parse_ust_csv(_get(UST_CSV.format(year=year))) if d >= start])
    return n


RUNNERS = {"fx": run_fx, "ecb": run_ecb, "bbk": run_bbk, "ust": run_ust}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="app.rates")
    ap.add_argument("--only", default=",".join(RUNNERS))
    ap.add_argument("--since", type=date.fromisoformat)
    a = ap.parse_args(argv)
    failed = 0
    with connect() as conn:
        seed_curves(conn)
        for name in [x.strip() for x in a.only.split(",") if x.strip()]:
            try:
                print(f"{name}: {RUNNERS[name](conn, a.since)} rows")
            except Exception as e:  # one source failing must not stop the others
                conn.rollback()
                failed += 1
                print(f"{name}: failed: {type(e).__name__}: {e}", file=sys.stderr)
    return 1 if failed == len(RUNNERS) else 0


if __name__ == "__main__":
    sys.exit(main())
