"""Wikidata item of a company through its Wikipedia article, for companies without a stored item (permitted pages only).

Looking up an item by LEI is closed to bots. An article title can be guessed from the name, and the guess can be proven:
accepted only when the item holds the company's LEI, or the item or the article's fact box holds one of its share ISINs.
A name alone is never enough. Read pages (also misses) stay cached, so a later run asks only for what is new.
"""
from __future__ import annotations

import re
import time
import urllib.parse

from app import wikimedia as W

LEGAL = (r"(?:aktiengesellschaft|kommanditgesellschaft auf aktien|gmbh\s*&\s*co\.?\s*(?:kgaa|kg)|ag\s*&\s*co\.?\s*kgaa|"
         r"kgaa|gmbh|ag|se|plc|inc\.?|corp\.?|n\.?v\.?|s\.?a\.?)")
LIST_PAGE = "Liste_der_börsennotierten_deutschen_Unternehmen"


def titles(name: str) -> list[str]:
    """Article titles to try, best first. Wikipedia titles mostly leave the legal form out."""
    n = " ".join(name.split()).strip(" ,-")
    short = re.sub(rf"[\s,-]+{LEGAL}\s*$", "", n, flags=re.I)
    short = re.sub(rf"[\s,-]+{LEGAL}\s*$", "", short, flags=re.I).strip(" ,-&")
    bare = re.sub(r"[\s-]+(?:holding|group|gruppe|beteiligungs?)$", "", short, flags=re.I)
    out = [short, n, bare]
    if n.isupper() or short.isupper():
        out.append(short.title())
    # no guess from one very short word: "KAP" or "Viscom" lead to other things, the full name does not
    return [t for t in dict.fromkeys(out) if len(t) >= 3]


def proven(article: dict, entity: dict | None, lei: str | None, isins: set[str]) -> str | None:
    """'lei' or 'isin' when the article belongs to the company, else None. An item with another LEI is refused."""
    leis = set(W.truthy(entity, "P1278"))
    if lei and lei in leis:
        return "lei"
    if leis and lei:
        return None
    if isins & (set(W.truthy(entity, "P946")) | set(article.get("isins") or [])):
        return "isin"
    return None


def list_titles(client) -> dict[str, str]:
    """Comparable name -> article title, from the list of listed German companies on de.wikipedia."""
    from app.indices import name_key, wiki_title
    html = W.wiki_page(client, "de", urllib.parse.quote(LIST_PAGE))[0]
    out: dict[str, str] = {}
    for href, text in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>([^<]+)</a>', html):
        t = wiki_title(href)
        if t:
            for k in (name_key(text), name_key(t.replace("_", " "))):
                out.setdefault(k, t)
    return out


def find(client, name: str, lei: str | None, isins: set[str], known: dict[str, str], lang: str = "de") -> tuple[str, str, dict] | None:
    """(item, proof, article) or None. Raises W.Unavailable when pages cannot be read now."""
    from app.indices import name_key
    cand = [known[name_key(name)]] if name_key(name) in known else []
    for t in list(dict.fromkeys(cand + titles(name)))[:4]:
        a = W.article(client, lang, t)
        if not a.get("qid"):
            continue
        # the fact box first: it saves reading the item page of something else
        e = W.item(client, a["qid"])
        how = proven(a, e, lei, isins)
        if how:
            return a["qid"], how, a
    return None


def link(conn, client, deadline: float, limit: int = 500, slug: str | None = None) -> dict[str, int]:
    """Companies listed in Germany or in an index, without an item: find, prove, store."""
    todo = conn.execute(
        """select c.id::text as id, c.name, c.lei, c.homepage_url,
                  array(select value from company_identifiers i where i.company_id = c.id and i.scheme = 'isin' limit 200)
                  || array(select isin from company_listings l where l.company_id = c.id) as isins
           from companies c where c.merged_into_id is null and c.wikidata_id is null
             and (exists (select 1 from de_listed l where l.company_id = c.id) or exists (select 1 from index_members m where m.company_id = c.id))
             and (%s::text is null or c.slug = %s)
           order by c.name limit %s""", (slug, slug, limit)).fetchall()
    conn.commit()
    n = {"without item": len(todo), "tried": 0, "lei": 0, "isin": 0}
    if not todo:
        return n
    try:
        known = list_titles(client)
    except W.Unavailable as e:
        print(f"  {e}")
        return n
    for r in todo:
        if time.monotonic() > deadline:
            break
        try:
            hit = find(client, r["name"], r["lei"], set(r["isins"]), known)
        except W.Unavailable as e:
            print(f"  {e}; the rest on the next run")
            break
        n["tried"] += 1
        if hit and not conn.execute("select 1 from companies where wikidata_id = %s and merged_into_id is null", (hit[0],)).fetchone():
            conn.execute("update companies set wikidata_id = %s, wikipedia_de = %s where id = %s and wikidata_id is null",
                         (hit[0], hit[2].get("title"), r["id"]))
            n[hit[1]] += 1
        conn.commit()
    return n


ROLES = ((r"aufsichtsrat", "Chair of the supervisory board", "supervisory_board"), (r"verwaltungsrat", "Chair of the board of directors", "board_of_directors"),
         (r"\bceo\b|vorstandsvorsitz|vorsitzende\w* (?:des|der) vorstand|sprecher|alleinvorstand", "Chief Executive Officer", "executive"),
         (r"\bcfo\b|finanzvorst", "Chief Financial Officer", "executive"), (r"\bcoo\b", "Chief Operating Officer", "executive"),
         (r"\bcto\b", "Chief Technology Officer", "executive"), (r"vorstand|geschäftsführ|\bc[a-z]o\b", "Member of the management board", "management_board"))


def role_of(text: str) -> tuple[str, str] | None:
    """(role, body) of a role text in a fact box; None = the box does not say what the person does."""
    return next(((r, b) for rx, r, b in ROLES if re.search(rx, text or "", re.I)), None)


def fill_from_articles(conn, client, deadline: float, slug: str | None = None) -> dict[str, int]:
    """Website, industry and leaders from the fact box of a proven article, for listed companies that still miss them.
    Never over a value of another source; every value carries its source and the date of the reading."""
    from app.people import _upsert, person_key
    todo = conn.execute(
        """select c.id::text as id, c.wikipedia_de as title from companies c
           where c.merged_into_id is null and c.wikipedia_de is not null
             and (c.homepage_url is null or c.industry_label is null
                  or not exists (select 1 from company_people p where p.company_id = c.id))
             and (%s::text is null or c.slug = %s)
           order by c.name""", (slug, slug)).fetchall()
    conn.commit()
    n = {"articles": 0, "websites": 0, "industries": 0, "people": 0, "companies with people": 0}
    for r in todo:
        if time.monotonic() > deadline:
            break
        try:
            a = W.article(client, "de", r["title"], fresh_box=True)
        except W.Unavailable as e:
            print(f"  {e}; the rest on the next run")
            break
        n["articles"] += 1
        src = "Wikipedia (CC BY-SA 4.0)"
        if a.get("site"):
            n["websites"] += conn.execute("""update companies set homepage_url = %s, homepage_source = %s, homepage_as_of = %s
                                             where id = %s and homepage_url is null""", (a["site"], src, a.get("read"), r["id"])).rowcount
        if a.get("industry"):
            n["industries"] += conn.execute("""update companies set industry_label = %s, industry_source = %s, industry_as_of = %s, industry_ref = %s
                                               where id = %s and industry_label is null""",
                                            (a["industry"], src, a.get("read"), r["title"], r["id"])).rowcount
        rows = []
        for name, text in a.get("leaders") or []:
            hit = role_of(text)
            if hit:
                rows.append((r["id"], person_key(name), name, name, *hit, None, None, f"named in the fact box, read {a.get('read')}",
                             "wikipedia", None, None, None, r["title"], 0.7))
        if rows:
            _upsert(conn, rows)
            n["people"] += len(rows)
            n["companies with people"] += 1
        conn.commit()
    return n
