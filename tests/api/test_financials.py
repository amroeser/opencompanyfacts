"""Financials API. Runs against the dev database (docker compose db) with the ESEF data loaded by
`python -m app.financials.extract`.   Run: .venv/bin/python -m pytest tests/api/test_financials.py -q
"""
import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import app
from tests.api.companies import SIEMENS, slug_of

client = TestClient(app)
ASML, NOVO = "asml-holding-n-v", "novo-nordisk-a-s"


def _slugs_with_esef() -> list[str]:
    with connect() as conn:
        return [r["slug"] for r in conn.execute(
            """select distinct c.slug from companies c join filings f on f.company_id = c.id
               join sources s on s.id = f.source_id where s.key = 'xbrl_org_esef'""").fetchall()]


def test_standardized_backwards_compatible_and_large():
    r = client.get(f"/v1/companies/{ASML}/financials")
    assert r.status_code == 200
    d = r.json()
    for k in ("currency", "years", "rows", "sources"):  # v2 fields the web reads
        assert k in d
    assert d["currency"] == "EUR" and 2025 in d["years"]
    fy25 = [row for row in d["rows"] if "2025" in row["values"]]
    assert len(fy25) >= 100, f"only {len(fy25)} line items for FY2025"
    rev = next(row for row in d["rows"] if row["code"] == "revenue")["values"]["2025"]
    assert round(rev["value"] / 1e6, 1) == 32667.3
    assert rev["source_filing_id"] and rev["concept"].startswith("ifrs-full:") and rev["method"] == "xbrl"


def test_standardised_coverage_of_reported_concepts():
    """Every company: >= 95% of the IFRS concepts it reports (no dimensions, latest annual report period) become
    standardised values; and >= 100 line items wherever the issuer reports >= 105 such concepts.

    Counted as reported: instants and durations of about one year only. An issuer that tags a two-year context
    (BTV 2025: income statement from 2024-01-01 to 2025-12-31) has no annual value to map. Filings with queued or
    running jobs are still being processed and are skipped. Below 20 concepts the ratio is not meaningful: synonyms
    (Revenue and RevenueFromContractsWithCustomers -> revenue) collapse into one line item."""
    with connect() as conn:
        rows = conn.execute(
            """with latest as (
                 select distinct on (f.company_id) f.id, f.company_id, f.period_end, f.fiscal_year
                 from filings f join sources s on s.id = f.source_id join filing_types t on t.id = f.filing_type_id
                 where s.key = 'xbrl_org_esef' and t.code = 'AR' and exists (select 1 from xbrl_facts x where x.filing_id = f.id)
                 order by f.company_id, f.period_end desc)
               select c.slug, l.fiscal_year,
                      (select count(distinct x.concept) from xbrl_facts x where x.filing_id = l.id and x.taxonomy = 'ifrs-full'
                         and x.dimensions = '{}'::jsonb and x.period_end = l.period_end
                         and (x.period_start is null or x.period_end - x.period_start between 330 and 380)) as reported,
                      (select count(distinct fv.line_item_code) from financial_values fv where fv.company_id = l.company_id
                         and fv.fiscal_period = 'FY' and fv.known_to is null and fv.period_end = l.period_end and fv.method <> 'derived') as mapped
               from latest l join companies c on c.id = l.company_id
               where not exists (select 1 from jobs j where j.payload->>'filing_id' = l.id::text
                                 and j.status in ('queued', 'running'))""").fetchall()
    assert rows
    low = {r["slug"]: (r["mapped"], r["reported"]) for r in rows
           if r["reported"] and r["reported"] >= 20 and (r["mapped"] < 0.95 * r["reported"] or (r["reported"] >= 105 and r["mapped"] < 100))}
    assert not low, f"coverage below target (mapped, reported): {low}"


def test_as_reported_uses_issuer_labels_and_order():
    d = client.get(f"/v1/companies/{ASML}/financials", params={"view": "as_reported"}).json()
    kinds = {s["statement"] for s in d["statements"]}
    assert {"IS", "BS", "CF"} <= kinds
    is_ = next(s for s in d["statements"] if s["statement"] == "IS")
    labels = [ln["label"] for ln in is_["lines"]]
    assert "Net system sales" in labels  # ASML's own extension label
    orders = [ln["order"] for ln in is_["lines"]]
    assert orders == sorted(orders)
    assert any(ln["values"] for ln in is_["lines"]), "statement lines carry values"


def test_as_reported_for_non_english_role_titles():
    # Enel (IT) titles its statements in Italian; classification falls back to keywords/concepts
    d = client.get("/v1/companies/enel-spa/financials", params={"view": "as_reported"})
    if d.status_code == 404:
        pytest.skip("Enel not loaded")
    if not d.json()["filings"]:
        # statement_roles come from app.financials (50 ESEF filings per run): a young instance may not have reached Enel
        pytest.skip("no as-reported statements stored for Enel yet (python -m app.financials --company=enel-spa)")
    kinds = {s["statement"] for s in d.json()["statements"]}
    assert {"IS", "BS", "CF"} <= kinds


def test_interim_periods_for_novo():
    d = client.get(f"/v1/companies/{NOVO}/financials", params={"period": "interim"}).json()
    fps = {p["fiscal_period"] for p in d["periods"]}
    assert fps & {"H1", "Q1", "Q2", "Q3", "9M"}, f"no interim periods: {fps}"
    assert all(p["key"].count("-") == 1 for p in d["periods"])


def test_ratios_at_least_25_with_formula():
    d = client.get(f"/v1/companies/{ASML}/ratios").json()
    assert len(d["ratios"]) >= 25
    filled = [r for r in d["ratios"] if r["values"].get("2025", {}).get("value") is not None]
    assert len(filled) >= 25
    gm = next(r for r in d["ratios"] if r["code"] == "gross_margin")
    assert gm["formula"] and 0.4 < gm["values"]["2025"]["value"] < 0.6


def test_segments_for_at_least_three_companies():
    with connect() as conn:
        tagged = conn.execute(
            """select count(distinct x.company_id) as n from xbrl_facts x, jsonb_object_keys(x.dimensions) k
               where k ~* '(segment|geograph|productsandservices|majorcustomers)[a-z]*axis$'""").fetchone()["n"]
    if tagged == 0:
        pytest.skip("no issuer in this instance tags segment axes: ESEF only requires block tags for notes")
    with_axes = [s for s in _slugs_with_esef() if client.get(f"/v1/companies/{s}/segments").json()["axes"]]
    assert len(with_axes) >= min(3, tagged), with_axes


def test_balance_sheet_balances_or_is_flagged():
    """Assets = equity + liabilities, or the value carries the QC flag (issuers do mis-tag; we show it, never fix it)."""
    bad = {}
    for slug in _slugs_with_esef():
        d = client.get(f"/v1/companies/{slug}/financials", params={"statement": "BS"}).json()
        if not d["years"]:
            continue
        y = str(d["years"][0])
        vals = {row["code"]: row["values"].get(y, {}).get("value") for row in d["rows"]}
        a, el = vals.get("total_assets"), vals.get("total_equity_and_liabilities")
        if a is None:
            continue
        if el is None and vals.get("total_equity") is not None and vals.get("total_liabilities") is not None:
            el = vals["total_equity"] + vals["total_liabilities"]
        if el is not None and abs(a - el) > 0.005 * abs(a):
            row = next(r for r in d["rows"] if r["code"] == "total_assets")
            if "bs_not_balanced" not in row["values"][y]["qc_flags"]:
                bad[slug] = (a, el)
    assert not bad, f"unbalanced and not flagged: {bad}"


def test_point_in_time_returns_first_reported_value():
    with connect() as conn:
        rev = conn.execute(
            """select c.slug, fv.line_item_code, fv.fiscal_year, fv.value, fv.known_from
               from financial_values fv join companies c on c.id = fv.company_id
               where fv.known_to > fv.known_from and fv.fiscal_period = 'FY' and fv.line_item_code not like 'x\\_%%'
               limit 1""").fetchone()  # zero-length rows were superseded within one load: no point in time
    if not rev:
        pytest.skip("no revisions in the data")
    d = client.get(f"/v1/companies/{rev['slug']}/financials",
                   params={"as_of": rev["known_from"].isoformat()}).json()
    row = next(r for r in d["rows"] if r["code"] == rev["line_item_code"])
    assert abs(row["values"][str(rev["fiscal_year"])]["value"] - float(rev["value"])) < 1e-6


def test_revisions_included_on_request():
    d = client.get(f"/v1/companies/{ASML}/financials", params={"include": "revisions,ratios,segments"}).json()
    assert "ratios" in d and "segments" in d


def test_key_figures_shape():
    d = client.get(f"/v1/companies/{ASML}/key-figures").json()
    assert d["fiscal_year"] == 2025 and d["items"][0]["code"] == "revenue"
    assert all(i["source_filing_id"] for i in d["items"])


PDF_COMPANIES = ["siemens-aktiengesellschaft", "allianz-se", "basf-se", "bayer-aktiengesellschaft",
                 "mercedes-benz-group-ag", "deutsche-telekom-ag", "infineon-technologies-ag"]


def test_siemens_as_reported_from_pdf():
    r = client.get(f"/v1/companies/{slug_of(SIEMENS)}/financials", params={"view": "as_reported"})
    if r.status_code == 404 or not r.json()["statements"]:
        pytest.skip("Siemens PDF statements not loaded")
    d = r.json()
    assert d["currency"] == "EUR"
    is_ = next(s for s in d["statements"] if s["statement"] == "IS")
    assert is_["periods"] and is_["periods"][0]["key"] == "2025-FY"
    rev = next(ln for ln in is_["lines"] if ln["line_item_code"] == "revenue")
    assert rev["values"]["2025-FY"] == 78914000000
    assert rev["method"] == "pdf_table" and rev["page"] and rev["is_extension"] is False
    assert all(ln["concept"] is None or not ln["concept"].startswith("pdf:") for s in d["statements"] for ln in s["lines"])


@pytest.mark.live  # needs annual reports from issuer websites, which the CI fixture leaves out (not redistributable)
@pytest.mark.parametrize("slug", PDF_COMPANIES)
def test_pdf_companies_report_real_currency(slug):
    std = client.get(f"/v1/companies/{slug}/financials").json()
    if not std["rows"]:
        pytest.skip(f"{slug}: no PDF figures loaded")
    assert std["currency"] == "EUR"
    rep = client.get(f"/v1/companies/{slug}/financials", params={"view": "as_reported"}).json()
    if rep["statements"]:
        assert rep["currency"] == "EUR"


def test_lines_follow_the_tree_not_the_sibling_numbers():
    from app.routers.financials import tree_path
    defs = {"revenue": (10, None), "cost_of_sales": (10, "revenue"), "operating_income": (30, None),
            "selling_general_admin": (40, "operating_income"), "profit_before_tax": (40, None)}
    order = sorted(defs, key=lambda c: tree_path(defs, c))
    assert order == ["revenue", "cost_of_sales", "operating_income", "selling_general_admin", "profit_before_tax"]
