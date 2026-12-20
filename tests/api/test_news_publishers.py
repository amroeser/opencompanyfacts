"""Drift check of app/news_publishers.json: the publisher table that gives news items their family and source tier.
Every outlet in one family only, names that still tell families apart after folding, required fields, plain domains.
How to add an outlet: docs/methods/news-sources.md. No database."""
import json
import re
from collections import Counter

from app import news_scoring as sc

DOMAIN = re.compile(r"^(?!-)[a-z0-9-]+(?:\.[a-z0-9-]+)+$")
KEY = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def _cfg() -> dict:
    return json.loads(sc.PUBLISHERS.read_text(encoding="utf-8"))


def test_required_fields_and_tiers():
    cfg = _cfg()
    assert {"tier_scores", "issuer_source_keys", "release_distributors", "official", "families"} <= set(cfg)
    assert {int(k) for k in cfg["tier_scores"]} == {1, 2, 3, 4}
    scores = [cfg["tier_scores"][k] for k in sorted(cfg["tier_scores"], key=int)]
    assert all(0 <= s <= 100 for s in scores) and scores == sorted(scores, reverse=True)  # a better tier never scores lower
    assert cfg["issuer_source_keys"] and all(isinstance(k, str) and k for k in cfg["issuer_source_keys"])
    for key, fam in cfg["families"].items():
        assert KEY.match(key) and not key.startswith(("site", "issuer", "official")), key
        assert set(fam) <= {"tier", "domains", "names", "_about", "_note"}, (key, set(fam))
        assert isinstance(fam.get("tier"), int) and 1 <= fam["tier"] <= 4, key
        assert fam.get("domains") or fam.get("names"), f"{key}: neither a domain nor a name"


def test_domains_are_plain_and_in_one_place_only():
    cfg = _cfg()
    owner: dict[str, list[str]] = {}
    for key, fam in cfg["families"].items():
        for d in fam.get("domains", []):
            owner.setdefault(d, []).append(key)
    for d in cfg["release_distributors"]["domains"]:
        owner.setdefault(d, []).append("release_distributors")
    for d in cfg["official"]["domains"]:
        owner.setdefault(d, []).append("official")
    for d, where in owner.items():
        assert DOMAIN.match(d), f"not a plain lowercase domain (no scheme, no www, no path): {d!r}"
        assert not d.startswith("www."), d
        assert len(where) == 1, f"{d} listed in {where}"


def test_folded_names_tell_families_apart():
    cfg = _cfg()
    seen: dict[str, str] = {}
    for key, fam in cfg["families"].items():
        names = [sc.fold(n).strip() for n in fam.get("names", [])]
        dup = [n for n, c in Counter(names).items() if c > 1]
        assert not dup, f"{key}: names repeat after folding: {dup}"
        for n in names:
            assert n, f"{key}: empty name"
            assert seen.setdefault(n, key) == key, f"name {n!r} in {seen[n]} and {key}"


def test_lookup_matches_the_table():
    cfg = _cfg()
    p = sc.publishers()
    for key, fam in cfg["families"].items():
        for d in fam.get("domains", []):
            assert p["by_domain"][d] == (key, fam["tier"])
            assert sc.family_and_tier({"url": f"https://www.{d}/x", "title": "x", "company_id": "c"}) == (key, fam["tier"])
