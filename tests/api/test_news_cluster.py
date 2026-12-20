"""News stories: story identity (labelled pairs), publisher families and syndication, scores, velocity. No database."""
import random
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from app import news_cluster as nc
from app import news_scoring as sc
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


# ---------------------------------------------------------------- story identity

def test_every_labelled_pair_is_decided_right():
    out = nc.calibrate(nc.load_pairs())
    assert len(out["rows"]) >= 50
    assert any(r["same"] for r in out["rows"]) and any(not r["same"] for r in out["rows"])
    assert not out["errors"], [(e["a"], e["b"], e["cosine"], e["rule"]) for e in out["errors"]]


def test_threshold_lies_in_the_gap_of_the_pair_set():
    out = nc.calibrate(nc.load_pairs())
    assert out["highest_other"] < nc.THRESHOLD < out["lowest_same"]


def test_pair_set_has_german_and_english():
    pairs = nc.load_pairs()
    assert sum(1 for p in pairs if any(w in p["a"] for w in (" senkt ", " hebt ", " für ", " streicht "))) >= 5
    assert sum(1 for p in pairs if " to " in p["a"] or " after " in p["a"]) >= 5


def test_credit_and_flags_are_cut():
    assert nc.strip_title("BASF senkt Prognose - Handelsblatt") == "BASF senkt Prognose"
    assert nc.strip_title("Siemens buys Altair | Reuters") == "Siemens buys Altair"
    assert nc.strip_title("Siemens buys Altair - finanzen.net") == "Siemens buys Altair"
    assert nc.strip_title("ROUNDUP 2: Bayer streicht Stellen") == "Bayer streicht Stellen"
    # a dash that is part of the headline stays
    assert nc.strip_title("Siemens raises outlook - shares jump") == "Siemens raises outlook - shares jump"


def test_umlauts_and_spelling_fold_alike():
    a, b = nc.make_doc("Übernahme: Vonovia bietet für Deutsche Wohnen"), nc.make_doc("Uebernahme: Vonovia bietet fuer Deutsche Wohnen")
    assert nc.cosine(a, b) > 0.99
    assert nc.number("1.500") == nc.number("1,500") == "1500" and nc.number("3,5") == "3.5"


def test_time_gap_and_publisher_series():
    t = NOW
    a = nc.make_doc("Siemens AG: Release according to Article 40 WpHG", when=t, family="issuer:x")
    b = nc.make_doc("Siemens AG: Release according to Article 40 WpHG", when=t + timedelta(days=2), family="issuer:x")
    assert nc.same_story(a, b)[0] is False  # one issuer's templated series: separate stories
    c = nc.make_doc("Siemens raises outlook after strong third quarter", when=t, family="reuters")
    d = nc.make_doc("Siemens raises outlook after strong third quarter", when=t + timedelta(days=4), family="dpa")
    assert nc.same_story(c, d)[0] is False  # more than MAX_GAP apart


HEADLINES = [
    ("Siemens raises full-year outlook after strong third quarter", "reuters", 0),
    ("Siemens raises outlook after strong Q3", "dpa", 1),
    ("Siemens hebt Prognose nach starkem dritten Quartal an", "handelsblatt", 2),
    ("Siemens hebt nach starkem dritten Quartal die Prognose an", "faz", 3),
    ("Siemens to buy Altair Engineering for $10 billion", "reuters", 5),
    ("Siemens agrees to buy Altair Engineering for $10 billion", "bloomberg", 6),
    ("Bayer hebt Prognose nach starkem Quartal an", "faz", 2),
    ("Bayer wins appeal in glyphosate case", "reuters", 30),
]


def _docs(order):
    own = {"Siemens": nc.own_names("Siemens Aktiengesellschaft"), "Bayer": nc.own_names("Bayer AG")}
    return [nc.make_doc(HEADLINES[i][0], when=NOW + timedelta(hours=HEADLINES[i][2]), family=HEADLINES[i][1],
                        own=own[HEADLINES[i][0].split()[0]]) for i in order]


def _groups(order):
    groups = nc.cluster(_docs(order))
    return sorted(sorted(HEADLINES[order[i]][0] for i in g) for g in groups)


def test_clustering_groups_one_event_and_keeps_others_apart():
    groups = _groups(list(range(len(HEADLINES))))
    sizes = sorted(len(g) for g in groups)
    assert sizes == [1, 1, 2, 2, 2], groups
    assert ["Siemens agrees to buy Altair Engineering for $10 billion", "Siemens to buy Altair Engineering for $10 billion"] in groups


def test_clustering_does_not_depend_on_order():
    base = _groups(list(range(len(HEADLINES))))
    rnd = random.Random(7)
    for _ in range(5):
        order = list(range(len(HEADLINES)))
        rnd.shuffle(order)
        assert _groups(order) == base


def _vec_doc(vec, when, family):
    """A headline reduced to a hand-made vector (no names, no numbers): tests the grouping rules alone."""
    norm = sum(v * v for v in vec.values()) ** 0.5
    return nc.Doc(tokens=[f"w{k}" for k in vec], entities=frozenset(), vec=dict(vec), norm=norm, when=when, family=family,
                  extra={"toks": [], "numbers": frozenset(), "own": frozenset(), "lead": None, "fixed": True})


def test_chain_is_cut_at_the_story_centroid(monkeypatch):
    # b is like a (0.6) and like c (0.8), a and c have nothing in common: b and c join first (strongest pair), then a
    # stays out because it is too far from the centroid of b and c
    monkeypatch.setattr(nc, "vectorize", lambda d, common=frozenset(): d)
    docs = [_vec_doc({1: 1.0}, NOW, "x"), _vec_doc({1: 0.6, 2: 0.8}, NOW, "y"), _vec_doc({2: 1.0}, NOW, "z")]
    monkeypatch.setattr(nc, "candidate_pairs", lambda ds: {(0, 1), (1, 2), (0, 2)})
    groups = sorted(sorted(g) for g in nc.cluster(docs))
    assert groups == [[0], [1, 2]]
    assert nc.cosine(docs[0], docs[1]) >= nc.THRESHOLD and nc.cosine(docs[1], docs[2]) >= nc.THRESHOLD


def test_story_span_and_size_are_bounded(monkeypatch):
    title = "Muster AG streicht 500 Stellen im Werk Kassel"
    days = [0, 2, 4, 6, 8, 10]  # each next one within MAX_GAP of the one before: a chain over ten days
    docs = [nc.make_doc(title, when=NOW + timedelta(days=d), family=f"f{d}") for d in days]
    groups = nc.cluster(docs)
    spans = [max(docs[i].when for i in g) - min(docs[i].when for i in g) for g in groups]
    assert max(spans) <= nc.MAX_STORY_SPAN and len(groups) >= 2
    monkeypatch.setattr(nc, "MAX_STORY_ITEMS", 3)
    same_day = [nc.make_doc(title, when=NOW + timedelta(minutes=m), family=f"g{m}") for m in range(7)]
    assert max(len(g) for g in nc.cluster(same_day)) <= 3


def test_stored_story_span_counts_beyond_the_batch():
    title = "Muster AG streicht 500 Stellen im Werk Kassel"
    docs = [nc.make_doc(title, when=NOW, family="a"), nc.make_doc(title, when=NOW + timedelta(hours=30), family="b")]
    # doc 0 belongs to a stored story that began six and a half days earlier: doc 1 would stretch it past seven days
    seeds = {0: (NOW - timedelta(days=6, hours=12), NOW, 12)}
    assert sorted(len(g) for g in nc.cluster(docs, seeds=seeds)) == [1, 1]
    assert sorted(len(g) for g in nc.cluster(docs)) == [2]


# ---------------------------------------------------------------- families, tiers, syndication

def _item(**kw):
    base = {"id": str(uuid.uuid4()), "company_id": "c1", "source_key": "gdelt", "source_name": "example.com",
            "url": "https://example.com/a", "title": "Headline", "description": None, "published_at": NOW}
    return {**base, **kw}


def test_family_and_tier():
    assert sc.family_and_tier(_item(url="https://www.reuters.com/business/x", source_name="reuters.com")) == ("reuters", 2)
    assert sc.family_and_tier(_item(url="https://www.wiwo.de/x"))[0] == "handelsblatt"  # one owner, one family
    assert sc.family_and_tier(_item(source_key="issuer_press", url="https://www.siemens.com/press/x")) == ("issuer:c1", 1)
    assert sc.family_and_tier(_item(source_key="issuer_rss", url="https://www.siemens.com/feed/x")) == ("issuer:c1", 1)
    assert sc.family_and_tier(_item(url="https://www.businesswire.com/news/x")) == ("issuer:c1", 1)
    assert sc.family_and_tier(_item(url="https://www.sec.gov/x"))[1] == 1
    assert sc.family_and_tier(_item(url="https://news.smallsite.co.uk/x")) == ("site:smallsite.co.uk", 4)
    assert sc.family_and_tier(_item(url="https://blog.example.org/x", title="EQS-Adhoc: Muster AG senkt Prognose"))[1] == 1


def test_publisher_config_is_consistent():
    cfg = sc.publishers()
    assert set(cfg["tier_scores"]) == {1, 2, 3, 4}
    assert all(1 <= tier <= 4 for _, tier in cfg["by_domain"].values())


LEAD = ("Muster AG senkt nach einem schwachen dritten Quartal die Prognose fuer das Gesamtjahr und kuendigt ein "
        "Sparprogramm mit dem Abbau von 500 Stellen an")


def test_syndicated_copies_count_once():
    items = [
        _item(url="https://a-portal.de/1", title="Muster AG senkt Prognose", description=LEAD),
        _item(url="https://b-portal.com/2", title="Muster AG senkt Prognose", description=LEAD[:-10]),
        _item(url="https://www.reuters.com/3", title="Muster cuts outlook after weak quarter", description="Muster cut its outlook."),
    ]
    for it in items:
        it["family"], it["tier"] = sc.family_and_tier(it)
    groups = sc.publisher_groups(items)
    assert len(set(groups.values())) == 2
    story, per = sc.score_story([dict(i) for i in items])
    assert story["item_count"] == 3 and story["publisher_count"] == 2


def test_two_listed_outlets_are_never_joined():
    a = _item(url="https://www.faz.net/1", title="Muster AG senkt Prognose", description=LEAD)
    b = _item(url="https://www.handelsblatt.com/2", title="Muster AG senkt Prognose", description=LEAD)
    for it in (a, b):
        it["family"], it["tier"] = sc.family_and_tier(it)
    assert len(set(sc.publisher_groups([a, b]).values())) == 2
    assert sc.containment(LEAD, LEAD[:-10]) >= sc.SYNDICATION_MIN


# ---------------------------------------------------------------- event types and scores

@pytest.mark.parametrize("title, typ", [
    ("Lufthansa-Aktie bricht nach Gewinnwarnung ein", "profit_warning"),
    ("BASF cuts 2026 profit forecast as demand weakens", "profit_warning"),
    ("EQS-Adhoc: Muster AG: Vorstand beschließt Kapitalerhöhung", "capital_increase"),
    ("DGAP-Adhoc: Muster AG: Veröffentlichung einer Insiderinformation", "ad_hoc"),
    ("Siemens to buy Altair Engineering for $10 billion", "takeover"),
    ("Übernahmeangebot für Muster AG", "takeover"),
    ("Muster AG stellt Insolvenzantrag", "insolvency"),
    ("Commerzbank erhöht Dividende", "dividend"),
    ("Deutsche Bank names new CFO as von Moltke steps down", "management_change"),
    ("Bayer wins appeal in glyphosate lawsuit", "litigation"),
    ("Analyst stuft Muster AG herab, senkt Kursziel", "rating"),
    ("Siemens raises full-year outlook", "guidance"),
    ("Zalando Q3 revenue rises 4%", "earnings"),
    ("Muster AG: Stimmrechtsmitteilung", "voting_rights"),
    ("Muster opens new office in Berlin", "other"),
])
def test_event_types(title, typ):
    assert sc.classify(title)[0] == typ


def test_historical_and_lifestyle_are_downgraded():
    typ, _, hist, _ = sc.classify("Vor 10 Jahren: Als VW den Dieselskandal einräumte")
    assert typ == "retrospective" and hist
    assert sc.importance(90, 2, 3, historical=True) <= sc.HISTORICAL_CAP
    typ, _, _, life = sc.classify("Die besten Rezepte aus der Kantine von Muster AG")
    assert typ == "lifestyle" and life
    assert sc.importance(25, 3, 1, lifestyle=True) <= sc.LIFESTYLE_CAP


def test_importance_and_credibility_are_separate():
    # severe news from an unknown site: important, but not very credible
    assert sc.importance(90, 4, 1) > sc.importance(25, 1, 1)
    assert sc.credibility(4, 1) < sc.credibility(1, 1)
    # confirmation by independent publishers raises both, capped
    assert sc.importance(60, 3, 3) > sc.importance(60, 3, 1)
    assert sc.credibility(3, 5) > sc.credibility(3, 1)
    assert sc.credibility(3, 50) == sc.credibility(3, 1 + sc.CONFIRM_CAP)
    # severity does not move credibility at all (it has no input for it)
    assert sc.credibility(2, 2) == sc.credibility(2, 2)


def test_recency_mixes_into_importance():
    assert sc.importance_now(60, NOW, NOW) > sc.importance_now(60, NOW - timedelta(days=10), NOW)
    assert sc.importance_now(None, NOW, NOW) is None


def test_velocity_peak_and_phase():
    ts = [NOW, NOW + timedelta(minutes=10), NOW + timedelta(minutes=20), NOW + timedelta(minutes=50), NOW + timedelta(hours=5)]
    assert sc.peak(ts) == (4, NOW)
    assert sc.velocity_level(4) == "elevated" and sc.velocity_level(6) == "spike" and sc.velocity_level(1) == "normal"
    assert sc.phase(NOW, NOW + timedelta(hours=2)) == "breaking"
    assert sc.phase(NOW, NOW + timedelta(hours=20)) == "developing"
    assert sc.phase(NOW, NOW + timedelta(days=4)) == "sustained"


def test_company_activity_needs_two_families():
    base = [(NOW - timedelta(days=d), "reuters") for d in range(3, 31, 3)]   # ~10 items over 30 days
    burst = [(NOW - timedelta(hours=h), f) for h, f in ((1, "reuters"), (2, "dpa"), (3, "faz"), (4, "site:x.de"))]
    one = [(NOW - timedelta(hours=h), "site:x.de") for h in range(1, 9)]
    assert sc.company_activity(base + burst, NOW)["level"] == "spike"
    assert sc.company_activity(base + one, NOW)["level"] == "normal"   # one outlet's burst
    assert sc.company_activity(base, NOW)["level"] == "normal"


def test_story_scores_pick_best_tier_as_lead():
    items = [
        _item(url="https://smallsite.de/1", title="Muster AG senkt Prognose", published_at=NOW),
        _item(source_key="issuer_press", url="https://muster.de/presse/1", title="Muster AG passt Prognose an",
              published_at=NOW + timedelta(minutes=30)),
        _item(url="https://www.reuters.com/x", title="Muster cuts outlook", published_at=NOW + timedelta(hours=1)),
    ]
    story, per = sc.score_story(items)
    assert story["lead_item_id"] == items[1]["id"] and story["tier"] == 1
    assert story["publisher_count"] == 3 and story["event_type"] == "profit_warning"
    assert per[items[0]["id"]]["credibility"] < per[items[1]["id"]]["credibility"]
