"""Multi-country macro fetchers. Each function returns a list of series dicts:

    {id, label, unit, frequency, country, indicator, obs: [(date, float)], url, notes?, projection_from?, is_derived?}

Requests are batched (one request per dataset or indicator covers every country), sent with an honest
User-Agent and a pause between requests (`app.macro.fetch.get`). Licences and source names come from
`app.macro.catalog.SOURCES` keyed by the id prefix. Parsers are pure functions so they can be tested on fixtures.
"""
import csv
import io
import re
from datetime import date

from app.macro.catalog import COUNTRIES, EUROSTAT_GEO, ISO3, WB_CODE

NAME = {c: n for c, n, *_ in COUNTRIES}


def _label(country: str, text: str) -> str:
    return f"{NAME.get(country, country)}: {text}"


def period(s: str) -> date | None:
    s = str(s).strip()
    try:
        if "Q" in s:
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


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None  # drop NaN


# ---------------------------------------------------------------- World Bank (CC BY 4.0)
WB_IND = [
    # WB code, indicator, scale, label
    ("NY.GDP.MKTP.KD.ZG", "gdp_growth_y", 1, "real GDP growth (annual)"),
    ("NY.GDP.MKTP.CD", "gdp_usd", 1e-9, "GDP, current USD (billions)"),
    ("NY.GDP.PCAP.CD", "gdp_pc_usd", 1, "GDP per capita, current USD"),
    ("FP.CPI.TOTL.ZG", "cpi_yoy", 1, "consumer price inflation (annual)"),
    ("SL.UEM.TOTL.ZS", "unemployment", 1, "unemployment rate (modelled ILO estimate)"),
    ("BN.CAB.XOKA.GD.ZS", "current_account", 1, "current account balance (% of GDP)"),
    ("GC.DOD.TOTL.GD.ZS", "gov_debt", 1, "central government debt (% of GDP)"),
    ("FM.LBL.BMNY.GD.ZS", "broad_money", 1, "broad money (% of GDP)"),
]
WB_BACK = {v: k for k, v in WB_CODE.items()} | {iso3: c for c, iso3 in ISO3.items()} | {"EMU": "EA", "EUU": "EU", "WLD": "WLD"}


def parse_wb(j: list, code: str, ind: str, scale: float, label: str) -> list[dict]:
    rows = j[1] if isinstance(j, list) and len(j) > 1 and j[1] else []
    by: dict[str, list] = {}
    for x in rows:
        c = WB_BACK.get(x.get("countryiso3code") or "") or WB_BACK.get((x.get("country") or {}).get("id") or "")
        v = _num(x.get("value"))
        p = period(x.get("date", ""))
        if c and v is not None and p:
            by.setdefault(c, []).append((p, v * scale))
    return [dict(id=f"wb.{ind}.{c}", label=_label(c, label), unit="USD bn" if ind == "gdp_usd" else ("USD" if ind == "gdp_pc_usd" else ("% of GDP" if "GD.ZS" in code else "%")),
                 frequency="annual", country=c, indicator=ind, obs=sorted(o),
                 url=f"https://data.worldbank.org/indicator/{code}?locations={WB_CODE.get(c, c)}",
                 notes="Central government only (World Bank)." if ind == "gov_debt" else None)
            for c, o in by.items()]


def fetch_wb_all(client, get) -> list[dict]:
    codes = ";".join(WB_CODE[c] for c, *_ in COUNTRIES)
    out = []
    for code, ind, scale, label in WB_IND:
        j = get(client, f"https://api.worldbank.org/v2/country/{codes}/indicator/{code}?format=json&per_page=20000&date=1990:2030").json()
        out += parse_wb(j, code, ind, scale, label)
    return out


# ---------------------------------------------------------------- IMF WEO via the IMF SDMX API
IMF_IND = [
    ("NGDP_RPCH", "gdp_growth_y", "%", "real GDP growth (WEO)"),
    ("PCPIPCH", "cpi_yoy", "%", "consumer price inflation, annual average (WEO)"),
    ("LUR", "unemployment", "%", "unemployment rate (WEO)"),
    ("GGXWDG_NGDP", "gov_debt", "% of GDP", "general government gross debt (WEO)"),
    ("GGXCNL_NGDP", "gov_balance", "% of GDP", "general government net lending/borrowing (WEO)"),
    ("BCA_NGDPD", "current_account", "% of GDP", "current account balance (WEO)"),
]
IMF_AREA = {**{iso3: c for c, iso3 in ISO3.items()}, "G163": "EA", "G998": "EU", "G001": "WLD"}
IMF_URL = "https://api.imf.org/external/sdmx/2.1/data/IMF.RES,WEO/{areas}.{inds}.A?startPeriod={start}{extra}"


def parse_imf(text: str, latest: dict[tuple[str, str], int]) -> list[dict]:
    """SDMX-CSV (dataonly) -> series. `latest` maps (area, indicator) -> latest actual year (later years are projections)."""
    meta = {i: (ind, unit, lab) for i, ind, unit, lab in IMF_IND}
    by: dict[tuple[str, str], list] = {}
    for r in csv.DictReader(io.StringIO(text)):
        c = IMF_AREA.get(r.get("COUNTRY", ""))
        v = _num(r.get("OBS_VALUE"))
        p = period(r.get("TIME_PERIOD", ""))
        if c and v is not None and p and r.get("INDICATOR") in meta:
            by.setdefault((c, r["INDICATOR"]), []).append((p, v))
    out = []
    for (c, code), obs in by.items():
        ind, unit, lab = meta[code]
        ly = latest.get((c, code))
        out.append(dict(id=f"imf.{ind}.{c}", label=_label(c, lab), unit=unit, frequency="annual", country=c, indicator=ind, obs=sorted(obs),
                        url="https://data.imf.org/en/datasets/IMF.RES:WEO", projection_from=date(ly + 1, 1, 1) if ly else date(date.today().year, 1, 1),
                        notes=f"IMF World Economic Outlook; values from {ly + 1} on are IMF staff projections." if ly else "IMF World Economic Outlook; the latest actual year is not stated, so the current and later years count as projections."))
    return out


def parse_imf_latest(text: str) -> dict[tuple[str, str], int]:
    out = {}
    for r in csv.DictReader(io.StringIO(text)):
        c = IMF_AREA.get(r.get("COUNTRY", ""))
        y = (r.get("LATEST_ACTUAL_ANNUAL_DATA") or "").strip()
        if c and y[:4].isdigit():
            out[(c, r["INDICATOR"])] = int(y[:4])
    return out


def fetch_imf_all(client, get) -> list[dict]:
    areas = "+".join(IMF_AREA)
    inds = "+".join(i for i, *_ in IMF_IND)
    hdr = {"Accept": "application/vnd.sdmx.data+csv;version=1.0.0"}
    yr = date.today().year
    full = get(client, IMF_URL.format(areas=areas, inds=inds, start=yr - 1, extra=f"&endPeriod={yr - 1}"), headers=hdr).text
    data = get(client, IMF_URL.format(areas=areas, inds=inds, start=1995, extra="&detail=dataonly"), headers=hdr).text
    return parse_imf(data, parse_imf_latest(full))


# ---------------------------------------------------------------- Eurostat (CC BY 4.0), JSON-stat 2.0
ESTAT_URL = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/{ds}?format=JSON&lang=EN&{params}"
EA_CODES = ("EA", "EA21", "EA20")  # first present wins: evolving composition, then the latest fixed compositions
ESTAT_BACK = {v: k for k, v in EUROSTAT_GEO.items() if k != "EA"} | {"EL": "GR"}

# dataset, fixed params, since, [(dimension filter, indicator, unit, frequency, label)]
ESTAT_SETS = [
    ("prc_hicp_minr", "unit=RCH_A&coicop18=TOTAL&coicop18=TOT_X_NRG_FOOD", "2000-01", [
        ({"coicop18": "TOTAL"}, "cpi_yoy", "%", "monthly", "HICP inflation, annual rate"),
        ({"coicop18": "TOT_X_NRG_FOOD"}, "core_cpi_yoy", "%", "monthly", "HICP excluding energy, food, alcohol and tobacco, annual rate"),
    ]),
    ("une_rt_m", "s_adj=SA&age=TOTAL&sex=T&unit=PC_ACT", "2000-01", [
        ({}, "unemployment", "%", "monthly", "unemployment rate, seasonally adjusted"),
    ]),
    ("namq_10_gdp", "unit=CLV_PCH_PRE&unit=CLV_PCH_SM&s_adj=SCA&na_item=B1GQ", "2000-Q1", [
        ({"unit": "CLV_PCH_PRE"}, "gdp_growth_q", "%", "quarterly", "real GDP growth, quarter on quarter"),
        ({"unit": "CLV_PCH_SM"}, "gdp_growth_yoy_q", "%", "quarterly", "real GDP growth, same quarter previous year"),
    ]),
    ("gov_10dd_edpt1", "na_item=GD&na_item=B9&sector=S13&unit=PC_GDP", "2000", [
        ({"na_item": "GD"}, "gov_debt", "% of GDP", "annual", "general government gross debt (Maastricht)"),
        ({"na_item": "B9"}, "gov_balance", "% of GDP", "annual", "general government net lending (+) / borrowing (−)"),
    ]),
    ("irt_lt_mcby_m", "int_rt=MCBY", "2000-01", [
        ({}, "yield_10y", "%", "monthly", "long-term government bond yield (EMU convergence criterion)"),
    ]),
    ("prc_hpi_q", "purchase=TOTAL&unit=RCH_A", "2005-Q1", [
        ({}, "house_prices_yoy", "%", "quarterly", "house price index, annual rate"),
    ]),
]


def parse_jsonstat(j: dict) -> dict[tuple, list[tuple[date, float]]]:
    """JSON-stat 2.0 dataset -> {tuple of (dim, code) for every non-time dimension: [(period, value)]}."""
    ids, sizes = j["id"], j["size"]
    cats = []
    for d in ids:
        idx = j["dimension"][d]["category"]["index"]
        inv = {v: k for k, v in idx.items()} if isinstance(idx, dict) else dict(enumerate(idx))
        cats.append(inv)
    strides = [1] * len(sizes)
    for i in range(len(sizes) - 2, -1, -1):
        strides[i] = strides[i + 1] * sizes[i + 1]
    vals = j.get("value", {})
    items = vals.items() if isinstance(vals, dict) else enumerate(vals)
    out: dict[tuple, list] = {}
    for pos, v in items:
        v = _num(v)
        if v is None:
            continue
        pos = int(pos)
        codes = [cats[i][(pos // strides[i]) % sizes[i]] for i in range(len(sizes))]
        key = tuple((d, c) for d, c in zip(ids, codes) if d != "time")
        p = period(codes[ids.index("time")])
        if p:
            out.setdefault(key, []).append((p, v))
    return out


def estat_series(ds: str, parsed: dict, specs: list) -> list[dict]:
    out = []
    for flt, ind, unit, freq, lab in specs:
        by_geo: dict[str, list] = {}
        for key, obs in parsed.items():
            k = dict(key)
            if all(k.get(d) == c for d, c in flt.items()):
                by_geo.setdefault(k.get("geo", ""), obs)
        ea = next((g for g in EA_CODES if g in by_geo), None)
        for g, obs in by_geo.items():
            if g in EA_CODES and g != ea:
                continue
            c = "EA" if g == ea else ("EU" if g == "EU27_2020" else ESTAT_BACK.get(g))
            if not c:
                continue
            out.append(dict(id=f"estat.{ind}.{c}", label=_label(c, lab), unit=unit, frequency=freq, country=c, indicator=ind, obs=sorted(obs),
                            url=f"https://ec.europa.eu/eurostat/databrowser/view/{ds}/default/table",
                            notes=f"Eurostat {ds}, geo {g}." + (" Euro area composition as named by Eurostat." if c == "EA" else "")))
    return out


def fetch_estat_all(client, get) -> list[dict]:
    geos = [g for k, g in EUROSTAT_GEO.items() if k != "EA"] + list(EA_CODES)
    geo_q = "&".join(f"geo={g}" for g in dict.fromkeys(geos))
    out = []
    for ds, params, since, specs in ESTAT_SETS:
        j = get(client, ESTAT_URL.format(ds=ds, params=f"{params}&{geo_q}&sinceTimePeriod={since}")).json()
        out += estat_series(ds, parse_jsonstat(j), specs)
    return out


# ---------------------------------------------------------------- ECB Data Portal ("Source: ECB")
ECB_URL = "https://data-api.ecb.europa.eu/service/data/{flow}/{key}?format=csvdata&startPeriod={start}"
FX = {"US": "USD", "GB": "GBP", "JP": "JPY", "CH": "CHF", "CN": "CNY", "SE": "SEK", "PL": "PLN", "CZ": "CZK", "HU": "HUF", "DK": "DKK",
      "RO": "RON", "NO": "NOK", "CA": "CAD", "AU": "AUD", "KR": "KRW", "IN": "INR", "BR": "BRL", "MX": "MXN", "TR": "TRY", "ZA": "ZAR", "ID": "IDR",
      # quote currencies of the share prices (app.prices: Hong Kong, Singapore, New Zealand, Tel Aviv, Iceland, ...)
      "HK": "HKD", "SG": "SGD", "NZ": "NZD", "IL": "ILS", "IS": "ISK", "MY": "MYR", "TH": "THB", "PH": "PHP"}
# one table for every reader of these rates (app.analysis.prices for share prices, app.dss.hedging for the currency
# exposure): currency -> the country of its series ecb.fx_vs_eur.<country>; the US dollar is ecb.eurusd
ECB_FX_COUNTRY = {ccy: c for c, ccy in FX.items() if c != "US"}
# names for the labels of rates whose country has no macro dashboard (not in app.macro.catalog.COUNTRIES, so no
# Eurostat, World Bank or IMF series are asked for them)
FX_ONLY_NAMES = {"HK": "Hong Kong", "SG": "Singapore", "NZ": "New Zealand", "IL": "Israel", "IS": "Iceland", "MY": "Malaysia",
                 "TH": "Thailand", "PH": "Philippines"}


def parse_ecb_csv(text: str) -> dict[str, list[tuple[date, float]]]:
    out: dict[str, list] = {}
    for r in csv.DictReader(io.StringIO(text)):
        v = _num(r.get("OBS_VALUE"))
        p = period(r.get("TIME_PERIOD", ""))
        if v is not None and p:
            out.setdefault(r["KEY"], []).append((p, v))
    return out


def fetch_ecb_all(client, get) -> list[dict]:
    out = []
    yc = parse_ecb_csv(get(client, ECB_URL.format(flow="YC", key="B.U2.EUR.4F.G_N_A.SV_C_YM.SR_2Y", start="2004-09-01")).text)
    for _k, obs in yc.items():
        out.append(dict(id="ecb.yield_2y.EA", label="Euro area: AAA government bond yield, 2 years (spot rate)", unit="%", frequency="daily", country="EA",
                        indicator="yield_2y", obs=sorted(obs), url="https://data.ecb.europa.eu/data/datasets/YC/YC.B.U2.EUR.4F.G_N_A.SV_C_YM.SR_2Y",
                        notes="AAA-rated euro area central government bonds, Svensson model spot rate."))
    m3 = parse_ecb_csv(get(client, ECB_URL.format(flow="BSI", key="M.U2.Y.V.M30.X.I.U2.2300.Z01.A", start="2000-01")).text)
    for _k, obs in m3.items():
        out.append(dict(id="ecb.m3_growth.EA", label="Euro area: M3, annual growth rate", unit="%", frequency="monthly", country="EA", indicator="m3_growth",
                        obs=sorted(obs), url="https://data.ecb.europa.eu/data/datasets/BSI/BSI.M.U2.Y.V.M30.X.I.U2.2300.Z01.A"))
    back = {v: k for k, v in FX.items()}
    exr = parse_ecb_csv(get(client, ECB_URL.format(flow="EXR", key=f"M.{'+'.join(FX.values())}.EUR.SP00.A", start="2000-01")).text)
    for k, obs in exr.items():
        ccy = k.split(".")[2]
        c = back.get(ccy)
        if c:
            out.append(dict(id=f"ecb.fx_vs_eur.{c}", label=f"{NAME.get(c) or FX_ONLY_NAMES.get(c, ccy)}: {ccy} per EUR, ECB reference rate (monthly average)", unit=f"{ccy} per EUR",
                            frequency="monthly", country=c, indicator="fx_vs_eur", obs=sorted(obs), url=f"https://data.ecb.europa.eu/data/datasets/EXR/{k}"))
    return out


# ---------------------------------------------------------------- BIS central bank policy rates
BIS_URL = "https://stats.bis.org/api/v2/data/dataflow/BIS/WS_CBPOL/1.0/M.{areas}?startPeriod=2000-01&format=csv&detail=dataonly"
BIS_AREA = {c: c for c, *_ in COUNTRIES if c not in ("EA", "EU", "WLD")} | {"EA": "XM"}


def parse_bis(text: str) -> list[dict]:
    back = {v: k for k, v in BIS_AREA.items()}
    by: dict[str, list] = {}
    for r in csv.DictReader(io.StringIO(text)):
        c = back.get(r.get("REF_AREA", ""))
        v = _num(r.get("OBS_VALUE"))
        p = period(r.get("TIME_PERIOD", ""))
        if c and v is not None and p:
            by.setdefault(c, []).append((p, v))
    return [dict(id=f"bis.policy_rate.{c}", label=_label(c, "central bank policy rate (end of month)"), unit="%", frequency="monthly", country=c,
                 indicator="policy_rate", obs=sorted(o), url=f"https://data.bis.org/topics/CBPOL/BIS%2CWS_CBPOL%2C1.0/M.{BIS_AREA[c]}")
            for c, o in by.items()]


def fetch_bis_all(client, get) -> list[dict]:
    areas = "+".join(v for k, v in BIS_AREA.items() if k not in ("AT", "BE", "CY", "DE", "EE", "ES", "FI", "FR", "GR", "HR", "IE", "IT", "LT", "LU", "LV", "MT", "NL", "PT", "SI", "SK"))
    return parse_bis(get(client, BIS_URL.format(areas=areas)).text)


# ---------------------------------------------------------------- OECD Data Explorer (CC BY 4.0)
OECD_AREAS = ["GBR", "CHE", "NOR", "USA", "CAN", "MEX", "BRA", "ARG", "JPN", "CHN", "IND", "KOR", "AUS", "IDN", "SAU", "TUR", "ZAF"]
OECD = "https://sdmx.oecd.org/public/rest/data/{flow}/{key}?startPeriod={start}&format=csv"
OECD_SETS = [
    # flow, key template, start, column filters -> (indicator, unit, frequency, label)
    ("OECD.SDD.TPS,DSD_PRICES@DF_PRICES_ALL,1.0", "{a}.M.N.CPI.PA._T+_TXCP01_NRG.N.GY", "2000-01", "EXPENDITURE",
     {"_T": ("cpi_yoy", "%", "monthly", "consumer price inflation, annual rate"),
      "_TXCP01_NRG": ("core_cpi_yoy", "%", "monthly", "CPI excluding food and energy, annual rate")}),
    ("OECD.SDD.TPS,DSD_LFS@DF_IALFS_UNE_M,1.0", "{a}.UNE_LF_M.PT_LF_SUB._Z.Y._T.Y_GE15._Z.M", "2000-01", None,
     {None: ("unemployment", "%", "monthly", "unemployment rate, seasonally adjusted")}),
    ("OECD.SDD.STES,DSD_STES@DF_FINMARK,4.0", "{a}.M.IRLT.PA.....", "2000-01", None,
     {None: ("yield_10y", "%", "monthly", "long-term government bond yield (about 10 years)")}),
    ("OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_GROWTH_OECD,", "Q.Y.{a}.S1.S1.B1GQ._Z._Z._Z.PC.L.G1+GY.", "2000-Q1", "TRANSFORMATION",
     {"G1": ("gdp_growth_q", "%", "quarterly", "real GDP growth, quarter on quarter"),
      "GY": ("gdp_growth_yoy_q", "%", "quarterly", "real GDP growth, same quarter previous year")}),
]


def parse_oecd(text: str, flow: str, col: str | None, spec: dict) -> list[dict]:
    back = {iso3: c for c, iso3 in ISO3.items()}
    by: dict[tuple[str, str], list] = {}
    for r in csv.DictReader(io.StringIO(text)):
        c = back.get(r.get("REF_AREA", ""))
        key = r.get(col) if col else None
        v = _num(r.get("OBS_VALUE"))
        p = period(r.get("TIME_PERIOD", ""))
        if c and key in spec and v is not None and p:
            by.setdefault((c, key), []).append((p, v))
    out = []
    for (c, key), obs in by.items():
        ind, unit, freq, lab = spec[key]
        out.append(dict(id=f"oecd.{ind}.{c}", label=_label(c, lab), unit=unit, frequency=freq, country=c, indicator=ind, obs=sorted(set(obs)),
                        url=f"https://data-explorer.oecd.org/vis?df[ag]={flow.split(',')[0]}&df[id]={flow.split(',')[1]}"))
    return out


def fetch_oecd_all(client, get) -> list[dict]:
    a = "+".join(OECD_AREAS)
    out = []
    for flow, key, start, col, spec in OECD_SETS:
        out += parse_oecd(get(client, OECD.format(flow=flow, key=key.format(a=a), start=start), pause=4).text, flow, col, spec)
    return out


# ---------------------------------------------------------------- World Bank Commodity Price Data (Pink Sheet)
CMO_PAGE = "https://www.worldbank.org/en/research/commodity-markets"
CMO = [  # column header in "Monthly Prices", id suffix, label
    ("Crude oil, Brent", "brent", "Crude oil, Brent"),
    ("Natural gas, Europe", "ngas_eu", "Natural gas, Europe"),
    ("Coal, Australian", "coal_au", "Coal, Australian"),
    ("Gold", "gold", "Gold"),
    ("Copper", "copper", "Copper"),
    ("Aluminum", "aluminum", "Aluminium"),
    ("Iron ore, cfr spot", "iron_ore", "Iron ore, CFR spot"),
    ("Wheat, US HRW", "wheat", "Wheat, US hard red winter"),
    ("Maize", "maize", "Maize"),
    ("Soybeans", "soybeans", "Soybeans"),
    ("Coffee, Arabica", "coffee", "Coffee, Arabica"),
    ("Cocoa", "cocoa", "Cocoa"),
]


def parse_cmo(rows: list[tuple], url: str) -> list[dict]:
    head = next((i for i, r in enumerate(rows) if r and "Crude oil, Brent" in [str(x).strip() if x else "" for x in r]), None)
    if head is None:
        return []
    names = [str(x).strip() if x else "" for x in rows[head]]
    units = [str(x).strip("() ") if x else "" for x in rows[head + 1]]
    out = []
    for col, sid, lab in CMO:
        if col not in names:
            continue
        i = names.index(col)
        obs = []
        for r in rows[head + 2:]:
            m = re.fullmatch(r"(\d{4})M(\d{2})", str(r[0] or "").strip())
            v = _num(r[i]) if i < len(r) else None
            if m and v is not None and int(m.group(1)) >= 2000:
                obs.append((date(int(m.group(1)), int(m.group(2)), 1), v))
        unit = units[i].replace("$", "USD ").replace("USD /", "USD/").strip()
        out.append(dict(id=f"wbcmo.{sid}", label=f"{lab} ({unit}, monthly average)", unit=unit, frequency="monthly", country="WLD",
                        indicator="commodity", obs=obs, url=url, notes="World Bank Commodity Price Data (The Pink Sheet), nominal US dollars."))
    return out


def fetch_cmo(client, get, cache_dir) -> list[dict]:
    import openpyxl

    page = get(client, CMO_PAGE).text
    m = re.search(r"https://thedocs\.worldbank\.org/[^\"']*CMO-Historical-Data-Monthly\.xlsx", page)
    if not m:
        raise RuntimeError("Pink Sheet link not found on the commodity-markets page")
    xlsx = cache_dir / "CMO-Historical-Data-Monthly.xlsx"
    xlsx.write_bytes(get(client, m.group(0)).content)
    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    rows = list(wb["Monthly Prices"].iter_rows(values_only=True))
    wb.close()
    return parse_cmo(rows, m.group(0))


# ---------------------------------------------------------------- derived series
def yoy(obs: list[tuple[date, float]]) -> list[tuple[date, float]]:
    """Annual rate in % from a monthly index: value(t) / value(t - 12 months) - 1."""
    m = {(p.year, p.month): v for p, v in obs}
    out = []
    for p, v in sorted(obs):
        prev = m.get((p.year - 1, p.month))
        if prev:
            out.append((p, round((v / prev - 1) * 100, 3)))
    return out
