"""The model's working notes never reach a report; the gap phrase is in the report's language."""
from app.ai import clean


def test_a_leading_revision_note_is_cut():
    t = ("**Hinweis zur Überarbeitung**\n\n- **Zitat:** Den Vorschlag des Reviewers habe ich nicht übernommen [F31].\n"
         "- **Harmonisierung der F-IDs:** liegt mir nicht vor.\n\n---\n\n**Unternehmensprofil**\n\nDie adesso SE ist börsennotiert [F31].")
    assert clean.strip_notes(t) == "**Unternehmensprofil**\n\nDie adesso SE ist börsennotiert [F31]."


def test_trailing_notes_after_a_rule_are_cut_in_every_spelling():
    body = "Empfehlung: [Wird vom Studierenden ergänzt.]"
    for tail in ("\n\n---\n*Hinweis:* Die Block-IDs [F31]–[F43] haben eine andere Bedeutung.",
                 "\n\n--- Änderungen:\n- Das Wort „leicht“ ist gestrichen.",
                 "\n\n---\n**Hinweis zu den Vorgaben:** Zwei Annahmen treffen nicht zu.",
                 "\n\n---\nNote: the reviewer asked for more."):
        assert clean.strip_notes(body + tail) == body


def test_a_rule_between_real_parts_only_loses_the_rule():
    assert clean.strip_notes("Teil eins.\n\n---\n\nTeil zwei.") == "Teil eins.\n\nTeil zwei."


def test_without_a_rule_nothing_is_cut_and_tables_stay():
    t = "Hinweis: Die Zahlen sind gerundet.\n\n| A | B |\n|---|---|\n| 1 | 2 |"
    assert clean.strip_notes(t) == t


def test_the_gap_phrase_follows_the_language():
    t = "Der Sitz ist nicht belegt (not in the sources). Vergütung: Not in the sources."
    assert clean.clean_section(t, "de") == "Der Sitz ist nicht belegt (nicht in den Quellen). Vergütung: nicht in den Quellen."
    assert clean.clean_section("Pay: not in the sources.", "en") == "Pay: not in the sources."


def test_language_of_a_rationale():
    assert clean.language_of("The valuation methods give widely different per-share values compared with the share price.") == "en"
    assert clean.language_of("Die Bewertungsverfahren ergeben sehr unterschiedliche Werte je Aktie im Vergleich zum Kurs.") == "de"


def test_sentences_with_workbench_figures_are_dropped():
    from app.ai.clean import drop_cited, workbench_ids
    cites = [{"id": "F31", "label": "WACC"}, {"id": "F32", "label": "DCF entity"}, {"id": "F36", "label": "Peer EV/Sales"},
             {"id": "F12", "label": "Operating cash flow"}, {"id": "F7", "label": "Peer"}]
    ids = workbench_ids(cites)
    assert ids == {"F31", "F32", "F36"}
    text = ("Der Umsatz stieg [F12]. Der WACC beträgt 6,38 % [F31]. Peers sind genannt [F7].\n\n"
            "| Verfahren | Wert |\n|---|---|\n| DCF | 200,83 [F32] |\n| Kurs | 79,80 |\n\n- EV/Sales 1,3x [F36]\n- Rest")
    out = drop_cited(text, ids)
    assert "WACC" not in out and "200,83" not in out and "EV/Sales" not in out
    assert "Der Umsatz stieg [F12]. Peers sind genannt [F7]." in out and "| Kurs | 79,80 |" in out and "- Rest" in out


def test_a_mark_covers_the_sentences_before_it_and_back_references_go_too():
    from app.ai.clean import drop_cited
    text = ("Der Umsatz stieg [F1]. Das Modell unterstellt 2028 einen Umsatz von 2 Mrd. EUR. Es ist keine Guidance [F45].\n\n"
            "Die Verfahren liefern eine Spanne. Der DCF ergibt 200 EUR [F32]. Diesen Werten steht ein Kurs von 79,80 EUR gegenüber [F43]. "
            "Die Liquidität ist gut [F24].")
    out = drop_cited(text, {"F45", "F32"})
    assert out == "Der Umsatz stieg [F1].\n\nDie Liquidität ist gut [F24]."
