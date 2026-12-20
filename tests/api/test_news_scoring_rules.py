"""Event types of app.news_scoring: the rule language, a labelled headline set (English and German) with its confusion
matrix and a minimum accuracy, the earlier mistakes, the scoring version, phase and ranking key. No database."""
import json
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app import news_scoring as sc

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "news_event_headlines.json"
MIN_ACCURACY = 0.95          # of the whole set
MIN_ACCURACY_LANG = 0.92     # of each language
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def _set() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def confusion(rows: list[dict]) -> tuple[dict, float]:
    """{expected: Counter(predicted)} and the share decided right."""
    m: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        m[r["type"]][sc.classify(r["t"])[0]] += 1
    ok = sum(c[t] for t, c in m.items())
    return m, ok / len(rows)


def _table(m: dict) -> str:
    lines = []
    for exp in sorted(m):
        wrong = {p: n for p, n in m[exp].items() if p != exp}
        lines.append(f"{exp:20} {m[exp][exp]:3} right" + (f"  wrong: {wrong}" if wrong else ""))
    return "\n".join(lines)


def test_headline_set_is_large_and_covers_every_type():
    rows = _set()["headlines"]
    assert len(rows) >= 150
    langs = Counter(r["lang"] for r in rows)
    assert langs["de"] >= 75 and langs["en"] >= 75
    types = Counter(r["type"] for r in rows)
    for t in sc.EVENT_TYPES:
        assert types[t] >= 3, f"fewer than three headlines for {t}"
    assert types["other"] >= 10  # traps: words that look like an event and are none
    assert set(types) <= set(sc.EVENT_LABELS), set(types) - set(sc.EVENT_LABELS)
    assert len({r["t"] for r in rows}) == len(rows), "duplicate headline"


def test_confusion_matrix_and_minimum_accuracy():
    rows = _set()["headlines"]
    m, acc = confusion(rows)
    assert acc >= MIN_ACCURACY, f"accuracy {acc:.3f}\n{_table(m)}"
    for lang in ("de", "en"):
        _, a = confusion([r for r in rows if r["lang"] == lang])
        assert a >= MIN_ACCURACY_LANG, f"{lang}: accuracy {a:.3f}"


def test_earlier_mistakes_stay_fixed():
    by_title = {r["t"]: r["type"] for r in _set()["headlines"]}
    for title in _set()["must"]:
        assert sc.classify(title)[0] == by_title[title], title


@pytest.mark.parametrize("title, typ", [
    ("Goldman upgrades Siemens to buy", "rating"),                    # not a purchase ("to buy")
    ("Aufsichtsrat verlängert Vertrag", "management_change"),         # not "Aufsicht" (regulator), not an order ("Vertrag")
    ("Strategie neu ausgerichtet", "other"),                          # "gericht" inside "ausgerichtet"
    ("Werk in Klagenfurt eröffnet", "other"),                         # "klage" inside "Klagenfurt"
    ("JPMorgan hebt BASF auf Kaufen", "rating"),
    ("Carlisle declares regular quarterly dividend", "dividend"),     # not results ("quarterly")
    ("Acquisitions of own shares", "buyback"),                        # not a takeover
    ("Company reports Q3 results and raises outlook", "guidance"),    # a raised outlook is the news
    ("Company reports Q3 results and reaffirms outlook", "earnings"), # a confirmed one is not
    ("Company to report Q3 results on November 5", "investor_event"),
])
def test_bug_cases(title, typ):
    assert sc.classify(title)[0] == typ


def test_rule_language_word_boundaries():
    def hit(phrase, text):
        import re
        return bool(re.search(sc.phrase_regex(phrase), sc.plain_words(text)))
    assert hit("*klage", "Sammelklage eingereicht") and hit("*klage", "Klage abgewiesen")
    assert not hit("*klage", "Klagenfurt")
    assert hit("+zahlen", "Quartalszahlen") and not hit("+zahlen", "Kunden zahlen mehr")
    assert hit("*kapitalerhoehung*", "Sachkapitalerhöhung beschlossen")
    assert hit("upgrades ~4 to buy", "Goldman upgrades Siemens shares to buy")
    assert not hit("upgrades ~1 to buy", "Goldman upgrades Siemens shares to buy")
    assert hit("job cuts|layoffs", "More layoffs") and hit("job cuts|layoffs", "Job-Cuts announced")
    assert hit("awarded #", "Granite awarded $51.5 million")


def test_every_rule_compiles_and_names_a_labelled_type():
    for typ, sev, phrases, exceptions in sc.EVENT_RULES:
        assert typ in sc.EVENT_LABELS and 0 <= sev <= 100 and phrases
        for p in phrases + exceptions:
            sc.phrase_regex(p)


def test_teaser_only_when_headline_has_no_type():
    assert sc.classify("Muster AG: Mitteilung", "Der Vorstand hat eine Kapitalerhöhung beschlossen")[0] == "capital_increase"
    assert sc.classify("Muster AG erhöht Dividende", "Der Vorstand hat eine Kapitalerhöhung beschlossen")[0] == "dividend"


def test_score_version_follows_the_rules(monkeypatch):
    before = sc.score_version()
    assert before.startswith("score-") and before == sc.score_version()
    sc.score_version.cache_clear()
    monkeypatch.setattr(sc, "EVENT_RULES", sc.EVENT_RULES + [("other", 1, ("zzz",), ())])
    try:
        assert sc.score_version() != before
    finally:
        sc.score_version.cache_clear()


def test_phase_depends_on_age():
    burst = (NOW - timedelta(hours=3), NOW - timedelta(hours=1))
    assert sc.phase(*burst, NOW) == "breaking"
    assert sc.phase(*burst, NOW + timedelta(hours=23)) == "developing"     # first seen more than 24 h ago
    assert sc.phase(*burst, NOW + timedelta(hours=60)) == "settled"        # nothing new for 48 h
    assert sc.phase(NOW - timedelta(days=4), NOW, NOW) == "sustained"
    assert sc.phase(NOW - timedelta(hours=20), NOW, NOW) == "developing"
    assert sc.phase(*burst) == "breaking"                                  # without now: as of the last article


def test_rank_score_orders_alike_at_any_time():
    a = (80, NOW - timedelta(days=2))
    b = (65, NOW)
    c = (40, NOW - timedelta(hours=1))
    ranks = sorted([a, b, c], key=lambda x: -sc.rank_score(*x))
    assert ranks == [a, b, c]  # 80 two days ago counts as 70 today, above 65
    assert sc.rank_score(None, NOW) is None
    assert sc.rank_score(50, NOW + timedelta(days=1)) - sc.rank_score(50, NOW) == pytest.approx(sc.RANK_POINTS_PER_DAY)
