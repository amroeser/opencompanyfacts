"""Refresh `market_metrics` from the latest stored close and the latest fundamentals: the last four
quarters for P/E and EV/EBITDA where app.ttm has them, else the last fiscal year (column `basis`).

    .venv/bin/python -m app.prices.market_job [--company <slug>] [--force]

Runs after `python -m app.prices` (which calls it at the end). Prices in another currency than the reporting
currency are converted with ECB rates; US listings of non-US reporters (likely ADRs) are skipped, see
app.analysis.prices. The table is derived from price data and is excluded from the open exports.

Coverage gate ("last good"): the table is only rewritten when at least PRICES_MIN_COVERAGE (0.8) of the planned symbols
have a current close (app.prices.freshness): index members and the symbols with prices that the latest price run asked
for or found current (coverage()); symbols its time budget did not reach do not count. Otherwise the previous values stay and the run is logged as
degraded in `price_runs`; --force rewrites anyway.
"""
from __future__ import annotations

from app import current
from app.analysis.prices import StoredPrices
from app.db import connect
from app.prices.freshness import is_stale


def min_coverage() -> float:
    from app.prices import env
    try:
        return min(1.0, max(0.0, float(env("PRICES_MIN_COVERAGE", "0.8") or 0.8)))
    except ValueError:
        return 0.8


def log_run(conn, kind: str, providers: str, stats: dict, started, degraded: bool = False, coverage: float | None = None,
            note: str | None = None) -> None:
    conn.execute(
        """insert into price_runs (kind, started_at, providers, targets, ok, not_found, rate_limited, error, skipped, reloaded,
                                   coverage, degraded, note)
           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (kind, started, providers, stats.get("targets"), stats.get("ok"), stats.get("not_found"), stats.get("rate_limited"),
         stats.get("error"), stats.get("skipped"), stats.get("reloaded"), coverage, degraded, note))


def compute(conn, cid: str) -> list[tuple]:
    c = current.load(conn, cid)
    if c.fy is None:
        return []
    latest = StoredPrices(conn, cid, c.currency).latest()
    if not latest or latest.get("price") is None or current.implausible(c, latest["price"]):
        return []
    return [(cid, code, x["value"], latest.get("currency") or c.currency, latest["date"], c.fy, "fy" if x["basis"] == "fy" else "ttm", x["end"])
            for code, x in current.ratios(c, latest["price"]).items() if x["value"] is not None]


def coverage(conn, slug: str | None = None, today=None) -> dict:
    """How many of the planned symbols have a current last close. Planned: the symbols with prices (status ok) that
    the latest price run had to bring up to date - index members always, the others when that run asked for them or
    they were already current. A symbol the run's time budget did not reach is not held against the run (its turn
    comes first next time); `all_targets`/`all_fresh` give the ratio over every symbol with prices."""
    run = conn.execute("select started_at from price_runs where kind = 'prices' order by started_at desc limit 1").fetchone()
    rows = conn.execute(
        """select ps.company_id::text, ps.mic, ps.last_fetched_at,
                  exists (select 1 from index_members im where im.company_id = ps.company_id) as in_index,
                  (select max(b.date) from price_bars b where b.company_id = ps.company_id and b.provider = ps.provider) as last_date
           from price_symbols ps
           where ps.status = 'ok' and (%(s)s::text is null or ps.company_id = (select id from companies where slug = %(s)s))""",
        {"s": slug}).fetchall()
    since = run["started_at"] if run and not slug else None
    fresh_ids = {r["company_id"] for r in rows if not is_stale(r["last_date"], today, mic=r["mic"])}
    planned = [r for r in rows if since is None or r["in_index"] or r["company_id"] in fresh_ids
               or (r["last_fetched_at"] and r["last_fetched_at"] >= since)]
    fresh = sum(1 for r in planned if r["company_id"] in fresh_ids)
    dates = [r["last_date"] for r in rows if r["last_date"]]
    return {"targets": len(planned), "fresh": fresh, "ratio": (fresh / len(planned)) if planned else None,
            "all_targets": len(rows), "all_fresh": len(fresh_ids),
            "as_of": max(dates).isoformat() if dates else None}


def refresh(slug: str | None = None, force: bool = False, today=None) -> dict:
    n_comp = n_rows = 0
    with connect() as conn:
        started = conn.execute("select now() as t").fetchone()["t"]
        cov = coverage(conn, slug, today)
        need = min_coverage()
        if not force and cov["targets"] and cov["ratio"] < need:
            kept = conn.execute("select count(*) as n from market_metrics where %s::text is null or company_id = (select id from companies where slug = %s)",
                                (slug, slug)).fetchone()["n"]
            note = (f"{cov['fresh']}/{cov['targets']} planned symbols with a current close (< {need:.0%}; "
                    f"{cov['all_fresh']}/{cov['all_targets']} of all symbols with prices); previous values kept")
            log_run(conn, "market_metrics", "", {"targets": cov["targets"], "ok": cov["fresh"]}, started, degraded=True,
                    coverage=cov["ratio"], note=note)
            conn.commit()
            return {"degraded": True, "coverage": round(cov["ratio"], 3), "kept_rows": kept, "note": note}
        ids = [r["company_id"] for r in conn.execute(
            "select company_id::text from price_symbols where status = 'ok' and (%s::text is null or company_id = (select id from companies where slug = %s))",
            (slug, slug)).fetchall()]
        conn.execute("delete from market_metrics where %s::text is null or company_id = (select id from companies where slug = %s)", (slug, slug))
        for cid in ids:
            rows = compute(conn, cid)
            if rows:
                n_comp += 1
                n_rows += len(rows)
                conn.cursor().executemany(
                    """insert into market_metrics (company_id, code, value, currency, price_date, fiscal_year, basis, basis_end)
                       values (%s,%s,%s,%s,%s,%s,%s,%s)""", rows)
        if cov["targets"]:
            log_run(conn, "market_metrics", "", {"targets": cov["targets"], "ok": cov["fresh"]}, started, coverage=cov["ratio"],
                    note="forced" if force and cov["ratio"] is not None and cov["ratio"] < need else None)
        conn.commit()
    return {"companies": n_comp, "rows": n_rows, "with_prices": len(ids), "coverage": None if cov["ratio"] is None else round(cov["ratio"], 3)}


if __name__ == "__main__":
    import sys
    print(refresh(sys.argv[sys.argv.index("--company") + 1] if "--company" in sys.argv else None, force="--force" in sys.argv))
