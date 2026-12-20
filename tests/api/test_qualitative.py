"""Qualitative analysis: sentences, selection, events, rules, what-if, AI check, pages. Pure tests need no database."""
from __future__ import annotations

import ast
import json
import os
import threading
import time
from datetime import date
from types import SimpleNamespace as NS

import pytest

from app import ai as ai_layer
from app.ai import cost, gate
from app.qualitative import agents as AG
from app.qualitative import ai as A
from app.qualitative import build as B
from app.qualitative import events as E
from app.qualitative import overlay as O
from app.qualitative import retrieve as R
from app.qualitative import rules as G
from app.qualitative import text as T
from app.qualitative.topics import ASPECTS, BY_KEY, CHAPTERS

throwaway = pytest.mark.skipif(os.environ.get("TEST_DB_THROWAWAY") != "1", reason="writes rows: throwaway database only")
DAY = date(2026, 12, 3)


def chunk(text: str, start: int = 0, page: int | None = 1) -> dict:
    return {"content": text, "char_start": start, "char_end": start + len(text), "page_from": page, "emb": None}


def sent(text: str, zone: str = "", section=(), order: int = 5) -> T.Sentence:
    return T.Sentence(text, 7, frozenset(section), zone, "", 0, order, 0, T.language(text))


# ---------- text ----------

def test_tables_headers_and_fragments_are_left_out():
    body = "Our products\nWe sell pumps and valves to customers in the chemical industry worldwide.\nRevenue 1,200 1,300 8.3% 1,100 2.0%\n12\nand this line starts in the middle\n"
    got = T.sentences([chunk(body)])
    assert [s.text for s in got] == ["We sell pumps and valves to customers in the chemical industry worldwide."]


def test_sentences_cut_by_a_chunk_border_are_closed_up():
    full = "We sell pumps and valves to customers in the chemical industry. Our markets grew by five percent in the last fiscal year."
    parts = [chunk(full[:40]), chunk(full[40:], 40)]
    assert [s.text for s in T.sentences(parts)] == [s.text for s in T.sentences([chunk(full)])]


def test_dates_and_abbreviations_do_not_end_a_sentence():
    got = T.sentences([chunk("Der Vorstand wurde zum 1. Januar 2026 mit Wirkung für drei Jahre neu bestellt, z. B. für den Vertrieb der Gesellschaft.")])
    assert len(got) == 1


def test_a_page_about_accounting_is_named_so():
    assert T.zone("The fair value is recognized under IFRS 9. The carrying amount and impairment are measured. " * 12) == "notes"
    assert T.zone("We sell pumps to customers in many markets and we grow with new plants. " * 12) == ""


# ---------- selection ----------

def test_every_question_belongs_to_a_chapter_and_has_a_query():
    keys = {k for k, _ in CHAPTERS}
    assert {a.chapter for a in ASPECTS} <= keys and all(a.query for a in ASPECTS) and len(BY_KEY) == len(ASPECTS)


@pytest.mark.parametrize("text", ["The table below shows how our markets grew in the last fiscal year and before.", "If our market declines, demand for our products could fall in the coming years.",
                                  "This market grew strongly in the last fiscal year because of our customers."])
def test_references_maybe_sentences_and_dangling_starts_are_no_answer(text):
    assert R.score(BY_KEY["demand"], sent(text), {"code": "AR"}, frozenset(), None, 100) is None


def test_a_market_sentence_counts_and_pages_about_notes_do_not():
    t = "The global market for industrial pumps grew by 4% in 2026 because of strong demand in Asia."
    assert R.score(BY_KEY["demand"], sent(t), {"code": "AR"}, frozenset(), None, 100) > 2
    assert R.score(BY_KEY["demand"], sent(t, zone="notes"), {"code": "AR"}, frozenset(), None, 100) is None
    old = "The global market for industrial pumps grew by 4% in 2016 because of strong demand in Asia."
    assert R.score(BY_KEY["demand"], sent(old), {"code": "AR"}, frozenset(), None, 100) is None


def test_one_sentence_is_used_once():
    t = "The worldwide markets for our products are highly competitive in terms of pricing and quality."
    s = [sent(t, order=0), sent(t + " ", order=1)]
    got = R.pick([({"id": "f", "code": "AR"}, s, [None], frozenset())], "Test AG", None)
    assert sum(len(v) for v in got.values()) <= 1


# ---------- events ----------

def ev(title: str, d: date, typ: str = "deal", origin: str = "news", rank: int = 1) -> dict:
    return {"date": d, "type": typ, "type_name": "x", "title": title, "url": "https://example.org", "source": "s", "origin": origin, "rank": rank, "lang": "en", "match": "sicher", "match_why": "", "filing_id": None}


def test_the_same_event_from_two_sources_is_one():
    got = E.dedupe([ev("Acme completes acquisition of Beta Corp", date(2026, 11, 2)), ev("Acme completes the acquisition of Beta Corp", date(2026, 11, 1)), ev("Acme to acquire Gamma Pumps", date(2026, 10, 1))])
    assert len(got) == 2 and got[0]["also"]


@pytest.mark.parametrize("title,typ", [("Acme raises full-year guidance", "guidance"), ("Acme to acquire Beta", "deal"), ("Acme reports third-quarter results", "results"), ("Acme to present at investor conference", "notice"),
                                       ("Acme names Jane Doe chief financial officer", "leadership"), ("Vorstand beschließt Stellenabbau in Werk Nord", "restructuring"), ("Three simple steps for recycling right", None)])
def test_headlines_are_classified_by_their_words(title, typ):
    got = E.classify(title)
    assert (got[0] if got else None) == typ


# ---------- rules ----------

class Rows:
    def __init__(self, rows): self.rows = rows
    def execute(self, *a): return NS(fetchall=lambda: self.rows)


REG = [{"title": "ESMA publishes final report on EMIR clearing", "teaser": "", "url": "https://example.org/1", "source_key": "esma", "jurisdiction": "EU", "doc_type": "news", "d": date(2026, 11, 1)},
       {"title": "Jane Doe: EMIR and the future", "teaser": "", "url": "https://example.org/2", "source_key": "esma", "jurisdiction": "EU", "doc_type": "news", "d": date(2026, 11, 2)}]
OWN = sent("The EMIR regulation requires us to clear derivatives through a central counterparty.", section=("risk_factors",))
BANK = {"country_code": "DE", "oics_code": "FI.BK"}
DOC = {"id": "f", "code": "AR", "title": "Annual report", "fiscal_year": 2025}


def test_a_rule_needs_the_companys_own_sentence():
    assert G.match(Rows(REG), BANK, [(DOC, [])], DAY) == []
    got = G.match(Rows(REG), BANK, [(DOC, [OWN])], DAY)
    assert len(got) == 1 and got[0]["evidence"]["page"] == 7 and len(got[0]["items"]) == 1      # the speech is left out
    assert got[0]["items"][0]["stage"] == "Beschlossen oder endgültig"


def test_other_branches_and_countries_do_not_match():
    assert G.match(Rows(REG), {"country_code": "DE", "oics_code": "IN.EQ"}, [(DOC, [OWN])], DAY) == []
    assert G.match(Rows(REG), {"country_code": "US", "oics_code": "FI.BK"}, [(DOC, [OWN])], DAY) == []


# ---------- what it may mean ----------

def top(title: str, typ: str, d: date = date(2026, 11, 1)) -> dict:
    return {**ev(title, d, typ), "id": "N1"}


def test_an_amount_is_only_quoted_never_made_up():
    a, b = O.transmission([top("Acme wins order worth EUR 20 million", "contract")], []), O.transmission([top("Acme wins large order", "contract")], [])
    assert "EUR 20 million" in a[0]["size"] and b[0]["size"] == "nicht quantifiziert"


def test_direction_comes_from_the_words_of_the_source():
    assert O.transmission([top("Acme raises guidance", "guidance")], [])[0]["direction"] == "nach oben"
    assert O.transmission([top("Acme updates guidance", "guidance")], [])[0]["direction"] == "offen"
    assert O.transmission([top("Acme sells its pump business", "deal")], [])[1]["direction"] == "offen"


WI = [{"driver": "growth", "driver_name": "Wachstum", "shock": "x", "before": 10.0, "minus": 9.5, "plus": 10.5}]


def test_the_overlay_needs_one_clear_direction_known_by_the_valuation_date():
    fx = [{**x, "driver": "growth"} for x in O.transmission([top("Acme raises guidance", "guidance")], [])][:1]
    assert O.overlay(WI, fx, DAY)[0]["after"] == 10.5
    assert O.overlay(WI, fx, date(2026, 10, 1)) == []          # not known yet
    assert O.overlay(WI, fx + [{**fx[0], "direction": "nach unten"}], DAY) == []        # contradiction


def test_what_if_leaves_the_base_value_alone():
    from app.report_pdf import planning as P
    from tests.api.test_report_pdf import hist, params
    h, p = hist(), params()
    r = P.run(h, p)
    m = {"type": "full", "years": h.years, "v": h.v, "params": {k: (x.isoformat() if isinstance(x, date) else x) for k, x in p.__dict__.items()}, "drivers": r.drivers,
         "scenarios": {"items": {"base": {"drivers": {k: r.drivers[k] for k in ("g0", "margin", "capex_pct")}, "per_share": r.value["per_share"]}}}}
    before = json.dumps(m, default=str)
    got = {w["driver"]: w for w in O.what_if(m)}
    assert json.dumps(m, default=str) == before and all(w["before"] == r.value["per_share"] for w in got.values())
    assert got["margin"]["plus"] > got["margin"]["before"] > got["margin"]["minus"] and got["risk"]["plus"] < got["risk"]["before"]
    m["scenarios"]["items"]["base"]["per_share"] *= 1.1
    assert O.what_if(m) is None         # calculated another way: no shock
    assert O.what_if({"type": "financial"}) is None


# ---------- AI ----------

def sample_doc() -> dict:
    src = {"type": "filing", "filing_id": "f1", "title": "Annual report", "date": "2026-03-01", "page": 3, "url": None}
    e = [{"id": "E1", "kind": "quote", "text": "We sell pumps in 40 countries.", "source": src, "lang": "en", "aspect": "what", "issuer": True},
         {"id": "E2", "kind": "quote", "text": "Revenue fell by 12% in China.", "source": src, "lang": "en", "aspect": "weakness", "issuer": True},
         {"id": "E3", "kind": "event", "text": "Regulator opens an investigation", "source": {"type": "news", "title": "Paper", "url": "https://example.org", "date": "2026-11-01"}, "lang": "en"}]
    blocks = [{"key": "what", "label": "Was", "items": ["E1", "E2", "E3"]}]
    return {"rules": "t", "company": {"id": "0" * 32, "slug": "t", "name": "Test AG"}, "as_of": "2026-12-03", "chapters": [{"key": k, "title": t, "blocks": blocks if k == "business" else [], "gaps": [], "evidence": 3 if k == "business" else 0} for k, t in CHAPTERS],
            "evidence": e, "rules_matched": [], "effects": [], "events": [], "hash": "h"}


def test_unsupported_sentences_and_numbers_are_removed():
    d = sample_doc()
    got = A.verify({"sentences": [{"text": "Das Unternehmen verkauft Pumpen in 40 Ländern.", "ids": ["E1"]}, {"text": "Der Umsatz fiel um 13 % in China.", "ids": ["E2"]}, {"text": "Die FDA prüft das Unternehmen gerade.", "ids": ["E3"]},
                                  {"text": "Ein Satz ohne jeden Beleg steht hier.", "ids": []}], "theses": []}, d["evidence"])
    assert [s["text"] for s in got["sentences"]] == ["Das Unternehmen verkauft Pumpen in 40 Ländern."] and got["sentences"][0]["claim"]
    assert [r["why"] for r in got["removed"]] == ["number", "name", "no evidence"]


def test_a_thesis_needs_counter_evidence_and_its_confidence_is_capped():
    d = sample_doc()
    got = A.verify({"sentences": [], "theses": [{"text": "Das Geschäft ist breit gestreut.", "for": ["E1"], "against": ["E2"], "confidence": "hoch"}, {"text": "Ohne Gegenbeleg.", "for": ["E1"], "against": [], "confidence": "hoch"}]}, d["evidence"])
    assert len(got["theses"]) == 1 and got["theses"][0]["confidence"] == "niedrig" and got["removed"][0]["why"] == "no counter-evidence"


def big_doc(n: int = 8) -> dict:
    """A document with evidence in n chapters."""
    d = sample_doc()
    for c in d["chapters"][:n]:
        c["blocks"], c["evidence"] = [{"key": "what", "label": "Was", "items": ["E1", "E2", "E3"]}], 3
    return d


def result(text: str, model: str = "claude-haiku-5-5", tin: int = 800, tout: int = 400) -> ai_layer.AIResult:
    return ai_layer.AIResult(text=text, provider="anthropic", model=model, input_tokens=tin, output_tokens=tout, stop_reason="end_turn")


GOOD = json.dumps({"sentences": [{"text": "Das Unternehmen verkauft Pumpen in 40 Ländern.", "ids": ["E1"]}], "theses": []})


@pytest.fixture
def nocache(monkeypatch):
    monkeypatch.setattr(cost, "cache_get", lambda k: None)
    monkeypatch.setattr(cost, "cache_put", lambda *a: None)


@pytest.fixture
def store_cache(monkeypatch):
    mem: dict = {}
    monkeypatch.setattr(cost, "cache_get", lambda k: mem.get(k))
    monkeypatch.setattr(cost, "cache_put", lambda k, m, t, i, o: mem.update({k: {"model": m, "text": t}}))
    return mem


def fake_complete(delay: float = 0.0):
    from app.ai import fake

    def f(pr, **kw):
        time.sleep(delay)
        return fake.run(kw["model"], kw["system"], [{"role": "user", "content": pr}])
    return f


def gen(doc, **kw):
    return AG.generate(doc, "sparsam", **{"provider": "fake", "model": "fake-model", "budget_usd": 0.1, **kw})


def test_fake_run_keeps_only_checked_text_in_the_order_of_the_report(monkeypatch, nocache):
    monkeypatch.setattr(ai_layer, "complete", fake_complete())
    seen = []
    out = gen(big_doc(), on_progress=lambda p, s: seen.append(dict(p)))
    assert out["status"] == "done" and list(out["chapters"]) == [k for k in A.CHAPTERS if k in out["chapters"]] and len(out["chapters"]) >= 6
    assert all(len(c["sentences"]) == 1 and len(c["removed"]) == 4 for c in out["chapters"].values())
    assert out["summary"]["sentences"] and all("123,456,789" not in s["text"] for s in out["summary"]["sentences"])
    assert out["critic"] == {"done": True, "findings": []}
    assert seen[-1]["summary"] == "done" and seen[-1]["business"] == "done"


def test_parallel_gives_the_same_result_as_one_after_the_other_and_is_faster(monkeypatch, nocache):
    monkeypatch.setattr(ai_layer, "complete", fake_complete(0.15))
    t0 = time.monotonic()
    one = gen(big_doc(), workers=1)
    t1 = time.monotonic()
    five = gen(big_doc(), workers=5)
    t2 = time.monotonic()
    assert {k: one[k] for k in ("chapters", "summary", "critic", "skipped")} == {k: five[k] for k in ("chapters", "summary", "critic", "skipped")}
    assert (t2 - t1) < 0.6 * (t1 - t0)


def test_same_evidence_is_never_paid_twice(monkeypatch, store_cache):
    n = []
    real = fake_complete()
    monkeypatch.setattr(ai_layer, "complete", lambda *a, **kw: n.append(1) or real(*a, **kw))
    a, first = gen(big_doc()), len(n)
    b = gen(big_doc())
    assert len(n) == first > 0 and b["calls"] == 0 and a["chapters"] == b["chapters"]
    later = big_doc()
    later["as_of"] = "2027-01-15"
    gen(later)
    assert len(n) == first          # another day, same evidence
    more = big_doc()
    more["evidence"] = [{**more["evidence"][0], "id": "E0", "text": "Unrelated."}, *more["evidence"]]
    gen(more)
    assert len(n) == first          # new evidence that no chapter uses


def test_even_refused_or_useless_answers_are_not_bought_again(monkeypatch, store_cache):
    n = []

    def refuse(*a, **kw):
        n.append(1)
        raise ai_layer.AIUnavailable("refusal", "no")
    monkeypatch.setattr(ai_layer, "complete", refuse)
    gen(big_doc(), provider="anthropic", model="claude-haiku-5-5", budget_usd=5.0)
    first = len(n)
    gen(big_doc(), provider="anthropic", model="claude-haiku-5-5", budget_usd=5.0)
    assert len(n) == first


# ---------- budget ----------

def test_reservations_side_by_side_never_pass_the_limit():
    b = AG.Budget(1.0)
    top, lock = [0.0], threading.Lock()

    def work():
        for _ in range(40):
            if b.reserve(0.09):
                with lock:
                    top[0] = max(top[0], b.spent + b.reserved)
                time.sleep(0.0005)
                b.settle(0.09, 0.02)
    ts = [threading.Thread(target=work) for _ in range(12)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert b.spent <= 1.0 + 1e-9 and b.peak <= 1.0 + 1e-9 and top[0] <= 1.0 + 1e-9 and b.reserved < 1e-9


def test_parallel_chapters_stay_within_the_budget_even_when_every_call_costs_its_worst(monkeypatch, nocache):
    charged = []

    def dear(pr, **kw):
        time.sleep(0.02)
        w = AG.worst_usd("anthropic", kw["model"], kw["system"] + (kw["prefix"] or "") + pr, kw["max_tokens"])
        charged.append(w)
        return result(GOOD, kw["model"], 0, int(w * 1e6 / cost.rates(kw["model"])[1]))
    monkeypatch.setattr(ai_layer, "complete", dear)
    for limit in (0.0012, 0.002, 0.004, 0.02):
        charged.clear()
        out = gen(big_doc(), provider="anthropic", model="claude-haiku-5-5", budget_usd=limit)
        assert out["cost_usd"] <= limit + 1e-9 and sum(charged) <= limit + 1e-9 and out["peak_reserved_usd"] <= limit + 1e-9
        assert len(out["chapters"]) + len(out["skipped"]) == 8 - 0 and len(out["gaps"]) == len(out["skipped"])


def test_a_refusal_with_fallback_is_charged_with_its_full_reservation(monkeypatch, nocache):
    def refuse(*a, **kw):
        raise ai_layer.AIUnavailable("refusal", "no")
    monkeypatch.setattr(ai_layer, "complete", refuse)
    out = gen(big_doc(1), provider="anthropic", model="claude-opus-5-5", budget_usd=5.0)
    assert out["cost_usd"] > 0 and out["skipped"] == {"business": "refusal"} and "lehnte ab" in out["gaps"][0]
    cheap = AG.worst_usd("anthropic", "claude-haiku-5-5", "x" * 4000, 1000)
    assert AG.worst_usd("anthropic", "claude-opus-5-5", "x" * 4000, 1000) > 10 * cheap       # both models are reserved


def test_no_call_at_all_when_the_budget_is_too_small_or_the_price_unknown(monkeypatch, nocache):
    monkeypatch.setattr(ai_layer, "complete", lambda *a, **kw: pytest.fail("no call may be made"))
    out = gen(big_doc(1), provider="anthropic", model="claude-opus-5-5", budget_usd=0.0000001)
    assert out["skipped"] == {"business": "budget"} and out["cost_usd"] == 0
    assert gen(big_doc(1), provider="openai_compatible", model="unknown-model", budget_usd=1.0)["skipped"]["business"] == "budget"


# ---------- cancel, errors, 429 ----------

def test_cancel_stops_all_chapters(monkeypatch, nocache):
    stop, n = threading.Event(), []

    def slow(pr, **kw):
        n.append(1)
        if len(n) == 2:
            stop.set()
        time.sleep(0.1)
        return fake_complete()(pr, **kw)
    monkeypatch.setattr(ai_layer, "complete", slow)
    out = gen(big_doc(), cancel=stop, workers=2)
    assert out["status"] == "cancelled" and len(n) <= 3 and "cancelled" in out["skipped"].values() and out["summary"] is None


def test_an_error_leaves_out_only_that_chapter_and_names_it(monkeypatch, nocache):
    base = fake_complete()

    def one_bad(pr, **kw):
        if "Kapitel: Strategie" in pr:
            raise RuntimeError("boom")
        if "Kapitel: Markt" in pr:
            return result("this is not JSON")
        return base(pr, **kw)
    monkeypatch.setattr(ai_layer, "complete", one_bad)
    out = gen(big_doc())
    assert set(out["skipped"]) == {"strategy", "market"} and "business" in out["chapters"] and "risks" in out["chapters"] and len(out["gaps"]) == 2


def test_a_rate_limit_makes_everyone_wait_as_long_as_the_provider_says(monkeypatch, nocache):
    calls, base = [], fake_complete()

    def limited(pr, **kw):
        calls.append(time.monotonic())
        if len(calls) == 1:
            raise ai_layer.AIUnavailable("rate_limited", "slow down", 0.4)
        return base(pr, **kw)
    monkeypatch.setattr(ai_layer, "complete", limited)
    out = gen(big_doc(), workers=1)
    assert out["skipped"] == {} and calls[1] - calls[0] >= 0.38


def test_endless_rate_limits_end_with_a_named_gap_and_cost_nothing(monkeypatch, nocache):
    def limited(*a, **kw):
        raise ai_layer.AIUnavailable("rate_limited", "slow down", 0.01)
    monkeypatch.setattr(ai_layer, "complete", limited)
    out = gen(big_doc(2), provider="anthropic", model="claude-haiku-5-5", budget_usd=1.0)
    assert set(out["skipped"].values()) == {"rate_limited"} and out["cost_usd"] == 0 and "ausgelastet" in out["gaps"][0]


def test_the_critic_removes_contradicted_sentences_and_adds_counter_evidence_but_no_text():
    d = sample_doc()
    ch = {"business": {"sentences": [{"text": "Das Geschäft wächst überall.", "ids": ["E1"], "claim": True}, {"text": "Der Umsatz ist in China gefallen.", "ids": ["E2"], "claim": True}], "theses": [], "removed": []}}
    run = AG.Run(d, "sparsam", "fake", "m", AG.Budget(None))
    ans = json.dumps({"findings": [{"sentence": "S1", "problem": "contradiction", "ids": ["E2"]}, {"sentence": "S2", "problem": "counter", "ids": ["E3"]}, {"sentence": "S2", "problem": "counter", "ids": ["E999"]}]})
    orig = AG.call
    AG.call = lambda *a, **kw: ans
    try:
        got = AG._critic(run, ch, "m")
    finally:
        AG.call = orig
    assert [s["text"] for s in ch["business"]["sentences"]] == ["Der Umsatz ist in China gefallen."] and ch["business"]["sentences"][0]["against"] == ["E3"] and len(got["findings"]) == 2


def test_the_estimate_names_critic_summary_and_the_most_it_can_cost():
    e = AG.estimate(big_doc(), "sparsam")
    assert 0 < e["cost_usd"] < e["max_usd"] < 0.05 and e["critic_usd"] > 0 and e["summary_usd"] > 0
    assert AG.estimate(big_doc(), "sparsam", "ollama", "x")["cost_usd"] == 0


# ---------- the cost lock ----------

@pytest.mark.ai_lock
@pytest.mark.parametrize("provider,free", [("anthropic", False), ("claude_code", True), ("fake", True)])
def test_without_a_click_no_model_is_reached(monkeypatch, provider, free):
    monkeypatch.delenv("AI_OTHER_FEATURES", raising=False)
    monkeypatch.setattr(ai_layer, "settings", lambda: {"provider": provider, "model": "m", "cheap_model": "m", "features": {}, "monthly_token_budget": 0, "_key": "k", "base_url": "", "allow_byok": True})
    for f in ("_anthropic", "_openai_compatible"):
        monkeypatch.setattr(ai_layer, f, lambda *a, **kw: pytest.fail("reached a model"))
    monkeypatch.setattr("app.ai.fake.run", lambda *a, **kw: pytest.fail("reached a model"))
    monkeypatch.setattr("app.ai.claude_code.run", lambda *a, **kw: pytest.fail("reached a model"))
    with pytest.raises(ai_layer.AIUnavailable) as e:
        ai_layer.complete("x")
    assert e.value.reason == "not_confirmed"
    with gate.action():         # another button: only free providers
        if not free:
            with pytest.raises(ai_layer.AIUnavailable):
                ai_layer.complete("x")
    with pytest.raises(ai_layer.AIUnavailable):
        gen(big_doc(), provider=provider)


@pytest.mark.ai_lock
def test_batch_and_web_research_are_locked_too():
    from app.ai import batch, webresearch
    with pytest.raises(ai_layer.AIUnavailable):
        batch.submit("k", [])
    os.environ["WEB_RESEARCH"] = "1"
    try:
        with pytest.raises(ai_layer.AIUnavailable):
            webresearch.run("k", "Test AG", client=NS())
    finally:
        os.environ.pop("WEB_RESEARCH")


@pytest.mark.ai_lock
def test_no_get_route_opens_the_lock_and_threads_do_not_inherit_it_by_accident():
    import asyncio
    seen = {}

    async def inner(scope, receive, send):
        seen[scope["method"]] = gate.level()
    m = gate.Middleware(inner)
    for method in ("GET", "HEAD", "OPTIONS", "POST", "DELETE"):
        asyncio.run(m({"type": "http", "method": method}, None, None))
    assert seen == {"GET": "closed", "HEAD": "closed", "OPTIONS": "closed", "POST": "action", "DELETE": "action"}
    got = []
    with gate.confirmed():
        t = threading.Thread(target=lambda: got.append(gate.level()))
        t.start()
        t.join()
    assert got == ["closed"]


def test_no_worker_job_opens_the_lock():
    """The lock is opened in two routers only; the worker, the queue and every job module never do, and no prepared analysis uses a model."""
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2] / "app"
    opens = sorted(str(p.relative_to(root)).replace("\\", "/") for p in root.rglob("*.py") if "gate.confirmed()" in p.read_text("utf-8") or "gate.action()" in p.read_text("utf-8"))
    assert opens == ["routers/ai.py", "routers/qualitative.py"]
    for f in ("worker.py", "queue.py", "qualitative/__main__.py", "qualitative/build.py", "qualitative/attach.py", "qualitative/store.py", "report_pdf/worker.py", "report_pdf/data.py"):
        text = (root / f).read_text("utf-8")
        assert "agents" not in text and "ai.complete" not in text and "_anthropic" not in text, f
    for f, inside in (("routers/ai.py", {"research_job_create", "research_job_resume"}), ("routers/qualitative.py", {"make_ai"})):
        tree = ast.parse((root / f).read_text("utf-8"))
        for fn in [n for n in tree.body if isinstance(n, ast.FunctionDef)]:
            if "gate.confirmed()" in ast.unparse(fn):
                assert fn.name in inside and any("router.post" in ast.unparse(d) for d in fn.decorator_list)
    assert "def batch_requests" not in "".join(p.read_text("utf-8") for p in (root / "qualitative").glob("*.py"))


# ---------- document and pages ----------

def test_the_hash_ignores_the_day_but_not_the_evidence():
    d = sample_doc()
    a = B.evidence_hash(d)
    assert B.evidence_hash({**d, "as_of": "2027-01-01"}) == a
    d["evidence"][0]["text"] += " Changed."
    assert B.evidence_hash(d) != a


def test_names_of_companies_are_not_people_and_one_person_is_listed_once():
    assert B.NOT_PERSON.search("Siemens Aktiengesellschaft") and not B.NOT_PERSON.search("Jane Doe")
    assert B._who("Tim Cook (CEO)") == B._who("Timothy D Cook")


def test_pages_name_gaps_escape_quotes_and_say_when_nothing_was_found():
    from app.report_pdf.html import Doc
    from app.qualitative import pages
    d = sample_doc()
    d["evidence"][0]["text"] = "We sell <b>pumps</b> in 40 countries."
    d.update(checks=[], documents=[], news_seen=0, news_unclassified=0, newest_news=None, regulation_stock={"n": 0, "from": None, "to": None})
    m = {"company": {"name": "Test AG", "slug": "t", "id": "x"}, "currency": "EUR", "qual": d, "what_if": None, "overlay": None, "filings": {}}
    doc = Doc(m, [])
    pages.render(doc)
    html = "".join(p["body"] for p in doc.pages)
    assert "&lt;b&gt;pumps" in html and "Zitat, Englisch" in html and "Nichts gefunden" in html and "Kein Treffer" in html and "Kein Teil der Bewertung" in html
    assert {t for _, t, _ in doc.toc} >= {"Was ist neu", "Regeln, die zählen", "Was es für den Wert bedeuten kann"}


# ---------- database ----------

@throwaway
def test_prepare_save_read_and_skip_what_did_not_change():
    from app.db import connect
    from app.qualitative import store
    with connect() as conn:
        slug = conn.execute("select slug from companies order by slug limit 1").fetchone()["slug"]
        conn.execute("delete from qualitative_docs")
        conn.commit()
        c = store.due(conn, 1, slug)[0]
        d = B.build(conn, c["id"], use_vectors=False)
        store.save(conn, c["id"], c["state"], d)
        assert store.get(conn, c["id"])["hash"] == d["hash"] and store.due(conn, 1, slug) == []
        store.save_ai(conn, c["id"], "sparsam", d["hash"], "fake-model", {"chapters": {}}, 0.0)
        assert store.get_ai(conn, c["id"], d["hash"])["profile"] == "sparsam" and store.get_ai(conn, c["id"], "other") is None


@throwaway
@pytest.mark.ai_lock
def test_the_ai_run_needs_the_confirmed_estimate_and_is_paid_once(monkeypatch):
    from fastapi.testclient import TestClient
    from app.db import connect
    from app.main import app
    monkeypatch.setattr(ai_layer, "settings", lambda: {"provider": "fake", "model": "fake-model", "cheap_model": "", "features": {}, "monthly_token_budget": 0, "_key": None, "base_url": "", "allow_byok": True})
    with connect() as conn:
        slug = conn.execute("select slug from companies order by slug limit 1").fetchone()["slug"]
        conn.execute("delete from qualitative_ai")
        conn.execute("delete from qualitative_jobs")
        conn.commit()
    from app.qualitative import store
    monkeypatch.setattr(store, "get_or_build", lambda conn, cid, on=None: {**big_doc(), "company": {"id": cid, "slug": slug, "name": "Test AG"}})
    c = TestClient(app)
    e = c.get(f"/v1/companies/{slug}/qualitative/estimate").json()
    body = {"profile": "sparsam", "budget_usd": e["budget_usd"], "confirm": e["confirm"]}
    assert c.post(f"/v1/companies/{slug}/qualitative/ai", json={**body, "confirm": "wrong"}).status_code == 428
    assert c.post(f"/v1/companies/{slug}/qualitative/ai", json={**body, "budget_usd": 4.0}).status_code == 428       # not the confirmed amount
    r = c.post(f"/v1/companies/{slug}/qualitative/ai", json=body)
    assert r.status_code == 202
    for _ in range(100):
        j = c.get(f"/v1/qualitative/jobs/{r.json()['id']}").json()
        if j["status"] in ("done", "failed"):
            break
        time.sleep(0.1)
    assert j["status"] == "done" and j["progress"]["business"] == "done" and j["result"]["chapters"]
    again = c.post(f"/v1/companies/{slug}/qualitative/ai", json=body).json()
    assert again["cached"] is True and c.get(f"/v1/companies/{slug}/qualitative/estimate").json()["already_paid"] is True


@throwaway
def test_api_returns_chapters_and_refuses_a_future_date():
    from fastapi.testclient import TestClient
    from app.db import connect
    from app.main import app
    with connect() as conn:
        slug = conn.execute("select slug from companies order by slug limit 1").fetchone()["slug"]
    c = TestClient(app)
    r = c.get(f"/v1/companies/{slug}/qualitative")
    assert r.status_code == 200 and len(r.json()["chapters"]) == len(CHAPTERS) and r.json()["note"]
    assert c.get(f"/v1/companies/{slug}/qualitative?on=2999-01-01").status_code == 422
    assert c.get("/v1/companies/does-not-exist/qualitative").status_code == 404


def test_a_sentence_takes_its_own_section_and_large_issuers_get_a_description():
    """A 10-K paragraph that begins with "PART I" just before "ITEM 1. BUSINESS" belongs to the business part from that heading on;
    and a self-description with words the strict search bans ("leadership positions") is still found by the fallback."""
    from app.qualitative import retrieve as R
    from app.qualitative import text as T
    from app.qualitative.topics import BY_KEY
    body = ("PART IITEM 1. BUSINESSGENERAL DEVELOPMENT OF BUSINESSAcme Corp. is a global, diversified technology company with leadership "
            "positions in several markets.On May 1, 2025, Acme acquired Beta.\n\nAcme sells sensors to industrial customers.")
    chunks = [{"char_start": 0, "char_end": len(body), "content": body, "page_from": 1}]
    secs = [{"std_key": "business", "char_start": 6, "char_end": len(body)}]
    ss = T.sentences(chunks, secs)
    desc = [s for s in ss if s.text.startswith("Acme Corp. is a global")]
    assert desc and "business" in desc[0].section
    doc = {"id": "d", "code": "AR"}
    got = R._first_description(BY_KEY["what"], [(doc, ss, [None] * len(ss), frozenset({"business"}))], R.name_rx("Acme Corp."), set())
    assert got and got[0][1].text.startswith("Acme Corp. is a global")
    assert not R._first_description(BY_KEY["what"], [(doc, [s for s in ss if s is not desc[0]], [None] * len(ss), frozenset({"business"}))],
                                     R.name_rx("Acme Corp."), set())


def test_description_fallback_without_a_name_pattern():
    from app.qualitative import retrieve as R
    from app.qualitative import text as T
    from app.qualitative.topics import BY_KEY
    body = "We are a digital bank serving customers in Brazil, Mexico and Colombia."
    ss = T.sentences([{"char_start": 0, "char_end": len(body), "content": body, "page_from": 1}], [{"std_key": "business", "char_start": 0, "char_end": len(body)}])
    got = R._first_description(BY_KEY["what"], [({"id": "d", "code": "AR"}, ss, [None], frozenset({"business"}))], None, set())
    assert got and got[0][1].text.startswith("We are a digital bank")
