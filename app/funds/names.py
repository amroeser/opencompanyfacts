"""Readable names for funds filed in capitals ("VANGUARD 500 INDEX FUND" -> "Vanguard 500 Index Fund").

No word list is written by hand: how a word is spelled comes from the names that were filed in mixed case (SPDR, iShares,
ETF, S&P, BlackRock ...). A word never seen in mixed case is capitalised, except when it has no vowel (an abbreviation like
"MSCI" or "SPDR" stays as filed).
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

_WORD = re.compile(r"[A-Za-z][A-Za-z&'.]*")


def casing(names) -> dict[str, str]:
    """{lower-case word: its most frequent mixed-case spelling} from names that are not all capitals. Pure."""
    seen: dict[str, Counter] = defaultdict(Counter)
    for n in names:
        if not n or not re.search(r"[a-z]", n):
            continue
        for w in _WORD.findall(n):
            seen[w.lower()][w] += 1
    return {k: c.most_common(1)[0][0] for k, c in seen.items()}


def readable(name: str, forms: dict[str, str]) -> str:
    """The name in the spelling the data uses; names with any lower-case letter are kept as filed. Pure."""
    if not name or re.search(r"[a-z]", name):
        return name
    first = True

    def one(m: re.Match) -> str:
        nonlocal first
        w = m.group(0)
        f = forms.get(w.lower())
        if f is None:
            f = w if not re.search(r"[AEIOUY]", w) else w[:1] + w[1:].lower()
        if first and f[:1].islower() and not re.match(r"[a-z]+[A-Z]", f):
            f = f[:1].upper() + f[1:]                # a name starts with a capital ("of" -> "Of" only at the start)
        first = False
        return f
    return _WORD.sub(one, name)


def refresh() -> str:
    """Rewrite the stored names filed in capitals; run after each quarter (a reload stores them as filed again)."""
    from app.db import connect
    with connect() as conn:
        forms = casing(r["name"] for r in conn.execute("select distinct name from funds where name ~ '[a-z]'").fetchall())
        rows = conn.execute("select id, name from funds where name !~ '[a-z]' and name ~ '[A-Z]'").fetchall()
        new = [(readable(r["name"], forms), r["id"]) for r in rows]
        new = [(n, i) for (n, i), r in zip(new, rows) if n != r["name"]]
        with conn.cursor() as cur:
            cur.executemany("update funds set name = %s where id = %s", new)
        conn.commit()
    return f"{len(new)} names in capitals made readable"
