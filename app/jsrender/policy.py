"""Pure rules of the JavaScript-rendering job (no browser, no network): what a rendered page may load, when a page
counts as a challenge, how long a rendering is kept. Unit-tested in tests/api/test_jsrender.py."""
from __future__ import annotations

import re
import urllib.parse
from datetime import datetime, timedelta

# Hosts whose terms forbid what this job would do with their content. EQS Group (eqs.com, eqs-news.com, EQS Cockpit,
# irpages*.eqs.com, ir-api.eqs.com, equitystory.com, the former DGAP) states in its legal notice (eqs.com/about-eqs/
# legal-notice and eqs-news.com/legal-notice, read 2026-12-02): "The storage in databases and any forwarding to third
# parties as part of or for the purposes of commercial use is only permitted with written consent by EQS Group", the
# content is "intended for personal use only", and text and data mining is reserved "even if bots ... are not blocked".
# The widgets many issuers embed load their lists from these hosts, so a rendered page never loads anything from them:
# such a list stays empty (the issuer's own copies of the notices, on its own domain, are still read).
TERMS_EXCLUDED = re.compile(r"(^|\.)(eqs\.com|eqs-news\.com|eqs-cockpit\.com|equitystory\.com|dgap\.de|dgap-medientreff\.de)$", re.I)

# Analytics, tag managers, consent managers, chat and video widgets: never needed for a list of notices or releases.
# Not loading them keeps the requests per page low and sends no tracking data.
TRACKERS = re.compile(
    r"googletagmanager|google-analytics|googleadservices|doubleclick|googlesyndication|adobedtm|omtrdc|demdex|"
    r"etracker|hotjar|matomo|piwik|siteimprove|tiqcdn|tealium|umami\.is|eye-able|hs-scripts|hs-analytics|hubspot|"
    r"cookiebot|usercentrics|cookielaw|onetrust|cookiefirst|consentmanager|borlabs|trustarc|didomi|"
    r"facebook\.(net|com)|connect\.facebook|linkedin\.com/(px|insight)|licdn|twitter\.com/|x\.com/i/|"
    r"youtube\.com|ytimg|vimeo|newrelic|nr-data|dynatrace|clarity\.ms|bing\.com/|criteo|taboola|outbrain|"
    r"web-analytics|tracking\.|/analytics(\.js|/)|gtag/js|recaptcha|hcaptcha|gigya", re.I)

# What a page may load: the document and frames, its scripts, and the data its scripts request. Images, fonts,
# stylesheets and media are never loaded (the DOM is all that is read).
LOADED_TYPES = {"document", "script", "xhr", "fetch"}
DATA_TYPES = {"document", "xhr", "fetch"}
# icons, images, fonts and styles a script asks for (web components fetch their SVG icons) are not loaded either
ASSET = re.compile(r"\.(svg|png|jpe?g|gif|webp|avif|ico|bmp|woff2?|ttf|otf|eot|css|mp[34]|webm|m4[av]|wav)$", re.I)
HOST_DELAY_S = 5.0          # documents and data requests: the same gap as every other job (app.ingest_ir)
SCRIPT_DELAY_S = 1.0        # script files of one host (one page often needs several)
MAX_REQUESTS = 60           # requests made per page; later ones are not made (the DOM so far is read)
PAGE_BUDGET_S = 150         # seconds per page, waits included; requests that would start later are not made
MAX_CRAWL_DELAY_S = 10.0    # a host asking for a longer Crawl-delay is not rendered (a page needs several requests)
MAX_HTML = 2_000_000        # characters of rendered DOM kept

# purpose -> days until a rendering is redone (lists change at that pace; a re-render costs ~10-40 CPU-s)
CADENCE_DAYS = {"press": 1, "notices": 7, "consensus": 14, "nav": 30}
RETRY_DAYS = {"ok": None, "empty": 7, "error": 3, "timeout": 3, "robots_blocked": 30, "terms_excluded": 30,
              "challenge": 30, "http_error": 14, "crawl_delay": 30}
REQUEST_TTL_DAYS = 45       # a page no job asked for in this time is not rendered again
PURGE_DAYS = 90             # rows not asked for in this time are deleted


def host_of(url: str) -> str:
    return (urllib.parse.urlsplit(url).hostname or "").lower()


def decide(url: str, resource_type: str) -> str:
    """'load' or the reason a request is not made: 'type' (images, fonts, ...), 'tracker', 'terms', 'scheme'.
    robots.txt is checked separately (it needs the network)."""
    if not url.startswith(("http://", "https://")):
        return "scheme"
    if resource_type not in LOADED_TYPES or (resource_type != "document" and ASSET.search(urllib.parse.urlsplit(url).path)):
        return "type"
    if TERMS_EXCLUDED.search(host_of(url)):
        return "terms"
    if resource_type != "document" and TRACKERS.search(url):
        return "tracker"
    if resource_type == "document" and TRACKERS.search(host_of(url)):
        return "tracker"  # a consent or video frame
    return "load"


def gap_for(resource_type: str, crawl_delay: float | None = None) -> float:
    """Seconds between two requests to one host: robots.txt Crawl-delay (up to 60 s) if longer."""
    base = HOST_DELAY_S if resource_type in DATA_TYPES else SCRIPT_DELAY_S
    return max(base, min(crawl_delay or 0.0, 60.0))


CHALLENGE_TITLE = re.compile(r"just a moment|attention required|access denied|are you a (robot|human)|security check|"
                             r"verify you are human|bot (check|protection)|ddos protection|pardon our interruption|"
                             r"request unsuccessful|captcha", re.I)
CHALLENGE_MARK = re.compile(r"challenges\.cloudflare\.com|/cdn-cgi/challenge-platform|cf-chl-|_Incapsula_Resource|"
                            r"captcha-delivery\.com|px-captcha|perimeterx|sec-if-cpt|akamai-bm-telemetry|"
                            r"window\._cf_chl_opt|id=\"challenge-(form|running|stage)\"", re.I)


def challenge(status: int | None, title: str, html: str, text_len: int) -> str | None:
    """Why a rendered page is a refusal rather than content, or None. Any 401/403/429 or a challenge page ends the
    rendering of that host for the run: nothing is retried, solved or worked around."""
    if status in (401, 403, 407, 429):
        return f"HTTP {status}"
    if CHALLENGE_MARK.search(html[:200_000]) and text_len < 3000:
        return "challenge page"
    if CHALLENGE_TITLE.search(title or "") and text_len < 3000:
        return f"challenge page ({(title or '').strip()[:60]})"
    return None


def next_due(purpose: str, status: str, now: datetime) -> datetime:
    days = CADENCE_DAYS.get(purpose, 7) if status == "ok" else (RETRY_DAYS.get(status) or 7)
    return now + timedelta(days=days)


def cadence(purposes: list[str] | str) -> str:
    """The purpose with the shortest cadence (a page asked for by two jobs is kept as fresh as the faster one needs)."""
    items = [purposes] if isinstance(purposes, str) else list(purposes)
    return min(items, key=lambda p: CADENCE_DAYS.get(p, 7))


# Makes every link absolute (a frame's links resolve against the frame, not the page it is appended to), then removes
# what is never read (scripts, styles, SVG, templates) before the DOM is stored.
STRIP_JS = """() => {
  for (const a of document.querySelectorAll('a[href]')) { try { a.setAttribute('href', a.href); } catch (e) {} }
  for (const el of document.querySelectorAll('script,style,noscript,svg,template,link,meta[http-equiv],iframe[srcdoc]')) el.remove();
  return document.documentElement ? document.documentElement.outerHTML : '';
}"""


def frame_section(url: str, html: str) -> str:
    """A frame's DOM appended to the page, marked with its address (its links were made absolute by STRIP_JS)."""
    body = re.sub(r"(?is)^.*?<body[^>]*>|</body>.*$", "", html)
    safe = url.replace('"', "%22")
    return f'<section data-rendered-frame="{safe}">{body}</section>'
