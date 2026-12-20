"""python -m app.report_pdf serve                         wait for jobs (compose service "report")
python -m app.report_pdf work [--idle 120]             work the queue, then exit
python -m app.report_pdf make <company> --out FILE     one report to a file; writes nothing to the database
python -m app.report_pdf trends <scope> --out FILE [--year Y] [--language en]   the industry trend report (all, a sector or group)
python -m app.report_pdf prefetch [theme ...]          fill the picture pools (run by a schedule, not while users wait)
python -m app.report_pdf sample --out DIR <company>... broad check: JSON line per company with type, values, times
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m app.report_pdf")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve")
    w = sub.add_parser("work")
    w.add_argument("--idle", type=int, default=120)
    mk = sub.add_parser("make")
    mk.add_argument("company")
    mk.add_argument("--out", required=True, type=Path)
    mk.add_argument("--options", type=json.loads, default={})
    tr = sub.add_parser("trends")
    tr.add_argument("scope")
    tr.add_argument("--out", required=True, type=Path)
    tr.add_argument("--year", type=int)
    tr.add_argument("--language", default="de", choices=("de", "en"))
    pf = sub.add_parser("prefetch")
    pf.add_argument("themes", nargs="*")
    sa = sub.add_parser("sample")
    sa.add_argument("companies", nargs="+")
    sa.add_argument("--out", required=True, type=Path)
    a = p.parse_args(argv)
    if a.cmd == "serve":
        from app.report_pdf import worker
        return worker.serve()
    if a.cmd == "work":
        from app.report_pdf import worker
        return worker.work(a.idle)
    if a.cmd == "prefetch":
        # commons.wikimedia.org/robots.txt disallows /w/ and the operator's policy asks to honour it: no picture source until
        # one that permits programs is in place; reports use stored pictures and the own artwork
        print("no picture source that permits automated access is configured", file=sys.stderr)
        return 1
    from app.db import connect
    from app.report_pdf.pdf import Printer
    from app.report_pdf.worker import make
    printer = Printer()
    try:
        with connect() as conn:
            if a.cmd == "trends":
                from app.report_pdf import trends
                res = trends.make(conn, printer, a.scope, {"year": a.year, "language": a.language}, a.out.parent)
                (a.out.parent / res["file"]).replace(a.out)
                print(json.dumps(res, ensure_ascii=False, default=str))
                return 0
            if a.cmd == "make":
                res = make(conn, printer, a.company, a.options, a.out.parent)
                (a.out.parent / res["file"]).replace(a.out)
                print(json.dumps(res, ensure_ascii=False))
                return 0
            for c in a.companies:
                t = time.monotonic()
                try:
                    res = make(conn, printer, c, {}, a.out)
                except Exception as e:  # noqa: BLE001 - the sample lists failures instead of stopping
                    conn.rollback()
                    res = {"error": f"{e.__class__.__name__}: {e}"[:300], "total_s": round(time.monotonic() - t, 2)}
                print(json.dumps({"company": c, **res}, ensure_ascii=False), flush=True)
    finally:
        printer.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
