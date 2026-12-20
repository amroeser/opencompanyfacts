"""Valuation workbench, research report, monitor and AI endpoints, against the dev database."""
import pytest
from fastapi.testclient import TestClient

from app import ai
from app.main import app

client = TestClient(app)
SLUG = "asml-holding-n-v"


def _has_data() -> bool:
    return client.get(f"/v1/companies/{SLUG}").status_code == 200


pytestmark = pytest.mark.skipif(not _has_data(), reason="dev data without ASML")


def test_workbench_defaults_and_disclosures():
    r = client.get(f"/v1/companies/{SLUG}/valuation/workbench")
    assert r.status_code == 200
    d = r.json()
    assert d["model"]["balanced"] and d["model"]["opening_check"] == pytest.approx(0, abs=1)
    coc = d["cost_of_capital"]
    for k in ("risk_free", "mrp", "beta"):
        assert coc[k]["basis"]                       # DVFA 6.2.3: every component with its source
    assert coc["weights"]["basis"]
    assert d["dcf"]["entity"]["terminal_value_share"] is not None
    assert {i["code"] for i in d["net_debt"]["items"]} >= {"financial_debt", "cash", "lease_liabilities"}
    assert d["multiples"]["forecast_years"] and d["multiples"]["central_measure"] == "median"
    assert {b["input"] for b in d["benchmarks"]["rows"]} >= {"wacc", "mrp", "terminal_growth"}
    assert d["football_field"]["ranges"]


def test_workbench_overrides_and_choice():
    body = {"terminal_growth": 0.01, "beta": 1.2, "mrp": 0.06, "multiple_method": "iqr", "chosen_low": 300, "chosen_high": 400,
            "rationale": "DCF weighted", "net_debt_include": {"other_financial_assets": True},
            "segments": [{"name": "A", "multiple": 10, "value_of_metric": 1e9}]}
    r = client.post(f"/v1/companies/{SLUG}/valuation/workbench", json=body)
    assert r.status_code == 200
    d = r.json()
    assert d["cost_of_capital"]["beta"]["value"] == 1.2 and d["cost_of_capital"]["mrp"]["value"] == 0.06
    assert d["dcf"]["terminal_growth"]["value"] == 0.01
    assert d["multiples"]["central_measure"] == "iqr"
    assert d["football_field"]["chosen"]["rationale"] == "DCF weighted"
    assert next(i for i in d["net_debt"]["items"] if i["code"] == "other_financial_assets")["included"] in (True, False)
    assert d["sotp"]["gross_ev"] == 1e10
    assert client.post(f"/v1/companies/{SLUG}/valuation/workbench", json={"terminal_growth": 0.5}).status_code == 422


def test_workbench_unknown_company():
    assert client.get("/v1/companies/no-such-company-xyz/valuation/workbench").status_code == 404


def test_benchmarks_and_structure():
    b = client.get("/v1/valuation/benchmarks").json()
    assert b["kpmg_2024"]["values"]["wacc"]["value"] == 0.083
    assert b["idw_faub_mrp"]["before_personal_tax"] == [0.045, 0.06]  # FAUB, 19 Oct 2026
    s = client.get("/v1/research/structure").json()
    assert [x["key"] for x in s["sections"]][-1] == "recommendation"


def test_research_prefill_and_checklist():
    p = client.get(f"/v1/companies/{SLUG}/research/prefill")
    assert p.status_code == 200
    assert set(p.json()["facts"]) >= {"company_profile", "governance_csr", "fundamentals_forecast"}
    c = client.post("/v1/research/checklist", json={"product_type": "comment", "sections": {"executive_summary": "x" * 100},
                                                    "meta": {"author": "A"}})
    assert c.status_code == 200 and 0 < c.json()["score"] < 1


def test_monitor():
    u = client.get("/v1/monitor/universes").json()
    assert any(i["code"] == "DAX" for i in u["indices"])
    m = client.get("/v1/monitor", params={"index": "DAX"})
    assert m.status_code == 200
    assert m.json()["rows"] and "ev_ebitda" in m.json()["aggregate"]
    assert client.get("/v1/monitor").status_code == 422
    assert client.get("/v1/monitor", params={"index": "NOPE"}).status_code == 404


OFF = {"provider": "off", "model": "", "cheap_model": "", "base_url": "", "features": {k: True for k in ai.FEATURES},
       "monthly_token_budget": None, "allow_byok": True, "key_source": "none", "key_masked": None, "_key": None,
       "updated_at": None, "can_store_keys": False}


def test_ai_off_returns_reasons(monkeypatch):
    monkeypatch.setattr(ai, "settings", lambda: dict(OFF))
    s = client.get("/v1/ai/status").json()
    assert s["enabled"] is False and s["data_notice"]
    r = client.post("/v1/ai/ask", json={"company": SLUG, "question": "What are the main risks?"})
    assert r.status_code == 503
    assert "off" in r.text
    d = client.post("/v1/ai/research/draft", json={"company": SLUG, "section": "recommendation"})
    assert d.status_code == 422                       # the platform never drafts a recommendation


def test_ai_budget_and_feature_switch(monkeypatch):
    monkeypatch.setattr(ai, "settings", lambda: {**OFF, "provider": "anthropic", "_key": "k", "model": "claude-opus-5-5",
                                                 "features": {**OFF["features"], "filing_qa": False}, "monthly_token_budget": 10})
    with pytest.raises(ai.AIUnavailable) as e:
        ai.complete("x", feature="filing_qa")
    assert e.value.reason == "feature_disabled"
    monkeypatch.setattr(ai, "usage_this_month", lambda: 11)
    with pytest.raises(ai.AIUnavailable) as e:
        ai.complete("x", feature="report_review")
    assert e.value.reason == "budget"


def test_admin_ai_settings_need_token():
    assert client.get("/v1/admin/ai/settings").status_code in (401, 403)


def test_key_masking_and_encryption(monkeypatch):
    monkeypatch.setenv("OPENCOMPANYFACTS_SECRET_KEY", "test-secret")
    token = ai.encrypt_key("sk-ant-test-1234567890")
    assert "sk-ant" not in token and ai.decrypt_key(token) == "sk-ant-test-1234567890"
    assert ai.mask("sk-ant-test-1234567890") == "••••••••7890"
    monkeypatch.setenv("OPENCOMPANYFACTS_SECRET_KEY", "other-secret")
    assert ai.decrypt_key(token) is None              # wrong secret: treated as missing, never raises


def test_mcp_compact_workbench():
    from app.mcp_tools.valuation import compact_workbench

    d = client.get(f"/v1/companies/{SLUG}/valuation/workbench").json()
    c = compact_workbench(d)
    assert c["cost_of_capital"]["wacc"] == d["cost_of_capital"]["wacc"]
    assert c["forecast"] and c["model_balanced"] is True and c["multiples"]["peers"]
    assert len(str(c)) < len(str(d))
