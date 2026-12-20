"""Which publications the list leaves out, and the language a publication is really in.

  url_language(url)    the language segment of the address ('/de/presse/...' -> 'de'); a feed's language tag can be wrong
                       (the Bundesbank's English feed carries its German press releases too)
  hide(conn)           sets reg_items.hidden_reason:
                         'digest'       a newsletter or e-mail alert: a list of publications that stand on their own
                         'translation'  a non-English publication the same source put out in English at the same minute
"""
from __future__ import annotations

import re

_LANG = re.compile(r"^https?://[^/]+/(?:[^/]+/)?([a-z]{2})(?:[-_][a-z]{2})?/", re.I)
DIGEST = r"\y(e-?mail alert|newsletter|digest)\y"          # Postgres word boundaries


def url_language(url: str | None) -> str | None:
    """'https://www.bundesbank.de/de/presse/...' -> 'de'. Pure."""
    m = _LANG.match(url or "")
    return m.group(1).lower() if m else None


def hide(conn) -> dict:
    fixed = 0
    for r in conn.execute("select id, url, language from reg_items").fetchall():
        lang = url_language(r["url"])
        if lang and lang != (r["language"] or "")[:2]:
            conn.execute("update reg_items set language = %s where id = %s", (lang, r["id"]))
            fixed += 1
    conn.execute("update reg_items set hidden_reason = null where hidden_reason is not null")
    digests = conn.execute("update reg_items set hidden_reason = 'digest' where title ~* %s", (DIGEST,)).rowcount
    twins = conn.execute("""update reg_items i set hidden_reason = 'translation'
                            where i.hidden_reason is null and i.language <> 'en'
                              and exists (select 1 from reg_items e where e.source_key = i.source_key and e.published_at = i.published_at
                                          and e.language = 'en' and e.id <> i.id)""").rowcount
    return {"language_fixed": fixed, "digests": digests, "translations": twins}
