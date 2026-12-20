"""Macro series from official open APIs, cached in macro_series / macro_observations and data/reference/macro/.

    .venv/bin/python -m app.macro [--only wb,imf,estat,ecb,bis,oecd,cmo,legacy]

wrote the 11 single series in SERIES (ids kept stable). added per-country coverage
(app/macro/sources.py, catalog in app/macro/catalog.py): World Bank, IMF WEO (SDMX API), Eurostat, ECB, BIS,
OECD and the World Bank Pink Sheet. Every series carries country, indicator, source URL and licence.
Each source fails on its own; the run reports what it stored. Method and limits:

Sources and terms (cited in every API response):
  ECB Data Portal (data-api.ecb.europa.eu)  - reuse allowed with source attribution ("Source: ECB")
  Eurostat API                              - free reuse, CC BY 4.0, attribution required
  World Bank Indicators API                 - CC BY 4.0
  US Bureau of Labor Statistics API v1      - US public domain (keyless v1: limited daily queries)
  US Treasury daily par yield curve         - US public domain
  IMF WEO via api.imf.org SDMX              - IMF terms of use, attribution required
  BIS WS_CBPOL                              - BIS terms of use, attribution required
  OECD Data Explorer                        - CC BY 4.0
  World Bank Pink Sheet                     - CC BY 4.0
FRED is not used: it needs an API key, and several FRED series carry third-party copyright.
"""
import argparse
import csv
import io
import json
import time
from datetime import date

import httpx
from psycopg.types.json import Jsonb  # noqa: F401  (kept for future metadata columns)

from app.db import connect
from app.macro import catalog, sources
from app.market_common import DATA

UA = "opencompanyfacts/0.1 (open-source research project)"
CACHE = DATA / "reference" / "macro"
ECB = "https://data-api.ecb.europa.eu/service/data/{flow}/{key}?format=csvdata&startPeriod={start}"
EUROSTAT = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/{ds}?format=JSON&{params}"
WB = "https://api.worldbank.org/v2/country/{c}/indicator/{ind}?format=json&per_page=200&date=2000:2030"

ECB_LIC = "ECB statistics, reuse permitted with attribution (Source: ECB)"
ESTAT_LIC = "Eurostat, CC BY 4.0"
WB_LIC = "World Bank, CC BY 4.0"
PD_LIC = "US public domain"

SERIES = [
    # id, label, unit, frequency, fetcher, args, source, url, licence
    ("ecb.dfr", "ECB deposit facility rate", "%", "daily", "ecb", ("FM", "D.U2.EUR.4F.KR.DFR.LEV"), "European Central Bank", "https://data.ecb.europa.eu/data/datasets/FM/FM.D.U2.EUR.4F.KR.DFR.LEV", ECB_LIC),
    ("ecb.hicp", "Euro area HICP inflation (annual rate)", "%", "monthly", "ecb", ("ICP", "M.U2.N.000000.4.ANR"), "European Central Bank", "https://data.ecb.europa.eu/data/datasets/ICP/ICP.M.U2.N.000000.4.ANR", ECB_LIC),
    ("ecb.aaa10y", "Euro area AAA government bond yield, 10 years", "%", "daily", "ecb", ("YC", "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y"), "European Central Bank", "https://data.ecb.europa.eu/data/datasets/YC/YC.B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y", ECB_LIC),
    ("ecb.eurusd", "EUR/USD reference rate", "USD per EUR", "daily", "ecb", ("EXR", "D.USD.EUR.SP00.A"), "European Central Bank", "https://data.ecb.europa.eu/data/datasets/EXR/EXR.D.USD.EUR.SP00.A", ECB_LIC),
    ("estat.unemp_ea", "Euro area (EA21) unemployment rate, seasonally adjusted", "%", "monthly", "estat", ("une_rt_m", "geo=EA21&s_adj=SA&age=TOTAL&sex=T&unit=PC_ACT"), "Eurostat", "https://ec.europa.eu/eurostat/databrowser/view/une_rt_m/default/table", ESTAT_LIC),
    ("estat.gdp_ea_qoq", "Euro area (EA21) real GDP growth, quarter on quarter", "%", "quarterly", "estat", ("namq_10_gdp", "geo=EA21&unit=CLV_PCH_PRE&s_adj=SCA&na_item=B1GQ"), "Eurostat", "https://ec.europa.eu/eurostat/databrowser/view/namq_10_gdp/default/table", ESTAT_LIC),
    ("estat.gdp_de_qoq", "Germany real GDP growth, quarter on quarter", "%", "quarterly", "estat", ("namq_10_gdp", "geo=DE&unit=CLV_PCH_PRE&s_adj=SCA&na_item=B1GQ"), "Eurostat", "https://ec.europa.eu/eurostat/databrowser/view/namq_10_gdp/default/table", ESTAT_LIC),
    ("wb.gdp_growth_de", "Germany GDP growth (annual)", "%", "annual", "wb", ("DE", "NY.GDP.MKTP.KD.ZG"), "World Bank", "https://data.worldbank.org/indicator/NY.GDP.MKTP.KD.ZG?locations=DE", WB_LIC),
    ("wb.gdp_growth_us", "United States GDP growth (annual)", "%", "annual", "wb", ("US", "NY.GDP.MKTP.KD.ZG"), "World Bank", "https://data.worldbank.org/indicator/NY.GDP.MKTP.KD.ZG?locations=US", WB_LIC),
    ("bls.cpi_us", "US CPI-U, all items (index 1982-84=100)", "index", "monthly", "bls", ("CUUR0000SA0",), "US Bureau of Labor Statistics", "https://data.bls.gov/timeseries/CUUR0000SA0", PD_LIC),
    ("ust.10y", "US Treasury 10-year par yield", "%", "daily", "ust", ("10 Yr",), "US Department of the Treasury", "https://home.treasury.gov/resource-center/data-chart-center/interest-rates", PD_LIC),
    # additions in the same single-series format
    ("ust.2y", "US Treasury 2-year par yield", "%", "daily", "ust", ("2 Yr",), "US Department of the Treasury", "https://home.treasury.gov/resource-center/data-chart-center/interest-rates", PD_LIC),
    ("bls.core_cpi_us", "US CPI-U, all items less food and energy (index 1982-84=100)", "index", "monthly", "bls", ("CUUR0000SA0L1E",), "US Bureau of Labor Statistics", "https://data.bls.gov/timeseries/CUUR0000SA0L1E", PD_LIC),
    ("bls.unemployment.US", "United States: unemployment rate, seasonally adjusted (CPS)", "%", "monthly", "bls", ("LNS14000000",), "US Bureau of Labor Statistics", "https://data.bls.gov/timeseries/LNS14000000", PD_LIC),
]
# country and indicator of the single series (None = shown on the country page as context only, not a headline)
LEGACY = {
    "ecb.dfr": ("EA", "policy_rate"), "ecb.hicp": ("EA", "cpi_yoy"), "ecb.aaa10y": ("EA", "yield_10y"), "ecb.eurusd": ("US", "fx_vs_eur"),
    "estat.unemp_ea": ("EA", "unemployment"), "estat.gdp_ea_qoq": ("EA", "gdp_growth_q"), "estat.gdp_de_qoq": ("DE", "gdp_growth_q"),
    "wb.gdp_growth_de": ("DE", "gdp_growth_y"), "wb.gdp_growth_us": ("US", "gdp_growth_y"), "bls.cpi_us": ("US", None), "ust.10y": ("US", "yield_10y"),
    "ust.2y": ("US", "yield_2y"), "bls.core_cpi_us": ("US", None), "bls.unemployment.US": ("US", "unemployment"),
}
# derived annual rates from BLS indices: new id, source id, indicator, label
DERIVED = [
    ("bls.cpi_yoy.US", "bls.cpi_us", "cpi_yoy", "United States: CPI-U inflation, annual rate (derived from the index)"),
    ("bls.core_cpi_yoy.US", "bls.core_cpi_us", "core_cpi_yoy", "United States: core CPI-U (less food and energy), annual rate (derived from the index)"),
]


def get(client: httpx.Client, url: str, headers: dict | None = None, pause: float = 1.5) -> httpx.Response:
    for attempt in range(4):
        time.sleep(pause * (attempt + 1))
        try:
            r = client.get(url, headers=headers)
        except httpx.TransportError:
            continue
        if r.status_code in (429,) or r.status_code >= 500:
            continue
        r.raise_for_status()
        return r
    raise RuntimeError(f"giving up on {url}")


def period(s: str) -> date | None:
    s = s.strip()
    try:
        if "Q" in s:  # 2025-Q1 / 2025Q1 (check before the monthly pattern, same length)
            y, q = s.replace("-", "").split("Q")
            return date(int(y), (int(q) - 1) * 3 + 1, 1)
        if len(s) == 10:
            return date.fromisoformat(s)
        if len(s) == 7 and s[4] in "-M":
            return date(int(s[:4]), int(s[5:7]), 1)
        if len(s) == 4:
            return date(int(s), 1, 1)
    except ValueError:
        return None
    return None


def fetch_ecb(client, flow, key):
    r = get(client, ECB.format(flow=flow, key=key, start="2000-01-01"))
    rows = csv.DictReader(io.StringIO(r.text))
    return [(period(x["TIME_PERIOD"]), float(x["OBS_VALUE"])) for x in rows if x.get("OBS_VALUE") not in (None, "", "NaN")]


def fetch_estat(client, ds, params):
    j = get(client, EUROSTAT.format(ds=ds, params=params)).json()
    idx = j["dimension"]["time"]["category"]["index"]  # period -> position
    vals = j.get("value", {})
    inv = {v: k for k, v in idx.items()}
    return [(period(inv[int(pos)]), float(v)) for pos, v in vals.items() if int(pos) in inv]


def fetch_wb(client, c, ind):
    j = get(client, WB.format(c=c, ind=ind)).json()
    return [(period(x["date"]), float(x["value"])) for x in (j[1] if len(j) > 1 and j[1] else []) if x.get("value") is not None]


def fetch_bls(client, sid):
    this = date.today().year
    out = []
    for start in (this - 9, this - 19):  # v1: max 10 years per query
        j = get(client, f"https://api.bls.gov/publicAPI/v1/timeseries/data/{sid}?startyear={start}&endyear={start + 9}").json()
        for s in j.get("Results", {}).get("series", []):
            for x in s.get("data", []):
                if x["period"].startswith("M") and x["period"] != "M13" and x["value"] not in ("-", ""):
                    out.append((date(int(x["year"]), int(x["period"][1:]), 1), float(x["value"])))
    return out


_UST: dict[int, str] = {}  # one download per year per run, shared by the 2y and 10y series


def fetch_ust(client, col):
    out = []
    for yr in range(date.today().year - 5, date.today().year + 1):
        if yr not in _UST:
            url = f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{yr}/all?type=daily_treasury_yield_curve&field_tdr_date_value={yr}&page&_format=csv"
            _UST[yr] = get(client, url).text
        for x in csv.DictReader(io.StringIO(_UST[yr])):
            if x.get(col):
                m, d, y = x["Date"].split("/")
                out.append((date(int(y), int(m), int(d)), float(x[col])))
    return out


FETCH = {"ecb": fetch_ecb, "estat": fetch_estat, "wb": fetch_wb, "bls": fetch_bls, "ust": fetch_ust}


MULTI = {"wb": sources.fetch_wb_all, "imf": sources.fetch_imf_all, "estat": sources.fetch_estat_all, "ecb": sources.fetch_ecb_all,
         "bis": sources.fetch_bis_all, "oecd": sources.fetch_oecd_all}


def seed_catalog(conn) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            """insert into macro_countries (code, name, iso3, region, groups, sort) values (%s,%s,%s,%s,%s,%s)
               on conflict (code) do update set name = excluded.name, iso3 = excluded.iso3, region = excluded.region,
                 groups = excluded.groups, sort = excluded.sort""", catalog.COUNTRIES)
        cur.executemany(
            """insert into macro_indicators (code, label, unit, category, description, source_priority, sort) values (%s,%s,%s,%s,%s,%s,%s)
               on conflict (code) do update set label = excluded.label, unit = excluded.unit, category = excluded.category,
                 description = excluded.description, source_priority = excluded.source_priority, sort = excluded.sort""", catalog.INDICATORS)
    conn.commit()


def store(conn, s: dict) -> None:
    key = s["id"].split(".")[0]
    name, _, lic = catalog.SOURCES[key]
    (CACHE / f"{s['id']}.json").write_text(json.dumps([[p.isoformat(), v] for p, v in s["obs"]]))
    conn.execute(
        """insert into macro_series (id, label, unit, frequency, source, source_url, licence, country, indicator, is_derived, projection_from, notes)
           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           on conflict (id) do update set label = excluded.label, unit = excluded.unit, frequency = excluded.frequency, source = excluded.source,
             source_url = excluded.source_url, licence = excluded.licence, country = excluded.country, indicator = excluded.indicator,
             is_derived = excluded.is_derived, projection_from = excluded.projection_from, notes = excluded.notes, updated_at = now()""",
        (s["id"], s["label"], s["unit"], s["frequency"], s.get("source") or name, s["url"], s.get("licence") or lic, s.get("country"), s.get("indicator"),
         bool(s.get("is_derived")), s.get("projection_from"), s.get("notes")))
    with conn.cursor() as cur:
        cur.executemany(
            """insert into macro_observations (series_id, period, value) values (%s,%s,%s)
               on conflict (series_id, period) do update set value = excluded.value""",
            [(s["id"], p, v) for p, v in s["obs"]])
    conn.commit()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma list of: legacy," + ",".join(MULTI) + ",cmo")
    a = ap.parse_args()
    only = set(a.only.split(",")) if a.only else None
    CACHE.mkdir(parents=True, exist_ok=True)
    report = []
    taken = {(sid.split(".")[0], ind, c) for sid, (c, ind) in LEGACY.items()}
    with httpx.Client(headers={"User-Agent": UA}, timeout=120, follow_redirects=True) as client, connect() as conn:
        seed_catalog(conn)
        legacy_obs: dict[str, list] = {}
        for sid, label, unit, freq, kind, args, source, url, lic in SERIES if not only or "legacy" in only else []:
            try:
                obs = sorted((p, v) for p, v in FETCH[kind](client, *args) if p)
            except Exception as e:  # one failing source must not stop the others
                report.append(f"{sid}: failed ({e.__class__.__name__}: {str(e)[:80]})")
                continue
            c, ind = LEGACY.get(sid, (None, None))
            store(conn, dict(id=sid, label=label, unit=unit, frequency=freq, url=url, source=source, licence=lic, country=c, indicator=ind, obs=obs))
            legacy_obs[sid] = obs
            report.append(f"{sid}: {len(obs)} observations")
        for nid, src, ind, label in DERIVED:
            if legacy_obs.get(src):
                obs = sources.yoy(legacy_obs[src])
                store(conn, dict(id=nid, label=label, unit="%", frequency="monthly", country="US", indicator=ind, obs=obs, is_derived=True,
                                 url=next(x[7] for x in SERIES if x[0] == src), notes=f"Computed here from {src}: index(t) / index(t-12) - 1."))
                report.append(f"{nid}: {len(obs)} observations (derived)")
        jobs = [(k, f) for k, f in MULTI.items()] + [("cmo", lambda c, g: sources.fetch_cmo(c, g, CACHE))]
        for key, fn in jobs:
            if only and key not in only:
                continue
            try:
                found = fn(client, get)
            except Exception as e:
                report.append(f"{key}: failed ({e.__class__.__name__}: {str(e)[:120]})")
                continue
            n = 0
            for s in found:
                if (key if key != "cmo" else "wbcmo", s["indicator"], s["country"]) in taken or not s["obs"]:
                    continue
                store(conn, s)
                n += 1
            report.append(f"{key}: {n} series")
    print("\n".join(report))


if __name__ == "__main__":
    main()
