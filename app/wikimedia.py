"""Wikipedia, Wikidata and Commons through the pages their robots.txt permits.

Permitted for every bot (read 2026-12-03): article, item and file pages /wiki/<title>, media on upload.wikimedia.org
(except /wikipedia/commons/archive/) and the dumps on dumps.wikimedia.org. Disallowed: /w/ (api.php), /api/ (REST),
/wiki/Special: (EntityData) and query.wikidata.org/sparql. So: one page at a time, 5 seconds apart, gzip, no query
parameters, and a disk cache, because Wikimedia asks for low speed and cached pages.

Items come from /wiki/Q… in the JSON shape of the Wikidata API (claims, ranks, qualifiers), limited to the properties
the app uses. Finding an item by LEI or CIK needs the dump: app/wikidata_dump.py.
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse
from datetime import date
from pathlib import Path

import httpx

from app.core.source_keys import get_key

PAUSE_S = 5.0
CACHE = Path(__file__).resolve().parent.parent / "data" / "cache" / "wikimedia"
ITEM_TTL_DAYS, TITLE_TTL_DAYS = 30, 180
PROPS = ("P17", "P31", "P154", "P169", "P414", "P452", "P488", "P856", "P946", "P1278", "P3320", "P5531", "P8972")
# ISO codes of the country items that occur for listed companies (P17)
COUNTRY = {"Q183": "DE", "Q142": "FR", "Q55": "NL", "Q29999": "NL", "Q29": "ES", "Q38": "IT", "Q31": "BE", "Q33": "FI", "Q27": "IE",
           "Q32": "LU", "Q145": "GB", "Q39": "CH", "Q34": "SE", "Q35": "DK", "Q20": "NO", "Q40": "AT", "Q45": "PT", "Q785": "JE",
           "Q3311985": "GG", "Q25230": "GG", "Q9676": "IM", "Q30": "US", "Q16": "CA", "Q23635": "BM", "Q5785": "KY", "Q229": "CY",
           "Q233": "MT", "Q41": "GR", "Q36": "PL", "Q213": "CZ", "Q28": "HU", "Q801": "IL", "Q17": "JP", "Q148": "CN", "Q334": "SG",
           "Q408": "AU", "Q189": "IS", "Q155": "BR", "Q884": "KR", "Q668": "IN", "Q77": "UY", "Q241": "CU", "Q96": "MX"}
_last = [0.0]
_lock = threading.Lock()


class Unavailable(Exception):
    """The page could not be read now (refusal, limit, network). Callers keep what they have."""


def user_agent() -> str:
    """Descriptive, without personal data. An operator can set an own text (Settings > Data sources)."""
    return get_key("WIKIMEDIA_USER_AGENT") or "opencompanyfacts-bot/0.2 (company facts research; reads single wiki pages slowly; honours robots.txt)"


def new_client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": user_agent(), "Accept-Encoding": "gzip"}, timeout=60, follow_redirects=True)


def fetch(client: httpx.Client, url: str, tries: int = 2) -> httpx.Response:
    """One GET, at least PAUSE_S after the previous one of this process. 404 is returned; a limit is respected."""
    why = ""
    for attempt in range(tries):
        with _lock:
            time.sleep(max(0.0, PAUSE_S * (attempt + 1) - (time.monotonic() - _last[0])))
            try:
                r = client.get(url)
            except httpx.TransportError as e:
                why = e.__class__.__name__
                continue
            except httpx.RequestError as e:         # robots.txt disallows it
                raise Unavailable(str(e)) from e
            finally:
                _last[0] = time.monotonic()
        if r.status_code in (200, 404, 410):
            return r
        why = f"HTTP {r.status_code}"
        if r.status_code == 429:
            wait = r.headers.get("retry-after", "")
            if not wait.isdigit() or int(wait) > 120:
                break
            time.sleep(int(wait))
        else:
            break                                    # 403 or 5xx: come back on a later run
    raise Unavailable(f"{url}: {why}")


def _cached(name: str, days: int):
    f = CACHE / name
    try:
        if time.time() - f.stat().st_mtime < days * 86400:
            return json.loads(f.read_text("utf-8"))
    except (OSError, ValueError):
        pass
    return None


def _store(name: str, value) -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = CACHE / f".{name}.tmp"
    tmp.write_text(json.dumps(value, ensure_ascii=False), "utf-8")
    tmp.replace(CACHE / name)


def wiki_page(client, lang: str, title: str) -> tuple[str, str | None]:
    """(HTML, revision id) of an article page."""
    r = fetch(client, f"https://{lang}.wikipedia.org/wiki/{title}")
    if r.status_code != 200:
        raise Unavailable(f"{lang}:{title}: HTTP {r.status_code}")
    m = re.search(r'"wgRevisionId":(\d+)', r.text)
    return r.text, (m.group(1) if m else None)


def fact_box(html: str) -> dict:
    """ISINs, website, industry and leaders [(name, role text)] of the fact box of a German company article."""
    from lxml import html as LH
    out = {"isins": [], "site": None, "industry": None, "leaders": []}
    m = re.search(r'<table[^>]*class="[^"]*infobox.*?</table>', html, re.S)
    if not m:
        return out
    doc = LH.fromstring(re.sub(r"<sup\b.*?</sup>", "", m.group(0), flags=re.S))
    flat = lambda n: " ".join("".join(n.itertext()).split())  # noqa: E731
    out["isins"] = sorted(set(re.findall(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b", " ".join(doc.itertext()))))
    for tr in doc.xpath(".//tr"):
        td = tr.xpath("./td|./th")
        if len(td) != 2:
            continue
        key = flat(td[0])
        if key == "Website":
            out["site"] = next((u for u in td[1].xpath(".//a/@href") if re.match(r"https?://", u) and "wiki" not in u), None)
        elif key == "Branche" and 3 <= len(flat(td[1])) <= 80:
            out["industry"] = flat(td[1])
        elif key == "Leitung":
            parts = [flat(li) for li in td[1].xpath(".//li")]
            if not parts:
                for br in td[1].xpath(".//br"):
                    br.tail = "\n" + (br.tail or "")
                parts = [" ".join(x.split()) for x in "".join(td[1].itertext()).split("\n")]
            out["leaders"] = [x for x in map(_leader, parts) if x][:20]
    return out


def _leader(text: str) -> tuple[str, str] | None:
    """"Jane Doe (CFO)" or "Jane Doe, Vorstandsvorsitzende" -> (name, role text). Not a person's name: None."""
    m = re.fullmatch(r"([^(,;:]+?)(?:\s*,?\s*\(([^)]*)\)|\s*,\s*(.+))?", text.strip(" ,;"))
    if not m:
        return None
    name, role = m.group(1).strip(), (m.group(2) or m.group(3) or "").strip()
    name = re.sub(r"^(?:(?:Prof|Dr|Dipl)\.[-\w.]*\s*)+", "", name)
    ok = re.fullmatch(r"(?:[A-ZÀ-Ž][\w.'’-]*|von|van|der|de|zu|den|la|di|del|bin)(?:\s+(?:[A-ZÀ-Ž][\w.'’-]*|von|van|der|de|zu|den|la|di|del|bin)){1,4}", name)
    return (name, role) if ok and len(name) <= 60 else None


def article(client, lang: str, title: str, fresh_box: bool = False) -> dict:
    """{"qid", "isins", "site", "industry", "leaders"} of an article page: its Wikidata item and its fact box
    ({"qid": None} = no article)."""
    title = title.replace(" ", "_")
    name = f"title-{lang}-{urllib.parse.quote(title, safe='')[:150]}.json"
    hit = _cached(name, TITLE_TTL_DAYS if not fresh_box else ITEM_TTL_DAYS)
    if hit is not None and not (fresh_box and hit["qid"] and "leaders" not in hit):
        return hit
    r = fetch(client, f"https://{lang}.wikipedia.org/wiki/{urllib.parse.quote(title, safe='_(),.-')}")
    m = re.search(r'"wgWikibaseItemId":"(Q\d+)"', r.text) if r.status_code == 200 else None
    out = {"qid": m.group(1) if m else None, "title": title, "read": date.today().isoformat(), **(fact_box(r.text) if m else {"isins": []})}
    _store(name, out)
    return out


def item_of_article(client, lang: str, title: str) -> str | None:
    return article(client, lang, title)["qid"]


def item(client, qid: str, max_age_days: int = ITEM_TTL_DAYS, cached_only: bool = False) -> dict | None:
    """{"id", "label", "claims", "read"} of an item; None = no such item (or not cached, with cached_only)."""
    if not re.fullmatch(r"Q\d+", qid or ""):
        return None
    hit = _cached(f"{qid}.json", 3650 if cached_only else max_age_days)
    if hit is not None or cached_only:
        return hit
    r = fetch(client, f"https://www.wikidata.org/wiki/{qid}")
    if r.status_code != 200:
        return None
    e = parse_item(r.text, qid)
    e["read"] = date.today().isoformat()
    _store(f"{qid}.json", e)
    return e


def _snak_value(node) -> object:
    """Value of one snak in the shape of the API: {"id", "label"} for items, text for everything else."""
    v = node.xpath('.//div[contains(concat(" ", @class, " "), " wikibase-snakview-value ")]')
    if not v or "variation-valuesnak" not in v[0].get("class", ""):
        return None
    a = v[0].xpath(".//a")
    if a:
        t = a[0].get("title") or ""
        if re.fullmatch(r"Q\d+", t):
            return {"id": t, "label": "".join(a[0].itertext()).strip()}
        href = a[0].get("href") or ""
        if "/wiki/File:" in href:
            return urllib.parse.unquote(href.split("/wiki/File:", 1)[1]).replace("_", " ")
        if "free" in a[0].get("class", "").split():
            return href
        return "".join(a[0].itertext()).strip()
    for sup in v[0].xpath(".//sup"):
        sup.drop_tree()
    return " ".join("".join(v[0].itertext()).split())


def parse_item(html: str, qid: str) -> dict:
    """Statements of an item page (only PROPS), in page order, with rank and qualifiers."""
    from lxml import html as LH
    doc = LH.fromstring(html)
    title = doc.xpath('//span[contains(@class, "wikibase-title-label")]')
    claims: dict[str, list[dict]] = {}
    for p in PROPS:
        for st in doc.xpath(f'//div[@id="{p}"]//div[contains(concat(" ", @class, " "), " wikibase-statementview ")]'):
            main = st.xpath('.//div[contains(@class, "wikibase-statementview-mainsnak")][not(contains(@class, "container"))]')
            if not main:
                continue
            value = _snak_value(main[0])
            if value in (None, ""):
                continue
            cls = st.get("class", "")
            rank = next((x for x in ("preferred", "deprecated") if f"wb-{x}" in cls), "normal")
            quals: dict[str, list[dict]] = {}
            prop = None
            for q in st.xpath('./div[contains(@class, "wikibase-statementview-mainsnak-container")]'
                              '//div[contains(@class, "wikibase-statementview-qualifiers")]'
                              '//div[contains(concat(" ", @class, " "), " wikibase-snakview ")]'):
                a = q.xpath('.//div[@class="wikibase-snakview-property"]/a')
                prop = (a[0].get("title") or "").removeprefix("Property:") if a else prop
                qv = _snak_value(q)
                if prop and qv not in (None, ""):
                    quals.setdefault(prop, []).append({"datavalue": {"value": qv}})
            claims.setdefault(p, []).append({"mainsnak": {"datavalue": {"value": value}}, "rank": rank, "qualifiers": quals})
    return {"id": qid, "label": "".join(title[0].itertext()).strip() if title else None, "claims": claims}


def truthy(entity: dict | None, prop: str) -> list:
    """Values of the best rank (what wdt: gives in SPARQL): preferred ones, else normal ones; never deprecated."""
    cs = (entity or {}).get("claims", {}).get(prop, [])
    best = [c for c in cs if c["rank"] == "preferred"] or [c for c in cs if c["rank"] == "normal"]
    return [c["mainsnak"]["datavalue"]["value"] for c in best]


MONTHS = {m: i + 1 for i, m in enumerate(("january", "february", "march", "april", "may", "june", "july", "august", "september",
                                          "october", "november", "december"))}


def wd_date(text: str | None) -> date | None:
    """"23 May 2024", "May 2024" or "2024" as printed on item pages (missing parts = 1)."""
    m = re.fullmatch(r"(?:(?:(\d{1,2}) )?([A-Za-z]+) )?(\d{4})", (text or "").strip())
    if not m or (m.group(2) and m.group(2).lower() not in MONTHS):
        return None
    try:
        return date(int(m.group(3)), MONTHS[m.group(2).lower()] if m.group(2) else 1, int(m.group(1) or 1))
    except ValueError:
        return None


def file_page(client, file_name: str) -> dict | None:
    """Licence, author and thumbnails of a Commons file, from its file page. None = no such file."""
    name = file_name.replace(" ", "_")
    r = fetch(client, f"https://commons.wikimedia.org/wiki/File:{urllib.parse.quote(name, safe='_(),.-')}")
    return parse_file_page(r.text) if r.status_code == 200 else None


def parse_file_page(html: str) -> dict | None:
    from lxml import html as LH
    doc = LH.fromstring(re.sub(r"<style\b.*?</style>", "", html, flags=re.S))

    def cls(name: str) -> str | None:
        # old template classes carry an encoded underscore ("licensetpl&#95;short"); the parser decodes it
        for n in doc.xpath(f'//*[contains(concat(" ", @class, " "), " {name} ")]'):
            t = " ".join("".join(n.itertext()).split())
            if t:
                return t[:300]
        return None

    def field(key: str) -> str | None:
        n = doc.xpath(f'//td[@id="fileinfotpl_{key}"]/following-sibling::td[1]')
        return " ".join("".join(n[0].itertext()).split())[:500] if n else None
    thumbs: dict[int, str] = {}
    for a in doc.xpath('//a[contains(@class, "mw-thumbnail-link")]'):
        m = re.search(r"/(?:lossy-page1-)?(\d+)px-", a.get("href") or "")
        if m:
            thumbs[int(m.group(1))] = (a.get("href") or "").split("?")[0]
    for m in re.finditer(r"(\S+/(?:lossy-page1-)?(\d+)px-\S+)", " ".join(doc.xpath('//div[@id="file"]//img/@srcset'))):
        thumbs.setdefault(int(m.group(2)), m.group(1).split("?")[0])
    orig = doc.xpath('//div[contains(@class, "fullMedia")]//a[@class="internal"]/@href') or doc.xpath('//a[@class="internal"]/@href')
    if not orig and not thumbs:
        return None
    img = doc.xpath('//div[@id="file"]//img')
    fix = lambda u: "https:" + u if u.startswith("//") else u  # noqa: E731
    # a file can be offered under several licences; any of them may be used
    short = [" ".join("".join(n.itertext()).split()) for n in doc.xpath('//*[contains(concat(" ", @class, " "), " licensetpl_short ")]')]
    return {"licences": list(dict.fromkeys(s for s in short if s)), "licence": cls("licensetpl_short"), "usage": cls("licensetpl_long"), "licence_url": cls("licensetpl_link"),
            "artist": field("aut") or cls("licensetpl_aut"), "credit": field("src"), "description": field("desc"),
            "attribution_required": (cls("licensetpl_attr_req") or "").lower() == "true",
            "original": fix(orig[0]).split("?")[0] if orig else None, "thumbs": {k: fix(v) for k, v in thumbs.items()},
            "width": int(img[0].get("data-file-width") or 0) if img else 0,
            "height": int(img[0].get("data-file-height") or 0) if img else 0,
            "categories": [" ".join("".join(x.itertext()).split()) for x in doc.xpath('//div[@id="mw-normal-catlinks"]//li/a')]}
