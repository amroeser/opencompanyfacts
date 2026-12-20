"""Trend radar, topic method: what companies write about, found from the meaning of their passages, not from single words.

    .venv/bin/python -m app.trends            # rebuild trend_themes / trend_stats / trend_mentions

  1. Text: the management report, outlook, business description and risk sections of each annual report, as passages with
     their multilingual embeddings (filing_chunks.embedding). A German and an English passage on the same subject lie close.
  2. Topics: the passages are grouped by meaning (language-centred embeddings, UMAP, HDBSCAN; every passage then to its
     nearest topic, see `cluster`; spherical k-means when those libraries are missing). A company-year names a topic when
     at least one of its passages belongs to it and lies close to the topic's centre (at least the topic's own lower
     quartile of closeness), so a passage on the edge of a topic does not count.
  3. Names: the phrases that set a topic apart from all others (class-based TF-IDF over the company-years naming it: a
     phrase many companies use in this topic and few use in others), and the sentences nearest its centre, from
     different companies, as context. No word list is written by hand.
  4. Change: the same test as before, per topic: in the panel of companies with a report in a year and the year before,
     who starts naming a topic and who stops, against each company's own rate of taking up and dropping topics (a
     report that grew is not a trend), corrected for over-dispersion, two-sided z-test, Benjamini-Hochberg per scope and
     year. Passages in a whole new chapter (e.g. a first sustainability statement) do not count as starting.
"""
from __future__ import annotations

import math
import re
import time
from collections import Counter, defaultdict

import numpy as np

from app.trends import (
    capitalised_share,
    MIN_COMPANIES, MIN_PANEL, RISK, _accounts_vectors, _corpus, _real, _reference_vectors, _stop_words, beyond_baseline,
    robust_dispersion, comparable, freq_class, grams, lens, pair_rates, qvalues, snippet, z_test, TOKEN,
)

from app.trends.names import signature  # noqa: E402

KEYWORDS = 12          # distinguishing phrases kept per topic
QUOTES = 3             # context sentences shown per topic (distinct companies)
CORE = 0.25            # a passage counts for its topic when at least as close as the topic's lower quartile


PAGE_MARK = re.compile(r"<?!?-{2,}\s*page\s+\d+\s*-{2,}>?", re.I)
# page furniture of filings converted to Markdown: "239 --- ##### Table of Contents" at a page break, the running
# "Table of Contents" link, heading marks, and the empty cells and rules of table rows
PAGE_BREAK = re.compile(r"(?:\b\d{1,4}\s+)?-{3,}\s*(?:#{1,6}\s*)?Table of Contents|\d{0,4}(?:#{1,6}\s*)?Table of Contents", re.I)
TABLE_RESIDUE = re.compile(r"(?:-{3,}\s*\|\s*)+(?:-{3,})?|(?:\|\s*){2,}|#{2,6}\s*")


def clean_quote(s: str) -> str:
    """A quote as a reader sees it: page markers and page furniture of the converted filing removed, spaces joined, and an ellipsis in front
    when the passage starts inside a sentence (lower-case first letter). Pure."""
    s = TABLE_RESIDUE.sub(" ", PAGE_BREAK.sub(" ", PAGE_MARK.sub(" ", s)))
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^…\s+", "…", s)
    if s and s[0].islower():
        s = "…" + s
    return s


def kmeans(x: np.ndarray, k: int, iters: int = 20, seed: int = 0, block: int = 20000, log=None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Spherical k-means on unit vectors: (topic of each row, cosine to its centre, centres). k-means++ start on a sample.
    Pure (seeded)."""
    rng = np.random.default_rng(seed)
    n = len(x)
    s = x[rng.choice(n, min(n, 30000), replace=False)]
    cent = [s[rng.integers(len(s))]]
    d = 1 - s @ cent[0]
    for _ in range(k - 1):
        p = np.maximum(d, 0) ** 2
        c = s[rng.choice(len(s), p=p / p.sum())] if p.sum() > 0 else s[rng.integers(len(s))]
        cent.append(c)
        d = np.minimum(d, 1 - s @ c)
    c = np.stack(cent).astype(np.float32)
    assign = np.zeros(n, dtype=np.int64)
    sim = np.zeros(n, dtype=np.float32)
    for it in range(iters):
        for i in range(0, n, block):
            m = x[i:i + block] @ c.T
            assign[i:i + block] = m.argmax(axis=1)
            sim[i:i + block] = m.max(axis=1)
        sums = np.zeros_like(c)
        np.add.at(sums, assign, x)
        cnt = np.bincount(assign, minlength=k)
        empty = np.where(cnt == 0)[0]
        if len(empty):                               # an empty topic restarts at the passages farthest from any centre
            far = np.argsort(sim)[:len(empty)]
            sums[empty] = x[far]
        new = sums / np.maximum(np.linalg.norm(sums, axis=1, keepdims=True), 1e-9)
        shift = float(np.abs(new - c).max())
        c = new.astype(np.float32)
        if log and it % 5 == 0:
            log(f"  k-means {it}: mean cosine {sim.mean():.3f}")
        if shift < 1e-4:
            break
    for i in range(0, n, block):
        m = x[i:i + block] @ c.T
        assign[i:i + block] = m.argmax(axis=1)
        sim[i:i + block] = m.max(axis=1)
    return assign, sim, c


def distinguishing(counts: dict[int, Counter], docs: Counter, k: int, top: int = KEYWORDS) -> dict[int, list[tuple[int, float]]]:
    """Class-based TF-IDF: per topic, the phrases (hashes) named by many of its company-years and in few other topics
    (idf = log(topics / topics naming it), so a word every topic uses, like "page" or "sowie", scores nothing).
    counts[topic][phrase] = company-years of the topic naming it; docs[topic] = company-years naming the topic. Pure."""
    spread = Counter()
    for cnt in counts.values():
        for h, n in cnt.items():
            if n >= 2:
                spread[h] += 1
    out = {}
    for t, cnt in counts.items():
        scored = [(h, (n / max(docs[t], 1)) * math.log(k / spread[h]))
                  for h, n in cnt.items() if n >= 3 and spread[h] and spread[h] < k]
        scored.sort(key=lambda x: -x[1])
        out[t] = scored[:top * 3]
    return out


def tidy(phrases: list[tuple[str, float]], top: int = KEYWORDS) -> list[str]:
    """Drop a phrase that is part of a better-ranked one, and one-word phrases when longer ones say it. Pure."""
    kept: list[str] = []
    for p, _ in phrases:
        low = p.lower()
        if any(low in k.lower() or k.lower() in low for k in kept):
            continue
        kept.append(p)
        if len(kept) == top:
            break
    return kept


def company_words(names: list[str], texts: list[str] = ()) -> tuple[frozenset[str], frozenset[str]]:
    """What marks a key phrase as a company's name, from the company names themselves: (brands, legal forms). A brand
    is the first word (3 letters or more) of a name that begins at most three names ("krones", "volkswagen") and that the report texts, when
    given, write with a capital at least 95 % of the time (so "control" or "international", which begin a name or two
    but are ordinary words, are no brands). A legal form is a word that ends at least 1 % of all names ("ag", "inc").
    Pure."""
    from collections import Counter
    words = [re.findall(r"[\w&.-]+", n.lower()) for n in names]
    words = [w for w in words if w]
    first = Counter(w[0] for w in words)
    last = Counter(w[-1].strip(".") for w in words if len(w) > 1)
    brands = {w for w, c in first.items() if c <= 3 and len(w) >= 3}
    if texts:
        seen: dict[str, Counter] = {}
        for t in texts:
            for x in re.findall(r"[\w&.-]+", t):
                lw = x.lower()
                if lw in brands:
                    seen.setdefault(lw, Counter())[x] += 1
        brands = {w for w in brands if w not in seen or capitalised_share(seen[w]) >= 0.95}
    forms = frozenset(w for w, c in last.items() if c >= 0.01 * len(words))
    return frozenset(brands), forms


def names_company(k: str, firms: tuple[frozenset[str], frozenset[str]]) -> bool:
    """The phrase names a company: it holds a brand written with a capital ("Bietet LPKF", "TUI Group") or ends in a
    legal form ("Krones AG"). Pure."""
    brands, forms = firms
    raw = re.findall(r"[\w&.-]+", k)
    w = [x.lower() for x in raw]
    return bool(w) and (any(lw in brands and x[:1].isupper() for x, lw in zip(raw, w))
                        or (len(w) > 1 and w[-1].strip(".") in forms))


def label_of(keywords: list[str], firms: tuple[frozenset[str], frozenset[str]] = (frozenset(), frozenset()),
             german: bool = False) -> str:
    """The topic's name, from its first five key phrases. Not a name: a code with digits ("S1-9"), a company's name
    (see names_company), a fragment with a comma, and in a German topic a single word in lower case, which in German
    is a verb or an adjective ("dürfte", "strategische"). Of the rest, the best phrase of two or more words among the
    first three, else the best. Falls back step by step when nothing passes. Pure."""
    cands = keywords[:5]
    for keep in (lambda k: not names_company(k, firms) and "," not in k and (not german or " " in k or k[:1].isupper()),
                 lambda k: not names_company(k, firms) and "," not in k,
                 lambda k: True):
        plain = [k for k in cands if keep(k) and not any(ch.isdigit() for ch in k)] or [k for k in cands if keep(k)]
        if plain:
            break
    plain = plain or keywords
    for k in plain[:3]:
        if " " in k:
            return k[:1].upper() + k[1:]
    return (plain[0][:1].upper() + plain[0][1:]) if plain else "—"


MIN_TOPIC = 30          # HDBSCAN: the smallest group of passages that makes a topic


def language_centred(x: np.ndarray, langs: np.ndarray) -> np.ndarray:
    """Each language's mean vector subtracted, then unit length again: what all German (or all English) passages share
    is the language, not a subject, and would otherwise pull them together. Pure."""
    out = x.copy()
    for lg in np.unique(langs):
        m = langs == lg
        if m.sum() >= 100:
            out[m] -= x[m].mean(axis=0)
        else:
            out[m] -= x.mean(axis=0)
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)


def nearest(x: np.ndarray, labels: np.ndarray, block: int = 20000) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Centres of the labelled groups (unit mean of their members) and every row assigned to its nearest centre, the
    rows HDBSCAN left out (label -1) included: (topic, cosine to it, centres). Pure."""
    ids = np.unique(labels[labels >= 0])
    remap = {int(t): i for i, t in enumerate(ids)}
    lab = np.array([remap.get(int(t), -1) for t in labels])
    cent = np.zeros((len(ids), x.shape[1]), dtype=np.float32)
    np.add.at(cent, lab[lab >= 0], x[lab >= 0])
    cent /= np.maximum(np.linalg.norm(cent, axis=1, keepdims=True), 1e-9)
    assign = np.zeros(len(x), dtype=np.int64)
    sim = np.zeros(len(x), dtype=np.float32)
    for i in range(0, len(x), block):
        m = x[i:i + block] @ cent.T
        assign[i:i + block] = m.argmax(axis=1)
        sim[i:i + block] = m.max(axis=1)
    return assign, sim, cent


def cluster(x: np.ndarray, langs: np.ndarray, log=print) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Topics by meaning, the BERTopic way: language-centred embeddings, UMAP to 5 dimensions, HDBSCAN (groups of at
    least MIN_TOPIC passages), every passage then to its nearest topic centre. Chosen by measurement over k-means
    (bench 2026-12-05: the same topics in two runs ARI 0.89 vs 0.47; keyword coherence NPMI 0.41 vs 0.37; diversity 0.70
    vs 0.59). The centres returned are in the original embedding space (for the lens and for matching headlines and
    papers); closeness for the core rule is measured in the centred space the topics were found in. Without umap-learn
    and hdbscan installed: spherical k-means."""
    xc = language_centred(x, langs)
    try:
        import warnings

        import hdbscan
        import umap
    except ImportError:
        log("UMAP/HDBSCAN not installed: k-means")
        return kmeans(xc, max(20, int(math.sqrt(len(x)))), log=log)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        u = umap.UMAP(n_neighbors=15, n_components=5, min_dist=0.0, metric="cosine", low_memory=True,
                      random_state=42).fit_transform(xc)
    log("  UMAP done")
    labels = hdbscan.HDBSCAN(min_cluster_size=MIN_TOPIC, cluster_selection_method="eom", core_dist_n_jobs=4).fit_predict(u)
    log(f"  HDBSCAN: {len(set(labels.tolist()) - {-1})} topics, {float((labels < 0).mean()):.0%} of passages outside any")
    assign, sim, _ = nearest(xc, labels)
    cent = np.zeros((int(assign.max()) + 1, x.shape[1]), dtype=np.float32)
    np.add.at(cent, assign, x)
    cent /= np.maximum(np.linalg.norm(cent, axis=1, keepdims=True), 1e-9)
    return assign, sim, cent


def megatrends(cent: np.ndarray, live: np.ndarray) -> np.ndarray:
    """Megatrend of each topic: Ward clustering of the live topics' centres into sqrt(topics) groups (-1 for topics not
    live). Pure."""
    from scipy.cluster.hierarchy import fcluster, linkage
    ids = np.where(live)[0]
    out = np.full(len(cent), -1, dtype=np.int64)
    if len(ids) < 4:
        out[ids] = 0
        return out
    z = linkage(cent[ids].astype(np.float64), method="ward")
    out[ids] = fcluster(z, t=max(2, round(math.sqrt(len(ids)))), criterion="maxclust") - 1
    return out


def build(conn, log=print) -> dict:
    t0 = time.time()
    corpus = _corpus(conn, keep_vectors=True)
    keys = sorted(corpus)
    index = {k: i for i, k in enumerate(keys)}
    log(f"corpus: {len(keys)} company-years, {sum(len(v) for v in corpus.values())} passages ({time.time() - t0:.0f} s)")
    if not keys:
        return {"themes": 0}

    rows = [(ki, c) for ki, k in enumerate(keys) for c in corpus[k]]
    x = np.stack([c[8] for _, c in rows]).astype(np.float32)
    x /= np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9)
    ok = np.linalg.norm(x, axis=1) > 0.5
    langs = np.array([c[6] or "" for _, c in rows])
    assign, sim, cent = cluster(x, langs, log)
    k = len(cent)
    log(f"topics: {k} from {len(rows)} passages ({time.time() - t0:.0f} s)")
    floor = np.array([np.quantile(sim[assign == t], CORE) if (assign == t).any() else 1.0 for t in range(k)])
    core = ok & (sim >= floor[assign])

    # which company-years name which topic (all passages / outside new chapters), the best passage of each
    named: list[set] = [set() for _ in keys]
    named_old: list[set] = [set() for _ in keys]
    by_section: list[dict] = [defaultdict(lambda: (set(), set())) for _ in keys]   # section -> (all, outside new chapters)
    sections_of: list[set] = [set() for _ in keys]
    best: dict[tuple[int, int], int] = {}             # (topic, company-year) -> row of its closest passage
    npass: Counter = Counter()
    nrisk: Counter = Counter()
    for r, (ki, c) in enumerate(rows):
        sections_of[ki].add(c[4])
        if not core[r]:
            continue
        t = int(assign[r])
        named[ki].add(t)
        by_section[ki][c[4]][0].add(t)
        if not c[7]:
            named_old[ki].add(t)
            by_section[ki][c[4]][1].add(t)
        npass[(t, ki)] += 1
        if c[4] == RISK:
            nrisk[(t, ki)] += 1
        if (t, ki) not in best or sim[r] > sim[best[(t, ki)]]:
            best[(t, ki)] = r
    # distinct companies, not company-years: one company's own boilerplate over five years is not a topic of a radar
    firms_of: list[set] = [set() for _ in range(k)]
    for ki, ts in enumerate(named):
        for t in ts:
            firms_of[t].add(keys[ki][0])
    df = np.array([len(f) for f in firms_of], dtype=np.int64)
    live = df >= MIN_COMPANIES
    log(f"topics named by >= {MIN_COMPANIES} companies: {int(live.sum())} ({time.time() - t0:.0f} s)")

    # names: distinguishing phrases per topic over its core passages
    words = Counter()
    for _, c in rows[:: max(1, len(rows) // 20000)]:
        words.update({m.group().lower() for m in TOKEN.finditer(c[5])})
    stop = _stop_words(conn, [w for w, n in words.items() if n >= 20])
    counts: dict[int, Counter] = defaultdict(Counter)
    docs: Counter = Counter()
    for (t, _ki), r in best.items():                  # the closest passage of each company-year: on the topic, and light
        if live[t]:
            counts[t].update({hash(g) for g in grams(rows[r][1][5], stop)})
            docs[t] += 1
    top = distinguishing(counts, docs, k)
    mega = megatrends(cent, live)
    m_counts: dict[int, Counter] = defaultdict(Counter)
    m_docs: Counter = Counter()
    for t, cnt in counts.items():
        if mega[t] >= 0:
            m_counts[int(mega[t])].update(cnt)
            m_docs[int(mega[t])] += docs[t]
    m_top = distinguishing(m_counts, m_docs, int(mega.max()) + 1)
    del counts, m_counts
    want = {h for v in top.values() for h, _ in v} | {h for v in m_top.values() for h, _ in v}
    forms: dict[int, Counter] = defaultdict(Counter)
    for (t, _ki), r in best.items():
        if live[t]:
            c = rows[r][1]
            for g, a, b in grams(c[5], stop, spans=True):
                h = hash(g)
                if h in want:
                    forms[h][c[5][a:b]] += 1
    keywords = {t: tidy([(forms[h].most_common(1)[0][0], s) for h, s in v if forms[h]]) for t, v in top.items()}
    m_keywords = {m: tidy([(forms[h].most_common(1)[0][0], s) for h, s in v if forms[h]]) for m, v in m_top.items()}
    log(f"megatrends: {len(m_keywords)} over {int(live.sum())} topics")
    log(f"names ({time.time() - t0:.0f} s)")

    # lens: nearer regulatory texts or business news
    lens_of: dict[int, tuple] = {}
    try:
        reg_v, news_v = _reference_vectors(conn, log)
        ids = [t for t in range(k) if live[t]]
        rs, ns = lens(cent[ids], reg_v, news_v)
        acc_v = _accounts_vectors(conn, log)
        acs, _ = lens(cent[ids], acc_v, news_v[:0])
        # nearest of the three: rules and reporting, the business (news), or the language of the accounts. Each closeness
        # is standardised over the topics first: report passages lie closer to accounts passages than to headlines in
        # general, so raw values would put nearly every topic into the accounts
        def z(x):
            return (x - x.mean()) / (x.std() or 1.0)
        zr, zn, za = z(rs), z(ns), z(acs)
        lens_of = {t: (("reporting", "business", "accounts")[int(np.argmax([zr[i], zn[i], za[i]]))], float(rs[i]), float(ns[i]))
                   for i, t in enumerate(ids)}
        log(f"lens: {Counter(v[0] for v in lens_of.values())}")
    except Exception as e:  # noqa: BLE001
        log(f"lens unavailable ({e.__class__.__name__}: {str(e)[:120]})")

    # change per scope and year, all topics at once
    company = {r["id"]: r for r in conn.execute(
        "select id::text id, oics_code from companies where id = any(%s::uuid[])", (list({c for c, _ in keys}),)).fetchall()}

    def scopes_of(cid):
        code = (company.get(cid) or {}).get("oics_code") or ""
        return ["all"] + ([code[:2]] if len(code) >= 2 else []) + ([code[:5]] if len(code) >= 5 else [])
    bins = np.minimum(freq_class(df), int(freq_class(np.array([df.max()]))[0]))
    size = np.bincount(bins)
    # each company against its own report of the year before, on the sections found in both years only: a risk section
    # recognised this year and missed last year would otherwise read as every risk topic newly taken up
    def arr(xs):
        return np.array(sorted(xs), dtype=np.int64)
    pairs0 = [(index[(c, y)], index[(c, y - 1)]) for c, y in keys if (c, y - 1) in index]
    p_old, p_all, p_prev = [], [], []
    for a, b in pairs0:
        common = sections_of[a] & sections_of[b]
        p_all.append(arr(set().union(*(by_section[a][x][0] for x in common if x in by_section[a]))))
        p_old.append(arr(set().union(*(by_section[a][x][1] for x in common if x in by_section[a]))))
        p_prev.append(arr(set().union(*(by_section[b][x][0] for x in common if x in by_section[b]))))
    ratio = np.array([max(len(p_all[j]), 1) / max(len(p_prev[j]), 1) for j in range(len(pairs0))])
    same = comparable(ratio) if len(ratio) else np.zeros(0, dtype=bool)
    log(f"pairs: {len(pairs0)}, comparable: {int(same.sum())}")
    J = len(pairs0)
    seq_old = p_old + [np.zeros(0, dtype=np.int64)] * J       # pair j: this year at j, the year before at J + j
    seq_all = p_all + p_prev
    pairs_all = [(j, J + j) for j in range(J) if same[j]]
    year_of = {j: keys[pairs0[j][0]][1] for j in range(J)}
    company_of = {j: keys[pairs0[j][0]][0] for j in range(J)}
    rates = {(j, J + j): pair_rates(p_old[j], p_prev[j], bins, size, p_all[j]) for j, _ in pairs_all}
    base: Counter = Counter()
    present: Counter = Counter()           # (topic, scope, year) -> company-years naming it
    passages: Counter = Counter()
    risk: Counter = Counter()
    for ki, (c, y) in enumerate(keys):
        for s in scopes_of(c):
            base[(s, y)] += 1
            for t in named[ki]:
                present[(t, s, y)] += 1
                passages[(t, s, y)] += npass[(t, ki)]
                risk[(t, s, y)] += nrisk[(t, ki)]
    panels: dict[tuple[str, int], list] = defaultdict(list)
    for j, jb in pairs_all:
        for s in scopes_of(company_of[j]):
            panels[(s, year_of[j])].append((j, jb))
    change: dict[tuple[str, int], tuple] = {}
    disp_year: dict[int, np.ndarray] = {}
    group = lambda s: len(s) > 3                          # noqa: E731  (an OICS group code, e.g. "CE.EG")
    for (s, y), pp in sorted(panels.items(), key=lambda kv: group(kv[0][0])):
        if len(pp) < MIN_PANEL:
            continue
        gained, lost, exp, var = beyond_baseline(pp, seq_old, rates, bins, size, k, seq_all)
        net = gained - lost
        moved = (gained + lost) > 0
        if not group(s):                                 # all companies and sectors: their own over-dispersion
            phi = robust_dispersion(net, exp, var, bins, moved & live)
            disp_year[y] = np.maximum(disp_year.get(y, phi), phi)
        else:                                             # a group is small: the year's largest
            phi = disp_year.get(y, np.ones(k))
        var = var * phi
        p = np.ones(k)
        p[moved] = z_test(net[moved], exp[moved], var[moved])
        before = np.bincount(np.concatenate([seq_all[b] for _, b in pp]), minlength=k)
        # now = before + started - stopped: a company naming a topic only in a whole new chapter is not counted (see
        # new_chapters), so the three numbers shown always add up
        now_n = before + gained - lost
        change[(s, y)] = (len(pp), gained, lost, exp, p, before, now_n)

    stat_rows: dict[int, list] = defaultdict(list)
    for (t, s, y), n in present.items():
        if not live[t]:
            continue
        ch = change.get((s, y))
        if ch:
            panel, g, l_, e, p, bf, nw = ch
            row = [s, y, n, base[(s, y)], panel, int(g[t]), int(l_[t]), float(p[t]) if (g[t] + l_[t]) else None,
                   risk[(t, s, y)] / passages[(t, s, y)] if passages[(t, s, y)] else None, float(e[t]), int(bf[t]), int(nw[t])]
        else:
            row = [s, y, n, base[(s, y)], None, None, None, None,
                   risk[(t, s, y)] / passages[(t, s, y)] if passages[(t, s, y)] else None, None, None, None]
        stat_rows[t].append(row)
    family: dict[tuple[str, int], list] = defaultdict(list)
    for rs_ in stat_rows.values():
        for r in rs_:
            r.append(None)
            if r[7] is not None:
                family[(r[0], r[1])].append(r)
    for fam in family.values():
        for r, q in zip(fam, qvalues([r[7] for r in fam])):
            r[12] = q

    firms = company_words([r["name"] for r in conn.execute("select name from companies where name is not null")],
                          [c[5] for _, c in rows[::5]])
    with conn.cursor() as cur:
        cur.execute("delete from trend_themes")
        cur.execute("delete from trend_megatrends")
        cur.executemany("insert into trend_megatrends (id, label, phrases, signature) values (%s, %s, %s, %s)",
                        [(m, label_of(kw, firms, german=True), kw, signature(kw)) for m, kw in m_keywords.items() if kw])  # a megatrend is never named by a lone lower-case word
        for t in range(k):
            if not live[t] or not keywords.get(t):
                continue
            kw = keywords[t]
            langs = sorted({rows[best[(t, ki)]][1][6] for ki in range(len(keys)) if (t, ki) in best and rows[best[(t, ki)]][1][6]})
            ln = lens_of.get(t)
            tid = cur.execute("""insert into trend_themes (label, phrases, languages, lens, reg_score, news_score, signature, centroid, parent)
                                 values (%s, %s, %s, %s, %s, %s, %s, %s, %s) returning id""",
                              (label_of(kw, firms, german=langs == ["de"]), kw, langs, ln[0] if ln else None, ln[1] if ln else None,
                               ln[2] if ln else None, signature(kw), [round(float(v), 6) for v in cent[t]],
                               int(mega[t]) if mega[t] >= 0 and m_keywords.get(int(mega[t])) else None)).fetchone()["id"]
            cur.executemany("""insert into trend_stats (theme_id, scope, year, companies, base, panel, gained, lost, p_value, risk_share, expected, panel_before, panel_now, q_value)
                               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", [(tid, *(_real(v) for v in r)) for r in stat_rows[t]])
            ments = []
            low = [w.lower() for w in kw]
            for ki in range(len(keys)):
                r = best.get((t, ki))
                if r is None:
                    continue
                _, c = rows[r]
                text = c[5].replace("\n", " ")       # PDF lines break inside sentences; same length, offsets hold
                hit = next(((text.lower().find(w), w) for w in low if text.lower().find(w) >= 0), None)
                if hit:
                    sn, off = snippet(text, hit[0], hit[0] + len(hit[1]))
                    phrase = text[hit[0]:hit[0] + len(hit[1])]
                else:
                    sn, off = snippet(text, 0, 0)
                    phrase = None
                sn = clean_quote(sn)
                ments.append((tid, keys[ki][0], keys[ki][1], c[1], c[0], c[3], c[2] + off, phrase, c[4], sn,
                              npass[(t, ki)], float(sim[r])))
            cur.executemany("""insert into trend_mentions (theme_id, company_id, year, filing_id, chunk_id, page, at, phrase, section, snippet, passages, closeness)
                               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", ments)
    conn.commit()
    out = {"company_years": len(keys), "passages": len(rows), "topics": k, "themes": int(live.sum()), "seconds": round(time.time() - t0)}
    log(out)
    # names kept from earlier runs give their topics' lens again; a configured AI names new topics here, the local model
    # in its own job (trend_names), which takes hours on a CPU
    from app.trends.names import _lens, name_topics
    from app.trends.window import build as window
    window(conn, log)
    _lens(conn)
    conn.commit()
    name_topics(conn, log, local=False)
    return out
