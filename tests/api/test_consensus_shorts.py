"""Company-compiled consensus (app.consensus) and net short positions (app.shorts): parsers, API, exports, schedule."""
from __future__ import annotations

import io
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.consensus import parse as P
from app.db import connect
from app.main import app
from app.shorts import parse_amf, parse_fca

client = TestClient(app, client=("203.0.113.240", 40000))


# ── parsers (network-free, real layouts in miniature) ─────────────────

def test_periods_cover_common_headers():
    assert P._periods("Q3/2025 Q3/2026 FY2026 FY2027", 2026) == [("Q3", 2025), ("Q3", 2026), ("FY", 2026), ("FY", 2027)]
    assert P._periods("FY 25/26 FY 26/27", 2026) == [("FY", 2026), ("FY", 2027)]  # split fiscal year: the year it ends in
    assert P._periods("2026 2027 2028", 2026) == [("FY", 2026), ("FY", 2027), ("FY", 2028)]
    assert P._periods("Revenue grew in 2025", 2026) == []


def test_row_layout_with_actual_column_and_right_alignment():
    lines = ["Consensus report", "includes estimates between 25 Sep 2026 and 12 Oct 2026", "Q3/2025 Q3/2026 FY2026 FY2027",
             "Actual Mean Minimum Median Maximum # est. Mean Minimum Median Maximum # est. Mean Minimum Median Maximum # est.",
             "P&L (in €m)",
             "Total Net Revenue 1,440 1,598 1,561 1,596 1,627 14 6,588 6,523 6,590 6,635 14 6,895 6,785 6,899 6,989 14",
             "DPS (in Euro) 4.72 4.40 4.69 5.63 14 5.10 4.60 5.10 6.11 14"]
    p = P.parse_rows(lines, {"groups": [["actual"], ["mean", "low", "median", "high", "n"]]}, 2026)
    rev = {(v.period, v.fiscal_year): v for v in p.values if v.metric == "revenue"}
    assert rev[("FY", 2026)].mean == 6588 and rev[("FY", 2026)].low == 6523 and rev[("FY", 2026)].n == 14
    assert rev[("FY", 2026)].unit == "€m"
    dps = [v for v in p.values if v.metric == "dps"]
    assert {v.fiscal_year for v in dps} == {2026, 2027}  # aligned from the right: no quarterly DPS
    assert p.as_of == date(2026, 10, 12)


def test_decimal_comma_and_column_headers_on_separate_lines():
    lines = ["Q3", "FY 26", "FY 27", "Group revs [€ million]",
             "Group revs 30.100 12 30.500 29.800 30.050 120.000 13 121.000 118.000 119.900 124.000 13 126.000 121.000 123.500"]
    p = P.parse_rows(lines, {"groups": [["median", "n", "high", "low", "mean"]], "decimal": ","}, 2026)
    fy26 = next(v for v in p.values if v.period == "FY" and v.fiscal_year == 2026)
    assert fy26.metric == "revenue" and fy26.mean == 119900 and fy26.median == 120000 and fy26.high == 121000


def test_html_columns_layout():
    page = ("<h2>Consensus Group FY 2026 as at October 20, 2026</h2><table><tr><th></th><th>Sales</th><th>EBIT margin</th></tr>"
            "<tr><td>Average</td><td>13,670.3</td><td>13.7%</td></tr><tr><td>Median</td><td>13,615.4</td><td>13.8%</td></tr>"
            "<tr><td>Minimum</td><td>13,479.3</td><td>13.5%</td></tr><tr><td>Maximum</td><td>13,983.2</td><td>13.8%</td></tr>"
            "<tr><td>#Estimates</td><td>12</td><td>12</td></tr></table>")
    p = P.parse_html_columns(page, 2026)
    sales = next(v for v in p.values if v.label == "Sales")
    assert (sales.metric, sales.fiscal_year, sales.mean, sales.n) == ("revenue", 2026, 13670.3, 12)
    assert next(v for v in p.values if v.label == "EBIT margin").unit == "%"
    assert p.as_of == date(2026, 10, 20)


def test_stat_row_layout_and_median_only_header():
    lines = ["Earnings estimates as of 13 March 2026", "FY 2026 FY 2027", "Total revenue",
             "- Number of Estimates 6 6", "- Highest 1473.96 1630.1", "- Consensus 1412.74 1521.32",
             "- Median 1401.86 1500.47", "- Lowest 1395.53 1492.49"]
    p = P.parse_stat_rows(lines, 2026)
    v = next(v for v in p.values if v.fiscal_year == 2027)
    assert (v.metric, v.mean, v.median, v.low, v.high, v.n) == ("revenue", 1521.32, 1500.47, 1492.49, 1630.1, 6)
    med = P.parse_stat_rows(["Consensus as of November 2nd, 2026", "Median1) (in €m) FY 2026 FY 2027", "Revenues 88061.1 90903.4"], 2026)
    assert med.values[0].median == 88061.1 and med.values[0].mean is None and med.as_of == date(2026, 11, 2)


def test_auto_layout_rejects_implausible_orders_and_drops_actuals():
    p = P.Parsed(values=[P.Value("Revenue", 2026, "FY", None, mean=10, low=12, high=11)])
    assert P.plausibility(p) == 0.0
    old = P.Value("Revenue", 2024, "FY", None, mean=9.0)
    assert P._looks_actual(old, date(2026, 11, 1))
    assert not P._looks_actual(P.Value("Revenue", 2024, "FY", None, mean=9.0, n=3), date(2026, 11, 1))


def test_metric_goes_to_the_most_group_level_label():
    vals = [P.Value("Gross revs in $ (US GAAP)", 2026, "FY", None, mean=1), P.Value("Group revs", 2026, "FY", None, mean=2),
            P.Value("t/o Software", 2026, "FY", None, mean=3)]
    P.assign_metrics(vals)
    assert [v.metric for v in vals] == ["other", "revenue", "other"]


def test_short_position_parsers():
    amf = ('"Detenteur de la position courte nette";"Legal Entity Identifier detenteur";"Emetteur / issuer";"Ratio";"code ISIN";'
           '"Date de debut position";"Date de debut de publication position";"Date de fin de publication position"\n'
           '"FUND LP";"549300CTKKI0FKNCD259";"ISSUER SA";"0.61";"FR0000000001";"2026-10-30";"2026-11-02";""\n')
    r = parse_amf(amf, "https://example.org/amf.csv")[0]
    assert (r["regulator"], r["holder_lei"], r["net_short_pct"], r["position_date"], r["published_to"]) == \
        ("AMF", "549300CTKKI0FKNCD259", 0.61, date(2026, 10, 30), None)
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Position Holder", "Name of Share Issuer", "ISIN", "Net Short Position (%)", "Position Date"])
    ws.append(["Fund Ltd", "ISSUER PLC", "GB0000000001", 0.72, date(2026, 7, 1)])
    buf = io.BytesIO()
    wb.save(buf)
    r = parse_fca(buf.getvalue())[0]
    assert (r["regulator"], r["isin"], r["net_short_pct"], r["position_date"]) == ("FCA", "GB0000000001", 0.72, date(2026, 7, 1))


# ── API against the dev database ─────────────────────────────────────

@pytest.fixture()
def consensus_company():
    with connect() as conn:
        c = conn.execute("select id::text, slug from companies order by created_at limit 1").fetchone()
        snap = conn.execute(
            """insert into consensus_snapshots (company_id, as_of, source_url, page_url, format, provider_note, n_analysts, sha256)
               values (%s, '2026-10-01', 'https://example.org/test-consensus.pdf', null, 'pdf', 'test', 7, repeat('a', 64))
               returning id""", (c["id"],)).fetchone()
        conn.execute("""insert into consensus_values (snapshot_id, metric, label, fiscal_year, period, unit, mean, median, low, high, n)
                        values (%s, 'revenue', 'Revenue', 2026, 'FY', '€m', 100, 99, 95, 105, 7),
                               (%s, 'other', 'Segment A', 2026, 'FY', '€m', 40, null, null, null, 5)""", (snap["id"], snap["id"]))
        conn.commit()
    yield c
    with connect() as conn:
        conn.execute("delete from consensus_snapshots where id = %s", (snap["id"],))
        conn.commit()


def test_consensus_endpoint_returns_latest_snapshot_with_label(consensus_company):
    d = client.get(f"/v1/companies/{consensus_company['slug']}/consensus").json()
    assert d["snapshot"]["source_url"] == "https://example.org/test-consensus.pdf"
    assert d["metrics"][0]["metric"] == "revenue" and d["metrics"][0]["periods"][0]["mean"] == 100
    assert d["other"][0]["label"] == "Segment A"
    assert "not an independent consensus" in d["label"]


def test_consensus_endpoint_empty_state():
    with connect() as conn:
        c = conn.execute("""select slug from companies c where not exists (select 1 from consensus_snapshots s where s.company_id = c.id)
                            limit 1""").fetchone()
    d = client.get(f"/v1/companies/{c['slug']}/consensus").json()
    assert d["snapshot"] is None and d["metrics"] == [] and d["note"]


def test_short_positions_endpoint_and_screen():
    with connect() as conn:
        row = conn.execute("""select c.slug from short_positions s join companies c on c.id = s.company_id
                              where s.regulator = 'AMF' and s.published_to is null limit 1""").fetchone()
    if not row:
        pytest.skip("no AMF short positions loaded (run python -m app.shorts)")
    d = client.get(f"/v1/companies/{row['slug']}/short-positions?days=365").json()
    assert d["series"] and all(p["total_pct"] >= 0 for p in d["series"])
    assert all(p["net_short_pct"] >= 0.5 and p["regulator"] != "FCA" for p in d["current"])
    assert "0.5 %" in d["note"]
    s = client.get("/v1/shorts/screen?limit=5").json()
    assert len(s["items"]) <= 5 and s["items"] == sorted(s["items"], key=lambda r: -r["total_pct"])


def test_consensus_tables_stay_out_of_the_export_and_jobs_are_scheduled():
    from app import exports, worker
    with connect() as conn:
        tables = exports._tables(conn)
    assert not [t for t in tables if t.startswith("consensus_")]
    assert "short_positions" in tables  # AMF Licence Ouverte 2.0 / FCA OGL: redistributable with attribution
    assert {"consensus", "shorts"} <= set(worker.JOBS)
    assert {"consensus", "shorts"} <= {label for label, *_ in worker.SCHEDULE}
