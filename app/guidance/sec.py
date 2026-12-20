"""Earnings releases from SEC 8-K filings (Item 2.02, Exhibit 99.1): fetched through the throttled SEC client with the
operator's user agent, converted to Markdown and cached under data/objects (key guidance/sec/<accession>.md)."""
from __future__ import annotations

import re

from app.storage import exists, read_text, write_text

def exhibit_url(cik: str, accession: str) -> str | None:
    """URL of the filing's Exhibit 99.1, read from the Type column of the SEC filing index page."""
    from app.ingest_edgar import sec_get

    base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}"
    r = sec_get(f"{base}/{accession}-index.html")
    if r.status_code != 200:
        return None
    rows = re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", r.text)
    found: list[tuple[int, str]] = []
    for row in rows:
        href = re.search(r'href="([^"]+\.(?:htm|html|txt))"', row, re.I)
        typ = re.findall(r"(?is)<td[^>]*>\s*([^<]*?)\s*</td>", row)
        if not href or not typ:
            continue
        t = " ".join(typ).upper()
        if "EX-99.1" in t or re.search(r"\bEX-99\b", t):
            found.append((0 if "EX-99.1" in t else 1, href.group(1)))
    if not found:
        return None
    found.sort()
    link = found[0][1]
    link = re.sub(r"^/ix\?doc=", "", link)
    return link if link.startswith("http") else f"https://www.sec.gov{link}" if link.startswith("/") else f"{base}/{link}"


def release_text(cik: str, accession: str) -> tuple[str, str] | None:
    """(markdown, exhibit URL) of the release, fetched once and cached."""
    key = f"guidance/sec/{accession}.md"
    url_key = f"guidance/sec/{accession}.url"
    if exists(key) and exists(url_key):
        return read_text(key), read_text(url_key).strip()
    from app.ingest_edgar import sec_get
    from app.ingest_esef import to_markdown

    url = exhibit_url(cik, accession)
    if not url:
        return None
    r = sec_get(url)
    if r.status_code != 200 or not r.content:
        return None
    md = to_markdown(r.content)
    write_text(key, md)
    write_text(url_key, url)
    return md, url
