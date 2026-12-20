"""Texts the server writes follow the request language (red flags, outlook checks, labels, AI messages); English stays the default."""
import pytest

from app import i18n


@pytest.fixture
def de():
    token = i18n.API_LANG.set("de")
    yield
    i18n.API_LANG.reset(token)


def test_red_flag_written_again_in_german(de):
    from app.red_flags import localized

    row = {"flag": "beneish_m", "fiscal_year": 2024, "title": "Beneish M-score above -1.78", "explanation": "x", "rule": "y",
           "evidence": {"value": -1.234, "fiscal_year": 2024}}
    out = localized(row)
    assert out["title"] == "Beneish-M-Score über -1,78"
    assert "Geschäftsjahr 2024" in out["explanation"] and "-1,23" in out["explanation"]
    late = localized({"flag": "late_annual_report", "fiscal_year": 2023, "title": "t", "explanation": "the deadline is 90 days (SEC 10-K). x",
                      "rule": "r", "evidence": {"period_end": "2023-12-31", "lag_days": 120, "deadline_days": 90}})
    assert "31.12.2023" in late["explanation"] and "(SEC 10-K)" in late["explanation"]
    # evidence that lacks what the text needs: the stored English stays
    assert localized({"flag": "restated_values", "title": "3 reported values", "evidence": {}})["title"] == "3 reported values"


def test_red_flag_english_unchanged():
    from app.red_flags import localized

    row = {"flag": "going_concern", "title": "Going-concern doubt in the annual report", "explanation": "e", "rule": "r", "evidence": {}}
    assert localized(row) == row


def test_guidance_check_reason_and_labels(de):
    from app.guidance.evaluate import check
    from app.routers.guidance import _metric_label

    assert check(None, {"fiscal_period": "H1", "fiscal_year": 2025})["reason"] == "kein volles Geschäftsjahr"
    assert _metric_label("net_income") == "Jahresüberschuss"
    assert _metric_label("some_new_metric") == "Some new metric"


def test_labels_and_messages(de):
    from app import ai
    from app.ai import claude_code, cost
    from app.esg.mapping import LABELS_DE
    from app.people import BODY_LABELS
    from app.sections import STD_LABELS

    assert i18n.pick(STD_LABELS["auditor_report"]) == "Bestätigungsvermerk"
    assert i18n.pick(BODY_LABELS["supervisory_board"]) == "Aufsichtsrat"
    assert ai.feature_labels()["filing_qa"].startswith("Fragen")
    assert cost.profile_label("sparsam").startswith("Sparsam")
    assert claude_code.models()[1]["label"] == "Sonnet (neueste)"
    assert set(LABELS_DE) >= {"ghg_scope1", "headcount"}


def test_english_default():
    from app import ai
    from app.routers.guidance import _metric_label
    from app.sections import STD_LABELS

    assert i18n.pick(STD_LABELS["auditor_report"]) == "Auditor's report"
    assert ai.feature_labels()["filing_qa"] == "Questions over the company's filings"
    assert _metric_label("net_income") == "Net income"


def test_kpi_catalog_has_german_labels():
    from app.kpis.match import catalog

    _, kpis = catalog()
    assert all(k.get("label_de") for k in kpis)
