"""Method pages (app.methodology, /v1/methods, /v1/known-limitations) and the correction log (app.corrections, /v1/corrections)."""
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import corrections, methodology
from app.db import connect
from app.financials.ratios import RATIOS
from app.financials.template import DERIVED
from app.kpis.match import catalog
from app.main import app
from app.routers.screener import MARKET, SCORES

client = TestClient(app)


# ───────────── notes: complete for every metric ─────────────

def test_every_metric_has_a_complete_note():
    assert methodology.completeness() == {}


def test_every_catalog_kpi_has_its_own_note_in_both_languages():
    raw = methodology._raw()[0]
    notes = raw["methods"]
    codes = [k["code"] for k in raw["kpis"]]
    assert len(codes) == len(set(codes)) and set(codes) == set(notes)
    for c in codes:
        n = notes[c]
        assert n["formula"]["en"] and n["formula"]["de"] and n["formula"]["en"] != n["formula"]["de"], c
        assert n["limits"]["en"] and len(n["limits"]["en"]) == len(n["limits"]["de"]), c


def test_matching_still_reads_the_catalog():
    version, kpis = catalog()
    assert version and len(kpis) > 100            # the methods section does not disturb the matcher


def test_computed_metrics_are_all_described():
    notes = methodology._raw()[1]
    assert set(notes["ratios"]["items"]) == {r[0] for r in RATIOS}
    assert set(SCORES) <= set(notes["scores"]["items"]) and set(MARKET) <= set(notes["market"]["items"])
    assert {d[0] for d in DERIVED} <= set(notes["line_items"]["items"])
    for e in methodology.methods("de"):
        assert e["label"] and e["formula"] and e["point_in_time"] and e["sources"], e["code"]


def test_known_limitations_are_well_formed():
    lims = methodology.known_limitations("en")
    ids = [x["id"] for x in lims]
    assert len(ids) == len(set(ids)) >= 10
    kinds = set(methodology.KINDS)
    for x in methodology._raw()[1]["limitations"]:
        assert x["title"]["de"] and x["cause"]["de"] and x["handling"]["de"], x["id"]
        for s in x["affects"]:
            assert s in ("*", "ai") or s.split(":")[0] in {"kind", "cat", "code", "family"}, s
            if s.startswith("kind:"):
                assert s[5:] in kinds
    codes = {e["code"] for e in methodology.methods()}
    for x in lims:
        for s in x["affects"]:
            if s.startswith("code:"):
                assert s[5:] in codes, s


# ───────────── API ─────────────

def test_methods_index_and_detail():
    d = client.get("/v1/methods").json()
    assert d["kinds"]["reported"] == len(catalog()[1]) + sum(1 for k in methodology._raw()[0]["kpis"] if k["cat"] == "segment")
    extra = {}
    for n in methodology._raw()[1]["analytics"]["items"].values():   # market-wide indices and analyses carry their own kind
        extra[n["kind"]] = extra.get(n["kind"], 0) + 1
    assert d["kinds"]["ratio"] == len(RATIOS) + extra.get("ratio", 0)
    g = client.get("/v1/methods/gearing").json()
    assert g["kind"] == "ratio" and g["formula"] == "net_debt / total_equity" and g["also"] == ["reported"]
    assert any(k["id"] == "derived-definitions" for k in g["known_limitations"])
    r = client.get("/v1/methods/gearing", params={"kind": "reported"}).json()
    assert r["kind"] == "reported" and r["matching"]["patterns_de"] and r["page"] == "/methods/gearing?kind=reported"
    de = client.get("/v1/methods/net_debt", params={"lang": "de"}).json()
    assert de["label"] == "Nettofinanzverschuldung" and "Leasing" in " ".join(de["limitations"])
    assert client.get("/v1/methods/x_some_ifrs_concept").json()["category"] == "ifrs_auto"
    assert client.get("/v1/methods/no_such_metric").status_code == 404
    assert client.get("/v1/methods", params={"kind": "score"}).json()["total"] == len(SCORES) + extra.get("score", 0)


def test_known_limitations_endpoint():
    items = client.get("/v1/known-limitations", params={"lang": "de"}).json()["items"]
    assert any(i["id"] == "point-in-time-dates" and "Veröffentlichungsdatum" in i["cause"] for i in items)


# ───────────── correction log ─────────────

def test_component_of_a_version():
    assert corrections.family("us-2026.11-0") == "us"
    assert corrections.family("pdf-text-2026.12") == "pdf-text"
    assert corrections.family("2026.11-1") == "ifrs"
    assert corrections.family("share-units-2026.12") == "share-units"


@pytest.fixture
def history():
    """Superseded values of one fixture company in years no report covers, removed again afterwards."""
    with connect() as conn:
        two = conn.execute(
            """select f1.company_id::text as cid, f1.id::text as a, f2.id::text as b from filings f1
               join filings f2 on f2.company_id = f1.company_id and f2.released_at > f1.released_at + interval '30 days'
               join companies c on c.id = f1.company_id and c.merged_into_id is null
               where f1.released_at is not null limit 1""").fetchone()
        if not two:
            pytest.skip("fixture has no company with two dated filings")
        cid, a, b = two["cid"], two["a"], two["b"]
        now = conn.execute("select clock_timestamp() as t").fetchone()["t"]
        ids = []

        def add(fy, value, filing, *, known_to=None, method="pdf_table", flags=()):
            known_from = now - timedelta(hours=2) if known_to else now - timedelta(minutes=5)   # the successor starts when the old one ends
            r = conn.execute(
                """insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_end, value, currency,
                                                 source_filing_id, method, mapping_version, known_from, known_to, qc_flags)
                   values (%s, 'revenue', %s, 'FY', make_date(%s, 12, 31), %s, 'EUR', %s, %s, 'pdf-2026.11-0', %s, %s, %s) returning id::text""",
                (cid, fy, fy, value, filing, method, known_from, known_to, list(flags))).fetchone()
            ids.append(r["id"])
            return r["id"]
        t = now - timedelta(minutes=5)
        rows = {
            "fix": (add(1951, 100, a, known_to=t), add(1951, 120_000, a)),              # same filing read again: x1000
            "tiny": (add(1952, 100, a, known_to=t), add(1952, 100.2, a)),               # 0.2 %: not logged
            "withdrawn": (add(1953, 50, a, known_to=t, flags=("implausible",)), None),
            "restated": (add(1954, 200, a, known_to=t), add(1954, 210, b)),             # later filing: restatement
            "manual": (add(1955, 300, a, known_to=t), add(1955, 330, a, method="manual")),
        }
        conn.commit()
    yield cid, rows
    with connect() as conn:
        conn.execute("delete from value_corrections where old_value_id = any(%s::uuid[])", (ids,))
        conn.execute("delete from financial_values where id = any(%s::uuid[])", (ids,))


def test_scan_logs_relevant_changes_with_their_kind(history):
    cid, rows = history
    with connect() as conn:
        out = corrections.scan(conn, max_minutes=5, until=datetime.now(UTC) + timedelta(minutes=1))
        got = {r["old_value_id"]: r for r in conn.execute(
            "select old_value_id::text, kind, new_value, rel_change, note from value_corrections where company_id = %s", (cid,)).fetchall()}
    assert out["superseded_read"] >= 4
    assert got[rows["fix"][0]]["kind"] == "extraction_fix" and got[rows["fix"][0]]["rel_change"] == pytest.approx(1199.0)
    assert rows["tiny"][0] not in got
    assert got[rows["withdrawn"][0]]["kind"] == "withdrawn" and got[rows["withdrawn"][0]]["note"] == "implausible"
    assert got[rows["restated"][0]]["kind"] == "restatement"
    assert got[rows["manual"][0]]["kind"] == "manual"
    with connect() as conn:   # a second run adds nothing
        corrections.scan(conn, max_minutes=5, until=datetime.now(UTC) + timedelta(minutes=1))
        n = conn.execute("select count(*) as n from value_corrections where company_id = %s", (cid,)).fetchone()["n"]
    assert n == len(got)

    d = client.get("/v1/corrections", params={"company": cid, "global": "false", "fiscal_year": 1954}).json()
    assert d["total"] == 1 and d["items"][0]["kind"] == "restatement" and d["items"][0]["new_filing"]["id"]
    assert d["items"][0]["line_item_label"] and d["items"][0]["method_page"] == "/methods/revenue"
    k = client.get("/v1/corrections", params={"company": cid, "kind": "withdrawn", "global": "false"}).json()
    assert [i["fiscal_year"] for i in k["items"] if i["fiscal_year"] < 2000] == [1953] and k["counts"]["withdrawn"] >= 1
    big = client.get("/v1/corrections", params={"company": cid, "min_change": 10, "global": "false", "limit": 200}).json()
    assert {i["fiscal_year"] for i in big["items"] if i["fiscal_year"] < 2000} == {1951, 1953}   # the company's real history may add more
    assert client.get("/v1/corrections", params={"kind": "nonsense"}).status_code == 422


def test_method_changes_are_logged_once_per_version():
    t0 = datetime(2020, 1, 1, tzinfo=UTC)
    with connect() as conn:
        conn.execute("delete from method_versions where component = 'zz-test'")
        conn.execute("delete from value_corrections where component = 'zz-test'")
        for i, v in enumerate(("zz-test-2020.01", "zz-test-2021.01", "zz-test-2022.01")):
            conn.execute("insert into method_versions (component, version, first_seen) values ('zz-test', %s, %s)", (v, t0 + timedelta(days=400 * i)))
        corrections.log_method_changes(conn)
        corrections.log_method_changes(conn)
        conn.commit()
        rows = conn.execute("""select version_from, version_to from value_corrections where kind = 'method_change' and component = 'zz-test'
                               order by effective_at""").fetchall()
        assert [(r["version_from"], r["version_to"]) for r in rows] == [("zz-test-2020.01", "zz-test-2021.01"), ("zz-test-2021.01", "zz-test-2022.01")]
        d = client.get("/v1/corrections", params={"kind": "method_change", "limit": 200}).json()
        conn.execute("delete from value_corrections where component = 'zz-test'")
        conn.execute("delete from method_versions where component = 'zz-test'")
    assert any(i["version_to"] == "zz-test-2022.01" and i["company"] is None for i in d["items"])


def test_versions_of_this_build_are_recorded():
    with connect() as conn:
        corrections.record_versions(conn)
        comps = {r["component"] for r in conn.execute("select distinct component from method_versions").fetchall()}
        conn.rollback()
    assert {"ifrs", "us", "pdf", "kpi-catalog"} <= comps


def test_worker_runs_the_job_daily():
    from app import worker
    assert worker.JOBS["corrections"].module == "app.corrections"
    assert "corrections" in {label for label, _, _ in worker.SCHEDULE}


def test_round_two_and_three_indices_have_notes_with_limits():
    for code in ("market_sentiment_index", "market_breadth", "sector_returns", "price_move_excess_return", "accuracy_hit_rate",
                 "crypto_mnav", "procurement_revenue_share"):
        for lang in ("en", "de"):
            e = client.get(f"/v1/methods/{code}", params={"lang": lang}).json()
            assert e["definition"] and e["formula"] and e["limitations"] and e["api"], (code, lang)
    assert "Wilson" in client.get("/v1/methods/accuracy_hit_rate").json()["label"]
