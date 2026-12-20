"""Trend radar early signals: research papers and media headlines per theme and month, and the hype phase of each theme.

    python -m app.trends.signals                    # fetch what is new (arXiv, media feeds), recount, phases
    python -m app.trends.signals --max-minutes 60   # time budget for fetching (backfill continues next run)
    python -m app.trends.signals --no-fetch         # recount and phases from what is stored

Signals for every topic of app.trends (app.trends.topics: annual-report passages grouped by meaning), matched by
meaning, no word list written by hand:
  * Matching: a paper or headline is embedded with the model of app.embed (multilingual, 384 dimensions) and belongs to
    the topic whose centre (trend_themes.centroid) lies nearest, when it lies at least as close to that centre as the
    topic's own least close counted report passage (min trend_mentions.closeness: the topic's own membership bound).
    One topic per text. Vectors are cached on disk (data/trend_signals/*.npz, keyed by blake2b of the text, the pattern
    of app.trends._reference_vectors, whose headline cache is read as well), so a text is embedded once.
  1. research: arXiv papers (title and the first sentence of the abstract) by month of first submission
     (app.trends.sources.arxiv: OAI-PMH bulk metadata, CC0, kept locally), as a share of the papers of that month, so
     that the growth of arXiv itself is not read as growth of the topic. Embedding all ~1 million papers of 36 months
     on the CPU would take a day, so a fixed random sample is embedded: the papers whose id hashes to 0 modulo SAMPLE
     (the same papers every run). Shares are estimated on the sample; counts are sample counts (x SAMPLE for all arXiv).
  2. media: headlines from tech and business news feeds (app.trends.sources.media), headline and teaser, as a share of
     all stored headlines of the month, and the mean headline tone (app.sentiment, the lexicon of news_sentiment). Media growth, peak and tone compare only the panel feeds, those with stored headlines in nearly every
     month of the window (panel_sources), so that a feed added later is not read as a rise of every theme it
     covers; the monthly series shows all feeds.
  3. reports: the share of companies naming the theme in their annual reports and its year-on-year change (trend_stats,
     scope 'all'), and the share of its passages that stand in the risk section.
Counts are keyed by the topic's signature (trend_themes.signature: its key phrases, stable when a rebuild finds the
same topic), and per megatrend (trend_themes.parent -> trend_megatrends, key "mega:<signature>": the sum of its
topics; its report breadth from the companies naming any of its topics). Every run recounts all months from the
stored papers, headlines and cached vectors (idempotent). Phases are decided among topics, and among megatrends,
separately (their own quantiles).

Hype phase (phase_of, pure): the curves of each theme are reduced to a few numbers (metrics); every threshold is a
quantile of that number over all themes with enough data (thresholds), never a fixed constant:
  * trigger  - research share rising, media not rising, reports not broadening
  * peak     - media share rising, reports still narrow (breadth below the median), headline tone high
  * trough   - media share well below its own peak (3-month share / peak low) with the peak at least PEAK_GAP months
               back, tone falling, risk-section share of the report passages rising
  * slope    - reports broadening (net share of the panel starting to name it), media steady
  * plateau  - reports broad (breadth at least the 2/3 quantile), report change small (absolute change at most the
               median), media not rising
"Rising"/"high" means at least the 75th percentile (2/3 for breadth) AND above the median AND, for changes, above zero;
"falling"/"low" the mirror image at the 25th percentile. The median test keeps ties (many themes with the same number,
e.g. no change at all) from counting as movement; "steady" is neither rising nor falling.
A phase counts only when every one of its inputs is known; the phase with the largest share of conditions that hold
wins (ties: more conditions held, then the patterns of movement before the steady states: trough, peak, trigger, slope,
plateau; plateau's "media not rising" also holds in a trough).
Below MIN_FIT of its conditions, or when research and media are both too thin (fewer than MIN_HITS papers and
headlines in the last 24 complete months), the phase is "unknown", and the reasons say why. Every decision carries its
reasons: each condition with the theme's number, the threshold and whether it holds.
"""
from __future__ import annotations

import argparse
import hashlib
import heapq
import json
import math
import os
import re
import time
from collections import defaultdict
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np

from app.trends import LATE_PANEL, MIN_PANEL

WINDOW_MONTHS = 36
RECENT = 12                  # research growth: last 12 complete months against the 12 before
MEDIA_RECENT = 6             # media growth: last 6 complete months against the 12 before
MEDIA_BEFORE = 12
PEAK_GAP = 3                 # a media peak at least this many months back counts as past
MIN_HITS = 10                # papers (or headlines) in the last 24 complete months below which a signal is too thin
MIN_TONE = 5                 # headlines in a tone window below which the tone is unknown
MIN_MONTH_TOTAL = 50         # a month with fewer stored headlines than this is not a media month (feed gaps)
PANEL_COVERAGE = 0.9         # a feed is in the media panel when it has headlines in this share of the window's months
MIN_FIT = 2 / 3              # share of a phase's conditions that must hold
EVIDENCE = 5
MATCH_Q = 0.9                # source_floors: the closest 10 % of a source's texts sit at the median topic's floor
SAMPLE = 16                  # one arXiv paper in SAMPLE is embedded (a fixed hash sample; ~1,600 a month)
DIM = 384
CACHE = Path(os.environ.get("TREND_SIGNALS_DIR") or Path(__file__).resolve().parents[2] / "data" / "trend_signals")
LEAD_CACHE = Path(__file__).resolve().parents[2] / "data" / "trends"     # app.trends._reference_vectors
PHASES = ("trough", "peak", "trigger", "slope", "plateau")   # tie order: patterns of movement before the steady states


# ───────────────────────── matching by meaning (pure) ─────────────────────────

def theme_key(label: str) -> str:
    return " ".join(label.lower().split())


def topic_key(t: dict) -> str:
    """The key a topic's history is kept by: its signature, else its label (a theme list without signatures). Pure."""
    return t.get("signature") or "label:" + theme_key(t["label"])


def mega_key(signature: str | None, mid: int) -> str:
    return "mega:" + (signature or str(mid))


def in_sample(arxiv_id: str) -> bool:
    """True for the fixed 1/SAMPLE of papers that are embedded. Pure."""
    return int.from_bytes(hashlib.blake2b(arxiv_id.encode(), digest_size=4).digest(), "big") % SAMPLE == 0


_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


def paper_text(title: str, abstract: str) -> str:
    """Title and first sentence of the abstract: what the paper is about, short enough for one embedding window. Pure."""
    first = _SENTENCE.split(abstract or "", maxsplit=1)[0][:400]
    return f"{title}. {first}" if first else title


def headline_text(title: str, teaser: str | None) -> str:
    """The text a headline is embedded as (the form app.trends._reference_vectors caches). Pure."""
    return title + (". " + teaser if teaser else "")


def text_key(text: str) -> str:
    return hashlib.blake2b(text.encode(), digest_size=12).hexdigest()


def assign(vecs: np.ndarray, centroids: np.ndarray, floors: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(topic index or -1, cosine) per row: the nearest topic centre, kept when the text lies at least as close as that
    topic's floor. Rows of NaN (not embedded) get -1. Pure."""
    if not len(vecs) or not len(centroids):
        return np.full(len(vecs), -1, dtype=np.int64), np.zeros(len(vecs), dtype=np.float32)
    sim = np.nan_to_num(vecs, nan=0.0) @ centroids.T
    a = sim.argmax(axis=1)
    best = sim[np.arange(len(vecs)), a]
    a = np.where((best >= floors[a]) & ~np.isnan(vecs).any(axis=1), a, -1)
    return a, best.astype(np.float32)


def source_floors(vecs: np.ndarray, centroids: np.ndarray, floors: np.ndarray) -> np.ndarray:
    """The topics' floors for one source of short texts. A headline or a paper title lies farther from every topic centre
    than a report passage (one sentence against a page; measured: passages 0.7-0.9, the closest headlines 0.5-0.7), so
    the report floors would match almost nothing. Each topic keeps its own strictness relative to the others, moved
    down by the distance between the two kinds of text: the median topic floor minus the MATCH_Q quantile of the
    source's nearest-topic similarities. Pure."""
    ok = ~np.isnan(vecs).any(axis=1) if len(vecs) else np.zeros(0, dtype=bool)
    if not ok.any() or not len(centroids):
        return floors
    nearest = (vecs[ok] @ centroids.T).max(axis=1)
    return floors - (float(np.median(floors)) - float(np.quantile(nearest, MATCH_Q)))


def floors_of(closeness: list[list[float]]) -> np.ndarray:
    """Per topic: the least closeness among its counted report passages (its own membership bound); a topic without
    any gets the median of the others. Pure."""
    own = [min(c) if c else None for c in closeness]
    known = [x for x in own if x is not None]
    med = float(np.median(known)) if known else 1.0
    return np.array([med if x is None else x for x in own], dtype=np.float32)


def month_add(m: date, k: int) -> date:
    y, mm = divmod(m.year * 12 + m.month - 1 + k, 12)
    return date(y, mm + 1, 1)


def window_start(today: date) -> date:
    return month_add(date(today.year, today.month, 1), -WINDOW_MONTHS)


# ───────────────────────── phases (pure) ─────────────────────────

def _share(hits: dict[date, int], totals: dict[date, int], months: list[date]) -> float | None:
    """Pooled share over `months` (+0.5 so that zero hits still has a finite log), None without totals. Pure."""
    t = sum(totals.get(m, 0) for m in months)
    if not t:
        return None
    return (sum(hits.get(m, 0) for m in months) + 0.5) / t


def metrics(research: dict[date, int], research_total: dict[date, int], media: dict[date, int], media_total: dict[date, int],
            tone: dict[date, float], reports: list[dict], last: date) -> dict:
    """The numbers the phase rule reads, for one theme. `last` is the last complete month; research/media/tone are
    {month: papers | headlines | tone sum}; reports are trend_stats rows of scope 'all' ordered by year. Pure."""
    m: dict = {}
    r_months = [month_add(last, -i) for i in range(24) if research_total.get(month_add(last, -i))]
    m["research_n"] = sum(research.get(x, 0) for x in r_months)
    if m["research_n"] >= MIN_HITS:
        now = _share(research, research_total, [month_add(last, -i) for i in range(RECENT)])
        before = _share(research, research_total, [month_add(last, -RECENT - i) for i in range(RECENT)])
        if now and before:
            m["research_growth"] = math.log(now / before)
            m["research_share"] = now
    md = [x for x in (month_add(last, -i) for i in range(WINDOW_MONTHS)) if media_total.get(x, 0) >= MIN_MONTH_TOTAL]
    m["media_n"] = sum(media.get(x, 0) for x in md if x > month_add(last, -24))
    if m["media_n"] >= MIN_HITS:
        recent = [x for x in md if x > month_add(last, -MEDIA_RECENT)]
        before = [x for x in md if month_add(last, -MEDIA_RECENT - MEDIA_BEFORE) < x <= month_add(last, -MEDIA_RECENT)]
        if recent and before:
            m["media_growth"] = math.log(_share(media, media_total, recent) / _share(media, media_total, before))
        # peak of the 3-month rolling share; how far the last 3 months stand below it
        roll, have = {}, set(md)
        for x in md:
            win = [month_add(x, -j) for j in range(3) if month_add(x, -j) in have]
            if len(win) == 3:
                roll[x] = _share(media, media_total, win)
        if roll:
            peak = max(roll, key=lambda x: (roll[x], x))
            cur = roll.get(max(roll))
            m["media_peak_month"] = peak.isoformat()
            m["media_peak_age"] = (last.year - peak.year) * 12 + last.month - peak.month
            m["media_vs_peak"] = cur / roll[peak] if roll[peak] else None

    def mean_tone(months):
        n = sum(media.get(x, 0) for x in months)
        return (sum(tone.get(x, 0.0) for x in months) / n, n) if n else (None, 0)
    t_now, n_now = mean_tone([month_add(last, -i) for i in range(MEDIA_RECENT)])
    t_before, n_before = mean_tone([month_add(last, -MEDIA_RECENT - i) for i in range(MEDIA_BEFORE)])
    if n_now >= MIN_TONE:
        m["tone"] = t_now
        if n_before >= MIN_TONE:
            m["tone_change"] = t_now - t_before
    rep = [r for r in reports if r.get("panel") and r["panel"] >= MIN_PANEL]
    # a year still being reported (panel under half the largest) is not read yet: the phase rests on full years, as the radar
    full = max((r["panel"] for r in rep), default=0)
    rep = [r for r in rep if r["panel"] >= LATE_PANEL * full]
    if rep:
        r = rep[-1]
        m["report_year"] = r["year"]
        m["breadth"] = r["companies"] / r["base"] if r["base"] else None
        m["report_change"] = (r["gained"] - r["lost"]) / r["panel"]
        if len(rep) >= 2 and r.get("risk_share") is not None and rep[-2].get("risk_share") is not None:
            m["risk_change"] = r["risk_share"] - rep[-2]["risk_share"]
    return m


QUANTILE_KEYS = ("research_growth", "media_growth", "media_vs_peak", "tone", "tone_change", "breadth", "report_change",
                 "risk_change", "abs_report_change")


def quantile(xs: list[float], q: float) -> float:
    s = sorted(xs)
    if not s:
        return float("nan")
    pos = q * (len(s) - 1)
    lo = int(pos)
    return s[lo] + (s[min(lo + 1, len(s) - 1)] - s[lo]) * (pos - lo)


def thresholds(all_metrics: list[dict]) -> dict:
    """Quantiles of every metric over the themes that have it. Pure."""
    out = {}
    for k in QUANTILE_KEYS:
        src = "report_change" if k == "abs_report_change" else k
        xs = [abs(m[src]) if k == "abs_report_change" else m[src] for m in all_metrics if m.get(src) is not None]
        if len(xs) >= 5:
            out[k] = {q: quantile(xs, q) for q in (0.25, 0.5, 2 / 3, 0.75)}
            out[k]["n"] = len(xs)
    return out


def _pct(x: float) -> str:
    return f"{x * 100:+.0f} %"


def _de_num(s: str) -> str:
    """A number written for the English text, with a decimal comma for the German one."""
    return s.replace(".", ",")


def phase_of(m: dict, th: dict) -> dict:
    """{phase, score, reasons[]} for one theme's metrics and the thresholds of all themes. Pure. Each reason's text is in
    English (text) and German (text_de); the API shows the one of the request's language."""
    def cond(metric, kind, q, text, floor=None):
        """kind: 'high' (>= quantile q and above the median, and above floor), 'low' (<= quantile q and below the
        median, and below floor), 'below' (< quantile q), 'at_most' (<= quantile q), 'not_high' / 'steady' (neither
        high nor, for steady, low at the 75th / 25th percentiles). Requiring "beyond the median" too keeps ties (many
        themes with the same number) from counting as rising or falling. text: (English, German)."""
        en, de = text
        v = m.get("report_change" if metric == "abs_report_change" else metric)
        t = th.get(metric, {})
        if v is None or q not in t:
            return {"metric": metric, "value": None, "threshold": t.get(q), "holds": None, "text": en + ": no data", "text_de": de + ": keine Daten"}
        v = abs(v) if metric == "abs_report_change" else v
        med = t[0.5]

        def high(qq):
            return v >= t[qq] and v > med and (floor is None or v > floor)

        def low(qq):
            return v <= t[qq] and v < med and (floor is None or v < floor)
        holds = {"high": lambda: high(q), "low": lambda: low(q), "below": lambda: v < t[q], "at_most": lambda: v <= t[q],
                 "not_high": lambda: not high(q), "steady": lambda: not high(0.75) and not low(0.25)}[kind]()
        return {"metric": metric, "value": round(v, 4), "threshold": round(t[q], 4), "quantile": round(q, 3), "test": kind,
                "holds": bool(holds), "text": en, "text_de": de}

    rg, mg = m.get("research_growth"), m.get("media_growth")
    rx = "x" + format(math.exp(rg), ".2f") if rg is not None else ""
    mx = "x" + format(math.exp(mg), ".2f") if mg is not None else ""
    r_up = f"research share {rx} in the last {RECENT} months against the {RECENT} before"
    r_up_de = f"Forschungsanteil {_de_num(rx)} in den letzten {RECENT} Monaten gegenüber den {RECENT} davor"
    m_up = f"media share {mx} in the last {MEDIA_RECENT} months against the {MEDIA_BEFORE} before"
    m_up_de = f"Medienanteil {_de_num(mx)} in den letzten {MEDIA_RECENT} Monaten gegenüber den {MEDIA_BEFORE} davor"
    br, rc = m.get("breadth"), m.get("report_change")
    br_s = f"{br * 100:.0f} %" if br is not None else "?"
    rc_s = _pct(rc) if rc is not None else "?"
    tone, tone_c = f"{m.get('tone', 0):+.2f}", f"{m.get('tone_change', 0):+.2f}"
    peak_m, vs_peak = str(m.get('media_peak_month', '?'))[:7], f"{m.get('media_vs_peak', 0) * 100:.0f} %"
    risk, year = _pct(m.get('risk_change', 0)), m.get('report_year', '?')
    conds = {
        "trigger": [
            cond("research_growth", "high", 0.75, (
                f"Rising in research: {r_up} (rising: at least the 75th percentile of all themes, above the median, and growing)",
                f"In der Forschung steigend: {r_up_de} (steigend: mindestens das 75. Perzentil aller Themen, über dem Median und wachsend)"), 0.0),
            cond("media_growth", "not_high", 0.75, (f"Not yet rising in the media: {m_up}", f"In den Medien noch nicht steigend: {m_up_de}")),
            cond("report_change", "not_high", 0.75, (f"Reports not yet broadening: net {rc_s} of the panel started naming it",
                                                     f"Berichte noch nicht breiter: netto {rc_s} des Panels nennen es neu")),
        ],
        "peak": [
            cond("media_growth", "high", 0.75, (
                f"Rising steeply in the media: {m_up} (at least the 75th percentile, above the median, and growing)",
                f"In den Medien stark steigend: {m_up_de} (mindestens das 75. Perzentil, über dem Median und wachsend)"), 0.0),
            cond("breadth", "below", 0.5, (f"Reports still narrow: {br_s} of companies name it (below the median theme)",
                                           f"Berichte noch schmal: {br_s} der Unternehmen nennen es (unter dem Median der Themen)")),
            cond("tone", "high", 0.75, (
                f"Upbeat headlines: mean tone {tone} in the last {MEDIA_RECENT} months (at least the 75th percentile)",
                f"Positive Schlagzeilen: mittlere Tonalität {_de_num(tone)} in den letzten {MEDIA_RECENT} Monaten (mindestens das 75. Perzentil)")),
        ],
        "trough": [
            cond("media_vs_peak", "low", 0.25, (
                f"Media fell from its peak ({peak_m}): the last 3 months stand at {vs_peak} of the peak (at most the 25th percentile)",
                f"Medien unter ihrem Höhepunkt ({peak_m}): die letzten 3 Monate liegen bei {vs_peak} des Höhepunkts (höchstens das 25. Perzentil)")),
            cond("tone_change", "low", 0.25, (
                f"Tone falling: {tone_c} against the {MEDIA_BEFORE} months before (at most the 25th percentile, and negative)",
                f"Tonalität fallend: {_de_num(tone_c)} gegenüber den {MEDIA_BEFORE} Monaten davor (höchstens das 25. Perzentil und negativ)"), 0.0),
            cond("risk_change", "high", 0.75, (
                f"More often named as a risk: the risk-section share of its report passages changed {risk} year on year (at least the 75th percentile, and rising)",
                f"Häufiger als Risiko genannt: der Anteil seiner Berichtspassagen im Risikoteil änderte sich um {risk} gegenüber dem Vorjahr "
                "(mindestens das 75. Perzentil und steigend)"), 0.0),
        ],
        "slope": [
            cond("report_change", "high", 0.75, (
                f"Reports broadening: net {rc_s} of the panel started naming it in {year} (at least the 75th percentile, and positive)",
                f"Berichte werden breiter: netto {rc_s} des Panels nennen es {year} neu (mindestens das 75. Perzentil und positiv)"), 0.0),
            cond("media_growth", "steady", 0.75, (f"Media steady: {m_up} (between the 25th and 75th percentile)",
                                                  f"Medien stabil: {m_up_de} (zwischen dem 25. und 75. Perzentil)")),
        ],
        "plateau": [
            cond("breadth", "high", 2 / 3, (f"Reports broad: {br_s} of companies name it (at least the 2/3 quantile of all themes)",
                                            f"Berichte breit: {br_s} der Unternehmen nennen es (mindestens das 2/3-Quantil aller Themen)")),
            cond("abs_report_change", "at_most", 0.5, (f"Reports stable: net {rc_s} of the panel changed (absolute change at most the median)",
                                                       f"Berichte stabil: netto {rc_s} des Panels verändert (absolute Änderung höchstens der Median)")),
            cond("media_growth", "not_high", 0.75, (f"Media not rising: {m_up}", f"Medien nicht steigend: {m_up_de}")),
        ],
    }
    # a trough needs a peak that is past
    if m.get("media_peak_age") is not None and m["media_peak_age"] < PEAK_GAP:
        conds["trough"][0]["holds"] = False
        conds["trough"][0]["text"] += f"; the peak is only {m['media_peak_age']} months back"
        conds["trough"][0]["text_de"] += f"; der Höhepunkt liegt erst {m['media_peak_age']} Monate zurück"
    thin = m.get("research_n", 0) < MIN_HITS and m.get("media_n", 0) < MIN_HITS
    data = {"research_papers_24m": m.get("research_n", 0), "headlines_24m": m.get("media_n", 0)}
    if thin:
        return {"phase": "unknown", "score": None, "reasons": [{
            "text": f"Too little data: {m.get('research_n', 0)} papers and {m.get('media_n', 0)} headlines name it in the last 24 "
                    f"months (at least {MIN_HITS} of one of them are needed)",
            "text_de": f"Zu wenige Daten: {m.get('research_n', 0)} Fachartikel und {m.get('media_n', 0)} Schlagzeilen nennen es in den letzten "
                       f"24 Monaten (mindestens {MIN_HITS} von einer der beiden Arten sind nötig)", "holds": None, **data}], "candidates": {}}
    fits = {}
    for name in PHASES:
        cs = conds[name]
        if any(c["holds"] is None for c in cs):
            continue
        held = sum(1 for c in cs if c["holds"])
        fits[name] = (held / len(cs), held)
    if not fits:
        missing = sorted({c["metric"] for cs in conds.values() for c in cs if c["holds"] is None})
        return {"phase": "unknown", "score": None, "reasons": [{"text": "Not enough data for any phase: missing " + ", ".join(missing),
                                                                "text_de": "Zu wenige Daten für jede Phase: es fehlen " + ", ".join(missing),
                                                                "holds": None, **data}],
                "candidates": {}}
    best = max(fits, key=lambda n: (fits[n][0], fits[n][1], -PHASES.index(n)))
    cand = {n: round(s, 2) for n, (s, _) in fits.items()}
    if fits[best][0] < MIN_FIT:
        return {"phase": "unknown", "score": round(fits[best][0], 2),
                "reasons": [{"text": f"No phase fits clearly: the best fit, {best}, holds {fits[best][1]} of {len(conds[best])} conditions",
                             "text_de": f"Keine Phase passt eindeutig: die beste, {PHASE_DE.get(best, best)}, erfüllt {fits[best][1]} von "
                                        f"{len(conds[best])} Bedingungen", "holds": None}] + conds[best],
                "candidates": cand}
    return {"phase": best, "score": round(fits[best][0], 2), "reasons": conds[best], "candidates": cand}


PHASE_DE = {"trigger": "Auslöser", "peak": "Gipfel der Aufmerksamkeit", "trough": "Tal", "slope": "Anstieg", "plateau": "Plateau"}


def localize(reasons: list[dict] | None) -> list[dict]:
    """Stored reasons in the request's language (app.i18n): text_de replaces text in German, and is dropped from the
    response either way. Reasons stored before text_de existed stay English."""
    from app.i18n import lang
    de = lang() == "de"
    return [{**{k: v for k, v in r.items() if k != "text_de"}, **({"text": r["text_de"]} if de and r.get("text_de") else {})}
            for r in reasons or []]


# ───────────────────────── counting (job) ─────────────────────────

def _load(f: Path) -> dict[str, np.ndarray]:
    try:
        z = np.load(f)
        return dict(zip(z["keys"].tolist(), z["vecs"]))
    except (OSError, ValueError, KeyError):
        return {}


def cached_vectors(texts: list[str], name: str, deadline: float | None = None, log=print) -> np.ndarray:
    """Vectors of the texts (rows of NaN for those not embedded before the deadline). Cache: CACHE/<name>.npz, plus
    the headline cache of app.trends read-only; texts no longer asked for are dropped from the cache."""
    keys = [text_key(x) for x in texts]
    f = CACHE / f"{name}.npz"
    known = _load(f)
    if name == "media":
        for k, v in _load(LEAD_CACHE / "news.npz").items():
            known.setdefault(k, v)
    todo = list({k: x for k, x in zip(keys, texts) if k not in known}.items())
    if todo:
        from app.embed import embed_texts
        log(f"embedding {len(todo)} {name} texts")
        t0 = time.time()
        for i in range(0, len(todo), 2000):
            if deadline is not None and time.monotonic() > deadline:
                log(f"{name}: {len(todo) - i} texts left for the next run (time budget)")
                break
            part = todo[i:i + 2000]
            for (k, _), v in zip(part, embed_texts([x for _, x in part])):
                known[k] = np.asarray(v, dtype=np.float32)
            if (i // 2000) % 10 == 9 or i + 2000 >= len(todo):
                _save(f, known, set(keys))
                log(f"{name}: {i + len(part)} of {len(todo)} embedded ({time.time() - t0:.0f} s)")
        _save(f, known, set(keys))
    nan = np.full(DIM, np.nan, dtype=np.float32)
    return np.stack([known.get(k, nan) for k in keys]) if keys else np.zeros((0, DIM), dtype=np.float32)


def _save(f: Path, known: dict, wanted: set[str]) -> None:
    ks = [k for k in known if k in wanted]
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp.npz")
        np.savez(tmp, keys=np.array(ks), vecs=np.stack([known[k] for k in ks]) if ks else np.zeros((0, DIM), dtype=np.float32))
        tmp.replace(f)
    except OSError:
        pass


def _topics(conn) -> tuple[list[dict], dict[int, dict]]:
    """Topics with a centre, their floors, and the megatrends."""
    rows = [dict(r) for r in conn.execute(
        """select t.id, t.label, t.signature, t.centroid, t.parent, coalesce(n.name_en, t.label) as name,
                  (select array_agg(m.closeness) from trend_mentions m where m.theme_id = t.id and m.closeness is not null) as closeness
           from trend_themes t left join trend_names n on n.signature = t.signature
           where t.centroid is not null order by t.id""").fetchall()]
    megas = {r["id"]: dict(r) for r in conn.execute(
        """select g.id, g.label, g.signature, coalesce(n.name_en, g.label) as name
           from trend_megatrends g left join trend_names n on n.signature = g.signature""").fetchall()}
    return rows, megas


class _Counter:
    """Counts, tone and evidence per (key, month) for one source."""

    def __init__(self):
        self.hits: dict[tuple[str, date], int] = defaultdict(int)
        self.tone: dict[tuple[str, date], float] = defaultdict(float)
        self.p_hits: dict[tuple[str, date], int] = defaultdict(int)
        self.p_tone: dict[tuple[str, date], float] = defaultdict(float)
        self.best: dict[str, list] = defaultdict(list)

    def add(self, keys: list[str], m: date, tone: float | None, panel: bool, rank: tuple, item: dict):
        for k in keys:
            self.hits[(k, m)] += 1
            self.tone[(k, m)] += tone or 0.0
            if panel:
                self.p_hits[(k, m)] += 1
                self.p_tone[(k, m)] += tone or 0.0
            if k.startswith("mega:"):
                continue
            h = self.best[k]
            entry = (rank, item["ref"], item)
            if len(h) < EVIDENCE:
                heapq.heappush(h, entry)
            elif entry[:2] > h[0][:2]:
                heapq.heapreplace(h, entry)

    def evidence(self) -> dict[str, list[dict]]:
        return {k: [e[2] for e in sorted(h, key=lambda e: e[:2], reverse=True)] for k, h in self.best.items()}


def count_research(topics, cent, floors, keys_of, since: date, last: date, deadline=None, log=print):
    from app.trends.sources import arxiv
    t0 = time.time()
    all_totals: dict[date, int] = defaultdict(int)
    sample = []
    for p in arxiv.papers(since):
        all_totals[p["month"]] += 1
        if in_sample(p["id"]):
            sample.append((p["id"], p["month"], p["title"], paper_text(p["title"], p["abstract"])))
    log(f"research: {sum(all_totals.values())} papers, {len(sample)} in the sample ({time.time() - t0:.0f} s)")
    vecs = cached_vectors([x[3] for x in sample], "arxiv", deadline, log)
    a, sim = assign(vecs, cent, source_floors(vecs, cent, floors))
    c = _Counter()
    totals: dict[date, int] = defaultdict(int)
    recent = month_add(last, -11)
    for (pid, m, title, _), ti, s, v in zip(sample, a, sim, vecs):
        if np.isnan(v[0]):
            continue
        totals[m] += 1
        if ti >= 0:
            c.add(keys_of[ti], m, None, False, (m >= recent, round(float(s), 4)),
                  {"ref": pid, "title": title, "url": f"https://arxiv.org/abs/{pid}", "published": m, "source": "arXiv",
                   "similarity": round(float(s), 3), "tone": None})
    log(f"research: {sum(totals.values())} sample papers embedded, {sum(1 for x in a if x >= 0)} matched a topic ({time.time() - t0:.0f} s)")
    return c, dict(totals), dict(all_totals)


def panel_sources(months_seen: dict[str, set[date]], since: date, last: date) -> set[str]:
    """Feeds with headlines in at least PANEL_COVERAGE of the window's complete months: only they are compared over time,
    so that a feed added later (more headlines, other languages) is not read as a theme rising in the media. Pure."""
    n = (last.year - since.year) * 12 + last.month - since.month + 1
    return {s for s, ms in months_seen.items() if sum(1 for m in ms if since <= m <= last) >= PANEL_COVERAGE * n}


def count_media(conn, cent, floors, keys_of, since: date, last: date, deadline=None, log=print):
    """Headline counts per (key, month), over all feeds and over the panel feeds (panel_sources)."""
    seen: dict[str, set[date]] = defaultdict(set)
    for r in conn.execute("select distinct source, date_trunc('month', published_at)::date m from trend_media_items").fetchall():
        seen[r["source"]].add(r["m"])
    panel = panel_sources(seen, since, last)
    rows = conn.execute("""select source, title, teaser, url, published_at, source_name, tone from trend_media_items
                           where published_at >= %s and published_at < now() + interval '1 day' order by id""", (since,)).fetchall()
    vecs = cached_vectors([headline_text(r["title"], r["teaser"]) for r in rows], "media", deadline, log)
    a, sim = assign(vecs, cent, source_floors(vecs, cent, floors))
    c = _Counter()
    totals: dict[date, int] = defaultdict(int)
    p_totals: dict[date, int] = defaultdict(int)
    for r, ti, s in zip(rows, a, sim):
        m = date(r["published_at"].year, r["published_at"].month, 1)
        totals[m] += 1
        p_totals[m] += r["source"] in panel
        if ti >= 0:
            c.add(keys_of[ti], m, r["tone"], r["source"] in panel, (r["published_at"] >= datetime.combine(month_add(last, -2), datetime.min.time(), UTC), round(float(s), 4)),
                  {"ref": r["url"], "title": r["title"], "url": r["url"], "published": r["published_at"].date(), "source": r["source_name"],
                   "similarity": round(float(s), 3), "tone": r["tone"]})
    log(f"media: {len(rows)} headlines, {sum(1 for x in a if x >= 0)} matched a topic; panel feeds: {sorted(panel)}")
    return c, dict(totals), {m: n for m, n in p_totals.items() if n}, sorted(panel)


def _complete_research_months(totals: dict[date, int], through: date | None, today: date) -> dict[date, int]:
    """The research months that can be counted: none until the harvest has caught up with today (a paper revised later
    is only seen on the day of its last revision, so a month is complete only when every day since is harvested),
    then every month before the current one. Pure."""
    if through is None or (today - through).days > 3:
        return {}
    return {m: n for m, n in totals.items() if m < date(today.year, today.month, 1)}


def mega_reports(conn, topics: list[dict], megas: dict[int, dict]) -> dict[str, list[dict]]:
    """Report rows (the shape of trend_stats, scope 'all') per megatrend: companies naming any of its topics; the panel
    of a year is the companies with any counted passage in that year and the year before."""
    base = {r["year"]: r["b"] for r in conn.execute("select year, max(base) b from trend_stats where scope = 'all' group by 1").fetchall()}
    parent = {t["id"]: t["parent"] for t in topics if t["parent"] is not None}
    named: dict[tuple[int, int], set] = defaultdict(set)
    present: dict[int, set] = defaultdict(set)
    for r in conn.execute("select theme_id, company_id, year from trend_mentions").fetchall():
        present[r["year"]].add(r["company_id"])
        if r["theme_id"] in parent:
            named[(parent[r["theme_id"]], r["year"])].add(r["company_id"])
    risk: dict[tuple[int, int], list] = defaultdict(lambda: [0.0, 0])
    for r in conn.execute("select theme_id, year, companies, risk_share from trend_stats where scope = 'all' and risk_share is not null").fetchall():
        if r["theme_id"] in parent:
            x = risk[(parent[r["theme_id"]], r["year"])]
            x[0] += r["risk_share"] * r["companies"]
            x[1] += r["companies"]
    out: dict[str, list[dict]] = {}
    for mid, g in megas.items():
        rows = []
        for y in sorted(base):
            now = named.get((mid, y), set())
            pan = present[y] & present.get(y - 1, set())
            before = named.get((mid, y - 1), set())
            rk = risk.get((mid, y))
            rows.append({"year": y, "companies": len(now), "base": base[y], "panel": len(pan),
                         "gained": len((now - before) & pan), "lost": len((before - now) & pan),
                         "risk_share": rk[0] / rk[1] if rk and rk[1] else None})
        out[mega_key(g["signature"], mid)] = rows
    return out


def compute_phases(conn, labels: dict[str, str], reports: dict[str, list[dict]], last: date) -> dict[str, dict]:
    """Phase per key from the stored monthly counts and the report rows; topics and megatrends each against their own
    kind."""
    rows = conn.execute("select theme_key, month, research, media, tone_sum, media_panel, tone_panel_sum from trend_signal_months").fetchall()
    tot = conn.execute("select source, month, total from trend_signal_totals").fetchall()
    rt = {r["month"]: r["total"] for r in tot if r["source"] == "research"}
    # media over time from the panel feeds when they cover the window, else from all feeds (a new install)
    panel = any(r["source"] == "media_panel" and r["total"] >= MIN_MONTH_TOTAL for r in tot)
    mt = {r["month"]: r["total"] for r in tot if r["source"] == ("media_panel" if panel else "media")}
    per: dict[str, dict] = defaultdict(lambda: {"r": {}, "m": {}, "t": {}})
    for r in rows:
        d = per[r["theme_key"]]
        d["r"][r["month"]] = r["research"]
        d["m"][r["month"]] = r["media_panel"] if panel else r["media"]
        d["t"][r["month"]] = r["tone_panel_sum"] if panel else r["tone_sum"]
    out = {}
    for kind in ("topic", "mega"):
        keys = [k for k in labels if k.startswith("mega:") == (kind == "mega")]
        ms = {k: metrics(per[k]["r"], rt, per[k]["m"], mt, per[k]["t"], reports.get(k, []), last) for k in keys}
        th = thresholds(list(ms.values()))
        out.update({k: {**phase_of(m, th), "metrics": m, "thresholds": th, "kind": kind} for k, m in ms.items()})
    return out


def build(conn, fetch: bool = True, max_minutes: float = 90.0, embed_minutes: float = 240.0, log=print) -> dict:
    global _STATS
    _STATS = None
    t0 = time.time()
    today = datetime.now(UTC).date()
    since = window_start(today)
    out: dict = {"since": since.isoformat()}
    from app.trends.sources import arxiv
    if fetch:
        from app.trends.sources import media
        deadline = time.monotonic() + max_minutes * 60
        out["media"] = media.update(since, deadline, log)
        log(f"media feeds: {out['media']}")
        out["arxiv"] = arxiv.harvest(since, deadline, log)
        log(f"arxiv: {out['arxiv']}")
    topics, megas = _topics(conn)
    if not topics:
        log("no topics with a centre (app.trends has not run, or is rebuilding): nothing to count")
        return {**out, "themes": 0}
    cent = np.array([t["centroid"] for t in topics], dtype=np.float32)
    cent /= np.maximum(np.linalg.norm(cent, axis=1, keepdims=True), 1e-9)
    floors = floors_of([t["closeness"] or [] for t in topics])
    labels: dict[str, str] = {}
    keys_of = []
    for t in topics:
        ks = [topic_key(t)]
        labels.setdefault(ks[0], t["name"])
        g = megas.get(t["parent"]) if t["parent"] is not None else None
        if g:
            ks.append(mega_key(g["signature"], g["id"]))
            labels.setdefault(ks[1], g["name"])
        keys_of.append(ks)
    last = month_add(date(today.year, today.month, 1), -1)
    embed_deadline = time.monotonic() + embed_minutes * 60
    med, m_totals, p_totals, panel = count_media(conn, cent, floors, keys_of, since, last, embed_deadline, log)
    res, r_totals, r_all = count_research(topics, cent, floors, keys_of, since, last, embed_deadline, log)
    r_totals = _complete_research_months(r_totals, arxiv.complete_through(), today)
    if not r_totals:
        log(f"research: the arXiv harvest has reached {arxiv.complete_through()}; months are counted once it reaches today")
    months = defaultdict(dict)
    for (k, m), n in res.hits.items():
        if m in r_totals:
            months[(k, m)]["research"] = n
    for (k, m), n in med.hits.items():
        months[(k, m)]["media"] = n
        months[(k, m)]["tone"] = med.tone[(k, m)]
    for (k, m), n in med.p_hits.items():
        months[(k, m)]["media_panel"] = n
        months[(k, m)]["tone_panel"] = med.p_tone[(k, m)]
    rows = [(k, m, v.get("research", 0), v.get("media", 0), v.get("tone", 0.0), v.get("media_panel", 0), v.get("tone_panel", 0.0))
            for (k, m), v in months.items()]
    ev = [(k, "paper", i, e["ref"], e["title"], e["url"], e["published"], e["source"], e["similarity"], e["tone"])
          for k, es in res.evidence().items() for i, e in enumerate(es)]
    ev += [(k, "headline", i, e["ref"], e["title"], e["url"], e["published"], e["source"], e["similarity"], e["tone"])
           for k, es in med.evidence().items() for i, e in enumerate(es)]
    with conn.cursor() as cur:
        cur.execute("delete from trend_signal_months")
        cur.executemany("""insert into trend_signal_months (theme_key, month, research, media, tone_sum, media_panel, tone_panel_sum)
                           values (%s,%s,%s,%s,%s,%s,%s)""", rows)
        cur.execute("delete from trend_signal_totals")
        cur.executemany("insert into trend_signal_totals (source, month, total) values (%s,%s,%s)",
                        [("research", m, n) for m, n in r_totals.items()]
                        + [("research_all", m, n) for m, n in r_all.items() if m in r_totals]
                        + [("media", m, n) for m, n in m_totals.items()] + [("media_panel", m, n) for m, n in p_totals.items()])
        cur.execute("delete from trend_signal_evidence")
        cur.executemany("""insert into trend_signal_evidence (theme_key, kind, rank, ref, title, url, published, source, similarity, tone)
                           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", ev)
    conn.commit()
    if r_totals:
        last = min(last, max(r_totals))      # research months not harvested yet are not "zero papers"
    phases = compute_phases(conn, labels, {**{topic_key(t): _stats(conn, t["id"]) for t in topics}, **mega_reports(conn, topics, megas)}, last)
    with conn.cursor() as cur:
        cur.execute("delete from trend_signal_phases")
        cur.executemany("""insert into trend_signal_phases (theme_key, kind, label, phase, score, reasons, metrics) values (%s,%s,%s,%s,%s,%s,%s)""",
                        [(k, p["kind"], labels[k], p["phase"], p["score"], json.dumps(p["reasons"], default=str),
                          json.dumps({**p["metrics"], "candidates": p["candidates"], "last_month": last.isoformat()}, default=str))
                         for k, p in phases.items()])
        th = {kind: next((p["thresholds"] for p in phases.values() if p["kind"] == kind), {}) for kind in ("topic", "mega")}
        cur.execute("""insert into trend_signal_state (key, value) values ('last_run', %s)
                       on conflict (key) do update set value = excluded.value, updated_at = now()""",
                    (json.dumps({"at": datetime.now(UTC).isoformat(), "last_month": last.isoformat(), "sample": SAMPLE,
                                 "media_panel": panel, "thresholds": th["topic"], "mega_thresholds": th["mega"]}, default=str),))
    conn.commit()
    counts: dict[str, dict] = {"topic": defaultdict(int), "mega": defaultdict(int)}
    for p in phases.values():
        counts[p["kind"]][p["phase"]] += 1
    out.update({"topics": len(topics), "megatrends": len(megas), "theme_months": len(rows),
                "research_sample": sum(r_totals.values()), "research_papers": sum(r_all.values()),
                "headlines": sum(m_totals.values()), "media_panel": panel,
                "phases": {k: dict(v) for k, v in counts.items()}, "seconds": round(time.time() - t0)})
    log(out)
    return out


_STATS: dict[int, list[dict]] | None = None


def _stats(conn, theme_id: int) -> list[dict]:
    global _STATS
    if _STATS is None:
        _STATS = defaultdict(list)
        for r in conn.execute("""select theme_id, year, companies, base, panel, gained, lost, risk_share from trend_stats
                                 where scope = 'all' order by year""").fetchall():
            _STATS[r["theme_id"]].append(dict(r))
    return _STATS.get(theme_id, [])


def main(argv: list[str]) -> None:
    p = argparse.ArgumentParser(prog="python -m app.trends.signals")
    p.add_argument("--no-fetch", action="store_true")
    p.add_argument("--max-minutes", type=float, default=90.0, help="time budget for fetching")
    p.add_argument("--embed-minutes", type=float, default=240.0, help="time budget for embedding new papers and headlines")
    a = p.parse_args(argv)
    from app.db import connect
    with connect() as conn:
        if not conn.execute("select pg_try_advisory_lock(7316079)").fetchone()["pg_try_advisory_lock"]:
            print("another trend-signals run holds the lock")
            return
        build(conn, fetch=not a.no_fetch, max_minutes=a.max_minutes, embed_minutes=a.embed_minutes, log=lambda *x: print(*x, flush=True))


if __name__ == "__main__":
    import sys
    main(sys.argv[1:])
