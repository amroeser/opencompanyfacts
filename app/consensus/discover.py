"""Find company-compiled analyst consensus pages on issuers' own investor-relations websites.

    python -m app.consensus.discover [--batch 12] [--max-minutes 45] [--index DAX] [--only "BASF"] [--all] [--dry-run]
                                     [--shard 0/4] [--verbose]

Runs unattended from the worker schedule. Each run takes a bounded batch of index members whose entry is missing,
not found or stale (app.consensus.discover.due) and, for each, starts from the addresses the application stores for the
issuer: companies.ir_url and companies.homepage_url, and the IR page and website in app/ir_sources_de_index.json.
From there it reads:
- the sitemaps the issuer lists in its robots.txt (or /sitemap.xml), looking for addresses that name a consensus or
  analysts' estimates, and
- a bounded best-first crawl of the issuer's own pages (at most MAX_PAGES), following links whose text or address
  points to investor relations, the share, analysts or a consensus. A link to another host is followed only when it
  points to investor relations, from the issuer's own site (e.g. www.bmw.com -> www.bmwgroup.com/investor-relations).
A candidate (a PDF/XLSX linked as a consensus, or a consensus page with a table) is downloaded and parsed with
app.consensus.parse; it counts as found only when values come out. The result goes to the consensus_sources table
(migration 0051), which app.consensus reads together with the seed list app/consensus_sources.json.

status: found | not_found | robots_blocked | no_static_data (consensus page without figures in its static HTML,
e.g. loaded by JavaScript) | unsupported_layout (consensus file that the parsers cannot read) | access_denied (the site
answers 401/403 to an honest automated client: bot protection, not bypassed) | no_start (no address).
JSRENDER=1 (app.jsrender): a consensus page whose figures a script fills is read from its rendered DOM (rendered by
the optional rendering job; asked for when the page is first seen as no_static_data), and a consensus file linked
only from the rendered page is downloaded as usual.
A frame on a consensus page, or a link from it that names the consensus or the estimates, is read too: some issuers
embed the figures from a provider page (e.g. vara-services.com) that the issuer's page shows.
Rules: robots.txt is honoured for every URL including each redirect hop (app.ingest_ir.robots_allows, RFC 9309),
at least 5 s between requests to one host, no login, captcha, cookie wall or bot protection is passed.
"""
from __future__ import annotations

import gzip
import heapq
import json
import re
import sys
import time
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

from app import ingest_ir, jsrender
from app.consensus.parse import parse_auto
from app.core.budget import run_batch, run_minutes
from app.ingest_ir import robots_allows

ROOT = Path(__file__).resolve().parents[2]
INDEX_FILE = ROOT / "app" / "ir_sources_de_index.json"

MAX_PAGES = 28            # HTML pages per company (sitemaps and candidate files not counted)
MAX_SITEMAPS = 6          # sitemap files per host
MAX_PAGE_BYTES = 6 * 1024 * 1024
MAX_SITEMAP_BYTES = 40 * 1024 * 1024
RECHECK_DAYS = {"found": 90, "unsupported_layout": 30, "no_static_data": 30, "not_found": 30, "robots_blocked": 60,
                "no_start": 60}
VERBOSE = False           # --verbose: print every page read
INDEX_ORDER = {"DAX": 0, "MDAX": 1, "SDAX": 2, "TECDAX": 3, "TecDAX": 3}  # index_members.index_code is TECDAX
BASE_BATCH, RUNS_TO_CLEAR, MAX_BATCH = 12, 10, 60       # adaptive batch: the due queue is cleared within ~10 daily runs
BASE_MINUTES, MINUTES_PER_COMPANY, MAX_MINUTES = 45.0, 2.5, 150.0

FILE_RE = re.compile(r"\.(pdf|xlsx|xls|csv)(\?|$|/)", re.I)
HREF_RE = re.compile(r"<a\b[^>]*?href\s*=\s*(?:\"([^\"]*)\"|'([^']*)')[^>]*>(.*?)</a\s*>", re.I | re.S)
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
LOC_RE = re.compile(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]\s]+)", re.I)
NOT_PAGE = re.compile(r"^(mailto|tel|javascript|data):|\.(jpe?g|png|gif|svg|webp|ico|mp[34]|mov|zip|ics|vcf|docx?|pptx?|css|js|xml|json)(\?|$)", re.I)
IR_WORDS = re.compile(r"investor|/ir(/|$|\.)|\bir\b|anleger|aktionär|shareholder", re.I)
PRIORITY = [  # (pattern on link text + address, score); the sum ranks the crawl frontier
    (re.compile(r"consensus|konsens", re.I), 100),
    (re.compile(r"analyst", re.I), 45),
    (re.compile(r"estimates|sch(ä|ae)tzung|expectations|erwartung", re.I), 30),
    (IR_WORDS, 25),
    (re.compile(r"\bshares?\b|/shares?(/|\.|-|$)|aktie|\bstock\b|/stock|equity", re.I), 20),
    (re.compile(r"coverage|kapitalmarkt|capital.market", re.I), 10),
]
PENALTY = re.compile(r"career|karriere|/jobs?\b|shop|/products?/|/produkte/|login|/search|/suche|cookie|privacy|datenschutz"
                     r"|imprint|impressum|/press|/presse|/news/\d|/media/|newsroom", re.I)


NEWSY = re.compile(r"news|press|presse|pressemitteilung|media-?release|ad-hoc|adhoc|/blog/|/stories/", re.I)
STRONG_WORDS = re.compile(r"consensus|konsens|analyst(s|en)?[\s_-]*(estimates|sch(ä|ae)tzungen|expectations|erwartungen)"
                          r"|estimates[\s_-]*consensus", re.I)
TRACKERS = re.compile(r"googletagmanager|doubleclick|google-analytics|youtube|vimeo|facebook|linkedin|twitter|cookie", re.I)
IFRAME_RE = re.compile(r"<iframe\b[^>]*?\bsrc\s*=\s*[\"']([^\"']+)", re.I)


class Blocked(Exception):
    """robots.txt disallows the address."""


def link_score(url: str, text: str) -> int:
    """Rank of a link by its text and the last two segments of its path (a section prefix such as /investors/ that
    every page below it shares does not count twice)."""
    path = urllib.parse.unquote(urllib.parse.urlsplit(url).path).rstrip("/")
    tail = "/" + "/".join(path.split("/")[-2:])
    hay = f"{text} {tail}"
    s = sum(w for rx, w in PRIORITY if rx.search(hay))
    if s and PENALTY.search(url):
        s -= 30
    if s and re.search(r"/20\d\d/|calendar|kalender|event", path, re.I):
        s -= 15  # dated event pages: many, rarely a consensus
    return s


def site_of(host: str) -> str:
    """Registrable part of a host name, roughly: the last two labels (three for co.uk-style suffixes)."""
    parts = host.lower().split(":")[0].split(".")
    n = 3 if len(parts) >= 3 and parts[-2] in ("co", "com", "ac", "or", "ne") and len(parts[-1]) == 2 else 2
    return ".".join(parts[-n:])


def links(page: str, base: str) -> list[tuple[str, str]]:
    import html as htmllib

    out = []
    for dq, sq, text in HREF_RE.findall(page):
        href = htmllib.unescape((dq or sq).strip())
        if not href or href.startswith("#") or NOT_PAGE.search(href) and not FILE_RE.search(href):
            continue
        url = urllib.parse.urljoin(base, href).split("#")[0]
        if not url.startswith(("http://", "https://")):
            continue
        t = htmllib.unescape(re.sub(r"<[^>]+>", " ", text))
        out.append((url, re.sub(r"\s+", " ", t).strip()))
    return out


def sitemap_urls(robots_text: str) -> list[str]:
    return [m.strip() for m in re.findall(r"(?im)^\s*sitemap\s*:\s*(\S+)", robots_text or "")]


def sitemap_locs(xml: str) -> tuple[list[str], bool]:
    """Addresses in a sitemap and whether it is a sitemap index (its addresses are further sitemaps)."""
    return LOC_RE.findall(xml), bool(re.search(r"<sitemapindex\b", xml[:5000], re.I))


def child_sitemap_rank(url: str, prefer: set[str] = frozenset()) -> int:
    """Child sitemaps worth reading first: investor-relations, those named like the start pages' path sections
    (e.g. 'global'), English, then everything else."""
    u = url.lower()
    words = set(re.findall(r"[a-z]{2,}", urllib.parse.urlsplit(u).path)) - {"sitemap", "sitemaps", "xml", "www", "dam", "gz"}
    return -(4 * bool(IR_WORDS.search(u)) + 3 * len(words & prefer) + 2 * bool(re.search(r"[/_-]en([/_.-]|$)|english", u))
             - 2 * bool(re.search(r"image|video|news|product|blog|job|press|media", u)))


def is_consensus(url: str, text: str = "") -> bool:
    """A link or page about the company's consensus: strong words in its address or text, and not a news item
    ("results above market expectations", "better than consensus" are press releases)."""
    u = urllib.parse.unquote(url)
    if NEWSY.search(u):
        return False
    return bool(STRONG_WORDS.search(u) or STRONG_WORDS.search(text))


def fetch(url: str, max_bytes: int = MAX_PAGE_BYTES) -> tuple[bytes, str, str]:
    """GET with robots.txt checked for the address and every redirect hop. Returns (body, content-type, final URL)."""
    for _ in range(6):
        if not robots_allows(url):
            raise Blocked(url)
        host = urllib.parse.urlsplit(url).netloc
        ingest_ir._wait(host)
        try:
            resp = _get(url, max_bytes)
        except httpx.ConnectError as e:
            if not (ingest_ir._cert_error(e) and ingest_ir.fetch_missing_intermediate(urllib.parse.urlsplit(url).hostname or host)):
                raise
            resp = _get(url, max_bytes)
        if isinstance(resp, str):  # a redirect
            url = resp
            continue
        return resp[0], resp[1], url
    raise httpx.TooManyRedirects(url)


def _get(url: str, max_bytes: int):
    with ingest_ir.client.stream("GET", url, follow_redirects=False) as r:
        if r.is_redirect and r.headers.get("location"):
            return urllib.parse.urljoin(url, r.headers["location"])
        r.raise_for_status()
        buf = bytearray()
        for part in r.iter_bytes():
            buf += part
            if len(buf) > max_bytes:
                raise ValueError(f"response exceeds {max_bytes:,} bytes")
        return bytes(buf), r.headers.get("content-type") or ""


def _html(body: bytes, ctype: str) -> str | None:
    if ctype and "html" not in ctype.lower():
        return None
    return body.decode("utf-8", "replace")


def rendered_candidate(page_url: str, company_id: str | None) -> tuple[str, dict] | None:
    """(JSRENDER=1) A consensus page whose figures a script fills: its rendered DOM parsed like a static page, else
    the newest consensus files it links (downloaded as usual). Asks for the rendering when it is not stored yet."""
    if not jsrender.enabled():
        return None
    html = jsrender.cached(page_url)
    jsrender.request(page_url, "consensus", company_id)
    if not html:
        return None
    try:
        parsed, layout = parse_auto(html.encode(), "html", date.today().year)
    except Exception:  # noqa: BLE001 - a page the parsers cannot read is a candidate without figures
        parsed, layout = None, {}
    if parsed and parsed.values:
        return "found", {"page_url": page_url, "file_url": None, "format": "html", "layout": layout or None,
                         "notes": f"{len(parsed.values)} values parsed from the page as rendered (JavaScript)"}
    files = [u for u, t in links(html, page_url) if FILE_RE.search(u) and is_consensus(u, t)]
    for fu in sorted(dict.fromkeys(files), key=_newest_key, reverse=True)[:2]:
        status, fields = try_candidate(fu, page_url)
        if status == "found":
            fields["notes"] = fields.get("notes", "") + " (file linked from the rendered page)"
            return status, fields
    return None


def try_candidate(file_url: str, page_url: str, company_id: str | None = None) -> tuple[str, dict]:
    """Download a candidate file (or consensus page) and parse it. Returns (status, fields for the record)."""
    m = FILE_RE.search(file_url)
    fmt = m.group(1).lower() if m else "html"
    try:
        raw, ctype, final = fetch(file_url, ingest_ir.MAX_BYTES)
    except Blocked:
        return "robots_blocked", {"notes": f"robots.txt disallows {file_url}"}
    except (httpx.HTTPError, ValueError) as e:
        return "error", {"notes": f"download failed: {type(e).__name__}"}
    if fmt == "html":
        if "pdf" in ctype:
            fmt = "pdf"
        elif "spreadsheet" in ctype or "excel" in ctype:
            fmt = "xlsx"
    try:
        parsed, layout = parse_auto(raw, fmt, date.today().year)
    except Exception as e:  # noqa: BLE001 - a broken document is a candidate that does not parse
        parsed, layout = None, {}
        print(f"    parse error {type(e).__name__}: {file_url}", flush=True)
    rec = {"page_url": page_url, "file_url": None if fmt == "html" else file_url, "format": fmt}
    if parsed and parsed.values:
        rec.update(layout=layout or None, notes=f"{len(parsed.values)} values parsed")
        return "found", rec
    if fmt == "html":
        got = rendered_candidate(file_url, company_id)
        if got:
            return got
        return "no_static_data", {**rec, "notes": "consensus page without figures in its static HTML"}
    return "unsupported_layout", {**rec, "notes": "consensus file found, the parsers read no values from it"}


def discover(company: dict, max_pages: int = MAX_PAGES) -> dict:
    rec = {"name": company["name"], "lei": company.get("lei"), "isin": company.get("isin"), "index": company.get("index"),
           "company_id": company.get("company_id"), "page_url": None, "file_url": None, "format": None, "layout": None,
           "status": "not_found", "notes": ""}
    starts = []
    for u in company.get("starts") or []:
        if u and u.startswith(("http://", "https://")) and u not in starts:
            starts.append(u)
    if not starts:
        rec.update(status="no_start", notes="no IR page or website known")
        return rec
    sites = {site_of(urllib.parse.urlsplit(u).netloc) for u in starts}
    prefer = {w for u in starts for w in re.findall(r"[a-z]{2,}", urllib.parse.urlsplit(u).path.lower())} | {"investor", "investors", "ir"}
    frontier: list[tuple[int, int, str, str, int]] = []  # (-score, seq, url, link text, depth)
    seen: set[str] = set()
    seq = 0

    def push(url: str, text: str, depth: int, score: int) -> None:
        nonlocal seq
        key = url.rstrip("/").lower()
        if key in seen:
            return
        seen.add(key)
        seq += 1
        heapq.heappush(frontier, (-(score - 8 * depth), seq, url, text, depth))

    for i, u in enumerate(starts):
        push(u, "", 0, 60 - i)
    blocked: list[str] = []
    denied: list[str] = []  # 401/403: the site refuses automated requests (bot protection); not bypassed
    fallback: tuple[str, dict] | None = None  # best non-found candidate (unsupported_layout / no_static_data)
    tried_files: set[str] = set()
    hosts_mapped: set[str] = set()
    pages = 0

    def candidate(file_url: str, page_url: str) -> bool:
        nonlocal fallback
        if file_url in tried_files or len(tried_files) >= 6:
            return False
        tried_files.add(file_url)
        status, fields = try_candidate(file_url, page_url, company.get("company_id"))
        print(f"    candidate {status}: {file_url}", flush=True)
        if status == "found":
            rec.update(fields, status="found")
            return True
        if status in ("unsupported_layout", "no_static_data") and (fallback is None or fallback[0] == "no_static_data"):
            fallback = (status, fields)
        return False

    def budget() -> int:  # a consensus file that does not parse: a few more pages for another version, then stop
        return min(max_pages, len(tried_files) and fallback and fallback[0] == "unsupported_layout" and pages + 3 or max_pages)

    while frontier and pages < budget():
        _, _, url, text, depth = heapq.heappop(frontier)
        host = urllib.parse.urlsplit(url).netloc
        base = f"{urllib.parse.urlsplit(url).scheme}://{host}"
        if FILE_RE.search(url):
            if is_consensus(url, text) and candidate(url, rec.get("page_url") or url):
                return rec
            continue
        try:
            body, ctype, final = fetch(url)
        except Blocked:
            blocked.append(url)
            continue
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401, 403):
                denied.append(url)
            continue
        except (httpx.HTTPError, ValueError, OSError):
            continue
        pages += 1
        if VERBOSE:
            print(f"    page {pages} [{text[:40]}] {final}", flush=True)
        page = _html(body, ctype)
        if page is None:
            continue
        fbase = f"{urllib.parse.urlsplit(final).scheme}://{urllib.parse.urlsplit(final).netloc}"
        sites.add(site_of(urllib.parse.urlsplit(final).netloc))
        for b in {base, fbase}:  # sitemaps of every issuer host the crawl reaches
            if b not in hosts_mapped:
                hosts_mapped.add(b)
                for su, st in _sitemap_candidates(b, prefer):
                    push(su, st, 1, 60 if st else 200)
        title = " ".join(TITLE_RE.findall(page)[:1])
        here_consensus = is_consensus(final, f"{text} {title}")
        page_links = links(page, final)
        files = [(u, t) for u, t in page_links if FILE_RE.search(u) and is_consensus(u, t)]
        if files:
            ranked = sorted(files, key=lambda f: _newest_key(f[0]), reverse=True)
            for fu, _ in ranked[:2]:
                if candidate(fu, final):
                    return rec
        elif here_consensus and re.search(r"<table", page, re.I):
            if candidate(final, final):
                if "embedded" in text:
                    rec["notes"] += f" ({text[len('consensus ('):].rstrip(')')})"
                return rec
        if here_consensus and rec["status"] != "found":
            # figures embedded from elsewhere: a frame on the consensus page, or a link from it that names the consensus
            # or the estimates (e.g. a provider page the issuer embeds); read as the issuer's page shows them
            embedded = [urllib.parse.urljoin(final, s) for s in IFRAME_RE.findall(page)]
            frame_hosts = {urllib.parse.urlsplit(e).netloc for e in embedded}
            if "embedded" in text:  # the framed page itself: its links on the provider's host
                frame_hosts.add(urllib.parse.urlsplit(final).netloc)
            embedded += [u for u, t in page_links if not FILE_RE.search(u) and u.split("#")[0].rstrip("/") != final.rstrip("/")
                         and (urllib.parse.urlsplit(u).netloc != urllib.parse.urlsplit(final).netloc or "embedded" in text)
                         and (re.search(r"consensus|konsens|estimates|sch(ä|ae)tzungen", f"{t} {u}", re.I)
                              or urllib.parse.urlsplit(u).netloc in frame_hosts)]  # a link to the framed provider
            for fu in list(dict.fromkeys(e for e in embedded if e.startswith(("http://", "https://"))
                                             and not TRACKERS.search(e)))[:4]:
                push(fu, f"consensus (embedded in or linked from {final})", depth, 400)  # read next, as a page
        if here_consensus and fallback is None and (IR_WORDS.search(final) or "embedded" in text):
            got = rendered_candidate(final, company.get("company_id"))
            if got and got[0] == "found":
                rec.update(got[1], status="found")
                return rec
            fallback = ("no_static_data", {"page_url": final, "format": "html",
                                           "notes": "consensus page found, but no figures or file in its static HTML"})
        for u, t in page_links:
            if FILE_RE.search(u) and not is_consensus(u, t):
                continue
            h = urllib.parse.urlsplit(u).netloc
            s = link_score(u, t)
            if s <= 0:
                continue
            if site_of(h) not in sites and not IR_WORDS.search(f"{t} {u}"):
                continue  # other sites only through an investor-relations link
            push(u, t, depth + 1, s)
    if fallback:
        rec.update(fallback[1], status=fallback[0])
    elif blocked and pages == 0:
        rec.update(status="robots_blocked", notes=f"robots.txt disallows {blocked[0]}")
    elif denied and pages == 0:
        rec.update(status="access_denied", notes=f"HTTP 403 for {denied[0]}: the site refuses automated requests; not bypassed")
    else:
        rec["notes"] = f"{pages} pages read" + (f", {len(blocked)} disallowed by robots.txt" if blocked else "")
    return rec


def _newest_key(u: str):
    nums = re.findall(r"(20\d\d)[-_ ]?(\d\d)?[-_ ]?(\d\d)?|q([1-4])[-_ ]?(20\d\d)|(20\d\d)[-_ ]?q([1-4])", u.lower())
    return max((tuple(int(x or 0) for x in n) for n in nums), default=(0,))


def _sitemap_candidates(base: str, prefer: set[str] = frozenset()) -> list[tuple[str, str]]:
    """Consensus-like addresses listed in the host's sitemaps (robots.txt Sitemap lines, else /sitemap.xml)."""
    robots_allows(base + "/")  # loads robots.txt into the cache
    todo = sitemap_urls(ingest_ir._robots.get(base, "")) or [base + "/sitemap.xml"]
    out: list[tuple[str, str]] = []
    ir_roots: list[str] = []  # investor-relations pages the sitemap lists: start points when the home page shows no links
    read = 0
    while todo and read < MAX_SITEMAPS:
        sm = todo.pop(0)
        try:
            body, _, _ = fetch(sm, MAX_SITEMAP_BYTES)
        except (Blocked, httpx.HTTPError, ValueError, OSError):
            continue
        read += 1
        if body[:2] == b"\x1f\x8b":
            try:
                body = gzip.decompress(body)[:MAX_SITEMAP_BYTES * 4]
            except OSError:
                continue
        locs, is_index = sitemap_locs(body.decode("utf-8", "replace"))
        if is_index:
            todo = sorted(todo + locs, key=lambda u: child_sitemap_rank(u, prefer))
            continue
        out += [(u, "") for u in locs if is_consensus(u)]
        ir_roots += [u for u in locs if re.search(r"investor|/ir/?$|anleger", urllib.parse.urlsplit(u).path, re.I)]
        if VERBOSE:
            print(f"    sitemap {sm}: {len(locs)} addresses", flush=True)
    roots = sorted(dict.fromkeys(ir_roots), key=lambda u: (u.count("/"), len(u)))[:3]
    return out[:12] + [(u, "investor relations (sitemap)") for u in roots]


# ── which companies, which are due ─────────────────────────────

def candidates_from(index_file: list[dict], db_rows: list[dict]) -> list[dict]:
    """Index members with every start address the application stores, merged by LEI (else ISIN, else name)."""
    out: dict[str, dict] = {}
    for c in index_file:
        k = c.get("lei") or c.get("isin") or c["name"]
        out[k] = {"name": c["name"], "lei": c.get("lei"), "isin": c.get("isin"), "index": c.get("index"),
                  "company_id": None, "starts": [c.get("ir_page_url"), c.get("website")]}
    for r in db_rows:
        k = r.get("lei") or r.get("isin") or r["name"]
        e = out.setdefault(k, {"name": r["name"], "lei": r.get("lei"), "isin": r.get("isin"), "index": r.get("index"),
                               "company_id": None, "starts": []})
        e["company_id"] = r.get("company_id")
        e["index"] = e.get("index") or r.get("index")
        e["starts"] = [r.get("ir_url")] + e["starts"] + [r.get("homepage_url")]
    for e in out.values():
        e["starts"] = list(dict.fromkeys(u for u in e["starts"] if u))
    return list(out.values())


def key_of(c: dict) -> str:
    return c.get("lei") or c.get("isin") or c["name"]


def due(companies: list[dict], state: dict[str, dict], now: datetime, force: bool = False) -> list[dict]:
    """Companies to (re)check, most urgent first: never checked, then found sources whose last download or parse
    failed, then entries older than RECHECK_DAYS for their status; DAX before MDAX before SDAX, companies in no index
    last. A company without any start address is not due (it would only be recorded as no_start); one recorded as no_start is due again as soon as
    an address is stored (e.g. a homepage from Wikidata for a new index constituent)."""
    ranked = []
    for c in companies:
        s = state.get(key_of(c))
        if "starts" in c and not c["starts"] and not force:
            continue
        if force or s is None or (s["status"] == "no_start" and c.get("starts")):
            urgency = 0
        elif s["status"] == "found" and s.get("last_ingest_status") not in (None, "stored", "unchanged"):
            urgency = 1
        elif now - s["checked_at"] >= timedelta(days=RECHECK_DAYS.get(s["status"], 30)):
            urgency = 2
        else:
            continue
        checked = s["checked_at"] if s else datetime.min.replace(tzinfo=timezone.utc)
        ranked.append((urgency, INDEX_ORDER.get(c["index"], 9) if c.get("index") else 10, checked, c["name"], c))
    ranked.sort(key=lambda t: t[:4])
    return [t[-1] for t in ranked]


def load_companies(conn) -> list[dict]:
    idx = json.loads(INDEX_FILE.read_text(encoding="utf-8"))["companies"] if INDEX_FILE.exists() else []
    rows = conn.execute(
        """select c.id::text as company_id, c.name, c.lei, c.ir_url, c.homepage_url, min(m.index_code) as index,
                  (select value from company_identifiers i where i.company_id = c.id and i.scheme = 'isin' limit 1) as isin
           from companies c left join index_members m on m.company_id = c.id
           where m.company_id is not null or (c.merged_into_id is null and exists (select 1 from de_listed l where l.company_id = c.id))
           group by c.id""").fetchall()
    by_lei = {r["lei"]: r for r in conn.execute(
        "select id::text as company_id, lei, ir_url, homepage_url from companies where lei = any(%s)",
        ([c["lei"] for c in idx if c.get("lei")],)).fetchall()}
    extra = []
    for c in idx:  # issuers of the curated index list that are not index_members rows: their stored addresses too
        r = by_lei.get(c.get("lei"))
        if r and not any(x["lei"] == c["lei"] for x in rows):
            extra.append({**r, "name": c["name"], "isin": c.get("isin"), "index": c.get("index")})
    return candidates_from(idx, list(rows) + extra)


def load_state(conn) -> dict[str, dict]:
    return {r["source_key"]: r for r in conn.execute("select * from consensus_sources").fetchall()}


def save(conn, rec: dict) -> None:
    conn.execute(
        """insert into consensus_sources (source_key, company_id, name, lei, isin, index_code, page_url, file_url, format,
                                          layout, status, notes, checked_at)
           values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
           on conflict (source_key) do update set company_id = excluded.company_id, name = excluded.name,
             lei = excluded.lei, isin = excluded.isin, index_code = excluded.index_code, page_url = excluded.page_url,
             file_url = excluded.file_url, format = excluded.format, layout = excluded.layout, status = excluded.status,
             notes = excluded.notes, checked_at = now(),
             last_ingest_status = case when excluded.status = 'found' and consensus_sources.status = 'found'
                                        then consensus_sources.last_ingest_status end""",
        (key_of(rec), rec.get("company_id"), rec["name"], rec.get("lei"), rec.get("isin"), rec.get("index"),
         rec.get("page_url"), rec.get("file_url"), rec.get("format"),
         json.dumps(rec["layout"]) if rec.get("layout") else None, rec["status"], (rec.get("notes") or "")[:500]))
    conn.commit()


def run(batch: int | None = None, max_minutes: float | None = None, index: list[str] | None = None, only: str | None = None,
        force: bool = False, dry_run: bool = False, shard: str | None = None) -> dict:
    from app.db import connect

    t0 = time.monotonic()
    stats: dict[str, int] = {}
    with connect() as conn:  # reads only; closed (and its transaction ended) before any network request
        companies = load_companies(conn)
        state = load_state(conn)
        conn.rollback()
    if index:
        companies = [c for c in companies if c.get("index") in index]
    if only:
        companies = [c for c in companies if only.lower() in c["name"].lower()]
    if shard:  # "k/n": every n-th company from the k-th (parallel runs; hosts differ between companies)
        k, n = (int(x) for x in shard.split("/"))
        companies = [c for i, c in enumerate(sorted(companies, key=lambda c: c["name"])) if i % n == k]
    queue = due(companies, state, datetime.now(timezone.utc), force=force or bool(only))
    # no fixed batch by default: a run grows with the queue (new index constituents) and shrinks once it is cleared
    batch = batch or run_batch(BASE_BATCH, len(queue), RUNS_TO_CLEAR, MAX_BATCH)
    max_minutes = max_minutes or run_minutes(BASE_MINUTES, min(batch, len(queue)), MINUTES_PER_COMPANY, MAX_MINUTES)
    todo = queue[:batch]
    print(f"{len(queue)} companies due; this run: {len(todo)}, budget {max_minutes:.0f} min", flush=True)
    for i, c in enumerate(todo, 1):
        if time.monotonic() - t0 > max_minutes * 60:
            print(f"time limit reached after {i - 1} companies", flush=True)
            break
        print(f"[{i}/{len(todo)}] {c['name']}  starts: {', '.join(c['starts'][:3])}", flush=True)
        try:
            r = discover(c)
        except Exception as e:  # noqa: BLE001 - one site must not stop the batch
            print(f"    error {type(e).__name__}: {e}", flush=True)
            continue
        stats[r["status"]] = stats.get(r["status"], 0) + 1
        print(f"  -> {r['status']:18} {r.get('file_url') or r.get('page_url') or ''}  {r.get('notes') or ''}", flush=True)
        if not dry_run:
            with connect() as conn:  # one short transaction per company, committed in save()
                save(conn, r)
    print({"discover": stats})
    return stats


def main() -> None:
    global VERBOSE
    a = sys.argv
    VERBOSE = "--verbose" in a
    arg = lambda name, default=None: a[a.index(name) + 1] if name in a else default  # noqa: E731
    run(batch=int(arg("--batch")) if arg("--batch") else None,
        max_minutes=float(arg("--max-minutes")) if arg("--max-minutes") else None,
        index=arg("--index").split(",") if "--index" in a else None, only=arg("--only"),
        force="--all" in a, dry_run="--dry-run" in a, shard=arg("--shard"))


if __name__ == "__main__":
    main()
