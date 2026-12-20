"""Track record job: consensus and guidance against reported figures, own signals recorded and resolved.

    python -m app.accuracy                      # everything (consensus, guidance, signals, monthly DSS, resolve)
    python -m app.accuracy consensus|guidance|signals|dss|resolve [--company <slug>] [--limit N] [--max-minutes M] [--force]

Idempotent: consensus and guidance rows are recomputed; signal rows are only added (a recorded rule is never
rewritten) and settled once due. Runs daily after the guidance job (app.worker).
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date

from app.accuracy import consensus, guidance, signals
from app.db import connect

STEPS = ("consensus", "guidance", "signals", "dss", "resolve")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.accuracy")
    ap.add_argument("step", nargs="?", choices=(*STEPS, "all"), default="all")
    ap.add_argument("--company", help="slug: one company only")
    ap.add_argument("--limit", type=int, default=5000, help="companies per run for the signal reconstruction")
    ap.add_argument("--dss-limit", type=int, default=400, help="companies per month for the decision-support signals")
    ap.add_argument("--max-minutes", type=float, default=40, help="time budget of the signal reconstruction")
    ap.add_argument("--force", action="store_true", help="recompute signals of companies whose figures did not change")
    a = ap.parse_args(argv)
    steps = STEPS if a.step == "all" else (a.step,)
    today = date.today()
    with connect() as conn:
        for step in steps:
            t0 = time.monotonic()
            if step == "consensus":
                out = consensus.run(conn, today, a.company)
            elif step == "guidance":
                out = guidance.run(conn, a.company)
            elif step == "signals":
                out = signals.reconstruct(conn, today, slug=a.company, limit=a.limit, max_minutes=a.max_minutes, force=a.force)
            elif step == "dss":
                out = signals.record_dss(conn, today, slug=a.company, limit=a.dss_limit, max_minutes=max(5.0, a.max_minutes / 2))
            else:
                out = signals.resolve(conn, today, a.company)
            print(f"{step}: {out} ({time.monotonic() - t0:.0f}s)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
