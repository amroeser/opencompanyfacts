"""Refresh index constituents and index levels.

    .venv/bin/python -m app.indices [--only DAX,SPX] [--no-members] [--no-levels] [--since 2015-01-01]
    .venv/bin/python -m app.indices --levels-only    # the daily level job: only indices whose levels are behind
"""
import argparse
import time
from datetime import date

from app.db import connect
from app.indices import INDICES, Matcher, fetch_page, http, load_levels, load_members, parse_table, refresh_levels, sec_tickers, upsert_index
from app.wikimedia import Unavailable


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated index codes")
    ap.add_argument("--no-members", action="store_true")
    ap.add_argument("--no-levels", action="store_true")
    ap.add_argument("--since", default="2015-01-01")
    ap.add_argument("--levels-only", action="store_true", help="index levels of the indices that are behind, no member lists")
    a = ap.parse_args()
    if a.levels_only:
        with connect() as conn:
            n = refresh_levels(conn, a.only.upper().split(",") if a.only else None, date.fromisoformat(a.since),
                               log=lambda s: print(s, flush=True))
        print(f"index levels: {n} rows", flush=True)
        return
    todo = [d for d in INDICES if not a.only or d.code in a.only.upper().split(",")]
    today = date.today()
    client = http()
    with connect() as conn:
        sec = sec_tickers(client) if not a.no_members and any(d.region == "US" for d in todo) else {}
        m = Matcher(conn) if not a.no_members else None
        for d in todo:
            if a.no_members or not d.page:      # a benchmark without a member list: its row only
                upsert_index(conn, d, None, None)
            else:
                try:
                    html, rev = fetch_page(client, d)
                    rows = parse_table(d, html)
                except (Unavailable, ValueError) as e:     # keep the stored list with its date, go on with the next index
                    print(f"{d.code}: not refreshed, the stored list stays: {e}", flush=True)
                    continue
                upsert_index(conn, d, rev, today)
                st = load_members(conn, m, client, d, rows, today, sec)
                print(f"{d.code}: {st}", flush=True)
            conn.commit()
            if not a.no_levels:
                n = load_levels(conn, d, date.fromisoformat(a.since))
                conn.commit()
                print(f"{d.code}: {n} level rows", flush=True)
                time.sleep(2)
        if not a.no_members:
            from app.identifiers import cap_isins
            cap_isins(conn)          # keep the per-company ISIN cap of app.identifiers (commits)


if __name__ == "__main__":
    main()
