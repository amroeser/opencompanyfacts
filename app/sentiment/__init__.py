"""Headline sentiment for news items (titles only, never article bodies).

    .venv/bin/python -m app.sentiment

Lexicon: our own small finance lexicon ("opencompanyfacts-headline-v1", written for this project, English + German).
We do not ship the Loughran–McDonald word lists: their terms allow academic use but restrict redistribution
and commercial use, and an open-source repository is redistribution. The method follows the same idea
(domain-specific positive / negative words, simple negation handling).

Score per headline = (pos - neg) / max(1, pos + neg), in [-1, 1]. Weekly aggregates average the scores.
"""
from __future__ import annotations

import re

from app.db import connect

LEXICON = "opencompanyfacts-headline-v1"

POSITIVE = {
    # English
    "beat", "beats", "beating", "record", "growth", "grows", "grew", "surge", "surges", "surged", "jump", "jumps", "jumped",
    "gain", "gains", "gained", "rise", "rises", "rose", "rally", "rallies", "upgrade", "upgrades", "upgraded", "outperform",
    "outperforms", "strong", "stronger", "strongest", "boost", "boosts", "boosted", "profit", "profits", "profitable",
    "expands", "expansion", "raises", "raised", "win", "wins", "won", "award", "awarded", "approval", "approved", "approves",
    "breakthrough", "dividend", "buyback", "recovery", "recovers", "rebound", "rebounds", "exceeds", "exceeded", "tops",
    "upbeat", "optimistic", "milestone", "partnership", "acquires", "launch", "launches", "improves", "improved", "improvement",
    # German
    "rekord", "wachstum", "wächst", "steigt", "gestiegen", "gewinn", "gewinne", "plus", "erhöht", "anhebung", "übertrifft",
    "stark", "starke", "starken", "dividende", "aktienrückkauf", "erholung", "durchbruch", "zulassung", "auftrag", "aufträge",
}
NEGATIVE = {
    # English
    "miss", "misses", "missed", "loss", "losses", "lose", "loses", "lost", "fall", "falls", "fell", "drop", "drops", "dropped",
    "decline", "declines", "declined", "plunge", "plunges", "plunged", "slump", "slumps", "downgrade", "downgrades", "downgraded",
    "weak", "weaker", "weakest", "cut", "cuts", "cutting", "layoffs", "layoff", "job cuts", "warning", "warns", "warned",
    "lawsuit", "sued", "probe", "investigation", "fine", "fined", "penalty", "fraud", "default", "bankruptcy", "insolvency",
    "recall", "recalls", "delay", "delayed", "delays", "halt", "halts", "halted", "crisis", "scandal", "underperform",
    "lowers", "lowered", "slashes", "slashed", "shortfall", "risk", "risks", "concern", "concerns", "pessimistic", "strike",
    # German
    "verlust", "verluste", "sinkt", "gesunken", "rückgang", "einbruch", "bricht", "warnung", "warnt", "kürzt", "senkt",
    "gesenkt", "stellenabbau", "klage", "ermittlungen", "strafe", "betrug", "insolvenz", "rückruf", "verzögerung", "krise",
    "schwach", "schwache", "schwachen", "streik", "risiko",
}
NEGATORS = {"not", "no", "never", "without", "nicht", "kein", "keine", "ohne"}
TOKEN = re.compile(r"[a-zäöüß]+", re.I)


def score(title: str) -> tuple[float, int, int]:
    """(score, positive hits, negative hits); a negator up to two tokens before flips the word."""
    toks = [t.lower() for t in TOKEN.findall(title or "")]
    pos = neg = 0
    for i, t in enumerate(toks):
        hit = 1 if t in POSITIVE else -1 if t in NEGATIVE else 0
        if not hit:
            continue
        if any(w in NEGATORS for w in toks[max(0, i - 2):i]):
            hit = -hit
        if hit > 0:
            pos += 1
        else:
            neg += 1
    return (pos - neg) / max(1, pos + neg), pos, neg


def main() -> None:
    with connect() as conn:
        rows = conn.execute(
            """select n.id, n.title from news_items n left join news_sentiment s on s.news_id = n.id
               where s.news_id is null or s.lexicon <> %s""", (LEXICON,)).fetchall()
        with conn.cursor() as cur:
            cur.executemany(
                """insert into news_sentiment (news_id, score, pos, neg, lexicon) values (%s,%s,%s,%s,%s)
                   on conflict (news_id) do update set score = excluded.score, pos = excluded.pos, neg = excluded.neg,
                     lexicon = excluded.lexicon, scored_at = now()""",
                [(r["id"], *score(r["title"]), LEXICON) for r in rows])
        conn.commit()
        print(f"scored {len(rows)} headlines with {LEXICON}")
