"""Managers' transactions and voting-rights notifications from the issuers' own investor-relations websites.

    .venv/bin/python -m app.issuer_notices --source ir [--index DAX] [--company <slug>] [--max-minutes 45]

Issuers must publish both on their website: managers' transactions under MAR Art. 19(3) (kept 5 years, Art. 17(1)),
voting-rights notifications under WpHG § 40 (TD Art. 12 elsewhere in the EU). How pages are found, with no URL lists:
1. the homepage stored for the company (companies.homepage_url) is read; links whose text or address names managers'
   transactions / directors' dealings / Eigengeschäfte or voting rights / Stimmrechtsmitteilungen are listing pages;
2. if one kind is missing, up to 3 investor-relations pages linked from the homepage are read, then up to 3 news or
   publication pages linked from those;
3. if still missing, the sitemaps the site names in robots.txt are searched for such addresses.
The listing pages found are kept in issuer_notice_pages and re-discovered after 30 days. On each run every listing page
is read once; links to single notices (detail pages or PDFs) not read before are fetched, newest first, at most
--docs-per-page per page, and parsed with the standard templates (app.issuer_notices.parse). A listing page that shows
the managers' transactions as a table (one row per transaction: date, person, nature, quantity/volume) is read from the
table instead (parse.parse_dd_table; rows from before MAR, 3 July 2016, and rows whose quantity x price does not match the
volume are left out; a row already stored from its notice is not stored again). A notice that names an
issuer LEI other than the company's is dropped. Each notice URL is read once (issuer_notice_docs).

Rules: robots.txt of every host is honoured with our User-Agent (app.ingest_ir.robots_allows, RFC 9309), at least 5 s
between requests to one host, static HTML (nothing behind a login, captcha or bot protection: an
HTTP 403 is recorded and the issuer skipped). Pages that load their lists by JavaScript: with the capability flag
JSRENDER=1 (app.jsrender) a listing page with neither a notice nor a notice link in its static HTML is rendered by the
optional rendering job and read from its rendered DOM with the same parsers; when discovery finds no listing page, the
homepage and the first IR page are rendered too (menus built by script). Lists that an EQS widget loads from EQS's
hosts stay empty: EQS's terms forbid storing its content in databases (app.jsrender.policy.TERMS_EXCLUDED).

Sources checked 2026-12-01 (robots.txt and terms):
- issuer IR websites: robots.txt per host as above. Reuse: the notices are mandatory regulatory publications; stored
  are the facts (names, dates, amounts, percentages) with a link to the issuer's page, not the documents.
- BaFin databases (portal.mvp.bafin.de: Datenbank Eigengeschäfte / Stimmrechtsanteile): robots.txt "Disallow: /" - not used.
- Bundesanzeiger / Unternehmensregister: excluded by docs/adr/0004 - not used (a PDF an issuer itself publishes on its
  website stays the issuer's publication, even when it is an Unternehmensregister print).
- eqs-news.com / EQS widgets (irpages2.eqs.com, ir-api.eqs.com, eqs-cockpit.com): EQS's legal notice (read 2026-12-02)
  allows storage in databases only with written consent and reserves text and data mining - not used, also not by
  the rendering job.
- AMF BDIF / info-financiere.gouv.fr: robots.txt disallows /api/ and dataset downloads - not used. FCA NSM
  (data.fca.org.uk): "ai-train=no, use=reference" content signals; covers UK issuers only - not used.
- AFM (NL) registers: see app.issuer_notices.afm.
"""
from __future__ import annotations

import io
import re
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

import httpx

from app import ingest_ir, jsrender
from app.ingest_ir import download, robots_allows
from app.issuer_notices import parse as P

MAX_PDF_PAGES = 12
MORE_WORDS = re.compile(r"news|mitteilung|meldung|publication|veröffentlichung|announcement|corporate governance|"
                        r"governance|share|aktie|regulatory|pflicht", re.I)


class Blocked(Exception):
    pass


@dataclass
class Result:
    company: dict
    status: str = "none"
    detail: str = ""
    listings: list[tuple[str, str, str]] = field(default_factory=list)   # (kind, url, found_via)
    listing_status: dict[str, str] = field(default_factory=dict)
    docs: list[tuple[str, str, int]] = field(default_factory=list)      # (url, status, records)
    dd: list[tuple[str, dict]] = field(default_factory=list)            # (source url, transaction)
    vr: list[tuple[str, dict]] = field(default_factory=list)            # (source url, holding)


def text_of(raw: bytes, ctype: str | None) -> str:
    """Plain text of an HTML page or a PDF (first pages)."""
    if raw[:5] == b"%PDF-" or (ctype or "").startswith("application/pdf"):
        import pdfplumber
        try:
            with pdfplumber.open(io.BytesIO(raw)) as pdf:
                return "\n".join((pg.extract_text() or "") for pg in pdf.pages[:MAX_PDF_PAGES])
        except Exception:  # noqa: BLE001 - a broken PDF is one unreadable notice
            return ""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(raw, "lxml")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    return soup.get_text("\n")


def published_on(text: str):
    """Publication stamp of an EQS-style page ('09.09.2026 / 16:24'), else None."""
    m = re.search(r"(\d{1,2}\.\d{1,2}\.\d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})\s*/\s*\d{1,2}:\d{2}", text)
    return P.parse_date(m.group(1)) if m else None


def get(url: str) -> tuple[bytes, str | None]:
    if not robots_allows(url):
        raise Blocked(f"robots.txt disallows {url}")
    raw, ctype, _ = download(url)
    return raw, ctype


def get_html(url: str) -> str | None:
    try:
        raw, ctype = get(url)
    except (httpx.HTTPError, ValueError) as e:
        if isinstance(e, httpx.HTTPStatusError) and e.response.status_code in (401, 403, 429):
            raise Blocked(f"HTTP {e.response.status_code} at {url} (bot protection or login)") from e
        return None
    if ctype and "html" not in ctype and "xml" not in ctype:
        return None
    return raw.decode("utf-8", "replace")


def sitemap_urls(home: str, limit_maps: int = 4) -> list[str]:
    """Page addresses from the sitemaps robots.txt names (sitemap indexes followed one level, gz skipped)."""
    parts = urllib.parse.urlsplit(home)
    base = f"{parts.scheme}://{parts.netloc}"
    robots_allows(base + "/")
    rtxt = ingest_ir._robots.get(base, "")
    maps = [urllib.parse.urljoin(base + "/", m) for m in re.findall(r"(?im)^\s*sitemap\s*:\s*(\S+)", rtxt)] or [base + "/sitemap.xml"]
    locs: list[str] = []
    seen = 0
    queue = list(maps)
    while queue and seen < limit_maps:
        sm = queue.pop(0)
        if sm.endswith(".gz") or not robots_allows(sm):
            continue
        seen += 1
        try:
            raw, _ = get(sm)
        except (httpx.HTTPError, ValueError, Blocked):
            continue
        found = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", raw.decode("utf-8", "replace"))
        if b"<sitemapindex" in raw[:2000]:
            # prefer child sitemaps that look like investor or English pages
            found.sort(key=lambda u: (not re.search(r"investor|ir|en", u, re.I), len(u)))
            queue.extend(found[:limit_maps])
        else:
            locs.extend(u.replace("&amp;", "&") for u in found)
    return locs


def discover(company: dict, deadline: float) -> Result:
    """Listing pages of managers' transactions and voting-rights notifications on the issuer's own site."""
    res = Result(company)
    home = company.get("homepage_url")
    if not home:
        res.status = "no_homepage"
        return res
    try:
        html = get_html(home)
        if html is None:
            res.status, res.detail = "unreachable", f"homepage {home} not readable"
            return res
        found = {"dd": [], "vr": []}

        def add(cands: dict[str, list[str]], via: str):
            for kind, urls in cands.items():
                for u in urls:
                    if u not in [x for x, _ in found[kind]]:
                        found[kind].append((u, via))

        add(P.listing_candidates(html, home, home), "home")
        # the investor-relations pages the application already knows for the issuer (companies.ir_url, the IR page
        # of the DE index list and report discovery) come first: homepages often link IR only by JavaScript menus
        irs = list(dict.fromkeys(u for u in company.get("ir_starts") or [] if u and u.rstrip("/") != home.rstrip("/")))[:3]
        irs += [u for u in P.ir_pages(html, home, home) if u not in irs]
        level2: list[str] = []
        if not (found["dd"] and found["vr"]):
            for u in irs:
                if time.monotonic() > deadline:
                    break
                h = get_html(u)
                if h:
                    add(P.listing_candidates(h, u, home), "ir")
                    level2 += [x for x, t in P.links(h, u) if P.same_site(x, home) and not P.is_pdf(x)
                               and MORE_WORDS.search(t) and x not in irs and x not in level2]
        if not (found["dd"] and found["vr"]):
            for u in level2[:3]:
                if time.monotonic() > deadline:
                    break
                h = get_html(u)
                if h:
                    add(P.listing_candidates(h, u, home), "ir2")
        if not (found["dd"] and found["vr"]) and jsrender.enabled():
            rendered_nav(company, home, irs, add, deadline)
        if not (found["dd"] and found["vr"]) and time.monotonic() < deadline:
            for u in sitemap_urls(home):
                path = urllib.parse.unquote(urllib.parse.urlsplit(u).path)
                if not P.same_site(u, home) or P.NOT_NOTICE.search(path):
                    continue
                for kind, rx in (("dd", P.DD_WORDS), ("vr", P.VR_WORDS)):
                    if not found[kind] and rx.search(path.replace("-", " ")) and path.count("/") <= 6:
                        found[kind].append((u, "sitemap"))
        for kind in ("dd", "vr"):
            # one language is enough when the site offers both: prefer English, keep at most 3 pages per kind
            pages = sorted(found[kind], key=lambda x: ("/de/" in x[0] or "/de-" in x[0] or "dbg-de" in x[0], len(x[0])))[:3]
            res.listings += [(kind, u, via) for u, via in pages]
        kinds = {k for k, _, _ in res.listings}
        res.status = "found" if kinds == {"dd", "vr"} else "partial" if kinds else "none"
        res.detail = ", ".join(f"{k}:{len([1 for x in res.listings if x[0] == k])}" for k in ("dd", "vr"))
    except Blocked as e:
        res.status, res.detail = "robots_blocked", str(e)[:300]
    except httpx.HTTPError as e:
        res.status, res.detail = "unreachable", f"{e.__class__.__name__}: {e}"[:300]
    return res


def rendered_nav(company: dict, home: str, irs: list[str], add, deadline: float) -> None:
    """Listing pages linked only from menus that scripts build: the rendered homepage and first IR page (asked for
    when not rendered yet; app.jsrender), and the IR pages linked from them (read as static HTML)."""
    for u in [home] + irs[:1]:
        rendered = jsrender.cached(u)
        jsrender.request(u, "nav", company.get("id"))  # asked for (or kept due) either way
        if rendered is None:
            continue
        add(P.listing_candidates(rendered, u, home), "rendered")
        for v in P.ir_pages(rendered, u, home)[:2]:
            if v in irs or time.monotonic() > deadline:
                continue
            h = get_html(v)
            if h:
                add(P.listing_candidates(h, v, home), "rendered-ir")


def listing_html(url: str, static: str, kind: str, nav: set[str], listing_urls: set[str], company_id: str | None) -> tuple[str, str]:
    """The HTML to read for a listing page: the static HTML, or (JSRENDER=1) the rendered DOM when the static HTML has
    neither a notice nor a link to one (a list filled by JavaScript). Returns (html, 'static' | 'rendered' | 'requested')."""
    if not jsrender.enabled() or P.doc_links(static, url, kind, nav, listing_urls):
        return static, "static"
    text = text_of(static.encode(), "text/html")
    if P.parse_dd(text) or P.parse_vr(text) or (kind == "dd" and P.parse_dd_table(static)):
        return static, "static"
    rendered = jsrender.cached(url)
    jsrender.request(url, "notices", company_id)  # asked for, or kept due for the next re-render
    return (rendered, "rendered") if rendered else (static, "requested")


def read_notices(res: Result, known: set[str], deadline: float, docs_per_page: int) -> Result:
    """Read every listing page, then the notices it links to that were not read before."""
    company = res.company
    home = company["homepage_url"]
    lei = company.get("lei")
    listing_urls = {u for _, u, _ in res.listings}
    nav: set[str] = set()
    try:
        h = get_html(home)
        nav = {u.split("#")[0] for u, _ in P.links(h or "", home)}
    except Blocked:
        pass
    for kind, url, _via in res.listings:
        if time.monotonic() > deadline:
            res.listing_status[url] = "deadline"
            continue
        try:
            html = get_html(url)
        except Blocked as e:
            res.listing_status[url] = f"blocked: {e}"[:200]
            continue
        if html is None:
            res.listing_status[url] = "unreadable"
            continue
        html, how = listing_html(url, html, kind, nav - listing_urls, listing_urls, company.get("id"))
        own = _parse(text_of(html.encode(), "text/html"), url, lei, res)
        table = _parse_table(html, url, res) if own == 0 and kind == "dd" else 0
        own += table
        # a table of every transaction is the issuer's own list of the notices it links: they are not read again
        docs = [] if table else [d for d in P.doc_links(html, url, kind, nav - listing_urls, listing_urls) if d not in known]
        res.listing_status[url] = f"ok: {own} on page{' (table)' if table else ''}, {len(docs)} new links" + {
            "static": "", "rendered": " (rendered)", "requested": " (rendering requested)"}[how]
        for d in docs[:docs_per_page]:
            if time.monotonic() > deadline:
                break
            known.add(d)
            try:
                raw, ctype = get(d)
            except Blocked:
                res.docs.append((d, "robots", 0))
                continue
            except (httpx.HTTPError, ValueError) as e:
                res.docs.append((d, f"failed: {e.__class__.__name__}"[:60], 0))
                continue
            n = _parse(text_of(raw, ctype), d, lei, res)
            res.docs.append((d, "parsed" if n > 0 else "other_issuer" if n < 0 else "no_notice", max(n, 0)))
    return res


def _parse_table(html: str, url: str, res: Result) -> int:
    """Managers' transactions listed as table rows on the issuer's own listing page (app.issuer_notices.parse.parse_dd_table)."""
    n = 0
    for tx in P.parse_dd_table(html):
        tx["published_on"] = None
        res.dd.append((url, tx))
        n += 1
    return n


def without_known(cur, cid: str, items: list[tuple[str, dict]]) -> list[tuple[str, dict]]:
    """Table rows of a transaction already stored from its notice (same person and day, quantity within 1 %): the
    notice's figures stay; the table row would only differ by rounding."""
    if not any(tx.get("from_table") for _, tx in items):
        return items
    have: dict[tuple[str, object], list[float | None]] = {}
    tables = list({u for u, tx in items if tx.get("from_table")})
    for r in cur.execute("""select person_name, transaction_date, shares from insider_transactions
                            where company_id = %s and regulator = 'MAR' and (source_url is null or source_url <> all(%s::text[]))""",
                         (cid, tables)).fetchall():
        have.setdefault((P.name_key(r["person_name"]), r["transaction_date"]), []).append(
            float(r["shares"]) if r["shares"] is not None else None)

    def known(tx: dict) -> bool:
        for s in have.get((P.name_key(tx["person_name"]), tx["transaction_date"]), []):
            if s is None or tx.get("shares") is None or abs(s - tx["shares"]) <= 0.01 * max(abs(s), 1.0):
                return True
        return False
    return [(u, tx) for u, tx in items if not (tx.get("from_table") and known(tx))]


def _parse(text: str, url: str, lei: str | None, res: Result) -> int:
    """Parse one text; returns notices found (-1 if all named another issuer)."""
    pub = published_on(text)
    n = other = 0
    for tx in P.parse_dd(text):
        if lei and tx.get("issuer_lei") and tx["issuer_lei"] != lei:
            other += 1
            continue
        tx["published_on"] = pub
        res.dd.append((url, tx))
        n += 1
    for vr in P.parse_vr(text):
        if lei and vr.get("issuer_lei") and vr["issuer_lei"] != lei:
            other += 1
            continue
        vr["published_on"] = pub
        res.vr.append((url, P.with_threshold(vr, "WpHG")))
        n += 1
    return -1 if (other and not n) else n


# ── database ──────────────────────────────────────────────────────────────────

def companies(conn, index: list[str] | None, slug: str | None, rediscover_days: int, listed: bool = False) -> list[dict]:
    # JSRENDER=1: an issuer whose homepage or IR page was rendered after its last discovery is looked at again now
    rendered = ("""or (s.status in ('none', 'partial') and exists (select 1 from rendered_pages r where r.company_id = c.id
                   and r.status = 'ok' and 'nav' = any(r.purposes) and r.rendered_at > s.discovered_at))"""
                if jsrender.enabled() and conn.execute("select to_regclass('rendered_pages') is not null as t").fetchone()["t"] else "")
    rows = conn.execute(
        """select c.id::text as id, c.slug, c.name, c.lei, c.homepage_url, s.status, s.discovered_at,
                  (s.discovered_at is null or s.discovered_at < now() - make_interval(days => %(d)s)
                   or (s.status in ('none', 'partial', 'unreachable') and s.discovered_at < now() - make_interval(days => least(%(d)s, 7)))
                   """ + rendered + """) as stale
           from companies c left join issuer_notice_sites s on s.company_id = c.id
           where c.merged_into_id is null and c.homepage_url is not null
             and (%(slug)s::text is null or c.slug = %(slug)s)
             and (%(slug)s::text is not null or %(idx)s::text[] is null
                  or exists (select 1 from index_members m where m.company_id = c.id and m.index_code = any(%(idx)s::text[]))
                  or (%(listed)s and exists (select 1 from de_listed l where l.company_id = c.id)))
           order by exists (select 1 from index_members m where m.company_id = c.id) desc,
                    s.discovered_at nulls first, c.name""",
        {"d": rediscover_days, "slug": slug, "idx": index, "listed": listed}).fetchall()
    out = [dict(r) for r in rows]
    starts = ir_starts(conn)
    for c in out:
        c["ir_starts"] = starts.get(c["id"], [])
    return out


def ir_starts(conn) -> dict[str, list[str]]:
    """company id -> investor-relations start pages known to the application (the same start addresses as consensus
    discovery: companies.ir_url and the DE index list's IR pages), homepages left out."""
    try:
        from app.consensus.discover import load_companies
        rows = load_companies(conn)
        conn.commit()
    except Exception:  # noqa: BLE001 - without the list the homepage alone is the start, as before
        conn.rollback()
        return {}
    out: dict[str, list[str]] = {}
    for c in rows:
        if c.get("company_id"):
            home = (c.get("homepage_url") or "").rstrip("/")
            out[c["company_id"]] = [u for u in c.get("starts", []) if u and u.rstrip("/") != home and IR_HINT.search(u)]
    return out


IR_HINT = re.compile(r"investor|/ir(?:/|$|\.)|//ir\.|anleger|aktionaer|aktionär|shareholder", re.I)


def save(conn, res: Result) -> tuple[int, int]:
    cid = res.company["id"]
    with conn.cursor() as cur:
        if res.status != "cached":
            cur.execute("""insert into issuer_notice_sites (company_id, status, detail, discovered_at) values (%s,%s,%s,now())
                           on conflict (company_id) do update set status = excluded.status, detail = excluded.detail,
                           discovered_at = excluded.discovered_at""", (cid, res.status, res.detail))
            cur.execute("delete from issuer_notice_pages where company_id = %s", (cid,))
            cur.executemany("""insert into issuer_notice_pages (company_id, kind, url, found_via) values (%s,%s,%s,%s)
                               on conflict do nothing""", [(cid, k, u, v) for k, u, v in res.listings])
        cur.executemany("update issuer_notice_pages set last_checked_at = now(), last_status = %s where company_id = %s and url = %s",
                        [(st, cid, u) for u, st in res.listing_status.items()])
        cur.executemany("""insert into issuer_notice_docs (company_id, url, status, records) values (%s,%s,%s,%s)
                           on conflict (company_id, url) do update set status = excluded.status, records = excluded.records,
                           fetched_at = now()""", [(cid, u, st, n) for u, st, n in res.docs])
        n_dd = insert_dd(cur, cid, without_known(cur, cid, res.dd), "issuer_ir")
        n_vr = insert_vr(cur, cid, [(u, r) for u, r in res.vr], "issuer_ir", "WpHG")
    conn.commit()
    return n_dd, n_vr


def insert_dd(cur, cid: str, items: list[tuple[str, dict]], source: str) -> int:
    rows = []
    for url, tx in items:
        key = tx.get("source_row") or P.dd_key(cid, tx)
        rows.append((cid, "MAR Art. 19", tx.get("published_on") or tx.get("transaction_date"), tx["person_name"][:300],
                     (P.relationship(tx) or None), tx.get("transaction_date"), tx.get("code"),
                     (tx.get("instrument") or None), tx.get("shares"), tx.get("price"), tx.get("acquired_disposed"),
                     bool(tx.get("is_derivative")), key, "MAR", source, url, tx.get("isin"), tx.get("currency"), tx.get("value"),
                     tx.get("venue"), (tx.get("nature") or None) and tx["nature"][:200], tx.get("notice_id")))
    if not rows:
        return 0
    cur.executemany(
        """insert into insider_transactions (company_id, form, filed_on, person_name, relationship, transaction_date,
               transaction_code, security_title, shares, price, acquired_disposed, is_derivative, source_row, regulator, source,
               source_url, isin, currency, volume, venue, nature, accession)
           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           on conflict (source_row) do update set source_url = coalesce(insider_transactions.source_url, excluded.source_url)""",
        rows)
    return len(rows)


PCT_FIELDS = ("voting_rights_pct", "instruments_pct", "total_pct", "capital_pct", "previous_voting_rights_pct", "previous_total_pct")


def plausible_vr(r: dict) -> bool:
    """A notification whose percentages are not all between 0 and 100 was misread (e.g. a share count taken for a
    percentage): it is not stored rather than shown with a wrong number (and it overflowed numeric(9,5))."""
    return all(r.get(k) is None or 0 <= float(r[k]) <= 100 for k in PCT_FIELDS)


def insert_vr(cur, cid: str, items: list[tuple[str, dict]], source: str, regulator: str) -> int:
    rows = []
    for url, r in items:
        if not plausible_vr(r):
            continue
        rows.append((cid, r["holder_name"], r.get("holder_seat"), r.get("threshold_date"), r.get("published_on"),
                     r.get("voting_rights_pct"), r.get("instruments_pct"), r.get("total_pct"), r.get("capital_pct"),
                     r.get("previous_voting_rights_pct"), r.get("previous_total_pct"), r.get("threshold_crossed"), r.get("direction"),
                     r.get("total_voting_rights"), bool(r.get("correction")), regulator, source, url,
                     r.get("notice_key") or P.vr_key(cid, r)))
    if not rows:
        return 0
    cur.executemany(
        """insert into major_holdings (company_id, holder_name, holder_seat, threshold_date, published_on, voting_rights_pct,
               instruments_pct, total_pct, capital_pct, previous_voting_rights_pct, previous_total_pct, threshold_crossed, direction,
               total_voting_rights, is_correction, regulator, source, source_url, notice_key)
           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           on conflict (notice_key) do update set published_on = coalesce(major_holdings.published_on, excluded.published_on)""",
        rows)
    return len(rows)


def run(conn, index: list[str] | None, slug: str | None, max_minutes: float, docs_per_page: int = 15,
        rediscover_days: int = 30, workers: int = 6, listed: bool = False) -> dict:
    deadline = time.monotonic() + max_minutes * 60
    todo = companies(conn, index, slug, rediscover_days, listed)
    known: dict[str, set[str]] = {}
    for r in conn.execute("select company_id::text as c, url from issuer_notice_docs").fetchall():
        known.setdefault(r["c"], set()).add(r["url"])
    cached: dict[str, list] = {}
    for r in conn.execute("select company_id::text as c, kind, url, found_via from issuer_notice_pages").fetchall():
        cached.setdefault(r["c"], []).append((r["kind"], r["url"], r["found_via"]))
    conn.commit()  # no transaction stays open while the threads read websites; save() commits per company

    def one(c: dict) -> Result:
        try:
            return _one(c)
        except Exception as e:  # noqa: BLE001 - one website must not end the run for every other issuer
            return Result(c, status="unreachable", detail=f"error {type(e).__name__}: {str(e)[:150]}")

    def _one(c: dict) -> Result:
        if not c["stale"] and c["status"] in ("found", "partial"):
            res = Result(c, status="cached", listings=cached.get(c["id"], []))
        elif not c["stale"]:
            return Result(c, status="cached")
        else:
            res = discover(c, deadline)
        if res.listings:
            read_notices(res, known.setdefault(c["id"], set()), deadline, docs_per_page)
        return res

    stats = {"companies": 0, "dd": 0, "vr": 0, "status": {}}
    with ThreadPoolExecutor(workers) as ex:
        futs = [ex.submit(one, c) for c in todo]
        for f in as_completed(futs):
            res = f.result()
            n_dd, n_vr = save(conn, res)
            stats["companies"] += 1
            stats["dd"] += n_dd
            stats["vr"] += n_vr
            st = res.status if res.status != "cached" else (res.company.get("status") or "cached")
            stats["status"][st] = stats["status"].get(st, 0) + 1
            print(f"  {st:15} {res.company['name'][:45]:45} listings={len(res.listings)} docs={len(res.docs)} "
                  f"dd={n_dd} vr={n_vr} {res.detail[:90]}", flush=True)
    return stats
