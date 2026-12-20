"""Which sources does robots.txt close for us? Once a day, shown under Data > Data status.

    .venv/bin/python -m app.blocked_sources            # check and store
    .venv/bin/python -m app.blocked_sources --dry-run  # check and print, store nothing

Two lists:
- source_checks: every address family in app/source_targets.json and app/regulation/sources.py, checked against
  the robots.txt of its host (one small request per host and day);
- robots_blocks: requests that app/robots_gate.py really stopped (host, start of the path, job, day), written by note().
The exit code is 1 when a source in use became closed since the last check, so the worker log shows an error once.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import urllib.parse
from datetime import UTC, date, datetime
from pathlib import Path

from app import robots, robots_gate

KEEP_DAYS = 90
MAX_NOTES = 500                 # per process: a crawler must not fill the table
_noted: set[tuple] = set()
_lock = threading.Lock()


def targets() -> list[dict]:
    rows = json.loads((Path(__file__).parent / "source_targets.json").read_text("utf-8"))["targets"]
    from app.regulation.sources import SOURCES
    for s in SOURCES:
        if s.enabled and not any(t["url"] == s.url for t in rows):
            rows.append({"url": s.url, "job": "regulation", "gives": s.name, **({"ua": "sec"} if s.options.get("sec") else {})})
    return rows


def short_path(path: str) -> str:
    """First two parts of a path: enough to recognise the source, no identifiers of single documents."""
    parts = [p for p in path.split("/") if p][:2]
    return ("/" + "/".join(parts))[:120]


def check(t: dict, ua: str) -> str:
    """allowed | exception | disallowed | unreachable"""
    if robots_gate.exception_for(t["url"]):
        return "exception"
    text = robots_gate.robots_text(t["url"], ua)
    if text == robots.DISALLOW_ALL:
        return "unreachable"
    return "allowed" if robots.can_fetch(text, ua, t["url"]) else "disallowed"


def job_name() -> str:
    spec = getattr(sys.modules.get("__main__"), "__spec__", None)
    name = (spec.name if spec else Path(sys.argv[0] or "?").stem).removesuffix(".__main__")
    return name.removeprefix("app.")[:60]


def note(url: str, why: str = "robots.txt") -> None:
    """Called by the gate when it stops a request. Never fails and never repeats itself within a process and day."""
    p = urllib.parse.urlsplit(url)
    key = ((p.hostname or "").lower(), short_path(p.path), job_name(), date.today())
    with _lock:
        if key in _noted or len(_noted) >= MAX_NOTES:
            return
        _noted.add(key)
    if os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("ROBOTS_NOTES_IN_TESTS"):
        return
    try:
        import psycopg

        from app.db import DSN
        with psycopg.connect(DSN, connect_timeout=3, options="-c statement_timeout=3000") as conn:
            conn.execute("""insert into robots_blocks (host, path, job, day) values (%s, %s, %s, %s)
                            on conflict (host, path, job, day) do update set runs = robots_blocks.runs + 1, last_at = now()""", key)
    except Exception:  # noqa: BLE001, S110 - bookkeeping must not change what the caller sees
        pass


def run(dry_run: bool = False) -> tuple[list[dict], list[dict]]:
    """(all rows, newly closed sources in use)"""
    from app.core.source_keys import get_key

    sec_ua = get_key("SEC_USER_AGENT") or robots_gate.__name__
    rows = []
    for t in targets():
        p = urllib.parse.urlsplit(t["url"])
        ua = sec_ua if t.get("ua") == "sec" else "opencompanyfacts/0.1 (open-source research project)"
        rows.append({"host": p.hostname, "path": p.path or "/", "job": t["job"], "gives": t["gives"], "alternative": t.get("alternative"),
                     "replaced": bool(t.get("replaced")), "state": check(t, ua)})
    if dry_run:
        return rows, [r for r in rows if r["state"] == "disallowed" and not r["replaced"]]
    from app.db import connect

    new = []
    with connect() as conn:
        old = {(r["host"], r["path"]): r["state"] for r in conn.execute("select host, path, state from source_checks").fetchall()}
        for r in rows:
            if r["state"] == "disallowed" and not r["replaced"] and old.get((r["host"], r["path"])) != "disallowed":
                new.append(r)
            conn.execute(
                """insert into source_checks (host, path, job, gives, alternative, replaced, state)
                   values (%(host)s, %(path)s, %(job)s, %(gives)s, %(alternative)s, %(replaced)s, %(state)s)
                   on conflict (host, path) do update set job = excluded.job, gives = excluded.gives, alternative = excluded.alternative,
                     replaced = excluded.replaced, checked_at = now(), state = excluded.state,
                     state_since = case when source_checks.state = excluded.state then source_checks.state_since else now() end""", r)
        conn.execute("delete from source_checks where not ((host, path) in (select * from unnest(%s::text[], %s::text[])))",
                     ([r["host"] for r in rows], [r["path"] for r in rows]))
        conn.execute("delete from robots_blocks where day < current_date - %s::int", (KEEP_DAYS,))
        conn.commit()
    return rows, new


def _in_language(c: dict, german: dict[tuple, dict]) -> dict:
    """A stored check with what it gives (and its replacement) in the request's language: the German texts are in
    source_targets.json (gives_de, alternative_de); a source without them (regulation sources: their names) stays as stored."""
    from app.i18n import lang
    t = german.get((c["host"], c["path"])) if lang() == "de" else None
    if not t:
        return dict(c)
    return {**c, "gives": t.get("gives_de") or c["gives"], "alternative": t.get("alternative_de") or c["alternative"]}


def status(conn) -> dict:
    """For GET /v1/data-status/sources."""
    checks = conn.execute("select * from source_checks order by state, host, path").fetchall()
    german = {}
    for t in json.loads((Path(__file__).parent / "source_targets.json").read_text("utf-8"))["targets"]:
        u = urllib.parse.urlsplit(t["url"])
        german[(u.hostname, u.path or "/")] = t
    stopped = conn.execute(
        """select host, path, job, sum(runs)::int as runs, max(last_at) as last_at from robots_blocks
           where day > current_date - 7 group by 1, 2, 3 order by max(last_at) desc limit 100""").fetchall()
    last = max((c["checked_at"] for c in checks), default=None)
    return {"checked_at": last, "stale": last is None or (datetime.now(UTC) - last).total_seconds() > 2 * 86400,
            "counts": {s: sum(c["state"] == s for c in checks) for s in ("allowed", "exception", "disallowed", "unreachable")},
            "blocked": [_in_language(c, german) for c in checks if c["state"] == "disallowed"],
            "unreachable": [_in_language(c, german) for c in checks if c["state"] == "unreachable"],
            "stopped_requests": [dict(s) for s in stopped]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    rows, new = run(a.dry_run)
    for r in rows:
        if r["state"] in ("disallowed", "unreachable"):
            print(f"{'replaced' if r['replaced'] else r['state']}: {r['host']}{r['path']} ({r['job']}: {r['gives']})"
                  + (f"; instead: {r['alternative']}" if r["alternative"] else ""))
    print(f"{len(rows)} sources checked, newly closed: {len(new)}")
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main())
