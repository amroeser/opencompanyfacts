"""Find the annual reports of the companies listed in Germany on the open web, by themselves.

    python -m app.discover_reports                               # index companies, then up to OTHERS_PER_RUN others listed in Germany
    python -m app.discover_reports --lei 529900...,...           # some companies
    python -m app.discover_reports --index MDAX,SDAX --dry-run   # search and report, write nothing
    python -m app.discover_reports --no-db ...                   # the lists only (no database)
    python -m app.discover_reports --backtest 2025 --index DAX   # hide every document of 2025 and later, rediscover 2025
    python -m app.discover_reports --backtest 2025 --skip agm-portal   # the same without one strategy (year-probe,
                                                                 # agm-portal, sitemap, crawl)

Companies: the DE index list, the members of the German indices and every company with a share on a German regulated
market (de_listed), so a company that leaves an index keeps being read. Index members come first; of the others at most
OTHERS_PER_RUN per run, never searched ones first, then the one searched longest ago.

Wanted years per company: the latest fiscal year whose report is due (fiscal year end + 60 days) and the
HISTORY_YEARS - 1 years before it, minus the years the curated list, earlier discoveries or the database already have.
Companies without any document (new index members) are searched the same way, from their websites alone.

Where reports are looked for, cheapest first. After each step the candidate PDFs are checked and the search ends when
every wanted year is found:
1. year probe: a known report URL with the year moved (2025 -> 2026, ar25 -> ar26, 2024-2025 -> 2025-2026); a report
   found in this run seeds the probes for the years before it;
2. AGM service-provider portals (AGM_PORTALS): they list each issuer's general-meeting documents, the annual report
   among them, on one page per meeting. The pages are found in the portal's sitemap by the company's name and used only
   when the WKN they show is the one inside the company's ISIN;
3. sitemaps (robots.txt Sitemap lines, else /sitemap.xml) of the company's hosts: PDF entries, and report pages that
   are then read like IR pages;
4. crawl: home and IR pages of every official website (curated list, database, all Wikidata P856 values) and the
   report subdomains of their domains that exist in DNS (reports., annualreport., geschaeftsbericht., ir., ...), then
   the links that lead to investor relations and reports. Links to other domains are followed only when they name a
   report (report microsites such as annualreport2025.volkswagen-group.com).

Every request honours robots.txt (RFC 9309, app/robots.py) on every redirect hop, with the project User-Agent and at
least 5 s (or the host's Crawl-delay) between requests to one host. A host that answers with a bot challenge
(Cloudflare, Akamai, Imperva, DataDome, ...) is left alone for the rest of the run: nothing is bypassed. A PDF is kept
only when its first pages name an annual report or consolidated financial statements of the target year (and no other
year in the title) and it is long enough to hold the statements. Findings go to data/ir_sources_discovered.json (data
volume), which app.ingest_ir merges into the DE index list; misses are remembered so a company is asked again after
RETRY_AFTER_DAYS (RETRY_HISTORY_DAYS when only earlier years are missing).
"""
from __future__ import annotations

import gzip
import html as htmllib
import io
import json
import re
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

from app import ingest_ir as ir
from app import robots

ROOT = Path(__file__).resolve().parent.parent
CURATED = ROOT / "app" / "ir_sources_de_index.json"
DISCOVERED = ROOT / "data" / "ir_sources_discovered.json"
DE_INDICES = ("DAX", "MDAX", "SDAX", "TECDAX")
OTHERS_PER_RUN = 10         # companies in no index per run: their new reports also need text search work (about 3 CPU minutes a report)
HISTORY_YEARS = 5           # the latest due year and the four before it
ESEF_YEARS = 2              # ESEF reports looked for: the latest due year and the one before
RETRY_AFTER_DAYS = 6        # a missing latest report is looked for again after this
# Raise when the search itself improves: misses recorded by an older search are retried at once instead of
# waiting out the retry interval (2026-12-01: fixes found Aumovio, Schaeffler, AUTO1 … but the misses of the
# morning run kept them out for 6 days).
DISCOVERY_VERSION = 6  # 4: complete reports in English for FULL_REPORT_INDICES; 5: Internet Archive (2026-12-13); 6: sibling files (2026-12-14)
RETRY_HISTORY_DAYS = 30     # missing earlier years only: monthly
WEBSITES_TTL_DAYS = 30      # Wikidata P856 values are read again after this
MIN_PAGES = 4               # Merck and Symrise publish the consolidated statements as a short PDF of their own
# Text research (DAX DIGITAL MONITOR panel) needs the whole report, management report included, the same language
# every year. For the members of these indices a year counts as known only with a complete report (an ESEF or 20-F
# filing, or a PDF of at least FULL_MIN_PAGES pages) in English; a German or short one is kept and the search goes on
# for the complete English edition. Value: how many fiscal years back (instead of HISTORY_YEARS).
FULL_REPORT_INDICES = {"DAX": 7}
FULL_MIN_PAGES = 100        # a statements part (BASF cfs-…-gb23.pdf: 15 pages) is shorter, a whole DAX report is 150+
# Internet Archive (last step): reports that issuers no longer link (BASF entire-basf-gb21.pdf) are often archived. The CDX
# index of web.archive.org is asked per known report host for PDF captures (status 200) whose URL names a wanted year; a
# candidate is the raw archived file (…/web/<timestamp>id_/<original>) and is judged like any other report.
WAYBACK_CDX = "https://web.archive.org/cdx/search/cdx"
WAYBACK_HOSTS = 4           # report hosts asked per company
WAYBACK_LIMIT = 20000       # CDX rows per host (filtered here: a regex filter makes the CDX server time out on large hosts)
WAYBACK_TRIES = 5           # 503/504 answers are frequent; retried after WAYBACK_WAIT_S, doubling
WAYBACK_WAIT_S = 20
WAYBACK_TIMEOUT_S = 180
WAYBACK_PER_YEAR = 6        # largest archived files per wanted year checked: whole reports are the largest PDFs of a year
DE_WORDS = frozenset("und der die das nicht mit für von den dem des sich auf ist wird werden wurde".split())
EN_WORDS = frozenset("and the of with not for from to is are was were this which by".split())
PAGES_PER_HOST = 12
PAGES_PER_COMPANY = 45
CHECKS_PER_YEAR = 6         # candidate PDFs downloaded per wanted year
SITEMAPS_PER_HOST = 8
HTML_MAX_BYTES = 8 * 1024 * 1024
FETCH_MAX_S = 300           # whole-download limit (httpx's timeout is per read)
PDF_PARSE_MAX_S = 90        # text of a PDF's first pages; pdfminer can loop for hours on a malformed file
SLOW_HOST_STRIKES = 3       # timeouts and trickling downloads after which a host is left alone for the run
STOP_GRACE_S = 120          # after the run's deadline: time the running companies get to wind down and save
SITEMAP_MAX_BYTES = 40 * 1024 * 1024
REPORT_SUBDOMAINS = ("reports", "report", "annualreport", "geschaeftsbericht", "bericht", "berichte", "ir", "investors",
                     "investor", "investor-relations", "corporate", "group")
# AGM service providers that publish the general-meeting documents of many issuers (the annual report is one of them)
AGM_PORTALS = ("https://www.hauptversammlung.de/",)  # DSW, Deutsche Schutzvereinigung für Wertpapierbesitz
SECOND_LEVEL = {"co.uk", "com.au", "co.jp", "com.br", "co.at", "or.at", "co.za", "com.cn", "com.tr", "co.kr"}
GENERIC_SECOND = {"com", "co", "org", "net", "or", "ac", "gov", "edu", "ne", "gob"}  # com.mx, co.in, org.uk, ...

AR_RX = re.compile(r"annual[\s_-]*report|gesch(?:ä|ae)ftsbericht|integrated[\s_-]*(?:annual[\s_-]*)?report|integrierter[\s_-]*"
                   r"(?:gesch(?:ä|ae)fts)?bericht|konzernabschluss|consolidated[\s_-]*financial[\s_-]*statements|"
                   r"jahresfinanzbericht|annual[\s_-]*financial[\s_-]*report|group[\s_-]*report|konzernbericht|"
                   r"financial[\s_-]*statements|universal[\s_-]*registration[\s_-]*document|"
                   r"(?<![a-z])(?:gb|ar|asr)[\s_-]?(?:20)?\d{2}(?![0-9])", re.I)
# combined reports name sustainability in their title; they are annual reports all the same
COMBINED_RX = re.compile(r"annual[\s_-]*and[\s_-]*sustainability[\s_-]*report|gesch(?:ä|ae)fts[\s_-]*und[\s_-]*"
                         r"nachhaltigkeitsbericht", re.I)
SINGLE_ENTITY_RX = re.compile(r"jahresabschluss|annual financial statements of|financial statements of the parent", re.I)
GROUP_RX = re.compile(r"konzern|consolidated|group|gruppe", re.I)
# reference sites that Wikidata lists as "official website" now and then
NOT_COMPANY_SITES = {"wikipedia.org", "wikimedia.org", "wikidata.org", "iotafinance.com", "linkedin.com", "facebook.com",
                     "twitter.com", "x.com", "instagram.com", "youtube.com", "bloomberg.com", "reuters.com"}
NOT_AR_RX = re.compile(r"sustainab|nachhaltig|non[\s_-]*financial|nichtfinanz|remunerat|verg(?:ü|ue)tung|compensation|"
                       r"quarter|quartal|half[\s_-]*year|halbjahr|interim|zwischenbericht|(?<![a-z])q[1-4](?![a-z])|"
                       r"(?<![a-z])h1(?![a-z])|presentation|pr(?:ä|ae)sentation|invitation|einladung|agenda|tagesordnung|"
                       r"factbook|fact[\s_-]*sheet|(?<![a-z])esg(?![a-z])|governance|entsprechenserkl|declaration|voting|"
                       r"abstimmung|kurzbericht|highlights|shareholder[\s_-]*letter|aktion(?:ä|ae)rsbrief|press|"
                       r"einzelabschluss|stand[\s_-]*alone|(?<!konzern)jahresabschluss(?![\w-]*konzern)|(?<![a-z])hgb(?![a-z])|ja\d{2}|"
                       r"gegenantr|(?<![a-z])to\d{2}(?![0-9])|ergebnisse\d{2}|result\d{2}|"
                       r"tax[\s_-]*(?:transparency|report)|steuerbericht|green[\s_-]*bond|prospectus|prospekt|"
                       r"weitere[\s_-]*informationen|further[\s_-]*information|additional[\s_-]*information|"
                       r"an[\s_-]*unsere[\s_-]*aktion|to[\s_-]*our[\s_-]*shareholders|brief[\s_-]*an|letter[\s_-]*to", re.I)
IR_LINK_RX = re.compile(r"investor|investoren|(?<![a-z])ir(?![a-z])|aktion(?:ä|ae)r|shareholder", re.I)
REPORT_PAGE_RX = re.compile(r"report|bericht|publication|publikation|download|financial|finanz|results|ergebnisse|archiv",
                            re.I)
SKIP_RX = re.compile(r"karriere|career|(?<![a-z])jobs?(?![a-z])|login|anmelden|warenkorb|(?<![a-z])cart(?![a-z])|"
                     r"datenschutz|privacy|impressum|imprint|cookie|kontakt|contact|newsletter|"
                     r"\.(?:jpe?g|png|gif|svg|webp|zip|mp4|mov|css|js|ics|vcf|xlsx?|docx?|pptx?)(?:$|\?)|"
                     r"^(?:mailto|tel|javascript):", re.I)
TITLE_YEAR_RX = re.compile(
    r"(?:annual[\s_-]*report|gesch(?:ä|ae)ftsbericht|integrated[\s_-]*report|integrierter[\s_-]*bericht|"
    r"konzernabschluss|consolidated[\s_-]*financial[\s_-]*statements|jahresfinanzbericht|annual[\s_-]*financial[\s_-]*"
    r"report|group[\s_-]*report|konzernbericht)\W{0,12}(?:(?:fiscal[\s_-]*year|financial[\s_-]*year|"
    r"gesch(?:ä|ae)ftsjahr|fy)\W{0,3})?((?:20\d\d\s*/\s*)?20\d\d)", re.I)
MONTHS = {"january": 1, "januar": 1, "february": 2, "februar": 2, "march": 3, "märz": 3, "maerz": 3, "april": 4,
          "may": 5, "mai": 5, "june": 6, "juni": 6, "july": 7, "juli": 7, "august": 8, "september": 9, "october": 10,
          "oktober": 10, "november": 11, "december": 12, "dezember": 12}
LEGAL_WORDS = {"ag", "se", "kgaa", "co", "gmbh", "nv", "sa", "plc", "inc", "ltd", "aktiengesellschaft",
               "kommanditgesellschaft", "auf", "aktien", "und", "the", "in", "vz", "inh", "on", "aohv"}


# ───────────────────────── sources ─────────────────────────

def load_json(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def merged_documents() -> list[dict]:
    """Curated documents plus discovered ones (by URL, curated first)."""
    docs = list(load_json(CURATED).get("documents", []))
    seen = {d["document_url"] for d in docs}
    for d in load_json(DISCOVERED).get("documents", []):
        if d["document_url"] not in seen:
            docs.append(d)
            seen.add(d["document_url"])
    return docs


# ───────────────────────── pure helpers ─────────────────────────

def year_variants(url: str, year: int, target: int) -> list[str]:
    """A report URL of one year with the year moved to another: full years, two-digit years next to letters or
    separators, year pairs (2024-2025 -> 2025-2026)."""
    d = target - year
    yy, tt = f"{year % 100:02d}", f"{target % 100:02d}"
    pair = None
    if str(year - 1) in url:
        pair = re.sub(r"20\d\d", lambda m: str(int(m.group(0)) + d) if int(m.group(0)) in (year - 1, year) else m.group(0), url)
    full = url.replace(str(year), str(target))
    short = re.sub(rf"(?<=[A-Za-z_\-/.]){yy}(?=[_\-./A-Za-z]|$)", tt, full)
    out = [u for u in (pair, short, full) if u and u != url]
    return list(dict.fromkeys(out))


# Report sites built on the same publishing system keep their files side by side: the whole report beside its sections
# (bericht.basf.com/2021/de/_assets/downloads/cfs-financial-statements-basf-gb21.pdf -> entire-basf-gb21.pdf) and an
# English and a German edition (report.telekom.com/annual-report-2024/.../entire-dtag-ar24.pdf ->
# bericht.telekom.com/geschaeftsbericht-2024/.../entire-dtag-gb24.pdf). Older years are often only in one edition.
LANG_SWAP = {"annual-report": "geschaeftsbericht", "geschaeftsbericht": "annual-report", "//report.": "//bericht.",
             "//bericht.": "//report.", "/en/": "/de/", "/de/": "/en/"}
LANG_SWAP_RX = re.compile("|".join(re.escape(k) for k in LANG_SWAP))
CODE_SWAP_RX = re.compile(r"(?<=[-_])(gb|ar|GB|AR)(?=[-_]?\d{2}\.pdf$)")
CODE_SWAP = {"gb": "ar", "ar": "gb", "GB": "AR", "AR": "GB"}
WHOLE_TOKEN_RX = re.compile(r"([A-Za-z0-9]+[-_](?:gb|ar)[-_]?\d{2})\.pdf$", re.I)


def sibling_variants(url: str) -> list[str]:
    """Files beside a known report file: the whole report next to a section file, and the other language edition."""
    url = url.split("?")[0]
    if "/" not in url:
        return []
    base, name = url.rsplit("/", 1)
    out = []
    if section_file(url):
        m = WHOLE_TOKEN_RX.search(name)
        if m:
            out.append(f"{base}/entire-{m.group(1)}.pdf")
    for u in [url] + out:
        v = LANG_SWAP_RX.sub(lambda m: LANG_SWAP[m.group(0)], u)
        v = CODE_SWAP_RX.sub(lambda m: CODE_SWAP[m.group(1)], v)
        if v != u:
            out.append(v)
    return [u for u in dict.fromkeys(out) if u != url]


def _years_in(s: str) -> set[int]:
    """Years a link names: full years and the two-digit forms of report file names (gb25, ar25, _25_)."""
    ys = {int(y) for y in re.findall(r"(?<![0-9])(20[0-3]\d)(?![0-9])", s)}
    ys |= {2000 + int(y) for y in re.findall(r"(?<![a-z0-9])(?:gb|ar|jfb|fy)[\s_-]?(\d{2})(?![0-9])", s.lower())}  # Symrise_GB24.pdf
    return ys


def _file_years(name: str) -> set[int]:
    """Years in a file name, also as a lone two-digit token between separators (Annual Report_Zalando SE_22_EN.pdf);
    00-11 are left out, they are version and page numbers far more often than years."""
    return _years_in(name) | {2000 + int(y) for y in re.findall(r"(?<=[\s_-])(\d{2})(?=[\s_.-])", name) if int(y) >= 12}


def other_document(t: str) -> bool:
    """The text names another document type (sustainability, interim, remuneration, ...)."""
    return NOT_AR_RX.search(COMBINED_RX.sub(" annual report ", t)) is not None


def link_score(text: str, target: int) -> int:
    """How much a link (anchor text + URL) looks like the annual report of the target year; <= 0 means no.
    The file name and the anchor text decide the year; the directories only when those name none."""
    t = urllib.parse.unquote(text).lower()
    if not (AR_RX.search(t) or COMBINED_RX.search(t)) or other_document(t):
        return 0
    s = 2
    url = next((w for w in reversed(t.split()) if "/" in w), "")
    name_part = t.replace(url, " ") + " " + url.rstrip("/").rsplit("/", 1)[-1]
    named = _file_years(name_part) or _years_in(t)
    if named:
        if target not in named:
            return 0  # another year's report
        s += 3
    if AR_RX.search(name_part) or COMBINED_RX.search(name_part):
        s += 2  # the anchor or the file name names the report, not only a directory (/annual-reports/list-of-...)
    if re.search(r"annual report|gesch(?:ä|ae)ftsbericht|integrated", t):
        s += 1
    if GROUP_RX.search(t):
        s += 1  # the group's report rather than the parent company's
    if re.search(r"entire|gesamt|full|complete|vollst(?:ä|ae)ndig|konzernabschluss|consolidated", t):
        s += 1  # the whole report or its statements part, not another chapter of a report split into files
    if re.search(r"(?<![a-z])en(?:g|glish)?(?![a-z])|englisch", t):
        s += 1  # the English edition parses like the rest of the corpus
    return s


def whole_bonus(text: str) -> int:
    """Ranking bonus for complete-report years: the whole report before its statements part, English before German."""
    t = urllib.parse.unquote(text).lower()
    b = 0
    if re.search(r"entire|gesamt|full[\s_-]*report|complete|vollst(?:ä|ae)ndig|annual[\s_-]*report|gesch(?:ä|ae)ftsbericht|"
                 r"integrated|(?<![a-z])(?:gb|ar)[\s_-]?(?:20)?\d{2}(?![0-9])", t):
        b += 2
    if re.search(r"konzernabschluss|financial[\s_-]*statements|(?<![a-z])cfs(?![a-z])|jahresfinanzbericht", t):
        b -= 3
    if re.search(r"(?<![a-z])en(?:g|glish)?(?![a-z])|englisch|/en/", t):
        b += 2
    elif re.search(r"(?<![a-z])de(?:utsch)?(?![a-z])|/de/|gesch(?:ä|ae)ftsbericht", t):
        b -= 1
    return b


def cdx_rows(text: str) -> list[tuple[str, str, int]]:
    """(original URL, timestamp, archived size) of CDX lines 'original timestamp statuscode length', PDFs with status 200."""
    out = []
    for line in text.splitlines():
        p = line.split()
        if len(p) >= 3 and p[2] == "200" and p[1].isdigit() and ".pdf" in p[0].lower():
            out.append((p[0], p[1], int(p[3]) if len(p) > 3 and p[3].isdigit() else 0))
    return out


def archived(original: str, timestamp: str) -> str:
    """URL of the raw archived file (id_ = without the Wayback toolbar)."""
    return f"https://web.archive.org/web/{timestamp}id_/{original}"


def wayback_hosts(urls: list[str], domains: set[str]) -> list[str]:
    """Report hosts of a company, most frequent first: hosts of its known report URLs, then www. of its domains.
    AGM portals and the archive itself are left out (they serve many issuers)."""
    skip = {registrable(urllib.parse.urlsplit(p).netloc) for p in AGM_PORTALS} | {"archive.org"}
    c = Counter(urllib.parse.urlsplit(u).netloc.lower().split(":")[0] for u in urls if u.startswith("http"))
    hosts = [h for h, _ in c.most_common() if h and registrable(h) not in skip]
    for d in sorted(domains):
        if registrable(d) in skip:
            continue
        h = d if d.startswith("www.") else f"www.{d}"
        if h not in hosts:
            hosts.append(h)
    return hosts


def is_pdf_href(href: str) -> bool:
    return re.search(r"\.pdf(?:$|[?#/;])", href, re.I) is not None


def extract_links(html: str, base_url: str) -> tuple[list[tuple[str, str]], list[tuple[str, str]], str | None]:
    """(PDF links, other links, meta-refresh target) of a page; each link as (absolute URL, anchor text)."""
    soup = BeautifulSoup(html, "lxml")
    base = soup.find("base", href=True)
    base_url = urllib.parse.urljoin(base_url, base["href"]) if base else base_url
    pdfs, pages = [], []
    for a in soup.find_all("a", href=True):
        raw = a["href"].strip()
        if not raw or raw.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        href = re.sub(r"[?&]page=\d+$", "", urllib.parse.urljoin(base_url, raw).split("#")[0])  # deep links into a PDF
        if not href.startswith(("http://", "https://")):
            continue
        text = " ".join(x for x in (a.get_text(" ", strip=True), a.get("title"), a.get("aria-label")) if x)[:300]
        if is_pdf_href(href) or (a.get("type") or "").lower() == "application/pdf":
            pdfs.append((href, text))
        else:
            pages.append((href, text))
    refresh = None
    m = soup.find("meta", attrs={"http-equiv": re.compile("refresh", re.I)})
    if m and (mm := re.search(r"url\s*=\s*['\"]?([^'\";]+)", m.get("content", ""), re.I)):
        refresh = urllib.parse.urljoin(base_url, mm.group(1).strip())
    return list(dict.fromkeys(pdfs)), list(dict.fromkeys(pages)), refresh


def pdf_links(html: str, base_url: str, target: int) -> tuple[list[tuple[int, str]], list[str]]:
    """(scored PDF links, report-like pages on the same host) of one page."""
    host = urllib.parse.urlsplit(base_url).netloc
    pdfs, pages, _ = extract_links(html, base_url)
    scored = [(link_score(f"{t} {u}", target), u) for u, t in pdfs]
    same = [u for u, t in pages if urllib.parse.urlsplit(u).netloc == host and u != base_url
            and REPORT_PAGE_RX.search(f"{t} {u}")]
    return sorted({x for x in scored if x[0] > 0}, reverse=True), list(dict.fromkeys(same))


LEI_RX = re.compile(r"(?<![0-9A-Z])[0-9A-Z]{18}[0-9]{2}(?![0-9A-Z])")


def is_esef_href(url: str, text: str = "", lei: str | None = None) -> bool:
    """A link to an ESEF report: a ZIP package or an inline-XBRL file (.xhtml/.xbrl/.html) that names ESEF/XBRL,
    a LEI (ESEF file names start with it) or carries a reporting date (lei-2025-12-31-de.zip)."""
    path = urllib.parse.unquote(urllib.parse.urlsplit(url).path)
    if not re.search(r"\.(?:zip|xhtml|xbrl|html?)$", path, re.I):
        return False
    t = f"{path} {text}"
    signs = (re.search(r"esef|xbrl|ixbrl", t, re.I) or LEI_RX.search(path.upper())
             or (lei and lei.upper() in path.upper()) or re.search(r"20\d\d-\d\d-\d\d", path))
    if not signs:
        return False
    if re.search(r"\.html?$", path, re.I):  # ordinary pages: only when they say so or carry the company's LEI
        return re.search(r"esef|xbrl", t, re.I) is not None or bool(lei and lei.upper() in path.upper())
    return True


def esef_score(url: str, text: str, target: int, lei: str | None = None) -> int:
    """How much an ESEF link looks like the target year's report; 0 = another year or nothing."""
    t = urllib.parse.unquote(f"{text} {url}").lower()
    years = {int(y) for y in re.findall(r"(?<![0-9])(20[0-3]\d)(?![0-9])", t)}
    if years and target not in years:
        return 0
    if re.search(r"(?<![a-z])q[1-4](?![a-z])|half|halbjahr|interim|zwischen|-06-30", t):
        return 0
    s = 1 + 2 * (target in years) + 2 * bool(lei and lei.lower() in t) + (".zip" in t)
    if re.search(r"(?<![a-z])ka(?![a-z])|konzern|consolidated|group", t):
        s += 1
    if re.search(r"(?<![a-z])ja(?![a-z])|jahresabschluss|einzelabschluss|separate", t):
        s -= 2  # the parent company's own (HGB) statements
    return max(s, 0)


def esef_facts(xhtml: str) -> tuple[str | None, set[str]]:
    """(latest period end, LEIs) of an inline-XBRL report: the end of the current period is the latest
    endDate/instant of its contexts; the LEIs are the context identifiers in the ISO 17442 scheme."""
    dates = re.findall(r"<(?:xbrli:)?(?:endDate|instant)>\s*(\d{4}-\d{2}-\d{2})\s*<", xhtml)
    leis = set(re.findall(r"17442[^>]*>\s*([0-9A-Z]{20})\s*<", xhtml))
    return (max(dates) if dates else None), leis


def page_priority(url: str, text: str, years: list[int]) -> int:
    """How promising a link to an HTML page is for finding annual reports; 0 = do not follow."""
    t = urllib.parse.unquote(f"{url} {text}").lower()
    if SKIP_RX.search(t) or SKIP_RX.search(url):
        return 0
    s = 0
    if (AR_RX.search(t) or COMBINED_RX.search(t)) and not other_document(t):
        s += 5
    if IR_LINK_RX.search(t):
        s += 3
    if REPORT_PAGE_RX.search(t):
        s += 2
    if s and any(str(y) in t for y in years):
        s += 2
    return s


def registrable(host: str) -> str:
    """example.com for www.reports.example.com (a few two-label public suffixes known)."""
    labels = host.lower().split(":")[0].strip(".").split(".")
    second_level = ".".join(labels[-2:]) in SECOND_LEVEL or (len(labels[-1]) == 2 and labels[-2] in GENERIC_SECOND)
    n = 3 if len(labels) >= 3 and second_level else 2
    return ".".join(labels[-n:])


def due(target: int, period_end: str | None, today: date) -> bool:
    """A report is due 60 days after the fiscal year end of the target year."""
    mmdd = (period_end or f"{target}-12-31")[5:10]
    try:
        end = date(target, int(mmdd[:2]), int(mmdd[3:5]))
    except ValueError:
        end = date(target, 12, 31)
    return today >= end + timedelta(days=60)


def wanted_years(known: set[int], period_end: str | None, today: date, history: int = HISTORY_YEARS) -> list[int]:
    """Latest due fiscal year first, then the years before it, without those already known."""
    latest = today.year
    while not due(latest, period_end and f"{latest}{period_end[4:]}", today):
        latest -= 1
    return [y for y in range(latest, latest - history, -1) if y not in known]


def retry_due(miss: dict | None, wanted: list[int], today: date) -> bool:
    """Whether a company that was searched before is searched again today."""
    if not miss or not wanted:
        return bool(wanted)
    if miss.get("version", 0) < DISCOVERY_VERSION:
        return True  # recorded by an older search
    try:
        tried = date.fromisoformat(miss.get("tried", ""))
    except ValueError:
        return True
    if max(wanted) > max(miss.get("years") or [0]):
        return True  # a new year became due
    days = RETRY_AFTER_DAYS if max(wanted) == wanted_years(set(), None, today, 1)[0] else RETRY_HISTORY_DAYS
    return today - tried >= timedelta(days=days)


def should_search(miss: dict | None, wanted: list[int], today: date, forced: bool = False) -> bool:
    """Whether a company is searched in this run: companies named with --lei whenever a year is wanted (the retry
    interval is for the scheduled runs), the others when retry_due."""
    return bool(wanted) if forced else retry_due(miss, wanted, today)


def text_language(text: str) -> str | None:
    """'de' or 'en' by the commonest function words of a text, None when it has too few of them to tell."""
    words = re.findall(r"[a-zäöüß]+", text.lower())
    de = sum(w in DE_WORDS for w in words)
    en = sum(w in EN_WORDS for w in words)
    if de + en < 20:
        return None
    return "de" if de > en else "en"


def full_history(c: dict) -> int | None:
    """Years of complete English reports wanted for a company (FULL_REPORT_INDICES), None for the usual rules."""
    return FULL_REPORT_INDICES.get((c.get("index") or "").upper())


# sections of report microsites (BASF, EMD/Merck, Beiersdorf: <section>-<company>-gb21.pdf) are long but not the report
SECTION_RX = re.compile(r"(?:^|[/_-])(?:nt|nts|notes|anhang|fs|cfs|mgr|sgm|cgv|ovw|frc|atr|gby|grp|sha|10y|ten-year|"
                        r"financial-statements|konzernabschluss|lagebericht|management-report)(?=[-_.])", re.I)


def section_file(url: str) -> bool:
    """The file name marks a section of a report split into files (nt-notes-emd-ar21.pdf, cfs-…-basf-gb23.pdf)."""
    return SECTION_RX.search(url.split("?")[0].rsplit("/", 1)[-1]) is not None


def year_fits(url: str, head: str, year: int) -> bool:
    """A report is of the target year: its file name names that year, or – when the name names none – the year is
    (one of) the most named in its first pages. A 2022 report whose five-year overview names 2019 is not one of 2019."""
    named = _file_years(url.split("?")[0].rsplit("/", 1)[-1])
    if named:
        return year in named
    c = Counter(int(v) for v in re.findall(r"(?<![0-9])(20[1-3][0-9])(?![0-9])", head))
    return not c or c.get(year, 0) == max(c.values())


def report_rank(pages: int, head: str, url: str = "") -> tuple[bool, bool]:
    """(complete, English) of a PDF that passed judge(): the higher, the better for text research."""
    return pages >= FULL_MIN_PAGES and not section_file(url), text_language(head) == "en"


def meets(floor: str | None, rank: tuple[bool, bool]) -> bool:
    """Whether a report is good enough to end the search for its year. floor: None (the usual rule: any report),
    else the complete English report is wanted and the floor says what is known of the year: 'any' (nothing: every
    report is a fallback), 'full' (a short one: a complete German one is a fallback), 'en_full' (a complete German one:
    no fallback)."""
    return floor is None or rank == (True, True)


def title_year(head: str) -> int | None:
    """The fiscal year a report's title names (the end year of 2024/2025), None if no title names one."""
    m = TITLE_YEAR_RX.search(head)
    return int(m.group(1)[-4:]) if m else None


def judge(pages: int, head: str, target: int) -> str | None:
    """None if a PDF's page count and first pages fit the target year's annual report, else the reason."""
    if pages < MIN_PAGES:
        return f"{pages} pages (< {MIN_PAGES})"
    first = " ".join(head.split()[:120])
    if not (AR_RX.search(head) or COMBINED_RX.search(head)):
        return "no annual-report title in the first pages"
    if other_document(first) and not (AR_RX.search(first) or COMBINED_RX.search(first)):
        return "first page names another document type"
    if SINGLE_ENTITY_RX.search(first) and not GROUP_RX.search(head):
        return "the parent company's own financial statements, not the group's"
    ty = title_year(head)
    if ty is not None and ty != target:
        return f"the title names {ty}"
    if str(target) not in head:
        return f"{target} not named in the first pages"
    return None


def drop_unfilable(disc: dict) -> int:
    """Remove discovered documents and misses recorded without a LEI. They cannot be filed (app.ingest_ir stores reports
    by LEI), an older run wrote some under another company's name (SAF-HOLLAND reports as "Douglas Group AG"), and their
    URLs would keep the reports from being recorded for the company once it has a LEI (record() skips known URLs).
    Returns the number of documents removed."""
    docs = disc.get("documents", [])
    disc["documents"] = [d for d in docs if d.get("lei")]
    for k in (None, "null", "None", ""):
        disc.get("misses", {}).pop(k, None)
    return len(docs) - len(disc["documents"])


def other_wanted_year(head: tuple[int, str], target: int, years: list[int], found: dict) -> int | None:
    """The wanted year, not yet found, that a PDF checked for another year is the report of: its title names that year
    and it passes judge() for it."""
    ty = title_year(head[1])
    if ty is None or ty == target or ty not in years or ty in found or judge(head[0], head[1], ty):
        return None
    return ty


def period_end_in(head: str, target: int) -> str | None:
    """The fiscal year end of the target year as the first pages state it (31 December, 30 September, ...)."""
    found: Counter = Counter()
    t = head.lower()
    names = "|".join(MONTHS)
    for d, mo in re.findall(rf"(?<![0-9])(\d{{1,2}})\.?\s+({names})\s+{target}(?![0-9])", t):
        found[(MONTHS[mo], int(d))] += 1
    for mo, d in re.findall(rf"({names})\s+(\d{{1,2}}),?\s+{target}(?![0-9])", t):
        found[(MONTHS[mo], int(d))] += 1
    for d, mo in re.findall(rf"(?<![0-9])(\d{{2}})\.(\d{{2}})\.{target}(?![0-9])", t):
        found[(int(mo), int(d))] += 1
    month_ends = {(m, d): n for (m, d), n in found.items()
                  if 1 <= m <= 12 and d == (date(target + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day}
    if not month_ends:
        return None
    m, d = max(month_ends, key=lambda k: (month_ends[k], k == (12, 31)))
    return f"{target}-{m:02d}-{d:02d}"


def fold(s: str) -> str:
    s = s.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("é", "e"), ("è", "e"), ("&", " ")):
        s = s.replace(a, b)
    s = re.sub(r"(?<=[a-z])\.(?=[a-z])", "", s)  # E.ON -> eon
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def name_core(name: str) -> tuple[str, ...]:
    """Words of a company name without legal-form words (and slug numbering): E.ON SE -> ('eon',)."""
    return tuple(w for w in fold(name).split() if w not in LEGAL_WORDS and not w.isdigit())


def wkn_of(isin: str | None) -> str | None:
    """German ISINs contain the WKN: DE000ENAG999 -> ENAG99."""
    return isin[5:11].upper() if isin and len(isin) == 12 and isin.upper().startswith("DE") else None


def portal_pages(locs: list[str], names: list[str], exact_only: bool = False) -> list[str]:
    """Portal pages (sitemap URLs) whose last path segment is the company's name: exact name matches when there are
    any, else names that start with the company's name or that the company's name starts with."""
    cores = {name_core(n) for n in names if n} - {()}
    exact, prefix = [], []
    for u in locs:
        seg = urllib.parse.urlsplit(u).path.rstrip("/").rsplit("/", 1)[-1]
        seg = re.sub(r"\.html?$", "", seg)
        core = name_core(seg.replace("-", " "))
        if not core:
            continue
        if core in cores:
            exact.append(u)
        elif any(len(c) >= 2 and (core[:len(c)] == c or c[:len(core)] == core) for c in cores):
            prefix.append(u)  # AUTO1 Group SE: auto1-ag; only used with the WKN check (agm_portals)
    return exact if exact_only else (exact or prefix)


def wkn_norm(w: str) -> str:
    """WKNs use neither I nor O (they would read as 1 and 0); portals mistype them now and then (AUMOV1 for AUM0V1)."""
    return w.strip().upper().replace("O", "0").replace("I", "1")


def wkn_matches(page_wkn: str, wkns: set[str], exact_name: bool) -> bool:
    """Whether the WKN an AGM portal page shows is the company's: one of its share classes (ordinary, preference,
    old and new lines), or - on a page with the company's exact name - a number of the same six-digit block
    (608343 next to 608340: the numeric WKNs of an issuer's share classes were given out in blocks)."""
    p = wkn_norm(page_wkn)
    ws = {wkn_norm(w) for w in wkns if w}
    if p in ws:
        return True
    return exact_name and p.isdigit() and any(w.isdigit() and w[:5] == p[:5] for w in ws)


def name_in_text(text: str, names: list[str]) -> bool:
    """Whether a text names the company: all words of one of its names (without legal-form words) in a row."""
    t = f" {fold(text)} "
    return any(f" {' '.join(core)} " in t for core in {name_core(n) for n in names if n} - {()})


def wikidata_websites(html: str) -> list[str]:
    """All official websites (P856) on a Wikidata item page."""
    i = html.find('id="P856"')
    if i < 0:
        return []
    m = re.compile(r'class="wikibase-statementgroupview(?:"| listview)').search(html, i + 10)  # the next property
    part = html[i:m.start() if m else i + 50000]
    urls = re.findall(r'<a[^>]+class="[^"]*external[^"]*"[^>]+href="([^"]+)"', part)
    urls += re.findall(r'<a[^>]+href="([^"]+)"[^>]+class="[^"]*external[^"]*"', part)
    return list(dict.fromkeys(htmllib.unescape(u) for u in urls if u.startswith("http")))


def challenged(status: int, headers: dict, body: bytes) -> bool:
    """A bot-protection answer (Cloudflare, Akamai, Imperva, DataDome, PerimeterX, ...): the host stays a gap.
    Imperva answers its challenge with HTTP 200 and a short page that loads /_Incapsula_Resource."""
    if b"_incapsula_resource" in body[:30000].lower():
        return True
    if status not in (401, 403, 405, 429, 503):
        return False
    h = {k.lower(): str(v).lower() for k, v in headers.items()}
    if "cf-mitigated" in h or "x-datadome" in h or "x-iinfo" in h:
        return True
    server = h.get("server", "")
    if server.startswith("cloudflare") or "akamai" in server:
        return True
    b = body[:30000].decode("latin-1").lower()
    return any(s in b for s in ("just a moment", "cf-chl", "challenge-platform", "captcha", "_incapsula_", "datadome",
                                "px-captcha", "errors.edgesuite.net", "reference&#32;&#35;"))


# ───────────────────────── network ─────────────────────────

@dataclass
class Resp:
    url: str
    status: int
    ctype: str
    body: bytes

    def text(self) -> str:
        m = re.search(r"charset=([\w-]+)", self.ctype)
        enc = m.group(1) if m else "utf-8"
        try:
            return self.body.decode(enc, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")


_lock = threading.Lock()
_host_locks: dict[str, threading.Lock] = {}
_next_slot: dict[str, float] = {}
BLOCKED: set[str] = set()  # hosts that answered with a bot challenge in this run
SLOW: set[str] = set()     # hosts that timed out or trickled SLOW_HOST_STRIKES times in this run
_strikes: Counter = Counter()
_ctx = threading.local()   # deadline of the company the current thread searches
_stop = threading.Event()  # the run's deadline has passed: no new requests


class TooSlow(ValueError):
    """A download that ran past FETCH_MAX_S or the company's deadline."""


def deadline_left() -> float:
    """Seconds until the current company's (or the run's) deadline; no request starts after it."""
    if _stop.is_set():
        return 0.0
    return getattr(_ctx, "deadline", float("inf")) - time.monotonic()


def strike(host: str, log=print) -> None:
    """Count a timeout or trickling download of a host; after SLOW_HOST_STRIKES it is skipped for the rest of the run."""
    with _lock:
        _strikes[host] += 1
        newly = _strikes[host] >= SLOW_HOST_STRIKES and host not in SLOW
        if newly:
            SLOW.add(host)
    if newly:
        log(f"    {host}: {SLOW_HOST_STRIKES} timeouts or trickling downloads; host left alone for this run")


def _host_lock(host: str) -> threading.Lock:
    with _lock:
        return _host_locks.setdefault(host, threading.Lock())


def allowed(url: str) -> bool:
    p = urllib.parse.urlsplit(url)
    host = p.netloc
    if p.scheme not in ("http", "https") or not host or host in BLOCKED or host in SLOW:
        return False
    with _host_lock(host):  # one robots.txt fetch per host
        try:
            return ir.robots_allows(url)
        except OSError:  # a missing intermediate certificate that could not be stored: no verified answer
            return False


def _polite(url: str) -> None:
    """At least HOST_DELAY_S (or the host's Crawl-delay) between two requests to one host, across threads."""
    p = urllib.parse.urlsplit(url)
    rtxt = ir._robots.get(f"{p.scheme}://{p.netloc}", "")
    delay = max(ir.HOST_DELAY_S, robots.crawl_delay(rtxt, ir.UA) or 0)
    with _lock:
        at = max(time.monotonic(), _next_slot.get(p.netloc, 0.0), ir._last_hit.get(p.netloc, 0.0) + delay)
        _next_slot[p.netloc] = at + delay
    time.sleep(max(0.0, at - time.monotonic()))


def fetch(url: str, *, cap: int = HTML_MAX_BYTES, peek: bool = False, log=print) -> Resp | None:
    """GET with redirects followed by hand, robots.txt checked on every hop; None when not allowed or failed.
    peek: read only the first bytes (is it a PDF?)."""
    for _ in range(6):
        p = urllib.parse.urlsplit(url)
        if deadline_left() <= 0 or p.scheme not in ("http", "https") or not p.netloc or not allowed(url):
            return None
        host = urllib.parse.urlsplit(url).netloc
        _polite(url)
        try:
            resp = _get_fresh(url, cap, peek)
        except TooSlow:
            strike(host, log)
            return None
        except httpx.ConnectError as e:
            try:
                fixed = ir._cert_error(e) and ir.fetch_missing_intermediate(urllib.parse.urlsplit(url).hostname or host)
            except OSError:  # the certificate store could not be written
                fixed = False
            if not fixed:
                return None
            try:
                resp = _get_fresh(url, cap, peek)
            except (httpx.HTTPError, ValueError):
                return None
        except httpx.TimeoutException:
            strike(host, log)
            if host in SLOW or deadline_left() <= 0:
                return None
            try:  # one more try: a slow answer is no refusal
                _polite(url)
                resp = _get_fresh(url, cap, peek)
            except (httpx.TimeoutException, TooSlow):
                strike(host, log)
                return None
            except (httpx.HTTPError, ValueError, OSError):
                return None
        except (httpx.HTTPError, ValueError, OSError):
            return None
        status, headers, body = resp
        if status in (301, 302, 303, 307, 308) and headers.get("location"):
            url = urllib.parse.urljoin(url, headers["location"])
            continue
        if challenged(status, headers, body):
            if host not in BLOCKED:
                log(f"    {host}: bot challenge (HTTP {status}); host left alone")
            BLOCKED.add(host)
            return None
        return Resp(url, status, headers.get("content-type", ""), body)
    return None


def _get_fresh(url: str, cap: int, peek: bool) -> tuple[int, dict, bytes]:
    """_get, once more on a new connection when the pooled one was closed under it. Apache closes idle keep-alive
    connections after 5 s - the same as the delay between two requests to a host - so a reused connection often
    dies before the answer ("Server disconnected without sending a response"); the server never saw that request."""
    try:
        return _get(url, cap, peek)
    except (httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError):
        return _get(url, cap, peek)


def _get(url: str, cap: int, peek: bool) -> tuple[int, dict, bytes]:
    headers = {"Range": "bytes=0-2047"} if peek else None
    with ir.client.stream("GET", url, headers=headers, follow_redirects=False, timeout=60) as r:
        hdrs = {k.lower(): v for k, v in r.headers.items()}
        if r.status_code in (301, 302, 303, 307, 308):
            return r.status_code, hdrs, b""
        if int(r.headers.get("content-length") or 0) > cap and not peek:
            raise ValueError("too large")
        buf = io.BytesIO()
        limit = time.monotonic() + max(1.0, min(FETCH_MAX_S, deadline_left()))
        for part in r.iter_bytes():
            buf.write(part)
            if time.monotonic() > limit:
                raise TooSlow("too slow")  # a trickling answer must not hold a company's search for ever
            if peek and buf.tell() >= 2048:
                break
            if buf.tell() > cap:
                raise ValueError("too large")
        return r.status_code, hdrs, buf.getvalue()


def get_html(url: str, log=print) -> Resp | None:
    r = fetch(url, log=log)
    if not r or r.status != 200:
        return None
    if "html" not in r.ctype and "xml" not in r.ctype and not r.body.lstrip()[:15].lower().startswith((b"<!doctype", b"<html")):
        return None
    return r


def is_pdf_url(url: str, log=print) -> bool:
    r = fetch(url, peek=True, log=log)
    return bool(r and r.status in (200, 206) and r.body.startswith(b"%PDF"))


_pdf_cache: dict[str, tuple[int, str] | str] = {}


def pdf_head(url: str, log=print) -> tuple[int, str] | str:
    """(page count, text of the first 4 pages) of a PDF, or why it could not be read. Cached per run."""
    if url in _pdf_cache:
        return _pdf_cache[url]
    r = fetch(url, cap=ir.MAX_BYTES, log=log)
    if not r or r.status != 200:
        out: tuple[int, str] | str = f"download failed ({r.status if r else 'not allowed or no answer'})"
    elif not r.body.startswith(b"%PDF"):
        out = "not a PDF"
    else:
        out = parse_pdf_head(r.body, min(PDF_PARSE_MAX_S, max(5.0, deadline_left())))
    _pdf_cache[url] = out
    return out


PDF_PARSER = [sys.executable, "-m", "app.pdf_probe"]


def parse_pdf_head(body: bytes, limit: float = PDF_PARSE_MAX_S, cmd: list[str] | None = None) -> tuple[int, str] | str:
    """(page count, text of the first pages) of a PDF, read in a child process (app.pdf_probe) that is killed after
    limit seconds; else why it could not be read. A thread stuck in pdfminer could never be stopped."""
    try:
        p = subprocess.run(cmd or PDF_PARSER, input=body, capture_output=True, timeout=limit, cwd=ROOT)
    except subprocess.TimeoutExpired:
        return f"unreadable (text extraction took over {limit:.0f} s)"
    except OSError as e:
        return f"unreadable ({e.__class__.__name__})"
    try:
        out = json.loads(p.stdout.decode("utf-8", errors="replace"))
    except ValueError:
        return f"unreadable (parser exit {p.returncode})"
    if not isinstance(out, dict) or "error" in out or "pages" not in out:
        return f"unreadable ({out.get('error') if isinstance(out, dict) else 'no answer'})"
    return int(out["pages"]), str(out.get("text") or "")


_esef_cache: dict[str, tuple[str | None, set[str], str] | str] = {}


def esef_head(url: str, log=print) -> tuple[str | None, set[str], str] | str:
    """(period end, LEIs, format) of an ESEF package or inline-XBRL file, or why it could not be read. Cached."""
    if url in _esef_cache:
        return _esef_cache[url]
    r = fetch(url, cap=ir.MAX_BYTES, log=log)
    out: tuple[str | None, set[str], str] | str
    if not r or r.status != 200:
        out = f"download failed ({r.status if r else 'not allowed or no answer'})"
    elif r.body[:2] == b"PK":
        try:
            _, xhtml = ir.main_xhtml_from_zip(r.body)
            out = (*esef_facts(xhtml.decode("utf-8", errors="replace")), "esef_zip")
        except Exception as e:  # not an ESEF package, or one the guards refuse
            out = f"no ESEF package ({e.__class__.__name__}: {e})"
    else:
        text = r.body.decode("utf-8", errors="replace")
        out = (*esef_facts(text), "xhtml") if re.search(r"<ix:(?:header|nonfraction)", text, re.I) else "no inline XBRL"
    _esef_cache[url] = out
    return out


def judge_esef(head: tuple[str | None, set[str], str] | str, target: int, lei: str | None) -> str | None:
    """None if an ESEF file is the target year's report of this company, else the reason."""
    if isinstance(head, str):
        return head
    end, leis, _ = head
    if not end:
        return "no reporting period in the contexts"
    if int(end[:4]) != target:
        return f"the reporting period ends {end}"
    if lei and leis and lei.upper() not in leis:
        return f"another entity ({', '.join(sorted(leis))})"
    return None


def check_pdf(url: str, target: int, log=print) -> str | None:
    """None if the URL is the target year's annual report, else the reason."""
    h = pdf_head(url, log)
    return h if isinstance(h, str) else judge(h[0], h[1], target)


def sitemap_locs(url: str, log=print) -> tuple[list[str], list[str]]:
    """(child sitemaps, page/file URLs) of one sitemap (gzip or plain)."""
    r = fetch(url, cap=SITEMAP_MAX_BYTES, log=log)
    if not r or r.status != 200:
        return [], []
    body = r.body
    if body[:2] == b"\x1f\x8b":
        try:
            body = gzip.decompress(body)[:SITEMAP_MAX_BYTES]
        except OSError:
            return [], []
    xml = body.decode("utf-8", errors="replace")
    # a loc that holds two URLs run together (seen in a report site's sitemap) counts as the last one
    locs = [urllib.parse.urljoin(r.url, re.sub(r"^.+(?=https?://)", "", htmllib.unescape(u))).split("#")[0]
            for u in re.findall(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\s\]]+)", xml)]
    return (locs, []) if "<sitemapindex" in xml else ([], locs)


_dns: dict[str, bool] = {}


def resolves(host: str) -> bool:
    if host not in _dns:
        try:
            socket.getaddrinfo(host, 443)
            _dns[host] = True
        except (OSError, UnicodeError):
            _dns[host] = False
    return _dns[host]


_portal_cache: dict[str, tuple[float, list[str]]] = {}
PORTAL_RETRY_S = 300        # an AGM portal whose sitemaps gave nothing is asked again after this (one failed request
                            # must not cost every company of the run its portal pages)


def portal_locs(portal: str, log=print) -> list[str]:
    """Every page URL in an AGM portal's sitemaps (read once per run; again after PORTAL_RETRY_S when empty)."""
    with _host_lock("portal:" + portal):
        hit = _portal_cache.get(portal)
        if hit and (hit[1] or time.monotonic() - hit[0] < PORTAL_RETRY_S):
            return hit[1]
        allowed(portal)
        p = urllib.parse.urlsplit(portal)
        maps = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", ir._robots.get(f"{p.scheme}://{p.netloc}", "")) or [portal + "sitemap.xml"]
        out, seen = [], set()
        while maps and len(seen) < 30:
            sm = maps.pop(0)
            if sm in seen:
                continue
            seen.add(sm)
            children, locs = sitemap_locs(sm, log)
            maps += children
            out += locs
        _portal_cache[portal] = (time.monotonic(), out)
        log(f"    AGM portal {p.netloc}: {len(out)} pages in its sitemaps ({len(seen)} sitemaps read)")
        return out


# ───────────────────────── per company ─────────────────────────

@dataclass
class Search:
    company: dict
    prev: list[dict]
    years: list[int]
    log: callable
    deadline: float
    cands: dict[str, tuple[str, str, str]] = field(default_factory=dict)  # url -> (text, strategy, source)
    found: dict[int, tuple[str, str, str, str | None]] = field(default_factory=dict)  # year -> (url, strategy, source, period_end)
    checked: dict[int, set[str]] = field(default_factory=dict)
    queue: list[tuple[int, int, str, str]] = field(default_factory=list)  # (-priority, seq, url, source)
    visited: set[str] = field(default_factory=set)
    per_host: Counter = field(default_factory=Counter)
    pages: int = 0
    domains: set[str] = field(default_factory=set)
    sitemap_hosts: set[str] = field(default_factory=set)
    esef_years: list[int] = field(default_factory=list)  # years whose ESEF report is wanted
    esef_cands: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    esef_found: dict[int, tuple[str, str, str, str, str]] = field(default_factory=dict)  # year -> (url, strategy, source, period end, format)
    esef_checked: dict[int, set[str]] = field(default_factory=dict)
    # complete-report years (FULL_REPORT_INDICES): year -> (rank, found tuple) of the best report short of the wanted one
    fallback: dict[int, tuple[tuple[bool, bool], tuple[str, str, str, str | None]]] = field(default_factory=dict)

    @property
    def floor(self) -> dict[int, str]:
        """year -> 'any' | 'full' | 'en_full' for the years that need a complete English report (FULL_REPORT_INDICES)."""
        return self.company.get("_floor") or {}

    def keep_or_take(self, y: int, u: str, strategy: str, source: str, h: tuple[int, str]) -> bool:
        """Take a valid report of year y if it meets the year's floor (True); else keep the best one as fallback."""
        floor = self.floor.get(y)
        if y in self.floor and not year_fits(u, h[1], y):
            self.log(f"    {y} {strategy}: {u} not taken: names or discusses another year")
            return False
        rank = report_rank(h[0], h[1], u)
        entry = (u, strategy, source, period_end_in(h[1], y))
        if meets(floor, rank):
            self.found[y] = entry
            return True
        usable = floor == "any" or (floor == "full" and rank[0])  # en_full: a complete German one is already known
        if strategy == "wayback" and not rank[0]:
            usable = False  # from the archive only whole reports: report sections are archived by the dozen
        if usable and (y not in self.fallback or rank > self.fallback[y][0]):
            self.fallback[y] = (rank, entry)
        self.log(f"    {y} {strategy}: {u} {'kept as fallback' if usable else 'not taken'}: "
                 f"{'complete' if rank[0] else 'short'}, {'English' if rank[1] else 'not English'}; looking on")
        return False

    @property
    def names(self) -> list[str]:
        c = self.company
        return [n for n in (c.get("name"), c.get("index_name"), *(c.get("aliases") or [])) if n]

    @property
    def missing(self) -> list[int]:
        """Years still looked for: a PDF report, or an ESEF report (preferred where there is one)."""
        out = {y for y in self.years if y not in self.found} | {y for y in self.esef_years if y not in self.esef_found}
        return sorted(out, reverse=True)

    def add_link(self, url: str, text: str, strategy: str, source: str) -> bool:
        """Keep an ESEF link as an ESEF candidate; True if it was one."""
        if not is_esef_href(url, text, self.company.get("lei")):
            return False
        self.esef_cands.setdefault(url, (text, strategy, source))
        return True

    def validate_esef(self) -> None:
        lei = self.company.get("lei")
        for y in [y for y in self.esef_years if y not in self.esef_found]:
            done = self.esef_checked.setdefault(y, set())
            ranked = sorted(((esef_score(u, t, y, lei), u) for u, (t, _, _) in self.esef_cands.items() if u not in done),
                            reverse=True)
            for sc, u in ranked:
                if sc <= 0 or len(done) >= 4 or time.monotonic() > self.deadline:
                    break
                done.add(u)
                h = esef_head(u, self.log)
                why = judge_esef(h, y, lei)
                text, strategy, source = self.esef_cands[u]
                if why:
                    self.log(f"    {y} ESEF {strategy}: {u} rejected: {why}")
                    continue
                self.esef_found[y] = (u, strategy, source, h[0], h[2])
                self.log(f"    {y} ESEF found ({strategy}): {u}")
                break

    def add(self, url: str, text: str, strategy: str, source: str) -> None:
        if url not in self.cands:
            self.cands[url] = (text, strategy, source)

    def own(self, host: str) -> bool:
        reg = registrable(host)
        return reg in self.domains or reg.split(".")[0] in {d.split(".")[0] for d in self.domains}

    def push(self, url: str, prio: int, source: str) -> None:
        if url not in self.visited and prio > 0:
            self.queue.append((-prio, len(self.queue), url, source))

    def validate(self) -> None:
        """Check the best candidates of every missing year (downloads are cached, so one PDF serves all years)."""
        self.validate_esef()
        taken = {f[0] for f in self.found.values()}
        for y in [y for y in self.years if y not in self.found]:
            done = self.checked.setdefault(y, set())
            ranked = sorted(((link_score(f"{t} {u}", y) + (whole_bonus(f"{t} {u}") if y in self.floor else 0), u)
                             for u, (t, _, _) in self.cands.items() if u not in taken and u not in done), reverse=True)
            limit = CHECKS_PER_YEAR * (2 if y in self.floor else 1)  # preferring the complete English edition costs checks
            for sc, u in ranked:
                if sc <= 0 or len(done) >= limit or time.monotonic() > self.deadline:
                    break
                done.add(u)
                h = pdf_head(u, self.log)
                why = h if isinstance(h, str) else judge(h[0], h[1], y)
                text, strategy, source = self.cands[u]
                if not why and strategy == "agm-portal-name" and not name_in_text(h[1], self.names):
                    why = "the first pages do not name the company"
                if why and not isinstance(h, str) and (other := other_wanted_year(h, y, self.years, self.found)):
                    # the report of another wanted year (Hornbach: "GB24" is the report of the fiscal year 2024/25, so
                    # of 2025): kept for the year its title names, checked like any candidate of that year
                    if strategy != "agm-portal-name" or name_in_text(h[1], self.names):
                        if self.keep_or_take(other, u, strategy, source, h):
                            taken.add(u)
                            self.log(f"    {other} found ({strategy}, named by its title): {u}")
                        continue
                if why:
                    self.log(f"    {y} {strategy}: {u} rejected: {why}")
                    continue
                if not self.keep_or_take(y, u, strategy, source, h):
                    continue
                taken.add(u)
                self.log(f"    {y} found ({strategy}): {u}")
                break


def probe(s: Search) -> None:
    """Year probes from every known annual report and every report found in this run."""
    esef = [(d["fiscal_year"], d["document_url"]) for d in s.prev
            if d.get("format") in ("esef_zip", "xhtml") and d.get("fiscal_year") and d.get("document_url")]
    for y in [y for y in s.esef_years if y not in s.esef_found]:
        for ky, url in sorted(esef, key=lambda k: abs(k[0] - y))[:2]:
            for u in year_variants(url, ky, y)[:3]:
                if u not in s.esef_cands and time.monotonic() < s.deadline:
                    s.esef_cands[u] = ("", "year-probe", url)
    s.validate_esef()
    for _ in range(2):  # a second pass uses what the first found
        known = [(d["fiscal_year"], d["document_url"]) for d in s.prev
                 if d.get("type", "AR") == "AR" and d.get("fiscal_year") and d.get("document_url")
                 and d.get("format", "pdf") == "pdf"]
        known += [(y, f[0]) for y, f in s.found.items()]
        before = len(s.found)
        for y in [y for y in s.years if y not in s.found]:
            near = sorted(known, key=lambda k: abs(k[0] - y))[:4]
            for ky, url in near:
                if y in s.found:
                    break
                tries = year_variants(url, ky, y)[:3]
                for sib in sibling_variants(url):  # the whole report or the other edition beside the known file
                    tries += ([sib] if ky == y else []) + year_variants(sib, ky, y)[:3]
                for u in dict.fromkeys(tries):
                    if u in s.cands or time.monotonic() > s.deadline:
                        continue
                    if is_pdf_url(u, s.log):
                        s.add(u, "", "year-probe", url)
                        s.validate()
                        if y in s.found:
                            break
        if len(s.found) == before:
            break


def agm_portals(s: Search) -> None:
    """AGM portal pages of the company. They are told apart from a namesake's by the WKN inside a German ISIN; issuers
    without one (foreign ISINs: QIAGEN, Stabilus, Kontron, ...) or whose page shows another WKN than theirs by the exact
    name of the page, and their PDFs count only when the first pages name the company (strategy agm-portal-name,
    checked in Search.validate)."""
    c = s.company
    wkns = {w for w in (wkn_of(i) for i in [c.get("isin"), *(c.get("share_isins") or [])]) if w}
    names = [c.get("name"), c.get("index_name"), *(c.get("aliases") or [])]
    strategy = "agm-portal" if wkns else "agm-portal-name"
    for portal in AGM_PORTALS:
        locs = portal_locs(portal, s.log)
        exact = set(portal_pages(locs, names, exact_only=True))
        pages = portal_pages(locs, names, exact_only=not wkns)[:8]
        for u in pages:
            if time.monotonic() > s.deadline:
                return
            r = get_html(u, s.log)
            if not r:
                continue
            html = r.text()
            text = BeautifulSoup(html, "lxml").get_text(" ", strip=True)
            m = re.search(r"WKN\W{0,5}([A-Z0-9]{6})", text)
            if not m:
                continue  # not a listed share's meeting
            how = strategy
            if wkns and not wkn_matches(m.group(1), wkns, u in exact):
                if u not in exact:
                    continue  # another issuer's
                how = "agm-portal-name"  # the exact name with another share line (Schaeffler SHA015 after SHA001)
            pdfs, _, _ = extract_links(html, r.url)
            for pu, t in pdfs:
                s.add(pu, t, how, u)
        s.validate()


def cdx_get(q: str, log=print) -> tuple[int, str] | None:
    """A CDX index query: robots.txt and politeness as for every request, but a long read timeout (the index often
    needs more than a minute before its first byte, which fetch() would count as a slow host)."""
    if deadline_left() <= 0 or not allowed(q):
        return None
    _polite(q)
    try:
        r = ir.client.get(q, timeout=WAYBACK_TIMEOUT_S, follow_redirects=True)
    except httpx.HTTPError as e:
        log(f"    wayback index: {e.__class__.__name__}")
        return None
    return r.status_code, r.text


def wayback(s: Search) -> None:
    """Archived report PDFs of the company's report hosts (Internet Archive CDX index), for the years still missing."""
    years = s.missing
    if not years:
        return
    wanted = set(years)
    known = [d.get("document_url", "") for d in s.prev] + list(s.company.get("_known_urls") or [])
    for host in wayback_hosts(known, s.domains)[:WAYBACK_HOSTS]:
        if not s.missing or time.monotonic() > s.deadline:
            break
        q = (f"{WAYBACK_CDX}?url={urllib.parse.quote(host + '/')}&matchType=prefix&filter=mimetype:application/pdf"
             f"&filter=statuscode:200&collapse=urlkey&fl=original,timestamp,statuscode,length&limit={WAYBACK_LIMIT}")
        r = None
        for i in range(WAYBACK_TRIES):
            r = cdx_get(q, s.log)
            wait = WAYBACK_WAIT_S * 2 ** i
            if r and r[0] == 200 or time.monotonic() + wait > s.deadline:
                break
            time.sleep(wait)
        if not r or r[0] != 200:
            s.log(f"    wayback {host}: no answer ({r[0] if r else '-'})")
            continue
        rows = cdx_rows(r[1])
        n = 0
        for y in sorted(wanted, reverse=True):
            mine = [x for x in rows if (y in _file_years(x[0].rsplit("/", 1)[-1]) or y in _years_in(x[0]))
                    and link_score(x[0], y) > 0]
            for original, ts, _ in sorted(mine, key=lambda x: -x[2])[:WAYBACK_PER_YEAR]:
                s.add(archived(original, ts), original, "wayback", f"web.archive.org ({host})")
                n += 1
        s.log(f"    wayback {host}: {len(rows)} archived PDFs, {n} largest report candidates of the wanted years")
        s.validate()


def start_points(s: Search, websites: list[str]) -> None:
    """Official websites, IR pages and report subdomains of the company's domains (those that exist in DNS)."""
    c = s.company
    starts = [c.get("ir_page_url"), c.get("db_ir_url")] + [d.get("ir_page_url") for d in s.prev]
    sites = [c.get("website"), c.get("db_homepage")] + websites
    for u in starts:
        if u:
            s.push(u, 8, "ir page")
    for u in sites:
        if u:
            s.push(u, 6, "website")
    hosts = {urllib.parse.urlsplit(u).netloc.lower() for u in starts + sites if u}
    hosts |= {urllib.parse.urlsplit(d["document_url"]).netloc.lower() for d in s.prev if d.get("document_url")}
    s.domains |= {registrable(h) for h in hosts if h}
    for dom in sorted(d for d in s.domains if "." in d):
        if resolves(f"ocf-no-such-host-{abs(hash(dom)) % 99991}.{dom}"):
            continue  # wildcard DNS: every name resolves, so a name proves nothing
        for sub in REPORT_SUBDOMAINS:
            h = f"{sub}.{dom}"
            if h not in hosts and resolves(h):
                s.push(f"https://{h}/", 7, f"subdomain of {dom}")


def sitemaps(s: Search, host_base: str) -> None:
    """PDF entries and report pages of the sitemaps a host names in robots.txt (else /sitemap.xml)."""
    p = urllib.parse.urlsplit(host_base)
    if p.netloc in s.sitemap_hosts or p.netloc in BLOCKED or len(s.sitemap_hosts) >= 8:
        return
    s.sitemap_hosts.add(p.netloc)
    if not allowed(host_base + "/"):
        return
    maps = [urllib.parse.urljoin(host_base + "/", m) for m in re.findall(r"(?im)^\s*sitemap:\s*(\S+)", ir._robots.get(host_base, ""))]
    maps = maps or [host_base + "/sitemap.xml"]
    seen: set[str] = set()
    while maps and len(seen) < SITEMAPS_PER_HOST and time.monotonic() < s.deadline:
        sm = maps.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        children, locs = sitemap_locs(sm, s.log)
        if children:
            def rank(u: str) -> int:
                t = u.lower()
                return (3 * bool(re.search(r"report|bericht|investor|(?<![a-z])ir(?![a-z])|download|document|pdf|media|asset|file", t))
                        + 2 * any(str(y) in t for y in s.years) - 3 * bool(re.search(r"product|produkt|news|blog|press|job|career", t)))
            maps = sorted(maps + children, key=rank, reverse=True)
        for u in locs:
            if s.add_link(u, "", "sitemap", sm):
                continue
            if is_pdf_href(u):
                s.add(u, "", "sitemap", sm)
            elif urllib.parse.urlsplit(u).netloc and (pr := page_priority(u, "", s.years)) >= 5:
                s.push(u, pr, f"sitemap {sm}")
    s.validate()


def crawl(s: Search) -> None:
    """Best-first walk over IR and report pages; links to other domains only when they name a report."""
    import heapq
    heapq.heapify(s.queue)
    since_check = 0
    while s.queue and s.missing and s.pages < PAGES_PER_COMPANY and time.monotonic() < s.deadline:
        _, _, url, source = heapq.heappop(s.queue)
        host = urllib.parse.urlsplit(url).netloc
        if url in s.visited or s.per_host[host] >= PAGES_PER_HOST or host in BLOCKED:
            continue
        s.visited.add(url)
        s.per_host[host] += 1
        s.pages += 1
        r = get_html(url, s.log)
        if not r:
            continue
        rp = urllib.parse.urlsplit(r.url)
        s.visited.add(r.url)
        if s.own(rp.netloc) or AR_RX.search(r.url):
            s.domains.add(registrable(rp.netloc))
            sitemaps(s, f"{rp.scheme}://{rp.netloc}")
        pdfs, pages, refresh = extract_links(r.text(), r.url)
        if refresh:
            heapq.heappush(s.queue, (-9, len(s.visited) + len(s.queue), refresh, url))
        for u, t in pdfs:
            s.add(u, t, "crawl", r.url)
        for u, t in pages:
            if u in s.visited or s.add_link(u, t, "crawl", r.url):
                continue
            pr = page_priority(u, t, s.years)
            h = urllib.parse.urlsplit(u).netloc
            if not s.own(h) and pr < 5:
                continue  # other domains: report microsites only
            if pr:
                heapq.heappush(s.queue, (-pr, len(s.visited) + len(s.queue) + 1, u, r.url))
        since_check += 1
        if since_check >= 5 or any(link_score(f"{t} {u}", y) >= 5 for u, t in pdfs for y in s.missing):
            s.validate()
            since_check = 0
    s.validate()


def discover_company(c: dict, prev_docs: list[dict], years: list[int], websites: list[str] | None = None, log=print,
                     minutes: float = 20, skip: frozenset[str] = frozenset(), esef_years: list[int] | None = None,
                     esef_out: dict | None = None) -> dict[int, tuple[str, str, str, str | None]]:
    """{year: (url, strategy, source, period end)} for the wanted years whose PDF report was found; ESEF reports
    found for esef_years go to esef_out {year: (url, strategy, source, period end, format)}.
    skip: strategies left out (year-probe, agm-portal, sitemap, crawl), to measure the others in a backtest."""
    s = Search(c, prev_docs, sorted(years, reverse=True), log, time.monotonic() + minutes * 60,
               esef_years=sorted(esef_years or [], reverse=True))

    def host_sitemaps(s: Search) -> None:
        if "sitemap" in skip:
            s.sitemap_hosts.update(f"-{i}" for i in range(8))  # every sitemap slot taken
        for u in list(dict.fromkeys(q[2] for q in sorted(s.queue))):
            p = urllib.parse.urlsplit(u)
            if s.missing and p.scheme in ("http", "https"):
                sitemaps(s, f"{p.scheme}://{p.netloc}")

    steps = [("year-probe", probe), ("agm-portal", agm_portals), ("start", lambda s: start_points(s, websites or [])),
             ("sitemap", host_sitemaps), ("crawl", crawl), ("wayback", wayback)]
    _ctx.deadline = s.deadline  # no request of this thread starts after it (fetch, downloads, PDF parsing)
    for name, step in steps:
        if not s.missing or name in skip - {"sitemap"} or deadline_left() <= 0:
            continue
        try:
            step(s)
        except Exception as e:  # one failing step must not cost the others
            where = traceback.extract_tb(e.__traceback__)[-1]
            log(f"    {name} failed: {e.__class__.__name__}: {e} ({Path(where.filename).name}:{where.lineno})")
    used = {f[0] for f in s.found.values()}
    for y, (rank, entry) in sorted(s.fallback.items()):
        if y not in s.found and entry[0] not in used:  # nothing better turned up: the best report short of the wanted one
            used.add(entry[0])  # one document is the report of one year only
            s.found[y] = entry
            log(f"    {y} found as fallback ({'complete' if rank[0] else 'short'}, {'English' if rank[1] else 'not English'}): {entry[0]}")
    log(f"    {len(s.found)}/{len(s.years)} found, ESEF {len(s.esef_found)}/{len(s.esef_years)}; {s.pages} pages read on "
        f"{len(s.per_host)} hosts, {len(s.cands)} PDF and {len(s.esef_cands)} ESEF links, domains {', '.join(sorted(s.domains)) or '-'}")
    if esef_out is not None:
        esef_out.update(s.esef_found)
    return s.found


# ───────────────────────── companies, Wikidata ─────────────────────────

def wikidata_sites(qid: str, cache: dict, today: date, log=print) -> list[str]:
    """All P856 values of a Wikidata item, read from its item page (robots.txt allows /wiki/Q...; the API path /w/ is
    disallowed). Cached in the discovered file for WEBSITES_TTL_DAYS."""
    hit = cache.get(qid)
    if hit and hit.get("checked", "") >= str(today - timedelta(days=WEBSITES_TTL_DAYS)):
        return hit["websites"]
    r = get_html(f"https://www.wikidata.org/wiki/{qid}", log)
    if not r:
        return hit["websites"] if hit else []
    sites = [u for u in wikidata_websites(r.text()) if registrable(urllib.parse.urlsplit(u).netloc) not in NOT_COMPANY_SITES]
    cache[qid] = {"websites": sites, "checked": str(today)}
    return sites


def companies_to_check(conn, curated: dict) -> list[dict]:
    """Curated companies plus members of the DE indices and companies listed in Germany that the list does not know;
    database websites, IR pages, Wikidata ids and fiscal year ends added where known."""
    out = {c["lei"]: dict(c) for c in curated.get("companies", []) if c.get("lei")}
    if conn is None:
        return list(out.values())
    rows = conn.execute(
        """select distinct on (c.id) c.name, c.lei, c.country_code, c.homepage_url, c.ir_url, c.wikidata_id,
                  c.fiscal_year_end_mmdd, m.index_code, m.isin_as_listed, l.isin as listed_isin, l.flags as listed_flags,
                  array(select i.isin || '|' || coalesce(i.cfi, '') || '|' || i.status from instruments i
                        where i.company_id = c.id and i.issuer_relation = 'self' and i.asset_class = 'equity') as equities
           from companies c left join index_members m on m.company_id = c.id and m.index_code = any(%s)
             left join lateral (select x.isin, x.flags from company_listings x where x.company_id = c.id and x.status = 'active'
                                order by left(x.cfi, 2) desc, cardinality(x.venues) desc, x.isin limit 1) l on true
           where c.merged_into_id is null and (c.lei = any(%s) or m.index_code is not null or l.isin is not null)
           order by c.id, m.index_code nulls last""", (list(DE_INDICES), list(out))).fetchall()
    for r in rows:
        if not r["lei"]:
            continue  # without a LEI a found report could not be filed (app.ingest_ir stores reports by LEI)
        c = out.get(r["lei"])
        if c is None:
            if not r["index_code"] and not r.get("listed_isin"):
                continue
            c = out[r["lei"]] = {"name": r["name"], "lei": r["lei"], "index": r["index_code"], "isin": None,
                                 "status": "from-index" if r["index_code"] else "listed", "country": (r["country_code"] or "DE").strip()}
        if not c.get("isin"):  # the WKN inside a German ISIN identifies the issuer on AGM portals
            c["isin"] = r["isin_as_listed"] or r.get("listed_isin") or share_isin(r["equities"], c.get("country") or r["country_code"])
        c["flags"] = list(r.get("listed_flags") or [])
        c["share_isins"] = sorted({e.split("|")[0] for e in r["equities"] or []
                                   if (e.split("|") + [""])[1].upper().startswith(("ES", "EP"))})
        c["db_homepage"], c["db_ir_url"] = r["homepage_url"], r["ir_url"]
        c["wikidata"] = c.get("wikidata") or r["wikidata_id"]
        if r["fiscal_year_end_mmdd"]:
            c["fye_mmdd"] = r["fiscal_year_end_mmdd"]
    return list(out.values())


def share_isin(entries: list[str] | None, country: str | None) -> str | None:
    """The ISIN of a company's own shares among its instruments ("ISIN|CFI|status"): shares (CFI ES..) before
    preference shares (EP..), depositary receipts (ED..) never; active before terminated; listed in the company's
    home country before others."""
    home = (country or "DE").strip().upper()
    best, best_key = None, None
    for e in entries or []:
        isin, cfi, status = (e.split("|") + ["", ""])[:3]
        if len(isin) != 12 or not cfi.upper().startswith(("ES", "EP")):
            continue
        key = (status == "active", isin[:2].upper() == home, cfi.upper().startswith("ES"), isin)
        if best_key is None or key[:3] > best_key[:3] or (key[:3] == best_key[:3] and isin < best):
            best, best_key = isin, key
    return best


def db_ar_years(conn, lei: str) -> set[int]:
    if conn is None:
        return set()
    rows = conn.execute(
        """select distinct f.fiscal_year as y from filings f join companies c on c.id = f.company_id
           join filing_types t on t.id = f.filing_type_id where c.lei = %s and t.code = 'AR' and f.fiscal_year is not null""",
        (lei,)).fetchall()
    return {r["y"] for r in rows}


def db_ar_urls(conn, lei: str, year: int) -> list[str]:
    """Source URLs of the annual reports of one year in the database (the backtest hides them too)."""
    if conn is None:
        return []
    rows = conn.execute(
        """select distinct f.source_url as u from filings f join companies c on c.id = f.company_id
           join filing_types t on t.id = f.filing_type_id
           where c.lei = %s and t.code = 'AR' and f.fiscal_year = %s and f.source_url like 'http%%'""", (lei, year)).fetchall()
    return [r["u"] for r in rows]


def db_ar_state(conn, lei: str) -> dict:
    """What the database holds of a company's annual reports, by fiscal year: any report, a complete one (ESEF, 20-F or
    10-K filing, or a PDF of FULL_MIN_PAGES pages and more), a complete English one; and the source URLs."""
    rows = conn.execute(
        """select f.fiscal_year as y, f.source_form as form, f.language_code as lang, f.source_url as url,
                  max(d.page_count) as pages
           from filings f join companies c on c.id = f.company_id join filing_types t on t.id = f.filing_type_id
           left join filing_documents d on d.filing_id = f.id and d.role = 'main'
           where c.lei = %s and t.code = 'AR' and f.fiscal_year is not null and f.withdrawn_at is null
           group by f.id""", (lei,)).fetchall()
    out = {"any": set(), "full": set(), "en_full": set(), "urls": set()}
    for r in rows:
        out["any"].add(r["y"])
        if r["url"]:
            out["urls"].add(r["url"])
        if (r["form"] or "").upper().startswith(("ESEF", "20-F", "10-K")) or (r["pages"] or 0) >= FULL_MIN_PAGES:
            out["full"].add(r["y"])
            if r["lang"] == "en":
                out["en_full"].add(r["y"])
    return out


def floors(state: dict, pending: set[int], years: list[int]) -> dict[int, str]:
    """year -> floor (see meets()) for the years still short of a complete English report. Pure."""
    out = {}
    for y in years:
        if y in state["en_full"] or y in pending:
            continue
        out[y] = "en_full" if y in state["full"] else "full" if y in state["any"] else "any"
    return out


def relanguage(conn, lei: str) -> int:
    """Set language_code of the company's annual reports from their text (the URL guess of app.ingest_ir is wrong for
    many PDFs: bayer_GB_2023.pdf is German). Each filing is read once (filing event 'language_checked').
    Returns the number of filings changed."""
    rows = conn.execute(
        """select f.id, f.language_code as lang, t.storage_key as key
           from filings f join companies c on c.id = f.company_id join filing_types ft on ft.id = f.filing_type_id
           join filing_texts t on t.filing_id = f.id and t.is_current
           where c.lei = %s and ft.code = 'AR'
             and not exists (select 1 from filing_events e where e.filing_id = f.id and e.event = 'language_checked')""",
        (lei,)).fetchall()
    changed = 0
    for r in rows:
        p = ir.OBJECTS / r["key"]
        try:
            with open(p, encoding="utf-8", errors="replace") as fh:
                lang = text_language(fh.read(400_000))
        except OSError:
            continue  # the text comes back with the next conversion; checked then
        if lang and lang != r["lang"]:
            conn.execute("update filings set language_code = %s where id = %s", (lang, r["id"]))
            changed += 1
        conn.execute("insert into filing_events (filing_id, event, changes) values (%s, 'language_checked', %s)",
                     (r["id"], ir.Jsonb({"language": lang, "was": r["lang"]})))
    conn.commit()
    return changed


def db_esef_years(conn, lei: str) -> set[int]:
    """Fiscal years of which the database holds an ESEF (inline XBRL) annual report."""
    if conn is None:
        return set()
    rows = conn.execute(
        """select distinct f.fiscal_year as y from filings f join companies c on c.id = f.company_id
           where c.lei = %s and f.source_form = 'ESEF' and f.fiscal_year is not null""", (lei,)).fetchall()
    return {r["y"] for r in rows}


def _arg(argv: list[str], name: str, default=None):
    return argv[argv.index(name) + 1] if name in argv else default


def main(argv: list[str]) -> int:
    today = date.today()
    only = set(_arg(argv, "--lei").split(",")) if "--lei" in argv else None
    indices = {x.upper() for x in _arg(argv, "--index").split(",")} if "--index" in argv else None
    backtest = int(_arg(argv, "--backtest")) if "--backtest" in argv else None
    dry = "--dry-run" in argv or backtest is not None
    threads = int(_arg(argv, "--threads", 6))
    skip = frozenset(_arg(argv, "--skip", "").split(",")) - {""}
    # --full LEI,...: complete English reports and the DAX history for these companies too (index members that the
    # index table does not know yet, research samples)
    full_leis = set(_arg(argv, "--full", "").split(",")) - {""}
    deadline = time.monotonic() + float(_arg(argv, "--max-minutes", 150)) * 60
    curated = load_json(CURATED)
    disc = load_json(DISCOVERED) or {"_about": "Annual reports found by app.discover_reports (do not edit by hand).",
                                     "documents": [], "misses": {}}
    disc.setdefault("misses", {})
    disc.setdefault("websites", {})
    drop_unfilable(disc)
    docs = merged_documents()
    cm = conn = None
    try:
        if "--no-db" not in argv:
            from app.db import connect
            cm = connect()
            conn = cm.__enter__()
    except Exception as e:  # the backtest and dry runs also work from the lists alone
        print(f"no database ({e.__class__.__name__}); using the lists only")
        cm = conn = None
    jobs = []
    for c in companies_to_check(conn, curated):
        if (only and c["lei"] not in only) or (indices and (c.get("index") or "").upper() not in indices):
            continue
        prev = [d for d in docs if d.get("lei") == c["lei"]]
        if backtest:
            known = [d for d in prev if d.get("type", "AR") == "AR" and d.get("fiscal_year") == backtest]
            known += [{"document_url": u} for u in db_ar_urls(conn, c["lei"], backtest)]
            if not known:
                continue
            prev = [d for d in prev if (d.get("fiscal_year") or 0) < backtest]
            jobs.append((c, prev, [backtest], known, [backtest]))
            continue
        known_years = {d["fiscal_year"] for d in prev if d.get("type", "AR") == "AR" and d.get("fiscal_year")}
        known_years |= db_ar_years(conn, c["lei"])
        pe = next((d.get("period_end") for d in prev if d.get("period_end")), None)
        if not pe and c.get("fye_mmdd"):
            pe = f"2000-{c['fye_mmdd'][:2]}-{c['fye_mmdd'][-2:]}"
        years = wanted_years(known_years, pe, today)
        c.pop("_floor", None)
        if (hist := full_history(c) or (FULL_REPORT_INDICES["DAX"] if c["lei"] in full_leis else None)) and conn is not None:
            relanguage(conn, c["lei"])
            state = db_ar_state(conn, c["lei"])
            pending = {d["fiscal_year"] for d in prev if d.get("type", "AR") == "AR" and d.get("fiscal_year")
                       and d["document_url"] not in state["urls"]}  # found, not yet stored: judged when it is
            c["_floor"] = floors(state, pending, wanted_years(set(), pe, today, hist))
            c["_known_urls"] = sorted(state["urls"])
            years = sorted(c["_floor"], reverse=True)
        # ESEF (inline XBRL) is preferred: wanted for the latest two due years until one is known
        esef_known = {d["fiscal_year"] for d in prev if d.get("format") in ("esef_zip", "xhtml") and d.get("fiscal_year")}
        esef_known |= db_esef_years(conn, c["lei"])
        esef_years = [y for y in wanted_years(set(), pe, today, ESEF_YEARS) if y not in esef_known]
        if should_search(disc["misses"].get(c["lei"]), sorted(set(years) | set(esef_years), reverse=True), today,
                         forced=bool(only)):
            jobs.append((c, prev, years, None, esef_years))
    if not (only or backtest):
        jobs, later = plan(jobs, disc["misses"], OTHERS_PER_RUN)
        if later:
            print(f"{later} companies in no index wait for the next runs ({OTHERS_PER_RUN} per run)")
    if cm is not None:
        cm.__exit__(None, None, None)  # closed before the first web request: no transaction stays open while crawling
    print(f"{len(jobs)} companies to search{' (backtest ' + str(backtest) + ')' if backtest else ''}")
    results, out_lock = [], threading.Lock()

    def run(job):
        c, prev, years, known, esef_years = job
        lines: list[str] = []
        log = lines.append
        if time.monotonic() > deadline:
            return
        _ctx.deadline = min(deadline, time.monotonic() + 25 * 60)
        sites = wikidata_sites(c["wikidata"], disc["websites"], today, log) if c.get("wikidata") else []
        log(f"{c['name']}: looking for {', '.join(map(str, years))} (websites: {', '.join(sites) or '-'})")
        try:
            found = discover_company(c, prev, years, sites, log, minutes=min(25.0, (deadline - time.monotonic()) / 60),
                                     skip=skip, esef_years=esef_years, esef_out=(esef := {}))
        except Exception as e:  # one company must not stop the run
            log(f"  failed: {e.__class__.__name__}: {e}")
            found, esef = {}, {}
        with out_lock:
            results.append((c, years, found, known, esef))
            if backtest:
                hit = found.get(backtest)
                k = {d["document_url"] for d in known}
                same = hit and hit[0] in k
                same_host = hit and urllib.parse.urlsplit(hit[0]).netloc in {urllib.parse.urlsplit(u).netloc for u in k}
                log(f"  {'SAME' if same else 'SAME HOST' if same_host else 'OTHER' if hit else 'MISS'}: "
                    f"{hit[0] + ' (' + hit[1] + ')' if hit else '-'} (known: {known[0]['document_url']})")
            else:
                record(disc, c, prev, years, found, today, esef, esef_years)
                if not dry:
                    save(disc)
            print("\n".join(lines), flush=True)

    stuck = run_all(run, jobs, threads, deadline)
    if stuck:
        print(f"run deadline reached: {stuck} companies still running were left; their progress up to now is saved")
    if backtest:
        n = len(results)
        hits = [r for r in results if r[2].get(backtest)]
        same = [r for r in hits if r[2][backtest][0] in {d["document_url"] for d in r[3]}]
        by = Counter(r[2][backtest][1] for r in hits)
        print(f"\nbacktest {backtest}: {len(hits)}/{n} found ({100 * len(hits) / max(n, 1):.0f} %), "
              f"{len(same)}/{n} the same URL as the list; by strategy: {dict(by)}")
        print("missed: " + ", ".join(r[0]["name"] for r in results if not r[2].get(backtest)))
        print(f"ESEF {backtest} found for {sum(1 for r in results if r[4].get(backtest))}/{n}: "
              + ", ".join(r[0]["name"] for r in results if r[4].get(backtest)))
        return 0
    n_found = sum(len(r[2]) for r in results)
    n_wanted = sum(len(r[1]) for r in results)
    print(f"\nESEF reports found: {sum(len(r[4]) for r in results)} for {sum(1 for r in results if r[4])} companies")
    print(f"{n_found}/{n_wanted} wanted annual reports found for {len(results)} companies"
          f"{' (dry run, nothing written)' if dry else ''}; bot-protected hosts left alone: {', '.join(sorted(BLOCKED)) or '-'}"
          f"; slow hosts left alone: {', '.join(sorted(SLOW)) or '-'}")
    if stuck:  # threads that are still running would keep the process alive past its budget
        with out_lock:  # not in the middle of a save
            sys.stdout.flush()
            os._exit(0)
    return 0


def run_all(fn, jobs: list, threads: int, deadline: float, grace: float = STOP_GRACE_S) -> int:
    """Run fn over the jobs on a thread pool, never waiting past deadline + grace: at the deadline no new request
    starts (_stop), queued jobs are dropped, and running ones get the grace period to save what they found.
    Returns the number of jobs still running then."""
    ex = ThreadPoolExecutor(max_workers=max(1, threads))
    futures = [ex.submit(fn, j) for j in jobs]
    done, pending = wait(futures, timeout=max(0.0, deadline - time.monotonic()))
    if pending:
        _stop.set()
        for f in pending:
            f.cancel()
        done, pending = wait(futures, timeout=grace)
    ex.shutdown(wait=False, cancel_futures=True)
    for f in done:
        if not f.cancelled() and f.exception() is not None:
            print(f"  a company failed: {f.exception().__class__.__name__}: {f.exception()}")
    return sum(1 for f in pending if not f.cancelled())


def plan(jobs: list[tuple], misses: dict, others: int) -> tuple[list[tuple], int]:
    """Search order of a run: index companies, then at most `others` of the rest (never searched first, then the one
    searched longest ago). Returns the jobs and how many of the rest wait. Pure."""
    index = [j for j in jobs if j[0].get("index")]
    rest = sorted((j for j in jobs if not j[0].get("index")),
                  key=lambda j: ((misses.get(j[0]["lei"]) or {}).get("tried") or "", bool(j[0].get("flags")), j[0]["name"]))
    return index + rest[:others], max(0, len(rest) - others)


def record(disc: dict, c: dict, prev: list[dict], years: list[int], found: dict, today: date,
           esef: dict | None = None, esef_years: list[int] | None = None) -> None:
    """Add found reports to the discovered list (an ESEF report instead of the PDF of the same year: it carries
    the XBRL facts); remember the years still missing."""
    esef, esef_years = esef or {}, esef_years or []
    _touched.add(c["lei"])
    tmpl = next((d for d in sorted(prev, key=lambda d: d.get("fiscal_year") or 0, reverse=True)
                 if d.get("type", "AR") == "AR"), {})
    have = {d["document_url"] for d in disc["documents"]}
    for y, (url, strategy, source, pe, fmt) in sorted(esef.items()):
        if url in have:
            continue
        disc["documents"].append({
            "name": c["name"], "lei": c["lei"], "isin": c.get("isin"), "index": c.get("index"),
            "ir_page_url": c.get("ir_page_url") or tmpl.get("ir_page_url"), "document_url": url, "format": fmt,
            "type": "AR", "fiscal_year": y, "period_end": pe, "published": None, "checked_at": str(today),
            "robots_ok": True, "country": c.get("country", "DE"), "curation": f"auto-discovered ({strategy}, ESEF)",
            "notes": f"found {today} by {strategy} from {source}; robots.txt allowed; inline XBRL, reporting period ends {pe}"})
    for y, (url, strategy, source, pe) in sorted(found.items()):
        if url in have or y in esef:
            continue
        pe = pe or (f"{y}{tmpl['period_end'][4:]}" if tmpl.get("period_end") else
                    f"{y}-{c['fye_mmdd'][:2]}-{c['fye_mmdd'][-2:]}" if c.get("fye_mmdd") else f"{y}-12-31")
        disc["documents"].append({
            "name": c["name"], "lei": c["lei"], "isin": c.get("isin"), "index": c.get("index"),
            "ir_page_url": c.get("ir_page_url") or tmpl.get("ir_page_url"), "document_url": url, "format": "pdf",
            "type": "AR", "fiscal_year": y, "period_end": pe, "published": None, "checked_at": str(today),
            "robots_ok": True, "country": c.get("country", "DE"), "curation": f"auto-discovered ({strategy})",
            "notes": f"found {today} by {strategy} from {source}; robots.txt allowed; first pages name an annual report of {y}"})
    missing = sorted({y for y in years if y not in found and y not in esef} | {y for y in esef_years if y not in esef},
                     reverse=True)
    if missing:
        disc["misses"][c["lei"]] = {"name": c["name"], "years": missing, "tried": str(today), "version": DISCOVERY_VERSION}
    else:
        disc["misses"].pop(c["lei"], None)


_touched: set[str] = set()  # LEIs searched by this process: their misses are ours, all others stay as the file has them


def merge(mine: dict, stored: dict, touched: set[str]) -> dict:
    """What this run knows plus what another run saved meanwhile (the nightly list and a single company run side by side). Pure."""
    urls = {d["document_url"] for d in mine["documents"]}
    out = {**stored, **mine, "documents": mine["documents"] + [d for d in stored.get("documents", []) if d["document_url"] not in urls and d.get("lei")]}
    misses = {k: v for k, v in stored.get("misses", {}).items() if k not in touched and k not in (None, "null", "None", "")}
    out["misses"] = {**misses, **{k: v for k, v in mine.get("misses", {}).items() if k in touched or not stored}}
    out["websites"] = {**stored.get("websites", {}), **mine.get("websites", {})}
    return out


def save(disc: dict) -> None:
    import fcntl
    DISCOVERED.parent.mkdir(parents=True, exist_ok=True)
    with open(DISCOVERED.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        full = merge(disc, load_json(DISCOVERED), _touched)
        tmp = DISCOVERED.with_suffix(".tmp")
        tmp.write_text(json.dumps(full, indent=1, ensure_ascii=False) + "\n")
        tmp.replace(DISCOVERED)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
