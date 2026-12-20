"""Load one company now: every step from the website to the figures, for this company only, then the report that was asked for.

    python -m app.company_load <slug>     # load it here and now (the queue does the same: app.queue, kind load_company)

Who starts a load: a report request or a click on "Load data" (POST only, never a page view, never a crawler), and the nightly
completeness check (app.completeness). One open load per company; user loads run before nightly ones; at most
MAX_USER_PER_DAY user loads a day; a company just loaded is not loaded again for COOLDOWN_HOURS. One load runs at a time.

Every step is the module of the scheduled job with a company filter, in its own process: robots.txt, host delays and
limits are the same as at night. A step that has nothing to do is skipped; a failing step does not stop the others.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from app import completeness
from app.db import DSN, connect
from app.i18n import lang, tl

ROOT = Path(__file__).resolve().parent.parent
MAX_USER_PER_DAY = int(os.environ.get("COMPANY_LOADS_PER_DAY") or 30)
COOLDOWN_HOURS = 20
PRIORITY = {"report": 2000, "click": 2000, "nightly": 500}   # queue: normal 100, visited company 1000
LOCK = "opencompanyfacts:company_load"
BUSY_RETRY_S = 60
PIPELINE_S = 90 * 60     # reading may wait for the nightly run that holds the same files

# key, label, module, arguments ({slug}, {lei}), time limit in seconds, items that make it necessary (None: always)
STEPS = (
    ("website", "Website and logo", "app.wikidata_enrich", ("--company", "{slug}", "--max-minutes", "3"), 600, ("wikidata", "website")),
    ("ticker", "Ticker", "app.identifiers", ("--company", "{slug}", "--minutes", "3"), 600, ("ticker",)),
    ("industry", "Industry", "app.industry", ("--company", "{slug}", "--max-minutes", "2"), 300, ("class",)),
    ("prices", "Share prices", "app.prices", ("--since", "2015-01-01", "--company", "{slug}"), 600, ("prices",)),
    ("search", "Search for annual reports", "app.discover_reports", ("--lei", "{lei}", "--threads", "1", "--max-minutes", "20"), 1500, ("reports",)),
    ("read", "Read the reports", "app.pipeline_de", ("--company", "{slug}"), PIPELINE_S, ("reports", "text", "figures")),
    ("tags", "Tagged figures", "app.financials_pdf.ixbrl", ("--company", "{slug}"), 900, ("reports", "figures")),
    ("segments", "Revenue by segment", "app.financials_pdf.segments", ("--company", "{slug}"), 900, ("reports", "figures", "text")),
    ("shares", "Number of shares", "app.financials_pdf.shares", ("--company", "{slug}"), 600, ("shares", "reports")),
    ("class", "Industry class", "app.oics", ("--company", "{slug}"), 600, ("class",)),
    ("scores", "Scores", "app.scores", ("--company", "{slug}"), 300, None),
    ("ratios", "Market ratios", "app.prices.market_job", ("--company", "{slug}"), 300, None),
    ("securities", "Securities list", "app.instruments", ("--company", "{slug}"), 600, ("instruments",)),
    ("sections", "Report sections", "app.sections", ("--company", "{slug}"), 600, None),
    ("people", "Management and board", "app.people", ("--company", "{slug}"), 600, ("people", "reports")),
    ("guidance", "Outlook", "app.guidance.run", ("--company", "{slug}", "--no-sec"), 600, ("guidance", "reports")),
    ("news", "News", "app.news", ("--company", "{slug}", "--no-gdelt", "--max-minutes", "3"), 600, ("news",)),
    ("flags", "Warning signs", "app.red_flags", ("--company", "{slug}", "--signals", "10"), 300, None),
    ("chapters", "Report chapters", "app.qualitative", ("run", "--company", "{slug}", "--limit", "1", "--max-minutes", "3"), 600, None),
)
# German names of the steps and the notes this module writes (public() shows them in the request's language)
STEP_DE = {
    "website": "Website und Logo", "ticker": "Börsenkürzel", "industry": "Branche", "prices": "Aktienkurse",
    "search": "Suche nach Geschäftsberichten", "read": "Berichte lesen", "tags": "Ausgezeichnete Kennzahlen (iXBRL)",
    "segments": "Umsatz nach Segmenten", "shares": "Aktienanzahl", "class": "Branchenklasse", "scores": "Scores",
    "ratios": "Marktkennzahlen", "securities": "Wertpapierliste", "sections": "Berichtsabschnitte",
    "people": "Vorstand und Aufsichtsrat", "guidance": "Ausblick", "news": "Nachrichten", "flags": "Warnsignale",
    "chapters": "Berichtskapitel",
}
assert set(STEP_DE) == {s[0] for s in STEPS}
QUEUE_FULL = "The data are loaded, but too many reports are waiting; create the report again."
NOTE_DE = {
    "already there": "schon vorhanden", "no LEI": "kein LEI",
    QUEUE_FULL: "Die Daten sind geladen, aber zu viele Berichte warten; den Bericht bitte erneut erstellen.",
}


class Refused(Exception):
    """reason: cooldown | limit"""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


# ---------------------------------------------------------------- queue
def open_load(conn, cid: str) -> dict | None:
    return conn.execute("select * from company_loads where company_id = %s and status in ('queued', 'running')", (cid,)).fetchone()


def last_load(conn, cid: str) -> dict | None:
    return conn.execute("select * from company_loads where company_id = %s order by created_at desc limit 1", (cid,)).fetchone()


def eligible(conn, cid: str) -> bool:
    """Companies whose reports this app can look for by itself: listed in Germany or in a German index."""
    from app.discover_reports import DE_INDICES
    return conn.execute("""select exists (select 1 from de_listed where company_id = %(c)s)
                               or exists (select 1 from index_members where company_id = %(c)s and index_code = any(%(i)s)) as ok""",
                        {"c": cid, "i": list(DE_INDICES)}).fetchone()["ok"]


def enqueue(conn, cid: str, origin: str, report: dict | None = None) -> dict:
    """The open load of this company (joined), or a new one. Commits. Raises Refused."""
    from app.queue import enqueue as queue_job
    conn.execute("select pg_advisory_xact_lock(hashtext(%s))", (LOCK + ":enqueue",))  # count and insert as one step
    row = open_load(conn, cid)
    if row:
        if report is not None:
            conn.execute("update company_loads set report = %s where id = %s", (Jsonb(report), row["id"]))
        if origin != "nightly":
            conn.execute("""update jobs set priority = greatest(priority, %s), run_after = least(run_after, now())
                            where dedupe_key = %s and status in ('queued', 'failed')""", (PRIORITY[origin], f"load_company:{row['id']}"))
        conn.commit()
        return row
    if origin != "nightly":
        recent = conn.execute("""select 1 from company_loads where company_id = %s and status = 'done'
                                 and finished_at > now() - make_interval(hours => %s)""", (cid, COOLDOWN_HOURS)).fetchone()
        if recent:
            conn.rollback()
            raise Refused("cooldown", tl(f"This company was loaded within the last {COOLDOWN_HOURS} hours.",
                                         f"Dieses Unternehmen wurde in den letzten {COOLDOWN_HOURS} Stunden geladen."))
        n = conn.execute("select count(*) as n from company_loads where origin <> 'nightly' and created_at > now() - interval '1 day'").fetchone()["n"]
        if n >= MAX_USER_PER_DAY:
            conn.rollback()
            raise Refused("limit", tl(f"The limit of {MAX_USER_PER_DAY} loads a day is reached; the nightly run takes this company.",
                                      f"Die Grenze von {MAX_USER_PER_DAY} Ladevorgängen am Tag ist erreicht; der nächtliche Lauf "
                                      "übernimmt dieses Unternehmen."))
    row = conn.execute("insert into company_loads (company_id, origin, report) values (%s, %s, %s) returning *",
                       (cid, origin, Jsonb(report) if report is not None else None)).fetchone()
    queue_job(conn, "load_company", {"company_id": cid, "load_id": str(row["id"])}, f"load_company:{row['id']}", PRIORITY[origin])
    conn.commit()
    return row


def public(conn, row: dict) -> dict:
    pos = None
    if row["status"] == "queued":
        pos = conn.execute("""select count(*) + 1 as n from company_loads l join jobs j on j.dedupe_key = 'load_company:' || l.id
                              join jobs me on me.dedupe_key = 'load_company:' || %s::text
                              where l.status in ('queued', 'running') and l.id <> %s and (j.status = 'running' or j.priority > me.priority
                                    or (j.priority = me.priority and j.created_at < me.created_at))""", (row["id"], row["id"])).fetchone()["n"]
    steps = row["steps"] or []
    de = lang() == "de"

    def step(s: dict) -> dict:  # step names and this module's own notes in the request's language; job output as it is
        return {**s, "label": STEP_DE.get(s.get("key"), s.get("label")), "note": NOTE_DE.get(s.get("note"), s.get("note"))} if de else s
    missing = [completeness.localize(m) for m in row["missing"]] if isinstance(row["missing"], list) else row["missing"]
    error = NOTE_DE.get(row["error"], row["error"]) if de else row["error"]
    return {"id": str(row["id"]), "company_id": str(row["company_id"]), "origin": row["origin"], "status": row["status"], "position": pos,
            "steps": [step(s) for s in steps], "done_steps": sum(1 for s in steps if s["status"] in ("done", "skipped", "failed")), "total_steps": len(STEPS),
            "missing": missing, "report_job_id": str(row["report_job_id"]) if row["report_job_id"] else None, "error": error,
            "created_at": row["created_at"], "started_at": row["started_at"], "finished_at": row["finished_at"]}


# ---------------------------------------------------------------- run
def needed(step: tuple, lacking: set[str]) -> bool:
    """A step runs when one of its items is missing. Steps that depend on new reports also run when reports are missing."""
    return step[5] is None or bool(lacking & set(step[5]))


def _heartbeat(load_id: str, stop: threading.Event) -> None:
    """Keeps the queue from taking a long load for a lost one (app.queue.STALE_MINUTES)."""
    while not stop.wait(60):
        try:
            with psycopg.connect(DSN, autocommit=True) as c:
                c.execute("update jobs set locked_at = now() where dedupe_key = %s and status = 'running'", (f"load_company:{load_id}",))
        except psycopg.Error:
            pass


def _note(out: str) -> str:
    lines = [x.strip() for x in out.strip().splitlines() if x.strip()]
    return lines[-1][:200] if lines else ""


def _call(module: str, args: list[str], limit: int) -> tuple[bool, str]:
    try:
        p = subprocess.run(["nice", "-n", "10", sys.executable, "-m", module, *args], cwd=ROOT, timeout=limit, capture_output=True, text=True)
    except subprocess.TimeoutExpired:
        return False, f"stopped after {limit // 60} minutes"
    return p.returncode == 0, _note(p.stdout + ("\n" + p.stderr if p.returncode else ""))


def perform(conn, load_id: str, call=_call, log=print) -> dict:
    """Run every needed step. Commits after each, so the progress is visible. Returns the finished row."""
    row = conn.execute("""update company_loads set status = 'running', started_at = coalesce(started_at, now()), error = null where id = %s
                          and status in ('queued', 'running') returning *""", (load_id,)).fetchone()
    conn.commit()
    if not row:
        return conn.execute("select * from company_loads where id = %s", (load_id,)).fetchone()
    cid = str(row["company_id"])
    c = completeness.check(conn, cid)
    conn.commit()
    lacking = {i["key"] for i in c["items"] if not i["ok"]}
    steps: list[dict] = []

    def put() -> None:
        conn.execute("update company_loads set steps = %s where id = %s", (Jsonb(steps), load_id))
        conn.commit()

    for st in STEPS:
        key, label, module, args, limit, _ = st
        s = {"key": key, "label": label, "status": "running", "seconds": None, "note": ""}
        steps.append(s)
        if not needed(st, lacking) or ("{lei}" in args and not c["lei"]):
            s.update(status="skipped", note="already there" if not needed(st, lacking) else "no LEI")
            put()
            continue
        put()
        t0 = time.monotonic()
        ok, note = call(module, [a.format(slug=c["slug"], lei=c["lei"]) for a in args], limit)
        s.update(status="done" if ok else "failed", seconds=round(time.monotonic() - t0), note=note)
        put()
        log(f"  {c['slug']} {key}: {s['status']} in {s['seconds']} s: {note}", flush=True)
    after = completeness.check(conn, cid)
    lack = completeness.missing(after)
    conn.execute("""insert into company_completeness (company_id, complete, items) values (%s, %s, %s)
                    on conflict (company_id) do update set checked_at = now(), complete = excluded.complete, items = excluded.items""",
                 (cid, not lack, Jsonb(after["items"])))
    # read again: a report may have been asked for while the load was running; row lock, so a request cannot slip in between
    rep = conn.execute("select report from company_loads where id = %s for update", (load_id,)).fetchone()["report"]
    row = conn.execute("update company_loads set status = 'done', finished_at = now(), steps = %s, missing = %s where id = %s returning *",
                       (Jsonb(steps), Jsonb(lack), load_id)).fetchone()
    conn.commit()
    if rep is not None:
        row = make_report(conn, row, rep)
    return row


def make_report(conn, row: dict, rep: dict) -> dict:
    from app.report_pdf import jobs
    opt = dict(rep)
    research = opt.pop("research_job_id", None)
    try:
        jid = jobs.create(conn, str(row["company_id"]), opt, research)
        out = conn.execute("update company_loads set report_job_id = %s where id = %s returning *", (jid, row["id"])).fetchone()
    except jobs.QueueFull:
        out = conn.execute("update company_loads set error = %s where id = %s returning *",
                           (QUEUE_FULL, row["id"])).fetchone()
    conn.commit()
    return out


def handle(conn, payload: dict) -> str:
    """Queue handler (app.queue, kind load_company)."""
    stop = threading.Event()
    with psycopg.connect(DSN, autocommit=True) as lock:  # one load at a time, across all queue containers
        if not lock.execute("select pg_try_advisory_lock(hashtext(%s))", (LOCK,)).fetchone()[0]:
            from app.queue import Busy
            raise Busy
        t = threading.Thread(target=_heartbeat, args=(payload["load_id"], stop), daemon=True)
        t.start()
        try:
            row = perform(conn, payload["load_id"])
        finally:
            stop.set()
    if row is None:
        return "company gone"
    return f"{sum(1 for s in row['steps'] if s['status'] == 'done')} steps done, missing: {', '.join(m['key'] for m in row['missing']) or 'nothing'}"


def dead(conn, load_id: str, error: str) -> None:
    conn.execute("update company_loads set status = 'failed', finished_at = now(), error = %s where id = %s and status in ('queued', 'running')",
                 (error[:300], load_id))


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    with connect() as conn:
        cid = conn.execute("select id::text from companies where slug = %s", (argv[0],)).fetchone()["id"]
        row = enqueue(conn, cid, "nightly")
        conn.execute("update jobs set status = 'running', locked_at = now() where dedupe_key = %s", (f"load_company:{row['id']}",))
        conn.commit()
        print(handle(conn, {"load_id": str(row["id"]), "company_id": cid}))
        conn.execute("update jobs set status = 'done', locked_at = null where dedupe_key = %s", (f"load_company:{row['id']}",))
        conn.commit()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
