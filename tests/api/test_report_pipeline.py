"""Automated report pipeline with the deterministic fake provider, plus claim-checker unit tests."""
import time

import pytest
from fastapi.testclient import TestClient

from app.ai import claude_code, grounding
from app.main import app

client = TestClient(app)
SLUG = "asml-holding-n-v"
FAKE = {"X-AI-Key": "fake", "X-AI-Provider": "fake"}


# ---------- claim checker (pure) ----------

def test_check_flags_numbers_not_in_context():
    ctx = "[F1] revenue FY2025: 32,667,300,000 EUR\n[F2] net_income FY2025: 9,609,000,000 EUR"
    cmap = {"F1": {"kind": "figure"}, "F2": {"kind": "figure"}}
    ok = grounding.check("Revenue was 32,667,300,000 EUR [F1], net income 9.6 bn [F2] in 2025.", ctx, cmap)
    assert ok["unverified_numbers"] == [] and {c["id"] for c in ok["citations"]} == {"F1", "F2"}
    bad = grounding.check("Revenue rose to 41,000,000,000 EUR [F1] [F9].", ctx, cmap)
    assert bad["unverified_numbers"] == ["41,000,000,000"] and bad["unknown_citations"] == ["F9"]


def test_strip_unverified_keeps_paragraphs():
    text = "Revenue was 10 bn [F1]. It also sold 123,456,789 widgets [F1].\n\nMargins improved [F2]."
    out, removed = grounding.strip_unverified(text, ["123,456,789"], ["F7"])
    assert out == "Revenue was 10 bn [F1].\n\nMargins improved [F2]." and len(removed) == 1


def test_claude_code_limit_parsing():
    assert claude_code.parse_limit("Claude AI usage limit reached|1794150000")[0]
    hit, at = claude_code.parse_limit("You've hit your limit · resets 3pm (Europe/Berlin)")
    assert hit and at.startswith("3pm")
    assert claude_code.parse_limit("all good") == (False, None)


def test_claude_code_disabled_by_default(monkeypatch):
    monkeypatch.delenv("OPENCOMPANYFACTS_ALLOW_CLAUDE_CODE", raising=False)
    monkeypatch.setattr(claude_code, "_get", lambda k, d="": "")
    assert client.get("/v1/ai/claude-code").json()["allowed"] is False


# ---------- pipeline end to end with the fake provider ----------

@pytest.mark.skipif(client.get(f"/v1/companies/{SLUG}").status_code != 200, reason="dev data without ASML")
def test_missing_data_are_loaded_before_any_ai_cost(monkeypatch):
    from app.ai import report_pipeline as rp
    from app.routers import report_pdf as rpdf

    started = []
    monkeypatch.setattr(rp, "create", lambda *a, **k: started.append(1) or "00000000-0000-0000-0000-000000000001")
    monkeypatch.setattr(rp, "start", lambda jid: None)
    monkeypatch.setattr(rpdf, "_load_first", lambda conn, cid, request, report: "load-1")
    r = client.post("/v1/ai/research/jobs", json={"company": SLUG}, headers=FAKE).json()
    assert r == {"id": None, "status": "loading", "load_id": "load-1"} and not started
    r = client.post("/v1/ai/research/jobs", json={"company": SLUG, "skip_load": True}, headers=FAKE).json()
    assert r["id"] and started      # after the load: written with the data there are



@pytest.mark.skipif(client.get(f"/v1/companies/{SLUG}").status_code != 200, reason="dev data without ASML")
def test_pipeline_fake_provider_end_to_end():
    est = client.post("/v1/ai/research/estimate", json={"company": SLUG}, headers=FAKE)
    assert est.status_code == 200 and est.json()["input_tokens"] > 0 and est.json()["cost_note"]
    r = client.post("/v1/ai/research/jobs", json={"company": SLUG}, headers=FAKE)
    assert r.status_code == 202
    jid = r.json()["id"]
    for _ in range(240):
        j = client.get(f"/v1/ai/research/jobs/{jid}").json()
        if j["status"] in ("done", "failed"):
            break
        time.sleep(0.5)
    assert j["status"] == "done", j.get("error")
    rep = j["report"]
    assert set(rep["sections"]) >= {"company_profile", "valuation", "executive_summary"}
    # the fake model's invented number was corrected or removed in every section
    assert all("123,456,789" not in t for t in rep["sections"].values())
    assert all(rep["citations"][k] for k in ("company_profile",))
    rec = rep["recommendation"]
    assert rec["ai_draft"] and rec["confirmed"] is False and rec["label"].startswith("AI draft")
    assert rec["horizon_months"] == 12 and rec["reference_index"]
    assert rep["checklist"]["score"] > 0.6
    # saving an edited version with confirmation
    rep["sections"]["swot"] += " Edited by the student."
    v = client.post(f"/v1/ai/research/jobs/{jid}/versions", json={"report": rep, "confirm_recommendation": True})
    assert v.status_code == 200 and v.json()["version"] == 2 and v.json()["report"]["recommendation"]["confirmed"]
    assert client.get(f"/v1/ai/research/jobs/{jid}/versions/1").json()["source"] == "ai"


def test_job_not_found_and_cancel():
    assert client.get("/v1/ai/research/jobs/00000000-0000-0000-0000-000000000000").status_code == 404
    assert client.get("/v1/ai/research/jobs/not-a-uuid").status_code == 404


def test_check_respects_written_precision_and_scale_words():
    ctx = "[F1] revenue FY2024: 31,207,456,000 EUR\n[F2] ebit FY2024: 4,670,000,000 EUR"
    cmap = {"F1": {"kind": "figure"}, "F2": {"kind": "figure"}}
    # rounded the way analysts write: supported
    ok = grounding.check("Revenue was EUR 31,207 million [F1] or 31.2 billion; EBIT 4.7 billion [F2].", ctx, cmap)
    assert ok["unverified_numbers"] == []
    # a changed digit or a unit slip is caught, also below 13 when a scale word is given
    bad = grounding.check("Revenue was EUR 31.8 billion [F1]; EBIT 4.9 billion [F2]; EBIT 46.7 billion [F2].", ctx, cmap)
    assert bad["unverified_numbers"] == ["31.8", "4.9", "46.7"]
    # years and small counts without a scale word are ignored
    assert grounding.check("In 2024 the group had 3 segments [F1].", ctx, cmap)["unverified_numbers"] == []


def test_claude_code_token_whitespace_and_refusal(monkeypatch):
    """The terminal wraps the setup-token: line breaks are removed; a 401 says the token was refused, not 'not logged in'."""
    import json as _json
    import subprocess

    import pytest

    from app.ai import AIUnavailable

    seen = {}

    def fake_run(cmd, **kw):
        seen["token"] = kw["env"].get("CLAUDE_CODE_OAUTH_TOKEN")
        out = {"is_error": True, "api_error_status": 401, "result": "Failed to authenticate. API Error: 401 OAuth access token is invalid."}
        return subprocess.CompletedProcess(cmd, 1, stdout=_json.dumps(out), stderr="")

    monkeypatch.setattr(claude_code, "allowed", lambda: True)
    monkeypatch.setattr(claude_code.shutil, "which", lambda _: "/bin/claude")
    monkeypatch.setattr(claude_code.subprocess, "run", fake_run)
    with pytest.raises(AIUnavailable) as e:
        claude_code.run(" sk-ant-oat01-abc\n  def \n", "sonnet", None, [{"role": "user", "content": "hi"}])
    assert seen["token"] == "sk-ant-oat01-abcdef"
    assert "refused" in str(e.value) and "not logged in" not in str(e.value)

    def no_cred(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, stdout=_json.dumps({"is_error": True, "api_error": "no_credential", "result": "Not logged in · Please run /login"}), stderr="")

    monkeypatch.setattr(claude_code.subprocess, "run", no_cred)
    with pytest.raises(AIUnavailable) as e:
        claude_code.run(None, "sonnet", None, [{"role": "user", "content": "hi"}])
    assert "no token" in str(e.value)
