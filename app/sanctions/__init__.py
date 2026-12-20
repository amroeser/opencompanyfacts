"""Sanctions and export-control screening against the official lists.

    .venv/bin/python -m app.sanctions run                    # read every list (daily job), store the delta, screen, notify
    .venv/bin/python -m app.sanctions run --lists ofac_sdn,eu_fsf --from-dir DIR   # files from a folder (<list_key>.<ext>)
    .venv/bin/python -m app.sanctions run --force            # apply removals the guard withheld
    .venv/bin/python -m app.sanctions screen [--company SLUG] # screening only
    .venv/bin/python -m app.sanctions status

Lists (app/sanctions/sources.py, with licence, terms and robots.txt notes): OFAC SDN and the OFAC consolidated non-SDN
lists (US Treasury), the US Consolidated Screening List without its Treasury lists (BIS Entity List, Denied Persons,
Unverified, Military End User, State Department ITAR debarred and nonproliferation sanctions), the EU Financial Sanctions
File, the UK Sanctions List (FCDO) and the UN Security Council Consolidated List. SANCTIONS_LISTS (Settings › Data
sources, else the environment) limits the run to some of them.

Each list is read once a day; a file whose SHA-256 is unchanged is not parsed again. Records are normalised
(app/sanctions/normalize.py, app/sanctions/parse.py), stored with their history (app/sanctions/store.py: added, removed,
modified, relisted, each with its date) and matched (app/sanctions/screen.py). An identifier match is a hit: red flag
(app/red_flags.py) and webhook event sanctions.match (app/sanctions/notify.py). A name match is a hint, unchecked.
Everything here is an automatic screening aid, not legal advice; the official lists decide. The tables are never exported.
"""
from __future__ import annotations

import hashlib
import json
import logging
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from app.db import connect
from app.sanctions import parse, screen, store
from app.sanctions.sources import LISTS, MAX_BYTES, PAUSE_S, TIMEOUT_S, ListSpec, selected

log = logging.getLogger("sanctions")
EXT = {"ofac": "xml", "csl": "csv", "eu": "xml", "uk": "xml", "un": "xml"}


def _ua() -> str:
    from app.core.source_keys import get_key
    contact = get_key("SEC_USER_AGENT")  # the operator's declared contact, reused for all public sources
    return f"opencompanyfacts/0.1 ({contact})" if contact else "opencompanyfacts/0.1 (self-hosted research instance)"


def _crawl_delay(url: str, ua: str) -> float:
    from app import robots, robots_gate
    try:
        return float(robots.crawl_delay(robots_gate.robots_text(url, ua), ua) or 0)
    except Exception:  # noqa: BLE001 - no robots.txt answer: the fixed pause applies
        return 0.0


def download(client: httpx.Client, spec: ListSpec) -> bytes:
    """The list file (redirects followed, each hop checked by app.robots_gate); at most MAX_BYTES."""
    buf = bytearray()
    with client.stream("GET", spec.url) as r:
        r.raise_for_status()
        for chunk in r.iter_bytes():
            buf += chunk
            if len(buf) > MAX_BYTES:
                raise ValueError(f"{spec.key}: file larger than {MAX_BYTES} bytes")
    return bytes(buf)


def _records(spec: ListSpec, data: bytes, cn) -> list[dict]:
    return list(parse.PARSERS[spec.fmt](data, cn))


def ingest(specs: list[ListSpec], from_dir: str | None = None, force: bool = False) -> dict:
    out: dict[str, dict] = {}
    today = datetime.now(UTC).date()
    last_fetch: dict[str, float] = {}
    ua = _ua()
    with connect() as conn, httpx.Client(headers={"User-Agent": ua}, timeout=TIMEOUT_S, follow_redirects=True) as client:
        cn = screen.countries(conn)
        for spec in specs:
            try:
                if from_dir:
                    data = (Path(from_dir) / f"{spec.key}.{EXT[spec.fmt]}").read_bytes()
                else:
                    host = urlsplit(spec.url).hostname or ""
                    wait = max(PAUSE_S, _crawl_delay(spec.url, ua)) - (time.monotonic() - last_fetch.get(host, -1e9))
                    if wait > 0:
                        time.sleep(wait)
                    data = download(client, spec)
                    last_fetch[host] = time.monotonic()
                sha = hashlib.sha256(data).hexdigest()
                prev = conn.execute("select sha256, status from sanctions_lists where list_key = %s", (spec.key,)).fetchone()
                if prev and prev["sha256"] == sha and prev["status"] == "ok" and not force:
                    store.mark(conn, spec, "ok")
                    out[spec.key] = {"status": "unchanged"}
                    continue
                recs = _records(spec, data, cn)
                out[spec.key] = store.apply(conn, spec, recs, today, sha, force=force)
                if out[spec.key]["status"] == "withheld":
                    log.error("sanctions %s: %d removals withheld (more than %.0f %% of the list); check the file or run with --force",
                              spec.key, out[spec.key]["withheld"], store.MAX_REMOVED_SHARE * 100)
            except (httpx.HTTPError, OSError, ValueError, SyntaxError) as e:
                conn.rollback()
                store.mark(conn, spec, "failed", f"{e.__class__.__name__}: {e}"[:300])
                out[spec.key] = {"status": "failed", "error": str(e)[:200]}
                log.error("sanctions %s: %s", spec.key, e)
    return out


def run_screen(company_ids: list[str] | None = None) -> dict:
    from app import red_flags
    from app.sanctions import notify
    with connect() as conn:
        entries = screen.load_entries(conn)
        subjects = screen.load_subjects(conn, company_ids)
        rows = screen.screen(subjects, entries)
        res = store_and_notify(conn, rows, company_ids, notify)
    if res["changed"]:
        red_flags.run(res["changed"], skip_signals=True)
    return {k: v for k, v in res.items() if k != "new_hard"} | {"subjects": len(subjects), "entries": len(entries)}


def store_and_notify(conn, rows, company_ids, notify) -> dict:
    res = screen.store(conn, rows, company_ids)
    res["webhook_deliveries"] = notify.enqueue(conn, res["new_hard"])
    conn.commit()
    return res


def status() -> list[dict]:
    with connect() as conn:
        return conn.execute(
            """select list_key, authority, status, entries, fetched_at::text, checked_at::text, error from sanctions_lists
               order by list_key""").fetchall()


def _arg(argv: list[str], name: str) -> str | None:
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else None


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    cmd = argv[0] if argv else "run"
    if cmd == "status":
        print(json.dumps(status(), indent=1, default=str))
        return 0
    if cmd == "run":
        from app.core.source_keys import get_key
        keys = _arg(argv, "--lists")
        specs = selected(keys if keys else get_key("SANCTIONS_LISTS"))
        res = ingest(specs, _arg(argv, "--from-dir"), "--force" in argv)
        print(json.dumps({"lists": res}, default=str))
        if "--skip-screen" not in argv:
            print(json.dumps({"screen": run_screen()}, default=str))
        return 1 if any(r.get("status") == "failed" for r in res.values()) else 0
    if cmd == "screen":
        slug = _arg(argv, "--company")
        ids = None
        if slug:
            with connect() as conn:
                ids = [r["id"] for r in conn.execute("select id::text from companies where slug = any(%s)", (slug.split(","),)).fetchall()]
        print(json.dumps(run_screen(ids), default=str))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


__all__ = ["LISTS", "ingest", "main", "run_screen"]
