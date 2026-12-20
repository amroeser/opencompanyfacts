"""macro parsers (fixtures, no network) and the /v1/macro routes (in-process, dev database after `python -m app.macro`)."""
import csv
import io
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.macro import sources as s
from app.macro.catalog import COUNTRIES, INDICATORS, SOURCES
from app.main import app
from app.routers.macro import rank

client = TestClient(app)


# ---------------------------------------------------------------- catalog
def test_catalog_consistent():
    codes = [c[0] for c in COUNTRIES]
    assert len(codes) == len(set(codes))
    assert {"EA", "EU", "US", "GB", "CH", "JP", "CN", "WLD"} <= set(codes)
    eu = [c for c in COUNTRIES if "EU" in c[4]]
    assert len(eu) == 27  # EU27
    for code, _label, _unit, _cat, _desc, prio, _sort in INDICATORS:
        assert prio and all(p in SOURCES for p in prio), code


# ---------------------------------------------------------------- parsers
def test_parse_wb_maps_aggregates_and_scales():
    j = [{"page": 1}, [
        {"country": {"id": "XC"}, "countryiso3code": "EMU", "date": "2024", "value": 15000e9},
        {"country": {"id": "DE"}, "countryiso3code": "DEU", "date": "2024", "value": 4500e9},
        {"country": {"id": "DE"}, "countryiso3code": "DEU", "date": "2023", "value": None},
    ]]
    out = {x["id"]: x for x in s.parse_wb(j, "NY.GDP.MKTP.CD", "gdp_usd", 1e-9, "GDP")}
    assert out["wb.gdp_usd.EA"]["obs"][0][0] == date(2024, 1, 1) and out["wb.gdp_usd.EA"]["obs"][0][1] == pytest.approx(15000.0)
    assert out["wb.gdp_usd.DE"]["unit"] == "USD bn" and len(out["wb.gdp_usd.DE"]["obs"]) == 1


def test_parse_imf_sets_projection_start():
    data = "DATAFLOW,COUNTRY,INDICATOR,FREQUENCY,TIME_PERIOD,OBS_VALUE\nX,DEU,NGDP_RPCH,A,2025,0.2\nX,DEU,NGDP_RPCH,A,2026,1.0\nX,G163,NGDP_RPCH,A,2025,1.2\n"
    latest = s.parse_imf_latest("COUNTRY,INDICATOR,LATEST_ACTUAL_ANNUAL_DATA\nDEU,NGDP_RPCH,2025\n")
    out = {x["id"]: x for x in s.parse_imf(data, latest)}
    de = out["imf.gdp_growth_y.DE"]
    assert de["projection_from"] == date(2026, 1, 1) and len(de["obs"]) == 2
    assert "imf.gdp_growth_y.EA" in out and out["imf.gdp_growth_y.EA"]["projection_from"] == date(date.today().year, 1, 1)   # unknown last actual year: the current year is not over


def test_parse_jsonstat_multi_geo_and_euro_area_choice():
    j = {"id": ["freq", "unit", "geo", "time"], "size": [1, 2, 3, 2],
         "dimension": {"freq": {"category": {"index": {"Q": 0}}}, "unit": {"category": {"index": {"CLV_PCH_PRE": 0, "CLV_PCH_SM": 1}}},
                       "geo": {"category": {"index": {"EA21": 0, "EL": 1, "EA20": 2}}}, "time": {"category": {"index": {"2026-Q1": 0, "2026-Q2": 1}}}},
         "value": {"0": 0.1, "1": 0.2, "2": 0.5, "3": 0.6, "6": 1.0, "7": 1.1}}
    parsed = s.parse_jsonstat(j)
    series = {x["id"]: x for x in s.estat_series("namq_10_gdp", parsed, s.ESTAT_SETS[2][3])}
    assert series["estat.gdp_growth_q.EA"]["obs"] == [(date(2026, 1, 1), 0.1), (date(2026, 4, 1), 0.2)]  # EA21 wins over EA20
    assert series["estat.gdp_growth_q.GR"]["obs"][1] == (date(2026, 4, 1), 0.6)  # Eurostat EL -> GR
    assert series["estat.gdp_growth_yoy_q.EA"]["obs"][0][1] == 1.0


def test_parse_ecb_bis_oecd():
    ecb = s.parse_ecb_csv("KEY,TIME_PERIOD,OBS_VALUE\nEXR.M.USD.EUR.SP00.A,2026-09,1.15\nEXR.M.USD.EUR.SP00.A,2026-10,\n")
    assert ecb == {"EXR.M.USD.EUR.SP00.A": [(date(2026, 9, 1), 1.15)]}
    bis = {x["id"]: x for x in s.parse_bis("FREQ,REF_AREA,TIME_PERIOD,OBS_VALUE\nM,XM,2026-09,2.0\nM,US,2026-09,3.875\n")}
    assert bis["bis.policy_rate.EA"]["obs"] == [(date(2026, 9, 1), 2.0)] and "bis.policy_rate.US" in bis
    flow, _, _, col, spec = s.OECD_SETS[0]
    oecd = {x["id"]: x for x in s.parse_oecd("REF_AREA,EXPENDITURE,TIME_PERIOD,OBS_VALUE\nJPN,_T,2026-08,2.9\nJPN,_TXCP01_NRG,2026-08,2.1\nJPN,CP01,2026-08,5\n", flow, col, spec)}
    assert set(oecd) == {"oecd.cpi_yoy.JP", "oecd.core_cpi_yoy.JP"}


def test_parse_cmo_pink_sheet_rows():
    rows = [("World Bank Commodity Price Data (The Pink Sheet)",), (None, "Crude oil, Brent", "Gold"), (None, "($/bbl)", "($/troy oz)"),
            ("1999M12", 25.0, 290.0), ("2026M09", 116.8, "…"), ("2026M10", 100.0, 3900.0)]
    out = {x["id"]: x for x in s.parse_cmo(rows, "https://example.org/cmo.xlsx")}
    assert out["wbcmo.brent"]["obs"] == [(date(2026, 9, 1), 116.8), (date(2026, 10, 1), 100.0)]  # from 2000 on
    assert out["wbcmo.gold"]["obs"] == [(date(2026, 10, 1), 3900.0)] and out["wbcmo.gold"]["unit"] == "USD/troy oz"


def test_yoy_from_index():
    idx = [(date(2025, m, 1), 100 + m) for m in range(1, 13)] + [(date(2026, 1, 1), 104.0)]
    assert s.yoy(idx) == [(date(2026, 1, 1), round((104 / 101 - 1) * 100, 3))]


def test_rank_prefers_priority_then_frequency():
    rows = [{"id": "imf.cpi_yoy.DE", "frequency": "annual", "n": 30, "lp": date(2025, 1, 1)},
            {"id": "estat.cpi_yoy.DE", "frequency": "monthly", "n": 300, "lp": date(2026, 10, 1)},
            {"id": "wb.cpi_yoy.DE", "frequency": "annual", "n": 0, "lp": None}]
    assert [r["id"] for r in rank(rows, ["estat", "imf", "wb"])] == ["estat.cpi_yoy.DE", "imf.cpi_yoy.DE"]  # empty series dropped


# ---------------------------------------------------------------- routes (need a populated dev database)
@pytest.fixture(scope="module")
def countries():
    r = client.get("/v1/macro/countries")
    assert r.status_code == 200
    data = r.json()
    if not any(c["series"] for c in data):
        pytest.skip("macro data not loaded; run python -m app.macro")
    return {c["code"]: c for c in data}


def test_countries_cover_g20_and_eu(countries):
    for code in ("EA", "EU", "US", "GB", "CH", "JP", "CN", "DE", "FR", "IN", "BR"):
        assert countries[code]["series"] > 0, code
    assert countries["DE"]["headline"]["policy_rate"]["country"] == "EA"  # inherited from the euro area


def test_country_page_has_sources_and_licences(countries):
    r = client.get("/v1/macro/country/de?start=2020-01-01")
    assert r.status_code == 200
    j = r.json()
    codes = {i["indicator"]["code"] for i in j["indicators"]}
    assert {"cpi_yoy", "unemployment", "gdp_growth_q", "gov_debt", "yield_10y"} <= codes
    for i in j["indicators"]:
        h = i["headline"]
        assert h["licence"] and h["source_url"].startswith("https://")
        assert all(p >= "2020-01-01" for p, _ in h["observations"])
    assert j["sources"]


def test_country_404():
    assert client.get("/v1/macro/country/XX").status_code == 404


def test_compare_json_and_csv(countries):
    r = client.get("/v1/macro/compare?indicator=gdp_growth_y&countries=DE,US,CN,XX&start=2015-01-01")
    assert r.status_code == 200
    j = r.json()
    assert [x["country"] for x in j["series"]] == ["DE", "US", "CN"] and j["missing"] == ["XX"]
    r = client.get("/v1/macro/compare?indicator=gdp_growth_y&countries=DE,US&source=imf&format=csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert rows and {x["series_id"] for x in rows} == {"imf.gdp_growth_y.DE", "imf.gdp_growth_y.US"}
    assert all(x["licence"] and x["source_url"] for x in rows)
    assert any(x["projection"] == "yes" for x in rows)  # IMF projections are flagged


def test_compare_limits():
    assert client.get("/v1/macro/compare?indicator=cpi_yoy&countries=" + ",".join(["DE"] * 1 + ["FR", "IT", "ES", "NL", "BE", "AT", "IE", "FI"])).status_code == 422
    assert client.get("/v1/macro/compare?indicator=nope&countries=DE").status_code == 404


def test_series_csv_and_k2_route_unchanged(countries):
    r = client.get("/v1/macro/series/ecb.dfr?format=csv&start=2024-01-01")
    assert r.status_code == 200 and "Source: ECB" in r.text
    r = client.get("/v1/macro/series?ids=ecb.dfr,ust.10y&start=2025-01-01")  # K2 route
    assert r.status_code == 200 and {x["id"] for x in r.json()} == {"ecb.dfr", "ust.10y"}
    assert set(r.json()[0]) == {"id", "label", "unit", "frequency", "source", "source_url", "licence", "observations"}


def test_indicators_and_sources(countries):
    ind = {i["code"]: i for i in client.get("/v1/macro/indicators").json()}
    assert len(ind["cpi_yoy"]["countries"]) >= 40
    src = {x["key"]: x for x in client.get("/v1/macro/sources").json()}
    assert {"ecb", "estat", "wb", "imf", "bis", "oecd", "wbcmo"} <= set(src)
