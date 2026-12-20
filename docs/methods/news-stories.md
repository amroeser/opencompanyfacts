# News stories: identity, source tiers, importance and credibility

Concept based on publicly described methods (among them worldmonitor's news clustering and scoring), implemented
independently for Open Company Facts: no code, constants, word lists or feed lists were taken over.

The news job (`app/news.py`) stores headlines one by one. After each run, `app/news_cluster.py` groups the headlines that
report the same event into a **story** (`news_stories`, `news_items.story_id`) and `app/news_scoring.py` scores each
story and each headline. Everything is computed from headline, teaser, outlet and time; no article text is read.

    python -m app.news_cluster                    # new headlines (the worker runs this after news and sentiment)
    python -m app.news_cluster --since 2026-09-01 # build the stories of everything published since then again
    python -m app.news_cluster --calibrate        # the labelled pairs below, with their similarity

## Same story or not

Each headline is cleaned (an outlet credit such as "- Reuters" or "| Handelsblatt" at the end and agency flags such as
"ROUNDUP 2:" at the start removed; lowercase; umlauts written out, so "Übernahme" and "Uebernahme" are equal) and turned
into a feature-hashed vector: words without German and English stop words, word pairs, and character 4-grams of each word.
Capitalised words (names) count three times, numbers twice; the words of the company's own name do not count extra,
because nearly every headline about the company contains them.

Two headlines are one story when the cosine of their vectors is at least **0.55**, or by one of these rules:

* one headline's words are all in the other (a cut-off headline, at least five words);
* from two different publishers, cosine at least 0.30 and at least two shared names or numbers that are neither the
  company's own name nor frequent in the batch.

They are never one story when they are more than 72 hours apart, when both carry numbers and share none ("1 billion" vs
"2 billion", Q2 vs Q3), when they start with different names neither of which appears in the other ("Siemens hebt
Prognose an" vs "Bayer hebt Prognose an"), or when one publisher wrote both more than 12 hours apart (an issuer's
templated series such as voting-rights notices). Two headlines of one publisher within 12 hours need a cosine of 0.80.

Groups are formed with union-find over the pairs that pass, strongest pair first (ties broken by time and words, so the
result does not depend on the order of the input). Stories link companies: the same event reported under two companies
gets one story id. A link joins two groups only when

* the story stays within **7 days** from its first to its last article and within **300 articles** (a stored story
  counts with its whole span, including articles outside the batch being clustered), and
* once one side holds two or more headlines: the cosine of the two groups' centroids (sum of their unit vectors) is at
  least **0.35**. A chain A~B~C whose ends have nothing in common stops there instead of pulling unrelated headlines
  into one story.

When two stored stories turn out to be one, the older id stays and the other becomes an alias
(`news_story_aliases`, earlier aliases are re-pointed): `/v1/news/stories/{old id}` answers with a permanent redirect
(301) to the story it joined, so links do not break. A full rebuild with `--since` still gives new ids.

### Calibration

`tests/fixtures/news_story_pairs.json` holds 59 hand-written headline pairs, English and German, labelled same event or
different event; most different-event pairs are about the same company (the hard case), some swap only the company or a
number. With the rules above, the highest cosine of a different-event pair is 0.40 and the lowest cosine of a same-event
pair that the cosine has to decide is 0.66. The threshold 0.55 lies in that gap, nearer the same-event side: a missed
merge only shows a source twice, a false merge hides a different event. `tests/api/test_news_cluster.py` fails when a
pair is decided wrong or the threshold leaves the gap.

Known limits: translations of one story into another language are not joined (that needs a semantic model); two reports
of one event that quote different numbers stay apart.

## Source tiers and publisher families

`app/news_publishers.json` maps outlets (by domain or by the name in a headline credit) to a **family** (one owner or
newsroom) and a **tier**:

| Tier | Meaning | Score |
|---|---|---|
| 1 | the issuer's own channel (issuer feed, press list, release distributors), an ad hoc disclosure, an official body | 100 |
| 2 | news agency or major business press | 80 |
| 3 | other press, specialist financial media | 55 |
| 4 | aggregator, blog, any outlet not listed (default) | 30 |

**Publisher count** (independent publishers) counts families, not articles; copies of one text (word 3-gram
containment of headline + teaser >= 0.85, at least six words) count once, unless both are listed outlets of tier 1-3.
`item_count` stays the number of articles.

## Two scores

* **Importance** (0-100): 50 % severity of the event type, 25 % tier, 25 % confirmation; headlines looking back
  ("vor 10 Jahren", "anniversary") are capped at 15, lifestyle content at 10. The API mixes in recency:
  0.85 x stored + 0.15 x 100 x exp(-age in hours / 72).
* **Credibility** (0-100): 60 % tier, 40 % confirmation. Severity and age have no part in it.

Confirmation: 25 points per independent publisher beyond the first, at most 4.

### Event types

Event types come from keyword rules in German and English (`EVENT_RULES` in `app/news_scoring.py`). The rules read the
headline as plain words (folded, punctuation turned into spaces) in a small pattern language: a whole word, a prefix
(`uebernahme*`), a suffix (`*klage`: "Sammelklage", not "Klagenfurt"), a part of a German compound
(`*kapitalerhoehung*`: "Sachkapitalerhöhung"), up to n words in between (`hebt ~4 auf kaufen`). The teaser is read only
when the headline gives no type. Rules are tried in a fixed order and the first match decides, the specific reading
before the general one:

insolvency, profit warning, rating / analysts, capital increase, buyback, dividend, directors' dealings, management
change, takeover, restructuring, legal / investigation, outlook raised, clinical data, regulatory, investor dates,
results, outlook confirmed, debt financing, voting rights, order / contract, partnership, product.

So "Goldman upgrades Siemens to buy" is a rating (not a purchase), "declares quarterly dividend" a dividend (not
results), "to report third-quarter results on 5 November" an investor date, "reports results and raises outlook" an
outlook and "reports results and reaffirms outlook" results. An ad hoc disclosure is at least as severe as a profit
warning and keeps its topic. Severities: insolvency 95, profit warning 90, takeover 80, capital increase 75,
restructuring and management change 65, legal and raised outlook 60, results and regulatory 55, rating, clinical data
and confirmed outlook 50, dividend and buyback 45, financing and order 40, directors' dealings 35, partnership and product
30, voting rights 20, investor dates 15, other 25.

Checks: `tests/fixtures/news_event_headlines.json` holds 214 headline patterns written for the project (English and
German, every type at least three times, plus traps such as "Klagenfurt", "ausgerichtet", "Aufsichtsrat",
"Is X stock a buy?"); `tests/api/test_news_scoring_rules.py` prints the confusion matrix and fails below 95 % accuracy
(92 % per language) or when one of the earlier mistakes comes back. On a random sample of 500 stored headlines
(December 2026, mostly issuer press releases, labelled by hand) the earlier rules typed 361 right (72 %) and gave 55 a
wrong type; the rules above type 435 right (87 %) with 31 wrong types (the rest is "other" where a type was due).

Scores carry `app.news_scoring.score_version()`, a fingerprint of the rules, `app/news_publishers.json` and the
constants. When it changes, the clustering job scores every story again, 2000 per run in id order
(`news_cluster_state`), until all stories carry the new version.

## Velocity and phase

* Story velocity: the most publishers whose first article fell within one hour (`peak`): elevated from 3, spike from 5.
* Phase, worked out when the API answers (the stored value is the one at scoring time): **settled** when no article
  came for 48 hours; **sustained** when reported over more than 48 hours; **breaking** for one burst (all within 6
  hours) first seen less than 24 hours ago; **developing** otherwise. After 24 hours nothing is breaking any more.
* Company activity (`activity` in `/v1/companies/{key}/news`): headlines of the last 48 hours against the rate of the
  30 days before; elevated from 2x, spike from 3x, and only when at least two publisher families carry it.

## API

`/v1/news` and `/v1/companies/{key}/news` add per item `story_id`, `tier`, `tier_label`, `publisher_family`,
`event_type`, `event_label`, `importance`, `credibility`, `publisher_count`; parameters `sort=date|importance`
(default `date`), `group=story` (one entry per story with `story`: counts, phase, velocity, scores and up to five other
sources) and `min_confidence` (0-1). `/v1/news/stories/{id}` lists one story with all its articles (the id of a merged
story redirects to the story it joined).

`sort=importance` orders by a stored ranking key, `rank_score` = importance minus 5 points per day of age (written as
importance + 5 x days since 2020-01-01, which orders the same at any moment, so it never needs recomputing; index
`news_items_rank`). Five points a day is the slope of the recency term at age 0: an article of importance 80 from two
days ago ranks with one of 70 from today. The importance shown stays the stored one with recency mixed in.

`/v1/news` without a company covers a window: `from` defaults to 30 days back and may reach back at most 366 days
(`window_from` in the answer); a company's own list has no limit. There, `group=story` reads `news_stories` (by
`last_seen` or `rank_score`, each story with at least one article passing the filters, plus articles not in a story
yet) instead of window functions over every article.

No language model is used. The project has an AI provider (`app/ai`), but its cost lock lets AI run only after a
person's click; a background job that classifies headlines would have to bypass it.
