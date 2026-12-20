"""Sentiment for decision support (Röser 2026, section 4.2.3): 7-day, recency-weighted.

Providers:
- `lexicon` (default): Open Company Facts' own headline lexicon (app.sentiment, scores in [-1, 1]).
- `finbert` (opt-in, DSS_FINBERT=1): ProsusAI/finbert via the `transformers` package, loaded lazily. Score =
  P(positive) − P(negative). Licence of the model weights on Hugging Face: CC BY-NC-SA 4.0 (non-commercial,
  share-alike), checked 2026-11-07, so it is never bundled or required; whoever enables it accepts that licence.
- Reddit (opt-in): only when REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET are set (the user's own app credentials
  under Reddit's Data API terms). Post titles are fetched on request, scored, and never stored.

Aggregate: weighted mean with weights w = 0.5^(age_days / 3), so a headline from today counts twice as much as one
from three days ago (our choice; the dissertation says "weighted averages prioritizing recent data").
Labels: positive if score > 0.05, negative if < −0.05, else neutral.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

import httpx

from app.i18n import tl
from app.sentiment import score as lexicon_score

WINDOW_DAYS = 7
HALF_LIFE_DAYS = 3.0
_finbert = None


def label(s: float) -> str:
    return "positive" if s > 0.05 else "negative" if s < -0.05 else "neutral"


def weight(age_days: float) -> float:
    return 0.5 ** (max(age_days, 0.0) / HALF_LIFE_DAYS)


def aggregate(items: list[dict], now: datetime) -> dict:
    """items: [{score, published_at}] -> weighted mean, counts per label."""
    if not items:
        return {"score": None, "n": 0, "counts": {"positive": 0, "neutral": 0, "negative": 0}}
    ws = [(weight((now - i["published_at"]).total_seconds() / 86400), i["score"]) for i in items]
    total = sum(w for w, _ in ws)
    mean = sum(w * s for w, s in ws) / total
    counts = {"positive": 0, "neutral": 0, "negative": 0}
    for i in items:
        counts[label(i["score"])] += 1
    return {"score": mean, "label": label(mean), "n": len(items), "counts": counts}


def finbert_enabled() -> bool:
    return os.environ.get("DSS_FINBERT") == "1"


def finbert_scores(texts: list[str]) -> list[float]:
    global _finbert
    if _finbert is None:
        from transformers import pipeline  # optional dependency, never required

        _finbert = pipeline("text-classification", model="ProsusAI/finbert", top_k=None)
    out = []
    for res in _finbert(texts, truncation=True):
        p = {r["label"].lower(): r["score"] for r in res}
        out.append(p.get("positive", 0.0) - p.get("negative", 0.0))
    return out


def _reddit_configured() -> bool:
    from app.core.source_keys import get_key
    return bool(get_key("REDDIT_CLIENT_ID") and get_key("REDDIT_CLIENT_SECRET"))


def reddit_titles(query: str) -> list[dict]:
    """Opt-in: titles of Reddit posts from the last week (application-only OAuth). Empty when not configured."""
    from app.core.source_keys import get_key  # Settings › Data sources, else env / .env
    cid, secret = get_key("REDDIT_CLIENT_ID"), get_key("REDDIT_CLIENT_SECRET")
    if not cid or not secret:
        return []
    ua = get_key("REDDIT_USER_AGENT") or "opencompanyfacts-dss/0.1 (research prototype)"
    with httpx.Client(timeout=20, headers={"User-Agent": ua}) as c:
        tok = c.post("https://www.reddit.com/api/v1/access_token", auth=(cid, secret),
                     data={"grant_type": "client_credentials"}).json().get("access_token")
        if not tok:
            return []
        r = c.get("https://oauth.reddit.com/search", params={"q": f'"{query}"', "t": "week", "limit": 50, "sort": "new"},
                  headers={"Authorization": f"bearer {tok}"})
        posts = r.json().get("data", {}).get("children", []) if r.status_code == 200 else []
    return [{"title": p["data"]["title"], "published_at": datetime.fromtimestamp(p["data"]["created_utc"], timezone.utc),
             "source": f"Reddit r/{p['data'].get('subreddit')}", "url": "https://www.reddit.com" + p["data"].get("permalink", "")}
            for p in posts if p.get("data", {}).get("title")]


def analyse(conn, company_id: str, company_name: str, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    rows = conn.execute(
        """select n.title, n.url, n.source_name, n.published_at, s.score from news_items n
           left join news_sentiment s on s.news_id = n.id
           where n.company_id = %s and n.published_at >= %s - make_interval(days => %s) order by n.published_at desc""",
        (company_id, now, WINDOW_DAYS)).fetchall()
    items = [dict(r) for r in rows]
    provider = "finbert" if finbert_enabled() else "lexicon"
    if items:
        if provider == "finbert":
            for it, s in zip(items, finbert_scores([i["title"] for i in items])):
                it["score"] = s
        else:
            for it in items:
                if it["score"] is None:
                    it["score"] = lexicon_score(it["title"])[0]
    social = reddit_titles(company_name)
    if social:
        scores = finbert_scores([s["title"] for s in social]) if provider == "finbert" else [lexicon_score(s["title"])[0] for s in social]
        for s, v in zip(social, scores):
            s["score"] = v
    news_agg = aggregate(items, now)
    social_agg = aggregate(social, now) if social else None
    both = items + social
    return {
        "window_days": WINDOW_DAYS, "provider": provider, "half_life_days": HALF_LIFE_DAYS,
        "news": news_agg, "social": social_agg, "combined": aggregate(both, now),
        "items": [{"title": i["title"], "url": i.get("url"), "source": i.get("source_name") or i.get("source"),
                   "published_at": i["published_at"].isoformat(), "score": i["score"], "label": label(i["score"])}
                  for i in both[:40]],
        "social_enabled": bool(_reddit_configured()),
        "note": None if items or social else tl(f"No news in the last {WINDOW_DAYS} days.",
                                                f"Keine Nachrichten in den letzten {WINDOW_DAYS} Tagen."),
    }
