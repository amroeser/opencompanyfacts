"""factors parser, OLS, sentiment lexicon, N-PORT USD rule, and the API routes (in-process)."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.factors import ols, parse_first_block, region_for
from app.funds import _date, _usd
from app.db import connect
from app.main import app
from app.sentiment import score

client = TestClient(app)


def test_parse_french_block_monthly_and_missing():
    text = "header\n\n,Mkt-RF,SMB,HML,RF\n202601,   1.00,  -0.50,  0.25,  0.30\n202602, -99.99, 0.10, 0.20, 0.30\n\n Annual\n,Mkt-RF\n2026, 1.0\n"
    header, rows = parse_first_block(text)
    assert header == ["Mkt-RF", "SMB", "HML", "RF"]
    assert rows[0][0] == date(2026, 1, 31) and rows[0][1] == [0.01, -0.005, 0.0025, 0.003]
    assert rows[1][1][0] is None  # -99.99 = missing
    assert len(rows) == 2  # annual block not read


def test_ols_recovers_known_coefficients():
    xs = [[float(i), float((i * 7) % 5)] for i in range(30)]
    y = [0.5 + 2.0 * a - 1.5 * b for a, b in xs]
    res = ols(y, xs, ["a", "b"])
    c = res["coefficients"]
    assert c["alpha"]["value"] == pytest.approx(0.5, abs=1e-9)
    assert c["a"]["value"] == pytest.approx(2.0, abs=1e-9) and c["b"]["value"] == pytest.approx(-1.5, abs=1e-9)
    assert res["r_squared"] == pytest.approx(1.0)


def test_region_mapping():
    assert region_for("US") == "us" and region_for("DE") == "europe" and region_for("JP") == "developed" and region_for(None) == "developed"


def test_sentiment_lexicon_and_negation():
    assert score("Siemens beats estimates, raises outlook")[0] > 0
    assert score("Bayer warns of lower profit after lawsuit")[0] < 0
    assert score("ASML does not expect growth this year")[0] < 0  # negated positive
    assert score("Quarterly report published") == (0.0, 0, 0)
    assert score("Gewinn steigt deutlich")[0] > 0


def test_nport_value_is_usd_and_dates():
    assert _usd({"CURRENCY_VALUE": "6327955.85", "CURRENCY_CODE": "KRW", "EXCHANGE_RATE": "1549.3"}) == pytest.approx(6327955.85)
    assert _usd({"CURRENCY_VALUE": ""}) == 0.0
    assert _date("30-SEP-2026") == date(2026, 9, 30) and _date("2026-09-30") == date(2026, 9, 30) and _date("") is None


def test_factors_route():
    r = client.get("/v1/factors", params={"region": "us", "limit": 3})
    assert r.status_code == 200
    body = r.json()
    assert "French" in body["source"] and len(body["rows"]) <= 3
    assert client.get("/v1/factors", params={"region": "mars"}).status_code == 422


def test_factor_exposure_has_result_or_reason():
    r = client.get("/v1/companies/asml-holding-n-v/factor-exposure")
    assert r.status_code == 200
    b = r.json()
    assert (b["result"] is None) == (b["null_reason"] is not None)


def test_funds_routes():
    r = client.get("/v1/companies/asml-holding-n-v/funds", params={"limit": 3})
    assert r.status_code == 200
    b = r.json()
    assert "N-PORT" in b["source"]
    if b["funds"]:
        f = client.get(f"/v1/funds/{b['funds'][0]['fund_id']}")
        assert f.status_code == 200 and f.json()["holdings"]
    assert client.get("/v1/funds/not-a-uuid").status_code == 404


def test_funds_list_leaves_out_stale_series_unless_searched():
    """The browse list holds only series that reported within a year of the newest report; a search still finds old ones."""
    funds = client.get("/v1/funds", params={"limit": 200}).json()["funds"]
    dates = [date.fromisoformat(f["report_date"]) for f in funds if f["report_date"]]
    if dates:
        assert (max(dates) - min(dates)).days <= 366
    with connect() as conn:
        old = conn.execute(
            """select name from funds where is_latest and report_date <
                 (select max(report_date) from funds where is_latest) - interval '12 months' order by total_net_assets desc nulls last limit 1""").fetchone()
    if old:
        hits = client.get("/v1/funds", params={"q": old["name"][:100], "limit": 200}).json()["funds"]
        assert any(h["name"] == old["name"] for h in hits)


def test_portfolio_analytics_stateless():
    r = client.post("/v1/portfolio/analytics", json={"positions": [
        {"company": "asml-holding-n-v", "shares": 2, "price": 500}, {"company": "no-such-company", "shares": 1}]})
    assert r.status_code == 200
    b = r.json()
    assert len(b["positions"]) == 1 and any("unknown company" in n for n in b["notes"])
    assert b["positions"][0]["weight"] == pytest.approx(1.0)
    assert (b["risk"]["result"] is None) == (b["risk"]["null_reason"] is not None)
    assert client.post("/v1/portfolio/analytics", json={"positions": []}).status_code == 422


def test_news_sentiment_route():
    r = client.get("/v1/companies/asml-holding-n-v/news-sentiment")
    assert r.status_code == 200 and "lexicon" in r.json()
