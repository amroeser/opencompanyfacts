# News sources: publisher families and tiers

`app/news_publishers.json` tells `app/news_scoring.py` which outlet a headline comes from: its **family** (one owner or
one newsroom, so that a story carried by several titles of one house counts as one publisher) and its **tier** (1 issuer
or official, 2 agency or major business press, 3 other press, 4 aggregator or unknown; the scores are in the file).
How the tiers feed importance and credibility: [news-stories.md](news-stories.md).

## Adding an outlet

1. **Is it one?** Only outlets that write or edit news themselves. Aggregators, portals that republish feeds and
   press-release distributors stay out of `families` (distributors go to `release_distributors`: they carry the
   issuer's own words and count as the issuer, tier 1). Regulators, courts, exchanges, statistics offices go to
   `official`.
2. **Which family?** If the owner or newsroom already has a family (for example a magazine of a listed publishing
   group), add the domain there instead of a new family. A new family key is lowercase letters, digits, `-` or `_`.
3. **Which tier?** 2 for news agencies and the leading business press of a country, 3 for other press and specialist
   financial media; 4 is the default and needs no entry. When unsure, 3.
4. **Domains:** the registrable domain only, lowercase, without `https://`, `www.` or a path (`handelsblatt.com`);
   subdomains match by themselves. A domain may appear once in the whole file.
5. **Names:** how the outlet signs at the end of a headline ("... - Handelsblatt"), as it writes itself. Spellings that
   only differ in case, umlauts or accents are one name (they are compared folded: "Börsen-Zeitung" covers
   "BOERSEN-ZEITUNG"); a name may belong to one family only.
6. **Check:** `pytest tests/api/test_news_publishers.py` (plain domains, every domain and name in one place only,
   required fields, tiers 1-4, lookup) and `tests/api/test_news_cluster.py`.
7. **Nothing else to do:** a change of the file changes `app.news_scoring.score_version()`; the next runs of the
   clustering job score all stories again, 2000 per run. No migration, no manual rebuild.

## Collecting news

What is fetched, from where and how often is decided by the news job (`app/news.py`, `app/news_sources.json`): only
sources whose robots.txt allows it, at their crawl delay, without working around bot protection (no proxies, no
browser user agents, no relays for blocked hosts, no search-engine wrappers around paywalled outlets). A blocked
source stays blocked; the gap is recorded, not filled by hand.
