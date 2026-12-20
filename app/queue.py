"""Priority job queue on the `jobs` table (Postgres, FOR UPDATE SKIP LOCKED; no Redis).

    .venv/bin/python -m app.queue status
    .venv/bin/python -m app.queue run --kind extract_facts --limit 200 [--max-seconds 3600]
    .venv/bin/python -m app.queue run --kind fetch_text --limit 50
    .venv/bin/python -m app.queue run --limit 100            # any kind, highest priority first
    .venv/bin/python -m app.queue retry-failed [--kind K]    # requeue failed jobs now

Kinds:
  extract_facts payload {filing_id, company_id}: package + xBRL-JSON -> statements + facts (phase A),
                 then standardised values + ratios for the company (phase B). Falls back to app.facts when
                 app.financials is not importable.
  load_company   payload {load_id, company_id}: every step for one company (app.company_load); one at a time.
  fetch_text     payload {filing_id, company_id}: report XHTML -> Markdown -> chunks (app.ingest_esef helpers).
                 Embeddings are added by `python -m app.embed` (idempotent; run after a batch).

Each job runs in its own transaction; a failure is retried with backoff (5 min, 20 min, 80 min …) up to 5 attempts,
then it is marked `dead`. Several workers may run at once (SKIP LOCKED).
"""
import argparse
import shutil
import sys
import time
import traceback
from collections import Counter

import psycopg
from psycopg.types.json import Jsonb

from app.db import connect
from app.storage import OBJECTS, drop_fact_cache

MAX_ATTEMPTS = 5


class Busy(Exception):
    """A handler cannot start now (another load is running): asked again later, the attempt does not count."""


def enqueue(conn, kind: str, payload: dict, dedupe_key: str, priority: int = 100) -> int:
    """Insert a job unless one with the same dedupe_key exists (done jobs are not repeated). Returns 1 if inserted."""
    res = conn.execute(
        """insert into jobs (kind, payload, dedupe_key, priority) values (%s,%s,%s,%s)
           on conflict (dedupe_key) do update set priority = greatest(jobs.priority, excluded.priority)
             where jobs.status in ('queued', 'failed')
           returning (xmax = 0) as inserted""",
        (kind, Jsonb(payload), dedupe_key, priority),
    ).fetchone()
    return 1 if res and res["inserted"] else 0


STALE_MINUTES = 30  # a job 'running' longer than this lost its worker (crash, DB restart) and is queued again


def requeue_stale(conn) -> int:
    return conn.execute(
        """update jobs set status = 'queued', locked_at = null, updated_at = now(),
                  last_error = coalesce(last_error, '') || 'worker lost; requeued' || chr(10)
           where status = 'running' and locked_at < now() - make_interval(mins => %s)""", (STALE_MINUTES,)).rowcount


def claim(conn, kind: str | None):
    return conn.execute(
        """update jobs set status = 'running', locked_at = now(), attempts = attempts + 1, updated_at = now()
           where id = (select id from jobs
                       where status in ('queued', 'failed') and run_after <= now() and (%s::text is null or kind = %s)
                       order by priority desc, run_after, created_at
                       for update skip locked limit 1)
           returning id::text, kind, payload, attempts""",
        (kind, kind),
    ).fetchone()


def finish(conn, job_id: str, ok: bool, attempts: int, error: str | None = None) -> None:
    if ok:
        conn.execute("update jobs set status = 'done', last_error = null, locked_at = null, updated_at = now() where id = %s", (job_id,))
    elif attempts >= MAX_ATTEMPTS:
        conn.execute("update jobs set status = 'dead', last_error = %s, locked_at = null, updated_at = now() where id = %s",
                     ((error or "")[-4000:], job_id))
    else:
        conn.execute(
            """update jobs set status = 'failed', last_error = %s, locked_at = null, updated_at = now(),
                      run_after = now() + make_interval(mins => 5 * power(4, %s - 1)::int) where id = %s""",
            ((error or "")[-4000:], attempts, job_id))


# ───────────────────────── handlers ─────────────────────────

def _filing(conn, filing_id: str) -> dict:
    f = conn.execute(
        """select f.id, f.company_id, f.source_filing_id, f.period_end::text, m.viewer_url, m.report_url, m.package_url,
                  m.json_url, m.published, m.date_added
           from filings f left join fxo_filing_meta m on m.filing_id = f.id where f.id = %s""", (filing_id,)).fetchone()
    if not f:
        raise LookupError(f"filing {filing_id} not found")
    return f


def handle_extract_facts(conn, payload: dict) -> str:
    f = _filing(conn, payload["filing_id"])
    try:
        from app.financials import extract as fin # statements, all facts, >=150 line items, ratios
    except ImportError:
        fin = None
    if fin is not None and f["package_url"]:  # packages carry the presentation linkbase; non-ESEF (e.g. UA IFRS) have none
        fin.ensure_template(conn)
        roles, facts = fin.phase_a(conn, {"id": f["id"], "company_id": f["company_id"], "source_filing_id": f["source_filing_id"]})
        stats = fin.phase_b(conn, str(f["company_id"]))
        fin.run_qc(conn, f["company_id"])  # flags for this company's new values
        freed = drop_fact_cache(f["source_filing_id"])  # disk-safe policy: xBRL-JSON + package are re-downloadable
        return f"{roles} statements, {facts} facts, {stats.get('values', 0)} values, cache {freed / 1e6:.1f} MB freed"
    from app import facts as legacy  # fallback: 14 line items
    legacy.seed_line_items(conn)
    wanted = {c: code for code, cs in legacy.CONCEPTS.items() for c in cs}
    n = legacy.process_filing(conn, {"id": f["id"], "company_id": f["company_id"], "source_filing_id": f["source_filing_id"],
                                     "period_end": f["period_end"], "json_url": f["json_url"]}, wanted)
    drop_fact_cache(f["source_filing_id"])
    if fin is not None:
        fin.run_qc(conn, f["company_id"])  # legacy values are ESEF values too: same flags
    return f"{n} line items (legacy)"


def handle_fetch_text(conn, payload: dict) -> str:
    from app import ingest_esef as esef
    f = _filing(conn, payload["filing_id"])
    if not f["report_url"]:
        raise LookupError("no report_url for this filing")
    pes = [r["period_end"] for r in conn.execute(
        """select f.period_end::text from filings f join sources s on s.id = f.source_id
           where f.company_id = %s and s.key = 'xbrl_org_esef'""", (f["company_id"],)).fetchall()]
    from app.ingest_fxo_all import annual_day
    attrs = {"fxo_id": f["source_filing_id"], "period_end": f["period_end"], "viewer_url": f["viewer_url"] or "",
             "report_url": f["report_url"],
             "published": f["published"].strftime("%Y-%m-%d %H:%M:%S") if f["published"] else None,
             "date_added": (f["date_added"] or f["published"]).strftime("%Y-%m-%d %H:%M:%S")}
    esef.ingest_filing(conn, str(f["company_id"]), {"attributes": attrs}, with_text=True, annual_mmdd=annual_day(pes))
    t = conn.execute("select char_count from filing_texts where filing_id = %s and is_current", (f["id"],)).fetchone()
    return f"{t['char_count'] if t else 0} chars"


def handle_load_company(conn, payload: dict) -> str:
    from app import company_load
    return company_load.handle(conn, payload)


HANDLERS = {"extract_facts": handle_extract_facts, "fetch_text": handle_fetch_text, "load_company": handle_load_company}


def busy(conn, job: dict, seconds: int) -> None:
    """Put a job back without counting the attempt: another load is running."""
    conn.execute("""update jobs set status = 'queued', locked_at = null, attempts = greatest(attempts - 1, 0), updated_at = now(),
                           run_after = now() + make_interval(secs => %s) where id = %s""", (seconds, job["id"]))


# ───────────────────────── runner ─────────────────────────

def run(kind: str | None, limit: int, max_seconds: float | None, min_free_gb: float = 0.0, idle_poll: float = 0) -> Counter:
    """Work the queue. A lost database connection (Postgres or Docker restart) does not end the worker:
    it reconnects with backoff for up to RECONNECT_MINUTES; the interrupted job is requeued by requeue_stale."""
    t0, stats = time.time(), Counter()
    backoff = 5
    while True:
        try:
            _run_batch(kind, limit, max_seconds, min_free_gb, t0, stats, idle_poll)
            break
        except psycopg.OperationalError as e:
            if time.time() - t0 > RECONNECT_MINUTES * 60 and stats["reconnects"] > 0 and backoff >= 300:
                print(f"!! database unreachable for too long, giving up: {e}", flush=True)
                break
            stats["reconnects"] += 1
            print(f"!! database connection lost ({str(e).splitlines()[0][:120]}); reconnecting in {backoff}s", flush=True)
            time.sleep(backoff)
            backoff = min(backoff * 2, 300)
    stats["seconds"] = int(time.time() - t0)
    return stats


RECONNECT_MINUTES = 60


def _run_batch(kind, limit, max_seconds, min_free_gb, t0, stats, idle_poll: float = 0) -> None:
    with connect() as conn:
        requeued = requeue_stale(conn)
        conn.commit()
        if requeued:
            print(f"requeued {requeued} stale running job(s)", flush=True)
        while stats["done"] + stats["failed"] < limit and (max_seconds is None or time.time() - t0 < max_seconds):
            free = shutil.disk_usage(OBJECTS).free / 1e9
            if free < min_free_gb:
                print(f"!! free disk {free:.1f} GB < {min_free_gb} GB - stopping", flush=True)
                stats["disk_stop"] = 1
                break
            job = claim(conn, kind)
            conn.commit()
            if not job:
                # idle_poll (dedicated queue containers): wait in this process and ask again, instead of exiting and
                # paying a new interpreter + imports every minute for an empty queue
                if idle_poll <= 0 or (max_seconds is not None and time.time() - t0 + idle_poll >= max_seconds):
                    break
                time.sleep(idle_poll)
                if requeue_stale(conn):  # what the per-minute restart used to do on start
                    print("requeued stale running job(s)", flush=True)
                conn.commit()
                continue
            handler = HANDLERS.get(job["kind"])
            t1 = time.time()
            try:
                if handler is None:
                    raise ValueError(f"unknown job kind {job['kind']}")
                msg = handler(conn, job["payload"])
                finish(conn, job["id"], True, job["attempts"])
                conn.commit()
                stats["done"] += 1
                print(f"[{stats['done'] + stats['failed']}/{limit}] {job['kind']} ok in {time.time() - t1:.0f}s: {msg}", flush=True)
            except Busy:
                conn.rollback()
                busy(conn, job, 60)
                conn.commit()
            except psycopg.OperationalError:
                raise  # connection lost: reconnect in run(); the job is requeued as stale
            except Exception as e:  # one bad filing must not stop the batch
                conn.rollback()
                finish(conn, job["id"], False, job["attempts"], f"{e.__class__.__name__}: {e}\n{traceback.format_exc(limit=3)}")
                if job["kind"] == "load_company" and job["attempts"] >= MAX_ATTEMPTS:
                    from app import company_load
                    company_load.dead(conn, job["payload"]["load_id"], f"{e.__class__.__name__}: {e}")
                conn.commit()
                stats["failed"] += 1
                print(f"[{stats['done'] + stats['failed']}/{limit}] {job['kind']} FAILED: {e.__class__.__name__}: {str(e)[:200]}", flush=True)


def status() -> None:
    with connect() as conn:
        for r in conn.execute("select kind, status, count(*) as n from jobs group by 1, 2 order by 1, 2").fetchall():
            print(f"{r['kind']:<15} {r['status']:<8} {r['n']}")


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m app.queue")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--kind", choices=sorted(HANDLERS))
    r.add_argument("--limit", type=int, default=100)
    r.add_argument("--max-seconds", type=float)
    r.add_argument("--min-free-gb", type=float, default=8.0, help="stop when free disk falls below this (default 8 GB)")
    r.add_argument("--idle-poll", type=float, default=0,
                   help="seconds to wait and poll again while the queue is empty (until --max-seconds); 0 = exit when empty")
    sub.add_parser("status")
    rf = sub.add_parser("retry-failed")
    rf.add_argument("--kind")
    a = p.parse_args(argv)
    if a.cmd == "run":
        print(dict(run(a.kind, a.limit, a.max_seconds, a.min_free_gb, a.idle_poll)))
    elif a.cmd == "status":
        status()
    elif a.cmd == "retry-failed":
        with connect() as conn:
            n = conn.execute("update jobs set status = 'queued', run_after = now() where status in ('failed', 'dead') and (%s::text is null or kind = %s)",
                             (a.kind, a.kind)).rowcount
            conn.commit()
        print(f"requeued {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
