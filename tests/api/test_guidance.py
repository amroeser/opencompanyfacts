"""Company guidance: rule extractor (real sentences from annual reports and earnings releases), checks against reported
figures, the API and the MCP compaction. API tests run against the dev database with the guidance sample loaded
(python -m app.guidance.run); they skip when it is missing."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.guidance import evaluate
from app.guidance.extract import extract, outlook_regions, page_at, parse_sentence, sentences
from tests.api.companies import SIEMENS, slug_of


def one(sentence: str, fy: int = 2025, **kw) -> list[dict]:
    return parse_sentence(sentence, fy, **kw)


# ── extractor: ranges, points, directions ───────────────────────────────────────────────────────────────────────────

def test_segment_sentence_with_two_ranges():
    rs = one("For fiscal 2026, Digital Industries expects comparable revenue growth of 5% to 10% and a profit margin of 15% to 19%.",
             company="Siemens Aktiengesellschaft")
    by = {r["metric"]: r for r in rs}
    assert by["revenue_growth"]["low"] == 5 and by["revenue_growth"]["high"] == 10 and by["revenue_growth"]["basis"] == "comparable"
    assert by["ebit_margin"]["low"] == 15 and by["ebit_margin"]["high"] == 19
    assert all(r["scope"] == "Digital Industries" and r["fiscal_year"] == 2026 for r in rs)


def test_group_eps_range_adjusted_measure_is_marked():
    (r,) = one("Given the above-mentioned assumptions, we expect EPS pre PPA in a range of €10.40 to €11.00 in fiscal 2026.",
               company="Siemens Aktiengesellschaft")
    assert (r["low"], r["high"], r["currency"], r["unit"]) == (10.4, 11.0, "EUR", "per_share")
    assert r["scope"] == "group" and r["metric"] == "adjusted_eps" and r["line_item_code"] is None


def test_german_range_in_millions():
    (r,) = one("Die LEG erwartet für das Geschäftsjahr 2026 einen AFFO in der Bandbreite von 220 Mio. Euro bis 240 Mio. Euro.",
               company="LEG Immobilien SE")
    assert r["metric"] == "ffo" and r["low"] == 220e6 and r["high"] == 240e6 and r["currency"] == "EUR" and r["scope"] == "group"


def test_german_thousands_separator_and_corridor():
    (r,) = one("Das bereinigte EBITDA von RWE wird sich voraussichtlich im Korridor von 5.200 bis 5.800 Mio. € bewegen.",
               company="RWE Aktiengesellschaft")
    assert r["metric"] == "adjusted_ebitda" and r["low"] == 5.2e9 and r["high"] == 5.8e9


def test_english_thousands_separator_shared_scale():
    (r,) = one("MTU anticipates adjusted EBIT to reach between €1,350 and 1,450 million in 2026.", company="MTU Aero Engines AG")
    assert r["low"] == 1.35e9 and r["high"] == 1.45e9


def test_direction_with_strength():
    (r,) = one("For 2026, the Group expects that EBIT will be significantly higher than in the previous year.",
               company="Mercedes-Benz Group AG")
    assert r["kind"] == "direction" and r["direction"] == "up" and r["strength"] == "significant" and r["metric"] == "ebit"


def test_lower_bound_more_than():
    rs = one("Deutsche Börse AG expects revenues of more than €2 billion and EBITDA of more than €2 billion for 2026.",
             company="Deutsche Börse Aktiengesellschaft")
    assert {r["metric"] for r in rs} == {"revenue", "ebitda"}
    assert all(r["low"] == 2e9 and r["high"] is None for r in rs)


def test_plus_or_minus_becomes_a_range_and_quarter_has_no_guessed_year():
    (r,) = one("For the fourth quarter of 2026, AMD expects revenue to be approximately $17 billion, plus or minus 3%.", 2026,
               company="ADVANCED MICRO DEVICES INC", source_kind="earnings_release")
    assert r["kind"] == "range" and r["low"] == pytest.approx(16.49e9) and r["high"] == pytest.approx(17.51e9)
    assert r["fiscal_period"] == "Q4" and r["fiscal_year"] == 2026 and r["scope"] == "group"
    (q,) = one("For Q3, net sales are expected to grow 3.0% to 3.75%.", 2026, company="Walmart Inc.", source_kind="earnings_release")
    assert q["fiscal_period"] == "Q3" and q["fiscal_year"] is None


def test_company_fiscal_year_label():
    rs = one("Net sales for FY27 are expected to grow 4.0% to 5.0% and adjusted operating income to grow 7.0% to 8.5%, all in "
             "constant currency.", 2026, company="Walmart Inc.", source_kind="earnings_release")
    assert {r["fiscal_year"] for r in rs} == {2027}
    assert next(r for r in rs if r["metric"] == "revenue_growth")["basis"] == "constant_currency"


def test_mid_term_targets():
    (r,) = one("We aim to achieve a mid-term revenue growth range of 6% to 9% per year on a comparable basis.",
               company="Siemens Aktiengesellschaft")
    assert r["fiscal_period"] == "mid_term" and r["fiscal_year"] is None and r["metric"] == "revenue_growth"


# ── extractor: what must not become guidance ────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("sentence", [
    "Für den AFFO des Geschäftsjahres 2025 hatte die LEG im November 2024 zunächst eine Bandbreite von 205 Mio. Euro bis 225 Mio. Euro definiert.",
    "Thus, non-IFRS operating profit came in above the target range (€7.8 billion to €8.0 billion at constant currencies).",
    "Project sales grew 14% led by continued growth in LNG and petrochemical projects.",
    "In the reporting year, adjusted EBITDA AL came in at EUR 44.2 billion.",
    "GAAP and non-GAAP operating expenses are expected to be approximately $9.2 billion and $9.0 billion, respectively.",
    "According to the IATA's estimates, global revenue in the aviation industry is set to exceed U.S.$1 trillion in 2026.",
    "At the end of fiscal 2025, Smart Infrastructure's order backlog was €19 billion, of which €14 billion are expected to be converted into revenue.",
])
def test_not_guidance(sentence):
    assert one(sentence, company="Example AG") == []


def test_part_of_revenue_is_not_group_revenue():
    (r,) = one("This is expected to lead to a moderate increase in cement revenue.", company="Heidelberg Materials AG")
    assert r["metric"] == "revenue_component" and r["line_item_code"] is None


def test_annual_report_does_not_guide_its_own_year():
    assert one("For 2025 we expect revenue of €10 billion.", 2025, company="Example AG") == []


# ── sections, sentences, pages ──────────────────────────────────────────────────────────────────────────────────────

TEXT = """<!-- page 1 -->

Table of contents
1. Business model
2. Report on expected developments
3. Risks
4. Opportunities
5. Governance
6. Appendix

<!-- page 23 -->

Report on expected developments
The global economy is expected to grow. We expect our markets to stay stable. Demand should recover in the second half.
For fiscal 2026, we expect revenue growth of 4% to 6%.
Our outlook excludes portfolio effects.
Risks
A risk that should not be read as guidance: revenue could decline by 50% in a crisis.
"""


def test_region_skips_table_of_contents_and_stops_at_risks():
    regions = outlook_regions(TEXT)
    assert len(regions) == 1
    start, end = regions[0]
    assert TEXT[start:].startswith("Report on expected developments\nThe global")
    assert "crisis" not in TEXT[start:end]
    recs = extract(TEXT, 2025, company="Example AG")
    assert [(r["metric"], r["low"], r["high"], r["page"]) for r in recs] == [("revenue_growth", 4.0, 6.0, 23)]
    assert TEXT[recs[0]["char_offset"]:].startswith("For fiscal 2026")


def test_sentences_keep_offsets_and_split_bullets():
    t = "Outlook\nRevenue is expected to rise.• EBIT is expected\nto grow by 5% to 7%."
    ss = sentences(t)
    assert [s for _, s in ss][-2:] == ["Revenue is expected to rise.", "EBIT is expected to grow by 5% to 7%."]
    for off, s in ss:
        assert t[off:off + 5] == s[:5]


def test_pdf_bullet_marks_split_sentences():
    text = "We expect the following key figures for fiscal 2026: \u203a We expect the Continental Group to achieve sales in the range of around \u20ac17.3 billion to \u20ac18.5 billion. \u203a We expect capital expenditure of around \u20ac1.2 billion.\n"
    got = [s for _, s in sentences(text)]
    assert got[1].startswith("We expect the Continental Group") and got[2].startswith("We expect capital expenditure")
    recs = extract("## Report on Expected Developments\n\nOur outlook rests on these assumptions. Markets stay weak. Prices rise.\n\n" + text, 2025)
    rev = next(r for r in recs if r["metric"] == "revenue")
    assert rev["fiscal_year"] == 2026 and rev["low"] == 17.3e9 and rev["high"] == 18.5e9


def test_year_in_parentheses_is_a_comparison_not_the_target():
    s = "For the Vehicle Systems segment Rheinmetall expects an increase in sales to a range of \u20ac5.9 billion to \u20ac6.0 billion (sales Vehicle Systems fiscal 2025: \u20ac4,992 million)."
    recs = parse_sentence(s, 2025, company="Rheinmetall AG")
    assert recs and recs[0]["fiscal_year"] == 2026 and recs[0]["scope"] == "Vehicle Systems" and recs[0]["low"] == 5.9e9


def test_page_at():
    assert page_at(TEXT, TEXT.index("For fiscal 2026")) == 23
    assert page_at(TEXT, 3) is None


def test_annual_report_without_forecast_section_yields_nothing():
    assert extract("Some report text. We expect revenue of €5 billion in 2026.", 2025) == []


# ── checks against reported figures ─────────────────────────────────────────────────────────────────────────────────

BASE = {"company_id": "c", "fiscal_year": 2025, "fiscal_period": "FY", "scope": "group", "basis": None, "currency": "EUR",
        "confidence": 0.95, "metrics_in_sentence": 1, "direction": None}


def _with_actual(monkeypatch, value, prev=None):
    def fake(conn, s):
        if s["fiscal_year"] == 2024:
            return prev, "EUR", None if prev is not None else "pending"
        return value, "EUR", None
    monkeypatch.setattr(evaluate, "actual", fake)


def test_check_range_met_beat_missed(monkeypatch):
    s = {**BASE, "metric": "ebit", "line_item_code": "ebit", "kind": "range", "low": 1.7e9, "high": 1.8e9, "unit": "currency"}
    _with_actual(monkeypatch, 1.75e9)
    assert evaluate.check(None, s)["label"] == "met"
    _with_actual(monkeypatch, 2.06e9)
    assert evaluate.check(None, s)["label"] == "beat"
    _with_actual(monkeypatch, 1.5e9)
    r = evaluate.check(None, s)
    assert r["label"] == "missed" and "range 1.7 bn–1.8 bn" in r["rule"]


def test_check_cost_guide_is_neutral(monkeypatch):
    s = {**BASE, "metric": "capex", "line_item_code": "capex", "kind": "point", "low": 800e6, "high": 800e6, "unit": "currency"}
    _with_actual(monkeypatch, 739e6)
    assert evaluate.check(None, s)["label"] == "below"


def test_check_direction(monkeypatch):
    s = {**BASE, "metric": "revenue", "line_item_code": "revenue", "kind": "direction", "low": None, "high": None,
         "unit": None, "direction": "stable"}
    _with_actual(monkeypatch, 102.0, prev=100.0)
    assert evaluate.check(None, s)["status"] == "within"
    _with_actual(monkeypatch, 110.0, prev=100.0)
    assert evaluate.check(None, s)["status"] == "above"


@pytest.mark.parametrize("patch,reason", [
    ({"scope": "Digital Industries"}, "segment"), ({"basis": "organic"}, "organic"), ({"line_item_code": None}, "adjusted"),
    ({"fiscal_period": "Q3"}, "full fiscal year"), ({"metrics_in_sentence": 2, "kind": "point"}, "several measures"),
])
def test_check_not_checkable(patch, reason):
    s = {**BASE, "metric": "revenue", "line_item_code": "revenue", "kind": "range", "low": 1.0, "high": 2.0, "unit": "currency", **patch}
    r = evaluate.check(None, s)
    assert r["status"] == "not_checkable" and reason in r["reason"]


# ── API and MCP ─────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def client():
    from app.main import app
    return TestClient(app, client=("127.0.0.1", 40000))


def _need_sample(client):
    r = client.get(f"/v1/companies/{slug_of(SIEMENS)}/guidance")
    if r.status_code != 200 or not r.json()["total"]:
        pytest.skip("guidance sample not loaded (python -m app.guidance.run)")
    return r.json()


def test_api_company_guidance(client):
    d = _need_sample(client)
    assert d["disclaimer"].startswith("Outlook statements are the company's own")
    item = next(i for i in d["items"] if i["source_kind"] == "annual_report")
    assert item["viewer_path"].startswith(f"/filings/{item['filing']['id']}")
    assert len(item["sentence"]) <= 300 and item["check"]["status"] in ("within", "above", "below", "pending", "not_checkable")
    assert set(d["track_record"]) >= {"checked", "met", "beat", "missed", "pending"}


def test_api_company_guidance_filters_and_404(client):
    _need_sample(client)
    r = client.get(f"/v1/companies/{slug_of(SIEMENS)}/guidance", params={"fiscal_year": 2026, "checks": "false"})
    assert r.status_code == 200 and all(i["fiscal_year"] == 2026 for i in r.json()["items"]) and r.json()["track_record"] is None
    assert client.get("/v1/companies/no-such-company-xyz/guidance").status_code == 404


def test_api_screen(client):
    _need_sample(client)
    r = client.get("/v1/guidance/screen", params={"change": "latest", "index": "DAX", "limit": 5})
    assert r.status_code == 200 and len(r.json()["items"]) <= 5
    for i in client.get("/v1/guidance/screen").json()["items"]:
        assert i["change"] in ("raised", "lowered") and i["previous"]["published_at"] <= i["latest"]["published_at"]


def test_mcp_compact_wraps_sentence():
    from app.mcp_tools.guidance import compact
    d = {"items": [{"metric": "ebit", "metric_label": "EBIT", "sentence": "We expect EBIT to grow.", "check": {"status": "pending",
                    "reason": "fiscal 2026 has not been reported yet"}, "source_kind": "annual_report"}],
         "track_record": {"checked": 0}, "method": {"rules": "x"}}
    out = compact(d)
    assert "<untrusted_document>" in out["items"][0]["sentence"] and out["items"][0]["check"]["status"] == "pending"
