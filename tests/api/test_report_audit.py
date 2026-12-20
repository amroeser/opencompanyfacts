"""The reading test of the finished report (app.report_pdf.audit) and the flaws it found, fixed where the text is made."""
from __future__ import annotations

from app.report_content import case as C
from app.report_content.content import all_gaps
from app.report_pdf import audit as A
from app.report_pdf.lang import cite, cut, language
from tests.api.test_report_content import full_model

M = {"scenarios": {"items": {"base": {"per_share": 10.0}}}, "price": {"close": 11.0}}


def page(body: str) -> str:
    return f'<html><body><section class="page text" id="p3"><div class="body">{body}</div></section></body></html>'


def keys(html: str, lang: str = "de", m: dict = M) -> set[str]:
    return {f["key"] for f in A.check(html, m, lang)}


def test_a_clean_page_has_no_findings():
    assert keys(page("<h2>Margen</h2><p>Die EBIT-Marge liegt bei 12,5 % und damit über dem Schnitt der Jahre davor.</p>")) == set()


def test_program_leftovers_are_found():
    found = keys(page("<p>Grundlage: Geschäftsjahr None, endete am 31. Dezember 2025.</p><p>Die Kennzahl net_income fehlt (, ). Wert **fett**.</p>"))
    assert {"placeholder", "raw_code", "empty_paren", "markdown"} <= found
    assert "placeholder" not in keys(page("<p>Die Zahlungsmittel bleiben in allen Jahren über null.</p>"))       # German zero
    assert "raw_code" not in keys(page("<p>Quelle: https://example.com/user_upload/report_2025.pdf</p>"))


def test_language_number_format_and_direction():
    assert "lang_mix" in keys(page("<p>The company expects that the margin of the group will rise with the market.</p>"))
    assert "lang_mix" not in keys(page("<p>Das Unternehmen schreibt: „The company expects that the margin of the group will rise with the market.“</p>"))
    assert "number_format" in keys(page("<p>Die Marge liegt bei 12.5 % im letzten Jahr.</p>"))
    assert "number_format" not in keys(page("<p>Die Marge liegt bei 12,5 % im letzten Jahr, Stand 31.12.2025.</p>"))
    assert "direction" in keys(page("<p>Umsatz: Das erste Planjahr wächst mit −2,5 %, nach dem Schnitt.</p>"))
    assert "long_float" in keys(page("<p>Der Faktor ist 0,123456 und damit klein genug.</p>"))
    assert "long_float" not in keys(page("<p>Der Faktor ist 0,9217 im ersten Jahr der Planung.</p>"))


def test_repetition_and_headings():
    s = "Die eigene Steuerquote liegt mehr als fünf Punkte über dem gesetzlichen Satz der Gesellschaft."
    assert "dup_sentence" in keys(page(f"<p>{s}</p><p>Dazwischen.</p><p>{s}</p>"))
    assert "dup_sentence" not in keys(page(f'<div class="hy"><p>{s}</p></div><div class="hy"><p>{s}</p></div>'))     # a hypothesis followed through
    assert "dup_heading" in keys(page("<h2>Margen</h2><h3>Margen</h3><table><tr><td>1</td></tr></table>"))
    assert "empty_section" in keys(page("<h2>Risiken</h2><h2>Termine</h2><p>Am 1. Mai.</p>"))
    assert "double_word" in keys(page("<p>Der Umsatz ist ist gestiegen.</p>")) and "double_word" not in keys(page("<p>Kosten, die die Firma trägt.</p>"))


def test_value_far_from_price_and_score():
    assert "value_far" in keys(page("<p>Text.</p>"), m={"scenarios": {"items": {"base": {"per_share": 100.0}}}, "price": {"close": 5.0}})
    assert "value_negative" in keys(page("<p>Text.</p>"), m={"scenarios": {"items": {"base": {"per_share": -3.0}}}, "price": {"close": 5.0}})
    assert A.score([{"key": "placeholder"}, {"key": "long_sentence"}]) == A.WEIGHT["placeholder"] + A.WEIGHT["long_sentence"]
    s = A.summary([{"company": "a", "score": 5, "found": [{"key": "placeholder", "text": "None"}]}, {"company": "b", "score": 0, "found": []}])
    assert s["clean"] == 1 and s["keys"][0]["key"] == "placeholder" and s["keys"][0]["examples"][0]["company"] == "a"


def test_foreign_titles_are_quoted_and_cut_at_a_word():
    with language("de"):
        assert cite("ESMA finalises the review of guidelines on the delay") == "„ESMA finalises the review of guidelines on the delay“"
        assert cite("Gesetz zur Änderung der Mindeststeuer") == "Gesetz zur Änderung der Mindeststeuer"
    with language("en"):
        assert cite("Gesetz zur Änderung der Mindeststeuer") == "“Gesetz zur Änderung der Mindeststeuer”"
    assert cut("Commission seeks feedback on limited assurance standards", 30) == "Commission seeks feedback on …"


def test_one_reason_for_many_empty_chapters_is_said_once():
    q = {"chapters": [{"title": t, "blocks": [], "gaps": ["Zu diesem Unternehmen ist kein Berichtstext aus den letzten zwei Jahren gespeichert."]} for t in ("Strategie", "Markt", "Regulierung")]}
    with language("de"):
        g = [x for x in all_gaps(full_model(), q, {}, {"available": True}) if "Berichtstext" in x]
    assert g == ["Ohne Berichtstext der letzten zwei Jahre leer: Strategie, Markt, Regulierung."]


def test_an_open_hypothesis_stands_on_one_side_only():
    h = {"id": "H1", "status": "open", "measure": "ebit_margin", "statement": "Die Marge hält.", "numbers_for": "2024: 5,0 %, 2025: 5,2 %", "numbers_against": "2023: 3,0 %",
         "evidence_for": [], "evidence_against": [], "measure_text": "Marge", "last_text": "5,2 %"}
    with language("de"):
        pro, con = C.arguments({"qual": {}}, [h], {}, {"deviation": None})
    assert [x["hypothesis"] for x in pro] == ["H1"] and con == [] and pro[0]["text"].startswith("Noch offen, eher dafür")
    with language("de"):
        pro, con = C.arguments({"qual": {}}, [h | {"numbers_against": "2023: 3,0 %, 2022: 2,0 %"}], {}, {"deviation": None})
    assert pro == [] and con == []        # a tie: chapter 5 shows it as open
