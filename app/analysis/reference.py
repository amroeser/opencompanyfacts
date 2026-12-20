"""Public market reference data for valuation, fetched politely and cached under data/reference/.

Sources (all public, cited in every response):
  - EUR risk-free: ECB euro area AAA government yield curve, 10-year spot rate (Svensson), series
    YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y via the ECB Data Portal API.
  - USD risk-free: U.S. Department of the Treasury, daily par yield curve, 10-year.
  - Equity risk premium + marginal corporate tax rate per country: Aswath Damodaran (NYU Stern),
    "Country Default Spreads and Risk Premiums" (ctryprem.html).
  - Industry unlevered betas: Aswath Damodaran, "Betas by Sector (US)" (Betas.html); used as a proxy for
    European firms because the European table is not published as HTML (only spreadsheet).
Damodaran's pages state no explicit licence; the data are posted publicly for teaching and valuation practice.
We cite them, cache them locally and never redistribute them in our exports.
"""
from __future__ import annotations

import csv
import html
import io
import json
import re
import time
from datetime import date, datetime, timezone
from pathlib import Path

import httpx

from app.i18n import lang, tl

# German names of the reference series (the cached files keep the English label; it is translated when served)
_LABEL_DE = {
    "Euro area AAA government bond, 10-year spot rate (ECB yield curve)":
        "Staatsanleihen des Euroraums mit AAA-Rating, 10-jähriger Kassazins (EZB-Zinsstrukturkurve)",
    "U.S. Treasury 10-year par yield": "US-Staatsanleihen, 10-jährige Par-Rendite",
    "Damodaran, country risk premiums": "Damodaran, Länderrisikoprämien",
    "Damodaran, betas by sector (US)": "Damodaran, Betas nach Branchen (USA)",
}


def label(en: str | None) -> str | None:
    """A reference series' label in the request's language."""
    return _LABEL_DE.get(en or "", en) if lang() == "de" else en

ROOT = Path(__file__).resolve().parents[2]
REF = ROOT / "data" / "reference"
UA = "opencompanyfacts/0.1 (open-source research project)"
MAX_AGE = {"rates": 24 * 3600, "damodaran": 30 * 24 * 3600}

ECB_URL = "https://data-api.ecb.europa.eu/service/data/YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y?lastNObservations=5&format=csvdata"
UST_URL = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{year}/all"
           "?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv")
DAMODARAN = "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/{name}"
MATURE_ERP_FALLBACK = 0.0423   # Damodaran mature-market ERP, January 2026 (used only if the table cannot be read)

# ISO alpha-2 -> Damodaran country name (only where they differ from our country names)
COUNTRY_ALIASES = {"US": "United States", "GB": "United Kingdom", "KR": "Korea", "CZ": "Czech Republic",
                   "SK": "Slovakia", "RU": "Russia", "TW": "Taiwan", "VN": "Vietnam"}


def _get(url: str) -> str:
    r = httpx.get(url, headers={"User-Agent": UA}, timeout=60, follow_redirects=True)
    r.raise_for_status()
    return r.text


def _cached(name: str, kind: str, fetch) -> dict:
    path = REF / f"{name}.json"
    if path.exists():
        data = json.loads(path.read_text())
        if time.time() - data.get("_fetched_ts", 0) < MAX_AGE[kind]:
            return data
    try:
        data = fetch()
        data["_fetched_ts"] = time.time()
        data["fetched_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        REF.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=1))
        return data
    except Exception as e:  # offline or source changed: keep serving the last good copy
        if path.exists():
            data = json.loads(path.read_text())
            data["stale"] = f"refresh failed: {e.__class__.__name__}"
            return data
        raise


def _ecb() -> dict:
    rows = list(csv.DictReader(io.StringIO(_get(ECB_URL))))
    last = rows[-1]
    return {"value": float(last["OBS_VALUE"]) / 100, "as_of": last["TIME_PERIOD"], "currency": "EUR",
            "label": "Euro area AAA government bond, 10-year spot rate (ECB yield curve)",
            "url": "https://data.ecb.europa.eu/data/datasets/YC", "series": "YC.B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y"}


def _ust() -> dict:
    year = date.today().year
    text = _get(UST_URL.format(year=year))
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:  # early January: previous year
        rows = list(csv.DictReader(io.StringIO(_get(UST_URL.format(year=year - 1)))))
    last = rows[0]  # newest first
    return {"value": float(last["10 Yr"]) / 100, "as_of": datetime.strptime(last["Date"], "%m/%d/%Y").date().isoformat(),
            "currency": "USD", "label": "U.S. Treasury 10-year par yield",
            "url": "https://home.treasury.gov/resource-center/data-chart-center/interest-rates"}


def _table_rows(page: str) -> list[list[str]]:
    rows = re.findall(r"<tr.*?</tr>", page, flags=re.S | re.I)
    clean = lambda c: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", c))).strip()  # noqa: E731
    return [[clean(c) for c in re.findall(r"<t[dh].*?</t[dh]>", r, flags=re.S | re.I)] for r in rows]


def _pct(s: str) -> float | None:
    s = s.strip().replace(",", "")
    if not s or s.upper() in ("NA", "N/A"):
        return None
    try:
        return float(s.rstrip("%")) / 100 if s.endswith("%") else float(s)
    except ValueError:
        return None


def _local_or_fetch(name: str) -> str:
    local = REF / f"damodaran_{name}"
    if local.exists() and time.time() - local.stat().st_mtime < MAX_AGE["damodaran"]:
        return local.read_text(encoding="latin-1")
    text = httpx.get(DAMODARAN.format(name=name), headers={"User-Agent": UA}, timeout=60).content.decode("latin-1")
    REF.mkdir(parents=True, exist_ok=True)
    local.write_text(text, encoding="latin-1")
    return text


def _countries() -> dict:
    page = _local_or_fetch("ctryprem.html")
    out = {}
    for r in _table_rows(page):
        if len(r) >= 6 and r[0] and _pct(r[4]) is not None and r[0] != "Country":
            out[r[0]] = {"rating": r[1], "default_spread": _pct(r[2]), "country_risk_premium": _pct(r[3]),
                         "erp": _pct(r[4]), "tax_rate": _pct(r[5])}
    m = re.search(r"updated:?\s*([A-Za-z]+ \d{1,2}, \d{4})", page, re.I)
    return {"countries": out, "as_of": m.group(1) if m else None, "label": "Damodaran, country risk premiums",
            "url": DAMODARAN.format(name="ctryprem.html")}


def _industries() -> dict:
    page = _local_or_fetch("Betas.html")
    out = {}
    for r in _table_rows(page):
        if len(r) >= 8 and r[0] and r[0] != "Industry Name" and _pct(r[5]) is not None:
            out[r[0]] = {"firms": int(r[1]) if r[1].isdigit() else None, "beta": _pct(r[2]), "debt_to_equity": _pct(r[3]),
                         "tax_rate": _pct(r[4]), "unlevered_beta": _pct(r[5]), "unlevered_beta_cash_corrected": _pct(r[7])}
    m = re.search(r"Updated in ([A-Za-z]+ \d{4})", page)
    return {"industries": out, "as_of": m.group(1) if m else None, "label": "Damodaran, betas by sector (US)",
            "url": DAMODARAN.format(name="Betas.html")}


def risk_free(currency: str) -> dict:
    cur = (currency or "EUR").upper()
    if cur == "USD":
        data = dict(_cached("rf_usd", "rates", _ust))
        return {**data, "label": label(data.get("label"))}
    data = dict(_cached("rf_eur", "rates", _ecb))
    if cur != "EUR":
        data["note"] = tl(f"No official {cur} curve wired yet; euro area AAA rate used as a proxy. Override `risk_free` if needed.",
                          f"Für {cur} ist noch keine amtliche Zinskurve angebunden; ersatzweise wird der AAA-Zins des "
                          "Euroraums verwendet. Bei Bedarf den risikolosen Zins (`risk_free`) überschreiben.")
    return {**data, "label": label(data.get("label"))}


def country_data(country_name: str | None, alpha2: str | None) -> dict:
    data = _cached("damodaran_countries", "damodaran", _countries)
    name = COUNTRY_ALIASES.get((alpha2 or "").upper(), country_name)
    row = data["countries"].get(name or "")
    meta = {"label": label(data["label"]), "url": data["url"], "as_of": data.get("as_of")}
    if row is None:
        return {"erp": MATURE_ERP_FALLBACK, "tax_rate": None, "country": name, "fallback": True, **meta}
    return {**row, "country": name, "fallback": False, **meta}


def industries() -> dict:
    return _cached("damodaran_industries", "damodaran", _industries)


DEFAULT_INDUSTRY = "Total Market (without financials)"


def industry_beta(name: str | None) -> dict:
    data = industries()
    table = data["industries"]
    key = name if name in table else next((k for k in table if k.startswith("Total Market (without")), None)
    row = table.get(key, {})
    beta = row.get("unlevered_beta_cash_corrected") or row.get("unlevered_beta") or 1.0
    return {"industry": key, "unlevered_beta": beta, "label": label(data["label"]), "url": data["url"], "as_of": data.get("as_of"),
            "note": None if name in table else tl("No industry classification for this company yet; market average used.",
                                                  "Für dieses Unternehmen gibt es noch keine Branchenzuordnung; der "
                                                  "Marktdurchschnitt wird verwendet.")}


def snapshot(currency: str = "EUR", country_name: str | None = None, alpha2: str | None = None) -> dict:
    return {"risk_free": risk_free(currency), "country": country_data(country_name, alpha2),
            "industry_default": industry_beta(None)}


# ───────────────────────── historical risk-free rates (point-in-time valuation) ─────────────────────────
# Same official sources as above, full daily history, cached under data/reference/. Past years never change,
# so they are cached without expiry; the current year refreshes daily.

ECB_HIST_URL = ("https://data-api.ecb.europa.eu/service/data/YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y"
                "?startPeriod={start}&format=csvdata")


def _ecb_history() -> dict:
    rows = list(csv.DictReader(io.StringIO(_get(ECB_HIST_URL.format(start="2004-09-01")))))
    obs = {r["TIME_PERIOD"]: float(r["OBS_VALUE"]) / 100 for r in rows if r.get("OBS_VALUE")}
    return {"observations": obs, "label": "Euro area AAA government bond, 10-year spot rate (ECB yield curve)",
            "url": "https://data.ecb.europa.eu/data/datasets/YC", "series": "YC.B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y"}


def _ust_year_stored(year: int) -> dict[str, float]:
    """The year's 10-year par yields from the curves the daily rates job stores (app.rates); {} without them."""
    from app.db import connect
    try:
        with connect() as conn:
            rows = conn.execute(
                """select day, value::float8 as v from yield_curve_points
                   where curve_id = 'ust_par' and tenor_months = 120 and day between %s and %s""",
                (date(year, 1, 1), date(year, 12, 31))).fetchall()
    except Exception:  # noqa: BLE001 - no database or table: the Treasury file is asked instead
        return {}
    return {r["day"].isoformat(): r["v"] / 100 for r in rows}


def _ust_year(year: int) -> dict:
    """Stored curve first: the Treasury's yearly file answered 404 on 2026-12-02 and every US fair value failed."""
    if stored := _ust_year_stored(year):
        return {"observations": stored, "label": "U.S. Treasury 10-year par yield",
                "url": "https://home.treasury.gov/resource-center/data-chart-center/interest-rates", "year": year}
    rows = list(csv.DictReader(io.StringIO(_get(UST_URL.format(year=year)))))
    obs = {}
    for r in rows:
        v = r.get("10 Yr")
        if v not in (None, "", "N/A"):
            obs[datetime.strptime(r["Date"], "%m/%d/%Y").date().isoformat()] = float(v) / 100
    return {"observations": obs, "label": "U.S. Treasury 10-year par yield",
            "url": "https://home.treasury.gov/resource-center/data-chart-center/interest-rates", "year": year}


def _cached_forever(name: str, fetch, refresh_after: float | None) -> dict:
    """Cache without expiry (refresh_after=None) or with a max age in seconds; serve stale copy on failure."""
    path = REF / f"{name}.json"
    if path.exists():
        data = json.loads(path.read_text())
        if refresh_after is None or time.time() - data.get("_fetched_ts", 0) < refresh_after:
            return data
    try:
        time.sleep(0.5)  # polite: at most a few requests per history build
        data = fetch()
        data["_fetched_ts"] = time.time()
        REF.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))
        return data
    except Exception as e:
        if path.exists():
            data = json.loads(path.read_text())
            data["stale"] = f"refresh failed: {e.__class__.__name__}"
            return data
        raise


def risk_free_at(currency: str, on: date | str) -> dict:
    """10-year risk-free rate observed on `on` (latest observation on or before that day).

    Returns {value, as_of, label, url, note?}. EUR uses the ECB AAA curve; USD the U.S. Treasury par curve;
    other currencies fall back to the EUR curve with a note (same rule as `risk_free`)."""
    d = on if isinstance(on, date) else date.fromisoformat(str(on)[:10])
    cur = (currency or "EUR").upper()
    if cur == "USD":
        obs: dict[str, float] = {}
        meta: dict = {}
        for y in (d.year, d.year - 1):  # previous year covers early-January dates
            if y < 1990:
                continue
            data = _cached_forever(f"rf_usd_{y}", lambda y=y: _ust_year(y),
                                   refresh_after=24 * 3600 if y >= date.today().year else None)
            obs.update(data["observations"])
            meta = data
    else:
        meta = _cached_forever("rf_eur_history", _ecb_history, refresh_after=7 * 24 * 3600)
        obs = meta["observations"]
    key = d.isoformat()
    candidates = [k for k in obs if k <= key]
    out = {"label": label(meta.get("label")), "url": meta.get("url")}
    if candidates:
        k = max(candidates)
        out.update(value=obs[k], as_of=k)
    else:
        k = min(obs) if obs else None
        out.update(value=obs[k] if k else None, as_of=k,
                   note=tl("date precedes the published series; earliest observation used",
                           "das Datum liegt vor Beginn der veröffentlichten Reihe; die früheste Beobachtung wird verwendet"))
    if cur not in ("USD", "EUR"):
        out["note"] = tl(f"No official {cur} curve wired yet; euro area AAA rate used as a proxy.",
                         f"Für {cur} ist noch keine amtliche Zinskurve angebunden; ersatzweise wird der AAA-Zins des "
                         "Euroraums verwendet.")
    return out
