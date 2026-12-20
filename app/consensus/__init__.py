"""Company-compiled analyst consensus from issuers' own investor-relations websites.

    python -m app.consensus [--only "Deutsche Börse"] [--dry-run] [--discover-batch 6] [--discover-minutes 25]

Many issuers collect the estimates of the analysts who cover them and publish the summary (mean, median, range,
number of estimates) on their IR website. app.consensus.discover finds those pages from the addresses the application
stores for each issuer and writes them to the consensus_sources table; app/consensus_sources.json is the seed list
baked into the image, and a table row overrides the seed entry of the same issuer. A run first lets discovery check a
small batch of due issuers (bounded in number and time; 0 skips it), then reads every found source: the IR page is read
again (the file name changes every quarter), the newest consensus file is downloaded, parsed (app.consensus.parse) and
stored as a snapshot with its as-of date and source URL. The outcome per source is written back
(consensus_sources.last_ingest_status), so a source that stops working is checked again by the next discovery run.

JSRENDER=1 (app.jsrender): sources whose page fills its figures by script (discovery status no_static_data) are read
from the page's rendered DOM; one that yields figures is marked found.

Rules: robots.txt is honoured for every URL, at least 5 s between requests to one host, no login, captcha or bot
protection is bypassed. The values are the issuer's compilation, not an independent consensus, and are labelled so.
They are research material: shown on this instance, never part of the public bulk export.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import urllib.parse
from datetime import date
from pathlib import Path

import httpx
import psycopg

from app import jsrender
from app.consensus.parse import FILE_LINK_RE, LINK_WORDS, parse_auto
from app.db import connect
from app.ingest_ir import robots_allows

SOURCES = Path(__file__).resolve().parents[1] / "consensus_sources.json"
STALE_DAYS = 400  # a consensus dated more than this before today is not stored as current
LABEL = "Compiled by the company from the estimates of the analysts who cover it; not an independent consensus."


def source_key(s: dict) -> str:
    return s.get("lei") or s.get("isin") or s["name"]


def merge_sources(seed: list[dict], rows: list[dict], rendered: bool = False) -> list[dict]:
    """Seed entries overridden by discovered rows of the same issuer; only status 'found' is read, and with
    rendered=True (JSRENDER=1) also 'no_static_data' (a page whose figures a script fills)."""
    out = {source_key(s): s for s in seed}
    for r in rows:
        out[r["source_key"]] = {"name": r["name"], "lei": r.get("lei"), "isin": r.get("isin"), "index": r.get("index_code"),
                                "company_id": r.get("company_id"), "page_url": r.get("page_url"),
                                "file_url": r.get("file_url"), "format": r.get("format"), "layout": r.get("layout"),
                                "status": r["status"]}
    wanted = ("found", "no_static_data") if rendered else ("found",)
    return [s for s in out.values() if s.get("status") in wanted and (s.get("status") == "found" or s.get("page_url"))]


def load_sources() -> list[dict]:
    seed = json.loads(SOURCES.read_text(encoding="utf-8"))["sources"]
    try:
        with connect() as conn:
            rows = conn.execute("select *, company_id::text as company_id from consensus_sources").fetchall()
    except psycopg.errors.UndefinedTable:  # migration 0051 not applied yet: the seed list alone
        rows = []
    return merge_sources(seed, rows, jsrender.enabled())


def record_result(src: dict, status: str) -> None:
    try:
        with connect() as conn:
            conn.execute("update consensus_sources set last_ingest_status = %s, last_ingest_at = now() where source_key = %s",
                         (status, source_key(src)))
            if src.get("status") == "no_static_data" and status in ("stored", "unchanged"):
                conn.execute("""update consensus_sources set status = 'found',
                                notes = 'figures read from the page as rendered (JavaScript)' where source_key = %s""",
                             (source_key(src),))
            conn.commit()
    except psycopg.errors.UndefinedTable:
        pass


def newest_files(page_url: str, prefer: str | None = None) -> list[str]:
    """Consensus files linked from the IR page, newest first (by the date or quarter in the name). Files of the same
    date keep the format that was found to parse (`prefer`) first: an issuer may publish the same consensus as PDF
    and XLSX in different layouts."""
    from app.consensus.discover import Blocked, fetch, links as page_links

    try:
        body, ctype, final = fetch(page_url)
    except Blocked:
        return []
    if ctype and "html" not in ctype:
        return []
    page = body.decode("utf-8", "replace")
    links = [u for u, t in page_links(page, final)
             if FILE_LINK_RE.search(u) and (LINK_WORDS.search(urllib.parse.unquote(u)) or LINK_WORDS.search(t))]
    if not links and jsrender.enabled():  # files linked only once a script has run (app.jsrender)
        rendered = jsrender.cached(page_url)
        jsrender.request(page_url, "consensus")
        links = [u for u, t in page_links(rendered or "", page_url)
                 if FILE_LINK_RE.search(u) and (LINK_WORDS.search(urllib.parse.unquote(u)) or LINK_WORDS.search(t))]

    def key(u: str):
        nums = re.findall(r"(20\d\d)[-_ ]?(\d\d)?[-_ ]?(\d\d)?|q([1-4])[-_ ]?(20\d\d)|(20\d\d)[-_ ]?q([1-4])", u.lower())
        m = FILE_LINK_RE.search(u)
        same = bool(prefer and m and m.group(1).lower() == prefer)
        return max((tuple(int(x or 0) for x in n) for n in nums), default=(0,)), same
    return sorted(dict.fromkeys(links), key=key, reverse=True)


def newest_file(page_url: str, prefer: str | None = None) -> str | None:
    files = newest_files(page_url, prefer)
    return files[0] if files else None


def company_id(conn, src: dict) -> str | None:
    if src.get("company_id"):
        return src["company_id"]
    for scheme, value in (("lei", src.get("lei")), ("isin", src.get("isin"))):
        if not value:
            continue
        if scheme == "lei":
            r = conn.execute("select id from companies where lei = %s", (value,)).fetchone()
        else:
            r = conn.execute("select company_id as id from company_identifiers where scheme = 'isin' and value = %s limit 1",
                             (value,)).fetchone()
        if r:
            return r["id"]
    return None


def ingest(src: dict, dry_run: bool = False) -> dict:
    out = {"name": src["name"], "status": "skipped", "values": 0}
    fmt0 = src.get("format")
    if fmt0 == "html":
        urls = [src["page_url"]] if src.get("page_url") else []
    else:
        urls = []
        if src.get("page_url"):
            try:
                urls = newest_files(src["page_url"], fmt0)[:3]
            except (httpx.HTTPError, ValueError):
                pass
        if src.get("file_url") and src["file_url"] not in urls:
            urls.append(src["file_url"])
    if not urls:
        out["status"] = "no file"
        return out
    from app.consensus.discover import Blocked, fetch
    from app.ingest_ir import MAX_BYTES

    parsed = None
    for url in urls[:4]:  # newest first; the next one when a file does not parse (same date, other format)
        m = re.search(r"\.(pdf|xlsx|xls|csv)(\?|$|/)", url, re.I)
        fmt = "html" if fmt0 == "html" else (m.group(1).lower() if m else fmt0)
        if not robots_allows(url):
            out["status"] = "robots.txt disallows"
            continue
        try:
            raw, _, _ = fetch(url, MAX_BYTES)
        except Blocked:
            out["status"] = "robots.txt disallows"
            continue
        except (httpx.HTTPError, ValueError) as e:
            out["status"] = f"download failed: {type(e).__name__}"
            continue
        parsed, layout = parse_auto(raw, fmt, date.today().year, src.get("layout"))
        if parsed.values:
            break
        out["status"] = "no values parsed"
    if (not parsed or not parsed.values) and fmt0 == "html" and src.get("page_url") and jsrender.enabled():
        rendered = jsrender.cached(src["page_url"])  # the page as rendered (app.jsrender); asked for when missing
        jsrender.request(src["page_url"], "consensus", src.get("company_id"))
        if rendered:
            url = src["page_url"]
            parsed, layout = parse_auto(rendered.encode(), "html", date.today().year, src.get("layout"))
            out["status"] = "no values parsed" if not parsed.values else out["status"]
        else:
            out["status"] = "rendering requested" if out["status"] == "skipped" else out["status"] + "; rendering requested"
    if not parsed or not parsed.values:
        return out
    if parsed.as_of and (date.today() - parsed.as_of).days > STALE_DAYS:
        out["status"] = "stale file"  # the page still links an old consensus: not stored, discovery looks again
        out["as_of"] = str(parsed.as_of)
        return out
    out.update(status="parsed", values=len(parsed.values), as_of=str(parsed.as_of), url=url, layout=layout)
    if dry_run:
        return out
    # identity of a snapshot: the parsed figures, not the file bytes (HTML pages and some PDFs differ on every request)
    sha = hashlib.sha256(json.dumps([str(parsed.as_of)] + [[v.label, v.fiscal_year, v.period, v.unit, v.mean, v.median,
                                     v.low, v.high, v.n] for v in parsed.values], default=str).encode()).hexdigest()
    with connect() as conn:
        cid = company_id(conn, src)
        if not cid:
            out["status"] = "company not in database"
            return out
        note = src.get("provider_note") or LABEL
        snap = conn.execute(
            """insert into consensus_snapshots (company_id, as_of, source_url, page_url, format, provider_note, n_analysts, sha256)
               values (%s, %s, %s, %s, %s, %s, %s, %s)
               on conflict (company_id, source_url, sha256) do update set retrieved_at = now()
               returning id, (xmax = 0) as inserted""",
            (cid, parsed.as_of or date.today(), url, src.get("page_url"), fmt, note, parsed.n_analysts, sha)).fetchone()
        if snap["inserted"]:
            with conn.cursor() as cur:
                for v in parsed.values:
                    cur.execute(
                        """insert into consensus_values (snapshot_id, metric, label, fiscal_year, period, unit, mean, median, low, high, n)
                           values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) on conflict do nothing""",
                        (snap["id"], v.metric, v.label[:300], v.fiscal_year, v.period, v.unit, v.mean, v.median, v.low, v.high, v.n))
                if parsed.ratings:
                    r = parsed.ratings
                    cur.execute(
                        """insert into consensus_ratings (snapshot_id, buy, hold, sell, target_price_mean, target_price_median,
                                                          target_price_low, target_price_high, currency)
                           values (%s, %s, %s, %s, %s, %s, %s, %s, %s) on conflict do nothing""",
                        (snap["id"], r.get("buy"), r.get("hold"), r.get("sell"), r.get("target_price_mean"),
                         r.get("target_price_median"), r.get("target_price_low"), r.get("target_price_high"), r.get("currency")))
        conn.commit()
        out["status"] = "stored" if snap["inserted"] else "unchanged"
    return out


def main() -> None:
    a = sys.argv
    only = a[a.index("--only") + 1] if "--only" in a else None
    dry = "--dry-run" in a
    batch = int(a[a.index("--discover-batch") + 1]) if "--discover-batch" in a else 6
    minutes = float(a[a.index("--discover-minutes") + 1]) if "--discover-minutes" in a else 25
    if batch > 0 and not only and not dry:
        from app.consensus import discover

        try:
            discover.run(batch=batch, max_minutes=minutes)
        except psycopg.errors.UndefinedTable:
            print("consensus_sources table missing (migration 0051): discovery skipped", flush=True)
    stats: dict[str, int] = {}
    for src in load_sources():
        if only and only.lower() not in src["name"].lower():
            continue
        r = ingest(src, dry)
        if not dry:
            record_result(src, r["status"])
        stats[r["status"]] = stats.get(r["status"], 0) + 1
        print(f"  {r['status']:22} {r['values']:4} values  {src['name']}  {r.get('as_of', '')}", flush=True)
    print(stats)
