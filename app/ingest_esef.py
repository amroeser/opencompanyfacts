"""Slice ingest: ESEF annual reports from filings.xbrl.org + entity data from GLEIF.

    .venv/bin/python -m app.ingest_esef            # universe below, latest report per company
    .venv/bin/python -m app.ingest_esef --all      # every ESEF filing of the universe (metadata), text for the latest

Polite by design: one request at a time, a pause between requests, an honest User-Agent.
Idempotent: re-running updates rows (unique source_id + source_filing_id), never duplicates.
"""
import hashlib
import warnings
import re
import sys
import time
from pathlib import Path

import httpx
from bs4 import BeautifulSoup
from markdownify import markdownify
from bs4 import XMLParsedAsHTMLWarning

from app.db import connect
from app.storage import keep_raw, write_text

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

FXO = "https://filings.xbrl.org"
GLEIF = "https://api.gleif.org/api/v1/lei-records"
UA = "opencompanyfacts/0.1 (open-source research project)"
OBJECTS = Path(__file__).resolve().parent.parent / "data" / "objects"
CONVERTER, CONVERTER_VERSION = "esef-xhtml-markdownify", "0.1"

# A17: slice universe (LEIs are checked against GLEIF; unknown ones are skipped)
# Note: filings.xbrl.org has no German (DE) filings at all (checked 2026-11-07) -> DE needs an Unternehmensregister plugin.
UNIVERSE = [
    "724500Y6DUVHQD6OXN27",  # ASML Holding (NL)
    "529900S21EQ1BO4ESM68",  # TotalEnergies (FR)
    "549300DAQ1CVT6CXN342",  # Novo Nordisk (DK)
    "549300A0JPRWG1KI7U06",  # Nokia (FI)
    # A26: extension 2026-11-07 (LEIs from memory; GLEIF check drops wrong ones)
    "MINO79WLOO247M1IL051",  # Airbus SE (NL)
    "IOGOOWNW9JUPEZONMI47",  # LVMH (FR)
    "969500A1YF1XUYYXS284",  # Schneider Electric (FR)
    "969500KSV493XWY0PS54",  # Danone (FR)
    "H1FJE8H61JGM1JSGM897",  # Koninklijke Philips (NL)
    "549300W9JLPW15XIFM52",  # Ericsson (SE)
    "5QK37QC7NWOJ8D7WVQ45",  # Iberdrola (ES)
    "WOCMU6HCI0OJWNPRZS33",  # Enel (IT)
]

client = httpx.Client(headers={"User-Agent": UA}, timeout=120, follow_redirects=True)


def get(url: str, **kw) -> httpx.Response:
    """Polite GET with retries (exponential backoff on network errors, 429 and 5xx)."""
    for attempt in range(5):
        time.sleep(2.0 * (2 ** attempt if attempt else 1))  # filings.xbrl.org throttles bursts (~10 quick requests)
        try:
            r = client.get(url, **kw)
        except httpx.TransportError as e:
            print(f"    network error ({e.__class__.__name__}), retry {attempt + 1}/4")
            continue
        if r.status_code == 429 or r.status_code >= 500:
            print(f"    HTTP {r.status_code}, retry {attempt + 1}/4")
            continue
        r.raise_for_status()
        return r
    raise RuntimeError(f"giving up on {url}")


def slugify(name: str) -> str:
    """The slug of a new company: its name in ASCII ('Deutsche Börse' -> 'deutsche-boerse'; app.slug_alias)."""
    from app.slug_alias import company_slug
    return company_slug(name)


def upsert_company(conn, lei: str) -> str | None:
    try:
        rec = get(f"{GLEIF}/{lei}").json()["data"]["attributes"]
    except httpx.HTTPStatusError as e:
        print(f"  skip {lei}: GLEIF {e.response.status_code}")
        return None
    ent = rec["entity"]
    name = ent["legalName"]["name"]
    country = ent["legalAddress"]["country"]
    city = ent["headquartersAddress"].get("city") or ent["legalAddress"].get("city")
    slug = slugify(name)
    # A company created earlier from another source (e.g. SEC, without LEI) and the same slug is the
    # same issuer: attach the LEI to it instead of colliding on the unique slug.
    known = conn.execute(
        "select id, lei from companies where slug = %s and merged_into_id is null", (slug,)).fetchone()
    if known and known["lei"] is None and not conn.execute(
            "select 1 from companies where lei = %s", (lei,)).fetchone():
        conn.execute(
            "update companies set lei = %s, country_code = coalesce(country_code, (select alpha_2 from countries where alpha_2 = %s)) where id = %s",
            (lei, country, known["id"]))
        print(f"  company {name} ({country}): LEI attached to existing record")
        return known["id"]
    if known and known["lei"] not in (None, lei):
        slug = f"{slug[:67]}-{lei[:12].lower()}"
    row = conn.execute(
        """insert into companies (slug, name, legal_name, country_code, lei, description)
           values (%s, %s, %s, (select alpha_2 from countries where alpha_2 = %s), %s, %s)
           on conflict (lei) do update set name = excluded.name, legal_name = excluded.legal_name
           returning id""",
        (slug, name, name, country, lei, f"Headquarters: {city}, {country}" if city else None),
    ).fetchone()
    print(f"  company {name} ({country})")
    return row["id"]


def to_markdown(xhtml: bytes) -> str:
    soup = BeautifulSoup(xhtml, "lxml")  # XHTML parsed leniently as HTML (iXBRL is valid XHTML)
    for tag in soup(["script", "style", "head"]):
        tag.decompose()
    # iXBRL wrappers (ix:nonFraction etc.) keep their text; hidden ix:header is dropped
    for hidden in soup.select("ix\\:header, [style*='display:none'], [style*='display: none']"):
        hidden.decompose()
    md = markdownify(str(soup.body or soup), heading_style="ATX", strip=["a", "img"])
    md = re.sub(r"\n{3,}", "\n\n", md)
    md = re.sub(r"[ \t]+\n", "\n", md)
    return md.strip()


def chunk(md: str, size: int = 2400) -> list[tuple[int, int, str, list[str]]]:
    """Heading-aware chunks: (start, end, text, section_path)."""
    out, path, start, buf = [], [], 0, []
    pos = 0
    lines = []
    for line in md.splitlines(keepends=True):
        # overlong lines (tables, text without breaks) are cut at sentence or space boundaries
        while len(line) > size:
            cut = max(line.rfind(". ", 0, size), line.rfind(" ", 0, size))
            cut = cut + 1 if cut > size // 2 else size
            lines.append(line[:cut])
            line = line[cut:]
        lines.append(line)
    for line in lines:
        m = re.match(r"^(#{1,4})\s+(.*)", line)
        if m:
            if buf:
                out.append((start, pos, "".join(buf), list(path)))
                buf, start = [], pos
            level = len(m.group(1))
            path = path[: level - 1] + [m.group(2).strip()[:120]]
        buf.append(line)
        pos += len(line)
        if sum(len(b) for b in buf) >= size:
            out.append((start, pos, "".join(buf), list(path)))
            buf, start = [], pos
    if buf:
        out.append((start, pos, "".join(buf), list(path)))
    return [c for c in out if c[2].strip()]


def ingest_filing(conn, company_id: str, f: dict, with_text: bool, annual_mmdd: str) -> None:
    a = f["attributes"]
    src = conn.execute("select id from sources where key = 'xbrl_org_esef'").fetchone()["id"]
    period_end = a["period_end"]
    fy = int(period_end[:4])
    # A20: ESEF is mandatory for annual reports; some issuers (e.g. DK) also file interims in ESEF.
    # Rule: the company's most common period-end day is its fiscal year end -> AR, otherwise IR.
    is_annual = period_end[5:] == annual_mmdd
    code, conf = ("AR", 0.95) if is_annual else ("IR", 0.8)
    ftype = conn.execute("select id from filing_types where code = %s", (code,)).fetchone()["id"]
    title = f"Annual financial report {fy} (ESEF)" if is_annual else f"Interim financial report, period ended {period_end} (ESEF)"
    filing = conn.execute(
        """insert into filings (company_id, source_id, source_filing_id, source_form, source_url, filing_type_id,
                                type_confidence, type_method, title, released_at, released_at_precision,
                                fiscal_year, fiscal_period, period_end, status, ingest_mode)
           values (%s,%s,%s,'ESEF',%s,%s,%s,'rule',%s,%s,'minute',%s,%s,%s,%s,'backfill')
           on conflict (source_id, source_filing_id) do update set source_url = excluded.source_url,
             filing_type_id = excluded.filing_type_id, type_confidence = excluded.type_confidence,
             type_method = excluded.type_method, title = excluded.title, fiscal_period = excluded.fiscal_period
           returning id, status""",
        (company_id, src, a["fxo_id"], FXO + a["viewer_url"], ftype, conf, title,
         (a.get("published") or a["date_added"]) + "+00", fy, "FY" if is_annual else None, period_end,
         "queued" if with_text else "skipped"),
    ).fetchone()
    fid = filing["id"]
    conn.execute("insert into filing_events (filing_id, event, changes) values (%s,'created',%s) on conflict do nothing",
                 (fid, psycopg_json({"source": "filings.xbrl.org", "fxo_id": a["fxo_id"]})))
    if not with_text:
        return
    exists = conn.execute("select 1 from filing_texts where filing_id = %s and is_current", (fid,)).fetchone()
    if exists:
        print(f"    text already present for {a['fxo_id']}")
        return
    key = f"raw/esef/{a['fxo_id']}/{Path(a['report_url']).name}"
    src_url = FXO + a["report_url"]
    stored = keep_raw()  # disk-safe policy (app.storage): the XHTML is re-downloadable, keep sha256 + URL only
    if (OBJECTS / key).exists():
        raw, stored = (OBJECTS / key).read_bytes(), True  # cached original: re-conversion does not re-download
    else:
        print(f"    downloading report XHTML for {a['fxo_id']} …")
        raw = get(src_url).content
        if stored:
            (OBJECTS / key).parent.mkdir(parents=True, exist_ok=True)
            (OBJECTS / key).write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    doc = conn.execute(
        """insert into filing_documents (filing_id, role, storage_key, original_name, mime_type, size_bytes, sha256, source_url, stored)
           values (%s,'main',%s,%s,'application/xhtml+xml',%s,%s,%s,%s)
           on conflict (storage_key) do update set sha256 = excluded.sha256, source_url = excluded.source_url,
             stored = excluded.stored returning id""",
        (fid, key, Path(a["report_url"]).name, len(raw), sha, src_url, stored),
    ).fetchone()["id"]
    conn.execute("update filings set status = 'converting' where id = %s", (fid,))
    md = to_markdown(raw)
    mkey = f"markdown/esef/{a['fxo_id']}.md"
    write_text(mkey, md)
    text_id = conn.execute(
        """insert into filing_texts (filing_id, document_id, converter, converter_version, storage_key, char_count, page_markers)
           values (%s,%s,%s,%s,%s,%s,false) returning id""",
        (fid, doc, CONVERTER, CONVERTER_VERSION, mkey, len(md)),
    ).fetchone()["id"]
    lang = "english"  # A19: ESEF reports in the slice are indexed with the English config; per-filing language detection later
    rows = chunk(md)
    with conn.cursor() as cur:
        cur.executemany(
            """insert into filing_chunks (filing_text_id, filing_id, company_id, ordinal, char_start, char_end,
                                          section_path, kind, content, tsv)
               values (%s,%s,%s,%s,%s,%s,%s,'text',%s, to_tsvector(%s::regconfig, %s))""",
            [(text_id, fid, company_id, i, s, e, path, txt, lang, txt) for i, (s, e, txt, path) in enumerate(rows)],
        )
    conn.execute("update filings set status = 'completed' where id = %s", (fid,))
    print(f"    {len(md):,} chars, {len(rows)} chunks")


def psycopg_json(obj):
    from psycopg.types.json import Jsonb
    return Jsonb(obj)


def main(all_filings: bool) -> None:
    OBJECTS.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        only = [a for a in sys.argv[1:] if not a.startswith("--")]
        for lei in (only or UNIVERSE):
            print(f"LEI {lei}")
            company_id = upsert_company(conn, lei)
            if not company_id:
                continue
            filings = get(f"{FXO}/api/entities/{lei}/filings", params={"page[size]": 50}).json()["data"]
            filings.sort(key=lambda f: f["attributes"]["period_end"], reverse=True)
            # one filing per period (the API may list re-filings); keep the most recently added
            seen, unique = set(), []
            for f in sorted(filings, key=lambda f: f["attributes"]["date_added"], reverse=True):
                pe = f["attributes"]["period_end"]
                if pe not in seen:
                    seen.add(pe)
                    unique.append(f)
            unique.sort(key=lambda f: f["attributes"]["period_end"], reverse=True)
            print(f"  {len(unique)} ESEF filings")
            from collections import Counter
            annual_mmdd = Counter(f["attributes"]["period_end"][5:] for f in unique).most_common(1)[0][0] if unique else "12-31"
            latest_annual = next((f for f in unique if f["attributes"]["period_end"][5:] == annual_mmdd), None)
            for f in (unique if all_filings else unique[:1]):
                # full text for the latest annual report
                ingest_filing(conn, company_id, f, with_text=(f is latest_annual), annual_mmdd=annual_mmdd)
            conn.commit()


if __name__ == "__main__":
    main("--all" in sys.argv)
