"""The report worker: a tiny parent that waits for the database, and a child that does the work and then goes away.

Parent: only psycopg, LISTEN report_pdf, about 30 MB. It starts the child when there is work.
Child:  imports the report code, opens Chromium, works the queue, waits IDLE_S for more and exits, so browser and data code
        use memory only while reports are being made."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from app.report_pdf import jobs

IDLE_S = int(os.environ.get("REPORT_IDLE_S") or 120)


def _connect():
    from app.db import DSN
    import psycopg
    from psycopg.rows import dict_row
    return psycopg.connect(DSN, row_factory=dict_row)


def serve() -> int:
    import psycopg
    child: subprocess.Popen | None = None
    while True:
        try:
            with _connect() as conn:
                conn.autocommit = True
                conn.execute(f"listen {jobs.CHANNEL}")
                warm = False
                while True:
                    if (child is None or child.poll() is not None) and (warm or jobs.pending(conn)):
                        child = subprocess.Popen([sys.executable, "-m", "app.report_pdf", "work", "--idle", str(IDLE_S)])
                    # a notification ends the wait at once; the timeout only covers a child that died with work left.
                    # "warm": someone opened the research page; the child starts now, so the click meets a running browser
                    warm = any(n.payload == jobs.WARM for n in conn.notifies(timeout=60, stop_after=1))
                    if child is not None and child.poll() is None:
                        continue
        except psycopg.OperationalError as e:
            print(f"database lost: {str(e).splitlines()[0][:120]}; retry in 10 s", flush=True)
            time.sleep(10)


def make(conn, printer, company: str, options: dict, out_dir: Path, narrative: dict | None = None, web: list[dict] | None = None) -> dict:
    """One report: gather, hash, take the cached file or print. Returns {file, cached, seconds, pages, type, ...}."""
    from app.report_pdf.lang import language
    with language(options.get("language")):
        return _make(conn, printer, company, options, out_dir, narrative, web)


def _make(conn, printer, company: str, options: dict, out_dir: Path, narrative: dict | None, web: list[dict] | None) -> dict:
    from app.report_pdf import data, html, pictures
    t0 = time.monotonic()
    m = data.build(conn, company, overrides=options.get("overrides"), probabilities=options.get("probabilities"),
                   planning_rows=options.get("planning"), narrative=narrative, web=web)
    from app.qualitative.attach import attach
    attach(conn, m, options)
    m["language"] = "en" if options.get("language") == "en" else "de"      # part of the evidence hash: one file per language
    conn.rollback()     # nothing was written; do not hold a snapshot while printing
    pics = pictures.choose(m["company"], 5, jobs.pictures_dir(), set(options.get("exclude_pictures") or ()), art=False)  # drawing takes seconds
    doc, info = html.render(m, pics)
    reading = _reading_test(doc, m)
    h = data.evidence_hash(m, pics, doc)      # the page itself too: a change of layout or wording is a new file, not the cached old one
    t1 = time.monotonic()
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{h}.pdf"
    sc = m.get("scenarios")
    res = {"hash": h, "file": out.name, "type": m["type"], "missing": m["missing"], "pages": info["pages"], "pictures": info["pictures"], "artwork": info["art"],
           "values": {k: x["per_share"] for k, x in sc["items"].items()} if sc else None, "price": (m["price"] or {}).get("close"), "data_s": round(t1 - t0, 2),
           "reading_test": reading}
    if options.get("presentation"):      # the same dictionary m for both files: the numbers cannot differ
        res["presentation"] = presentation(m, pics, out.with_suffix(".pptx"), options.get("language") or "de")
        res["presentation_language"] = options.get("language") or "de"
    if out.exists():
        return {**res, "cached": True, "total_s": round(time.monotonic() - t0, 2)}
    p = printer.print(doc, out)
    pm = p.pop("page_map", {})       # short text pages were put together: the pictures' pages move with them
    res["pictures"] = [{**x, "page": pm.get(x["page"], x["page"])} for x in res["pictures"]]
    return {**res, "cached": False, **p, "total_s": round(time.monotonic() - t0, 2)}


def _reading_test(doc: str, m: dict) -> dict:
    """app.report_pdf.audit on the page about to be printed: the result goes with the job, a hard finding (a program
    leftover a reader must never see) also into the log. It never stops the report."""
    from app.report_pdf import audit
    try:
        found = audit.check(doc, m, m.get("language") or "de")
    except Exception as e:  # noqa: BLE001 - the test must not cost the report
        return {"error": f"{e.__class__.__name__}: {str(e)[:120]}"}
    bad = audit.hard(found)
    if bad:
        who = (m.get("company") or {}).get("slug")
        print(f"reading test HARD {who}: " + "; ".join(f"{f['key']}: {f['text'][:100]}" for f in bad[:5]), flush=True)
    return {"score": audit.score(found), "findings": len(found), "hard": [{"key": f["key"], "text": f["text"][:200]} for f in bad[:10]]}


def _preload(printer) -> None:
    """Imports and the browser before the first job: about two seconds a report would otherwise wait for."""
    try:
        from app.qualitative import attach  # noqa: F401
        from app.report_pdf import data, html, pictures  # noqa: F401
        from app.report_pptx import standard  # noqa: F401
        printer._start()
    except Exception as e:  # noqa: BLE001 - the first job starts them again
        print(f"preload: {e.__class__.__name__}: {str(e)[:120]}", flush=True)


def presentation(m: dict, pics: list[dict], out: Path, language: str = "de") -> str | None:
    """PowerPoint file beside the PDF; a failure is named in the log and never costs the report."""
    try:
        from app.report_pptx import standard
        out = out.with_name(f"{out.stem}-{language}.pptx")
        if not out.exists():
            standard.make(m, pics[:4], out, language)
        return out.name
    except Exception as e:  # noqa: BLE001 - the report is the main file
        print(f"presentation FAILED {e.__class__.__name__}: {str(e)[:200]}", flush=True)
        return None


def work(idle: int = IDLE_S) -> int:
    from app.report_pdf.pdf import Printer
    printer = Printer()
    _preload(printer)
    try:
        with _connect() as conn:
            conn.execute(f"listen {jobs.CHANNEL}")
            conn.commit()
            last = time.monotonic()
            jobs.prune()
            while True:
                job = jobs.claim(conn)
                if job and job.get("trend_scope"):
                    try:
                        from app.report_pdf import trends
                        res = trends.make(conn, printer, job["trend_scope"], job["options"] or {}, jobs.folder())
                        jobs.finish(conn, job["id"], res["file"], res)
                        print(f"report {job['id'][:8]} trends {job['trend_scope']} {res['total_s']} s", flush=True)
                    except Exception as e:  # noqa: BLE001 - one bad scope must not stop the worker
                        conn.rollback()
                        printer.close()
                        jobs.finish(conn, job["id"], None, None, f"{e.__class__.__name__}: {e}"[:400])
                        print(f"report {job['id'][:8]} FAILED {e.__class__.__name__}: {str(e)[:200]}", flush=True)
                    last = time.monotonic()
                    continue
                if job and job.get("fund_id"):
                    try:
                        from app.report_pdf import fund
                        res = fund.make(conn, printer, job["fund_id"], job["options"] or {}, jobs.folder())
                        jobs.finish(conn, job["id"], res["file"], res)
                        print(f"report {job['id'][:8]} fund {res['total_s']} s", flush=True)
                    except Exception as e:  # noqa: BLE001 - one bad fund must not stop the worker
                        conn.rollback()
                        printer.close()
                        jobs.finish(conn, job["id"], None, None, f"{e.__class__.__name__}: {e}"[:400])
                        print(f"report {job['id'][:8]} FAILED {e.__class__.__name__}: {str(e)[:200]}", flush=True)
                    last = time.monotonic()
                    continue
                if job:
                    try:
                        nar = jobs.narrative_for(conn, job["research_job_id"], job["company_id"], "en" if (job["options"] or {}).get("language") == "en" else "de")
                        web = jobs.web_claims(conn, job["company_id"]) if (job["options"] or {}).get("web") else []
                        res = make(conn, printer, job["company_id"], job["options"] or {}, jobs.folder(), nar, web)
                        jobs.finish(conn, job["id"], res["file"], res)
                        print(f"report {job['id'][:8]} {res['type']} {res['total_s']} s", flush=True)
                    except Exception as e:  # noqa: BLE001 - one bad company must not stop the worker
                        conn.rollback()
                        printer.close()     # a crashed page leaves no half-dead browser behind
                        jobs.finish(conn, job["id"], None, None, f"{e.__class__.__name__}: {e}"[:400])
                        print(f"report {job['id'][:8]} FAILED {e.__class__.__name__}: {str(e)[:200]}", flush=True)
                    last = time.monotonic()
                    continue
                left = idle - (time.monotonic() - last)
                if left <= 0:
                    return 0
                conn.commit()
                for _ in conn.notifies(timeout=min(left, 30), stop_after=1):
                    pass
                conn.commit()
    finally:
        printer.close()
