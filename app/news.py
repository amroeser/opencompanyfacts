"""Financial news per company: metadata only (headline, time, source, link), never article bodies.

    python -m app.news                       # one batch (index members first, then companies with financials)
    python -m app.news --company siemens     # one company (any slug)
    python -m app.news --limit 10            # at most 10 companies (default: every due company within the time budget)
    python -m app.news --max-minutes 30      # time budget (default: grows with the number of due companies, 20-150 min)
    python -m app.news --discover            # look for issuer feeds again even if checked recently
    python -m app.news --no-gdelt            # issuer feeds only
    python -m app.news --index DAX           # only members of one index (still due ones only)
    python -m app.news --dry-run             # print the derived search config, fetch nothing

Speed: the issuers' sites are read by NEWS_WORKERS threads (default 8), GDELT by one thread of its own. Per host nothing
gets faster: one request at a time, HOST_DELAY (or Crawl-delay) between request starts, robots.txt for every redirect
hop. Nearly all the time of a run is waiting for those delays, so different hosts wait side by side. Not asked again:
a page already read for the same company in this run, a host that cannot be reached (news_hosts, retried after 5 h up
to 7 days), GDELT while it throttles (remembered there too), a release page read before (news_targets.read_urls).
Feeds and list pages are asked with ETag/Last-Modified.

Which companies are fetched and how they are searched comes from the database, not from a list:
  * order: members of an index (index_members; INDEX_ORDER first: DAX, MDAX, SDAX, TecDAX), then companies listed in
    Germany (de_listed, read every 7 days like the rest), then companies with financial_values; within a tier never-fetched first, then oldest (news_targets.last_run_at), then members of the
    smallest index first. Due: index members read through feeds or list pages after FAST_REFRESH (24 h), other
    index members after 24 h, the rest after 7 days.
    Each run takes every due company until its time budget ends (app.core.budget: 20 min, plus 0.4 min per
    due company, at most 150 min), so a backlog of new index constituents is cleared in a day or two.
  * GDELT phrase and headline aliases: the name in the index constituent list ("Munich Re"), the company name
    with its legal form stripped ("Bayerische Motoren Werke Aktiengesellschaft" -> "Bayerische Motoren Werke"),
    the name with a short legal form ("RWE AG"), and a ticker that spells the initials of the name ("BMW").
  * a name that another company in the database shortens to as well ("Merck": Merck KGaA and Merck & Co.) is
    ambiguous: then only forms with the legal form count. Companies whose name extends one of ours
    ("Siemens Energy" for "Siemens") are siblings: excluded in the GDELT query and cut out of a headline
    before it is matched.
  * issuer feeds: RSS/Atom links (<link rel=alternate> or a feed link) on the issuer's homepage
    (companies.homepage_url, from Wikidata) or on up to two press/news pages linked from it; kept in
    news_targets and looked for again every FEED_RECHECK_DAYS days.
  * app/news_sources.json: optional overrides per slug (query_name, aliases, tickers, site, press_pages,
    feeds, exclude = words after the name that make it something else, e.g. "Leverkusen" after "Bayer").
One run at a time (Postgres advisory lock); at most one GDELT request per GDELT_DELAY seconds of the run's budget.

Sources:
  * GDELT DOC 2.0 API (open data; citation + link to https://www.gdeltproject.org/ required;
    at most one request every 5 s, we wait 12 s and back off further after a throttle answer).
  * Issuers' own press-release list pages (static HTML: links to the release pages with a date), for issuers
    without a feed: found on the homepage's press/news pages, read like a feed (titles, dates, links only).
  * else the issuer's sitemaps (robots.txt Sitemap lines): release addresses under a press/news path, the newest
    SITEMAP_NEW_PAGES not stored yet per run, each read for its own og:title and publication date (meta tags,
    JSON-LD datePublished); a page without a date is skipped.
  * Issuer RSS/Atom feeds published on the issuer's own pages (robots.txt per RFC 9309 via app/robots.py,
    one request per host every 5 s or the host's Crawl-delay if longer, honest User-Agent).
  * Press-release lists that scripts fill (JSRENDER=1, app.jsrender): when neither a feed nor a static list is found,
    the first press pages (or, if the homepage links none in its static HTML, the rendered homepage's press links)
    are rendered by the optional rendering job and the rendered list is read like the static one (channel
    "rendered:<page>", re-rendered daily while it is in use).
  * Newswire feeds: EQS (eqs-news.com and its widgets) not used - its legal notice allows storage in databases only with
    written consent (app.jsrender.policy.TERMS_EXCLUDED); GlobeNewswire stays disabled until its feed terms are confirmed.
"""
import argparse
import json
import os
import queue
import re
import threading
import time
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

import feedparser
import httpx

from app import jsrender, news_health, robots
from app.core.budget import run_minutes
from app.db import connect

UA = "opencompanyfacts/0.1 (open-source research project)"
SOURCES = Path(__file__).resolve().parent / "news_sources.json"
GDELT = "https://api.gdeltproject.org/api/v2/doc/doc"
GDELT_DELAY = 12.0  # GDELT asks for at most one request every 5 s; it still throttled at 6 s
GDELT_BACKOFF = 60.0  # wait after a throttle answer, outside the one request per GDELT_DELAY
GDELT_RETRIES = 1  # retries of one query after throttle answers (none while a throttle is remembered)
GDELT_BUDGET = 90  # GDELT requests per run (a 30-company batch needs 30-60)
GDELT_STOP_AFTER = 1  # companies in a row whose queries stayed throttled: no more GDELT in this run
GDELT_ERRORS_STOP = 3  # connection errors in a row: the same
GDELT_MIN_PHRASE = 4  # GDELT answers "The specified phrase is too short" for e.g. "RWE"
THEMES = ("(theme:ECON_STOCKMARKET OR theme:ECON_EARNINGSREPORT OR theme:ECON_MERGERACQUISITION OR theme:ECON_IPO "
          "OR theme:ECON_BANKRUPTCY OR theme:ECON_DEBT)")
HOST_DELAY = 5.0
MIN_CONFIDENCE = 0.6
DESC_MAX = 300
BATCH = 10_000  # no fixed batch: the time budget ends a run (a fixed 30-40 never reached the MDAX/SDAX)
BASE_MINUTES, MINUTES_PER_COMPANY, MAX_MINUTES = 20.0, 0.4, 150.0  # ~2 GDELT requests of 12 s per company
INDEX_ORDER = ["DAX", "MDAX", "SDAX", "TECDAX"]  # members first, in this order; then all other indices
FAST_REFRESH = timedelta(hours=24)  # index members with a feed or list page: no site is visited more often than before
INDEX_REFRESH = timedelta(hours=24)
OTHER_REFRESH = timedelta(days=7)
FEED_RECHECK_DAYS = 30
EMPTY_RECHECK_DAYS = 7  # an issuer without any channel is looked at again sooner (new channel kinds, site relaunches):
EMPTY_RECHECK_MAX = 28  # after 7 days, then 14, then 28 when it stays empty
VALIDATOR_DAYS = 7  # ETag/Last-Modified are used this long, then the page is read in full again
READ_URLS_KEEP = 300  # release pages remembered per company as read
WORKERS = max(1, min(16, int(os.environ.get("NEWS_WORKERS") or 8)))
MAX_HOPS = 6  # redirects followed per request
MAX_BYTES = 60_000_000  # sitemaps may have 50 MB; everything else is far smaller
READ_SECONDS = 120.0  # a response that takes longer is given up
GDELT_HOST = "api.gdeltproject.org"
MAX_SIBLINGS = 5  # sibling exclusions per GDELT query
GDELT_OR_PHRASES = 3  # name forms OR-ed in one GDELT query
LOCK_KEY = 7_316_001  # pg advisory lock: one news run at a time

client = httpx.Client(headers={"User-Agent": UA}, timeout=30, follow_redirects=True)
ISSUER_TIMEOUT = httpx.Timeout(30, connect=10)  # GDELT keeps 30 s: it is often slow to accept a connection
_last_call: dict[str, float] = {}
_robots: dict[str, str] = {}
_host_delay: dict[str, float] = {}
_guard = threading.Lock()  # protects the dicts below and the creation of the per-host locks
_locks: dict[str, threading.Lock] = {}
_down: dict[str, str] = {}  # host -> why it is not asked (again) in this run
_new_down: dict[str, tuple[str, float | None]] = {}  # found in this run, not stored yet: (why, hours to wait)
_answered: set[str] = set()
_timeouts: Counter = Counter()
_stats: Counter = Counter()
_deadline = float("inf")
_big = threading.Semaphore(2)  # sitemaps in memory at a time


class OutOfTime(Exception):
    """The run's time budget ended while a company was being read: nothing of it is stored, it stays due."""


@dataclass
class Page:
    url: str
    status_code: int
    headers: httpx.Headers
    content: bytes

    @property
    def host(self) -> str:
        return urlparse(self.url).hostname or ""

    @property
    def text(self) -> str:
        m = re.search(r"charset\s*=\s*[\"']?([\w.:-]+)", self.headers.get("content-type", ""), re.I)
        try:
            return self.content.decode(m.group(1) if m else "utf-8", "replace")
        except LookupError:
            return self.content.decode("utf-8", "replace")


@dataclass
class Session:
    """What one company's reading keeps: pages already read, validators, release pages read."""
    http: dict = field(default_factory=dict)      # url -> [etag, last-modified, ISO time] of the last full answer
    read: set = field(default_factory=set)        # release pages read in earlier runs
    pages: dict = field(default_factory=dict)     # url -> Page | None
    sitemaps: dict = field(default_factory=dict)  # site -> release urls
    new_read: list = field(default_factory=list)
    unchanged: int = 0
    refused: list = field(default_factory=list)   # addresses without a usable host
    log: list = field(default_factory=list)


_tls = threading.local()


def session() -> Session:
    if getattr(_tls, "s", None) is None:
        _tls.s = Session()
    return _tls.s


def _lock_for(key: str) -> threading.Lock:
    with _guard:
        return _locks.setdefault(key, threading.Lock())


def _count(key: str, n: float = 1) -> None:
    with _guard:
        _stats[key] += n


def _wait(key: str, delay: float) -> None:
    gap = time.monotonic() - _last_call.get(key, float("-inf"))
    if gap < delay:
        if time.monotonic() + delay - gap > _deadline:
            raise OutOfTime
        time.sleep(delay - gap)
        _count("wait_s", delay - gap)
    _last_call[key] = time.monotonic()


@contextmanager
def _turn(host: str):
    """The only request to this host at this time, HOST_DELAY (or Crawl-delay) after the start of the one before."""
    with _lock_for("host:" + host):
        if time.monotonic() > _deadline:
            raise OutOfTime
        _wait(host, _host_delay.get(host, HOST_DELAY))
        yield


def has_host(url: str) -> bool:
    try:
        p = urlparse(url)
        _ = p.port  # ValueError for "http://x:y/"
        return p.scheme in ("http", "https") and bool(p.hostname)
    except ValueError:
        return False


def base_of(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"


def mark_down(host: str, why: str, hours: float | None = None) -> None:
    with _guard:
        _down[host] = why
        _new_down[host] = (why, hours)


def _read(url: str, headers: dict | None = None) -> Page:
    started, size, parts = time.monotonic(), 0, []
    with client.stream("GET", url, headers=headers, follow_redirects=False, timeout=ISSUER_TIMEOUT) as r:
        for chunk in r.iter_bytes():
            parts.append(chunk)
            size += len(chunk)
            if size > MAX_BYTES:
                break
            if time.monotonic() - started > READ_SECONDS:
                raise httpx.ReadError("slow")
        return Page(str(r.url), r.status_code, r.headers, b"".join(parts))


def _fetch(url: str, headers: dict | None = None, check: bool = True) -> Page | None:
    """One document, redirects followed by hand: every hop waits for its own host's turn and (check) asks its robots.txt.
    None: refused, unreachable, or too many hops."""
    for hop in range(MAX_HOPS):
        if not check and hop and urlparse(url).path == "/robots.txt" and (text := _robots.get(base_of(url))) is not None:
            return Page(url, 200, httpx.Headers(), text.encode())  # read before, e.g. for the host it redirects to
        if not has_host(url):
            session().refused.append(url)
            return None
        if check and not robots_ok(url):
            return None
        host = urlparse(url).netloc
        with _turn(host):
            if host in _down:
                _count("skipped_down")
                return None
            t0 = _last_call[host] = time.monotonic()
            try:
                page = _read(url, headers)
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                mark_down(host, type(e).__name__)
                return None
            except httpx.ReadTimeout as e:
                _timeouts[host] += 1
                if _timeouts[host] >= 2:
                    mark_down(host, type(e).__name__)
                return None
            except (httpx.HTTPError, httpx.InvalidURL, ValueError):  # ValueError: e.g. an empty label in the host name
                return None
            finally:
                _count("requests")
                _count("request_s", time.monotonic() - t0)
            with _guard:
                _answered.add(host)
                _timeouts.pop(host, None)
            if page.status_code == 429 or (page.status_code == 503 and page.headers.get("retry-after")):
                ra = page.headers.get("retry-after", "")
                mark_down(host, f"HTTP {page.status_code}", max(1.0, int(ra) / 3600) if ra.isdigit() else None)
        if page.status_code in (301, 302, 303, 307, 308) and page.headers.get("location"):
            try:
                url = urljoin(page.url, page.headers["location"])
            except ValueError:
                return None
            continue
        return page
    return None


def robots_ok(url: str) -> bool:
    """robots.txt fetched with our own UA, read per RFC 9309 (app/robots.py); its Crawl-delay is followed."""
    if not has_host(url):
        return False  # a relative or broken address has no host to ask
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    with _lock_for("robots:" + base):
        if base not in _robots:
            r = _fetch(base + "/robots.txt", check=False)
            text = robots.text_for_status(r.status_code, r.text[:1_000_000]) if r else robots.text_for_status(None)
            cd = robots.crawl_delay(text, UA)
            _host_delay[p.netloc] = max(HOST_DELAY, _host_delay.get(p.netloc, 0.0), min(cd or 0.0, 60.0))
            _robots[base] = text
            if r and urlparse(r.url).path == "/robots.txt" and base_of(r.url) != base:  # redirected: that host's file too
                _host_delay.setdefault(urlparse(r.url).netloc, _host_delay[p.netloc])
                _robots.setdefault(base_of(r.url), text)
    return robots.can_fetch(_robots[base], UA, url)


def polite_get(url: str, validate: bool = False) -> Page | None:
    """A page (status 200), once per company and run. validate: ask with the stored ETag/Last-Modified; an unchanged
    page (304) is None and counted in session().unchanged."""
    s = session()
    if url in s.pages:
        _count("reused")
        return s.pages[url]
    headers, v = {}, s.http.get(url)
    if validate and v and v[2] > (datetime.now(UTC) - timedelta(days=VALIDATOR_DAYS)).isoformat():
        headers = {k: x for k, x in (("If-None-Match", v[0]), ("If-Modified-Since", v[1])) if x}
    r = _fetch(url, headers)
    if r is not None and r.status_code == 304 and headers:
        s.unchanged += 1
        _count("unchanged")
    r = r if r is not None and r.status_code == 200 else None
    if r is None or len(r.content) < 3_000_000:
        s.pages[url] = r
    return r


def retry_hours(fails: int) -> float:
    """5 h after the first failed run (the next run asks again), 11 h, 23 h, 47 h ... at most 7 days. Pure."""
    return min(6.0 * 2 ** (min(max(fails, 1), 10) - 1) - 1, 168.0)


def load_hosts(conn) -> dict[str, dict]:
    """Hosts with a failure on record; those whose time has not come are not asked in this run."""
    rows = {r["host"]: r for r in conn.execute("select host, fails, why, retry_at from news_hosts").fetchall()}
    now = datetime.now(UTC)
    _down.update({h: r["why"] or "down" for h, r in rows.items() if r["retry_at"] > now})
    return rows


def save_hosts(conn, known: dict[str, dict]) -> None:
    with _guard:
        bad, good = dict(_new_down), (set(known) & _answered) - set(_new_down) - set(_down)
        _new_down.clear()
    for host in good:
        conn.execute("delete from news_hosts where host = %s", (host,))
        known.pop(host, None)
    for host, (why, hours) in bad.items():
        fails = (known.get(host) or {}).get("fails", 0) + 1
        retry = datetime.now(UTC) + timedelta(hours=min(168.0, hours or retry_hours(fails)))
        conn.execute("""insert into news_hosts (host, fails, why, retry_at) values (%s,%s,%s,%s)
                        on conflict (host) do update set fails = excluded.fails, why = excluded.why,
                          retry_at = excluded.retry_at, updated_at = now()""", (host[:255], fails, why, retry))
        known[host] = {"host": host, "fails": fails, "why": why, "retry_at": retry}


def norm_title(t: str) -> str:
    return re.sub(r"[^\w]+", " ", t.lower()).strip()


def clean(text: str | None, limit: int = DESC_MAX) -> str | None:
    if not text:
        return None
    t = re.sub(r"<[^>]+>", " ", unescape(text))
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return None
    return t if len(t) <= limit else t[: limit - 1].rsplit(" ", 1)[0] + "…"


# ---------------------------------------------------------------- names from the database

# legal forms at the end of a name, longest first: (pattern, short form). "& Co" stays part of the name.
LEGAL_FORMS = [
    (r"SE\s*&\s*Co\.?\s*KGaA", "SE & Co. KGaA"),
    (r"AG\s*&\s*Co\.?\s*KGaA", "AG & Co. KGaA"),
    (r"Kommanditgesellschaft auf Aktien", "KGaA"),
    (r"KGaA", "KGaA"),
    (r"Aktiengesellschaft", "AG"),
    (r"Societas Europaea", "SE"),
    (r"Societ[àa] per Azioni", "SpA"),
    (r"S\.p\.A\.?|SpA", "SpA"),
    (r"Sociedad An[óo]nima|Soci[ée]t[ée] Anonyme", "SA"),
    (r"S\.A\.?|SA", "SA"),
    (r"N\.V\.?|NV", "NV"),
    (r"B\.V\.?|BV", "BV"),
    (r"AG|SE|ASA|A/S|Oyj|Abp|GmbH|plc|PLC|AB\s*\(publ\)|AB", None),
    (r"Inc\.?|Incorporated", "Inc."),
    (r"Corp\.?|Corporation", "Corp."),
    (r"Ltd\.?|Limited", "Ltd"),
    (r"Co\.?|Company", "Co."),  # not after "&": "Merck & Co." keeps it
]
_FORM_RE = [(re.compile(rf"(?:^|[\s,\-–]+)(?:{p})$", re.I), s) for p, s in LEGAL_FORMS]
_SEAT = re.compile(r"\b(Aktiengesellschaft|AG|SE)\s+in\s+\S+$", re.I)  # "... Aktiengesellschaft in München"


def _tidy(name: str) -> str:
    n = re.sub(r"\s+", " ", unescape(name or "")).strip(" ,-–")
    # all-caps words of 5+ letters as in registers ("COMMERZBANK") -> "Commerzbank"; short ones stay (BASF, ENEL)
    # (then 4-letter all-caps words of the same name too: "DEUTSCHE BANK" -> "Deutsche Bank")
    words = n.split(" ")
    shout = any(len(w) >= 5 and w.isupper() and w.isalpha() for w in words)
    return " ".join(w.capitalize() if shout and len(w) >= 4 and w.isupper() and w.isalpha() else w for w in words)


def split_legal_form(name: str) -> tuple[str, str | None]:
    """("Bayerische Motoren Werke Aktiengesellschaft") -> ("Bayerische Motoren Werke", "AG").
    Strips every trailing legal form ("Fresenius SE & Co. KGaA" -> "Fresenius"); the short form returned is the
    one closest to the name. Returns the name unchanged when nothing would be left."""
    n = _SEAT.sub(r"\1", _tidy(name))
    form = None
    while True:
        for rx, short in _FORM_RE:
            m = rx.search(n)
            if m and m.start() > 0 and not (short == "Co." and n[: m.start()].rstrip().endswith("&")):
                form = short or m.group(0).strip(" ,-–")
                n = n[: m.start()].strip(" ,-–")
                break
        else:
            return n, form


def short_name(name: str) -> str:
    return split_legal_form(name)[0]


def _key(s: str) -> str:
    return re.sub(r"[^\w&]+", " ", s.lower()).strip()


def build_name_index(rows: list[dict]) -> dict[str, list[tuple[str, str, str | None]]]:
    """short name (lowercase) -> [(company id, full name key, lei)] over all companies."""
    idx: dict[str, list[tuple[str, str, str | None]]] = {}
    for r in rows:
        for n in {r["name"], r.get("legal_name") or r["name"]}:
            full = _key(" ".join(filter(None, split_legal_form(n))))  # long legal forms abbreviated
            idx.setdefault(_key(short_name(n)), []).append((r["id"], full, (r.get("lei") or "").strip() or None))
    return idx


def _same(a: tuple[str, str, str | None], b: tuple[str, str, str | None]) -> bool:
    """Same company: same row, same full name (duplicate rows) or same LEI."""
    return a[0] == b[0] or a[1] == b[1] or bool(a[2] and a[2] == b[2])


def is_ambiguous(alias: str, me: dict, idx: dict) -> bool:
    """Another company in the database shortens to the same name."""
    mine = [e for e in idx.get(_key(alias), []) if e[0] == me["id"]] or [(me["id"], _key(me["name"]), me.get("lei"))]
    return any(not any(_same(e, m) for m in mine) for e in idx.get(_key(alias), []))


def siblings_of(alias: str, idx: dict) -> list[str]:
    """Other companies' short names that start with the alias plus more words ("siemens energy" for "siemens")."""
    k = _key(alias)
    return sorted(n for n in idx if n.startswith(k + " "))


def _gdelt_phrase(s: str) -> str:
    """Words only: GDELT reads a stand-alone '-' as an operator ("ENEL - SPA" -> "ENEL SPA")."""
    return " ".join(w for w in re.findall(r"[\w&.'’-]+", s) if re.search(r"\w", w)).strip(".")


def derive_config(company: dict, idx: dict, override: dict | None = None) -> dict:
    """Search config for one company from database fields (name, legal_name, index name, tickers, homepage).

    company: id, slug, name, legal_name, lei, listed_name (index_members.name_as_listed), tickers, homepage_url."""
    # the index list's name is taken as written ("Porsche SE" must not become "Porsche"); register names are
    # stripped of their legal form
    short = [_tidy(company["listed_name"])] if company.get("listed_name") else []
    long_ = []
    for n in filter(None, [company["name"], company.get("legal_name")]):
        s, form = split_legal_form(n)
        short.append(_tidy(s))
        if form:
            long_.append(f"{_tidy(s)} {form}")
    tickers = sorted({t.strip() for t in company.get("tickers") or [] if t and len(t.strip()) >= 3
                      and re.fullmatch(r"[A-Z0-9.]+", t.strip())})
    words = short_name(company["name"]).split()
    initials = "".join(w[0] for w in words if w[0].isalpha()).upper() if len(words) >= 3 else ""
    acronyms = [t for t in tickers if t == initials]  # "BMW" for Bayerische Motoren Werke
    form = split_legal_form(company["name"])[1]
    acronym_forms = [f"{a} {form}" for a in acronyms if form]  # "BMW AG": GDELT rejects a 3-letter phrase
    seen: set[str] = set()
    aliases: list[str] = []
    for a in short + acronyms + acronym_forms + long_:
        if _key(a) and _key(a) not in seen:
            seen.add(_key(a))
            aliases.append(a)
    ambiguous = [a for a in aliases if a not in long_ + acronym_forms and is_ambiguous(a, company, idx)]
    aliases = [a for a in aliases if a not in ambiguous]
    sibs = sorted({s for a in aliases for s in siblings_of(a, idx)} - {_key(a) for a in aliases})
    phrases = []
    for a in aliases:
        p = _gdelt_phrase(a)
        if len(p) >= GDELT_MIN_PHRASE and p not in phrases:
            phrases.append(p)
    cfg = {"query_name": phrases[0] if phrases else None, "phrases": phrases, "aliases": aliases,
           "tickers": tickers, "siblings": sibs, "ambiguous": ambiguous, "exclude": [],
           "site": company.get("homepage_url") or company.get("ir_url"), "press_pages": [], "feeds": []}
    if override:
        for k in ("query_name", "site"):
            if override.get(k):
                cfg[k] = override[k]
        if override.get("query_name"):
            cfg["phrases"] = [override["query_name"]] + [p for p in phrases if p != override["query_name"]]
        for k in ("aliases", "tickers", "press_pages", "feeds", "exclude"):
            cfg[k] = list(dict.fromkeys(cfg[k] + list(override.get(k, []))))
    return cfg


def match_confidence(slug: str, title: str, cfg: dict) -> float:
    """Exact name/alias/ticker match in the headline. GDELT already matched the full text,
    so a headline hit is strong evidence; no headline hit means the article may only mention it.
    Sibling companies ("Siemens Energy") and override exclusions ("Bayer Leverkusen") are cut out first,
    so "Siemens Energy wins order" is not a Siemens headline but "Siemens and Siemens Energy ..." is."""
    t = title.lower()
    for sib in cfg.get("siblings", []):
        t = re.sub(rf"(?<![\w-]){re.escape(sib.lower())}(?![\w-])", " ", t)
    for word in cfg.get("exclude", []):
        for alias in cfg.get("aliases", []):
            t = re.sub(rf"(?<![\w-]){re.escape(alias.lower())}\s+{re.escape(word.lower())}(?![\w-])", " ", t)
    best = 0.0
    for alias in cfg.get("aliases", []):
        a = alias.lower()
        if re.search(rf"(?<![\w-]){re.escape(a)}(?![\w-])", t):
            score = 0.95 if " " in a or len(a) >= 8 else 0.8
            best = max(best, score)
    letters = [c for c in title if c.isalpha()]
    shouting = letters and sum(c.isupper() for c in letters) / len(letters) > 0.6  # all-caps headline: no tickers
    if not shouting:
        for tk in cfg.get("tickers", []):
            if len(tk) >= 3 and re.search(rf"\b{re.escape(tk)}\b", title):  # tickers are case-sensitive
                best = max(best, 0.7)
    return best if best else 0.4


# ---------------------------------------------------------------- GDELT


def gdelt_budget(minutes: float) -> int:
    """GDELT requests that fit in a run of `minutes` at one request per GDELT_DELAY seconds (at least GDELT_BUDGET)."""
    return max(GDELT_BUDGET, int(minutes * 60 / GDELT_DELAY))


class GdeltState:
    def __init__(self, budget: int = GDELT_BUDGET) -> None:
        self.budget = budget
        self.throttled_in_row = 0
        self.errors_in_row = 0
        self.off = False
        self.probe = False  # a throttle of an earlier run is remembered: the first answer decides, no retry

    def result(self, status: str) -> None:
        """Counts the outcome of one company; switches GDELT off for this run when it keeps refusing."""
        self.throttled_in_row = self.throttled_in_row + 1 if status == "throttled" else 0
        self.errors_in_row = self.errors_in_row + 1 if status == "error" else 0
        if status in ("ok", "short"):
            self.probe = False
        if self.throttled_in_row >= GDELT_STOP_AFTER or self.errors_in_row >= GDELT_ERRORS_STOP or status == "budget":
            self.off = True


def gdelt_get(state: GdeltState, query: str, days: int, maxrecords: int = 75) -> tuple[str, list]:
    """('ok', articles) | ('short', []) | ('throttled', []) | ('budget', []) | ('error', [])."""
    for attempt in range(GDELT_RETRIES + 1):
        if state.budget <= 0:
            return "budget", []
        state.budget -= 1
        _wait("gdelt", GDELT_DELAY)
        try:
            r = client.get(GDELT, params={"query": query, "mode": "ArtList", "format": "json",
                                          "maxrecords": maxrecords, "timespan": f"{days}d", "sort": "DateDesc"})
        except httpx.HTTPError as e:
            print(f"    gdelt error {e.__class__.__name__}")
            return "error", []
        text = r.text
        if "limit requests" in text:
            if state.probe or attempt == GDELT_RETRIES or time.monotonic() + GDELT_BACKOFF > _deadline:
                return "throttled", []
            print(f"    gdelt throttled, waiting {GDELT_BACKOFF:.0f} s")
            time.sleep(GDELT_BACKOFF)
            continue
        if "too short" in text.lower():
            return "short", []
        if r.status_code != 200 or not text.lstrip().startswith("{"):
            print(f"    gdelt said: {text[:120]!r}")
            return "error", []
        try:
            return "ok", json.loads(text, strict=False).get("articles", [])
        except json.JSONDecodeError:
            # GDELT occasionally returns titles with invalid escapes; drop backslashes and try once more
            try:
                return "ok", json.loads(text.replace("\\", ""), strict=False).get("articles", [])
            except json.JSONDecodeError:
                print("    gdelt returned invalid JSON, skipped")
                return "error", []
    return "throttled", []


def gdelt_query(phrases: str | list[str], siblings: list[str], themed: bool) -> str:
    """'"Siemens" -"siemens energy"', or '("BMW AG" OR "Bayerische Motoren Werke")' for several phrases."""
    phrases = [phrases] if isinstance(phrases, str) else phrases
    # only plain-word siblings: GDELT phrases cannot carry "&" and the like (those are still cut from headlines)
    excl = [s for s in siblings if any(s.startswith(_key(p) + " ") for p in phrases)
            and re.fullmatch(r"[\w ]+", s)][:MAX_SIBLINGS]
    q = " OR ".join(f'"{p}"' for p in phrases)
    q = f"({q})" if len(phrases) > 1 else q
    q += "".join(f' -"{s}"' for s in excl)
    return f"{q} {THEMES}" if themed else q


def gdelt_items(state: GdeltState, cfg: dict, days: int = 30) -> tuple[str, str | None, list[dict]]:
    """(status, phrases used, items). The first GDELT_OR_PHRASES phrases OR-ed in one query; if GDELT rejects
    that ("phrase too short"), each phrase on its own until one is accepted. The finance-themed query first,
    the plain one when that is empty."""
    phrases = cfg.get("phrases") or []
    groups = ([phrases[:GDELT_OR_PHRASES]] if len(phrases) > 1 else []) + [[p] for p in phrases]
    for group in groups:
        status, arts = "ok", []
        for themed in (True, False):
            status, arts = gdelt_get(state, gdelt_query(group, cfg.get("siblings", []), themed), days)
            if status != "ok" or arts:
                break
        phrase = " OR ".join(group)
        if status == "short":
            print(f"    gdelt: {phrase!r} too short")
            continue
        items = [{
            "source_key": "gdelt",
            "source_name": a.get("domain") or "unknown",
            "title": clean(a.get("title"), 500) or "",
            "url": a["url"],
            "published_at": datetime.strptime(a["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC),
            "language": (a.get("language") or "")[:16] or None,
            "description": None,  # GDELT ArtList has no description; we never fetch article bodies
        } for a in arts if a.get("url") and a.get("title") and a.get("seendate")]
        return status, phrase, items
    return "short", None, []


# ---------------------------------------------------------------- issuer feeds

# whole words only: "impressum" and "pressure sensors" are not press pages
PRESS_WORDS = re.compile(r"(?<![a-z])(press|presse|newsroom|news|media|medien|nachrichten|pressemitteilungen|"
                         r"medieninformationen|mitteilungen|actualites|actualités|notizie|noticias)(?![a-z])", re.I)


class _FeedLinks(HTMLParser):
    """<link rel=alternate type=rss/atom> and <a> elements that point at a feed, plus links that look like a
    press/news page (linear time, no regex backtracking)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []
        self.press: list[str] = []
        self._a_href: str | None = None
        self._a_text: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "link" and "alternate" in a.get("rel", "").lower() and re.search(r"application/(rss|atom)\+xml", a.get("type", ""), re.I):
            if a.get("href"):
                self.hrefs.append(a["href"])
        elif tag == "a" and a.get("href"):
            href = a["href"]
            if re.search(r"(\.rss|/rss|rss\.xml|/feed|atom\.xml)(\?|$|/)", href, re.I):
                self.hrefs.append(href)
            self._a_href, self._a_text = href, []

    def handle_data(self, data):
        if self._a_href is not None:
            self._a_text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._a_href is not None:
            text = " ".join("".join(self._a_text).split()).lower()
            if text in ("rss", "rss feed", "rss-feed", "rss feeds"):
                self.hrefs.append(self._a_href)
            elif len(text) <= 40 and (PRESS_WORDS.search(text) or PRESS_WORDS.search(urlparse(self._a_href).path)):
                self.press.append(self._a_href)
            self._a_href = None


def reg_domain(host: str) -> str:
    """Registrable domain, enough for issuer sites: "www.siemens.com.mx" -> "siemens.com.mx",
    "group.mercedes-benz.com" -> "mercedes-benz.com"."""
    labels = host.lower().split(":")[0].removeprefix("www.").split(".")
    if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in ("co", "com", "org", "net", "gov", "ac", "or", "ne"):
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def parse_links(html: str, base: str) -> tuple[list[str], list[str]]:
    """(feed links, press/news page links) on one page, absolute; press pages only on the same site."""
    collector = _FeedLinks()
    try:
        collector.feed(html[:2_000_000])  # cap: some pages are huge
    except Exception:  # noqa: BLE001 - malformed HTML must not stop the run
        pass
    feeds = [urljoin(base, unescape(h)) for h in collector.hrefs]
    root = reg_domain(urlparse(base).netloc)
    press = []
    for h in collector.press:
        u = urljoin(base, unescape(h)).split("#")[0]
        if u.startswith("http") and reg_domain(urlparse(u).netloc) == root and u.rstrip("/") != base.rstrip("/"):
            press.append(u)
    # "press" before "news"/"media": press releases are what an issuer feed carries
    press.sort(key=lambda u: 0 if re.search(r"(?<![a-z])(press|presse|newsroom)(?![a-z])", u, re.I) else 1)
    return list(dict.fromkeys(feeds)), list(dict.fromkeys(press))


def own_feeds(feeds: list[str], site_hosts: set[str]) -> list[str]:
    """Only feeds on the issuer's own domain(s), and no comment feeds (is_comment_feed)."""
    roots = {reg_domain(h) for h in site_hosts if h}
    return [f for f in dict.fromkeys(feeds) if reg_domain(urlparse(f).netloc) in roots and not is_comment_feed(f)]


# Blog comment feeds (WordPress and alike) that issuer sites link next to their news feed: their entries are readers'
# comments, mostly spam ("Comment on <release title> by <name>", the link with #comment-<n>), never a release.
COMMENT_FEED_RX = re.compile(r"/comments?/(?:feed|rss2?|atom)/?$|[?&]feed=comments-|/comments/?$", re.I)
COMMENT_URL_RX = re.compile(r"#comments?-\d+$|[?&]replytocom=\d+", re.I)
COMMENT_TITLE_RX = re.compile(r"^\s*(?:comments? on|kommentare? (?:zu|auf)|commentaires? sur)\s.+\s(?:by|von|par)\s+\S", re.I)
ISSUER_SOURCES = ("issuer_rss", "issuer_press")


def is_comment_feed(url: str) -> bool:
    """A feed of readers' comments, not of releases. Pure."""
    return bool(COMMENT_FEED_RX.search(url or ""))


def is_comment(title: str | None, url: str | None, source_key: str | None = "issuer_rss") -> bool:
    """A reader's comment instead of a release: the link points to a comment (#comment-123, ?replytocom=), or, on an
    issuer channel, the title has the comment-feed form "Comment on <title> by <name>" (a news outlet may well write
    "Comments on ... by ..."). Pure."""
    if COMMENT_URL_RX.search(url or ""):
        return True
    return (source_key or "") in ISSUER_SOURCES and bool(COMMENT_TITLE_RX.match(title or ""))


def drop_comment_items(conn) -> int:
    """Job rule: issuer items stored before the comment filter (or slipping past it) are deleted at the start of every
    run with the same rules as is_comment (SQL form), so a fixed rule cleans the existing rows too."""
    return conn.execute(
        r"""delete from news_items where url ~* '#comments?-[0-9]+$' or url ~* '[?&]replytocom=[0-9]+'
              or (source_key = any(%s) and title ~* '^\s*(comments? on|kommentare? (zu|auf)|commentaires? sur)\s.+\s(by|von|par)\s+\S')""",
        (list(ISSUER_SOURCES),)).rowcount or 0


MONTHS = {m: i for i, names in enumerate((
    ("january", "januar", "jan", "jän"), ("february", "februar", "feb"), ("march", "märz", "maerz", "mar", "mär"),
    ("april", "apr"), ("may", "mai"), ("june", "juni", "jun"), ("july", "juli", "jul"), ("august", "aug"),
    ("september", "sept", "sep"), ("october", "oktober", "oct", "okt"), ("november", "nov"),
    ("december", "dezember", "dec", "dez")), 1) for m in names}
_MON = "|".join(sorted(MONTHS, key=len, reverse=True))
DATE_PATTERNS = [
    (re.compile(r"(?<!\d)(\d{1,2})\.(\d{1,2})\.(20\d\d)(?!\d)"), "dmy"),
    (re.compile(r"(?<!\d)(20\d\d)-(\d{2})-(\d{2})(?!\d)"), "ymd"),
    (re.compile(r"(?<!\d)(\d{1,2})\.?\s+(" + _MON + r")\.?\s+(20\d\d)(?!\d)", re.I), "dMy"),
    (re.compile(r"(?<![a-z])(" + _MON + r")\.?\s+(\d{1,2}),?\s+(20\d\d)(?!\d)", re.I), "Mdy"),
]
PRESS_LIST_MIN = 3        # dated release links a page needs to count as a press-release list
PRESS_LIST_MAX_AGE = 730  # days


def find_dates(text: str) -> list[datetime]:
    """Dates written in a teaser ("12.11.2026", "2026-11-12", "12 November 2026", "Nov 12, 2026"). Pure."""
    out = []
    for rx, kind in DATE_PATTERNS:
        for m in rx.finditer(text):
            a, b, c = m.groups()
            try:
                if kind == "dmy":
                    d = datetime(int(c), int(b), int(a), tzinfo=UTC)
                elif kind == "ymd":
                    d = datetime(int(a), int(b), int(c), tzinfo=UTC)
                elif kind == "dMy":
                    d = datetime(int(c), MONTHS[b.lower()], int(a), tzinfo=UTC)
                else:
                    d = datetime(int(c), MONTHS[a.lower()], int(b), tzinfo=UTC)
            except (ValueError, KeyError):
                continue
            out.append((m.start(), d))
    return [d for _, d in sorted(out)]


GENERIC_LINK = re.compile(r"read more|more|mehr|weiterlesen|weiter|mehr erfahren|learn more|details|zur meldung|zum artikel|"
                          r"continue reading|view|ansehen|lesen|read|", re.I)


HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")


def entry_heading(a) -> tuple[str | None, str]:
    """(headline, text) of the list entry a generic link ("read more") belongs to: the nearest enclosing element of at
    most one entry's size (700 characters) that has a heading; in a flat list (entries are siblings, no wrapper) the
    elements between the previous link and this one."""
    box = a.parent
    for _ in range(4):
        if box is None:
            break
        text = " ".join(box.get_text(" ").split())
        if len(text) > 700 or len({x.get("href") for x in box.find_all("a", href=True)}) > 1:
            break  # bigger than one entry
        h = box.find(HEADINGS)
        if h is not None:
            return " ".join(h.get_text(" ").split()) or None, text
        box = box.parent
    href, heading, parts = a.get("href"), None, []
    for el in a.previous_elements:
        name = getattr(el, "name", None)
        if name == "a" and el.get("href") and el.get("href") != href:
            break
        if name in HEADINGS and heading is None:
            heading = " ".join(el.get_text(" ").split()) or None
        elif name is None:
            parts.append(str(el))
        if sum(len(p) for p in parts) > 1500:
            break
    return heading, " ".join(" ".join(reversed(parts)).split())


def press_list_items(html: str, base: str, company_name: str = "", now: datetime | None = None) -> list[dict]:
    """Press releases listed on an issuer's press/news page: links to the issuer's own release pages, each with a date
    in its teaser (the link, or the list entry around it). A page counts as a list only with PRESS_LIST_MIN such
    entries; navigation, header and footer links never count. Metadata only: title, date, link. Pure."""
    from bs4 import BeautifulSoup

    now = now or datetime.now(UTC)
    try:
        soup = BeautifulSoup(html[:3_000_000], "lxml")
    except Exception:  # noqa: BLE001 - malformed HTML is no list
        return []
    for t in soup(["script", "style", "noscript", "nav", "header", "footer"]):
        t.decompose()
    root = reg_domain(urlparse(base).netloc)
    page = base.split("#")[0].rstrip("/")
    items: dict[str, dict] = {}
    for a in soup.find_all("a", href=True):
        url = urljoin(base, a["href"]).split("#")[0]
        if not url.startswith("http") or reg_domain(urlparse(url).netloc) != root or url.rstrip("/") == page:
            continue
        path = urlparse(url).path
        if path.count("/") < 2 or re.search(r"\.(jpe?g|png|gif|svg|mp4|zip|ics|vcf)$", path, re.I):
            continue
        text = " ".join(a.get_text(" ").split())
        if GENERIC_LINK.fullmatch(text.strip(" .:»›>→…")):
            # "read more": the headline is the entry's heading, the date the one date in the entry
            title, seg = entry_heading(a)
            ds = sorted({d.date() for d in find_dates(seg)})
            text = f"{title} {ds[0].isoformat()}" if title and len(ds) == 1 and not find_dates(title) else (title or "")
        dates = find_dates(text)
        title = text
        for rx, _ in DATE_PATTERNS:
            title = rx.sub(" ", title)
        title = " ".join(re.sub(r"^(?:press release|pressemitteilung|news|ad[- ]hoc|corporate news)\s*[|:–-]\s*", "",
                                title.strip(" |–-:"), flags=re.I).split()).strip(" ,;|–-:")
        if not dates:
            box = a.parent
            for _ in range(3):  # the list entry around the link: its date, if exactly one
                if box is None:
                    break
                bt = " ".join(box.get_text(" ").split())
                if len(bt) > 700:
                    break
                ds = {d.date() for d in find_dates(bt)}
                if len(ds) == 1:
                    dates = find_dates(bt)
                    break
                if ds:
                    break
                box = box.parent
        if not dates or len(title) < 20 or len(title) > 250 or len(title.split()) < 4:
            continue
        d = dates[0]
        if d > now + timedelta(days=1) or (now - d).days > PRESS_LIST_MAX_AGE:
            continue
        items.setdefault(url, {"source_key": "issuer_press", "source_name": company_name, "title": clean(title, 500) or "",
                               "url": url, "published_at": d, "language": None, "description": None, "confidence": 1.0})
    out = list(items.values())
    return out if len({it["title"] for it in out}) >= PRESS_LIST_MIN else []


RELEASE_PATH = re.compile(r"/(?:press|presse|pressemitteilungen?|press-?releases?|news-?releases?|newsroom|news|"
                          r"medien|media/news|media/press|mitteilungen|corporate-news|pressreleases?)/", re.I)
RENDERED_CHANNEL = "rendered:"  # a channel in news_targets.feeds: a press-list page read from its rendered DOM (app.jsrender)
SITEMAP_CHANNEL = "sitemap:"   # a channel stored in news_targets.feeds: the issuer's sitemaps, read for release pages
SITEMAP_MAX_FILES = 6
SITEMAP_NEW_PAGES = 8          # release pages read per company and run (each one request, host delay between)
SITEMAP_MAX_AGE = 120          # days: older sitemap entries are not read
LOC_RX = re.compile(r"<url>\s*(.*?)</url>", re.S | re.I)


def sitemap_entries(xml: str) -> tuple[list[tuple[str, str | None]], list[str]]:
    """(page entries (loc, lastmod), child sitemaps) of one sitemap file. Pure."""
    if re.search(r"<sitemapindex\b", xml[:5000], re.I):
        return [], [unescape(u) for u in re.findall(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]\s]+)", xml, re.I)]
    out = []
    for block in LOC_RX.findall(xml):
        loc = re.search(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]\s]+)", block, re.I)
        if loc:
            mod = re.search(r"<lastmod>\s*([^<\s]+)", block, re.I)
            out.append((unescape(loc.group(1)), mod.group(1) if mod else None))
    return out, []


def release_candidates(entries: list[tuple[str, str | None]], now: datetime | None = None) -> list[str]:
    """Sitemap entries that are single press releases (a release path one level or more below the list page), newest
    first by lastmod or the year in the address; entries older than SITEMAP_MAX_AGE days are left out. Pure."""
    now = now or datetime.now(UTC)
    out = []
    for url, mod in entries:
        path = urlparse(url).path
        m = RELEASE_PATH.search(path)
        if not m or len(path[m.end():].strip("/")) < 8 or re.search(r"\.(pdf|jpe?g|png|zip)$", path, re.I):
            continue
        when = None
        if mod:
            try:
                when = datetime.fromisoformat(mod.replace("Z", "+00:00")[:25])
                when = when if when.tzinfo else when.replace(tzinfo=UTC)
            except ValueError:
                when = None
        if when and (now - when).days > SITEMAP_MAX_AGE:
            continue
        years = [int(y) for y in re.findall(r"(?<!\d)(20\d\d)(?!\d)", path)]
        if not when and years and max(years) < now.year - 1:
            continue
        out.append((when or datetime(max(years), 1, 1, tzinfo=UTC) if (when or years) else datetime(1970, 1, 1, tzinfo=UTC), url))
    return [u for _, u in sorted(out, key=lambda x: x[0], reverse=True)]


def release_meta(html: str) -> tuple[str, datetime] | None:
    """(title, publication time) of a release page from its own metadata: og:title or <title>, and
    article:published_time, a date meta tag, JSON-LD datePublished or a <time datetime>. None without a date. Pure."""
    def meta(*names):
        for n in names:
            m = re.search(r"<meta[^>]+(?:property|name|itemprop)\s*=\s*[\"']" + re.escape(n) + r"[\"'][^>]*>", html, re.I)
            if m:
                c = re.search(r"content\s*=\s*[\"']([^\"']+)", m.group(0), re.I)
                if c:
                    return unescape(c.group(1)).strip()
        return None

    title = meta("og:title", "twitter:title")
    if not title:
        t = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        title = re.split(r"\s+[|–-]\s+", unescape(" ".join(t.group(1).split())))[0] if t else None
    raw = (meta("article:published_time", "datePublished", "date", "dc.date", "DC.date.issued", "pubdate", "publish-date")
           or (m.group(1) if (m := re.search(r'"datePublished"\s*:\s*"([^"]+)"', html)) else None)
           or (m.group(1) if (m := re.search(r"<time[^>]+datetime\s*=\s*[\"']([^\"']+)", html, re.I)) else None))
    if not title or not raw:
        return None
    when = None
    try:
        when = datetime.fromisoformat(raw.replace("Z", "+00:00")[:25])
    except ValueError:
        ds = find_dates(raw)
        when = ds[0] if ds else None
    if when is None:
        return None
    return clean(title, 500) or "", when if when.tzinfo else when.replace(tzinfo=UTC)


def site_sitemaps(site: str) -> list[str]:
    p = urlparse(site)
    base = f"{p.scheme}://{p.netloc}"
    robots_ok(base + "/")
    maps = [urljoin(base + "/", m) for m in re.findall(r"(?im)^\s*sitemap\s*:\s*(\S+)", _robots.get(base, ""))]
    return maps or [base + "/sitemap.xml"]


def absolute(base: str, url: str) -> str:
    """"/news.xml" belongs to the host of base. Anything else without a host is a mistake of the site
    ("undefined/post/sitemap.xml") and stays as it is: has_host refuses it. Pure."""
    try:
        return urljoin(base, url) if url.startswith("/") else url
    except ValueError:
        return url


def sitemap_release_urls(site: str) -> list[str]:
    """Release pages in the sitemaps of the issuer's site (robots.txt Sitemap lines, else /sitemap.xml)."""
    import gzip

    s = session()
    if site in s.sitemaps:
        return s.sitemaps[site]
    todo, seen, entries = site_sitemaps(site), set(), []
    root = reg_domain(urlparse(site).netloc)
    while todo and len(seen) < SITEMAP_MAX_FILES:
        sm = todo.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        r = polite_get(sm)
        if r is None:
            continue
        with _big:
            body = r.content
            if body[:2] == b"\x1f\x8b":
                try:
                    body = gzip.decompress(body)[:60_000_000]
                except (OSError, EOFError):
                    continue
            found, children = sitemap_entries(body.decode("utf-8", "replace"))
            del body
            s.pages.pop(sm, None)  # only its links are needed again (s.sitemaps)
        # some sitemaps give addresses without a host ("/sitemap-news.xml"): relative to the sitemap
        entries += [(u, m) for u, m in ((absolute(sm, u), m) for u, m in found)
                    if has_host(u) and reg_domain(urlparse(u).netloc) == root]
        children = [absolute(sm, u) for u in children]
        # child sitemaps that name press or news first
        children.sort(key=lambda u: (not re.search(r"press|news|presse|media|medien", u, re.I), len(u)))
        todo = children[:SITEMAP_MAX_FILES] + todo
    s.sitemaps[site] = release_candidates(entries)
    return s.sitemaps[site]


def date_agrees_with_url(url: str, when: datetime) -> bool:
    """False when the release address carries a date (2021-05-28, 20261027, /2026/05/) that the page's publication
    date contradicts: many sites stamp the last modification as published_time. Pure."""
    path = urlparse(url).path
    m = re.search(r"(?<!\d)(20\d\d)[-_/]?(0[1-9]|1[0-2])[-_/]?(0[1-9]|[12]\d|3[01])(?!\d)", path)
    if m:
        try:
            return abs((when.date() - datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date()).days) <= 3
        except ValueError:
            return True
    m = re.search(r"/(20\d\d)/(0?[1-9]|1[0-2])/", path)
    if m:
        return (when.year, when.month) == (int(m.group(1)), int(m.group(2)))
    return True


def plausible_title(title: str) -> bool:
    """A release headline, not a list page's title ("1 December 2026 News Investor Relations"). Pure."""
    rest = title
    for rx, _ in DATE_PATTERNS:
        rest = rx.sub(" ", rest)
    return len(rest.split()) >= 4 and not re.match(r"\s*(\d|(?:" + _MON + r")\b)", title, re.I)


def sitemap_items(company_name: str, site: str, known: set[str]) -> list[dict]:
    """Newest release pages of the issuer's sitemaps not stored yet, read for their own title and date."""
    items, s = [], session()
    for u in [u for u in sitemap_release_urls(site) if u not in known and u not in s.read][:SITEMAP_NEW_PAGES]:
        r = polite_get(u)
        if r is None:
            continue
        s.new_read.append(u)  # with or without a usable headline: not read again
        if "html" not in r.headers.get("content-type", ""):
            continue
        got = release_meta(r.text[:400_000])
        if got and len(got[0]) >= 15 and plausible_title(got[0]) and date_agrees_with_url(str(r.url), got[1]):
            items.append({"source_key": "issuer_press", "source_name": company_name, "title": got[0], "url": str(r.url),
                          "published_at": got[1], "language": None, "description": None, "confidence": 1.0})
    return items


def feeds_due(feeds: list[str], checked: datetime | None, now: datetime | None = None, empty: int = 0) -> bool:
    """Whether the issuer's channels are looked for again: never checked, or FEED_RECHECK_DAYS after a find,
    EMPTY_RECHECK_DAYS after none was found (longer, up to EMPTY_RECHECK_MAX, each time it stays so). Pure."""
    if checked is None:
        return True
    days = FEED_RECHECK_DAYS if feeds else min(EMPTY_RECHECK_MAX, EMPTY_RECHECK_DAYS * 2 ** min(max(empty - 1, 0), 5))
    return checked < (now or datetime.now(UTC)) - timedelta(days=days)


def discover_feeds(cfg: dict) -> list[str]:
    """Feeds linked from the homepage, else from up to two press/news pages linked there (or given as override)."""
    site = cfg.get("site")
    if not site:
        return []
    hosts = {urlparse(site).netloc}
    found: list[str] = []
    pages = list(cfg.get("press_pages", []))
    r = polite_get(site)
    if r is not None and "html" in r.headers.get("content-type", ""):
        hosts.add(r.host)
        feeds, press = parse_links(r.text, str(r.url))
        found += feeds
        pages += press[:3]
    for page in pages[:3]:
        if own_feeds(found, hosts):
            break
        r = polite_get(page)
        if r is not None and "html" in r.headers.get("content-type", ""):
            hosts.add(r.host)
            found += parse_links(r.text, str(r.url))[0]
    out = []
    for f in own_feeds(found, hosts)[:3]:
        if feed_items("", f):  # keep only feeds that parse and have dated entries
            out.append(f)
    if out:
        return out
    # no RSS/Atom feed (most German issuers): the issuer's own press-release list page, when it lists dated releases
    # in its static HTML, is read the same way (metadata only, robots.txt and the host delay as for feeds)
    for page in list(dict.fromkeys(pages))[:4]:
        if feed_items("", page):
            out.append(page)
            break
        r = polite_get(page)
        if r is None or "html" not in r.headers.get("content-type", ""):
            continue
        sub = [u for u in parse_links(r.text, str(r.url))[1]
               if re.search(r"release|mitteilung|meldung|press|news", u, re.I) and u not in pages][:2]
        for u in sub:
            if feed_items("", u):
                out.append(u)
                break
        if out:
            break
    if not out:
        ch = rendered_press(cfg, list(dict.fromkeys(pages)))
        if ch:
            out.append(ch)
    if not out and len(sitemap_release_urls(site)) >= PRESS_LIST_MIN:
        out.append(SITEMAP_CHANNEL + site)  # release pages listed in the issuer's sitemaps
    return out


def rendered_press(cfg: dict, pages: list[str]) -> str | None:
    """(JSRENDER=1) The channel of a press-release list that scripts fill: the first of up to two press pages whose
    rendered DOM lists dated releases. When the homepage links no press page in its static HTML, its rendered DOM
    names them (a page found that way that lists releases statically is returned as an ordinary channel). Renderings
    not there yet are asked for (app.jsrender.request) and picked up by a later run."""
    if not jsrender.enabled():
        return None
    cid = cfg.get("company_id")
    cands, static_too = pages[:2], False
    site = cfg.get("site")
    if not cands and site:
        home = jsrender.cached(site)
        jsrender.request(site, "nav", cid)
        if home:
            cands, static_too = parse_links(home, site)[1][:2], True
    for page in cands:
        if static_too and feed_items("", page):
            return page
        html = jsrender.cached(page)
        jsrender.request(page, "press", cid)
        if html and press_list_items(html, page):
            return RENDERED_CHANNEL + page
    return None


def rendered_items(company_id: str, company_name: str, channel: str) -> list[dict]:
    """Releases of a rendered press list (empty when the flag is off or no rendering is stored); keeps it due."""
    page = channel[len(RENDERED_CHANNEL):]
    jsrender.request(page, "press", company_id)
    html = jsrender.cached(page)
    return press_list_items(html, page, company_name) if html else []


def feed_items(company_name: str, feed_url: str) -> list[dict]:
    r = polite_get(feed_url, validate=True)
    items = parse_feed(company_name, feed_url, r.content) if r and r.content else []
    etag, mod = (r.headers.get("etag"), r.headers.get("last-modified")) if items else (None, None)
    if etag or mod:  # kept only for a page that gave items: an empty one is read in full next time
        session().http[feed_url] = [etag, mod, datetime.now(UTC).isoformat()]
    return items


def parse_feed(company_name: str, feed_url: str, content: bytes) -> list[dict]:
    head = content[:600].lstrip().lower()
    if head.startswith((b"<!doctype html", b"<html")) or (b"<html" in head and b"<rss" not in head and b"<feed" not in head):
        return press_list_items(content.decode("utf-8", "replace"), feed_url, company_name)
    parsed = feedparser.parse(content)
    items = []
    for e in parsed.entries[:50]:
        ts = e.get("published_parsed") or e.get("updated_parsed")
        if not (e.get("link") and e.get("title") and ts) or is_comment(e.title, e.link):
            continue
        items.append({
            "source_key": "issuer_rss",
            "source_name": company_name,
            "title": clean(e.title, 500) or "",
            "url": e.link,
            "published_at": datetime(*ts[:6], tzinfo=UTC),
            "language": (parsed.feed.get("language") or "")[:16] or None,
            "description": clean(e.get("summary")),  # short teaser provided by the feed itself
            "confidence": 1.0,  # the issuer's own feed
        })
    return items


# ---------------------------------------------------------------- database


_press_key: bool | None = None


def press_key_allowed(conn) -> bool:
    """True once migration 0055 allows source_key 'issuer_press' (until then such rows are stored as issuer_rss:
    both are the issuer's own publication channel)."""
    global _press_key
    if _press_key is None:
        r = conn.execute("""select pg_get_constraintdef(oid) as d from pg_constraint
                            where conname = 'news_items_source_key_check'""").fetchone()
        _press_key = bool(r and "issuer_press" in r["d"])
    return _press_key


FUTURE_MAX = timedelta(days=2)   # a headline dated further ahead gets its fetch time; the source's date is kept


def clamp_future(it: dict, now: datetime | None = None) -> dict:
    """A headline dated more than FUTURE_MAX after now (a time zone or parser error of the feed, a pre-dated release)
    is stored with now as its date, the source's date in published_at_source. Pure."""
    now = now or datetime.now(UTC)
    pub = it.get("published_at")
    if pub is not None and pub.tzinfo is None:
        pub = pub.replace(tzinfo=UTC)
    if pub is not None and pub > now + FUTURE_MAX:
        return {**it, "published_at": now, "published_at_source": pub}
    return it


def fix_future_dates(conn, now: datetime | None = None) -> int:
    """Rule for rows stored before clamp_future: their date becomes the fetch time, the source's date is kept."""
    now = now or datetime.now(UTC)
    return conn.execute(
        """update news_items set published_at_source = published_at, published_at = least(fetched_at, %s), effective_trading_day = null
           where published_at > %s and published_at_source is null""", (now, now + FUTURE_MAX)).rowcount


def store(conn, company_id: str, items: list[dict]) -> int:
    n = 0
    now = datetime.now(UTC)
    for it in items:
        it = clamp_future(it, now)
        if not it["title"] or is_comment(it["title"], it["url"], it["source_key"]):
            continue
        if it["source_key"] == "issuer_press" and not press_key_allowed(conn):
            it = {**it, "source_key": "issuer_rss"}
        row = conn.execute(
            """insert into news_items (company_id, source_key, source_name, title, url, title_norm, published_at,
                                       language, description, match_confidence, published_at_source)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               on conflict do nothing returning id""",
            (company_id, it["source_key"], it["source_name"][:200], it["title"], it["url"], norm_title(it["title"]),
             it["published_at"], it["language"], it["description"], it["confidence"], it.get("published_at_source")),
        ).fetchone()
        n += 1 if row else 0
    return n


TARGETS = """
with cand as (
  select c.id, exists (select 1 from index_members m where m.company_id = c.id) as indexed,
         exists (select 1 from de_listed l where l.company_id = c.id) as listed
  from companies c
  where c.merged_into_id is null
    and (exists (select 1 from index_members m where m.company_id = c.id)
         or exists (select 1 from de_listed l where l.company_id = c.id)
         or exists (select 1 from financial_values f where f.company_id = c.id))
)
select c.id::text, c.slug, c.name, c.legal_name, c.lei, c.homepage_url, c.ir_url, cand.indexed,
       (select m.name_as_listed from index_members m where m.company_id = c.id order by m.index_code limit 1) as listed_name,
       array(select distinct t from (
               select i.value as t from company_identifiers i where i.company_id = c.id and i.scheme = 'ticker'
               union select m.ticker_as_listed from index_members m where m.company_id = c.id) x
             where t is not null) as tickers,
       (select min(s.n) from index_members m
          join (select index_code, count(*) as n from index_members group by index_code) s using (index_code)
         where m.company_id = c.id) as index_size,
       (select min(array_position(%(order)s::text[], m.index_code)) from index_members m
         where m.company_id = c.id) as index_rank,
       nt.feeds, nt.feeds_checked_at, nt.last_run_at, nt.gdelt_at, nt.http, nt.read_urls, nt.empty_checks,
       (nt.gdelt_at is null or nt.gdelt_at < now() - case when cand.indexed then %(idx)s::interval
                                                          else %(other)s::interval end) as gdelt_due
from cand join companies c on c.id = cand.id left join news_targets nt on nt.company_id = c.id
where (%(slug)s::text is null and (nt.last_run_at is null
         or exists (select 1 from news_target_health h where h.company_id = c.id and h.retry_at <= now() and h.retry_at > nt.last_run_at)  -- failed/empty channel: sooner, once
         or nt.last_run_at < now() - case
           when cand.indexed and cardinality(nt.feeds) > 0
                and not exists (select 1 from unnest(nt.feeds) f where f like 'sitemap:%%') then %(fast)s::interval
           when cand.indexed then %(idx)s::interval else %(other)s::interval end))
   or c.slug = %(slug)s or %(force)s
order by not cand.indexed, index_rank nulls last, not cand.listed, nt.last_run_at nulls first, index_size nulls last, c.name
limit %(limit)s
"""

ONE = TARGETS.replace("from cand join companies c on c.id = cand.id",
                      "from companies c left join cand on cand.id = c.id")


def select_targets(conn, slug: str | None, limit: int, only_empty: bool = False, index: str | None = None,
                   force: bool = False) -> list[dict]:
    sql = ONE if slug else TARGETS
    if index:
        sql = sql.replace("where c.merged_into_id is null",
                          "where c.merged_into_id is null and c.id in (select company_id from index_members where index_code = %(index)s)")
    rows = conn.execute(sql, {"slug": slug, "idx": INDEX_REFRESH, "fast": FAST_REFRESH, "order": INDEX_ORDER, "other": OTHER_REFRESH, "index": index, "force": force,
                              "limit": 10_000 if only_empty else limit}).fetchall()
    if only_empty:
        have = {x["company_id"] for x in conn.execute("select distinct company_id::text from news_items").fetchall()}
        rows = [r for r in rows if r["id"] not in have][:limit]
    return rows


def save_target(conn, company_id: str, *, site, feeds, feeds_checked_at, query_used, ran: bool, kept: int | None,
                new: int, note: str | None, http: dict | None = None, read: list[str] | None = None,
                empty: int | None = None, gdelt: bool = False) -> None:
    """None for kept, http, read or empty leaves the stored value."""
    conn.execute(
        """insert into news_targets (company_id, site, feeds, feeds_checked_at, query_used, last_run_at,
                                     last_kept, last_new, last_note, http, read_urls, empty_checks, gdelt_at)
           values (%s,%s,%s,%s,%s, case when %s then now() end, %s,%s,%s, coalesce(%s::jsonb, '{}'),
                   coalesce(%s::text[], '{}'), coalesce(%s::smallint, 0), case when %s then now() end)
           on conflict (company_id) do update set site = excluded.site, feeds = excluded.feeds,
             feeds_checked_at = excluded.feeds_checked_at,
             query_used = coalesce(excluded.query_used, news_targets.query_used),
             last_run_at = coalesce(excluded.last_run_at, news_targets.last_run_at),
             last_kept = coalesce(excluded.last_kept, news_targets.last_kept), last_new = excluded.last_new,
             last_note = excluded.last_note,
             http = coalesce(%s::jsonb, news_targets.http), read_urls = coalesce(%s::text[], news_targets.read_urls),
             empty_checks = coalesce(%s::smallint, news_targets.empty_checks),
             gdelt_at = coalesce(excluded.gdelt_at, news_targets.gdelt_at)""",
        (company_id, site, feeds, feeds_checked_at, query_used, ran, kept, new, note,
         h := json.dumps(http) if http is not None else None, read, empty, gdelt, h, read, empty))


def load_overrides() -> dict:
    try:
        return json.loads(SOURCES.read_text(encoding="utf-8")).get("companies", {})
    except (OSError, json.JSONDecodeError):
        return {}


@dataclass
class Result:
    feeds: list[str]
    checked: datetime | None
    items: list[dict]
    note: str | None = None
    error: str | None = None
    s: Session = field(default_factory=Session)
    empty: int | None = None
    seconds: float = 0.0


def read_issuer(r: dict, cfg: dict, known: set[str], discover: bool = False) -> Result:
    """One company's issuer channels (network only; runs in a worker thread). OutOfTime passes through."""
    started = time.monotonic()
    s = _tls.s = Session(http=dict(r.get("http") or {}), read=set(r.get("read_urls") or []))
    res = Result(list(r["feeds"] or []), r["feeds_checked_at"], [], s=s)
    try:
        if discover or feeds_due(res.feeds, res.checked, empty=r.get("empty_checks") or 0):
            site_host = urlparse(cfg["site"] or "").netloc
            found = discover_feeds(cfg)
            if not found and site_host in _down:
                res.note = f"site not reached: {_down[site_host]}"  # no verdict about its channels: looked for next time
            else:
                res.feeds, res.checked = found, datetime.now(UTC)
                res.empty = 0 if found else (r.get("empty_checks") or 0) + 1
                s.log.append(f"feeds: {found or 'none found'}")
        if jsrender.enabled() and all(f.startswith(SITEMAP_CHANNEL) for f in res.feeds):
            # renderings asked for by an earlier discovery that are there now: no need to wait for the next one
            ch = rendered_press(cfg, jsrender.ready(r["id"], "press"))
            if ch:
                res.feeds = [ch] + res.feeds
        res.feeds = [f for f in res.feeds if not is_comment_feed(f)]   # stored before the rule: dropped from the target
        for f in dict.fromkeys(res.feeds + [f for f in cfg["feeds"] if not is_comment_feed(f)]):
            n0, u0 = len(res.items), s.unchanged
            if f.startswith(SITEMAP_CHANNEL):
                res.items += sitemap_items(r["name"], f[len(SITEMAP_CHANNEL):], known)
            elif f.startswith(RENDERED_CHANNEL):
                res.items += rendered_items(r["id"], r["name"], f)
            else:
                res.items += feed_items(r["name"], f)
            news_health.record_target_result(r["id"], f, res.items[n0:], s, u0)  # channel health (app/news_health.py)
    except OutOfTime:
        raise
    except Exception as e:  # noqa: BLE001 - one company's broken site must not cost all others their news
        res.error = f"{type(e).__name__}: {e}"[:300]
    finally:
        _tls.s = None
        s.pages.clear()
        res.seconds = time.monotonic() - started
    if s.refused:
        s.log.append(f"addresses without a host, not asked: {s.refused[:3]}")
    return res


def run_gdelt(state: GdeltState, todo: list[tuple[dict, dict]], days: int, out: "queue.Queue", stop: threading.Event) -> None:
    """GDELT for the companies in todo, one request per GDELT_DELAY seconds (the only thread that asks GDELT)."""
    for r, cfg in todo:
        if state.off or stop.is_set() or time.monotonic() > _deadline:
            return
        try:
            status, phrase, found = gdelt_items(state, cfg, days=days)
            for it in found:
                it["confidence"] = match_confidence(r["slug"], it["title"], cfg)
        except OutOfTime:
            return
        except Exception as e:  # noqa: BLE001 - one broken answer must not end GDELT for all others
            print(f"  gdelt failed: {type(e).__name__}: {e}"[:300])
            status, phrase, found = "error", None, []
        state.result(status)
        out.put((r, status, phrase, found))
        if state.off:
            print(f"  gdelt {status}: no more GDELT requests in this run")


def main() -> None:
    global _deadline
    ap = argparse.ArgumentParser()
    ap.add_argument("--company")
    ap.add_argument("--limit", type=int, default=BATCH)
    ap.add_argument("--discover", action="store_true", help="look for issuer feeds even if checked recently")
    ap.add_argument("--no-gdelt", action="store_true")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--only-empty", action="store_true", help="only companies without stored news")
    ap.add_argument("--index", help="only members of this index (index_members.index_code), e.g. DAX")
    ap.add_argument("--force", action="store_true", help="also companies fetched recently")
    ap.add_argument("--dry-run", action="store_true", help="print the derived search config, fetch nothing")
    ap.add_argument("--max-minutes", type=float, help="time budget (default: grows with the number of due companies)")
    ap.add_argument("--workers", type=int, default=WORKERS, help="issuer sites read at the same time (NEWS_WORKERS)")
    args = ap.parse_args()
    args.workers = max(1, min(16, args.workers))

    overrides = load_overrides()
    with connect() as conn:
        if not conn.execute("select pg_try_advisory_lock(%s) as ok", (LOCK_KEY,)).fetchone()["ok"]:
            print("another news run is active; nothing to do")
            return
        if not args.dry_run:
            dropped = drop_comment_items(conn)
            conn.commit()
            if dropped:
                print(f"dropped {dropped} readers' comments stored as news (comment feeds)")
            fixed = fix_future_dates(conn)
            conn.commit()
            if fixed:
                print(f"{fixed} headlines dated more than {FUTURE_MAX.days} days ahead now carry their fetch time")
        idx = build_name_index(conn.execute(
            "select id::text, name, legal_name, lei from companies where merged_into_id is null").fetchall())
        rows = select_targets(conn, args.company, args.limit, args.only_empty, args.index, args.force)
        conn.commit()
        minutes = args.max_minutes or run_minutes(BASE_MINUTES, len(rows), MINUTES_PER_COMPANY, MAX_MINUTES)
        _deadline = time.monotonic() + minutes * 60
        state = GdeltState(gdelt_budget(minutes))
        hosts = load_hosts(conn)
        conn.commit()
        gd = hosts.get(GDELT_HOST)
        state.probe = bool(gd)
        state.off = args.no_gdelt or GDELT_HOST in _down
        print(f"{len(rows)} companies due, budget {minutes:.0f} min, {args.workers} workers, "
              + (f"GDELT off{f' until {gd['retry_at']:%d %b %H:%M} UTC' if GDELT_HOST in _down else ''}" if state.off
                 else f"{state.budget} GDELT requests"))
        totals = {"companies": 0, "gdelt": 0, "issuer_rss": 0, "issuer_press": 0, "new": 0, "dropped_low_confidence": 0,
                  "feeds_found": 0, "errors": 0}
        cfgs = {}
        for r in rows:
            cfgs[r["id"]] = cfg = derive_config(r, idx, overrides.get(r["slug"]))
            cfg["company_id"] = r["id"]
            if args.dry_run:
                print(f"{r['name']} [{r['slug']}] phrases={cfg['phrases']} siblings={cfg['siblings'][:5]}"
                      + (f" ambiguous={cfg['ambiguous']}" if cfg["ambiguous"] else ""))
        if args.dry_run:
            return
        acc = {r["id"]: {"site": cfgs[r["id"]]["site"], "feeds": list(r["feeds"] or []), "checked": r["feeds_checked_at"],
                         "kept": None, "new": 0, "note": None} for r in rows}

        def save(r, items, *, ran=False, query=None, gdelt=False, note=None, **more) -> tuple[int, int]:
            a = acc[r["id"]]
            keep = [it for it in items if it["confidence"] >= MIN_CONFIDENCE
                    and it["published_at"] >= datetime.now(UTC) - timedelta(days=max(args.days, 90))]
            added = store(conn, r["id"], keep)
            a["new"] += added
            a["note"] = note or a["note"]
            save_target(conn, r["id"], site=a["site"], feeds=a["feeds"], feeds_checked_at=a["checked"], query_used=query,
                        ran=ran, kept=None if a["kept"] is None and not keep else (a["kept"] or 0) + len(keep),
                        new=a["new"], note=a["note"], gdelt=gdelt, **more)
            conn.commit()
            if keep or a["kept"] is not None:
                a["kept"] = (a["kept"] or 0) + len(keep)
            totals["dropped_low_confidence"] += len(items) - len(keep)
            totals["new"] += added
            for k in ("gdelt", "issuer_rss", "issuer_press"):
                totals[k] += sum(1 for it in keep if it["source_key"] == k)
            return len(keep), added

        def done(r, res: Result) -> None:
            a, name = acc[r["id"]], f"{r['name']} [{r['slug']}] {res.seconds:.0f} s"
            a["feeds"], a["checked"] = res.feeds, res.checked
            note = f"failed: {res.error}"[:200] if res.error else res.note
            if not cfgs[r["id"]]["phrases"]:
                note = note or "no usable name for GDELT"
            if not res.s.unchanged and a["kept"] is None:
                a["kept"] = 0  # an unchanged page says nothing about the number kept: the stored one stays
            try:
                kept, added = save(r, res.items, ran=True, note=note, http=res.s.http, empty=res.empty,
                                   read=((r["read_urls"] or []) + res.s.new_read)[-READ_URLS_KEEP:])
                news_health.flush(conn, r["id"])
                conn.commit()
            except Exception as e:  # noqa: BLE001
                conn.rollback()
                res.error = f"{type(e).__name__}: {e}"[:300]
                save_target(conn, r["id"], site=a["site"], feeds=list(r["feeds"] or []),
                            feeds_checked_at=r["feeds_checked_at"], query_used=None, ran=True, kept=0, new=0,
                            note=f"failed: {type(e).__name__}"[:200])
                conn.commit()
            totals["feeds_found"] += 1 if a["feeds"] else 0
            if res.error:
                totals["errors"] += 1
                print(f"{name}: failed: {res.error}")
                return
            totals["companies"] += 1
            print(f"{name}: " + "; ".join(res.s.log + [f"kept {kept} of {len(res.items)}, new {added}"
                                                      + (f", unchanged {res.s.unchanged}" if res.s.unchanged else "")
                                                      + (f" ({note})" if note else "")]))

        answers: queue.Queue = queue.Queue()
        stop = threading.Event()
        todo = sorted((r for r in rows if cfgs[r["id"]]["phrases"] and (r["gdelt_due"] or args.company or args.force)),
                      key=lambda r: (not r["indexed"], r["index_rank"] or 99, r["gdelt_at"] is not None,
                                     r["gdelt_at"] or datetime.min.replace(tzinfo=UTC)))
        gdelt = threading.Thread(target=run_gdelt, args=(state, [(r, cfgs[r["id"]]) for r in todo], args.days, answers, stop),
                                 daemon=True)
        if not state.off:
            gdelt.start()

        def take_gdelt() -> None:
            while not answers.empty():
                r, status, phrase, found = answers.get()
                try:
                    # a company GDELT did not answer for stays due for GDELT (gdelt_at is not moved)
                    save(r, found, query=phrase, gdelt=status in ("ok", "short"),
                         note=None if status == "ok" else f"gdelt {status}")
                except Exception as e:  # noqa: BLE001 - as above
                    conn.rollback()
                    totals["errors"] += 1
                    print(f"  gdelt answer of {r['name']} not stored: {type(e).__name__}: {e}"[:300])
                if status in ("throttled", "error") and state.off:
                    mark_down(GDELT_HOST, f"gdelt {status}")
                elif status in ("ok", "short"):
                    with _guard:
                        _answered.add(GDELT_HOST)

        waiting = iter(rows)
        flying: dict = {}
        with ThreadPoolExecutor(args.workers, thread_name_prefix="news") as pool:
            try:
                while True:
                    while len(flying) < args.workers and time.monotonic() < _deadline:
                        r = next(waiting, None)
                        if r is None:
                            break
                        known = {x["url"] for x in conn.execute("select url from news_items where company_id = %s", (r["id"],))}
                        conn.commit()
                        flying[pool.submit(read_issuer, r, cfgs[r["id"]], known, args.discover)] = r
                    if not flying:
                        break
                    ended, _ = wait(flying, timeout=5, return_when=FIRST_COMPLETED)
                    for f in ended:
                        r = flying.pop(f)
                        if isinstance(f.exception(), OutOfTime):
                            totals["out_of_time"] = totals.get("out_of_time", 0) + 1
                        else:
                            done(r, f.result())
                    take_gdelt()
                    save_hosts(conn, hosts)
                    conn.commit()
            except BaseException:
                _deadline = 0.0  # worker threads stop at their next request
                raise
            finally:
                stop_after = _deadline
        while gdelt.is_alive() and time.monotonic() < stop_after:
            gdelt.join(timeout=5)
            take_gdelt()
        stop.set()
        if gdelt.is_alive():
            gdelt.join(timeout=45)  # its last request
        take_gdelt()
        save_hosts(conn, hosts)
        conn.commit()
        if totals["companies"] + totals["errors"] < len(rows):
            print(f"time budget reached after {totals['companies']} companies; the rest is due next run")
        print("network:", {k: round(v) for k, v in sorted(_stats.items())}, "hosts not asked:", len(_down))
        print("totals (kept):", totals)
        if totals["errors"] and not totals["companies"]:
            raise SystemExit("every company failed")


if __name__ == "__main__":
    main()
