"""Pages that build their lists with JavaScript: rendered by an optional, separate job, read by the static jobs.

Many issuers publish voting-rights notifications, managers' transactions, press releases or their analyst consensus
only on pages whose list is filled by JavaScript after the page loads. The static jobs (app.issuer_notices, app.news,
app.consensus) read HTML only. With the capability flag JSRENDER=1 they additionally
- ask for a rendering when a page they need is empty in its static HTML (request(); a row in rendered_pages), and
- read the rendered DOM of such a page when one is stored (cached()), with the same parsers as the static HTML.
The rendering itself is done by `python -m app.jsrender` in the optional image docker/jsrender.Dockerfile
(Playwright + Chromium headless shell). It is not part of the stack: the container is started for one run (compose
profile "jsrender", e.g. nightly by the host's scheduler), renders the pages that are due, stores the DOM and exits;
no browser runs between runs. Without the image, or with JSRENDER unset, every job behaves exactly as before.

Order of preference (checked 2026-12-02):
(a) the JSON/XML endpoint a page loads: where the data comes from the issuer's own domain it is loaded *by the page*
    during rendering (subject to robots.txt like everything else) and its address is recorded (rendered_pages.data_urls);
    no per-site endpoint parsers are kept, because each CMS uses its own format. EQS's feeds and widget endpoints
    (irpages2.eqs.com, ir-api.eqs.com, eqs-cockpit.com, charts*.equitystory.com) are not used at all: EQS's terms
    forbid storing their content in databases without written consent (app.jsrender.policy.TERMS_EXCLUDED); in addition
    irpages2.eqs.com answers robots.txt with HTTP 503 (= disallow all per RFC 9309) and eqs-cockpit.com disallows /.
(b) rendering in headless Chromium (app.jsrender.render): honest User-Agent, no stealth plugins, robots.txt checked
    for every request the page makes (documents, frames, scripts, XHR/fetch) and for every redirect hop, at least 5 s
    between documents/data requests to one host (1 s between script files; a longer Crawl-delay wins), only documents,
    scripts and data requests are loaded (no images, fonts, styles, trackers or consent managers), at most 60 requests
    per page, and a page answered with 401/403/429 or a challenge page ends that host for the run (never solved or
    retried). Renderings are cached (rendered_pages) and redone only when due (app.jsrender.policy.CADENCE_DAYS).
"""
from __future__ import annotations

import os

PURPOSES = ("press", "notices", "consensus", "nav")


def enabled() -> bool:
    """The capability flag: JSRENDER=1 (or true/on/yes)."""
    return os.environ.get("JSRENDER", "").strip().lower() in ("1", "true", "on", "yes")


def _connect():
    from app.db import connect
    return connect()


def request(url: str, purpose: str, company_id: str | None = None) -> bool:
    """Ask for a rendering of url (idempotent; refreshes the request time so the page stays due). Own short
    connection and transaction, so it is safe from worker threads and never extends a caller's transaction.
    Returns False when the flag is off or the table is missing (migration 0059 not applied)."""
    if not enabled() or not url.startswith(("http://", "https://")) or purpose not in PURPOSES:
        return False
    import psycopg
    try:
        with _connect() as conn:
            conn.execute("set local lock_timeout = '5s'")
            conn.execute(
                """insert into rendered_pages (url, purposes, company_id) values (%s, array[%s], %s::uuid)
                   on conflict (url) do update set requested_at = now(),
                     purposes = case when %s = any(rendered_pages.purposes) then rendered_pages.purposes
                                     else rendered_pages.purposes || excluded.purposes end,
                     company_id = coalesce(rendered_pages.company_id, excluded.company_id)""",
                (url, purpose, company_id, purpose))
            conn.commit()
        return True
    except (psycopg.errors.UndefinedTable, psycopg.errors.LockNotAvailable, psycopg.OperationalError):
        return False


def ready(company_id: str, purpose: str) -> list[str]:
    """Pages asked for this company and purpose whose rendering is stored (status ok), newest first."""
    if not enabled():
        return []
    import psycopg
    try:
        with _connect() as conn:
            rows = conn.execute("""select url from rendered_pages where company_id = %s::uuid and %s = any(purposes)
                                   and status = 'ok' order by rendered_at desc limit 5""", (company_id, purpose)).fetchall()
            conn.commit()
        return [r["url"] for r in rows]
    except (psycopg.errors.UndefinedTable, psycopg.OperationalError):
        return []


def cached(url: str) -> str | None:
    """The stored rendered DOM of url (status ok), or None (flag off, never rendered, or nothing usable)."""
    if not enabled():
        return None
    import psycopg
    try:
        with _connect() as conn:
            row = conn.execute("select html from rendered_pages where url = %s and status = 'ok' and html is not null",
                               (url,)).fetchone()
            conn.commit()
        return row["html"] if row else None
    except (psycopg.errors.UndefinedTable, psycopg.OperationalError):
        return None
