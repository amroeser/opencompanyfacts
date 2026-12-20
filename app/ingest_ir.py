"""Issuer-IR plugin: reports from the issuers' own investor-relations websites.

Covers annual reports and, since migration 0005, more document types per issuer: sustainability (SR),
remuneration (REM), corporate governance (CGS), general-meeting invitation and voting results
(AGM-INV, AGM-RES), interim reports (IR), earnings releases (ER) and investor presentations (IP).
Each entry in app/ir_sources.json may set "type" (default "AR"), "title", "fiscal_period", "country".

    .venv/bin/python -m app.ingest_ir

Why this route: the Unternehmensregister protects document retrieval with a Captcha and offers no
API (we never automate it), and filings.xbrl.org has no German filings. Issuers publish their reports
on their own websites, so we take them from there, one curated URL per document (app/ir_sources.json).

Rules this code enforces:
- robots.txt of each host is read with our own User-Agent and honoured for every URL.
- at least 5 seconds between requests to the same host; an honest User-Agent.
- downloads are streamed and capped at 200 MB; ESEF ZIPs are extracted with zip-bomb and path guards.
- idempotent: source_filing_id = sha256 of the document, so re-runs never duplicate.
Legal notes and limits:
"""
import hashlib
import io
import json
import re
import ssl
import sys
import time
import urllib.parse
import zipfile
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import certifi
import httpx
from psycopg.types.json import Jsonb

from app import robots
from app.db import connect
from app.ingest_esef import OBJECTS, UA, chunk, to_markdown, upsert_company

SOURCES_FILE = Path(__file__).resolve().parent / "ir_sources.json"
SOURCE_KEY = "de_issuer_ir"
LICENCE = ("Published by the issuer on its website; check reuse terms; reproduced for research under "
           "§ 60d UrhG — not for public redistribution")
# non-German issuers: same rules, EU research text-and-data-mining exception (DSM Directive Art. 3)
EU_SOURCE_KEY = "eu_issuer_ir"
EU_LICENCE = ("Published by the issuer on its website; check reuse terms; reproduced for research under "
              "Art. 3 Directive (EU) 2019/790 (text and data mining for research) — not for public redistribution")
MAX_BYTES = 200 * 1024 * 1024          # per downloaded document
ZIP_MAX_MEMBERS = 2000
ZIP_MAX_UNCOMPRESSED = 1024 ** 3       # 1 GB
HOST_DELAY_S = 5.0
CONVERTER, CONVERTER_VERSION = "ir-xhtml-markdownify", "0.1"

# Intermediate CA certificates some issuer servers fail to send (Commerzbank IR, 2026-11-30). Browsers fetch them
# from the AIA "CA Issuers" URL of the server certificate; fetch_missing_intermediate does the same and keeps them
# in the data volume. Every chain must still end in one of certifi's roots: nothing is verified less.
AIA_INTERMEDIATES = Path(__file__).resolve().parent.parent / "data" / "certs" / "aia_intermediates.pem"
_AIA_URL = re.compile(rb"https?://[\x21-\x7e]{4,200}?\.(?:crt|cer|der)")


def _ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=certifi.where())
    if AIA_INTERMEDIATES.exists():
        ctx.load_verify_locations(cafile=str(AIA_INTERMEDIATES))
    return ctx


def _new_client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": UA}, timeout=120, follow_redirects=True, verify=_ssl_context())


client = _new_client()


def aia_url(der: bytes) -> str | None:
    """The "CA Issuers" URL in a DER certificate (AIA extension), found by its plain-ASCII form."""
    m = _AIA_URL.search(der)
    return m.group(0).decode() if m else None


def fetch_missing_intermediate(host: str) -> bool:
    """A server that omits its intermediate certificate fails verification; browsers fetch the intermediate from
    the AIA URL in the server certificate, and so do we. The certificate is read without verification only to find
    that URL; the fetched intermediate is added to the store, and the chain must still end in a trusted root
    (no partial chains), so nothing is trusted that was not trusted before."""
    global client
    try:
        pem = ssl.get_server_certificate((host, 443), timeout=30)
        url = aia_url(ssl.PEM_cert_to_DER_cert(pem))
        if not url:
            return False
        r = httpx.get(url, headers={"User-Agent": UA}, timeout=30, follow_redirects=True)
        r.raise_for_status()
        body = r.content
        cert_pem = body.decode() if body.lstrip().startswith(b"-----BEGIN CERTIFICATE") else ssl.DER_cert_to_PEM_cert(body)
    except (OSError, ValueError, httpx.HTTPError):
        return False
    AIA_INTERMEDIATES.parent.mkdir(parents=True, exist_ok=True)
    known = AIA_INTERMEDIATES.read_text() if AIA_INTERMEDIATES.exists() else ""
    if cert_pem.strip() not in known:
        with AIA_INTERMEDIATES.open("a") as f:
            f.write(f"# {host} via {url}\n{cert_pem.strip()}\n")
    client = _new_client()
    print(f"  {host}: intermediate certificate fetched from {url}")
    return True


def _cert_error(e: Exception) -> bool:
    return "CERTIFICATE_VERIFY_FAILED" in str(e)
_robots: dict[str, str] = {}
_last_hit: dict[str, float] = {}


def _wait(host: str) -> None:
    gap = time.monotonic() - _last_hit.get(host, 0.0)
    if gap < HOST_DELAY_S:
        time.sleep(HOST_DELAY_S - gap)
    _last_hit[host] = time.monotonic()


def robots_allows(url: str) -> bool:
    """robots.txt fetched with OUR User-Agent and read per RFC 9309 (app/robots.py): longest match,
    wildcards; 4xx (not 429) = no restrictions, 429/5xx/no connection = disallow all."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return False  # a relative or non-web address (e.g. "/sitemap.xml" from a robots.txt) is never fetched as is
    base = f"{parts.scheme}://{parts.netloc}"
    if base not in _robots:
        _wait(parts.netloc)
        try:
            try:
                r = client.get(base + "/robots.txt")
            except httpx.ConnectError as e:
                if not (_cert_error(e) and fetch_missing_intermediate(parts.hostname or parts.netloc)):
                    raise
                r = client.get(base + "/robots.txt")
            _robots[base] = robots.text_for_status(r.status_code, r.text)
        except httpx.HTTPError:
            _robots[base] = robots.text_for_status(None)
    return robots.can_fetch(_robots[base], UA, url)


def download(url: str, _retried: bool = False) -> tuple[bytes, str | None, str | None]:
    """Streamed GET with a size cap. Returns (body, content-type, last-modified)."""
    host = urllib.parse.urlsplit(url).netloc
    try:
        return _download(url, host)
    except httpx.ConnectError as e:
        if _retried or not (_cert_error(e) and fetch_missing_intermediate(urllib.parse.urlsplit(url).hostname or host)):
            raise
        return download(url, _retried=True)
    except (httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError):
        # a pooled keep-alive connection closed by the server just as it was reused (Apache's keep-alive timeout
        # is 5 s, the same as HOST_DELAY_S): the server never saw the request; once more on a new connection
        if _retried:
            raise
        return download(url, _retried=True)


def _download(url: str, host: str) -> tuple[bytes, str | None, str | None]:
    _wait(host)
    with client.stream("GET", url) as r:
        r.raise_for_status()
        declared = int(r.headers.get("content-length") or 0)
        if declared > MAX_BYTES:
            raise ValueError(f"document too large ({declared:,} bytes > {MAX_BYTES:,})")
        buf = io.BytesIO()
        for part in r.iter_bytes():
            buf.write(part)
            if buf.tell() > MAX_BYTES:
                raise ValueError(f"document exceeds {MAX_BYTES:,} bytes")
        return buf.getvalue(), r.headers.get("content-type"), r.headers.get("last-modified")


def main_xhtml_from_zip(raw: bytes) -> tuple[str, bytes]:
    """Pick the main report XHTML from an ESEF package, with zip-bomb and path-traversal guards."""
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        infos = zf.infolist()
        if len(infos) > ZIP_MAX_MEMBERS:
            raise ValueError(f"zip has {len(infos)} members (> {ZIP_MAX_MEMBERS})")
        if sum(i.file_size for i in infos) > ZIP_MAX_UNCOMPRESSED:
            raise ValueError("zip expands beyond 1 GB")
        candidates = []
        for i in infos:
            name = i.filename
            p = Path(name)
            if p.is_absolute() or ".." in p.parts or name.startswith(("/", "\\")):
                raise ValueError(f"unsafe path in zip: {name!r}")
            if "/reports/" in f"/{name}" and name.lower().endswith((".xhtml", ".html")):
                candidates.append(i)
        if not candidates:
            raise ValueError("no XHTML report found under reports/ in the ESEF package")
        main = max(candidates, key=lambda i: i.file_size)  # the report itself is the largest file
        return Path(main.filename).name, zf.read(main)


def ensure_source(conn, country: str = "DE") -> str:
    """One source row for German issuers (de_issuer_ir) and one for all other issuers (eu_issuer_ir)."""
    if country == "DE":
        key, name, cc, licence = SOURCE_KEY, "German issuers (investor-relations websites)", "DE", LICENCE
    else:
        key, name, cc, licence = EU_SOURCE_KEY, "European issuers (investor-relations websites)", None, EU_LICENCE
    row = conn.execute("select id from sources where key = %s", (key,)).fetchone()
    if row:
        return row["id"]
    return conn.execute(
        """insert into sources (key, name, url, country_code, licence, rate_limit_per_sec)
           values (%s, %s, null, %s, %s, 0.2) returning id""",
        (key, name, cc, licence),
    ).fetchone()["id"]


DEFAULT_TITLES = {
    "AR": "Annual financial report {fy}",
    "SR": "Sustainability report {fy}",
    "REM": "Remuneration report {fy}",
    "CGS": "Corporate governance statement {fy}",
    "AGM-INV": "General meeting {fy}: invitation",
    "AGM-RES": "General meeting {fy}: voting results",
    "IR": "Interim report {fy} {fp}",
    "ER": "Earnings release {fy} {fp}",
    "IP": "Investor presentation {fy} {fp}",
}


def language_of(url: str) -> str:
    u = url.lower()
    return "de" if ("/de/" in u or "-de." in u or "_de." in u or "geschaeftsbericht" in u and "-en-" not in u) else "en"


def ingest_document(conn, src_id: str, type_id: str, d: dict) -> str:
    url = d["document_url"]
    known = conn.execute("select id from filings where source_url = %s and source_id = %s", (url, src_id)).fetchone()
    if known and not d.get("refresh"):
        # same document already stored: refresh curated metadata only, no second download
        code = d.get("type", "AR")
        fp = d.get("fiscal_period", "FY" if code == "AR" else None)
        title = d.get("title") or " ".join(DEFAULT_TITLES.get(code, "{fy}").format(fy=d["fiscal_year"] or "", fp=fp or "").split())
        conn.execute("update filings set filing_type_id = %s, title = %s, fiscal_period = %s where id = %s",
                     (type_id, title, fp, known["id"]))
        return "already stored (metadata refreshed)"
    if not d.get("robots_ok", False) or not robots_allows(url):
        return "skipped: robots.txt disallows"
    raw, ctype, last_mod = download(url)
    sha = hashlib.sha256(raw).hexdigest()
    company_id = upsert_company(conn, d["lei"])
    if not company_id:
        return "failed: LEI not found at GLEIF"

    fmt = d["format"]
    source_form = "PDF" if fmt == "pdf" else "ESEF"
    if d.get("published"):
        released, precision = d["published"] + "T00:00:00+00:00", "day"
    elif last_mod:
        released, precision = parsedate_to_datetime(last_mod).astimezone(timezone.utc).isoformat(), "minute"
    else:
        released, precision = datetime.now(timezone.utc).isoformat(), "day"

    fname = Path(urllib.parse.urlsplit(url).path).name or "document"
    key = f"raw/ir/{d['lei']}/{sha[:12]}-{fname}"
    (OBJECTS / key).parent.mkdir(parents=True, exist_ok=True)
    (OBJECTS / key).write_bytes(raw)

    status = "skipped" if fmt == "pdf" else "converting"
    detail = "PDF text follows via python -m app.convert_pdf" if fmt == "pdf" else None
    code = d.get("type", "AR")
    fp = d.get("fiscal_period", "FY" if code == "AR" else None)
    title = d.get("title") or " ".join(DEFAULT_TITLES.get(code, "{fy}").format(fy=d["fiscal_year"] or "", fp=fp or "").split())
    filing = conn.execute(
        """insert into filings (company_id, source_id, source_filing_id, source_form, source_url, filing_type_id,
                                type_confidence, type_method, title, language_code, released_at, released_at_precision,
                                fiscal_year, fiscal_period, period_end, status, status_detail, ingest_mode)
           values (%s,%s,%s,%s,%s,%s,0.95,'manual',%s,%s,%s,%s,%s,%s,%s,%s,%s,'backfill')
           on conflict (source_id, source_filing_id) do update set source_url = excluded.source_url,
             filing_type_id = excluded.filing_type_id, title = excluded.title, fiscal_period = excluded.fiscal_period
           returning id, (xmax = 0) as inserted""",
        (company_id, src_id, sha, source_form, url, type_id, title,
         d.get("language") or language_of(url), released, precision, d["fiscal_year"], fp, d.get("period_end"), status, detail),
    ).fetchone()
    fid = filing["id"]
    if filing["inserted"]:
        conn.execute("insert into filing_events (filing_id, event, changes) values (%s, 'created', %s)",
                     (fid, Jsonb({"source": "issuer IR website", "url": url, "ir_page": d.get("ir_page_url")})))
    doc = conn.execute(
        """insert into filing_documents (filing_id, role, storage_key, original_name, mime_type, size_bytes, sha256)
           values (%s, %s, %s, %s, %s, %s, %s)
           on conflict (storage_key) do update set sha256 = excluded.sha256 returning id""",
        (fid, "package" if fmt == "esef_zip" else "main", key, fname,
         ctype.split(";")[0] if ctype else "application/octet-stream", len(raw), sha),
    ).fetchone()["id"]

    if fmt == "pdf":
        return f"stored PDF ({len(raw)/1e6:.1f} MB), text skipped"
    if conn.execute("select 1 from filing_texts where filing_id = %s and is_current", (fid,)).fetchone():
        conn.execute("update filings set status = 'completed' where id = %s", (fid,))
        return "already converted"

    if fmt == "esef_zip":
        member, xhtml = main_xhtml_from_zip(raw)
        mkey = f"raw/ir/{d['lei']}/{sha[:12]}-{member}"
        (OBJECTS / mkey).write_bytes(xhtml)
        doc = conn.execute(
            """insert into filing_documents (filing_id, role, storage_key, original_name, mime_type, size_bytes, sha256)
               values (%s,'main',%s,%s,'application/xhtml+xml',%s,%s)
               on conflict (storage_key) do update set sha256 = excluded.sha256 returning id""",
            (fid, mkey, member, len(xhtml), hashlib.sha256(xhtml).hexdigest()),
        ).fetchone()["id"]
    else:
        xhtml = raw

    md = to_markdown(xhtml)
    tkey = f"markdown/ir/{d['lei']}/{sha[:12]}.md"
    (OBJECTS / tkey).parent.mkdir(parents=True, exist_ok=True)
    (OBJECTS / tkey).write_text(md, encoding="utf-8")
    text_id = conn.execute(
        """insert into filing_texts (filing_id, document_id, converter, converter_version, storage_key, char_count, page_markers)
           values (%s,%s,%s,%s,%s,%s,false) returning id""",
        (fid, doc, CONVERTER, CONVERTER_VERSION, tkey, len(md)),
    ).fetchone()["id"]
    regconfig = "german" if language_of(url) == "de" else "english"
    rows = chunk(md)
    with conn.cursor() as cur:
        cur.executemany(
            """insert into filing_chunks (filing_text_id, filing_id, company_id, ordinal, char_start, char_end,
                                          section_path, kind, content, tsv)
               values (%s,%s,%s,%s,%s,%s,%s,'text',%s, to_tsvector(%s::regconfig, %s))""",
            [(text_id, fid, company_id, i, s, e, path, txt, regconfig, txt) for i, (s, e, txt, path) in enumerate(rows)],
        )
    conn.execute("update filings set status = 'completed', status_detail = null where id = %s", (fid,))
    return f"converted XHTML: {len(md):,} chars, {len(rows)} chunks"


def main() -> None:
    # optional: --sources <file> (e.g. app/ir_sources_de_index.json); entries without a URL or blocked by robots are skipped
    src = SOURCES_FILE
    if "--sources" in sys.argv:
        src = Path(sys.argv[sys.argv.index("--sources") + 1])
    cfg = json.loads(src.read_text())
    if src.name == "ir_sources_de_index.json":  # plus what app.discover_reports found (data volume)
        from app.discover_reports import merged_documents
        cfg["documents"] = merged_documents()
    if "--lei" in sys.argv:  # one company only (app.company_load)
        lei = sys.argv[sys.argv.index("--lei") + 1]
        cfg["documents"] = [d for d in cfg["documents"] if d.get("lei") == lei]
        cfg["excluded"] = []
    cfg["documents"] = [d for d in cfg["documents"] if d.get("document_url") and d.get("robots_ok", True) is not False]
    results = []
    with connect() as conn:
        types = {r["code"]: r["id"] for r in conn.execute("select code, id from filing_types").fetchall()}
        sources = {cc: ensure_source(conn, cc) for cc in {d.get("country", "DE") for d in cfg["documents"]}}
        conn.commit()
        for d in cfg["documents"]:
            code = d.get("type", "AR")
            label = f"{d['name']} {code} {d['fiscal_year']}{' ' + d['fiscal_period'] if d.get('fiscal_period') else ''} ({d['format']})"
            if code not in types:
                print(f"{label}: failed: unknown filing type {code} (apply app/migrations/0005_doc_types.sql)")
                results.append((label, "failed"))
                continue
            try:
                outcome = ingest_document(conn, sources[d.get("country", "DE")], types[code], d)
                conn.commit()
            except Exception as e:  # one bad document must not stop the batch
                conn.rollback()
                outcome = f"failed: {e.__class__.__name__}: {e}"
            print(f"{label}: {outcome}")
            results.append((label, outcome))
        for x in cfg.get("excluded", []):
            print(f"{x['name']}: excluded ({x['reason']})")
    ok = sum(1 for _, o in results if not o.startswith(("failed", "skipped")))
    print(f"\n{ok}/{len(results)} documents stored")


if __name__ == "__main__":
    main()
