"""Citation gate of the AI answers (app.ai.claims): numbers and quotations must be in the block a sentence cites."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.ai import claims, grounding

FIG = [
    {"kind": "figure", "line_item": "revenue", "fiscal_year": 2025, "value": 32_667_300_000.0, "currency": "EUR", "filing_id": "f1"},
    {"kind": "figure", "line_item": "net_income", "fiscal_year": 2025, "value": 9_609_000_000.0, "currency": "EUR", "filing_id": "f1"},
    {"kind": "figure", "line_item": "eps_diluted", "fiscal_year": 2025, "value": 24.73, "currency": "EUR", "filing_id": "f1"},
    {"kind": "fact", "label": "Equity ratio FY2025", "text": "0.412"},
    {"kind": "passage", "filing_id": "f1", "filing_title": "Annual report 2025", "page": 12,
     "text": "Für 2026 erwarten wir ein moderates Umsatz-\nwachstum bei stabiler Bruttomarge. Der Auftragsbestand lag bei 36,0 Mrd. €, "
             "nach 39,0 Mrd. € im Vorjahr. We remain committed to a progressive dividend policy."},
]
BLOCKS = grounding.block_texts(FIG)


def gate(text, **kw):
    return claims.gate(text, BLOCKS, **kw)


def test_ids_match_render():
    ctx, cmap = grounding.render(FIG)
    assert set(BLOCKS) == set(cmap) == {"F1", "F2", "F3", "F4", "P1"}
    assert "24.73 EUR" in ctx            # small values keep their decimals in the prompt


@pytest.mark.parametrize("token,reads", [
    ("1.234,5", [(1234.5, 1)]), ("1,234.5", [(1234.5, 1)]), ("12,5", [(12.5, 1)]), ("0,123", [(0.123, 3)]),
    ("1.234", [(1234.0, 0), (1.234, 3)]), ("1,234", [(1234.0, 0), (1.234, 3)]), ("1.234.567", [(1234567.0, 0)]),
    ("1 234", [(1234.0, 0)]), ("31'207", [(31207.0, 0)]), ("−12,5", [(12.5, 1)]),
])
def test_number_readings_german_and_english(token, reads):
    assert claims.candidates(token) == reads


def test_supported_sentences_pass_in_both_notations():
    g = gate("Der Umsatz lag bei 32,7 Mrd. EUR [F1]. Revenue was EUR 32.67 billion [F1]. Net income: 9,609 million [F2].\n\n"
             "Diluted EPS were 24.73 EUR [F3].")
    assert g["removed_sentences"] == [] and g["marked_sentences"] == []
    assert [c["status"] for c in g["claims"]] == ["ok"] * 4
    assert g["text"].count("[F1]") == 2


def test_changed_digit_is_removed():
    g = gate("Revenue was 32.7 bn [F1]. Revenue rose to 41.3 bn [F1]. The order book is solid.")
    assert g["removed_sentences"] == ["Revenue rose to 41.3 bn [F1]."]
    assert g["text"] == "Revenue was 32.7 bn [F1]. The order book is solid."


def test_number_from_another_block_is_marked_not_removed():
    g = gate("Net income was 9.6 bn [F1].")
    c = g["claims"][0]
    assert c["status"] == "miscited" and c["items"][0]["supported_by"] == ["F2"]
    assert g["marked_sentences"] == ["Net income was 9.6 bn [F1]."] and claims.marker() in g["text"]


def test_uncited_number_is_marked():
    g = gate("Revenue was 32.7 billion euros.")
    assert g["claims"][0]["status"] == "uncited" and g["marked_sentences"]


def test_percentages_share_change_and_fraction():
    g = gate("The net margin was 29.4 % [F1] [F2]. The order backlog fell by 7.7 % [P1]. The equity ratio was 41,2 % [F4].")
    assert [c["status"] for c in g["claims"]] == ["derived", "derived", "ok"]
    assert not g["removed_sentences"]
    bad = gate("The net margin was 35.0 % [F1] [F2].")
    assert bad["claims"][0]["status"] == "unsupported" and bad["text"] == ""


def test_german_scale_words_and_abbreviations_do_not_split_sentences():
    g = gate("Der Auftragsbestand lag bei 36,0 Mrd. € [P1]. Im Vorjahr waren es 39 Mrd. € [P1].")
    assert len(g["claims"]) == 2 and all(c["status"] == "ok" for c in g["claims"])


def test_quotations_must_be_in_the_cited_passage():
    ok = gate("Das Management schreibt: „Für 2026 erwarten wir ein moderates Umsatzwachstum“ [P1].")
    assert ok["claims"][0]["status"] == "ok"            # hyphenation at the line end is joined
    ell = gate('The company says "we remain committed … dividend policy" [P1].')
    assert ell["claims"][0]["status"] == "ok"
    fake = gate('The CEO said "we will double the dividend next year" [P1].')
    assert fake["claims"][0]["status"] == "unsupported" and fake["removed_sentences"]
    short = gate('It calls this "moderate" [P1].')
    assert short["claims"] == []                         # one or two quoted words are not a quotation


def test_years_and_small_counts_are_not_claims():
    g = gate("In 2025 the group had 3 segments and 2 plants. FY2025 ended in December.")
    assert g["claims"] == [] and g["text"].startswith("In 2025")


def test_unknown_citation_counts_as_none():
    g = gate("Revenue was 32.7 bn [F9].")
    c = g["claims"][0]
    assert c["unknown_citations"] == ["F9"] and c["status"] == "uncited"


def test_lists_and_paragraphs_survive():
    text = "## Results\n- Revenue 32.7 bn [F1].\n- Invented 77.7 bn [F1].\n\nOutlook: moderate growth [P1]."
    g = gate(text)
    assert g["text"] == "## Results\n- Revenue 32.7 bn [F1].\n\nOutlook: moderate growth [P1]."


def test_mark_mode_keeps_unsupported_sentences():
    g = gate("Revenue rose to 41.3 bn [F1].", unsupported="mark")
    assert g["removed_sentences"] == [] and g["marked_sentences"] and "41.3" in g["text"]


def test_gated_check_reports_the_gate():
    ctx, cmap = grounding.render(FIG)
    text, chk = grounding.gated("Revenue was 32.7 bn [F1]. Profit was 1.23 bn [F2].", FIG, ctx, cmap)
    assert text == "Revenue was 32.7 bn [F1]."
    assert chk["removed_sentences"] == ["Profit was 1.23 bn [F2]."] and chk["unverified_numbers"] == []
    assert chk["gate"]["summary"]["removed"] == 1 and chk["gate"]["summary"]["ok"] == 1


def test_ask_endpoint_answers_through_the_gate(monkeypatch):
    """/v1/ai/ask returns the gated answer; the AI call itself is replaced (no provider, no cost)."""
    from app import ai
    from app.main import app
    from app.routers import ai as ai_router

    monkeypatch.setattr(ai_router.grounding, "figures", lambda conn, cid, years=3, codes=None: (FIG[:2], "EUR"))
    monkeypatch.setattr(ai_router.grounding, "passages", lambda conn, cid, q, k=8: FIG[4:])
    monkeypatch.setattr(ai_router, "_company_id", lambda conn, key: "00000000-0000-0000-0000-000000000000")
    answer = "Revenue was 32.7 bn [F1]. It earned 12.3 bn [F2]. Orders fell to 36,0 Mrd. € [P1]."
    monkeypatch.setattr(ai, "complete", lambda *a, **k: SimpleNamespace(text=answer))
    monkeypatch.setattr(ai, "to_json", lambda r: {"provider": "test"})
    r = TestClient(app).post("/v1/ai/ask", json={"company": "x", "question": "How did the year go?"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["answer"] == "Revenue was 32.7 bn [F1]. Orders fell to 36,0 Mrd. € [P1]."
    assert d["check"]["removed_sentences"] == ["It earned 12.3 bn [F2]."]
