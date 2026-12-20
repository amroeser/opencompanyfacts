"""Prediction markets with a link to companies or to the macro picture: Polymarket (Gamma API) and Kalshi (public
market data API, no key). Their prices are market prices that traders pay for a contract that pays 1 if the event
happens; OCF shows them as such, they are not a forecast of OCF.

Terms and robots.txt (checked 2026-12-13): gamma-api.polymarket.com and api.elections.kalshi.com answer /robots.txt
with 404, so every path is allowed (RFC 9309); both APIs are documented for programs and need no key for market data.
Requests go through app.regulation.fetch.get: robots.txt per host, at least 5 s between requests to one host (longer
when robots.txt asks for a Crawl-delay), backoff on 429 and 5xx. Never exported (app/exports.py).

Which markets (rules, no hand-kept list):
  themes   from the source's own tags (Polymarket tag slugs, Kalshi series tags and categories), checked against the
           title: fed_rates, inflation, recession (growth, jobs, GDP), tariffs, elections (national votes with at least
           1 million USD traded; candidacies, nominations and primaries left out)
  company  a company name in the market's question (app.news name rules: legal form stripped, names that another
           company shares are dropped), written with a capital letter, longest match wins; two different companies -> no
           match; a one-word name that the run's titles also use as a lower-case word ("next") never counts
  Binary yes/no contracts only; the probability is the price of "Yes". Markets under PREDICTION_MIN_VOLUME (default
  10,000 USD traded) are stored but not listed by the API.

Status (from the source, never guessed from an old price): open, closed (trading ended), resolved (the outcome is
known; result Yes/No), archived (Polymarket); a market that was open but has not been read again for STALE_DAYS is
'stale'. The job reads every open market it did not see in this run's listings (it closed, or fell out of the top
markets per tag) again on its own (at most REFRESH_MAX per source and run, the oldest first); the API lists open
markets read within STALE_DAYS only.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

log = logging.getLogger("prediction_markets")

GAMMA = "https://gamma-api.polymarket.com"
KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
POLY_URL = "https://polymarket.com/event/{slug}"
KALSHI_URL = "https://kalshi.com/markets/{series}"
MIN_VOLUME_DEFAULT = 10_000.0
POLY_TAGS = ("economy", "fed-rates", "fed", "inflation", "recession", "tariffs", "business", "earnings", "stocks", "big-tech",
             "ipos", "elections")
KALSHI_CATEGORIES = ("Economics", "Financials", "Companies", "Politics")
KALSHI_SKIP_FREQUENCY = ("daily", "weekly", "hourly")   # short-lived price ladders (gas price today), not a market view
KALSHI_MAX_SERIES = 150
PAGES = 2                                                # Polymarket: at most 200 events per tag
STATUSES = ("open", "closed", "resolved", "archived", "stale")
STALE_DAYS = 2                                           # an open market not read again for this long is 'stale'
REFRESH_MAX = 60                                         # markets read one by one per source and run (5 s apart)

THEMES = ("fed_rates", "inflation", "recession", "tariffs", "elections", "company")
THEME_LABELS = {
    "fed_rates": ("Interest rates and central banks", "Zinsen und Notenbanken"),
    "inflation": ("Inflation", "Inflation"),
    "recession": ("Growth and recession", "Wachstum und Rezession"),
    "tariffs": ("Tariffs and trade", "Zölle und Handel"),
    "elections": ("Elections", "Wahlen"),
    "company": ("Companies", "Unternehmen"),
}
# source tag -> theme (lower case; Polymarket slugs and Kalshi series tags)
TAG_THEMES = {
    "fed": "fed_rates", "fed-rates": "fed_rates", "fomc": "fed_rates", "interest rates": "fed_rates", "global central banks": "fed_rates",
    "inflation": "inflation", "cpi": "inflation",
    "recession": "recession", "gdp": "recession", "growth": "recession", "jobs & economy": "recession", "employment": "recession",
    "tariffs": "tariffs", "trade-war": "tariffs",
    "elections": "elections", "world-elections": "elections",
}
TITLE_RULES = {
    "fed_rates": re.compile(r"\b(Fed|FOMC|Federal Reserve|rate cuts?|rate hikes?|interest rates?|ECB|Bank of England|BoE|Bank of Japan|BoJ|"
                            r"central bank|Powell|basis points|bps|Treasury yields?|10-year yield)\b", re.I),
    "inflation": re.compile(r"\b(inflation|CPI|PCE|consumer prices?)\b", re.I),
    "recession": re.compile(r"\b(recession|GDP|economic growth|unemployment|jobless|payrolls?|jobs report)\b", re.I),
    "tariffs": re.compile(r"\b(tariffs?|trade deal|trade war|import duty|duties)\b", re.I),
    "elections": re.compile(r"\b(presidential election|general election|parliamentary election|federal election|prime minister|chancellor|"
                            r"Bundestag|control of the (House|Senate))\b", re.I),
}
# elections: only the large national votes move markets; candidacies, nominations and primaries are left out
ELECTION_NOISE = re.compile(r"\b(nomination|nominee|primary|announce|run for|be on the ballot|advance to|mayor|governor|"
                            r"second round|first round|endorse)\b", re.I)
ELECTION_MIN_VOLUME = 1_000_000.0
# words that name a theme, never a company, even if a company is called so
MACRO_WORDS = {"fed", "federal reserve", "inflation", "recession", "tariff", "tariffs", "gdp", "cpi", "bitcoin", "ethereum", "gold", "oil",
               "silver", "trump", "senate", "house", "congress", "president", "election", "elections", "china", "europe", "america",
               "united states", "us", "uk", "japan", "germany", "france"}


@dataclass
class Market:
    source: str
    source_id: str
    question: str
    url: str
    probability: float
    event_id: str | None = None
    event_title: str | None = None
    outcome: str = "Yes"
    category: str | None = None
    tags: list[str] = field(default_factory=list)
    end_date: datetime | None = None
    volume: float | None = None
    volume_24h: float | None = None
    liquidity: float | None = None
    closed: bool = False
    status: str = "open"                                 # open | closed | resolved | archived (STATUSES)
    result: str | None = None                            # resolved: "Yes" or "No"
    theme: str | None = None
    company_id: str | None = None
    match_rule: str | None = None


def _f(v) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _dt(v) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        return None


def _jsonish(v) -> list:
    if isinstance(v, list):
        return v
    try:
        x = json.loads(v or "[]")
        return x if isinstance(x, list) else []
    except (TypeError, ValueError):
        return []


# ───────────────────────── parsing (pure) ─────────────────────────

def polymarket_status(m: dict, yes_price: float | None) -> tuple[str, str | None]:
    """(status, result) of a Gamma market: archived, resolved (UMA resolution done, or a closed market whose price
    settled at 0 or 1), closed, open. Pure."""
    if m.get("archived"):
        return "archived", None
    closed = bool(m.get("closed")) or not m.get("active", True)
    if not closed:
        return "open", None
    settled = None if yes_price is None else ("Yes" if yes_price >= 0.99 else "No" if yes_price <= 0.01 else None)
    if settled and (str(m.get("umaResolutionStatus") or "").lower() == "resolved" or bool(m.get("closed"))):
        return "resolved", settled
    return "closed", None


def kalshi_status(m: dict) -> tuple[str, str | None]:
    """(status, result) of a Kalshi market: active/open -> open; settled/determined/finalized -> resolved with the
    result; everything else (closed, inactive, initialized ...) -> closed. Pure."""
    s = (m.get("status") or "active").lower()
    if s in ("active", "open"):
        return "open", None
    if s in ("settled", "determined", "finalized"):
        r = (m.get("result") or "").lower()
        return "resolved", ("Yes" if r == "yes" else "No" if r == "no" else None)
    return "closed", None

def parse_polymarket_events(events: list[dict]) -> list[Market]:
    """Gamma /events -> binary markets (Yes/No outcomes only), with the event's tags. Pure."""
    out = []
    for ev in events if isinstance(events, list) else []:
        tags = [str(t.get("slug") or t.get("label") or "").lower() for t in ev.get("tags") or [] if isinstance(t, dict)]
        for m in ev.get("markets") or []:
            outcomes = [str(o) for o in _jsonish(m.get("outcomes"))]
            prices = [_f(p) for p in _jsonish(m.get("outcomePrices"))]
            if [o.lower() for o in outcomes] != ["yes", "no"] or len(prices) != 2 or prices[0] is None:
                continue
            q = m.get("question") or ""
            status, result = polymarket_status(m, prices[0])
            if m.get("groupItemTitle") and m["groupItemTitle"] not in q:
                q = f"{q} ({m['groupItemTitle']})"
            out.append(Market(
                "polymarket", str(m.get("id")), q.strip(), POLY_URL.format(slug=ev.get("slug") or m.get("slug")), prices[0],
                event_id=str(ev.get("id")) if ev.get("id") else None, event_title=ev.get("title"), category=ev.get("category"),
                tags=tags, end_date=_dt(m.get("endDate") or ev.get("endDate")), volume=_f(m.get("volumeNum") or m.get("volume")),
                volume_24h=_f(m.get("volume24hr")), liquidity=_f(m.get("liquidityNum") or m.get("liquidity")),
                closed=status != "open", status=status, result=result))
    return out


def kalshi_series_selection(series: list[dict], limit: int = KALSHI_MAX_SERIES) -> list[dict]:
    """Series whose tags name a theme or whose category is Companies, without short-lived ladders; themed first. Pure."""
    picked = []
    for s in series or []:
        if (s.get("frequency") or "").lower() in KALSHI_SKIP_FREQUENCY:
            continue
        tags = [t.lower() for t in s.get("tags") or []]
        themes = [TAG_THEMES[t] for t in tags if t in TAG_THEMES]
        company = s.get("category") == "Companies" or "Companies" in (s.get("categories") or [])
        if themes or company:
            picked.append((0 if themes else 1, s.get("ticker") or "", s, tags))
    picked.sort(key=lambda x: (x[0], x[1]))
    return [dict(s, _tags=tags) for _, _, s, tags in picked[:limit]]


def parse_kalshi_events(events: list[dict], series: dict) -> list[Market]:
    """Kalshi /events?with_nested_markets=true -> binary markets; probability = last price, else the bid/ask middle. Pure."""
    out = []
    for ev in events or []:
        for m in ev.get("markets") or []:
            if m.get("market_type") != "binary":
                continue
            p = _f(m.get("last_price_dollars"))
            bid, ask = _f(m.get("yes_bid_dollars")), _f(m.get("yes_ask_dollars"))
            if not p and bid is not None and ask:
                p = (bid + ask) / 2
            if p is None:
                continue
            title = m.get("title") or ev.get("title") or ""
            status, result = kalshi_status(m)
            sub = m.get("yes_sub_title")
            if sub and sub.lower() not in title.lower():
                title = f"{title} ({sub})"
            out.append(Market(
                "kalshi", m["ticker"], title.strip(), KALSHI_URL.format(series=(series.get("ticker") or ev.get("series_ticker") or "").lower()), p,
                event_id=ev.get("event_ticker"), event_title=ev.get("title"), category=ev.get("category") or series.get("category"),
                tags=list(series.get("_tags") or []), end_date=_dt(m.get("close_time")), volume=_f(m.get("volume_fp")),
                volume_24h=_f(m.get("volume_24h_fp")), liquidity=_f(m.get("open_interest_fp")),
                closed=status != "open", status=status, result=result))
    return out


def theme_of(m: Market) -> str | None:
    """The first theme named by the source's tags that the title confirms. Elections: only national votes with at least
    ELECTION_MIN_VOLUME traded, without candidacies, nominations and primaries. Pure."""
    text = f"{m.question} {m.event_title or ''}"
    for t in m.tags:
        th = TAG_THEMES.get(t)
        if not th or not TITLE_RULES[th].search(text):
            continue
        if th == "elections" and (ELECTION_NOISE.search(text) or (m.volume or 0) < ELECTION_MIN_VOLUME):
            continue
        return th
    return None


# ───────────────────────── company match (pure) ─────────────────────────

def alias_index(companies: list[dict], name_index: dict) -> dict[str, set[str]]:
    """alias key -> company ids, from the news name rules (ambiguous names already dropped)."""
    from app import news
    idx: dict[str, set[str]] = {}
    for c in companies:
        cfg = news.derive_config(c, name_index)
        for a in cfg["aliases"]:
            k = news._key(a)
            if len(k) >= 4 and k not in MACRO_WORDS and any(ch.isalpha() for ch in k):
                idx.setdefault(k, set()).add(c["id"])
    return idx


def common_words(titles: list[str]) -> set[str]:
    """Words written in lower case somewhere in the titles of a run ("next", "target"): a one-word company name that is
    also such a word is ambiguous and never counts. Pure."""
    return {w for t in titles for w in re.findall(r"(?<![\w'-])[a-z][a-z-]+(?![\w'-])", t)}


def match_company(title: str, aliases: dict[str, set[str]], max_words: int = 5, common: set[str] | None = None) -> tuple[str, str] | None:
    """(company id, rule) when exactly one company is named in the title, else None. Pure."""
    from app import news
    words = list(re.finditer(r"[\w&'.-]+", title))
    hits = []
    for i in range(len(words)):
        for n in range(max_words, 0, -1):
            if i + n > len(words):
                continue
            a, b = words[i].start(), words[i + n - 1].end()
            phrase = title[a:b].strip(".'")
            ids = aliases.get(news._key(phrase))
            if common and n == 1 and news._key(phrase) in common:
                continue                                  # "Next Prime Minister?": a word the titles also use in lower case
            if ids and phrase[:1].isupper():
                hits.append((a, b, frozenset(ids), news._key(phrase)))
    hits = [h for h in hits if not any(o is not h and o[0] <= h[0] and h[1] <= o[1] and (o[1] - o[0]) > (h[1] - h[0]) for o in hits)]
    ids = {i for h in hits for i in h[2]}
    if len(ids) != 1:
        return None
    return next(iter(ids)), "alias:" + sorted({h[3] for h in hits})[0]


def classify(markets: list[Market], aliases: dict[str, set[str]]) -> list[Market]:
    """Theme and company for each market (company: from the market's own question); markets with neither are dropped.
    Pure."""
    common = common_words([m.question for m in markets] + [m.event_title or "" for m in markets])
    out = []
    for m in markets:
        m.theme = theme_of(m)
        hit = match_company(m.question, aliases, common=common)
        if hit:
            m.company_id, m.match_rule = hit
            m.theme = m.theme or "company"
        if m.theme:
            out.append(m)
    return out
