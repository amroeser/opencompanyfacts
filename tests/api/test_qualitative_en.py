"""The qualitative chapter and its AI text in English. The stored document stays German; the English report translates it when it is rendered.
Pure tests, no database writes, no AI provider is reached."""
from __future__ import annotations

import json
import re
import threading
from types import SimpleNamespace as NS

import pytest

from app import ai as ai_layer
from app.ai import cost
from app.qualitative import agents as AG
from app.qualitative import ai as A
from app.qualitative import build as B
from app.qualitative import events as E
from app.qualitative import overlay as O
from app.qualitative import rules as G
from app.qualitative import store
from app.qualitative.topics import ASPECTS, CHAPTERS, CHAPTERS_EN, LABELS_EN
from app.report_pdf.lang import language
from tests.api.test_qualitative import big_doc, fake_complete, sample_doc

GERMAN = re.compile(r"[äöüßÄÖÜ]|\b(?:und|oder|der|die|das|den|dem|des|ein|eine|einer|nicht|kein|keine|ist|sind|wird|für|mit|von|zu|im|auf|aus|nach|wenn|"
                    r"Kapitel|Bericht|Berichte|Zitat|Unternehmen|Fortsetzung|Belege|Wert|Regel|Regeln|Ereignis|Zuordnung|Richtung|Sicherheit|These|Dafür|Dagegen|"
                    r"Gespeichert|Meldung|Meldungen|Nachrichten|Annahme|vorher|nachher|höher|niedriger|Basis|offen|sicher|laut|Ziele|Chancen|Risiken)\b")


@pytest.fixture
def nocache(monkeypatch):
    monkeypatch.setattr(cost, "cache_get", lambda k: None)
    monkeypatch.setattr(cost, "cache_put", lambda *a: None)


def qual_doc() -> dict:
    """A stored document as build() writes it: German titles, labels, gaps, checks, questions, events, rules, effects, AI text."""
    d = sample_doc()
    d["evidence"] += [
        {"id": "E4", "kind": "fact", "text": "Der Abschlussprüfer wurde gewechselt. (Jahr 2025)", "source": {"type": "table", "title": "Warnzeichen, Open Company Facts (feste Regeln)"}, "lang": "de", "flag": "auditor_change"},
        {"id": "E5", "kind": "event", "text": "Wechsel des Abschlussprüfers (Pflichtmeldung 8-K, Punkt 4.01)", "source": {"type": "filing", "title": "Pflichtveröffentlichung", "url": "https://sec.example/x", "date": "2026-10-01", "filing_id": None},
         "lang": None, "event_type": "Abschlussprüfer", "match": "sicher", "issuer": True},
        {"id": "E6", "kind": "quote", "text": "The CRR rules bind our equity.", "source": {"type": "filing", "filing_id": "f1", "title": "Annual report", "date": "2026-03-01", "page": 9}, "lang": "en", "aspect": "rule", "issuer": True},
        {"id": "E7", "kind": "rule", "text": "Final CRR text (Beschlossen oder endgültig)", "source": {"type": "regulation", "title": "EBA", "url": "https://eba.example", "date": "2026-09-01"}, "lang": None},
        {"id": "E8", "kind": "quote", "text": "Wir sind ein führender Anbieter von Pumpen.", "source": {"type": "filing", "filing_id": "f1", "title": "Annual report", "date": "2026-03-01", "page": 2}, "lang": "de", "aspect": "what", "issuer": True}]
    for c in d["chapters"]:
        if c["key"] == "business":
            c["blocks"] = [{"key": "what", "label": "Was das Unternehmen tut", "items": ["E1", "E8"]}, {"key": "products", "label": "Produkte und Leistungen", "items": ["E2"]}]
            c["gaps"] = ["Nicht gefunden: Aufbau und Segmente; Kunden und Absatzwege."]
        elif c["key"] == "swot":
            c["blocks"] = [{"key": "flags", "label": "Warnzeichen aus festen Regeln", "items": ["E4"]}]
            c["gaps"] = ["Nicht gefunden: Stärken, vom Unternehmen so genannt."]
        elif c["key"] == "market":
            c["blocks"] = [{"key": "demand", "label": "Marktentwicklung", "items": ["E3"]}]
            c["gaps"] = ["In den gespeicherten Quellen fand sich Aussagen zu Markt und Wettbewerb nicht.", "Zu diesem Unternehmen ist kein Berichtstext aus den letzten zwei Jahren gespeichert."]
        elif c["key"] == "questions":
            c["blocks"] = [{"key": "open", "label": "Was vor einem Urteil zu klären ist", "items": [], "texts": [
                "Wie stark hängt der Umsatz an wenigen Kunden?", "Wem gehört das Unternehmen?", "Was kostet oder bringt die Regel „Eigenkapitalregeln für Banken (CRR/CRD, Basel)“ konkret? Der Bericht nennt dazu hier keinen Betrag."]}]
    d["checks"] = [{"key": "age", "ok": True, "text": "Der Jahresbericht 2025 ist 9 Monate alt."},
                   {"key": "language", "ok": True, "text": "3 wörtliche Zitate, davon 2 auf Englisch. Zitate stehen in der Sprache der Quelle."},
                   {"key": "source", "ok": False, "text": "Die Zitate stammen vom Unternehmen selbst. Eine unabhängige Quelle bestätigt sie hier nicht."},
                   {"key": "news", "ok": True, "text": "Letzte einordenbare Meldung: 01.10.2026."},
                   {"key": "guidance", "ok": False, "text": "Frühere Ziele ließen sich nicht mit Zahlen vergleichen."}]
    d["documents"] = [{"id": "f1", "code": "AR", "title": "Annual report", "fiscal_year": 2025, "released": "2026-03-01", "url": None}]
    d["events"] = [{"id": "N1", "date": "2026-10-01", "type": "auditor", "type_name": "Abschlussprüfer", "title": "Wechsel des Abschlussprüfers (Pflichtmeldung 8-K, Punkt 4.01)", "url": "https://sec.example/x",
                    "source": "Pflichtveröffentlichung", "origin": "filing", "match": "sicher", "match_why": "Meldung unter der Registernummer des Unternehmens", "evidence": "E5", "also": [{"title": "x"}, {"title": "y"}]}]
    d["rules_matched"] = [{"key": "crr", "name": "Eigenkapitalregeln für Banken (CRR/CRD, Basel)", "touches": ["Kosten", "Erlaubnis zum Geschäft"], "drivers": ["cost", "licence"],
                           "why": "legt fest, wie viel Eigenkapital das Geschäft bindet", "own_id": "E6",
                           "items": [{"title": "Final CRR text", "stage": "Beschlossen oder endgültig", "effective": "1 January 2027", "date": "2026-09-01", "evidence": "E7"}]}]
    d["effects"] = [{"ref": "N1", "what": "Wechsel des Abschlussprüfers (Pflichtmeldung 8-K, Punkt 4.01)", "date": "2026-10-01", "driver": "risk", "driver_name": "Risiko (Kapitalkosten)", "direction": "höher", "horizon": "offen",
                     "confidence": "niedrig", "size": "nicht quantifiziert"},
                    {"ref": "R1", "what": "Eigenkapitalregeln für Banken (CRR/CRD, Basel)", "date": "2026-09-01", "driver": "margin", "driver_name": "Marge", "direction": "offen", "horizon": "ab 1 January 2027",
                     "confidence": "niedrig", "size": "in der Quelle genannt: EUR 5 million (nicht in Wert umgerechnet)"}]
    d.update(news_seen=4, news_unclassified=1, newest_news="2026-11-20", regulation_stock={"n": 120, "from": "2025-01-01", "to": "2026-11-30"}, as_of="2026-12-03")
    return d


def render(d: dict, what_if=None, overlay=None) -> tuple[str, list]:
    from app.qualitative import pages
    from app.report_pdf.html import Doc
    m = {"company": {"name": "Test AG", "slug": "t", "id": "x"}, "currency": "EUR", "qual": d, "what_if": what_if, "overlay": overlay, "filings": {}}
    doc = Doc(m, [])
    pages.render(doc)
    return "".join(p["body"] for p in doc.pages), doc.toc


WHAT_IF = [{"driver": "growth", "driver_name": "Wachstum", "shock": "Umsatzwachstum im 1. Planjahr um 1 Prozentpunkt", "before": 10.0, "minus": 9.5, "plus": 10.5}]
OVERLAY = [{"driver": "risk", "driver_name": "Risiko (Kapitalkosten)", "direction": "höher", "before": 10.0, "after": 9.5, "refs": ["N1"]}]
AI = {"summary": {"sentences": [{"text": "The company sells pumps in 40 countries.", "ids": ["E1"], "claim": True}]}, "gaps": ["The AI text on “Strategy” is missing (the budget was not enough)."],
      "chapters": {"business": {"sentences": [{"text": "The company sells pumps in 40 countries.", "ids": ["E1"], "claim": True, "against": ["E2"]}],
                                "theses": [{"text": "The business is broad.", "for": ["E1"], "against": ["E2"], "confidence": "mittel"}]}}}


def visible(html: str) -> str:
    """The text a reader sees, without the evidence: quotes in their own language, marked spans, quoted titles of sources and companies."""
    html = re.sub(r'<span lang="\w+">.*?</span>', " ", html, flags=re.S)
    html = re.sub(r"<sup>.*?</sup>", " ", html, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"„[^“]*“", " ", text)
    for keep in ("Test AG", "Final CRR text", "Annual report", "(Pflichtmeldung", "Pflichtmeldung"):
        text = text.replace(keep, " ")
    return " ".join(text.split())


def test_the_english_pages_have_english_headings_labels_gaps_and_notes():
    d = {**qual_doc(), "ai": AI}
    with language("en"):
        html, toc = render(d, WHAT_IF, OVERLAY)
    text = visible(html)
    found = sorted(set(GERMAN.findall(text)))
    assert not found, (found, [text[max(0, m.start() - 60):m.end() + 60] for m in GERMAN.finditer(text)][:8])
    for x in ("What is new", "Rules that matter", "What it may mean for the value", "Business model and products", "What the company does", "Warning signs from fixed rules",
              "Not found: Structure and segments; Customers and sales channels.", "Not found in the stored sources: statements on market and competition.", "No report text from the last two years is stored for this company.", "How much does revenue depend on a few customers?",
              "What exactly does the rule “Capital rules for banks (CRR/CRD, Basel)” cost or bring?", "The annual report 2025 is 9 months old.", "Latest classifiable news: 1 October 2026.",
              "Change of auditor (mandatory filing 8-K, item 4.01)", "match certain", "Adopted or final", "May affect: costs, licence to operate.", "Not part of the valuation.",
              "Risk (cost of capital)", "not quantified", "stated in the source: “EUR 5 million” (not converted into value)", "from 1 January 2027",
              "Revenue growth in plan year 1 by 1 percentage point", "Switched on by the user", "The essentials in brief", "AI text.", "Thesis:", "confidence: medium",
              "according to the company", "Chapter 2", "Chapter 4", "Reports read", "1 March 2026", "Plus 2 more sources.", "quote, English"):
        assert x in text, x
    assert {t for _, t, _ in toc} >= {"What is new", "Rules that matter"}
    # the evidence itself stays in its language, marked as such
    assert '<span lang="de">„Wir sind ein führender Anbieter von Pumpen.“</span>' in html and "quote, German" in text


def test_german_stays_as_it_was():
    d = {**qual_doc(), "ai": {**AI, "gaps": []}}
    plain, _ = render(d, WHAT_IF, OVERLAY)
    with language("de"):
        again, _ = render(d, WHAT_IF, OVERLAY)
    assert plain == again
    for x in ("Was ist neu", "Regeln, die zählen", "Kein Teil der Bewertung", "Geschäftsmodell und Produkte", "Nicht gefunden: Aufbau und Segmente; Kunden und Absatzwege.",
              "Zuordnung sicher: Meldung unter der Registernummer des Unternehmens", "Kann berühren: Kosten, Erlaubnis zum Geschäft.", "Sicherheit: mittel", "Zitat, Englisch",
              "Der Jahresbericht 2025 ist 9 Monate alt.", "01.10.2026 · Abschlussprüfer", "Risiko (Kapitalkosten)", "Kapitel 2"):
        assert x in plain, x
    assert "What is new" not in plain and "Chapter" not in plain


def test_every_key_has_its_english_text():
    assert set(CHAPTERS_EN) == {k for k, _ in CHAPTERS}
    assert set(LABELS_EN) == {a.key for a in ASPECTS}
    assert set(E.NAMES_EN) >= set(E.NAMES) and set(E.ITEMS_EN) == set(E.ITEMS)
    assert set(G.NAME_EN) == set(G.WHY_EN) == {i.key for i in G.INSTRUMENTS} and set(G.TOUCH_EN) == set(G.TOUCH)
    assert {n for n, _ in G.STAGES} <= set(G.STAGE_EN)
    assert set(O.DRIVERS_EN) == set(O.DRIVERS) and set(O.SHOCKS_EN) == set(O.SHOCKS) and {h for v in O.MAP.values() for _, h in v} <= set(O.HORIZON_EN)
    assert set(B.EXTRA_EN) >= set(B.EXTRA) and set(B.GAPS_EN) == set(B.GAPS)
    # an unknown text stays as stored
    assert B.text_en("x", "Ein ganz anderer Satz.") == "Ein ganz anderer Satz." and E.title_en({"origin": "news", "title": "Headline"}) == "Headline"


# ---------- the AI text in the language of the report ----------

def test_the_system_prompts_name_the_language_and_german_is_unchanged():
    de, en = AG.systems("de"), AG.systems("en")
    assert de == {"write": A.SYSTEM, "critic": AG.CRITIC_SYSTEM, "summary": AG.SUMMARY_SYSTEM, "hypotheses": AG.HYP_SYSTEM} and AG.systems(None) == de
    assert all("German" in x for x in de.values()) and not any("German" in x for x in en.values())
    assert "Plain English" in en["write"] and "Plain English" in en["summary"] and "English" in en["critic"] and "English" in en["hypotheses"]
    d = big_doc()
    (_, pde, _), (_, pen, _) = AG.plan(d, "sparsam")[0], AG.plan(d, "sparsam", "en")[0]
    assert "Kapitel: Geschäftsmodell und Produkte" in pde and "Chapter: Business model and products" in pen and "Kapitel" not in pen and "Unternehmen" not in pen
    assert A.prefix(d, "en").startswith("Company: Test AG.\nWhat it is about:") and A.prefix(d).startswith("Unternehmen: Test AG.")
    assert "(company)" in AG.hypothesis_prompt(d, "sparsam", [], "en")[0] and "(Unternehmen)" in AG.hypothesis_prompt(d, "sparsam", [])[0]


def test_the_rule_check_of_sentences_works_for_english():
    ev = sample_doc()["evidence"]
    got = A.verify({"sentences": [{"text": "The company sells pumps in 40 countries.", "ids": ["E1"]}, {"text": "Revenue fell by 13 percent in China.", "ids": ["E2"]},
                                  {"text": "Revenue fell by 12 percent in China.", "ids": ["E2"]}, {"text": "The FDA is examining the company.", "ids": ["E3"]},
                                  {"text": "The company uses AI for its pumps.", "ids": ["E1"]}], "theses": []}, ev, "en")
    assert [s["text"] for s in got["sentences"]] == ["The company sells pumps in 40 countries.", "Revenue fell by 12 percent in China.", "The company uses AI for its pumps."]
    assert [r["why"] for r in got["removed"]] == ["number", "name"]
    assert A.supported("Revenue fell by 13 per cent.", ev[1:2], "en") == "number"
    assert A.supported("Der Umsatz fiel um 13 Prozent.", ev[1:2]) == "number"


def test_the_confirm_token_and_the_estimate_carry_the_language():
    d = big_doc()
    a, b = AG.confirm_token(d, "sparsam", "anthropic", None, 0.1), AG.confirm_token(d, "sparsam", "anthropic", None, 0.1, "en")
    assert a != b and a == AG.confirm_token(d, "sparsam", "anthropic", None, 0.1, "de")
    assert AG.estimate(d, "sparsam", language="en")["language"] == "en" and AG.estimate(d, "sparsam")["language"] == "de"


def test_an_english_run_asks_in_english_and_names_its_gaps_in_english(monkeypatch, nocache):
    seen = []
    fake = fake_complete()

    def spy(pr, **kw):
        seen.append(kw["system"])
        return fake(pr, **kw)
    monkeypatch.setattr(ai_layer, "complete", spy)
    out = AG.generate(big_doc(), "sparsam", provider="fake", model="fake-model", budget_usd=0.1, language="en")
    assert out["status"] == "done" and out["chapters"] and out["language"] == "en" and out["label"].startswith("AI text")
    assert seen and not any("German" in s for s in seen) and set(seen) <= set(AG.systems("en").values())
    run = AG.Run(big_doc(), "sparsam", "fake", None, AG.Budget(1.0), language="en")
    assert AG._result(run, {}, {"strategy": "budget"}, None, None, "done")["gaps"] == ["The AI text on “Strategy” is missing (the budget was not enough)."]
    run.language = "de"
    assert AG._result(run, {}, {"strategy": "budget"}, None, None, "done")["gaps"] == ["Der KI-Text zu „Strategie“ fehlt (das Budget reichte nicht)."]


# ---------- storage: German and English apart ----------

class Conn:
    """Records the queries; answers the existence check and one stored row."""

    def __init__(self, row=None):
        self.row, self.calls = row, []

    def execute(self, sql, params=()):
        self.calls.append((" ".join(sql.split()), params))
        if "to_regclass" in sql:
            return NS(fetchone=lambda: {"ok": True})
        return NS(fetchone=lambda: self.row, fetchall=lambda: [self.row] if self.row else [], rowcount=0)

    def commit(self):
        pass


def test_english_is_stored_under_its_own_profile_key_and_german_keys_stay():
    assert store.profile_key("sparsam") == "sparsam" and store.profile_key("sparsam", "de") == "sparsam" and store.profile_key("sparsam", None) == "sparsam"
    assert store.profile_key("sparsam", "en") == "sparsam:en"
    from datetime import datetime
    row = {"profile": "sparsam:en", "model": "m", "doc": {"chapters": {}}, "cost_usd": 0.0, "created_at": datetime(2026, 12, 4)}
    c = Conn(row)
    got = store.get_ai(c, "c", "h", "sparsam", "en")
    assert got["profile"] == "sparsam" and got["language"] == "en"
    sql, params = c.calls[-1]
    assert "right(profile, 3) = ':en'" in sql and params == ("c", "h", "sparsam:en", "sparsam:en", True)
    c = Conn({**row, "profile": "sparsam"})
    assert store.get_ai(c, "c", "h")["profile"] == "sparsam" and c.calls[-1][1] == ("c", "h", None, None, False)       # any German profile, never an English one


def test_a_job_runs_and_saves_under_the_key_of_its_language(monkeypatch):
    from app.qualitative import jobs
    started = []
    monkeypatch.setattr(jobs, "threading", NS(Thread=lambda target, args, **kw: NS(start=lambda: started.append(args)), Event=threading.Event))
    c = Conn({"id": "j1"})
    monkeypatch.setattr(jobs, "find_open", lambda conn, cid, key, h: None)
    assert jobs.start(c, big_doc(), "sparsam", "fake", None, 0.1, None, None, "en") == "j1"
    assert [p for s, p in c.calls if s.startswith("insert into qualitative_jobs")][0][1] == "sparsam:en"
    assert started[0][-1] == "en" and started[0][3] == "sparsam"
    saved = []
    monkeypatch.setattr(jobs.agents, "generate", lambda doc, profile, **kw: {"status": "done", "chapters": {"business": {}}, "model": "m", "cost_usd": 0.0, "language": kw["language"]})
    monkeypatch.setattr(jobs.store, "save_ai", lambda conn, cid, key, h, model, out, usd: saved.append((key, out["language"])))
    monkeypatch.setattr(jobs, "connect", lambda: _Ctx())
    jobs._CANCEL["j2"] = jobs.threading.Event()
    jobs._work("j2", big_doc(), "sparsam", "fake", None, 0.1, None, None, "en")
    jobs._CANCEL["j3"] = jobs.threading.Event()
    jobs._work("j3", big_doc(), "sparsam", "fake", None, 0.1, None, None)
    assert saved == [("sparsam:en", "en"), ("sparsam", "de")]


class _Ctx(Conn):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.mark.parametrize("opt,want", [({}, None), ({"language": "de"}, "de"), ({"language": "en"}, "en")])
def test_the_report_takes_the_ai_text_of_its_own_language(monkeypatch, opt, want):
    from app.qualitative import attach
    got = []
    monkeypatch.setattr(attach.store, "get_or_build", lambda conn, cid, on: {**sample_doc(), "computed_at": "x"})
    monkeypatch.setattr(attach.store, "get_ai", lambda conn, cid, h, profile=None, lang="de": got.append(lang) or {"language": store.language(lang)})
    monkeypatch.setattr(attach.overlay, "what_if", lambda m: None)
    monkeypatch.setattr(attach, "_content", lambda m: m)
    m = attach.attach(None, {"company": {"id": "c"}, "date": "2026-12-03"}, opt)
    assert got == [want] and m["qual"]["ai"]["language"] == store.language(want)


def test_the_api_takes_the_language_for_estimate_start_and_reading(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.routers import qualitative as Q
    monkeypatch.setattr(ai_layer, "settings", lambda: {"provider": "fake", "model": "fake-model", "cheap_model": "", "features": {}, "monthly_token_budget": 0, "_key": None, "base_url": "", "allow_byok": True})
    monkeypatch.setattr(Q, "_cid", lambda conn, key: "0" * 32)
    monkeypatch.setattr(Q, "_with_figures", lambda conn, d: d)
    monkeypatch.setattr(store, "get_or_build", lambda conn, cid, on=None: big_doc())
    asked = []
    monkeypatch.setattr(store, "get_ai", lambda conn, cid, h, profile=None, lang="de": asked.append((profile, lang)) or ({"language": lang} if lang == "en" and profile is None else None))
    monkeypatch.setattr(cost, "cache_get", lambda k: None)
    c = TestClient(app)
    de, en = c.get("/v1/companies/t/qualitative/estimate").json(), c.get("/v1/companies/t/qualitative/estimate?language=en").json()
    assert de["language"] == "de" and en["language"] == "en" and de["confirm"] != en["confirm"] and asked[:2] == [("sparsam", "de"), ("sparsam", "en")]
    assert c.get("/v1/companies/t/qualitative/estimate?language=fr").status_code == 422
    body = {"profile": "sparsam", "budget_usd": en["budget_usd"], "confirm": de["confirm"], "language": "en"}
    assert c.post("/v1/companies/t/qualitative/ai", json=body).status_code == 428          # the German confirmation does not start an English text
    assert asked[-1] == ("sparsam", "en")
    assert c.get("/v1/companies/t/qualitative?language=en").json()["ai"] == {"language": "en"} and c.get("/v1/companies/t/qualitative").json()["ai"] is None
    assert json.dumps(asked[-1]) == json.dumps([None, "de"])
