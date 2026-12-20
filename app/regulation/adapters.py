"""Adapters: each returns normalised items {external_id, url, title, published_at, language, teaser, doc_ref, doc_type}.
Only metadata and the short text a feed provides itself (<= 300 characters) are kept."""
import dataclasses
import html
import os
import re
import urllib.parse
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import feedparser
import httpx

from app.regulation.fetch import get, sec_user_agent
from app.regulation.sources import DIP_PUBLIC_KEY, Source

TEASER_MAX = 300


def clean(text: str | None, limit: int = TEASER_MAX) -> str | None:
    if not text:
        return None
    t = html.unescape(re.sub(r"<[^>]+>", " ", text))  # unescape first, so &nbsp; collapses like any space
    t = re.sub(r"[\u200b-\u200d\ufeff]", "", t)  # zero-width characters some CMSs put before titles
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return None
    return t if len(t) <= limit else t[: limit - 1].rsplit(" ", 1)[0] + "…"


def _dt(entry) -> datetime | None:
    for k in ("published_parsed", "updated_parsed", "created_parsed"):
        v = entry.get(k)
        if v:
            return datetime(*v[:6], tzinfo=UTC)
    return None


TIME_ATTR = re.compile(r'datetime="([0-9T:+\-.Z]+)"')


def _dt_from_markup(text: str | None) -> datetime | None:
    """Some feeds (ESMA) carry the date only inside the summary markup: <time datetime="...">."""
    m = TIME_ATTR.search(text or "")
    if not m:
        return None
    try:
        d = datetime.fromisoformat(m.group(1).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d.astimezone(UTC) if d.tzinfo else d.replace(tzinfo=UTC)


from app.regulation.hide import url_language  # noqa: E402

CELEX = re.compile(r"CELEX[:\s]*([0-9A-Z()]+)")
ESMA_REF = re.compile(r"\b(ESMA\d{2,3}-\d{2,4}-\d{2,6})\b")


def rss(src: Source, since: datetime) -> list[dict]:
    ua = sec_user_agent() if src.options.get("sec") else None
    r = get(src.url, **({"ua": ua} if ua else {}))
    feed = feedparser.parse(r.content)
    lang = (feed.feed.get("language") or "")[:2].lower() or None
    out = []
    for e in feed.entries:
        published = _dt(e) or _dt_from_markup(e.get("summary"))
        title = clean(e.get("title"), 1000)
        link = e.get("link")
        if not (published and title and link) or published < since:
            continue
        teaser = clean(e.get("summary"))
        if teaser and title and teaser.startswith(title):  # summary repeats the title (+ a date line): not a teaser
            rest = teaser[len(title):].strip()
            teaser = rest if len(rest) >= 60 else None
        doc_ref = None
        if src.options.get("celex"):
            m = CELEX.search(e.get("title", "")) or CELEX.search(e.get("summary", "") or "")
            if m:
                doc_ref = m.group(1)
                title = clean(re.sub(r"^\s*CELEX:[^:]+:\s*", "", title), 1000) or title
        m = ESMA_REF.search(f"{title} {teaser or ''}")
        if m and not doc_ref:
            doc_ref = m.group(1)
        out.append({"external_id": (e.get("id") or link)[:500], "url": link, "title": title[:1000], "published_at": published,
                    "language": (url_language(link) or e.get("language") or lang or ("de" if src.jurisdiction == "DE" else "en"))[:3],
                    "teaser": teaser if teaser and teaser != title else None, "doc_ref": doc_ref, "doc_type": src.doc_type})
    return out


def sitemap(src: Source, since: datetime) -> list[dict]:
    """Sitemap with a URL pattern (year/month in the path). Title comes from the slug; no page is fetched."""
    pat = re.compile(src.options["pattern"])
    seen, out = set(), []
    queue = [src.url]
    while queue and len(seen) < 20:
        u = queue.pop(0)
        if u in seen:
            continue
        seen.add(u)
        text = get(u).text
        for loc, lastmod in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>(?:\s*<lastmod>\s*([^<\s]+)\s*</lastmod>)?", text):
            if loc.endswith(".xml") and "sitemap" in loc:
                queue.append(loc)
                continue
            m = pat.search(loc)
            if not m:
                continue
            y, mo = int(m.group(1)), int(m.group(2))
            published = None
            if lastmod:
                try:
                    published = datetime.fromisoformat(lastmod.replace("Z", "+00:00"))
                    if published.tzinfo is None:
                        published = published.replace(tzinfo=UTC)
                except ValueError:
                    published = None
            month_start = datetime(y, mo, 1, tzinfo=UTC)
            if not published or published.year != y or published.month != mo:
                published = month_start  # the path month is the publication month; lastmod may be a later edit
            if published < since:
                continue
            slug = loc.rstrip("/").rsplit("/", 1)[-1]
            title = re.sub(r"\s+", " ", slug.replace("-", " ")).strip()
            title = title[:1].upper() + title[1:]
            out.append({"external_id": loc, "url": loc, "title": title, "published_at": published, "language": "en",
                        "teaser": None, "doc_ref": None, "doc_type": src.doc_type})
    return out


def dip(src: Source, since: datetime, max_pages: int = 40) -> list[dict]:
    """DIP Bundestag API: legislative procedures (Vorgänge) since a date; we keep the official abstract (shortened)."""
    key = os.environ.get(src.options.get("api_key_env", ""), "") or DIP_PUBLIC_KEY
    params = {"f.datum.start": since.date().isoformat(), "format": "json", "apikey": key}
    out, cursor = [], None
    for _ in range(max_pages):
        p = dict(params)
        if cursor:
            p["cursor"] = cursor
        j = get(src.url, params=p).json()
        docs = j.get("documents", [])
        for d in docs:
            if d.get("vorgangstyp") not in ("Gesetzgebung", "EU-Vorlage", "Verordnung", "Rechtsverordnung", "Antrag"):
                continue
            datum = d.get("datum") or d.get("aktualisiert", "")[:10]
            try:
                published = datetime.fromisoformat(datum[:10]).replace(tzinfo=UTC)
            except ValueError:
                continue
            ds = d.get("drucksache") or {}
            out.append({"external_id": f"dip-{d['id']}", "url": f"https://dip.bundestag.de/vorgang/{d['id']}",
                        "title": clean(d.get("titel"), 1000) or f"Vorgang {d['id']}", "published_at": published, "language": "de",
                        "teaser": clean(d.get("abstract")), "doc_ref": ds.get("dokumentnummer") if isinstance(ds, dict) else None,
                        "doc_type": d.get("vorgangstyp", "legislative procedure")})
        new_cursor = j.get("cursor")
        if not docs or new_cursor == cursor:
            break
        cursor = new_cursor
    return out


ADAPTERS = {"rss": rss, "sitemap": sitemap, "api": dip}


def default_since(months: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=31 * months)


# ───────────────────────── HTML list pages (allowed by robots.txt; list page only, never detail pages) ─────────────────────────
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
MONTHS_DE = {"januar": 1, "februar": 2, "märz": 3, "maerz": 3, "april": 4, "mai": 5, "juni": 6, "juli": 7, "august": 8,
             "september": 9, "oktober": 10, "november": 11, "dezember": 12}
DATE_PATTERNS = [  # month names in any case: some lists print "16 APRIL 2026"
    (re.compile(r'datetime="(\d{4}-\d{2}-\d{2}[^"]*)"'), "iso"),
    (re.compile(r"\b(\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* (20\d\d)\b", re.I), "dmy_en"),
    (re.compile(r"\b(\d{1,2})\.? (Januar|Februar|März|Maerz|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember) (20\d\d)\b", re.I), "dmy_de"),
    (re.compile(r"\b(\d{2})[./](\d{2})[./](20\d\d)\b"), "dmy_num"),
    (re.compile(r"\b(20\d\d)-(\d{2})-(\d{2})\b"), "ymd"),
]


def _date_in(block: str) -> datetime | None:
    for rx, kind in DATE_PATTERNS:
        m = rx.search(block)
        if not m:
            continue
        try:
            if kind == "iso":
                d = datetime.fromisoformat(m.group(1).replace("Z", "+00:00"))
                return d.astimezone(UTC) if d.tzinfo else d.replace(tzinfo=UTC)
            if kind == "dmy_en":
                return datetime(int(m.group(3)), MONTHS[m.group(2)[:3].lower()], int(m.group(1)), tzinfo=UTC)
            if kind == "dmy_de":
                return datetime(int(m.group(3)), MONTHS_DE[m.group(2).lower()], int(m.group(1)), tzinfo=UTC)
            if kind == "dmy_num":
                return datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)), tzinfo=UTC)
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=UTC)
        except (ValueError, KeyError):
            continue
    return None


def html_list(src: Source, since: datetime) -> list[dict]:
    """A public list page split into blocks; per block: first matching link (+ its text or a heading), a date, an
    optional description. Only the list page is read; detail pages are never fetched. Options: block, link (named
    groups href and optionally title), title, teaser, ref, date (a regex whose group 1 holds the date, when the
    block carries other dates too), language."""
    o = src.options
    ua = {"ua": sec_user_agent()} if o.get("sec") else {}
    base = re.match(r"https?://[^/]+", src.url).group(0)
    out, pages = [], [src.url] + [src.url + o["page_param"].format(n=n) for n in range(1, o.get("pages", 1))] if o.get("page_param") else [src.url]
    for page_url in pages:
        text = get(page_url, **ua).text
        if re.search(r"cf-chl|challenge-platform|Just a moment\.\.\.|radware", text[:5000], re.I):
            raise RuntimeError("challenge page returned; not bypassed")
        base_tag = re.search(r'<base\s+href="([^"]+)"', text[:30000], re.I)  # relative links resolve against it (CJEU)
        for block in re.split(o["block"], text)[1:]:
            m = re.search(o["link"], block, re.S)
            if not m:
                continue
            href = html.unescape(m.group("href")).strip()
            if href.startswith("http"):
                url = href
            elif base_tag and not href.startswith("/"):
                url = urllib.parse.urljoin(base_tag.group(1), href)
            else:
                url = base + ("" if href.startswith("/") else "/") + href
            title = clean(m.groupdict().get("title") or "", 1000)
            if o.get("title"):
                tm = re.search(o["title"], block, re.S)
                title = clean(tm.group(1), 1000) if tm else title
            if o.get("date"):
                dm = re.search(o["date"], block, re.S)
                published = _date_in(dm.group(1)) if dm else None
            else:
                published = _date_in(block)
            if not (title and published) or published < since:
                continue
            teaser = None
            if o.get("teaser"):
                tm = re.search(o["teaser"], block, re.S)
                teaser = clean(tm.group(1)) if tm else None
            ref = None
            if o.get("ref"):
                rm = re.search(o["ref"], block, re.S)
                ref = clean(rm.group(1), 80) if rm else None
            out.append({"external_id": url[:500], "url": url, "title": title, "published_at": published,
                        "language": o.get("language", "en"), "teaser": teaser if teaser != title else None,
                        "doc_ref": ref, "doc_type": src.doc_type})
    return out


# ───────────────────────── EUR-Lex CELLAR SPARQL (official, public) ─────────────────────────
SPARQL_TITLE_FILTER = ("international accounting standard|sustainability reporting|corporate sustainability|financial reporting|"
                       "single electronic reporting format|single access point|prospectus|market abuse|transparency requirements|"
                       "statutory audit|credit institutions|capital requirements|solvency ii|insurance and reinsurance|"
                       "sustainability-related disclosures|taxonomy|non-financial|benchmark|shareholder rights|listing act")


def eurlex_sparql(src: Source, since: datetime, limit: int = 400) -> list[dict]:
    q = f"""PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
SELECT DISTINCT ?celex ?date ?title ?type WHERE {{
  ?work cdm:resource_legal_id_celex ?celex ;
        cdm:work_date_document ?date ;
        cdm:work_has_resource-type ?type .
  FILTER(?date >= "{since.date().isoformat()}"^^xsd:date)
  FILTER(?type IN (<http://publications.europa.eu/resource/authority/resource-type/REG>,
                   <http://publications.europa.eu/resource/authority/resource-type/REG_DEL>,
                   <http://publications.europa.eu/resource/authority/resource-type/REG_IMPL>,
                   <http://publications.europa.eu/resource/authority/resource-type/DIR>,
                   <http://publications.europa.eu/resource/authority/resource-type/DIR_DEL>,
                   <http://publications.europa.eu/resource/authority/resource-type/DEC>))
  ?expr cdm:expression_belongs_to_work ?work ;
        cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/ENG> ;
        cdm:expression_title ?title .
  FILTER(regex(str(?title), "{SPARQL_TITLE_FILTER}", "i"))
}} ORDER BY DESC(?date) LIMIT {int(limit)}"""
    r = get(src.url, params={"query": q, "format": "application/sparql-results+json"},
            headers={"Accept": "application/sparql-results+json"})
    out, seen = [], set()
    for b in r.json().get("results", {}).get("bindings", []):
        celex = b["celex"]["value"]
        if celex in seen:
            continue
        seen.add(celex)
        try:
            published = datetime.fromisoformat(b["date"]["value"][:10]).replace(tzinfo=UTC)
        except ValueError:
            continue
        t = b["type"]["value"].rsplit("/", 1)[-1]
        out.append({"external_id": f"celex-{celex}", "url": f"https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{celex}",
                    "title": clean(b["title"]["value"], 1000), "published_at": published, "language": "en", "teaser": None,
                    "doc_ref": f"CELEX {celex}", "doc_type": {"REG": "regulation", "REG_DEL": "delegated regulation", "REG_IMPL": "implementing regulation",
                                                             "DIR": "directive", "DIR_DEL": "delegated directive", "DEC": "decision"}.get(t, t)})
    return out


# ───────────────────────── EU "Have Your Say" (Better Regulation portal, public JSON) ─────────────────────────
def have_your_say(src: Source, since: datetime, pages: int = 6, skip_failed: bool = False) -> list[dict]:
    """The portal does not sort by date, so the archive reads every page (about 42 of 100); its server fails now and then
    on single pages: skip_failed (archive) passes over such a page instead of losing the whole run."""
    out = []
    for page in range(pages):
        try:
            j = get(src.url, params={"language": "EN", "size": 100, "page": page}).json()
        except RuntimeError:
            if skip_failed:
                continue
            raise
        items = (j.get("initiativeResultDtoPage") or {}).get("content", [])
        if not items:
            break
        for it in items:
            start = None
            for st in it.get("currentStatuses") or []:
                v = st.get("feedbackStartDate")
                if v:
                    try:
                        start = datetime.strptime(v[:19], "%Y/%m/%d %H:%M:%S").replace(tzinfo=UTC)
                    except ValueError:
                        pass
            if not start or start < since:
                continue
            title = clean(it.get("shortTitle"), 1000)
            if not title:
                continue
            iid = int(it["id"])
            out.append({"external_id": f"hys-{iid}", "url": f"https://ec.europa.eu/info/law/better-regulation/have-your-say/initiatives/{iid}_en",
                        "title": title, "published_at": start, "language": "en", "teaser": None,
                        "doc_ref": it.get("reference"), "doc_type": f"consultation ({it.get('foreseenActType') or 'initiative'})"})
    return out


ADAPTERS.update({"html": html_list, "sparql": eurlex_sparql, "hys": have_your_say})


# ───────────────────────── Federal Register (official JSON API, public domain) ─────────────────────────
FR_FIELDS = ("title", "type", "abstract", "document_number", "html_url", "publication_date", "agencies")


def federal_register(src: Source, since: datetime, until: datetime | None = None) -> list[dict]:
    """Documents of the agencies in options['agencies'] (slugs from /api/v1/agencies.json) and the document types in
    options['types'] published since a date. The regular run reads only the last options['recent_days'] days; the
    archive passes until= and reads month by month. Notices carry topic_required: kept only when a topic matches."""
    o = src.options
    if until is None:
        since = max(since, datetime.now(UTC) - timedelta(days=o.get("recent_days", 21)))
    params: list[tuple[str, str]] = [("per_page", "1000"), ("order", "oldest"),
                                     ("conditions[publication_date][gte]", since.date().isoformat())]
    if until is not None:
        params.append(("conditions[publication_date][lte]", until.date().isoformat()))
    params += [("conditions[agencies][]", a) for a in o["agencies"]]
    params += [("conditions[type][]", t) for t in o["types"]]
    params += [("fields[]", f) for f in FR_FIELDS]
    url: str | None = f"{src.url}?{urllib.parse.urlencode(params)}"
    out, pages = [], 0
    while url and pages < o.get("max_pages", 20):
        j = get(url).json()
        pages += 1
        for d in j.get("results") or []:
            out.append(fr_item(d, src.doc_type))
        url = j.get("next_page_url")
    return [it for it in out if it]


def fr_item(d: dict, default_type: str) -> dict | None:
    try:
        published = datetime.fromisoformat(d["publication_date"]).replace(tzinfo=UTC)
    except (KeyError, TypeError, ValueError):
        return None
    title, number, link = clean(d.get("title"), 1000), d.get("document_number"), d.get("html_url")
    if not (title and number and link):
        return None
    kind = (d.get("type") or default_type).lower()
    return {"external_id": f"fr-{number}", "url": link, "title": title, "published_at": published, "language": "en",
            "teaser": clean(d.get("abstract")), "doc_ref": f"FR Doc. {number}", "doc_type": kind,
            "topic_required": kind == "notice"}


ADAPTERS["federal_register"] = federal_register


def adapter(src: Source):
    """The fetch function of a source: options['adapter'] when two sources share an access method, else the method."""
    return ADAPTERS[src.options.get("adapter", src.access_method)]


# ───────────────────────── archive mode: history beyond what a feed carries ─────────────────────────
ARCHIVE_KEYS = {"url", "start", "max_pages", "method", "call", "kwargs", "months", "note"}


class NoArchive(Exception):
    """The source offers no archive we may read; the message says why."""


def archive(src: Source, since: datetime, now: datetime | None = None) -> Iterator[tuple[str, list[dict]]]:
    """Yield (what was read, items) step by step, so the caller can store and commit as it goes.

    options['archive'] is one of
      {"call": True, "kwargs": {...}}          the source's own adapter, with a longer reach (APIs, SPARQL, sitemaps)
      {"months": True}                         the adapter month by month (since=…, until=…), for search APIs
      {"url": "...{year}...", ...}             one list page per year since `since`
      {"url": "...{n}...", "start", "max_pages", "method", <html_list options>}
                                               numbered pages, newest first, until a page brings nothing new in the window
      {"note": "..."}                          no archive; the note says why
    Other keys override the source's options for these pages (an archive list can differ from the feed)."""
    spec = src.options.get("archive")
    if not spec or "note" in spec:
        raise NoArchive((spec or {}).get("note") or "no archive or paging mechanism known")
    now = now or datetime.now(UTC)
    fn = adapter(src)
    if spec.get("call"):
        yield src.url, fn(src, since, **spec.get("kwargs", {}))
        return
    if spec.get("months"):
        start = since
        while start <= now:
            end = (start.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1)
            yield f"{start.date()}..{end.date()}", fn(src, start, until=end)
            start = end + timedelta(days=1)
        return
    opts = {k: v for k, v in src.options.items() if k != "archive"}
    opts.update({k: v for k, v in spec.items() if k not in ARCHIVE_KEYS})
    fn = ADAPTERS[spec.get("method", src.access_method)]
    paged = "{n}" in spec["url"]
    urls = ([spec["url"].format(n=n) for n in range(spec.get("start", 0), spec.get("start", 0) + spec.get("max_pages", 200))]
            if paged else [spec["url"].format(year=y) for y in range(since.year, now.year + 1)])
    seen: set[str] = set()
    for url in urls:
        try:
            items = fn(dataclasses.replace(src, url=url, options=opts), since)
        except httpx.HTTPStatusError as e:
            if paged and e.response.status_code == 404:  # past the last page
                return
            raise
        fresh = [it for it in items if it["external_id"] not in seen]
        seen.update(it["external_id"] for it in fresh)
        yield url, fresh
        if paged and not fresh:  # everything on the page is older than `since`, or the site ignores the page number
            return
