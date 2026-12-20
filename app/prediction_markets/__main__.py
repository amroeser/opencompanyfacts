"""Prediction markets job (twice a day): Polymarket and Kalshi markets with a company or macro link, today's price.

    python -m app.prediction_markets                  # both sources
    python -m app.prediction_markets --source kalshi  # one source
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import UTC, datetime, timedelta

from app import prediction_markets as P
from app.db import connect

log = logging.getLogger("prediction_markets")


def _get_json(url: str, params: dict | None = None):
    from app.regulation.fetch import get   # robots.txt per host, 5 s spacing, Crawl-delay, backoff
    return get(url, params=params).json()


def fetch_polymarket() -> list[P.Market]:
    seen: dict[str, P.Market] = {}
    for tag in P.POLY_TAGS:
        for page in range(P.PAGES):
            body = _get_json(f"{P.GAMMA}/events", {"tag_slug": tag, "closed": "false", "limit": 100, "offset": page * 100,
                                                   "order": "volume", "ascending": "false"})
            events = body if isinstance(body, list) else []
            for m in P.parse_polymarket_events(events):
                seen.setdefault(m.source_id, m)
            if len(events) < 100:
                break
    return list(seen.values())


def fetch_kalshi() -> list[P.Market]:
    series = []
    for cat in P.KALSHI_CATEGORIES:
        body = _get_json(f"{P.KALSHI}/series", {"category": cat})
        series += [s for s in (body or {}).get("series") or [] if s.get("category") == cat]
    out: dict[str, P.Market] = {}
    for s in P.kalshi_series_selection(series):
        body = _get_json(f"{P.KALSHI}/events", {"series_ticker": s["ticker"], "status": "open", "with_nested_markets": "true", "limit": 100})
        for m in P.parse_kalshi_events((body or {}).get("events") or [], s):
            out.setdefault(m.source_id, m)
    return list(out.values())


def candidates(conn) -> tuple[list[dict], dict]:
    from app import news
    every = conn.execute("select id::text as id, name, legal_name, lei from companies where merged_into_id is null").fetchall()
    rows = conn.execute(
        """select c.id::text as id, c.slug, c.name, c.legal_name, c.lei, c.homepage_url, c.ir_url,
                  (select m.name_as_listed from index_members m where m.company_id = c.id limit 1) as listed_name
           from companies c
           where c.merged_into_id is null and (exists (select 1 from index_members m where m.company_id = c.id)
                 or exists (select 1 from market_metrics mm where mm.company_id = c.id and mm.code = 'market_cap'))""").fetchall()
    return [dict(r) for r in rows], news.build_name_index([dict(r) for r in every])


def _status(m: P.Market) -> str:
    return "closed" if m.closed and m.status == "open" else m.status


def fetch_one(source: str, source_id: str) -> P.Market | None:
    """One market read again by its id (it dropped out of the listings: closed, resolved, or no longer among the top)."""
    if source == "polymarket":
        m = _get_json(f"{P.GAMMA}/markets/{source_id}")
        if not isinstance(m, dict):
            return None
        ev = (m.get("events") or [{}])[0] if isinstance(m.get("events"), list) else {}
        got = P.parse_polymarket_events([{**ev, "markets": [m], "tags": []}])
    else:
        body = _get_json(f"{P.KALSHI}/markets/{source_id}")
        m = (body or {}).get("market") if isinstance(body, dict) else None
        if not isinstance(m, dict):
            return None
        got = P.parse_kalshi_events([{"event_ticker": m.get("event_ticker"), "markets": [m]}], {})
    return got[0] if got else None


def refresh_missing(conn, source: str, now: datetime, fetch=fetch_one, limit: int = P.REFRESH_MAX) -> dict:
    """Open markets of this source that the run's listings did not contain: read each again (oldest first) and take the
    status, price and volume from the source; whatever stays unread for STALE_DAYS is marked 'stale'."""
    stats = {"refreshed": 0, "closed": 0, "failed": 0, "stale": 0}
    rows = conn.execute("""select id, source_id from prediction_markets where source = %s and status = 'open' and updated_at < %s
                           order by updated_at limit %s""", (source, now, limit)).fetchall()
    for r in rows:
        try:
            m = fetch(source, r["source_id"])
        except Exception as e:  # noqa: BLE001 - one market that cannot be read stays for the stale rule
            log.info("%s %s: %s", source, r["source_id"], e)
            stats["failed"] += 1
            continue
        if m is None:
            stats["failed"] += 1
            continue
        conn.execute("""update prediction_markets set status = %s, result = %s, probability = %s, volume_usd = coalesce(%s, volume_usd),
                        volume_24h_usd = %s, liquidity_usd = coalesce(%s, liquidity_usd), end_date = coalesce(%s, end_date), updated_at = %s
                        where id = %s""",
                     (_status(m), m.result, m.probability, m.volume, m.volume_24h, m.liquidity, m.end_date, now, r["id"]))
        conn.execute("""insert into prediction_market_days (market_id, day, probability, volume_usd, liquidity_usd) values (%s, %s, %s, %s, %s)
                        on conflict (market_id, day) do update set probability = excluded.probability, volume_usd = excluded.volume_usd,
                          liquidity_usd = excluded.liquidity_usd""", (r["id"], now.date(), m.probability, m.volume, m.liquidity))
        stats["refreshed"] += 1
        stats["closed"] += _status(m) != "open"
    stats["stale"] = conn.execute("""update prediction_markets set status = 'stale' where source = %s and status = 'open'
                                     and updated_at < %s""", (source, now - timedelta(days=P.STALE_DAYS))).rowcount
    return stats


def store(conn, markets: list[P.Market], now: datetime) -> int:
    n = 0
    for m in markets:
        row = conn.execute(
            """insert into prediction_markets (source, source_id, event_id, event_title, question, outcome, url, category, tags, theme,
                                               company_id, match_rule, end_date, status, result, probability, volume_usd, volume_24h_usd,
                                               liquidity_usd, updated_at)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               on conflict (source, source_id) do update set event_id = excluded.event_id, event_title = excluded.event_title,
                 question = excluded.question, url = excluded.url, category = excluded.category, tags = excluded.tags,
                 theme = excluded.theme, company_id = excluded.company_id, match_rule = excluded.match_rule, end_date = excluded.end_date,
                 status = excluded.status, result = excluded.result, probability = excluded.probability, volume_usd = excluded.volume_usd,
                 volume_24h_usd = excluded.volume_24h_usd, liquidity_usd = excluded.liquidity_usd, updated_at = excluded.updated_at
               returning id""",
            (m.source, m.source_id, m.event_id, m.event_title, m.question, m.outcome, m.url, m.category, m.tags, m.theme, m.company_id,
             m.match_rule, m.end_date, _status(m), m.result, m.probability, m.volume, m.volume_24h, m.liquidity, now)).fetchone()
        conn.execute(
            """insert into prediction_market_days (market_id, day, probability, volume_usd, liquidity_usd) values (%s, %s, %s, %s, %s)
               on conflict (market_id, day) do update set probability = excluded.probability, volume_usd = excluded.volume_usd,
                 liquidity_usd = excluded.liquidity_usd""", (row["id"], now.date(), m.probability, m.volume, m.liquidity))
        n += 1
    return n


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s prediction_markets %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=("polymarket", "kalshi"))
    a = ap.parse_args(argv)
    t0, now = time.monotonic(), datetime.now(UTC)
    fetchers = {"polymarket": fetch_polymarket, "kalshi": fetch_kalshi}
    failed = []
    with connect() as conn:
        comps, name_index = candidates(conn)
        aliases = P.alias_index(comps, name_index)
        for src, fetch in fetchers.items():
            if a.source and a.source != src:
                continue
            try:
                raw = fetch()
            except Exception as e:  # noqa: BLE001 - one source down must not stop the other
                log.warning("%s: %s", src, e)
                failed.append(src)
                continue
            kept = P.classify(raw, aliases)
            n = store(conn, kept, now)
            conn.commit()
            # open markets not in this run's listings: read again one by one (status from the source), else 'stale'
            st = refresh_missing(conn, src, now)
            conn.commit()
            print(f"{src}: not listed any more {st}")
            by = {}
            for m in kept:
                by[m.theme] = by.get(m.theme, 0) + 1
            print(f"{src}: {len(raw)} binary markets read, {n} kept {by}")
    print(f"done in {time.monotonic() - t0:.0f}s")
    return 1 if failed and len(failed) == (1 if a.source else len(fetchers)) else 0


if __name__ == "__main__":
    sys.exit(main())
