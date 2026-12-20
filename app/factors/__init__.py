"""Fama-French factors from the Kenneth R. French Data Library + factor exposure of a company's stock.

Source: Kenneth R. French, Data Library, Tuck School of Business at Dartmouth
(https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html). The files are posted publicly
for research and teaching; the library states no licence, so we cite it on every response and do not
include it in our open exports. Values are stored as decimals (the files use percent).
"""
from __future__ import annotations

import io
import math
import re
import time
import zipfile
from datetime import date
from pathlib import Path

import httpx

from app.db import connect
from app.i18n import tl

BASE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
UA = "opencompanyfacts/0.1 (open-source research project)"
CACHE = Path(__file__).resolve().parents[2] / "data" / "reference" / "factors"
CITATION = ("Kenneth R. French Data Library, Tuck School of Business at Dartmouth "
            "(mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html)")

# (region, freq) -> (3-factor file, momentum file)
FILES = {
    ("us", "monthly"): ("F-F_Research_Data_Factors_CSV.zip", "F-F_Momentum_Factor_CSV.zip"),
    ("us", "daily"): ("F-F_Research_Data_Factors_daily_CSV.zip", "F-F_Momentum_Factor_daily_CSV.zip"),
    ("europe", "monthly"): ("Europe_3_Factors_CSV.zip", "Europe_Mom_Factor_CSV.zip"),
    ("europe", "daily"): ("Europe_3_Factors_Daily_CSV.zip", "Europe_Mom_Factor_Daily_CSV.zip"),
    ("developed", "monthly"): ("Developed_3_Factors_CSV.zip", "Developed_Mom_Factor_CSV.zip"),
    ("developed", "daily"): ("Developed_3_Factors_Daily_CSV.zip", "Developed_Mom_Factor_Daily_CSV.zip"),
}
EUROPE = {"AT", "BE", "CH", "DE", "DK", "ES", "FI", "FR", "GB", "GR", "IE", "IT", "LU", "NL", "NO", "PT", "SE"}


def _download(name: str) -> str:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / name
    if not path.exists() or time.time() - path.stat().st_mtime > 7 * 86400:
        time.sleep(1.0)
        r = httpx.get(BASE + name, headers={"User-Agent": UA}, timeout=60, follow_redirects=True)
        r.raise_for_status()
        path.write_bytes(r.content)
    with zipfile.ZipFile(io.BytesIO(path.read_bytes())) as z:
        return z.read(z.namelist()[0]).decode("latin1")


def parse_first_block(text: str) -> tuple[list[str], list[tuple[date, list[float | None]]]]:
    """First table in a French CSV: header row starting with ',' then rows keyed YYYYMM or YYYYMMDD."""
    header: list[str] = []
    rows: list[tuple[date, list[float | None]]] = []
    started = False
    for line in text.splitlines():
        cells = [c.strip() for c in line.split(",")]
        if not started:
            if line.startswith(",") and len(cells) > 1:
                header = [c for c in cells[1:]]
            elif header and re.fullmatch(r"\d{6}|\d{8}", cells[0] or ""):
                started = True
            else:
                continue
        if not re.fullmatch(r"\d{6}|\d{8}", cells[0] or ""):
            if started:
                break
            continue
        k = cells[0]
        if len(k) == 6:
            y, m = int(k[:4]), int(k[4:])
            d = date(y + (m == 12), m % 12 + 1, 1)
            d = date.fromordinal(d.toordinal() - 1)  # month end
        else:
            d = date(int(k[:4]), int(k[4:6]), int(k[6:]))
        vals: list[float | None] = []
        for c in cells[1:]:
            try:
                v = float(c)
                vals.append(None if v <= -99.99 else v / 100.0)  # -99.99 / -999 = missing
            except ValueError:
                vals.append(None)
        rows.append((d, vals))
    return header, rows


def load(region: str, freq: str) -> int:
    f3, fm = FILES[(region, freq)]
    h3, r3 = parse_first_block(_download(f3))
    hm, rm = parse_first_block(_download(fm))
    idx = {name.lower(): i for i, name in enumerate(h3)}
    mom = {d: v[0] for d, v in rm}
    with connect() as conn, conn.cursor() as cur:
        cur.executemany(
            """insert into factor_returns (region, freq, date, mkt_rf, smb, hml, rf, mom) values (%s,%s,%s,%s,%s,%s,%s,%s)
               on conflict (region, freq, date) do update set mkt_rf = excluded.mkt_rf, smb = excluded.smb, hml = excluded.hml,
                 rf = excluded.rf, mom = excluded.mom""",
            [(region, freq, d, v[idx["mkt-rf"]], v[idx["smb"]], v[idx["hml"]], v[idx["rf"]], mom.get(d)) for d, v in r3],
        )
        conn.commit()
    return len(r3)


def region_for(country: str | None) -> str:
    if country == "US":
        return "us"
    if country in EUROPE:
        return "europe"
    return "developed"


# ───────────────────────── regression ─────────────────────────

def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Gauss-Jordan solve of a small dense system (normal equations)."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            raise ValueError("singular design matrix")
        m[col], m[piv] = m[piv], m[col]
        p = m[col][col]
        m[col] = [x / p for x in m[col]]
        for r in range(n):
            if r != col and m[r][col]:
                f = m[r][col]
                m[r] = [x - f * y for x, y in zip(m[r], m[col])]
    return [m[i][n] for i in range(n)]


def _inverse(a: list[list[float]]) -> list[list[float]]:
    n = len(a)
    return [list(col) for col in zip(*[_solve(a, [1.0 if i == j else 0.0 for i in range(n)]) for j in range(n)])]


def ols(y: list[float], xs: list[list[float]], names: list[str]) -> dict:
    """OLS with intercept: coefficients, standard errors, t-stats, R²."""
    n, k = len(y), len(xs[0]) + 1
    X = [[1.0] + row for row in xs]
    xtx = [[sum(X[r][i] * X[r][j] for r in range(n)) for j in range(k)] for i in range(k)]
    xty = [sum(X[r][i] * y[r] for r in range(n)) for i in range(k)]
    beta = _solve(xtx, xty)
    resid = [y[r] - sum(beta[i] * X[r][i] for i in range(k)) for r in range(n)]
    sse = sum(e * e for e in resid)
    ybar = sum(y) / n
    sst = sum((v - ybar) ** 2 for v in y) or 1e-12
    s2 = sse / max(1, n - k)
    inv = _inverse(xtx)
    se = [math.sqrt(max(0.0, s2 * inv[i][i])) for i in range(k)]
    labels = ["alpha"] + names
    return {
        "observations": n,
        "r_squared": 1 - sse / sst,
        "coefficients": {labels[i]: {"value": beta[i], "std_error": se[i], "t_stat": (beta[i] / se[i]) if se[i] else None} for i in range(k)},
    }


def monthly_returns(conn, company_id: str) -> dict[date, float]:
    """Month-end to month-end total returns from adjusted close (price_bars)."""
    rows = conn.execute(
        """select distinct on (date_trunc('month', date)) date, coalesce(adj_close, close) as px
           from price_bars where company_id = %s and coalesce(adj_close, close) is not null
           order by date_trunc('month', date), date desc""", (company_id,)).fetchall()
    out: dict[date, float] = {}
    prev = None
    for r in rows:
        d = r["date"]
        me = date.fromordinal(date(d.year + (d.month == 12), d.month % 12 + 1, 1).toordinal() - 1)
        if prev is not None and prev > 0:
            out[me] = float(r["px"]) / prev - 1
        prev = float(r["px"])
    return out


def exposure(conn, company_id: str, country: str | None, months: int = 60, min_months: int = 36) -> dict:
    region = region_for(country)
    rets = monthly_returns(conn, company_id)
    base = {"region": region, "frequency": "monthly", "model": tl("Carhart 4-factor (Mkt-RF, SMB, HML, MOM)", "Carhart-4-Faktoren-Modell (Mkt-RF, SMB, HML, MOM)"),
            "source": CITATION, "prices": tl("price_bars (see /v1/companies/{id}/prices for provider)", "price_bars (Anbieter unter /v1/companies/{id}/prices)")}
    if not rets:
        return {**base, "result": None, "null_reason": tl("no stock prices for this company in this instance", "keine Aktienkurse für dieses Unternehmen in dieser Instanz")}
    fac = {r["date"]: r for r in conn.execute(
        "select date, mkt_rf, smb, hml, rf, mom from factor_returns where region = %s and freq = 'monthly'", (region,)).fetchall()}
    if not fac:
        return {**base, "result": None, "null_reason": tl("factor data not loaded (run python -m app.factors)", "Faktordaten nicht geladen (python -m app.factors ausführen)")}
    common = sorted(d for d in rets if d in fac and all(fac[d][k] is not None for k in ("mkt_rf", "smb", "hml", "rf", "mom")))[-months:]
    if len(common) < min_months:
        return {**base, "result": None, "null_reason": tl(f"only {len(common)} overlapping months (need {min_months})",
                                                            f"nur {len(common)} überlappende Monate (nötig: {min_months})")}
    y = [rets[d] - fac[d]["rf"] for d in common]
    xs = [[fac[d]["mkt_rf"], fac[d]["smb"], fac[d]["hml"], fac[d]["mom"]] for d in common]
    res = ols(y, xs, ["mkt_rf", "smb", "hml", "mom"])
    return {**base, "window": {"from": common[0].isoformat(), "to": common[-1].isoformat()}, "result": res, "null_reason": None}


def main() -> None:
    for (region, freq) in FILES:
        try:
            print(f"{region} {freq}: {load(region, freq)} rows")
        except Exception as e:  # one missing file must not stop the rest
            print(f"{region} {freq}: failed ({e.__class__.__name__}: {e})")
