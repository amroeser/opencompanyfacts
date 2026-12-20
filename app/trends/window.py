"""Trends over several years: the same companies' annual reports now and WINDOW years before (app.trends.topics compares
one year with the year before, which misses a change that builds up over years and leaves out whole new chapters, so a
new reporting duty such as the CSRD sustainability statement never showed).

For each scope (all companies, OICS sectors and groups, countries as "c:" + ISO code) and year Y, the panel is the companies with a report in Y and in
Y - WINDOW (Y - WINDOW + 1 when that panel is too small). A topic rises when more of them started naming it than stopped,
beyond the panel's general drift: under the null hypothesis a company that changes on a topic starts naming it with the
same probability r0 as it does over all topics of that panel (reports that grew take up many topics at once, so r0 > 0.5).
Two-sided exact binomial test of the starts among the changes against r0, false discovery rate over the topics
(Benjamini-Hochberg). `co`: the significant rising topics taken up by largely the same companies (Jaccard of the starters),
which points to a common cause, e.g. one new reporting duty.

Robustness. The binomial test treats the companies as independent; companies of one industry react to the same causes.
So a topic must also pass a cluster sign-flip randomization test (clusters: OICS industry groups; the drift-adjusted net
change of each group gets a random sign, 9,999 draws or all 2^C), false discovery rate over the topics again; q_value is
the larger of both q. Stability: the share of 200 cluster bootstrap samples in which the binomial rule flags the topic in
the same direction (selection frequency). Windows: in how many of the windows WINDOW-1, WINDOW, WINDOW+1 (each with a
panel of at least MIN_PANEL) it is significant in the same direction. All draws are seeded by scope and year.

    .venv/bin/python -m app.trends.window
"""
from __future__ import annotations

import time
from collections import defaultdict

import zlib

import numpy as np
from scipy.stats import binom, binomtest

from app.trends import ALPHA, MIN_NET, MIN_PANEL, qvalues

WINDOW = 3
RING_GROWING = 0.10       # radar rings: named by under 10 % of the panel now = emerging, 10-25 % growing, more established
RING_ESTABLISHED = 0.25
CATEGORY = {"technology": ("Technologie", "Technology"), "regulation": ("Regulierung & Berichtspflichten", "Regulation & reporting"),
            "markets": ("Märkte & Handel", "Markets & trade"), "environment": ("Umwelt & Klima", "Environment & climate"),
            "workforce": ("Belegschaft & Gesellschaft", "Workforce & society"), "finance": ("Finanzen & Rechnungslegung", "Finance & accounting")}
CO_JACCARD = 0.3          # two topics share their starters this much: taken up together
PERM_DRAWS = 9999         # random sign vectors of the cluster test (all of them when there are fewer)
BOOT_DRAWS = 200          # cluster bootstrap samples of the stability check
MIN_CLUSTERS = 8          # fewer industry groups than this: each company is its own cluster


def binom_p(gained: int, lost: int, r0: float) -> float:
    """Two-sided p of `gained` starts among gained + lost changes when a start has probability r0 (a topic can rise or
    fade beyond the drift). Pure."""
    n = gained + lost
    return float(binomtest(gained, n, r0).pvalue) if n else 1.0


def drift(changes: list[tuple[int, int]]) -> float:
    """r0: the share of starts among all changes of a panel (all topics). Pure."""
    g = sum(a for a, _ in changes)
    n = sum(a + b for a, b in changes)
    return g / n if n else 0.5


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a or b else 0.0


def significant(gained: int, lost: int, expected: float, panel: int, q: float | None, fading: bool = False) -> bool:
    """The rule of the list: at least MIN_NET companies more (fading: fewer) than the drift gives, false discovery rate
    below ALPHA. No minimum share of the panel: an emerging theme is small by definition, and the test already weighs
    the number of companies. Pure."""
    d = gained - lost - expected
    return q is not None and q < ALPHA and (-d if fading else d) >= MIN_NET


def bh_rows(P: np.ndarray) -> np.ndarray:
    """Benjamini-Hochberg q of each row of a matrix of p-values (each row one family of tests). Pure."""
    m = P.shape[1]
    order = np.argsort(P, axis=1)
    ranked = np.take_along_axis(P, order, axis=1) * m / np.arange(1, m + 1)
    ranked = np.minimum.accumulate(ranked[:, ::-1], axis=1)[:, ::-1]
    Q = np.empty_like(P)
    np.put_along_axis(Q, order, np.minimum(ranked, 1.0), axis=1)
    return Q


def sign_flip_p(A: np.ndarray, rng: np.random.Generator, draws: int = PERM_DRAWS) -> np.ndarray:
    """Cluster sign-flip randomization test. A: clusters x topics, each cluster's drift-adjusted net change (starts minus
    stops minus what the drift gives). Under the null hypothesis a cluster's sum is as likely positive as negative, so the
    observed total is compared with the totals under random signs per cluster: all 2^C sign vectors when that is at
    most `draws`, else `draws` random ones (p = (1 + hits) / (1 + draws)). Companies of one cluster share the sign, so
    their dependence (one industry reacting to one cause) is kept. Two-sided. Pure apart from rng."""
    C, m = A.shape
    T = np.abs(A.sum(0))
    hits = np.zeros(m)
    if 2 ** C <= draws:
        signs = ((np.arange(2 ** C)[:, None] >> np.arange(C)) & 1) * 2 - 1
        for k in range(0, len(signs), 4096):
            hits += (np.abs(signs[k:k + 4096] @ A) >= T - 1e-9).sum(0)
        return hits / 2 ** C
    left = draws
    while left:
        b = min(left, 2000)
        hits += (np.abs(rng.choice((-1.0, 1.0), (b, C)) @ A) >= T - 1e-9).sum(0)
        left -= b
    return (1 + hits) / (1 + draws)


def analyse(G: np.ndarray, Lo: np.ndarray, cluster: np.ndarray, rng: np.random.Generator) -> dict:
    """One panel: G / Lo companies x topics (started / stopped naming the topic), cluster: each company's cluster index.
    Returns per topic g, l, expected, the binomial p and q, the cluster test's p and q, q (the larger of both: a topic
    must pass both) and the direction of a significant change (+1 rising, -1 fading, 0 none)."""
    g, lo = G.sum(0), Lo.sum(0)
    r0 = g.sum() / max(1, (g + lo).sum())
    exp = (2 * r0 - 1) * (g + lo)
    p = np.array([binom_p(int(a), int(b), r0) for a, b in zip(g, lo)])
    qb = np.array(qvalues(list(p))) if len(p) else p
    C = int(cluster.max()) + 1 if len(cluster) else 0
    M = np.zeros((C, len(cluster)))
    M[cluster, np.arange(len(cluster))] = 1
    A = M @ (G.astype(float) - Lo - (2 * r0 - 1) * (G | Lo))
    pp = sign_flip_p(A, rng)
    pp[(g + lo) == 0] = 1.0
    qp = np.array(qvalues(list(pp))) if len(pp) else pp
    q = np.maximum(qb, qp)
    d = g - lo - exp
    direction = np.where((q < ALPHA) & (d >= MIN_NET), 1, np.where((q < ALPHA) & (-d >= MIN_NET), -1, 0))
    return {"g": g, "l": lo, "exp": exp, "p": p, "q_binom": qb, "p_perm": pp, "q_perm": qp, "q": q, "dir": direction,
            "r0": r0, "clusters": C, "Gc": M @ G, "Lc": M @ Lo}


def stability(Gc: np.ndarray, Lc: np.ndarray, want: np.ndarray, rng: np.random.Generator, draws: int = BOOT_DRAWS) -> np.ndarray:
    """Share of cluster bootstrap samples (clusters drawn with replacement, drift recomputed) in which the binomial rule
    flags a topic in the direction of its observed change (want: +1 rising, -1 fading, per topic).
    Two-sided p by doubling the smaller tail. A selection frequency, as in stability selection. Pure apart from rng."""
    C = Gc.shape[0]
    K = np.stack([np.bincount(rng.integers(0, C, C), minlength=C) for _ in range(draws)]).astype(float)
    g, lo = K @ Gc, K @ Lc
    n = g + lo
    r0 = g.sum(1, keepdims=True) / np.maximum(1, n.sum(1, keepdims=True))
    with np.errstate(invalid="ignore", divide="ignore"):
        P = np.minimum(1.0, 2 * np.minimum(binom.cdf(g, n, r0), binom.sf(g - 1, n, r0)))
    P[n == 0] = 1.0
    Q = bh_rows(P)
    d = g - lo - (2 * r0 - 1) * n
    flagged_up = (Q < ALPHA) & (d >= MIN_NET)
    flagged_down = (Q < ALPHA) & (-d >= MIN_NET)
    return np.where(want < 0, flagged_down.mean(0), flagged_up.mean(0))


def clusters_of(panel: list[str], scope: str, comp: dict) -> np.ndarray:
    """Cluster of each company for the dependence-robust test: its OICS industry group (companies of one group react to
    the same causes); within a group, or with fewer than MIN_CLUSTERS groups, each company is its own cluster. A company
    without a group is its own cluster. Pure."""
    keys = [((comp.get(c) or {}).get("oics_code") or "")[:5] for c in panel]
    if len(scope) == 5 or len({k for k in keys if len(k) == 5}) < MIN_CLUSTERS:
        keys = list(panel)
    keys = [k if len(k) == 5 or k == c else c for k, c in zip(keys, panel)]
    index: dict[str, int] = {}
    return np.array([index.setdefault(k, len(index)) for k in keys], dtype=int)


def build(conn, log=print) -> dict:
    t0 = time.time()
    names: dict[tuple[int, int], set] = defaultdict(set)          # (topic, year) -> companies naming it
    reports: dict[str, set] = defaultdict(set)                    # company -> years with a report
    for r in conn.execute("select theme_id, company_id::text c, year from trend_mentions"):
        names[(r["theme_id"], r["year"])].add(r["c"])
        reports[r["c"]].add(r["year"])
    topics = sorted({t for t, _ in names})
    comp = {r["id"]: r for r in conn.execute(
        "select id::text id, oics_code, country_code from companies where id = any(%s::uuid[])", (list(reports),)).fetchall()}
    members: dict[str, set] = defaultdict(set)
    for c in reports:
        k = (comp.get(c) or {}).get("oics_code") or ""
        cc = (comp.get(c) or {}).get("country_code")
        for s in ["all"] + ([k[:2]] if len(k) >= 2 else []) + ([k[:5]] if len(k) >= 5 else []) + ([f"c:{cc}"] if cc else []):
            members[s].add(c)
    years = sorted({y for ys in reports.values() for y in ys})

    def panel_of(inside: set, y: int, back: int) -> list[str] | None:
        p = sorted(c for c in inside if y in reports[c] and (y - back) in reports[c])
        return p if len(p) >= MIN_PANEL else None

    def run(panel: list[str], s: str, y: int, base_year: int, rng) -> tuple[list[int], dict, dict]:
        idx = {c: i for i, c in enumerate(panel)}
        cols = {}
        for t in topics:
            a = [idx[c] for c in names.get((t, base_year), ()) if c in idx]
            b = [idx[c] for c in names.get((t, y), ()) if c in idx]
            if a or b:
                cols[t] = (a, b)
        ts = list(cols)
        X0 = np.zeros((len(panel), len(ts)), bool)
        X1 = np.zeros_like(X0)
        for j, t in enumerate(ts):
            X0[cols[t][0], j] = True
            X1[cols[t][1], j] = True
        G, Lo = X1 & ~X0, X0 & ~X1
        res = analyse(G, Lo, clusters_of(panel, s, comp), rng)
        res.update({"before": X0.sum(0), "now": X1.sum(0)})
        return ts, res, {t: {panel[i] for i in np.flatnonzero(G[:, j])} for j, t in enumerate(ts)}

    rows = []
    for s, inside in members.items():
        for y in years:
            main = next(((b, p) for b in (WINDOW, WINDOW - 1) if (p := panel_of(inside, y, b))), None)
            if main is None:
                continue
            back, panel = main
            rng = np.random.default_rng(zlib.crc32(f"{s}:{y}".encode()))
            ts, res, starters = run(panel, s, y, y - back, rng)
            want = np.where(res["dir"] != 0, res["dir"], np.where(res["g"] - res["l"] - res["exp"] >= 0, 1, -1))
            stab = stability(res["Gc"], res["Lc"], want, rng)
            # the same decision over the neighbouring windows (one year shorter and longer), where their panel is large enough
            agree, tested = np.zeros(len(ts), int), 0
            pos = {t: j for j, t in enumerate(ts)}
            for b in sorted({WINDOW - 1, WINDOW, WINDOW + 1}):
                p2 = panel if b == back else panel_of(inside, y, b)
                if p2 is None:
                    continue
                tested += 1
                ts2, r2, _ = (ts, res, None) if b == back else run(p2, s, y, y - b, rng)
                d2 = dict(zip(ts2, r2["dir"]))
                for t, j in pos.items():
                    agree[j] += int(d2.get(t, 0) == want[j])
            up = [t for t, dd in zip(ts, res["dir"]) if dd > 0]
            co = {t: [u for u in sorted(up, key=lambda u: -jaccard(starters[t], starters[u]))
                      if u != t and jaccard(starters[t], starters[u]) >= CO_JACCARD][:5] for t in up}
            for j, t in enumerate(ts):
                rows.append((t, s, y, y - back, len(panel), int(res["before"][j]), int(res["now"][j]), int(res["g"][j]), int(res["l"][j]),
                             float(res["exp"][j]), max(float(res["p"][j]), 1e-30), max(float(res["q"][j]), 1e-30), co.get(t) or None,
                             max(float(res["q_binom"][j]), 1e-30), max(float(res["p_perm"][j]), 1e-30), max(float(res["q_perm"][j]), 1e-30),
                             res["clusters"], float(stab[j]), int(agree[j]), tested))
    with conn.cursor() as cur:
        cur.execute("delete from trend_window")
        cur.executemany("""insert into trend_window (theme_id, scope, year, base_year, panel, panel_before, panel_now, gained, lost,
                                                     expected, p_value, q_value, co, q_binom, p_perm, q_perm, clusters, stability,
                                                     windows_agree, windows_tested)
                           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", rows)
    conn.commit()
    out = {"rows": len(rows), "scopes": len(members), "seconds": round(time.time() - t0)}
    log(out)
    return out


if __name__ == "__main__":
    from app.db import connect
    with connect() as conn:
        build(conn)
