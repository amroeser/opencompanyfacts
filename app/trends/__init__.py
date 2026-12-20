"""Trend radar: themes that more companies name in their annual reports than a year before, per industry, each count
linked to the passages it counts.

    .venv/bin/python -m app.trends            # rebuild trend_themes / trend_stats / trend_mentions

Method (no word list is written by hand):
  1. Text: the management report, outlook, business description and risk sections of each annual report
     (filing_sections.std_key), one set of passages per company and fiscal year (all languages of that report together).
  2. Phrases: every run of one to three words inside a sentence that neither starts nor ends with a function word.
     Function words are those PostgreSQL's own snowball dictionaries drop as stop words (ts_lexize returns {}).
  3. Change: for the companies with an annual report in a year and the year before (the panel, so that a change in
     coverage is never read as a trend), count who names a phrase now and did not before (gained) and the reverse (lost).
     A phrase is a candidate when gained - lost >= MIN_NET and a two-sided sign test of gained against lost gives
     p < ALPHA, in all companies or in one sector.
  4. Themes: candidates that are one phrase inside another and name nearly the same companies, that name nearly the
     same companies at all, or that mean the same in another language (multilingual embeddings), become one theme.
  5. Numbers per theme, scope (all, OICS sector, OICS group) and year, and for each company and year the first passage
     that names the theme (page and character offset, for the link into the report).
"""
from __future__ import annotations

import math
import re
import sys
import time
from collections import Counter, defaultdict

import numpy as np

SECTIONS = ("mdna", "outlook", "business", "risk_factors")   # where a company says what moves it (std_key of filing_sections)
RISK = "risk_factors"
MAX_N = 3                 # words per phrase
MIN_COMPANIES = 5         # a phrase named by fewer companies over all years is noise for a radar
MIN_NET = 3               # gained - lost: at least three more companies than a year before
MIN_NET_SHARE = 0.03      # ... and at least 3 % of the panel
ALPHA = 0.05
WATCH_Q = 0.25            # a watchlist candidate: rising, not significant, but false discovery rate below 25 % (else noise)
MIN_PANEL = 8             # a scope's year-on-year change is computed only when at least this many companies are in both years
LATE_PANEL = 0.5          # a year whose panel is below half the scope's largest is still being reported: not the default year
SAME_COMPANIES = 0.8      # a phrase inside another one is the same theme when the longer one covers this share of its companies
JACCARD = 0.75            # two phrases naming nearly the same companies are one theme
COSINE = 0.86             # two phrases that mean the same (also across languages) are one theme
NOVEL = 0.85              # a passage with no passage at least this close in the year before is new text
NEW_CHAPTER = 10          # this many new passages in a row are a new chapter (e.g. a first sustainability statement)
CAPITALISED = 0.6         # a single word is a theme only when written with a capital this often (a name or a term)

TOKEN = re.compile(r"[^\W\d_](?:[\w\-’']*[^\W_])?")
BREAK = re.compile(r"[.!?;:•|\n\r\t()\[\]{}\"“”„]")


def grams(text: str, stop: frozenset[str], spans: bool = False):
    """Phrases of one to MAX_N words that do not cross a sentence or list break and neither start nor end with a stop
    word. Yields the lower-case phrase, or (phrase, start, end) with spans=True. Pure."""
    run: list[tuple[str, int, int]] = []
    last = 0
    for m in TOKEN.finditer(text):
        if run and BREAK.search(text, last, m.start()):
            yield from _from_run(run, stop, spans)
            run = []
        run.append((m.group().lower(), m.start(), m.end()))
        last = m.end()
    yield from _from_run(run, stop, spans)


def _from_run(run, stop, spans):
    words = [w for w, _, _ in run]
    for i, w in enumerate(words):
        if w in stop or len(w) < 2:
            continue
        for n in range(1, MAX_N + 1):
            j = i + n
            if j > len(words):
                break
            end = words[j - 1]
            if end in stop or len(end) < 2:
                continue
            key = w if n == 1 else " ".join(words[i:j])
            yield (key, run[i][1], run[j - 1][2]) if spans else key


def sign_test(gained: int, lost: int) -> float:
    """Two-sided exact sign test: probability of a split at least this uneven if naming and dropping were equally
    likely. Pure."""
    n = gained + lost
    if n == 0:
        return 1.0
    k = min(gained, lost)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def snippet(text: str, start: int, end: int, width: int = 360) -> tuple[str, int]:
    """The sentence around text[start:end], at most `width` characters, and the offset of its first character. Pure."""
    a = max(text.rfind(c, 0, start) for c in ".!?\n") + 1
    b = min((i for i in (text.find(c, end) for c in ".!?\n") if i != -1), default=len(text))
    b = min(len(text), b + 1)
    while a < start and text[a].isspace():
        a += 1
    s0, s1 = a, b
    if b - a > width:              # keep the phrase in view: centre the window on it, cut at whole words
        mid = (start + end) // 2
        a = max(a, mid - width // 2)
        b = min(b, a + width)
        if a > s0:
            sp = text.find(" ", a, start)
            a = sp + 1 if sp != -1 else a
        if b < s1:
            sp = text.rfind(" ", end, b)
            b = sp if sp != -1 else b
    while a < start and text[a].isspace():
        a += 1
    out = text[a:b].strip()
    return ("…" if a > s0 else "") + out + ("…" if b < s1 else ""), a


def themes(phrases: list[str], companies: list[set], vectors: np.ndarray | None) -> list[list[int]]:
    """Group candidate phrases (indices) into themes; see the module docstring, step 4. Pure."""
    n = len(phrases)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def join(i, j):
        a, b = find(i), find(j)
        if a != b:
            parent[max(a, b)] = min(a, b)
    at = {p: i for i, p in enumerate(phrases)}
    for j, p in enumerate(phrases):                     # a phrase inside a longer one that names nearly the same companies
        w = p.split()
        for a in range(len(w)):
            for b in range(a + 1, len(w) + 1):
                i = at.get(" ".join(w[a:b])) if b - a < len(w) else None
                if i is not None and companies[i] and len(companies[i] & companies[j]) >= SAME_COMPANIES * len(companies[i]):
                    join(i, j)
    if n > 1:
        cols = {k: c for c, k in enumerate(sorted(set().union(*companies)))}
        m = np.zeros((n, max(1, len(cols))), dtype=np.float32)
        for i, cs in enumerate(companies):
            m[i, [cols[k] for k in cs]] = 1
        size = m.sum(1)
        for s in range(0, n, 2048):                     # nearly the same companies (blocks keep the memory small)
            inter = m[s:s + 2048] @ m.T
            jac = inter / np.maximum(size[s:s + 2048, None] + size[None, :] - inter, 1)
            for i, j in zip(*np.nonzero(jac >= JACCARD)):
                if s + i < j:
                    join(int(s + i), int(j))
        if vectors is not None:                         # the same meaning, also across languages
            for s in range(0, n, 2048):
                sim = vectors[s:s + 2048] @ vectors.T
                for i, j in zip(*np.nonzero(sim >= COSINE)):
                    if s + i < j:
                        join(int(s + i), int(j))
    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)
    return list(groups.values())


def fdr(p: np.ndarray, q: float = ALPHA) -> np.ndarray:
    """Benjamini-Hochberg: which of many tests stay significant at false discovery rate q. Pure."""
    if not len(p):
        return np.zeros(0, dtype=bool)
    order = np.argsort(p)
    ok = p[order] <= q * np.arange(1, len(p) + 1) / len(p)
    keep = np.zeros(len(p), dtype=bool)
    if ok.any():
        keep[order[: np.nonzero(ok)[0].max() + 1]] = True
    return keep


def qvalues(p: list[float]) -> list[float]:
    """Benjamini-Hochberg adjusted p-values (q): the false discovery rate at which each test would still count. Pure."""
    m = len(p)
    order = sorted(range(m), key=lambda i: p[i])
    q = [1.0] * m
    best = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        best = min(best, p[i] * m / rank)
        q[i] = min(1.0, best)
    return q


def sign_tests(gained: np.ndarray, lost: np.ndarray) -> np.ndarray:
    """Vectorised two-sided sign test. Pure."""
    from scipy.stats import binom
    n = gained + lost
    return np.minimum(1.0, 2 * binom.cdf(np.minimum(gained, lost), n, 0.5))


def new_chapters(now_vecs: np.ndarray, prev_vecs: np.ndarray, filings: list) -> list[bool]:
    """Which passages of this year's report belong to a whole new chapter: runs of at least NEW_CHAPTER passages in a row
    (same filing) none of which has a close counterpart (cosine >= NOVEL) in the company's report of the year before.
    A new chapter shows a change in what must be reported; words in it are not counted as newly named. A new paragraph
    in a chapter that was there before still counts. Pure."""
    n = len(now_vecs)
    if not n or not len(prev_vecs):
        return [False] * n
    novel = (now_vecs @ prev_vecs.T).max(axis=1) < NOVEL
    flags = [False] * n
    i = 0
    while i < n:
        if not novel[i]:
            i += 1
            continue
        j = i
        while j < n and novel[j] and filings[j] == filings[i]:
            j += 1
        if j - i >= NEW_CHAPTER:
            flags[i:j] = [True] * (j - i)
        i = j
    return flags


def capitalised_share(forms: Counter) -> float:
    """Share of the occurrences written with a capital first letter. Pure."""
    total = sum(forms.values())
    return sum(n for f, n in forms.items() if f[:1].isupper()) / total if total else 0.0


def pair_rates(now: np.ndarray, prev: np.ndarray, bins: np.ndarray, size: np.ndarray, now_all: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """How readily one company's report took up and dropped phrases between two years, per frequency class: (share of the
    phrases of a class it did not name before that it names now, share of those it named that it no longer names). A
    report that grew a whole new chapter takes up many words of every class; a trend has to beat that. Pure.
    now, prev: sorted indices of the phrases named; bins: class of each phrase; size: phrases per class. now_all: the
    phrases of the whole report this year when `now` leaves new chapters out (taking up counts outside them only,
    dropping counts against the whole report)."""
    now_all = now if now_all is None else now_all
    nb = len(size)
    had = np.bincount(bins[prev], minlength=nb)
    up = np.bincount(bins[np.setdiff1d(now, prev, assume_unique=True)], minlength=nb)
    down = np.bincount(bins[np.setdiff1d(prev, now_all, assume_unique=True)], minlength=nb)
    return up / np.maximum(size - had, 1), down / np.maximum(had, 1)


def beyond_baseline(pairs, idx, rates, bins, size, n: int, idx_all=None):
    """For every phrase over the company pairs of a panel: (gained, lost, expected net, variance of the net) where the
    expectation comes from each company's own take-up and drop rates (pair_rates) for the phrase's frequency class. Pure."""
    gained = np.zeros(n)
    lost = np.zeros(n)
    sg = np.zeros(n)
    vg_own = np.zeros(n)
    el = np.zeros(n)
    vl = np.zeros(n)
    g_all = np.zeros(len(size))
    vg_all = np.zeros(len(size))
    for a, b in pairs:
        # this year: outside new chapters for taking up, the whole report for dropping; the year before: the whole report
        now = idx[a]
        prev = idx[b] if idx_all is None else idx_all[b]
        now_all = now if idx_all is None else idx_all[a]
        g, l = rates[(a, b)]
        g_all += g
        vg_all += g * (1 - g)
        bp = bins[prev]
        sg[prev] += g[bp]
        vg_own[prev] += (g * (1 - g))[bp]
        el[prev] += l[bp]
        vl[prev] += (l * (1 - l))[bp]
        gained[np.setdiff1d(now, prev, assume_unique=True)] += 1
        lost[np.setdiff1d(prev, now_all, assume_unique=True)] += 1
    eg = g_all[bins] - sg                 # expected take-up among the companies that did not name it before
    var = (vg_all[bins] - vg_own) + vl
    return gained, lost, eg - el, var


def z_test(net, expected, var) -> np.ndarray:
    """Two-sided p of the net change against its expectation (normal approximation of the sum of the companies'
    Bernoulli draws). Pure."""
    from scipy.stats import norm
    z = (np.asarray(net, dtype=float) - expected) / np.sqrt(np.maximum(var, 1e-9))
    return np.minimum(1.0, 2 * norm.sf(np.abs(z)))


def robust_dispersion(net, expected, var, bins, mask) -> np.ndarray:
    """Like dispersion(), but from the median squared residual of each frequency class (divided by 0.455, the median of
    chi-square with one degree of freedom), so that a year in which many topics really move (a wave of new reporting
    rules) does not hide them all by inflating the spread. At least 1. Pure."""
    nb = int(bins.max()) + 1
    r2 = (net - expected) ** 2 / np.maximum(var, 1e-9)
    phi = np.ones(nb)
    for b in range(nb):
        m = mask & (bins == b)
        if m.sum() >= 5:
            phi[b] = max(1.0, float(np.median(r2[m])) / 0.455)
    return phi[bins]


def comparable(ratios: np.ndarray) -> np.ndarray:
    """Which year pairs of one company compare like with like: the ratio of topics named this year to the year before
    inside Tukey's fences of the log ratio over all pairs. A report whose counted sections doubled or halved was read
    differently (sections found, pages scanned), and its changes would be read as trends. Pure."""
    lr = np.log(np.maximum(ratios, 1e-9))
    q1, q3 = np.quantile(lr, [0.25, 0.75])
    return (lr >= q1 - 1.5 * (q3 - q1)) & (lr <= q3 + 1.5 * (q3 - q1))


def dispersion(net, expected, var, bins, mask) -> np.ndarray:
    """Per phrase, the factor by which the observed spread of net changes in its frequency class exceeds the binomial
    model's (quasi-binomial; at least 1). Words of one topic come and go together, so the draws are not independent;
    without this, every rare phrase would look significant. Pure."""
    nb = int(bins.max()) + 1
    r2 = np.where(mask, (net - expected) ** 2 / np.maximum(var, 1e-9), 0.0)
    num = np.bincount(bins, weights=r2, minlength=nb)
    den = np.bincount(bins, weights=mask.astype(float), minlength=nb)
    phi = np.maximum(1.0, num / np.maximum(den, 1))
    return phi[bins]


def lens(theme_vecs: np.ndarray, reg_vecs: np.ndarray, news_vecs: np.ndarray, k: int = 5) -> tuple[np.ndarray, np.ndarray]:
    """How close each theme stands to regulatory publications and to business news: mean cosine of its k nearest items in
    each (multilingual embeddings, so a German phrase finds English items). A theme nearer the regulators' texts is about
    reporting and rules; one nearer the news is about the business. Returns (reg score, news score). Pure."""
    def near(ref):
        if not len(ref):
            return np.zeros(len(theme_vecs))
        sim = theme_vecs @ ref.T
        kk = min(k, sim.shape[1])
        return np.sort(sim, axis=1)[:, -kk:].mean(axis=1)
    return near(reg_vecs), near(news_vecs)


def _accounts_vectors(conn, log, filings: int = 300) -> np.ndarray:
    """Embeddings of passages from the financial statements and notes of annual reports (filing_sections std_key
    'financial_statements', a fixed random sample of filings): the language of accounting, so a topic nearer to it
    than to news or rules is read as accounting, not as a trend of the business."""
    rows = conn.execute(
        """with f as (select s.filing_id, s.char_start, s.char_end from filing_sections s
                      where s.std_key = 'financial_statements' order by md5(s.filing_id::text) limit %s)
           select ch.embedding::text e from f join filing_chunks ch on ch.filing_id = f.filing_id
             and ch.char_start >= f.char_start and ch.char_start < f.char_end
           where ch.embedding is not null""", (filings,)).fetchall()
    log(f"reference texts: {len(rows)} passages of financial statements")
    if not rows:
        return np.zeros((0, 384), dtype=np.float32)
    v = np.array([np.array(r["e"][1:-1].split(","), dtype=np.float32) for r in rows])
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


def _reference_vectors(conn, log):
    """Embeddings of the regulatory publications (regulation radar) and of business news headlines (company news and
    the trend media feeds), for lens()."""
    from app.embed import embed_texts
    reg = [r["t"] for r in conn.execute(
        "select title || coalesce('. ' || teaser, '') t from reg_items where hidden_reason is null").fetchall()]
    news = [r["t"] for r in conn.execute(
        """select title || coalesce('. ' || description, '') t from news_items
           union all select title || coalesce('. ' || teaser, '') from trend_media_items""").fetchall()]
    log(f"reference texts: {len(reg)} regulatory, {len(news)} news")
    import hashlib
    from pathlib import Path
    cache = Path(__file__).resolve().parents[2] / "data" / "trends"

    def emb(xs: list[str], name: str) -> np.ndarray:
        """Vectors of the texts, kept on disk: a text seen before is not embedded again (~20 min for 18,000 headlines)."""
        if not xs:
            return np.zeros((0, 384), dtype=np.float32)
        keys = [hashlib.blake2b(x.encode(), digest_size=12).hexdigest() for x in xs]
        f = cache / f"{name}.npz"
        known: dict[str, np.ndarray] = {}
        if f.exists():
            z = np.load(f)
            known = dict(zip(z["keys"].tolist(), z["vecs"]))
        todo = [(k, x) for k, x in zip(keys, xs) if k not in known]
        if todo:
            for (k, _), v in zip(todo, embed_texts([x for _, x in todo])):
                known[k] = np.asarray(v, dtype=np.float32)
            try:
                cache.mkdir(parents=True, exist_ok=True)
                np.savez(f, keys=np.array(keys), vecs=np.stack([known[k] for k in keys]))
            except OSError:
                pass
        return np.stack([known[k] for k in keys])
    return emb(reg, "regulatory"), emb(news, "news")


def _real(v):
    """A value as Postgres `real` takes it: plain Python, tiny floats (p-values far below any threshold) floored at 1e-30."""
    if isinstance(v, (np.floating, float)):
        v = float(v)
        return 0.0 if v == 0 else max(v, 1e-30) if v > 0 else v
    return int(v) if isinstance(v, np.integer) else v


def freq_class(df: np.ndarray) -> np.ndarray:
    """Frequency class of a phrase: log2 of the number of company-years naming it. Pure."""
    return np.floor(np.log2(np.maximum(df, 1))).astype(np.int64)


# ───────────────────────── the job ─────────────────────────

def _stop_words(conn, words: list[str]) -> frozenset[str]:
    dicts = [r["dictname"] for r in conn.execute(
        "select dictname from pg_ts_dict where dictinitoption like '%%stopwords%%'").fetchall()]
    stop = set()
    for d in dicts:
        rows = conn.execute(f"select w from unnest(%s::text[]) w where ts_lexize('{d}', w) = '{{}}'", (words,)).fetchall()
        stop.update(r["w"] for r in rows)
    return frozenset(stop)


def _corpus(conn, keep_vectors: bool = False):
    """{(company, year): [(chunk id, filing id, chunk start, page, section, text)]}, with the language of each report."""
    reports = conn.execute(
        """select f.id::text fid, f.company_id::text cid, f.fiscal_year y, coalesce(f.language_code, '') lang
           from filings f join filing_types ft on ft.id = f.filing_type_id
           where ft.code = 'AR' and f.fiscal_year is not null and f.withdrawn_at is null
             and exists (select 1 from filing_sections s where s.filing_id = f.id and s.std_key = any(%s))""",
        (list(SECTIONS),)).fetchall()
    corpus: dict[tuple[str, int], list] = defaultdict(list)
    for r in reports:
        rows = conn.execute(
            """select ch.id::text id, ch.char_start, ch.page_from, ch.content, ch.embedding::text emb,
                      (select s.std_key from filing_sections s where s.filing_id = ch.filing_id and s.std_key = any(%s)
                         and ch.char_start >= s.char_start and ch.char_start < s.char_end order by s.level desc nulls last limit 1) sec
               from filing_chunks ch where ch.filing_id = %s order by ch.ordinal""", (list(SECTIONS), r["fid"])).fetchall()
        for c in rows:
            if c["sec"]:
                v = np.array(c["emb"][1:-1].split(","), dtype=np.float32) if c["emb"] else np.zeros(384, dtype=np.float32)
                corpus[(r["cid"], r["y"])].append([c["id"], r["fid"], c["char_start"], c["page_from"], c["sec"], c["content"], r["lang"], False, v])
    for (cid, y), now in corpus.items():          # mark new chapters against the year before, then drop the vectors
        prev = corpus.get((cid, y - 1))
        if prev:
            flags = new_chapters(np.stack([c[8] for c in now]), np.stack([c[8] for c in prev]), [c[1] for c in now])
            for c, f in zip(now, flags):
                c[7] = f
    if not keep_vectors:
        for v in corpus.values():
            for c in v:
                c[8] = None
    return corpus


def build(conn, log=print) -> dict:
    t0 = time.time()
    corpus = _corpus(conn)
    keys = sorted(corpus)
    log(f"corpus: {len(keys)} company-years, {sum(len(v) for v in corpus.values())} passages ({time.time() - t0:.0f} s)")
    if not keys:
        return {"themes": 0}

    # function words: the frequent words PostgreSQL's dictionaries call stop words
    df = Counter()
    for k in keys:
        df.update({m.group().lower() for c in corpus[k] for m in TOKEN.finditer(c[5])})
    frequent = [w for w, n in df.items() if n >= 0.02 * len(keys)]
    stop = _stop_words(conn, frequent)
    log(f"{len(stop)} stop words among {len(frequent)} frequent words ({time.time() - t0:.0f} s)")

    # pass 1: the set of phrase hashes per company-year
    sets, sets_old = [], []                 # all passages / passages outside new chapters
    for k in keys:
        whole, old = set(), set()
        for c in corpus[k]:
            gs = {hash(g) for g in grams(c[5], stop)}
            whole |= gs
            if not c[7]:
                old |= gs
        sets.append(np.fromiter(whole, dtype=np.int64))
        sets_old.append(sets[-1] if len(old) == len(whole) else np.fromiter(old, dtype=np.int64))
    log(f"new chapters: {sum(1 for v in corpus.values() for c in v if c[7])} passages in {sum(1 for v in corpus.values() if any(c[7] for c in v))} reports ({time.time() - t0:.0f} s)")
    allh, cnt = np.unique(np.concatenate(sets), return_counts=True)
    keep = allh[cnt >= MIN_COMPANIES]
    sets = [s[np.isin(s, keep, assume_unique=True)] for s in sets]
    sets_old = [np.sort(s[np.isin(s, keep, assume_unique=True)]) for s in sets_old]
    log(f"phrases: {len(allh)}, named by >= {MIN_COMPANIES} companies: {len(keep)} ({time.time() - t0:.0f} s)")

    company = {r["id"]: r for r in conn.execute(
        "select id::text id, oics_code from companies where id = any(%s::uuid[])", (list({c for c, _ in keys}),)).fetchall()}

    def scopes_of(cid):
        code = (company.get(cid) or {}).get("oics_code") or ""
        out = ["all"]
        if len(code) >= 2:
            out.append(code[:2])
        if len(code) >= 5:
            out.append(code[:5])
        return out
    index = {k: i for i, k in enumerate(keys)}
    years = sorted({y for _, y in keys})

    # candidates: a net gain or loss in a panel (all companies or one sector) beyond what the companies' general take-up
    # and drop of words explains (beyond_baseline), tested for all phrases at once (Benjamini-Hochberg)
    idx = [np.searchsorted(keep, x) for x in sets]
    idx_old = [np.searchsorted(keep, x) for x in sets_old]
    df_keep = cnt[cnt >= MIN_COMPANIES]
    bins = freq_class(df_keep)
    size = np.bincount(bins)
    pairs_all = [(index[(c, y)], index[(c, y - 1)]) for c, y in keys if (c, y - 1) in index]
    rates = {pr: pair_rates(idx_old[pr[0]], idx[pr[1]], bins, size, idx[pr[0]]) for pr in pairs_all}
    cand: set[int] = set()
    disp: dict[tuple[str, int], np.ndarray] = {}         # (scope, year) -> over-dispersion per frequency class
    for y in years:
        by_scope: dict[str, list] = defaultdict(list)
        for now, prev in pairs_all:
            if keys[now][1] == y:
                for sc in scopes_of(keys[now][0])[:2]:
                    by_scope[sc].append((now, prev))
        for sc, pp in by_scope.items():
            if len(pp) < MIN_PANEL:
                continue
            gained, lost, exp, var = beyond_baseline(pp, idx_old, rates, bins, size, len(keep), idx)
            net = gained - lost
            moved = (gained + lost) > 0
            phi = dispersion(net, exp, var, bins, moved)
            var = var * phi
            disp[(sc, y)] = np.bincount(bins, weights=phi, minlength=len(size)) / np.maximum(np.bincount(bins, minlength=len(size)), 1)
            p = np.ones(len(keep))
            p[moved] = z_test(net[moved], exp[moved], var[moved])
            sig = np.zeros(len(keep), dtype=bool)
            sig[moved] = fdr(p[moved])
            sig &= np.abs(net - exp) >= max(MIN_NET, MIN_NET_SHARE * len(pp))
            cand.update(keep[sig].tolist())
    log(f"candidates: {len(cand)} phrases ({time.time() - t0:.0f} s)")
    del sets, idx, sets_old, idx_old

    # pass 2: for the candidates, the passages, their written forms and sections
    first: dict[tuple[int, int], tuple] = {}          # (hash, company-year) -> first passage
    passages: Counter = Counter()                      # (hash, company-year) -> passages naming it
    risky: Counter = Counter()
    outside: set[tuple[int, int]] = set()              # (hash, company-year) named outside a new chapter
    forms: dict[int, Counter] = defaultdict(Counter)
    text_of: dict[int, str] = {}
    langs_of: dict[int, set] = defaultdict(set)
    for k in keys:
        ki = index[k]
        for cid_, fid, start, page, sec, text, lang, new, _ in corpus[k]:
            seen = set()
            for g, a, b in grams(text, stop, spans=True):
                h = hash(g)
                if h not in cand or h in seen:
                    continue
                seen.add(h)
                if not new:
                    outside.add((h, ki))
                text_of[h] = g
                forms[h][text[a:b]] += 1
                if lang:
                    langs_of[h].add(lang)
                passages[(h, ki)] += 1
                if sec == RISK:
                    risky[(h, ki)] += 1
                if (h, ki) not in first:
                    sn, off = snippet(text, a, b)
                    first[(h, ki)] = (cid_, fid, start + a, page, sec, sn, text[a:b])
    cand_list = sorted(cand & set(text_of))
    comp_sets = [set() for _ in cand_list]
    pos = {h: i for i, h in enumerate(cand_list)}
    for (h, ki) in first:
        if h in pos:
            comp_sets[pos[h]].add(ki)
    phrases = [text_of[h] for h in cand_list]
    vectors = None
    try:
        from app.embed import embed_texts
        vectors = np.array(embed_texts(phrases), dtype=np.float32) if phrases else None
    except Exception as e:  # noqa: BLE001  (no model: themes from the companies alone)
        log(f"embeddings unavailable ({e.__class__.__name__}); phrases grouped by the companies naming them only")
    groups = themes(phrases, comp_sets, vectors)
    log(f"themes: {len(groups)} from {len(phrases)} phrases ({time.time() - t0:.0f} s)")

    # lens: reporting and rules, or business (see lens())
    lens_of: list[tuple[str, float, float] | None] = [None] * len(groups)
    try:
        from app.embed import embed_texts
        reg_v, news_v = _reference_vectors(conn, log)
        texts, owner = [], []
        for gi, g in enumerate(groups):
            hs = [cand_list[i] for i in g]
            for t in [first[(h, ki)][5] for h in hs[:3] for ki in sorted(comp_sets[pos[h]], reverse=True)[:2]][:4]:
                texts.append(t)
                owner.append(gi)
        sv_all = np.array(embed_texts(texts), dtype=np.float32) if texts else np.zeros((0, 384), dtype=np.float32)
        sums = np.zeros((len(groups), 384), dtype=np.float32)
        np.add.at(sums, np.array(owner, dtype=np.int64), sv_all)
        tv = []
        for gi, g in enumerate(groups):
            sv = sums[gi]
            pv = vectors[g].mean(axis=0) if vectors is not None else np.zeros(384, dtype=np.float32)
            v = sv / (np.linalg.norm(sv) or 1) + pv / (np.linalg.norm(pv) or 1)
            tv.append(v / (np.linalg.norm(v) or 1))
        rs, ns = lens(np.array(tv, dtype=np.float32), reg_v, news_v)
        lens_of = [("reporting" if r > n else "business", float(r), float(n)) for r, n in zip(rs, ns)]
        log(f"lens: {sum(1 for x in lens_of if x and x[0] == 'reporting')} reporting, {sum(1 for x in lens_of if x and x[0] == 'business')} business ({time.time() - t0:.0f} s)")
    except Exception as e:  # noqa: BLE001
        log(f"lens unavailable ({e.__class__.__name__}: {str(e)[:120]})")

    # numbers per theme, scope and year
    base: Counter = Counter()
    for c, y in keys:
        for s in scopes_of(c):
            base[(s, y)] += 1
    panels: dict[tuple[str, int], list[tuple[int, int]]] = defaultdict(list)   # (scope, year) -> [(this year, year before)]
    for ki, (c, y) in enumerate(keys):
        if (c, y - 1) in index:
            for s in scopes_of(c):
                panels[(s, y)].append((ki, index[(c, y - 1)]))
    theme_rows, stat_rows, mention_rows, kept_lens = [], [], [], []
    dropped = 0
    for gi, g in enumerate(groups):
        hs = [cand_list[i] for i in g]
        if all(" " not in text_of[h] for h in hs) and capitalised_share(sum((forms[h] for h in hs), Counter())) < CAPITALISED:
            dropped += 1                      # a lone everyday word ("broken", "gap"), not a name or a term
            continue
        kept_lens.append(lens_of[gi])
        lead = max(hs, key=lambda h: (len(comp_sets[pos[h]]), -len(text_of[h])))
        label = forms[lead].most_common(1)[0][0]
        present: dict[int, tuple] = {}
        present_old: set[int] = set()         # named outside a new chapter
        npass: Counter = Counter()
        nrisk: Counter = Counter()
        for h in hs:
            for ki in comp_sets[pos[h]]:
                cur = first[(h, ki)]
                if ki not in present or (cur[1], cur[2]) < (present[ki][1], present[ki][2]):
                    present[ki] = cur
                npass[ki] += passages[(h, ki)]
                nrisk[ki] += risky[(h, ki)]
                if (h, ki) in outside:
                    present_old.add(ki)
        tb = min(int(freq_class(np.array([len(present)]))[0]), len(size) - 1)
        theme_rows.append((label, [text_of[h] for h in sorted(hs, key=lambda h: -len(comp_sets[pos[h]]))],
                           sorted(set().union(*(langs_of[h] for h in hs)))))
        stats: dict[tuple[str, int], list] = {}
        for ki in present:
            c, y = keys[ki]
            for s in scopes_of(c):
                st = stats.setdefault((s, y), [0, 0, 0])
                st[0] += 1
                st[1] += npass[ki]
                st[2] += nrisk[ki]
        rows = []
        for (s, y), (n, np_, nr) in stats.items():
            panel = gained = lost = None
            p = None
            pp = panels.get((s, y))
            expected = None
            if pp:
                panel = len(pp)
                gained = sum(1 for a, b in pp if a in present_old and b not in present)
                lost = sum(1 for a, b in pp if a not in present and b in present)
                expected = var = 0.0
                for a, b in pp:                      # each company's own take-up / drop rate for a theme this common
                    g, l = rates[(a, b)]
                    if b in present:              # could drop it
                        expected -= l[tb]
                        var += l[tb] * (1 - l[tb])
                    else:
                        expected += g[tb]
                        var += g[tb] * (1 - g[tb])
                ph = disp.get((s, y))
                var *= float(ph[tb]) if ph is not None else max(1.0, *(float(v[tb]) for k, v in disp.items() if k[1] == y), 1.0)
                p = float(z_test([gained - lost], expected, var)[0])
            rows.append([s, y, n, base[(s, y)], panel, gained, lost, p, nr / np_ if np_ else None, expected])
        stat_rows.append(rows)
        mention_rows.append([(keys[ki][0], keys[ki][1], v, npass[ki]) for ki, v in present.items()])

    family: dict[tuple[str, int], list[list]] = defaultdict(list)     # themes tested in one scope and year
    for rows in stat_rows:
        for r in rows:
            if r[7] is not None:
                family[(r[0], r[1])].append(r)
    for rows in stat_rows:
        for r in rows:
            r.append(None)
    for fam in family.values():
        for r, q in zip(fam, qvalues([r[7] for r in fam])):
            r[10] = q
    with conn.cursor() as cur:
        cur.execute("delete from trend_themes")
        for (label, phr, lg), rows, ments, ln in zip(theme_rows, stat_rows, mention_rows, kept_lens):
            tid = cur.execute("""insert into trend_themes (label, phrases, languages, lens, reg_score, news_score)
                                 values (%s, %s, %s, %s, %s, %s) returning id""",
                              (label, phr, lg, ln[0] if ln else None, ln[1] if ln else None, ln[2] if ln else None)).fetchone()["id"]
            cur.executemany("""insert into trend_stats (theme_id, scope, year, companies, base, panel, gained, lost, p_value, risk_share, expected, q_value)
                               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", [(tid, *(_real(v) for v in r)) for r in rows])
            cur.executemany("""insert into trend_mentions (theme_id, company_id, year, filing_id, chunk_id, page, at, phrase, section, snippet, passages)
                               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                            [(tid, c, y, v[1], v[0], v[3], v[2], v[6], v[4], v[5], n) for c, y, v, n in ments])
    conn.commit()
    out = {"company_years": len(keys), "candidates": len(cand_list), "themes": len(theme_rows), "everyday_words_left_out": dropped, "seconds": round(time.time() - t0)}
    log(out)
    return out


def main(argv: list[str]) -> None:
    from app.db import connect
    with connect() as conn:
        build(conn)


if __name__ == "__main__":
    main(sys.argv[1:])


def latest_year(conn, scope: str) -> int | None:
    """The newest year of a scope that is reported in full: a panel (the same companies now and at the start of the trend
    window, app.trends.window) of at least MIN_PANEL companies and at least LATE_PANEL of the scope's largest, so a year
    whose reports are still coming in (few companies so far) is not shown first."""
    r = conn.execute("""select max(year) y from trend_window
                        where scope = %s and panel >= %s and panel >= %s * (select max(panel) from trend_window where scope = %s)""",
                     (scope, MIN_PANEL, LATE_PANEL, scope)).fetchone()
    return r["y"] if r else None
