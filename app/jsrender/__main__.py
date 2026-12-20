"""python -m app.jsrender [--max-minutes 40] [--limit 150] [--url URL] [--dry-run]

One run of the optional rendering job (see app/jsrender/__init__.py): the pages the static jobs asked for that are due
are rendered in headless Chromium, one at a time, and the DOM is stored in rendered_pages; then the browser is closed
and the process exits. --url renders one address and prints the result without storing it.
"""
from __future__ import annotations

import resource
import sys
import time
import urllib.parse
from datetime import datetime, timezone

from app.jsrender import policy as P


def arg(name: str, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def interleave(rows: list[dict]) -> list[dict]:
    """Round-robin over hosts, so the host delay of one site overlaps the work on the next. Pure."""
    by_host: dict[str, list[dict]] = {}
    for r in rows:
        by_host.setdefault(urllib.parse.urlsplit(r["url"]).netloc, []).append(r)
    out: list[dict] = []
    queues = list(by_host.values())
    while queues:
        for q in list(queues):
            out.append(q.pop(0))
            if not q:
                queues.remove(q)
    return out


DUE_SQL = """select url, purposes, company_id::text as company_id from rendered_pages
             where requested_at > now() - make_interval(days => %(ttl)s) and (next_due is null or next_due <= now())
             order by next_due nulls first, requested_at desc limit %(limit)s"""


def save(conn, row: dict, res, now: datetime) -> None:
    purpose = P.cadence(row["purposes"])
    conn.execute("set local lock_timeout = '5s'")
    conn.execute(
        """update rendered_pages set rendered_at = now(), next_due = %s, status = %s, detail = %s, final_url = %s,
                  html = %s, data_urls = %s, requests = %s, blocked = %s, render_ms = %s where url = %s""",
        (P.next_due(purpose, res.status, now), res.status, res.detail[:500], res.final_url,
         res.html if res.status == "ok" else None, res.data_urls or None, res.requests, sum(res.blocked.values()),
         res.ms, row["url"]))
    conn.commit()


def usage() -> str:
    """CPU-seconds and peak memory of the run: the container's cgroup (job + browser + every renderer process) when
    readable, else this process and its waited-for children."""
    out = []
    try:
        stat = dict(line.split() for line in open("/sys/fs/cgroup/cpu.stat"))
        out.append(f"container cpu {int(stat['usage_usec']) / 1e6:.1f} s")
        out.append(f"container peak memory {int(open('/sys/fs/cgroup/memory.peak').read()) / 2**20:.0f} MiB")
    except (OSError, KeyError, ValueError):
        pass
    me, kids = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
    out.append(f"job {me.ru_utime + me.ru_stime:.1f} s cpu / {me.ru_maxrss / 1024:.0f} MiB, "
               f"browser {kids.ru_utime + kids.ru_stime:.1f} s / largest process {kids.ru_maxrss / 1024:.0f} MiB")
    return "; ".join(out)


def main() -> int:
    try:
        from app.jsrender.render import Renderer
        import playwright  # noqa: F401
    except ImportError:
        print("playwright is not installed in this image: nothing rendered (use the jsrender image)")
        return 0
    started = time.monotonic()
    if arg("--url"):
        with Renderer() as R:
            res = R.render(arg("--url"))
        print(f"{res.status} {res.detail} final={res.final_url} requests={res.requests} blocked={res.blocked} "
              f"{res.ms} ms html={len(res.html or '')} data={res.data_urls}")
        if "--html" in sys.argv and res.html:
            print(res.html)
        print(usage())
        return 0
    from app.db import connect

    deadline = started + float(arg("--max-minutes", "40")) * 60
    with connect() as conn:
        conn.execute("set lock_timeout = '5s'")
        purged = conn.execute("delete from rendered_pages where requested_at < now() - make_interval(days => %s)",
                              (P.PURGE_DAYS,)).rowcount
        rows = interleave([dict(r) for r in conn.execute(DUE_SQL, {"ttl": P.REQUEST_TTL_DAYS,
                                                                    "limit": int(arg("--limit", "150"))}).fetchall()])
        conn.commit()   # no transaction stays open while pages are rendered
        print(f"{len(rows)} pages due, {purged} old rows purged", flush=True)
        if not rows:
            return 0
        stats: dict[str, int] = {}
        with Renderer() as R:
            for row in rows:
                if time.monotonic() > deadline:
                    print("time budget reached; the rest is due next run", flush=True)
                    break
                res = R.render(row["url"])
                stats[res.status] = stats.get(res.status, 0) + 1
                print(f"  {res.status:15} {res.ms / 1000:5.1f}s req={res.requests:3} blocked={sum(res.blocked.values()):3} "
                      f"{row['url'][:110]} {res.detail[:80]}", flush=True)
                if "--dry-run" not in sys.argv:
                    save(conn, row, res, datetime.now(timezone.utc))
    print(f"rendered: {stats} in {time.monotonic() - started:.0f} s; {usage()}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
