"""python -m app.qualitative run [--limit 400] [--max-minutes 30] [--company SLUG]
python -m app.qualitative show SLUG
python -m app.qualitative coverage"""
from __future__ import annotations

import argparse
import json
import sys
import time

from app.db import connect


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m app.qualitative")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--limit", type=int, default=400)
    r.add_argument("--max-minutes", type=float, default=30)
    r.add_argument("--company")
    s = sub.add_parser("show")
    s.add_argument("company")
    sub.add_parser("coverage")
    a = p.parse_args(argv)
    from app.qualitative import store
    from app.qualitative.build import build
    with connect() as conn:
        if a.cmd == "show":
            print(json.dumps(build(conn, a.company), ensure_ascii=False, indent=1, default=str))
            return 0
        if a.cmd == "coverage":
            for x in conn.execute("""select c.key, count(*) filter (where c.value::int > 0) as n, count(*) as total from qualitative_docs, jsonb_each_text(doc->'coverage') c group by 1 order by 2 desc""").fetchall():
                print(f"{x['key']:12} {x['n']:5} of {x['total']}")
            return 0
        t0, n, bad = time.monotonic(), 0, 0
        todo = store.due(conn, a.limit, a.company)
        conn.rollback()
        for c in todo:
            if time.monotonic() - t0 > a.max_minutes * 60:
                break
            try:
                store.save(conn, c["id"], c["state"], build(conn, c["id"]))
                n += 1
            except Exception as e:  # noqa: BLE001 - one bad company must not stop the rest
                conn.rollback()
                bad += 1
                print(f"  {c['slug']}: {e.__class__.__name__}: {str(e)[:160]}", flush=True)
        print(f"qualitative: {n} prepared, {bad} failed, {len(todo) - n - bad} left, {time.monotonic() - t0:.0f} s")
    return 1 if bad and not n else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
