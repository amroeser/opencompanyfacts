"""python -m app.procurement [--source usaspending|ted] [--since YYYY-MM-DD] [--max-minutes N] [--match-only] [--rematch-all]
python -m app.procurement status"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import UTC, date, datetime

from app.db import connect
from app.procurement import SOURCES, Paced, client, get_state, save_state, since_default
from app.procurement import match as M


def status(conn) -> dict:
    out = {}
    for src in SOURCES:
        st = get_state(conn, src)
        rows = conn.execute(
            """select match_status, count(*) as n,
                      (select count(*) from procurement_awards a join procurement_suppliers s2 on s2.id = a.supplier_id
                        where s2.source = %s and s2.match_status = s.match_status) as awards
               from procurement_suppliers s where source = %s group by 1""", (src, src)).fetchall()
        by = {r["match_status"]: (r["n"], r["awards"]) for r in rows}
        sup = sum(v[0] for v in by.values())
        aw = sum(v[1] for v in by.values())
        m = by.get("matched", (0, 0))
        out[src] = {"covered_from": str(st.get("covered_from")), "covered_to": str(st.get("covered_to")),
                    "suppliers": sup, "awards": aw, "by_status": {k: v[0] for k, v in by.items()},
                    "matched_supplier_share": round(m[0] / sup, 4) if sup else None,
                    "matched_award_share": round(m[1] / aw, 4) if aw else None, "last_error": st.get("last_error")}
    return out


def main(argv: list[str]) -> int:
    if argv[:1] == ["status"]:
        import json
        with connect() as conn:
            print(json.dumps(status(conn), indent=1))
        return 0
    ap = argparse.ArgumentParser(prog="python -m app.procurement")
    ap.add_argument("--source", choices=SOURCES)
    ap.add_argument("--since", type=date.fromisoformat, help="backfill floor (default PROCUREMENT_SINCE or 2025-01-01)")
    ap.add_argument("--max-minutes", type=float, default=90.0)
    ap.add_argument("--match-only", action="store_true")
    ap.add_argument("--rematch-all", action="store_true")
    ap.add_argument("--gleif-limit", type=int, default=300)
    a = ap.parse_args(argv)
    t0 = time.monotonic()
    end = t0 + a.max_minutes * 60
    since = a.since or since_default()
    sources = [a.source] if a.source else list(SOURCES)
    failed = 0
    from app.procurement import sam, ted, usaspending
    runners = {"usaspending": usaspending.run, "ted": ted.run}
    with connect() as conn, client() as c:
        http = Paced(c)
        if not a.match_only:
            for i, src in enumerate(sources):
                # each source gets an equal share of what is left, keeping a tenth of the run for matching and GLEIF
                share = (end - time.monotonic()) * 0.9 / (len(sources) - i)
                started = datetime.now(UTC)
                try:
                    stats = runners[src](conn, http, since, time.monotonic() + share)
                    save_state(conn, src, last_run_at=started, last_error=None, stats=stats)
                    print(f"{src}: {stats}")
                except Exception as e:  # noqa: BLE001 - the other source still runs
                    conn.rollback()
                    failed += 1
                    save_state(conn, src, last_run_at=started, last_error=f"{type(e).__name__}: {e}"[:500])
                    print(f"{src} failed: {type(e).__name__}: {e}", file=sys.stderr)
        sam.resolve(conn, http, end)
        idx = M.CompanyIndex.load(conn)
        fp = M.companies_fingerprint(conn)
        full = a.rematch_all or (get_state(conn, "match").get("stats") or {}).get("companies") != fp
        counts = M.rematch(conn, pending_only=not full, idx=idx)
        print(f"matching ({'all suppliers' if full else 'new suppliers'}): {counts}")
        g = M.gleif_step(conn, http, idx, a.gleif_limit, deadline=max(end, time.monotonic() + 60))
        print(f"gleif: {g}")
        save_state(conn, "match", last_run_at=datetime.now(UTC), stats={"companies": fp, **counts, **g})
        print(f"requests: {http.requests}, {time.monotonic() - t0:.0f}s")
    return 1 if failed == len(sources) and not a.match_only else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
