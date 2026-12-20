"""Story identity: which news items report the same event, across outlets, spellings and companies.

    python -m app.news_cluster                    # cluster and score items not done yet (after each news run)
    python -m app.news_cluster --since 2026-09-01 # build the stories of everything published since then again
    python -m app.news_cluster --calibrate        # similarity of the labelled headline pairs, threshold check

Written for Open Company Facts. The concept follows publicly described methods (among them worldmonitor's news
clustering); the implementation is our own, no code, constants or word lists were taken over.
Method (an edit-tolerant lexical identity, not a semantic one):
  * Headline cleaned first: an outlet credit at the end ("... - Reuters", "... | Handelsblatt", "... - boerse.de") is
    cut when it names a listed outlet, the item's own source or a domain; agency flags at the start ("ROUNDUP 2:",
    "UPDATE 1-", "EQS-News:") as well. Text folded: lowercase, umlauts written out (Ü -> ue, ß -> ss), accents dropped.
  * A feature-hashed vector (2^20 signed buckets, BLAKE2b): word tokens (weight 2.0) without German and English stop
    words, word bigrams (1.5), character 4-grams of each word (1.0 spread over the word's grams, so long German
    compounds do not dominate). Tokens written with a capital letter inside the headline (names) count 3x, numbers 2x:
    they tell events apart ("Siemens hebt Prognose" vs "Bayer hebt Prognose").
  * Same story when the cosine >= THRESHOLD, or, as rescue rules: one headline's words all contained in the other's
    (a cut-off headline, >= 5 words), or, from two different publisher families, cosine >= RESCUE_FLOOR and at least
    RESCUE_SHARED shared distinctive names or numbers. The words of the company's own name are no names here (they
    are in nearly every headline about it), nor are names in many items of the batch.
  * Never the same story: more than MAX_GAP apart in time; from the same publisher family more than SERIES_GAP apart
    (an issuer's templated series, "Release according to Article 40 WpHG", is many stories, not one).
  * Groups: union-find over the pairs that pass, strongest pair first (ties by time and words, so the result does
    not depend on the order of the items). Pairs are only scored when the two headlines share a word (inverted index;
    very common words skipped) and lie within MAX_GAP. A link joins two groups only if the story stays within
    MAX_STORY_SPAN and MAX_STORY_ITEMS, and, once a group has two or more headlines, if the two groups' centroids (mean
    of the unit vectors) reach CENTROID_MIN: a chain A~B~C whose ends have nothing in common is cut there.
  * Merging two stored stories keeps the older id; the other becomes an alias (news_story_aliases), so links to it
    keep working. Scores carry app.news_scoring.score_version(); after a change of the rules or the publisher table,
    every story is scored again, RESCORE_BATCH stories per run (news_cluster_state).
Calibration: tests/fixtures/news_story_pairs.json holds hand-written English and German headline pairs (same event /
different event, many of them about the same company); the threshold sits in the gap between them, see --calibrate
and docs/methods/news-stories.md.

Stories are stored in news_stories (one row per story; news_items.story_id), across companies: items of different
companies with the same story get the same id. Scores per story and item: app/news_scoring.py.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from app import news_scoring as sc
from app.news_scoring import fold

VERSION = "story-v2"            # stored per item; a new version clusters everything again (v2: story bounds, centroid check)
THRESHOLD = 0.55                # calibrated on tests/fixtures/news_story_pairs.json (see --calibrate): inside the gap between
                                # the highest other-story pair (0.40) and the lowest same-story pair (0.66), on the safe side
                                # (a missed merge shows one source more; a false one hides a different event)
SAME_FAMILY_THRESHOLD = 0.80     # one publisher's two headlines within SERIES_GAP: only near-identical ones (an update)
RESCUE_FLOOR = 0.30
RESCUE_SHARED = 2
CONTAIN_MIN_TOKENS = 5
MAX_GAP = timedelta(hours=72)
SERIES_GAP = timedelta(hours=12)
MAX_STORY_SPAN = timedelta(days=7)  # first to last article of one story; a longer chain is cut
MAX_STORY_ITEMS = 300               # articles of one story
CENTROID_MIN = 0.35                 # cosine of two groups' centroids before they join (single headlines: the pair rule decides)
RESCORE_BATCH = 2000                # stories scored again per run after a change of app.news_scoring.score_version()
DIM_BITS = 20
W_TOKEN, W_BIGRAM, W_CHAR = 2.0, 1.5, 1.0
BOOST_ENTITY, BOOST_NUMBER = 3.0, 2.0
CHAR_N = 4
BUCKET_CAP = 300                # a word in more items of one batch is not used to find candidate pairs
COMMON_SHARE = 0.05             # a name in more than this share (and more than 3) of a batch's items is not distinctive
CHUNK = timedelta(days=2)       # items clustered per step; the batch adds MAX_GAP on both sides
LOCK_KEY = 7_316_085            # pg advisory lock: one clustering run at a time
PAIRS = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "news_story_pairs.json"

STOPWORDS = frozenset("""
a an and are as at be been but by for from has have had he her his how i if in into is it its new of on or our over says
said say than that the their them then there these they this those to up was we were what when where which who why will
with would after amid about could should may might more most not no just also out off per via vs versus
der die das den dem des ein eine einen einem einer eines und oder aber im ins am auf aus bei mit nach von vom zu
zum zur fuer ueber unter vor hinter neben zwischen durch gegen ohne um bis seit als wie wo wer ist sind war waren
wird werden wurde wurden hat haben hatte sein seine ihr ihre es er sie wir ich nicht kein keine auch noch nur schon
mehr sehr so dass ab je pro neue neuer neues neuen laut heute
""".split())

CREDIT = re.compile(r"\s+[-–—|:·•]\s+([^-–—|:·•]{2,60})\s*$")
FLAGS = re.compile(r"^(?:(?:(?:WDH|KORREKTUR|ROUNDUP|UPDATE|EILMELDUNG|BREAKING|EXKLUSIV|EXCLUSIVE|ANALYSE-FLASH|"
                   r"PRESSESPIEGEL|IRW-PRESS|EQS-[A-Za-z-]+|DGAP-[A-Za-z-]+|dpa-AFX|AFX)(?:\s*\d+)?\s*[-/:]\s*))+")
DOMAIN = re.compile(r"^[\w-]+(?:\.[\w-]+)*\.[a-z]{2,10}$", re.I)
TOKEN = re.compile(r"\b[QqHh][1-4]\b|\d+(?:[.,]\d+)*%?|[^\W\d_]+(?:['’][^\W\d_]+)?")
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "erste": 1, "ersten": 1, "erstes": 1, "erster": 1,
            "zweite": 2, "zweiten": 2, "zweites": 2, "dritte": 3, "dritten": 3, "drittes": 3, "vierte": 4, "vierten": 4,
            "viertes": 4}
PERIODS = ("quarter", "quartal", "half", "halbjahr")
# names that say nothing about which event it is (German nouns are capitalised, agency headlines repeat these)
GENERIC = frozenset("""aktie aktien euro eur dollar usd prozent percent million millionen mio billion milliarden mrd bn
quartal quarter umsatz gewinn prognose kursziel analyst analysten shares stock stocks boerse markt dax mdax sdax
nachrichten news update ag se kgaa plc inc nv sa gmbh co corp ltd holding group""".split())


def strip_title(title: str, source_name: str | None = None) -> str:
    """The headline without an outlet credit at the end and agency flags at the start."""
    t = (title or "").strip()
    for _ in range(2):  # "... - Reuters | finanzen.net"
        m = CREDIT.search(t)
        if not m:
            break
        credit = m.group(1).strip()
        own = fold(source_name or "").strip()
        if DOMAIN.match(credit) or sc.outlet_by_name(credit) or (own and fold(credit).strip() in (own, sc.host_of(own))):
            t = t[:m.start()].rstrip()
        else:
            break
    return FLAGS.sub("", t).strip() or (title or "").strip()


@dataclass
class Doc:
    """One headline ready for comparison."""
    tokens: list[str]                       # folded content tokens, in order
    entities: frozenset[str]                # folded names and numbers
    vec: dict[int, float]
    norm: float
    when: datetime | None = None
    family: str = ""
    extra: dict = field(default_factory=dict)


def _bucket(feature: str) -> tuple[int, float]:
    h = int.from_bytes(hashlib.blake2b(feature.encode(), digest_size=8).digest(), "little")
    return h & ((1 << DIM_BITS) - 1), (1.0 if h >> 63 else -1.0)


def _stem(tok: str) -> str:
    return tok[:-1] if len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss") else tok


def number(w: str) -> str:
    """'1,500' and '1.500' -> '1500' (thousands), '3,5' -> '3.5'; a percent sign dropped."""
    w = w.rstrip("%")
    if re.fullmatch(r"\d{1,3}(?:([.,])\d{3})(?:\1\d{3})*", w):
        return re.sub(r"[.,]", "", w)
    return w.replace(",", ".")


def title_case(raw: list[str]) -> bool:
    """Title Case or ALL CAPS: then a capital letter does not mark a name. Told by the small words (English title case
    capitalises 'To', 'For'; German keeps 'von', 'mit' small even though every noun is capitalised)."""
    words = [w for w in raw if not w[0].isdigit()]
    if len(words) > 3 and sum(1 for w in words if w.isupper() and len(w) > 1) / len(words) > 0.7:
        return True
    small = [w for w in words[1:] if fold(w) in STOPWORDS]
    return len(small) >= 2 and sum(1 for w in small if w[:1].isupper()) / len(small) > 0.5


def own_names(company_name: str | None) -> frozenset[str]:
    """Words of the company's own name ('Siemens', 'Deutsche', 'Bank'): in nearly every headline about it, so they say
    nothing about which event a headline reports. Not boosted, not counted as shared names."""
    words = TOKEN.findall(company_name or "")
    return frozenset(_stem(fold(w)) for w in words if not w[0].isdigit() and len(w) >= 2 and fold(w) not in GENERIC
                     and fold(w) not in STOPWORDS)


def make_doc(title: str, source_name: str | None = None, when: datetime | None = None, family: str = "",
             own: frozenset[str] = frozenset()) -> Doc:
    raw = TOKEN.findall(strip_title(title, source_name))
    tc = title_case(raw)
    toks: list[tuple[str, float, bool]] = []
    lead = None
    for i, w in enumerate(raw):
        f = fold(w)
        nxt = fold(raw[i + 1]) if i + 1 < len(raw) else ""
        if re.fullmatch(r"[qh][1-4]", f) or (f in ORDINALS and nxt.startswith(PERIODS)):
            period = f if f[0] in "qh" else ("h" if nxt.startswith(("half", "halbjahr")) else "q") + str(ORDINALS[f])
            toks.append(("#" + period, BOOST_NUMBER, True))
            continue
        if w[0].isdigit():
            toks.append((number(w), BOOST_NUMBER, True))
            continue
        if f in STOPWORDS or len(f) < 2:
            continue
        name = (w[:1].isupper() and not tc) or (len(w) > 1 and w.isupper())
        tok = _stem(f)
        if not toks and w[:1].isupper() and f not in GENERIC:
            lead = tok
        name = name and f not in GENERIC and tok not in own
        toks.append((tok, BOOST_ENTITY if name else 1.0, name))
    doc = Doc([t for t, _, _ in toks], frozenset(t for t, _, n in toks if n and len(t) >= 2), {}, 0.0, when, family,
              {"numbers": frozenset(t for t, _, _ in toks if t[0].isdigit() or t[0] == "#"), "toks": toks, "own": own, "lead": lead})
    return vectorize(doc)


def lead_name(doc: Doc) -> str | None:
    """The capitalised word a headline starts with ("Siemens hebt ...", "Gewinnwarnung: Lufthansa ..."), if any.
    The company's own name counts here: it is what tells "Siemens hebt Prognose an" from "Bayer hebt Prognose an"."""
    return doc.extra.get("lead")


def _alias(a: str, b: str) -> bool:
    """'vw' for 'volkswagen': a short form whose letters appear in order in the long one, same first letter."""
    short, long_ = sorted((a, b), key=len)
    if len(short) > 4 or short[0] != long_[0]:
        return False
    it = iter(long_)
    return all(ch in it for ch in short)


def vectorize(doc: Doc, common: frozenset[str] = frozenset()) -> Doc:
    """Builds the hashed vector. Names in common (frequent in this batch, e.g. the company's own name) get no boost:
    every headline of a company carries it, so it says nothing about the event."""
    toks = doc.extra["toks"]
    vec: dict[int, float] = defaultdict(float)

    def add(feature: str, weight: float) -> None:
        k, s = _bucket(feature)
        vec[k] += s * weight

    for tok, boost, _ in toks:
        add("t:" + tok, W_TOKEN * (1.0 if tok in common else boost))
        if not tok[0].isdigit():
            padded = f"#{tok}#"
            grams = [padded[i:i + CHAR_N] for i in range(max(1, len(padded) - CHAR_N + 1))]
            for g in grams:
                add("c:" + g, W_CHAR / math.sqrt(len(grams)))
    for (a, _, _), (b, _, _) in zip(toks, toks[1:], strict=False):
        add(f"b:{a} {b}", W_BIGRAM)
    doc.vec = {k: v for k, v in vec.items() if v}
    doc.norm = math.sqrt(sum(v * v for v in doc.vec.values()))
    return doc


def cosine(a: Doc, b: Doc) -> float:
    if not a.norm or not b.norm:
        return 0.0
    small, big = (a.vec, b.vec) if len(a.vec) <= len(b.vec) else (b.vec, a.vec)
    return sum(v * big.get(k, 0.0) for k, v in small.items()) / (a.norm * b.norm)


def contained(a: Doc, b: Doc) -> bool:
    small, big = (a, b) if len(a.tokens) <= len(b.tokens) else (b, a)
    return len(set(small.tokens)) >= CONTAIN_MIN_TOKENS and set(small.tokens) <= set(big.tokens)


def same_story(a: Doc, b: Doc, common: frozenset[str] = frozenset()) -> tuple[bool, float, str]:
    """(same story?, cosine, rule that decided). Symmetric in a and b. common: names frequent in the batch."""
    batch = common
    common = common | a.extra.get("own", frozenset()) | b.extra.get("own", frozenset())
    if a.when and b.when:
        gap = abs(a.when - b.when)
        if gap > MAX_GAP:
            return False, 0.0, "time"
        if a.family and a.family == b.family and gap > SERIES_GAP:
            return False, 0.0, "series"
    na, nb = a.extra.get("numbers"), b.extra.get("numbers")
    if na and nb and not na & nb:
        return False, cosine(a, b), "numbers"  # "1 billion" vs "2 billion", Q2 vs Q3: other event parameters
    la, lb = lead_name(a), lead_name(b)
    if la and lb and la not in batch and lb not in batch and la not in b.tokens and lb not in a.tokens \
            and not _alias(la, lb):
        return False, cosine(a, b), "names"  # "Siemens hebt Prognose an" vs "Bayer hebt Prognose an"
    cos = cosine(a, b)
    if a.family and a.family == b.family:
        return cos >= SAME_FAMILY_THRESHOLD, cos, "publisher"
    if cos >= THRESHOLD:
        return True, cos, "cosine"
    if contained(a, b):
        return True, cos, "contained"
    if (not a.family or a.family != b.family) and cos >= RESCUE_FLOOR \
            and len((a.entities & b.entities) - common) >= RESCUE_SHARED:
        return True, cos, "entities"
    return False, cos, "no"


class UnionFind:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, x: int) -> int:
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def common_names(docs: list[Doc]) -> frozenset[str]:
    df: dict[str, int] = defaultdict(int)
    for d in docs:
        for e in d.entities:
            df[e] += 1
    limit = max(3, COMMON_SHARE * len(docs))
    return frozenset(e for e, n in df.items() if n > limit)


def candidate_pairs(docs: list[Doc]) -> set[tuple[int, int]]:
    index: dict[str, list[int]] = defaultdict(list)
    for i, d in enumerate(docs):
        for t in set(d.tokens):
            if len(t) >= 3 or t[0].isdigit():
                index[t].append(i)
    far = datetime.max.replace(tzinfo=UTC)
    pairs: set[tuple[int, int]] = set()
    for members in index.values():
        if len(members) < 2 or len(members) > BUCKET_CAP:
            continue
        members.sort(key=lambda i: docs[i].when or far)
        for x, i in enumerate(members):
            for j in members[x + 1:]:
                wi, wj = docs[i].when, docs[j].when
                if wi and wj and wj - wi > MAX_GAP:
                    break
                pairs.add((min(i, j), max(i, j)))
    return pairs


def _unit(vec: dict[int, float], norm: float) -> dict[int, float]:
    return {k: v / norm for k, v in vec.items()} if norm else {}


def _cos(a: dict[int, float], b: dict[int, float]) -> float:
    if not a or not b:
        return 0.0
    small, big = (a, b) if len(a) <= len(b) else (b, a)
    dot = sum(v * big.get(k, 0.0) for k, v in small.items())
    na, nb = math.sqrt(sum(v * v for v in a.values())), math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def _span(a: datetime | None, b: datetime | None, pick) -> datetime | None:
    return pick(a, b) if a and b else a or b


def _pair_key(d: Doc) -> tuple:
    return (d.when or datetime.max.replace(tzinfo=UTC), d.family, tuple(d.tokens))


def cluster(docs: list[Doc], joined: list[tuple[int, int]] = (), seeds: dict[int, tuple] | None = None) -> list[list[int]]:
    """Groups of indices that tell the same story. joined: pairs already known to belong together (a stored story);
    seeds: {index: (first_seen, last_seen, item_count)} of the stored story an index belongs to, for its whole span and
    size (articles outside this batch included). Pairs that pass are linked strongest first; a link that would let a
    story grow beyond MAX_STORY_SPAN or MAX_STORY_ITEMS, or join two groups whose centroids are less alike than
    CENTROID_MIN, is left out."""
    uf = UnionFind(len(docs))
    lo = [d.when for d in docs]
    hi = [d.when for d in docs]
    size = [1] * len(docs)
    common = common_names(docs)
    for d in docs:
        vectorize(d, common)
    cen: list[dict[int, float]] = [_unit(d.vec, d.norm) for d in docs]

    def merge(a: int, b: int) -> None:
        ra, rb = uf.find(a), uf.find(b)
        if ra == rb:
            return
        uf.union(ra, rb)
        r, o = (ra, rb) if uf.find(ra) == ra else (rb, ra)
        lo[r], hi[r] = _span(lo[r], lo[o], min), _span(hi[r], hi[o], max)
        size[r] += size[o]
        big, small = (cen[r], cen[o]) if len(cen[r]) >= len(cen[o]) else (cen[o], cen[r])
        for k, v in small.items():
            big[k] = big.get(k, 0.0) + v
        cen[r], cen[o] = big, {}

    def fits(ra: int, rb: int) -> bool:
        if size[ra] + size[rb] > MAX_STORY_ITEMS:
            return False
        if lo[ra] and lo[rb] and max(hi[ra], hi[rb]) - min(lo[ra], lo[rb]) > MAX_STORY_SPAN:
            return False
        return (size[ra] == 1 and size[rb] == 1) or _cos(cen[ra], cen[rb]) >= CENTROID_MIN

    for a, b in joined:
        merge(a, b)
    for i, (first, last, count) in (seeds or {}).items():
        r = uf.find(i)
        lo[r], hi[r] = _span(lo[r], first, min), _span(hi[r], last, max)
        size[r] = max(size[r], count or 1)
    links = []
    for i, j in candidate_pairs(docs):
        ok, cos, _ = same_story(docs[i], docs[j], common)
        if ok:
            ki, kj = sorted((_pair_key(docs[i]), _pair_key(docs[j])))
            links.append((-cos, ki, kj, i, j))
    links.sort(key=lambda x: x[:3])
    for _, _, _, i, j in links:
        ri, rj = uf.find(i), uf.find(j)
        if ri != rj and fits(ri, rj):
            merge(ri, rj)
    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(len(docs)):
        groups[uf.find(i)].append(i)
    return list(groups.values())


# ---------------------------------------------------------------- database

ITEM_COLS = """n.id, n.company_id::text as company_id, n.source_key, n.source_name, n.url, n.title, n.description,
               n.published_at, n.story_id, (select c.name from companies c where c.id = n.company_id) as company_name"""


def _state(conn, key: str) -> dict | None:
    return conn.execute("select version, cursor_id, finished_at from news_cluster_state where key = %s", (key,)).fetchone()


def _set_state(conn, key: str, version: str, cursor_id=None, finished: bool = False, restart: bool = False) -> None:
    conn.execute(
        """insert into news_cluster_state (key, version, cursor_id, started_at, finished_at, updated_at)
           values (%(k)s, %(v)s, %(c)s, now(), case when %(f)s then now() end, now())
           on conflict (key) do update set version = excluded.version, cursor_id = excluded.cursor_id,
             started_at = case when %(r)s then now() else news_cluster_state.started_at end,
             finished_at = excluded.finished_at, updated_at = now()""",
        {"k": key, "v": version, "c": cursor_id, "f": finished, "r": restart})


def _pending_days(conn, since: date | None) -> list[date]:
    """Days with items to cluster. New items (cluster_version null) come from the partial index news_items_unclustered.
    Items placed by an older VERSION are looked for only while that re-clustering pass is open (news_cluster_state
    'recluster'): that query reads the whole table, once per version change instead of every run."""
    rows = conn.execute(
        """select distinct (published_at at time zone 'UTC')::date as d from news_items
           where cluster_version is null and (%s::date is null or published_at >= %s::date)""", (since, since)).fetchall()
    days = {r["d"] for r in rows}
    st = _state(conn, "recluster")
    if not st or st["version"] != VERSION or not st["finished_at"]:
        rows = conn.execute(
            """select distinct (published_at at time zone 'UTC')::date as d from news_items
               where cluster_version <> %s and (%s::date is null or published_at >= %s::date)""",
            (VERSION, since, since)).fetchall()
        days |= {r["d"] for r in rows}
    return sorted(days)


def _close_recluster(conn) -> None:
    """Mark the re-clustering pass for VERSION done once no item of an older version is left."""
    st = _state(conn, "recluster")
    if st and st["version"] == VERSION and st["finished_at"]:
        return
    if not conn.execute("select 1 from news_items where cluster_version <> %s limit 1", (VERSION,)).fetchone():
        _set_state(conn, "recluster", VERSION, finished=True, restart=not st or st["version"] != VERSION)


def _chunks(days: list[date]) -> list[tuple[datetime, datetime]]:
    out: list[tuple[datetime, datetime]] = []
    for d in days:
        start = datetime(d.year, d.month, d.day, tzinfo=UTC)
        if out and start < out[-1][1]:
            continue
        out.append((start, start + CHUNK))
    return out


def cluster_window(conn, start: datetime, end: datetime) -> tuple[int, set]:
    """Cluster the pending items published in [start, end) against every item within MAX_GAP of them.
    Returns (items done, story ids touched)."""
    pool = conn.execute(f"""select {ITEM_COLS}, n.cluster_version is distinct from %s as pending,
                                   s.first_seen as story_first, s.last_seen as story_last, s.item_count as story_items
                            from news_items n left join news_stories s on s.id = n.story_id
                            where n.published_at >= %s and n.published_at < %s
                            order by n.published_at, n.id""",
                        (VERSION, start - MAX_GAP, end + MAX_GAP)).fetchall()
    pending = [i for i, r in enumerate(pool) if r["pending"] and start <= r["published_at"] < end]
    if not pending:
        return 0, set()
    docs = []
    for r in pool:
        fam, _ = sc.family_and_tier(r)
        docs.append(make_doc(r["title"], r["source_name"], r["published_at"], fam, own_names(r["company_name"])))
    by_story: dict = defaultdict(list)
    for i, r in enumerate(pool):
        if r["story_id"]:
            by_story[r["story_id"]].append(i)
    joined = [(m[0], x) for m in by_story.values() for x in m[1:]]
    seeds = {m[0]: (pool[m[0]]["story_first"], pool[m[0]]["story_last"], pool[m[0]]["story_items"])
             for m in by_story.values()}
    groups = cluster(docs, joined, seeds)
    touched: set = set()
    want = set(pending)
    for g in groups:
        if not want.intersection(g):
            continue
        olds = sorted({pool[i]["story_id"] for i in g if pool[i]["story_id"]}, key=str)
        if olds:
            firsts = {s: min((pool[i]["published_at"], str(pool[i]["id"])) for i in by_story[s]) for s in olds}
            keep = min(olds, key=lambda s: firsts[s])
            losers = [s for s in olds if s != keep]
            if losers:  # two stories turned out to be one: every item of the others joins the kept one
                merge_stories(conn, keep, losers)
        else:
            keep = uuid.uuid4()
            first = min(g, key=lambda i: (pool[i]["published_at"], str(pool[i]["id"])))
            conn.execute("""insert into news_stories (id, title, first_seen, last_seen) values (%s, %s, %s, %s)""",
                         (keep, pool[first]["title"], pool[first]["published_at"], pool[first]["published_at"]))
        ids = [pool[i]["id"] for i in g if pool[i]["story_id"] != keep]
        if ids:
            conn.execute("update news_items set story_id = %s where id = any(%s)", (keep, ids))
        touched.add(keep)
    done = [pool[i]["id"] for i in pending]
    conn.execute("update news_items set cluster_version = %s, clustered_at = now() where id = any(%s)", (VERSION, done))
    return len(done), touched


def merge_stories(conn, keep, losers: list) -> None:
    """Move the items of the losing stories to keep; their ids (and ids that already pointed to them) become aliases
    of keep, so /v1/news/stories/{old id} still finds the story."""
    conn.execute("update news_items set story_id = %s where story_id = any(%s)", (keep, losers))
    conn.execute("update news_story_aliases set story_id = %s where story_id = any(%s)", (keep, losers))
    conn.execute("""insert into news_story_aliases (old_id, story_id) select x, %s from unnest(%s::uuid[]) x
                    on conflict (old_id) do update set story_id = excluded.story_id, merged_at = now()""", (keep, losers))
    conn.execute("delete from news_stories where id = any(%s)", (losers,))


def score_stories(conn, story_ids) -> int:
    """Recompute the counts and scores of these stories and of all their items."""
    ids = list(story_ids)
    if not ids:
        return 0
    rows = conn.execute(f"select {ITEM_COLS} from news_items n where n.story_id = any(%s)", (ids,)).fetchall()
    members: dict = defaultdict(list)
    for r in rows:
        members[r["story_id"]].append(dict(r))
    with conn.cursor() as cur:
        for sid, items in members.items():
            story, per_item = sc.score_story(items)
            cur.execute(
                """update news_stories set title = %(title)s, lead_item_id = %(lead_item_id)s, first_seen = %(first_seen)s,
                     last_seen = %(last_seen)s, peak = %(peak)s, peak_at = %(peak_at)s, velocity = %(velocity)s,
                     velocity_level = %(velocity_level)s, item_count = %(item_count)s, publisher_count = %(publisher_count)s,
                     company_count = %(company_count)s, phase = %(phase)s, tier = %(tier)s, event_type = %(event_type)s,
                     importance = %(importance)s, credibility = %(credibility)s, score_version = %(score_version)s,
                     rank_score = %(rank_score)s, updated_at = now()
                   where id = %(id)s""", {**story, "id": sid})
            cur.executemany(
                """update news_items set publisher_family = %(publisher_family)s, tier = %(tier)s, event_type = %(event_type)s,
                     importance = %(importance)s, credibility = %(credibility)s, rank_score = %(rank_score)s
                   where id = %(id)s""",
                [{**v, "id": k} for k, v in per_item.items()])
    empty = set(ids) - set(members)
    if empty:
        conn.execute("delete from news_stories where id = any(%s)", (list(empty),))
    return len(members)


def rescore(conn, limit: int = RESCORE_BATCH) -> int:
    """Score up to limit stories whose scores come from another app.news_scoring.score_version(), walking the stories
    in id order from where the last run stopped (news_cluster_state 'rescore'). Returns the stories scored; 0 when
    the pass is complete."""
    ver = sc.score_version()
    st = _state(conn, "rescore")
    if st and st["version"] == ver and st["finished_at"]:
        return 0
    cursor = st["cursor_id"] if st and st["version"] == ver else None
    if not st or st["version"] != ver:
        _set_state(conn, "rescore", ver, restart=True)
    ids = [r["id"] for r in conn.execute(
        """select id from news_stories where (%s::uuid is null or id > %s::uuid) and score_version is distinct from %s
           order by id limit %s""", (cursor, cursor, ver, limit)).fetchall()]
    if not ids:
        _set_state(conn, "rescore", ver, finished=True)
        conn.commit()
        return 0
    score_stories(conn, ids)
    _set_state(conn, "rescore", ver, cursor_id=ids[-1])
    conn.commit()
    return len(ids)


def run(conn, since: date | None = None, max_minutes: float | None = None) -> dict:
    """Cluster and score every pending item; with since, the stories of all items published since then are built again."""
    t0 = time.monotonic()
    if since:
        conn.execute("""update news_items set story_id = null, cluster_version = null
                        where published_at >= %s""", (since,))
        conn.execute("delete from news_stories s where not exists (select 1 from news_items n where n.story_id = s.id)")
        conn.commit()
    totals = {"items": 0, "stories": 0, "chunks": 0}
    for start, end in _chunks(_pending_days(conn, since)):
        if max_minutes and time.monotonic() - t0 > max_minutes * 60:
            totals["out_of_time"] = True
            break
        n, touched = cluster_window(conn, start, end)
        totals["stories"] += score_stories(conn, touched)
        conn.commit()
        totals["items"] += n
        totals["chunks"] += 1
    # stories left without items (their items deleted or moved by a rebuild)
    conn.execute("delete from news_stories s where not exists (select 1 from news_items n where n.story_id = s.id)")
    if not totals.get("out_of_time"):
        _close_recluster(conn)
    conn.commit()
    # scores from an older rule set or publisher table: a slice per run until all stories carry the current version
    totals["rescored"] = 0
    while not (max_minutes and time.monotonic() - t0 > max_minutes * 60):
        n = rescore(conn)
        totals["rescored"] += n
        if not n:
            break
    return totals


# ---------------------------------------------------------------- calibration

def load_pairs(path: Path = PAIRS) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["pairs"]


def calibrate(pairs: list[dict]) -> dict:
    """Cosine of each labelled pair; the gap between the lowest same-story pair the cosine has to carry and the
    highest other-story pair."""
    rows = []
    for p in pairs:
        common = own_names(" ".join(p.get("common", [])))
        a, b = make_doc(p["a"], p.get("source_a"), own=common), make_doc(p["b"], p.get("source_b"), own=common)
        vectorize(a, common), vectorize(b, common)
        a.family, b.family = p.get("family_a", "a"), p.get("family_b", "b")
        ok, cos, rule = same_story(a, b, common)
        rows.append({**p, "cosine": round(cos, 3), "rule": rule, "predicted": ok})
    pos = [r["cosine"] for r in rows if r["same"] and r["rule"] in ("cosine", "no")]
    neg = [r["cosine"] for r in rows if not r["same"] and r["rule"] in ("cosine", "no", "entities")]
    return {"rows": rows, "lowest_same": min(pos) if pos else None, "highest_other": max(neg) if neg else None,
            "threshold": THRESHOLD, "errors": [r for r in rows if r["predicted"] != r["same"]]}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--since", type=date.fromisoformat, help="build the stories of items published since this day again")
    ap.add_argument("--max-minutes", type=float, help="stop after this long (the rest is done next run)")
    ap.add_argument("--calibrate", action="store_true", help="score the labelled headline pairs; no database")
    args = ap.parse_args(argv)
    if args.calibrate:
        out = calibrate(load_pairs())
        for r in sorted(out["rows"], key=lambda r: -r["cosine"]):
            mark = "ok " if r["predicted"] == r["same"] else "ERR"
            print(f"{mark} {'same ' if r['same'] else 'other'} {r['cosine']:.3f} {r['rule']:9} {r['a'][:60]!r} | {r['b'][:60]!r}")
        print(f"threshold {out['threshold']}, lowest same-story cosine {out['lowest_same']}, "
              f"highest other-story cosine {out['highest_other']}, errors {len(out['errors'])} of {len(out['rows'])}")
        return
    from app.db import connect
    with connect() as conn:
        if not conn.execute("select pg_try_advisory_lock(%s) as ok", (LOCK_KEY,)).fetchone()["ok"]:
            print("another clustering run is active; nothing to do")
            return
        totals = run(conn, args.since, args.max_minutes)
        print(f"news stories ({VERSION}): {totals}")


if __name__ == "__main__":
    main()
