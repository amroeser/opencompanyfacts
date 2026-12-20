"""arXiv paper metadata (CC0) for the trend radar's research signal, harvested in bulk over OAI-PMH.

Why OAI-PMH and not the search API: the radar has thousands of themes with several phrases each; one search request
per phrase and month at one request per three seconds would take weeks. OAI-PMH hands out every record (title and
abstract) once, by the day it was last changed (its datestamp). We keep a compact local copy (id, title, abstract)
under data/trend_signals/arxiv/<day>.jsonl.gz and match every theme's phrases against it locally, so a rebuilt theme
list costs no new requests.

  * The month of a paper is the month of its first submission, which the new-style arXiv identifier spells
    (2403.01234 -> March 2024). Old-style identifiers (hep-th/0601001) are older than any window and skipped.
  * A paper revised later moves to a later datestamp; harvesting every day from the start of the window up to
    yesterday therefore sees every paper of the window at least once (duplicates are dropped by id, newest file wins).
  * The total number of papers per month (the normaliser of the research share) is counted from the same copy.
  * Politeness: one request at a time, at least REQUEST_GAP seconds between request starts (arXiv asks for one
    request every three seconds), a declared User-Agent, Retry-After honoured on 503.
"""
from __future__ import annotations

import gzip
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx

OAI = "https://oaipmh.arxiv.org/oai"
REQUEST_GAP = 3.5            # seconds between request starts (arXiv: one request every three seconds)
FINAL_AFTER_DAYS = 2         # a day's file is read again until it is this many days old (late records of the day)
NS = {"o": "http://www.openarchives.org/OAI/2.0/", "a": "http://arxiv.org/OAI/arXiv/"}
NEW_ID = re.compile(r"^(\d{2})(\d{2})\.\d{4,5}$")
DIR = Path(os.environ.get("TREND_SIGNALS_DIR") or Path(__file__).resolve().parents[3] / "data" / "trend_signals") / "arxiv"

_last = 0.0
_client: httpx.Client | None = None


def user_agent() -> str:
    """Our name and, when one is configured, the contact the SEC also gets (app.ingest_edgar)."""
    contact = None
    try:
        from app.core.source_keys import get_key
        contact = get_key("SEC_USER_AGENT")
    except Exception:  # noqa: BLE001  (no settings table in a bare test database)
        contact = os.environ.get("SEC_USER_AGENT")
    return "opencompanyfacts/0.1 (open-source research project" + (f"; {contact}" if contact else "") + ")"


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(headers={"User-Agent": user_agent()}, timeout=180, follow_redirects=True)
    return _client


def month_of(arxiv_id: str) -> date | None:
    """First day of the submission month a new-style identifier spells, else None. Pure."""
    m = NEW_ID.match(arxiv_id or "")
    if not m:
        return None
    mm = int(m.group(2))
    return date(2000 + int(m.group(1)), mm, 1) if 1 <= mm <= 12 else None


def parse_records(xml: bytes) -> tuple[list[dict], str | None]:
    """(papers, resumption token) of one ListRecords answer; deleted records are left out. Pure."""
    root = ET.fromstring(xml)
    err = root.find("o:error", NS)
    if err is not None:
        if err.get("code") == "noRecordsMatch":
            return [], None
        raise RuntimeError(f"OAI error {err.get('code')}: {err.text}")
    out = []
    for rec in root.iterfind(".//o:record", NS):
        head = rec.find("o:header", NS)
        if head is not None and head.get("status") == "deleted":
            continue
        meta = rec.find("o:metadata/a:arXiv", NS)
        if meta is None:
            continue
        pid = (meta.findtext("a:id", "", NS) or "").strip()
        title = " ".join((meta.findtext("a:title", "", NS) or "").split())
        abstract = " ".join((meta.findtext("a:abstract", "", NS) or "").split())
        if pid and title:
            out.append({"id": pid, "title": title, "abstract": abstract})
    tok = root.find(".//o:resumptionToken", NS)
    token = tok.text.strip() if tok is not None and tok.text and tok.text.strip() else None
    return out, token


def _get(params: dict) -> bytes:
    global _last
    for attempt in range(6):
        wait = REQUEST_GAP - (time.monotonic() - _last)
        if wait > 0:
            time.sleep(wait)
        _last = time.monotonic()
        try:
            r = client().get(OAI, params=params)
        except httpx.HTTPError:
            time.sleep(30 * (attempt + 1))
            continue
        if r.status_code == 200:
            return r.content
        if r.status_code in (429, 500, 502, 503, 504):
            ra = r.headers.get("retry-after", "")
            time.sleep(min(600, int(ra)) if ra.isdigit() else 30 * (attempt + 1))
            continue
        r.raise_for_status()
    raise RuntimeError(f"arXiv OAI-PMH kept failing for {params}")


def harvest_day(day: date, since: date) -> list[dict]:
    """Every paper whose datestamp is `day` and whose submission month is not before `since`."""
    params: dict = {"verb": "ListRecords", "metadataPrefix": "arXiv", "from": day.isoformat(), "until": day.isoformat()}
    papers: list[dict] = []
    while True:
        recs, token = parse_records(_get(params))
        papers += [p for p in recs if (m := month_of(p["id"])) and m >= since]
        if not token:
            return papers
        params = {"verb": "ListRecords", "resumptionToken": token}


def _path(day: date) -> Path:
    return DIR / f"{day.isoformat()}.jsonl.gz"


def harvest(since: date, deadline: float, log=print) -> dict:
    """Fetch the days not on disk yet (and the last FINAL_AFTER_DAYS again), oldest first, until `deadline`
    (time.monotonic()). Resumable: each finished day is one file."""
    DIR.mkdir(parents=True, exist_ok=True)
    today = datetime.now(UTC).date()
    day, done, papers, left = since, 0, 0, 0
    while day < today:
        p = _path(day)
        fresh = p.exists() and date.fromtimestamp(p.stat().st_mtime) - day >= timedelta(days=FINAL_AFTER_DAYS)
        if not fresh:
            if time.monotonic() > deadline:
                left = (today - day).days
                break
            rows = harvest_day(day, since)
            tmp = p.with_suffix(".tmp")
            with gzip.open(tmp, "wt", encoding="utf-8") as f:
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
            tmp.replace(p)
            done += 1
            papers += len(rows)
            if done % 20 == 0:
                log(f"arxiv: harvested through {day} ({done} days, {papers} papers this run)")
        day += timedelta(days=1)
    return {"days": done, "papers": papers, "days_left": left}


def complete_through() -> date | None:
    """The last day before which every day is on disk (None when nothing is)."""
    if not DIR.exists():
        return None
    days = sorted(date.fromisoformat(p.name[:10]) for p in DIR.glob("*.jsonl.gz"))
    if not days:
        return None
    d = days[0]
    have = set(days)
    while d in have:
        d += timedelta(days=1)
    return d


def papers(since: date) -> Iterator[dict]:
    """Every stored paper submitted in or after the month `since`, once (the newest stored version), with its month."""
    files = sorted(DIR.glob("*.jsonl.gz"), reverse=True) if DIR.exists() else []
    seen: set[str] = set()
    for f in files:
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                if r["id"] in seen:
                    continue
                seen.add(r["id"])
                m = month_of(r["id"])
                if m and m >= since:
                    r["month"] = m
                    yield r
