"""Fund look-through from N-PORT (app.funds.lookthrough) and its routes."""
from __future__ import annotations

import csv
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.funds import lookthrough as LT

HOLD = ["ACCESSION_NUMBER", "HOLDING_ID", "ISSUER_NAME", "ISSUER_LEI", "ISSUER_CUSIP", "CURRENCY_VALUE", "PERCENTAGE", "ASSET_CAT", "ISSUER_TYPE", "INVESTMENT_COUNTRY"]


def test_concentration_counts_issuers_not_lines():
    c = LT.concentration([25.0, 25.0, 25.0, 25.0])
    assert c["top10_pct"] == 100.0 and c["hhi"] == 0.25 and c["effective_n"] == 4.0
    c = LT.concentration([50.0] + [1.0] * 50 + [-3.0])         # a short does not make a fund more diversified
    assert c["effective_n"] < 4 and c["top10_pct"] == 59.0
    assert LT.concentration([]) == {"top10_pct": None, "hhi": None, "effective_n": None}


def test_overlap_is_the_sum_of_the_smaller_weights():
    o = LT.overlap({"a": 10.0, "b": 5.0, "c": 1.0}, {"a": 4.0, "b": 8.0, "d": 30.0})
    assert o["overlap_pct"] == 9.0 and o["a_in_b_pct"] == 15.0 and o["common"] == 2 and o["top"][0] == ("b", 5.0)
    assert LT.overlap({"a": 60.0, "b": 40.0}, {"a": 60.0, "b": 40.0})["overlap_pct"] == 100.0


def test_top_mix_keeps_the_largest_and_sums_the_rest():
    assert LT.top_mix({"US": 70.0, "DE": 20.0, "FR": 6.0, "IT": 4.0}, 2) == {"US": 70.0, "DE": 20.0, "other": 10.0}


def test_is_etf_from_the_name():
    assert LT.is_etf("iShares Core S&P 500 ETF", "iShares Trust") and LT.is_etf("Fund X", "Select Sector SPDR Exchange-Traded Trust")
    assert not LT.is_etf("Vanguard Wellington Fund", "Vanguard Wellington Fund")


def test_profiles_from_a_small_nport_file(tmp_path, monkeypatch):
    rows = [("A1", "1", "Apple Inc", "LEIAPPLE", "037833100", "600", "60", "EC", "CORP", "US"),
            ("A1", "2", "US Treasury", "", "912828XX0", "300", "30", "DBT", "UST", "US"),
            ("A1", "3", "SAP SE", "LEISAP", "", "50", "5", "EC", "CORP", "DE"),
            ("A1", "4", "SAP SE", "LEISAP", "", "50", "5", "EC", "CORP", "DE"),        # a second line of the same issuer
            ("B2", "5", "Apple Inc", "LEIAPPLE", "037833100", "100", "100", "EC", "CORP", "US")]
    buf = io.StringIO()
    w = csv.writer(buf, delimiter="\t")
    w.writerow(HOLD)
    w.writerows(rows)
    path = tmp_path / "2026q3_nport.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("FUND_REPORTED_HOLDING.tsv", buf.getvalue())
    monkeypatch.setattr(LT, "PASSES", 2)
    p = LT.profiles(path, lambda r: ("apple-id", "lei", 1.0) if r["ISSUER_LEI"] == "LEIAPPLE" else None)
    a = p["A1"]
    assert a["positions"] == 4 and a["issuers"] == 3 and a["asset"] == {"EC": 70.0, "DBT": 30.0} and a["country"] == {"US": 90.0, "DE": 10.0}
    assert a["matched_pct"] == 60.0 and a["top"][0]["company_id"] == "apple-id" and [t["pct"] for t in a["top"]] == [60.0, 30.0, 10.0]
    assert a["effective_n"] == pytest.approx(1 / (0.6 ** 2 + 0.3 ** 2 + 0.1 ** 2), abs=0.1) and p["B2"]["effective_n"] == 1.0
    assert sorted(w for _, w in a["weights"]) == [10.0, 30.0, 60.0] and a["debt"] is None     # no DEBT_SECURITY table in this file


def test_routes_answer_for_a_stored_fund():
    from app.db import connect
    from app.main import app
    with connect() as conn:
        if not conn.execute("select to_regclass('fund_profiles') as t").fetchone()["t"]:
            pytest.skip("fund_profiles missing")
        r = conn.execute("select fund_id::text from fund_profiles order by matched_pct desc limit 2").fetchall()
    if len(r) < 2:
        pytest.skip("no fund profiles loaded")
    c = TestClient(app)
    lt = c.get(f"/v1/funds/{r[0]['fund_id']}/look-through").json()
    assert lt["positions"] > 0 and lt["asset_classes"] and lt["top"] and lt["concentration"]["effective_n"] > 0
    assert 0 <= lt["sectors"]["covered_pct"] <= lt["sectors"]["of_equity_pct"] + 1e-6
    o = c.get(f"/v1/funds/overlap?a={r[0]['fund_id']}&b={r[0]['fund_id']}").json()
    assert o["overlap_pct"] == pytest.approx(o["a"]["known_pct"], abs=0.01)
    s = c.get("/v1/funds", params={"q": lt["name"].split()[0]}).json()
    assert s["funds"]
    assert c.get("/v1/funds/00000000-0000-0000-0000-000000000000/look-through").status_code == 404


def test_look_through_names_the_newest_report_of_the_series():
    """latest_id is the report the analysis calls newest, so the page can say "older report" from the look-through alone."""
    from app.db import connect
    from app.main import app
    with connect() as conn:
        if not conn.execute("select to_regclass('fund_profiles') as t").fetchone()["t"]:
            pytest.skip("fund_profiles missing")
        r = conn.execute("""select f.id::text from funds f join fund_profiles p on p.fund_id = f.id
                            where f.series_id in (select series_id from funds g join fund_profiles q on q.fund_id = g.id
                                                  group by 1 having count(distinct g.report_date) > 1)
                            order by f.report_date limit 1""").fetchone()
    if not r:
        pytest.skip("no fund with more than one stored report")
    c = TestClient(app)
    lt = c.get(f"/v1/funds/{r['id']}/look-through").json()
    an = c.get(f"/v1/funds/{r['id']}/analysis").json()
    assert lt["latest_id"] == an["fund"]["latest_id"] != r["id"]
    assert c.get(f"/v1/funds/{lt['latest_id']}/look-through").json()["latest_id"] == lt["latest_id"]
