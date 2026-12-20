"""Reader-trust features: explain this number, freshness, multiples history,
index bulk downloads. Runs against the local database; tests skip when the sample data is missing."""
import csv
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from app import bulk_reports as br
from app.db import connect
from app.main import app

client = TestClient(app)


def _company_with(sql: str) -> str:
    with connect() as conn:
        r = conn.execute(sql).fetchone()
    if not r:
        pytest.skip("no sample company in this database")
    return r["slug"]


@pytest.fixture(scope="module")
def xbrl_company() -> str:
    return _company_with(
        """select c.slug from companies c where exists (select 1 from financial_values fv where fv.company_id = c.id
             and fv.known_to is null and fv.method = 'xbrl' and fv.line_item_code = 'revenue')
             and exists (select 1 from company_scores s where s.company_id = c.id) order by c.slug = 'sap-se' desc limit 1""")


@pytest.fixture(scope="module")
def dax_year() -> int:
    with connect() as conn:
        r = conn.execute(
            """select f.fiscal_year from index_members im join filings f on f.company_id = im.company_id
               join filing_types t on t.id = f.filing_type_id where im.index_code = 'DAX' and t.code = 'AR' and f.fiscal_year is not null
               group by 1 order by count(*) desc limit 1""").fetchone()
    if not r:
        pytest.skip("no DAX annual reports in this database")
    return r["fiscal_year"]


# ───────────── explain this number ─────────────

def test_ratios_name_the_source_of_every_input(xbrl_company):
    d = client.get(f"/v1/companies/{xbrl_company}/ratios").json()
    assert {"sources", "filings"} <= set(d)
    year = str(d["years"][0])
    gm = next(r for r in d["ratios"] if r["code"] == "net_margin")
    for code in gm["values"][year]["inputs"]:
        cell = d["sources"][year].get(code)
        if gm["values"][year]["inputs"][code] is None:
            continue
        assert cell and cell["filing_id"] in d["filings"]
        assert cell["method"] and cell["value"] == pytest.approx(gm["values"][year]["inputs"][code])


def test_xbrl_inputs_carry_their_concept(xbrl_company):
    d = client.get(f"/v1/companies/{xbrl_company}/ratios").json()
    year = str(d["years"][0])
    rev = d["sources"][year]["revenue"]
    if rev["method"] == "xbrl":
        assert rev["concept"] and ":" in rev["concept"]


def test_scores_trace_both_fiscal_years(xbrl_company):
    d = client.get(f"/v1/companies/{xbrl_company}/scores").json()
    assert str(d["fiscal_year"]) in d["sources"]
    assert all(c["filing_id"] in d["filings"] for y in d["sources"].values() for c in y.values() if c["filing_id"])


def test_key_figures_name_method_and_page(xbrl_company):
    items = client.get(f"/v1/companies/{xbrl_company}/key-figures").json()["items"]
    assert all("method" in i and "page" in i for i in items)
    assert any(i["method"] for i in items)


# ───────────── freshness ─────────────

def test_freshness_reports_as_of_and_lags(xbrl_company):
    f = client.get(f"/v1/companies/{xbrl_company}/freshness").json()
    assert f["figures"]["period_end"] and f["figures"]["published"] >= f["figures"]["period_end"]
    assert f["figures"]["report_lag_days"] >= 0
    assert f["latest_filing"]["ingest_lag_days"] >= 0
    assert isinstance(f["stale"], bool)


def test_freshness_unknown_company_is_404():
    assert client.get("/v1/companies/no-such-company-xyz/freshness").status_code == 404


# ───────────── multiples history ─────────────

def test_multiples_history_is_point_in_time(xbrl_company):
    d = client.get(f"/v1/companies/{xbrl_company}/multiples-history").json()
    assert d["exported"] is False and set(d["formulas"]) == {"pe", "pb", "ev_ebitda"}
    if not d["points"]:
        assert d["reason"] in ("no_prices", "no_figures", "missing_inputs", "implausible", "no_overlap")
        return
    with connect() as conn:
        pub = {r["fiscal_year"]: r["d"] for r in conn.execute(
            """select fv.fiscal_year, min(f.released_at::date)::text as d from financial_values fv join filings f on f.id = fv.source_filing_id
               join companies c on c.id = fv.company_id where c.slug = %s and fv.known_to is null and fv.fiscal_period = 'FY'
               group by 1""", (xbrl_company,)).fetchall()}
    for p in d["points"]:
        assert pub[p["fiscal_year"]] <= p["date"], "a week must only use a report already published"
        assert any(p[k] is not None for k in ("pe", "pb", "ev_ebitda"))


def test_multiples_history_without_prices_says_why():
    slug = _company_with(
        """select c.slug from companies c where exists (select 1 from financial_values fv where fv.company_id = c.id and fv.known_to is null)
           and not exists (select 1 from price_bars p where p.company_id = c.id) limit 1""")
    d = client.get(f"/v1/companies/{slug}/multiples-history").json()
    assert d["points"] == [] and d["reason"] == "no_prices"


# ───────────── bulk downloads ─────────────

def test_restricted_sources_are_never_redistributable():
    rows = [{"filing_id": "a" * 36, "source_key": "de_issuer_ir", "has_text": True},
            {"filing_id": "b" * 36, "source_key": "xbrl_org_esef", "has_text": False},
            {"filing_id": None, "source_key": None, "has_text": False}]
    out = br.manifest_rows(rows)
    assert [r["redistributable"] for r in out] == ["no", "yes", ""]
    assert out[1]["markdown_path"] == "" and out[0]["markdown_path"].endswith("/markdown")


def test_bulk_summary_lists_years(dax_year):
    d = client.get("/v1/indices/DAX/reports/summary").json()
    assert d["members"] > 0 and any(y["fiscal_year"] == dax_year for y in d["years"])
    assert any("prices" in e for e in d["excluded"])


def test_bulk_manifest_csv(dax_year):
    r = client.get(f"/v1/indices/DAX/reports?fiscal_year={dax_year}&format=csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert rows and set(br.MANIFEST_FIELDS) == set(rows[0])
    assert all(x["redistributable"] == "no" for x in rows if x["source_key"] in br.RESTRICTED_SOURCES)


def test_bulk_zip_leaves_out_prices_and_issuer_text(dax_year):
    r = client.get(f"/v1/indices/DAX/reports?fiscal_year={dax_year}&content=all")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    assert {"manifest.csv", "financials.csv", "README.txt"} <= set(names)
    assert not any("price" in n for n in names)
    man = {x["filing_id"]: x for x in csv.DictReader(io.StringIO(z.read("manifest.csv").decode()))}
    for n in names:
        if n.startswith("markdown/"):
            fid8 = n.rsplit("-", 1)[1].removesuffix(".md")
            src = next(x for k, x in man.items() if k.startswith(fid8))
            assert src["source_key"] not in br.RESTRICTED_SOURCES
    fin = list(csv.DictReader(io.StringIO(z.read("financials.csv").decode())))
    assert not any(row["line_item"].startswith("mkt_") for row in fin)
    assert "LOCAL RESEARCH USE ONLY" not in z.read("README.txt").decode()


def test_bulk_issuer_text_needs_local_research_mode(dax_year, monkeypatch):
    monkeypatch.delenv("OPENCOMPANYFACTS_LOCAL_RESEARCH", raising=False)
    import app.routers.bulk as bulk
    monkeypatch.setattr(bulk, "local_research", lambda: False)
    r = client.get(f"/v1/indices/DAX/reports?fiscal_year={dax_year}&include_issuer_text=true")
    assert r.status_code == 403


def test_bulk_issuer_text_is_labelled_in_local_mode(dax_year, monkeypatch):
    import app.routers.bulk as bulk
    monkeypatch.setattr(bulk, "local_research", lambda: True)
    r = client.get(f"/v1/indices/DAX/reports?fiscal_year={dax_year}&content=markdown&include_issuer_text=true")
    assert r.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert r.headers.get("x-usage", "").startswith("local research use only")
    if int(r.headers["x-texts"]):
        assert "LOCAL RESEARCH USE ONLY" in z.read("README.txt").decode()


def test_bulk_unknown_index_is_404():
    assert client.get("/v1/indices/NOPE/reports?fiscal_year=2024").status_code == 404
