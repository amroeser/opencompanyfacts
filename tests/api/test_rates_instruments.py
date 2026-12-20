"""FX reference rates, yield curves (app.rates) and issuer instruments from ESMA FIRDS (app.instruments): parsers and API.

API tests insert their own rows (currencies XTS/XTX on days in 1901, curve 'test_curve', instruments with test ISINs)
and delete them afterwards, so they run on the CI fixture as well as on a full instance.
"""
from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import worker
from app.db import connect
from app.instruments import asset_class, class_filter, firds_url, gleif_children, group_docs
from app.main import app
from app.rates import cross_rate, ecb_curve_rows, fx_rows, parse_bbk_csv, parse_ecb_csv, parse_ust_csv, tenor_months
from app.routers.instruments import maturity_ladder
from app.routers.rates import rebase, shifted

client = TestClient(app)


# ── rates: pure parsers ─────────────────────────────────────────

def test_tenor_months_reads_every_source_spelling():
    assert tenor_months("3M") == 3 and tenor_months("10Y") == 120 and tenor_months("30 Yr") == 360
    assert tenor_months("1 Mo") == 1 and tenor_months("1.5 Month") == 1.5 and tenor_months("R05XX") == 60
    assert tenor_months("Date") is None


ECB_EXR = """KEY,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX,TIME_PERIOD,OBS_VALUE
EXR.D.USD.EUR.SP00.A,D,USD,EUR,SP00,A,2026-11-27,1.0412
EXR.D.USD.EUR.SP00.A,D,USD,EUR,SP00,A,2026-11-30,1.0455
EXR.D.JPY.EUR.SP00.A,D,JPY,EUR,SP00,A,2026-11-30,158.2
EXR.D.ISK.EUR.SP00.A,D,ISK,EUR,SP00,A,2026-11-30,
EXR.M.USD.EUR.SP00.A,M,USD,EUR,SP00,A,2026-11,1.05
"""


def test_ecb_fx_rows_keep_daily_euro_rates_only():
    rows = fx_rows(parse_ecb_csv(ECB_EXR))
    assert ("USD", date(2026, 11, 30), 1.0455) in rows and ("JPY", date(2026, 11, 30), 158.2) in rows
    assert len(rows) == 3  # empty ISK value and the monthly series are skipped


ECB_YC = """KEY,FREQ,REF_AREA,CURRENCY,PROVIDER_FM,INSTRUMENT_FM,PROVIDER_FM_ID,DATA_TYPE_FM,TIME_PERIOD,OBS_VALUE
YC.B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y,B,U2,EUR,4F,G_N_A,SV_C_YM,SR_10Y,2026-11-25,3.2591807487
YC.B.U2.EUR.4F.G_N_C.SV_C_YM.SR_3M,B,U2,EUR,4F,G_N_C,SV_C_YM,SR_3M,2026-11-25,2.01
YC.B.U2.EUR.4F.G_N_A.SV_C_YM.BETA0,B,U2,EUR,4F,G_N_A,SV_C_YM,BETA0,2026-11-25,1.5
"""


def test_ecb_curve_rows_map_issuer_set_and_tenor():
    rows = ecb_curve_rows(parse_ecb_csv(ECB_YC))
    assert sorted(rows) == [("ecb_aaa", date(2026, 11, 25), 120.0, 3.2591807487), ("ecb_all", date(2026, 11, 25), 3.0, 2.01)]


BBK = '''﻿"",BBSIS.D.I.ZAR.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A,BBSIS.D.I.ZAR.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A_FLAGS
"","Yields ... residual maturity of 10.0 years / daily data",
Decimals,2,
unit,PROZENT,
2026-11-27,3.33,
2026-11-28,.,No value available
2026-11-30,3.31,
'''


def test_bbk_csv_skips_metadata_and_missing_days():
    assert parse_bbk_csv(BBK) == [(date(2026, 11, 27), 3.33), (date(2026, 11, 30), 3.31)]


UST = '''Date,"1 Mo","1.5 Month","2 Mo","10 Yr","30 Yr"
11/30/2026,4.28,4.29,4.31,4.93,5.31
11/27/2026,4.27,,4.30,4.94,N/A
'''


def test_ust_csv_reads_all_tenors():
    rows = parse_ust_csv(UST)
    assert (date(2026, 11, 30), 1.5, 4.29) in rows and (date(2026, 11, 30), 360.0, 5.31) in rows
    assert len(rows) == 5 + 3


def test_cross_rates_from_euro_rates():
    assert cross_rate(1.05, 157.5) == pytest.approx(150.0)  # JPY per USD
    r = rebase({"USD": 1.25, "GBP": 0.8}, "USD")
    assert r["EUR"] == pytest.approx(0.8) and r["GBP"] == pytest.approx(0.64) and "USD" not in r
    with pytest.raises(KeyError):
        rebase({"USD": 1.25}, "CHF")


def test_curve_compare_shift():
    assert shifted(date(2026, 11, 30), "1y") == date(2025, 11, 30)


def test_worker_schedules_both_jobs():
    assert worker.JOBS["rates"].module == "app.rates" and worker.JOBS["instruments"].module == "app.instruments"
    labels = {label for label, *_ in worker.SCHEDULE}
    assert {"rates", "instruments"} <= labels
    assert worker.module_exists("app.rates") and worker.module_exists("app.instruments")


# ── instruments: pure helpers ───────────────────────────────────

def _doc(isin, mic, status="UNCH", pub="2026-11-29T00:00:00Z", **kw):
    return {"isin": isin, "mic": mic, "status": status, "publication_date": pub, "lei": "529900NNUPAGGOMPXZ31",
            "gnr_cfi_code": "DBFTFB", "gnr_full_name": "VW 3.5% 2031", "gnr_notional_curr_code": "EUR",
            "bnd_maturity_date": "2031-03-15T00:00:00Z", "bnd_fixed_rate": "3.5", "bnd_seniority": "SNDB",
            "bnd_nmnl_value_total": "1000000000", "bnd_nmnl_value_curr_code": "EUR", "mrkt_trdng_start_date": "2024-03-15T08:00:00Z", **kw}


def test_group_docs_one_instrument_per_isin():
    docs = [_doc("XS0000000001", "XFRA", pub="2026-11-01T00:00:00Z", gnr_full_name="old name"), _doc("xs0000000001", "XLUX", status="TERM"),
            _doc("XS0000000002", "XFRA", status="TERM", mrkt_trdng_trmination_date="2026-01-31T00:00:00Z")]
    matured = _doc("XS0000000003", "XFRA", bnd_maturity_date="2026-03-01T00:00:00Z")
    a, b = group_docs(docs + [matured], today=date(2026, 12, 1))  # the bond that matured in March is dropped
    assert a["isin"] == "XS0000000001" and a["venues"] == ["XFRA", "XLUX"] and a["status"] == "active"
    assert a["full_name"] == "VW 3.5% 2031" and a["maturity_date"] == date(2031, 3, 15) and a["fixed_rate"] == 3.5
    assert a["seniority"] == "senior" and a["debt_type"] == "bond" and a["nominal_total"] == 1e9 and a["termination_date"] is None
    assert b["status"] == "terminated" and b["termination_date"] == date(2026, 1, 31)


def test_asset_class_and_query_exclude_structured_products():
    assert asset_class("ESVUFR") == "equity" and asset_class("DBFTFB") == "debt" and asset_class("RWSNCA") == "other"
    f = class_filter(date(2026, 12, 1))
    assert "gnr_cfi_code:ES*" in f and "gnr_cfi_code:DB*" in f and "DS*" not in f and "DE*" not in f
    assert "bnd_maturity_date:(2026 OR 2027 OR" in f and "2085)" in f and "NOW" not in f  # tokenised text field: year terms
    url = firds_url(["A" * 20, "B" * 20], 1000)
    assert "lei%3A%28AAAAAAAAAAAAAAAAAAAA+OR+BBBBBBBBBBBBBBBBBBBB%29" in url and "start=1000" in url and "latest_received_flag" in url


def test_gleif_children_page():
    page = {"data": [{"type": "lei-records", "id": "5299004WJYDGL0MKIO77", "attributes": {"lei": "5299004WJYDGL0MKIO77",
            "entity": {"legalName": {"name": "Everllence Holding Luxembourg S.A."}}}}]}
    assert gleif_children(page) == [("5299004WJYDGL0MKIO77", "Everllence Holding Luxembourg S.A.")]
    assert gleif_children({}) == []


def test_maturity_ladder_per_currency():
    it = lambda **kw: {"asset_class": "debt", "status": "active", "currency": "EUR", "maturity_date": "2028-06-30", "fixed_rate": 2.0,  # noqa: E731
                       "nominal_total": 500.0, **kw}
    items = [it(), it(maturity_date="2030-01-15", fixed_rate=4.0, nominal_total=1500.0), it(maturity_date=None, fixed_rate=None),
             it(currency="USD"), it(maturity_date="2020-01-01"), it(status="terminated"), it(asset_class="equity")]
    out = maturity_ladder(items, date(2026, 12, 1))
    eur, usd = out["by_currency"]
    assert eur["currency"] == "EUR" and eur["count"] == 3 and eur["nominal_total"] == 2500.0 and eur["perpetual_or_undated"] == 1
    assert eur["weighted_coupon_pct"] == pytest.approx(3.5)  # (500*2 + 1500*4) / 2000; the undated note has no coupon
    assert [y["year"] for y in eur["ladder"]] == [2028, 2030] and usd["count"] == 1


# ── API (own rows, deleted afterwards) ──────────────────────────

@pytest.fixture
def rate_rows():
    with connect() as conn:
        conn.execute("""insert into fx_rates (source, base, currency, day, rate) values
                        ('ecb','EUR','XTS','1901-01-01',2.0), ('ecb','EUR','XTX','1901-01-01',3.0)""")
        conn.execute("""insert into yield_curves (id, label, source, source_url, licence, kind, currency)
                        values ('test_curve','Test curve','test','https://example.org','test','spot','EUR')""")
        conn.execute("""insert into yield_curve_points (curve_id, day, tenor_months, value) values
                        ('test_curve','1901-01-01',12,1.0), ('test_curve','1901-01-01',120,2.0), ('test_curve','1900-01-01',120,3.0)""")
        conn.commit()
    yield
    with connect() as conn:
        conn.execute("delete from fx_rates where currency in ('XTS','XTX')")
        conn.execute("delete from yield_curves where id = 'test_curve'")
        conn.commit()


def test_api_convert_uses_last_day_before(rate_rows):
    r = client.get("/v1/rates/fx/convert", params={"amount": 10, "from": "XTS", "to": "XTX", "date": "1901-01-03"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["rate"] == pytest.approx(1.5) and b["result"] == pytest.approx(15) and b["rate_date"] == "1901-01-01" and b["note"]
    assert client.get("/v1/rates/fx/convert", params={"amount": 1, "from": "XTS", "to": "EUR", "date": "1901-02-01"}).status_code == 404


def test_api_fx_history_and_latest_rebased(rate_rows):
    r = client.get("/v1/rates/fx", params={"currency": "XTX", "base": "XTS", "start": "1901-01-01", "end": "1901-01-01"})
    assert r.status_code == 200 and r.json()["observations"] == [["1901-01-01", 1.5]]
    r = client.get("/v1/rates/fx/latest", params={"base": "XTS", "date": "1901-01-02"})
    assert r.status_code == 200 and r.json()["rates"]["EUR"] == pytest.approx(0.5)
    assert client.get("/v1/rates/fx", params={"currency": "XTX", "start": "1901-01-01", "end": "1901-01-01", "format": "csv"}).text.startswith("date,rate")


def test_api_curve_snapshot_compare_and_history(rate_rows):
    r = client.get("/v1/rates/curves/test_curve", params={"date": "1901-06-01", "compare": "1y"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["date"] == "1901-01-01" and [p["tenor_months"] for p in b["points"]] == [12, 120]
    assert b["compare"][0]["date"] == "1900-01-01"
    h = client.get("/v1/rates/curves/test_curve/history", params={"tenor": 120}).json()
    assert h["observations"] == [["1900-01-01", 3.0], ["1901-01-01", 2.0]]
    assert client.get("/v1/rates/curves/no_such_curve").status_code == 404


@pytest.fixture
def inst_rows():
    with connect() as conn:
        c = conn.execute("select id::text, slug from companies where merged_into_id is null order by id limit 1").fetchone()
        if not c:
            pytest.skip("no company in this database")
        conn.execute(
            """insert into instruments (company_id, isin, lei, issuer_name, issuer_relation, full_name, asset_class, debt_type, currency,
                                        maturity_date, fixed_rate, nominal_total, venues, status)
               values (%(c)s, 'XS00TESTBND1', 'TESTLEI0000000000001', null, 'self', 'Test 3%% 2099', 'debt', 'bond', 'EUR', '2099-01-01', 3.0, 1000, '{XFRA}', 'active'),
                      (%(c)s, 'XS00TESTBND2', 'TESTLEI0000000000002', 'Test Finance B.V.', 'subsidiary', 'Test 5%% 2098', 'debt', 'bond', 'EUR', '2098-01-01', 5.0, 3000, '{XLUX}', 'active')
               on conflict do nothing""", {"c": c["id"]})
        conn.commit()
    yield c
    with connect() as conn:
        conn.execute("delete from instruments where isin like 'XS00TEST%'")
        conn.commit()


def test_api_debt_ladder_and_instrument(inst_rows):
    r = client.get(f"/v1/companies/{inst_rows['slug']}/debt")
    assert r.status_code == 200, r.text
    b = r.json()
    eur = next(x for x in b["by_currency"] if x["currency"] == "EUR")
    assert eur["count"] >= 2 and any(i["name"] == "Test Finance B.V." for i in b["issuers"])
    r = client.get("/v1/instruments/xs00testbnd2")
    assert r.status_code == 200 and r.json()["companies"][0]["slug"] == inst_rows["slug"]
    assert client.get(f"/v1/companies/{inst_rows['slug']}/instruments", params={"asset_class": "debt"}).json()["count"] >= 2
