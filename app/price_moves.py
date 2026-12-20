"""News and price moves: which daily moves of a share stand out against its benchmark and its own volatility, and
whether a headline explains them.

    python -m app.price_moves [--company <slug>] [--limit 3000] [--history-days 730] [--max-minutes 30] [--no-levels]

Rules (one place, used by the job, the API and the tests):
- Daily return of the share from the stored bars (adjusted close where both days have one, else close); no return
  across a gap of more than a week (missing data, suspension).
- Benchmark: the company's index with the highest rank in app.indices (DAX before MDAX before SDAX before TecDAX before
  EURO STOXX 50 ...), else the main index of its country, else EURO STOXX 50 for a European company, among the indices
  that have stored levels. Excess return = share return - index return over the same two bar dates (the market-adjusted
  model). Beta: by default (PRICE_MOVES_BETA=auto) the share's beta against that index from the paired daily returns of
  the previous 250 bars (at least 60; only pairs whose share and index returns span the same two trading days, no
  stale index level), shrunk towards 1 by its standard error (prior 1 +- 0.5), so the excess return is
  share return - beta x index return; with fewer than 60 pairs, or PRICE_MOVES_BETA=off, beta is 1. Without a benchmark
  the raw return is used.
- A move is abnormal when |excess return| >= max(2 %, 2 standard deviations of the excess return over the previous 60
  bars); at least 40 earlier returns are needed.
- Headlines: news_items of the company with match_confidence >= 0.7 (the headline names it), aligned to the trading
  day they can move (app.news_sessions: before the close of a trading day that day, else the next one); look-backs
  and lifestyle pieces (event type retrospective or lifestyle, app.news_scoring) are left out. A move is explained
  when such a headline falls on the bar's day or the bar before, else it is a silent divergence.
- Stories (app.news_cluster): the reports of one event count once, syndicated copies included (news_count counts
  stories); the leading headline is the most important item of the most important story: importance (0-100, the
  story's where it is higher than the item's), then the issuer's own release, credibility, match confidence and the
  earliest. Items not clustered yet stand alone and rank by the same keys without the scores.
- A move keeps the kind it had when the job first saw it (detected_at): a headline indexed later does not turn a
  silent divergence into an explained move, it is its follow-up instead. The follow-up of a silent divergence looks for
  the first headline within one and within three trading days after the move (and for headlines of the move's own days
  that arrived after detection): this is what the scorecard counts. Routine disclosures (event types voting_rights and
  directors_dealings by default, PRICE_MOVES_ROUTINE_TYPES) do not count as a follow-up: they come on a fixed schedule,
  not because of the move.
- Base rate and lift (per company, last 250 judged bars, stored with the company's state): the share of normal trading
  days with a relevant headline on the day or the day before (base rate), the same share on days with an abnormal move,
  and their ratio (lift = P(news | move) / P(news | no move), 95 % interval by the log method). The scorecard pools the
  companies with the Mantel-Haenszel risk ratio (strata = companies), because base rates differ widely between a large
  cap with news every day and a small cap with news once a month. Reporting days (see below) are left out on both
  sides, so the lift is that of the days outside the reporting calendar; investor dates (announced calls and meetings)
  count as routine as well.
- news_without_move (information only): a day with an important headline (an issuer release, or three outlets or more)
  and no abnormal move on that day or the next.
- Reporting days: an abnormal move on the trading day a results release reaches the market, or on the trading day
  after it, is an earnings_move (its own reason beside explained and silent divergence; its headline is still shown).
  Releases are the company's filings of type ER (earnings release, e.g. 8-K item 2.02), IR (interim report) and AR
  (annual report), aligned to the home exchange's session like headlines. A report filed within 45 days after an
  earnings release (the 10-Q/10-K after the 8-K) is the same season and adds no day of its own. Unlike the news kinds
  this follows the calendar, not the time of detection: a release that is filed late turns a move into an
  earnings_move on the next run within the recomputed days. Estimated dates (app.calendar) never mark a move.

Incremental: a company is taken again when it has newer bars or newer headlines than at its last run, or headlines
newly aligned to a day; the last 15 days and any open follow-up are recomputed. A company last computed under older
rules (price_move_state.rules < RULES) is recomputed over its whole history once. Index levels come from their own job
(app.indices.refresh_levels, run by the worker right after the prices; a run by hand refreshes them first), so the
benchmark has today's level too; per date the best level of any provider counts, whichever provider the share uses.
Derived from provider prices: never exported (app/exports.py).
"""
from __future__ import annotations

import argparse
import math
import statistics
import sys
import time
from bisect import bisect_left, bisect_right
from collections import deque
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from app.news_sessions import effective_trading_day

WINDOW = 60                 # bars of history for the volatility
MIN_OBS = 40                # earlier returns needed before a move can be called abnormal
MIN_MOVE = 0.02             # an excess return below 2 % is never abnormal
SIGMAS = 2.0
MAX_GAP_DAYS = 7            # calendar days between two bars beyond which no return is computed
NEWS_MIN_CONFIDENCE = 0.7   # headline names the company (app.news.match_confidence: 0.7 ticker, 0.8/0.95 name)
ISSUER_SOURCES = ("issuer_rss", "issuer_press")
BURST_OUTLETS = 3           # distinct outlets on one day: an important day for news_without_move
IMPORTANCE_MIN = 0.7        # news importance (app.news_scoring, 0-100) read as a share: 70 -> 0.7
EXCLUDED_EVENT_TYPES = ("retrospective", "lifestyle")   # app.news_scoring types that cannot explain a move
RECOMPUTE_DAYS = 15         # calendar days recomputed on every run (late bars, late news, revised prices)
LOAD_MARGIN_DAYS = 130      # calendar days of history loaded before the first computed day (60 bars of volatility)
FOLLOWUP = (1, 3)           # trading days after a silent divergence that the scorecard checks
EARNINGS_TYPES = ("ER", "IR", "AR")    # filing types that publish results (app/migrations/0005_doc_types.sql)
EARNINGS_SAME_SEASON_DAYS = 45      # an IR/AR within this many days after an ER repeats that release's figures
EARNINGS_DUPLICATE_DAYS = 5         # releases this close to a counted one are versions of it (ESEF and PDF, amendments)
RULES = 2                           # version of the rules above; a company computed under older rules is recomputed in full
LEAD_LAG_MAX = 3
LEAD_LAG_MIN_N = 60
BETA_WINDOW = 250           # bars of paired returns for the beta
BETA_MIN_OBS = 60           # fewer pairs: beta 1
BETA_PRIOR_SD = 0.5         # shrinkage towards 1 (Vasicek): weight of the estimate = prior var / (prior var + se^2)
BETA_MARGIN_DAYS = 370      # extra calendar days of bars loaded so the first computed day has its 250-bar beta window
BASE_WINDOW = 250           # judged bars for the base rate and the lift
BASE_WINDOW_DAYS = 370      # calendar days that hold them
ROUTINE_EVENT_TYPES = ("voting_rights", "directors_dealings", "investor_event")   # default of PRICE_MOVES_ROUTINE_TYPES
Z95 = 1.959964


def beta_enabled() -> bool:
    """PRICE_MOVES_BETA: auto (default; beta where 60 or more paired returns exist) or off (beta 1)."""
    from app.core.config import _get
    return (_get("PRICE_MOVES_BETA", "auto") or "auto").strip().lower() not in ("off", "0", "false", "no")


def routine_types() -> tuple[str, ...]:
    """Event types (app.news_scoring) that never count as a follow-up or as relevant news for the base rate."""
    from app.core.config import _get
    raw = _get("PRICE_MOVES_ROUTINE_TYPES", ",".join(ROUTINE_EVENT_TYPES))
    return tuple(x.strip() for x in raw.split(",") if x.strip())


# ---------------------------------------------------------------- pure rules


def returns(bars: list[tuple[date, float, float | None]]) -> list[float | None]:
    """Daily returns of (date, close, adj_close) bars in date order; the first bar and gaps give None."""
    out: list[float | None] = [None] * len(bars)
    for i in range(1, len(bars)):
        (d0, c0, a0), (d1, c1, a1) = bars[i - 1], bars[i]
        if (d1 - d0).days > MAX_GAP_DAYS:
            continue
        p0, p1 = (a0, a1) if a0 and a1 and a0 > 0 and a1 > 0 else (c0, c1)
        if p0 and p1 and p0 > 0 and p1 > 0:
            out[i] = p1 / p0 - 1
    return out


def level_on(dates: list[date], closes: list[float], d: date, max_stale: int = 4) -> float | None:
    """The last level on or before d (at most max_stale calendar days old)."""
    i = bisect_right(dates, d) - 1
    if i < 0 or (d - dates[i]).days > max_stale:
        return None
    return closes[i]


def benchmark_returns(bar_dates: list[date], levels: list[tuple[date, float]], max_stale: int = 4) -> list[float | None]:
    """The index return between the same two bar dates as the share's return (None where a level is missing; a level
    up to max_stale calendar days old stands in for a missing one, max_stale=0: the levels of exactly those days)."""
    if not levels:
        return [None] * len(bar_dates)
    ld, lc = [x[0] for x in levels], [x[1] for x in levels]
    out: list[float | None] = [None] * len(bar_dates)
    for i in range(1, len(bar_dates)):
        a, b = level_on(ld, lc, bar_dates[i - 1], max_stale), level_on(ld, lc, bar_dates[i], max_stale)
        if a and b and a > 0:
            out[i] = b / a - 1
    return out


def shrink_beta(b: float, se2: float, prior: float = 1.0, prior_sd: float = BETA_PRIOR_SD) -> float:
    """Bayesian (Vasicek) shrinkage of an OLS beta towards the prior by its sampling variance se2."""
    w = prior_sd ** 2 / (prior_sd ** 2 + max(se2, 0.0))
    return w * b + (1 - w) * prior


def rolling_betas(rets: list[float | None], brets: list[float | None], window: int = BETA_WINDOW,
                  min_obs: int = BETA_MIN_OBS) -> list[float | None]:
    """Per bar: the shrunk OLS beta of the share against the benchmark from the paired returns of the previous
    `window` bars (the bar itself excluded, so a move does not lower its own excess), None with fewer than min_obs pairs."""
    out: list[float | None] = [None] * len(rets)
    q: deque = deque()
    sx = sy = sxx = syy = sxy = 0.0
    for i in range(len(rets)):
        while q and q[0][0] < i - window:
            _, x, y = q.popleft()
            sx, sy, sxx, syy, sxy = sx - x, sy - y, sxx - x * x, syy - y * y, sxy - x * y
        n = len(q)
        if n >= max(min_obs, 3):
            vxx = sxx - sx * sx / n
            if vxx > 1e-12:
                vxy, vyy = sxy - sx * sy / n, syy - sy * sy / n
                b = vxy / vxx
                out[i] = shrink_beta(b, max(vyy - b * vxy, 0.0) / (n - 2) / vxx)
        r, x = rets[i], brets[i]
        if r is not None and x is not None:
            q.append((i, x, r))
            sx, sy, sxx, syy, sxy = sx + x, sy + r, sxx + x * x, syy + r * r, sxy + x * r
    return out


@dataclass
class Day:
    ret: float | None
    bret: float | None
    excess: float | None
    sigma: float | None
    threshold: float | None
    beta: float | None = None     # the beta used for the excess (None: no benchmark that day)

    @property
    def abnormal(self) -> bool:
        return self.excess is not None and self.threshold is not None and abs(self.excess) >= self.threshold

    @property
    def z(self) -> float | None:
        return self.excess / self.sigma if self.excess is not None and self.sigma else None


def day_stats(rets: list[float | None], brets: list[float | None], betas: list[float | None] | None = None) -> list[Day]:
    """Excess return, its volatility over the previous WINDOW bars and the threshold, per bar. betas (rolling_betas):
    the share's beta per bar; None or a missing value means beta 1."""
    bt = [(betas[i] if betas and betas[i] is not None else 1.0) for i in range(len(rets))]
    ex = [None if r is None else (r - k * b if b is not None else r) for r, b, k in zip(rets, brets, bt)]
    out = []
    for i, (r, b, e) in enumerate(zip(rets, brets, ex)):
        hist = [x for x in ex[max(0, i - WINDOW):i] if x is not None]
        sigma = statistics.stdev(hist) if len(hist) >= MIN_OBS else None
        out.append(Day(r, b if r is not None else None, e, sigma, max(MIN_MOVE, SIGMAS * sigma) if sigma is not None else None,
                       bt[i] if r is not None and b is not None else None))
    return out


def excess_days(bars: list[tuple[date, float, float | None]], levels: list[tuple[date, float]],
                beta: bool | None = None) -> list[Day]:
    """day_stats of (date, close, adj_close) bars against index levels, with the rolling beta where enabled."""
    rets = returns(bars)
    dates = [b[0] for b in bars]
    brets = benchmark_returns(dates, levels)
    use = beta_enabled() if beta is None else beta
    # the beta only from pairs whose share and index returns span exactly the same two trading days: a stale level
    # (an index holiday the share traded through, a level not loaded yet) would pair returns of different periods
    return day_stats(rets, brets, rolling_betas(rets, benchmark_returns(dates, levels, max_stale=0)) if use and levels else None)


# ---------------------------------------------------------------- base rate and lift


def relevant(items: list[dict], routine: tuple[str, ...] | list[str] = ROUTINE_EVENT_TYPES) -> list[dict]:
    """Headlines that can carry information about a move: routine disclosures left out."""
    return [n for n in items if (n.get("event_type") or "") not in routine]


def news_rates(days: list[Day], buckets: list[list[dict]], start: int = 0,
               routine: tuple[str, ...] | list[str] = ROUTINE_EVENT_TYPES, skip: set[int] | frozenset[int] = frozenset()) -> dict:
    """Over the judged bars from index start on (a threshold and an excess exist): days with an abnormal move and normal
    days, each with how many had a relevant headline on the day or the day before (the window that explains a move).
    Bars in skip (reporting days: a results release on the bar or the bar before) count on neither side, so the base
    rate and the lift describe the days outside the reporting calendar."""
    out = {"move_days": 0, "move_news_days": 0, "base_days": 0, "base_news_days": 0}
    for i in range(max(start, 0), len(days)):
        d = days[i]
        if d.threshold is None or d.excess is None or i in skip:
            continue
        news = bool(relevant(buckets[i], routine) or (i and relevant(buckets[i - 1], routine)))
        k = "move" if d.abnormal else "base"
        out[f"{k}_days"] += 1
        out[f"{k}_news_days"] += news
    return out


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float] | None:
    """95 % Wilson interval of a share k/n."""
    if n <= 0:
        return None
    p = k / n
    den = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, mid - half), min(1.0, mid + half)


def risk_ratio(a: int, n1: int, b: int, n0: int, z: float = Z95) -> dict | None:
    """P(news | move) / P(news | no move) = (a/n1) / (b/n0) with the 95 % interval of the log method (Katz); a zero
    cell adds 0.5 to every cell (Haldane), so the ratio stays finite and the interval wide."""
    if n1 <= 0 or n0 <= 0:
        return None
    if a == 0 or b == 0:
        a, b, n1, n0 = a + 0.5, b + 0.5, n1 + 1, n0 + 1
    rr = (a / n1) / (b / n0)
    se = math.sqrt(max(1 / a - 1 / n1 + 1 / b - 1 / n0, 0.0))
    return {"lift": rr, "ci_low": rr * math.exp(-z * se), "ci_high": rr * math.exp(z * se)}


def mh_risk_ratio(strata: list[tuple[int, int, int, int]], z: float = Z95) -> dict | None:
    """Mantel-Haenszel risk ratio over strata (a, n1, b, n0) with the Greenland-Robins variance of its log."""
    num = den = var = 0.0
    for a, n1, b, n0 in strata:
        n = n1 + n0
        if n <= 0:
            continue
        num += a * n0 / n
        den += b * n1 / n
        var += (n1 * n0 * (a + b) - a * b * n) / (n * n)
    if num <= 0 or den <= 0:
        return None
    rr = num / den
    se = math.sqrt(max(var, 0.0) / (num * den))
    return {"lift": rr, "ci_low": rr * math.exp(-z * se), "ci_high": rr * math.exp(z * se)}


def rates_summary(move_days: int, move_news_days: int, base_days: int, base_news_days: int,
                  strata: list[tuple[int, int, int, int]] | None = None) -> dict:
    """Base rate, P(news | move) and the lift with intervals; with strata the lift is pooled (Mantel-Haenszel)."""
    br = base_news_days / base_days if base_days else None
    pm_ = move_news_days / move_days if move_days else None
    lift = mh_risk_ratio(strata) if strata is not None else risk_ratio(move_news_days, move_days, base_news_days, base_days)
    wb, wm = wilson(base_news_days, base_days), wilson(move_news_days, move_days)
    return {"base_days": base_days, "base_news_days": base_news_days, "base_rate": br,
            "base_rate_ci": list(wb) if wb else None, "move_days": move_days, "move_news_days": move_news_days,
            "news_given_move": pm_, "news_given_move_ci": list(wm) if wm else None,
            "lift": lift["lift"] if lift else None, "lift_ci": [lift["ci_low"], lift["ci_high"]] if lift else None,
            "lift_significant": bool(lift and (lift["ci_low"] > 1 or lift["ci_high"] < 1))}


def bucket_news(bar_dates: list[date], news: list[dict]) -> list[list[dict]]:
    """Headlines per bar: a headline belongs to the first bar on or after its effective trading day (a holiday the
    calendar did not know moves it to the next bar that exists). Headlines after the last bar wait for the next run."""
    out: list[list[dict]] = [[] for _ in bar_dates]
    for n in news:
        d = n.get("effective_trading_day")
        if d is None:
            continue
        i = bisect_left(bar_dates, d)
        if i < len(bar_dates):
            out[i].append(n)
    return out


def rank_key(n: dict):
    """Higher is more important: importance (0-1 where scored), the issuer's own release, credibility, confidence, earlier."""
    imp, cred = n.get("importance"), n.get("credibility")
    pub = n["published_at"]
    return (imp if imp is not None else -1.0, n.get("source_key") in ISSUER_SOURCES, cred if cred is not None else -1.0,
            n.get("match_confidence") or 0.0, -pub.timestamp() if isinstance(pub, datetime) else 0.0)


def story_units(items: list[dict]) -> list[dict]:
    """One entry per story: its most important item among these, carrying the story's importance where that is higher.
    Items without a story (not clustered yet) stand alone."""
    groups: dict = {}
    for n in items:
        groups.setdefault(n.get("story_id") or ("item", n["id"]), []).append(n)
    out = []
    for g in groups.values():
        top = max(g, key=rank_key)
        si = top.get("story_importance")
        if si is not None and (top.get("importance") is None or si > top["importance"]):
            top = {**top, "importance": si}
        out.append(top)
    return out


def outlet_count(items: list[dict]) -> int:
    """Distinct publishers (publisher family where scored, else the outlet name); within a story, families beyond the
    story's publisher count are syndicated copies and do not count."""
    fams: set[str] = set()
    extra = 0
    per_story: dict[str, set[str]] = {}
    pubs: dict[str, int] = {}
    for n in items:
        f = n.get("publisher_family") or (n.get("source_name") or "").lower()
        fams.add(f)
        if n.get("story_id") and n.get("story_publishers"):
            per_story.setdefault(n["story_id"], set()).add(f)
            pubs[n["story_id"]] = n["story_publishers"]
    for sid, fs in per_story.items():
        extra += max(0, len(fs) - pubs[sid])
    return len(fams) - extra


def best_news(items: list[dict]) -> dict | None:
    return max(story_units(items), key=rank_key) if items else None


def important_day(items: list[dict]) -> bool:
    """An issuer release, an importance of IMPORTANCE_MIN or more, or BURST_OUTLETS distinct publishers."""
    if any(n.get("importance") is not None and n["importance"] >= IMPORTANCE_MIN for n in story_units(items)):
        return True
    if any(n.get("source_key") in ISSUER_SOURCES for n in items):
        return True
    return outlet_count(items) >= BURST_OUTLETS


def followup(buckets: list[list[dict]], i: int, detected_at: datetime | None,
             routine: tuple[str, ...] | list[str] = ROUTINE_EVENT_TYPES) -> dict:
    """The follow-up of a silent divergence at bar i: the first relevant headline after detection (lag 0: a headline of
    the move's own days indexed after detection), and whether one came within 1 and 3 trading days (None: not yet
    known). Routine disclosures (voting rights, directors' dealings) do not count."""
    late: list[tuple[int, dict]] = []
    if detected_at is not None:
        for j in (i - 1, i):
            if j >= 0:
                late += [(0, n) for n in relevant(buckets[j], routine) if n.get("fetched_at") and n["fetched_at"] > detected_at]
    for k in range(1, max(FOLLOWUP) + 1):
        if i + k < len(buckets):
            late += [(k, n) for n in relevant(buckets[i + k], routine)]
    first = min(late, key=lambda x: (x[0], x[1]["published_at"])) if late else None
    out = {"later_news_id": first[1]["id"] if first else None, "later_lag_days": first[0] if first else None}
    for k in FOLLOWUP:
        name = f"followup_{k}d"
        if first is not None and first[0] <= k:
            out[name] = True
        else:
            out[name] = False if i + k < len(buckets) else None
    return out


def earnings_days(releases: list[dict]) -> list[dict]:
    """The reporting days among results releases ({kind: ER|IR|AR, effective_trading_day, ...}), in date order: an
    earnings release always counts; an interim or annual report counts unless an earnings release came on the same day
    or up to EARNINGS_SAME_SEASON_DAYS before it; a release within EARNINGS_DUPLICATE_DAYS after a counted one is a
    version of it."""
    rel = sorted((r for r in releases if r.get("effective_trading_day")), key=lambda r: (r["effective_trading_day"], r["kind"] != "ER"))
    ers = [r["effective_trading_day"] for r in rel if r["kind"] == "ER"]
    out: list[dict] = []
    for r in rel:
        d = r["effective_trading_day"]
        if r["kind"] != "ER" and any(0 <= (d - e).days <= EARNINGS_SAME_SEASON_DAYS for e in ers):
            continue
        if out and (d - out[-1]["effective_trading_day"]).days <= EARNINGS_DUPLICATE_DAYS:
            continue
        out.append(r)
    return out


def earnings_at(buckets: list[list[dict]], i: int) -> dict | None:
    """The reporting day behind a move at bar i: a release that reached the market on that bar or on the bar before."""
    for j in (i, i - 1):
        if 0 <= j < len(buckets) and buckets[j]:
            return buckets[j][0]
    return None


def choose_benchmark(member_codes: list[str], country: str | None, indices: dict[str, tuple[str, int]],
                     with_levels: set[str], listing_country: str | None = None) -> str | None:
    """The benchmark index, in this order: the highest-ranked index the company is a member of; the main index of the
    country whose exchange the prices come from (a Cayman company quoted in Hong Kong moves with the Hang Seng, one
    quoted on Nasdaq with the S&P 500); the main index of the company's country; the European one for a European
    company. The main index of a country is its index with the lowest sort order (app.indices.INDICES).

    indices: code -> (region, sort_order); with_levels: codes that have stored levels."""
    usable = [c for c in member_codes if c in with_levels and c in indices]
    if usable:
        return min(usable, key=lambda c: indices[c][1])
    from app.indices import EU_COUNTRIES
    for region in ((listing_country or "").upper(), (country or "").upper(),
                   "EU" if (country or "").upper() in EU_COUNTRIES else None):
        if not region:
            continue
        cands = [c for c, (r, _) in indices.items() if r == region and c in with_levels]
        if cands:
            return min(cands, key=lambda c: indices[c][1])
    return None


def pearson(x: list[float], y: list[float]) -> float | None:
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if sxx <= 0 or syy <= 0:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / math.sqrt(sxx * syy)


def fisher_ci(r: float, n: int, zcrit: float = 1.959964) -> tuple[float, float] | None:
    """95 % interval of a Pearson r by the Fisher z-transform."""
    if n <= 3 or r is None:
        return None
    rc = max(-0.999999, min(0.999999, r))
    z, se = math.atanh(rc), 1 / math.sqrt(n - 3)
    return math.tanh(z - zcrit * se), math.tanh(z + zcrit * se)


def lead_lag(counts: list[int], excess: list[float | None], max_lag: int = LEAD_LAG_MAX, min_n: int = LEAD_LAG_MIN_N) -> dict:
    """Daily headline count against the absolute excess return, lag -max_lag..+max_lag (positive: news first).

    Only a lag with n >= min_n whose 95 % interval excludes 0 counts as a finding; otherwise the result says so."""
    rows = []
    for lag in range(-max_lag, max_lag + 1):
        xs, ys = [], []
        for t in range(len(counts)):
            u = t + lag
            if 0 <= u < len(excess) and excess[u] is not None:
                xs.append(float(counts[t]))
                ys.append(abs(excess[u]))
        r = pearson(xs, ys)
        ci = fisher_ci(r, len(xs)) if r is not None else None
        rows.append({"lag": lag, "n": len(xs), "r": r, "ci_low": ci[0] if ci else None, "ci_high": ci[1] if ci else None,
                     "significant": bool(ci and len(xs) >= min_n and (ci[0] > 0 or ci[1] < 0))})
    sig = [x for x in rows if x["significant"]]
    best = max(sig, key=lambda x: abs(x["r"])) if sig else None
    return {"lags": rows, "best": best, "min_n": min_n, "enough_data": any(x["n"] >= min_n and x["r"] is not None for x in rows)}


# ---------------------------------------------------------------- database


def index_table(conn) -> tuple[dict[str, tuple[str, int]], set[str]]:
    idx = {r["code"]: (r["region"], r["sort_order"]) for r in conn.execute("select code, region, sort_order from indices")}
    with_levels = {r["index_code"] for r in conn.execute("select distinct index_code from index_levels")}
    return idx, with_levels


def benchmark_for(conn, cid: str, idx=None) -> str | None:
    idx = idx or index_table(conn)
    from app.prices import MIC_COUNTRY
    r = conn.execute("""select c.country_code, coalesce(array_agg(m.index_code) filter (where m.index_code is not null), '{}') as codes,
                               (select ps.mic from price_symbols ps where ps.company_id = c.id) as mic
                        from companies c left join index_members m on m.company_id = c.id where c.id = %s group by c.id""", (cid,)).fetchone()
    if not r:
        return None
    return choose_benchmark(list(r["codes"]), r["country_code"], *idx, listing_country=MIC_COUNTRY.get(r["mic"] or ""))


def load_levels(conn, code: str, since: date) -> list[tuple[date, float]]:
    """Index closes per date from the best provider that has them (app.indices.levels_by_date), whichever provider the
    share's own prices come from."""
    from app.indices import levels_by_date
    return levels_by_date(conn, code, since)


def align_news(conn, batch: int = 5000, max_rows: int = 200_000) -> set[str]:
    """Sets news_items.effective_trading_day for headlines of companies with prices; returns the companies touched."""
    touched: set[str] = set()
    done = 0
    while done < max_rows:
        rows = conn.execute(
            """select n.id, n.company_id::text as cid, n.published_at, ps.mic, c.country_code
               from news_items n join price_symbols ps on ps.company_id = n.company_id and ps.status = 'ok'
               join companies c on c.id = n.company_id
               where n.effective_trading_day is null limit %s""", (batch,)).fetchall()
        if not rows:
            break
        with conn.cursor() as cur:
            cur.executemany("update news_items set effective_trading_day = %s where id = %s",
                            [(effective_trading_day(r["published_at"], r["mic"], r["country_code"]), r["id"]) for r in rows])
        conn.commit()
        touched |= {r["cid"] for r in rows}
        done += len(rows)
    return touched


def due_companies(conn, touched: set[str], slug: str | None, limit: int, force: bool = False) -> list[dict]:
    """Companies with prices and newer bars or headlines than at their last run (force: due or not)."""
    return conn.execute(
        """select ps.company_id::text as cid, ps.provider, ps.mic, c.country_code, st.last_bar_date, st.last_news_at, lb.d as max_bar, ln.p as max_news,
                  coalesce(st.rules, 1) as rules
           from price_symbols ps join companies c on c.id = ps.company_id and c.merged_into_id is null
           left join price_move_state st on st.company_id = ps.company_id
           left join lateral (select max(b.date) as d from price_bars b where b.company_id = ps.company_id and b.provider = ps.provider) lb on true
           left join lateral (select max(n.published_at) as p from news_items n where n.company_id = ps.company_id) ln on true
           where ps.status = 'ok' and lb.d is not null and (%(slug)s::text is null or c.slug = %(slug)s)
             and (st.company_id is null or lb.d > st.last_bar_date or ln.p > coalesce(st.last_news_at, '-infinity')
                  or coalesce(st.rules, 1) < %(rules)s or ps.company_id = any(%(touched)s::uuid[]) or %(force)s)
           order by st.company_id is null, c.name limit %(limit)s""",
        {"slug": slug, "touched": list(touched), "limit": limit, "force": force, "rules": RULES}).fetchall()


MOVE_COLS = ("ret", "benchmark_code", "benchmark_ret", "excess_ret", "sigma", "threshold", "news_id", "news_count", "provider",
             "later_news_id", "later_lag_days", "followup_1d", "followup_3d", "beta", "earnings_date", "earnings_kind", "earnings_filing_id")
NO_EARNINGS = {"earnings_date": None, "earnings_kind": None, "earnings_filing_id": None}


def load_releases(conn, cid: str, since: date, mic: str | None, country: str | None) -> list[dict]:
    """The company's results releases (filings of EARNINGS_TYPES) from since on, with the trading day they reach the
    market (same session rule as headlines)."""
    rows = conn.execute(
        """select f.id::text as filing_id, t.code as kind, f.released_at from filings f join filing_types t on t.id = f.filing_type_id
           where f.company_id = %s and t.code = any(%s) and f.withdrawn_at is null and f.released_at >= %s""",
        (cid, list(EARNINGS_TYPES), since)).fetchall()
    return [{**r, "effective_trading_day": effective_trading_day(r["released_at"], mic, country)} for r in rows]


def process_company(conn, comp: dict, history_start: date, idx, now: datetime | None = None) -> dict:
    """Detect, classify and follow up the moves of one company; writes price_move_events and price_move_state."""
    now = now or datetime.now(UTC)
    cid = comp["cid"]
    # first run, or computed under older rules (e.g. before reporting days): the whole history
    fresh = not comp.get("last_bar_date") or comp.get("rules", RULES) < RULES
    from_date = history_start if fresh else comp["last_bar_date"] - timedelta(days=RECOMPUTE_DAYS)
    pend = conn.execute("""select min(date) as d from price_move_events where company_id = %s and kind = 'silent_divergence'
                           and followup_3d is null""", (cid,)).fetchone()["d"]
    if pend and pend < from_date:
        from_date = pend
    use_beta, routine = beta_enabled(), routine_types()
    # the base rate needs the last BASE_WINDOW bars judged: start that far back even when only a few days are recomputed
    stats_from = min(from_date, (comp.get("max_bar") or now.date()) - timedelta(days=BASE_WINDOW_DAYS))
    load_from = stats_from - timedelta(days=LOAD_MARGIN_DAYS + (BETA_MARGIN_DAYS if use_beta else 0))
    bars = conn.execute("""select date, close::float8 as close, adj_close::float8 as adj from price_bars
                           where company_id = %s and provider = %s and date >= %s order by date""",
                        (cid, comp["provider"], load_from)).fetchall()
    bench = benchmark_for(conn, cid, idx)
    stats = {"moves": 0, "info": 0}
    if len(bars) < 2:
        return stats
    dates = [b["date"] for b in bars]
    levels = load_levels(conn, bench, load_from) if bench else []
    days = excess_days([(b["date"], b["close"], b["adj"]) for b in bars], levels, beta=use_beta)
    news = conn.execute(
        """select n.id::text, n.published_at, n.fetched_at, n.effective_trading_day, n.source_key, n.source_name, n.title,
                  n.event_type,
                  n.match_confidence, (n.importance / 100.0)::float8 as importance, (n.credibility / 100.0)::float8 as credibility,
                  n.story_id::text as story_id, n.publisher_family, (s.importance / 100.0)::float8 as story_importance,
                  s.publisher_count as story_publishers
           from news_items n left join news_stories s on s.id = n.story_id
           where n.company_id = %s and n.effective_trading_day >= %s and n.match_confidence >= %s
             and coalesce(n.event_type, '') <> all(%s)""",
        (cid, stats_from - timedelta(days=MAX_GAP_DAYS), NEWS_MIN_CONFIDENCE, list(EXCLUDED_EVENT_TYPES))).fetchall()
    buckets = bucket_news(dates, news)
    releases = earnings_days(load_releases(conn, cid, load_from - timedelta(days=EARNINGS_SAME_SEASON_DAYS + 7),
                                           comp.get("mic"), comp.get("country_code")))
    ebuckets = bucket_news(dates, releases)
    report_bars = {i for i in range(len(dates)) if earnings_at(ebuckets, i)}
    rates = news_rates(days, buckets, max(0, len(dates) - BASE_WINDOW), routine, skip=report_bars)
    existing = {(r["date"], r["kind"] == "news_without_move"): r for r in conn.execute(
        "select id, date, kind, detected_at from price_move_events where company_id = %s and date >= %s", (cid, from_date))}
    keep: set[tuple[date, bool]] = set()
    with conn.cursor() as cur:
        for i, d in enumerate(dates):
            if d < from_date:
                continue
            day = days[i]
            base = {"ret": day.ret, "benchmark_code": bench if day.bret is not None else None, "benchmark_ret": day.bret,
                    "excess_ret": day.excess, "sigma": day.sigma, "threshold": day.threshold, "provider": comp["provider"],
                    "beta": day.beta}
            if day.abnormal:
                ex = existing.get((d, False))
                cut = ex["detected_at"] if ex else now
                window = buckets[i] + (buckets[i - 1] if i else [])
                known = [n for n in window if not n.get("fetched_at") or n["fetched_at"] <= cut]
                er = earnings_at(ebuckets, i)
                if er:   # the calendar decides, whenever the release was filed
                    kind = "earnings_move"
                elif ex and ex["kind"] != "earnings_move":   # the news kinds keep what was known at detection
                    kind = ex["kind"]
                else:
                    kind = "explained" if known else "silent_divergence"
                top = best_news(known or window) if kind in ("explained", "earnings_move") and window else None
                row = {**base, "news_id": top["id"] if top else None, "news_count": len(story_units(known)), "later_news_id": None,
                       "later_lag_days": None, "followup_1d": None, "followup_3d": None, **NO_EARNINGS}
                if er:
                    row.update(earnings_date=er["effective_trading_day"], earnings_kind=er["kind"], earnings_filing_id=er["filing_id"])
                if kind == "silent_divergence":
                    row.update(followup(buckets, i, cut, routine))
                _upsert(cur, cid, d, kind, row, ex, now)
                keep.add((d, False))
                stats["moves"] += 1
            elif i + 1 < len(dates) and day.sigma is not None and not days[i + 1].abnormal and buckets[i] and important_day(buckets[i]):
                top = best_news(buckets[i])
                row = {**base, "news_id": top["id"], "news_count": len(story_units(buckets[i])), "later_news_id": None, "later_lag_days": None,
                       "followup_1d": None, "followup_3d": None, **NO_EARNINGS}
                _upsert(cur, cid, d, "news_without_move", row, existing.get((d, True)), now)
                keep.add((d, True))
                stats["info"] += 1
        # moves that are no longer abnormal after a price revision, and info days that no longer qualify
        last_judged = dates[-2] if len(dates) > 1 else dates[-1]
        stale = [r["id"] for k, r in existing.items() if k not in keep and (r["date"] <= dates[-1] if not k[1] else r["date"] <= last_judged)]
        if stale:
            cur.execute("delete from price_move_events where id = any(%s)", (stale,))
        last_beta = next((d.beta for d in reversed(days) if d.beta is not None), None)
        cur.execute(
            """insert into price_move_state (company_id, last_bar_date, last_news_at, benchmark_code, rules, computed_at, beta,
                                             move_days, move_news_days, base_days, base_news_days)
               values (%(cid)s, %(last)s, %(news)s, %(bench)s, %(rules)s, now(), %(beta)s, %(move_days)s, %(move_news_days)s,
                       %(base_days)s, %(base_news_days)s)
               on conflict (company_id) do update set last_bar_date = excluded.last_bar_date, last_news_at = excluded.last_news_at,
                 benchmark_code = excluded.benchmark_code, rules = excluded.rules, computed_at = now(), beta = excluded.beta,
                 move_days = excluded.move_days, move_news_days = excluded.move_news_days, base_days = excluded.base_days,
                 base_news_days = excluded.base_news_days""",
            {"cid": cid, "last": dates[-1], "news": comp.get("max_news") or max((n["published_at"] for n in news), default=None),
             "bench": bench, "rules": RULES, "beta": last_beta, **rates})
    conn.commit()
    return stats


def _upsert(cur, cid: str, d: date, kind: str, row: dict, existing: dict | None, now: datetime) -> None:
    vals = [row[c] for c in MOVE_COLS]
    if existing:
        sets = ", ".join(f"{c} = %s" for c in MOVE_COLS)
        cur.execute(f"update price_move_events set kind = %s, {sets}, updated_at = now() where id = %s", (kind, *vals, existing["id"]))
    else:
        cur.execute(f"""insert into price_move_events (company_id, date, kind, {', '.join(MOVE_COLS)}, detected_at)
                        values (%s, %s, %s, {', '.join(['%s'] * len(MOVE_COLS))}, %s)""", (cid, d, kind, *vals, now))


def run(conn, *, slug: str | None = None, limit: int = 3000, history_days: int = 730, max_minutes: float = 30,
        levels: bool = True, log=print) -> dict:
    started = time.monotonic()
    if levels:   # by hand; the worker loads them in its own job (index_levels) right after the prices
        from app.indices import refresh_levels
        n = refresh_levels(conn, log=log)
        if n:
            log(f"index levels: {n} rows")
    touched = align_news(conn)
    idx = index_table(conn)
    todo = due_companies(conn, touched, slug, limit, force=bool(slug))
    conn.commit()
    history_start = date.today() - timedelta(days=history_days)
    out = {"companies": 0, "moves": 0, "info": 0, "aligned_companies": len(touched), "due": len(todo)}
    for comp in todo:
        if time.monotonic() - started > max_minutes * 60:
            log("time budget used up; the rest follows next run")
            break
        s = process_company(conn, comp, history_start, idx)
        out["companies"] += 1
        out["moves"] += s["moves"]
        out["info"] += s["info"]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--company", help="slug: this company only (recomputed whether due or not)")
    ap.add_argument("--limit", type=int, default=3000)
    ap.add_argument("--history-days", type=int, default=730, help="first run of a company: how far back")
    ap.add_argument("--max-minutes", type=float, default=30)
    ap.add_argument("--no-levels", action="store_true", help="do not refresh index levels from the price provider")
    a = ap.parse_args(argv)
    from app.db import connect
    with connect() as conn:
        out = run(conn, slug=a.company, limit=a.limit, history_days=a.history_days, max_minutes=a.max_minutes, levels=not a.no_levels)
    print(f"price moves: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
