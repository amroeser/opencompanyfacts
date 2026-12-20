"""Daily crypto job: the top list and the closes of the tracked assets, then the companies' crypto holdings.

    python -m app.crypto                 # top list + closes + holdings
    python -m app.crypto prices          # top list + closes only
    python -m app.crypto holdings        # holdings only (SEC XBRL frames, report text)
"""
from __future__ import annotations

import logging
import sys
import time
from datetime import UTC, datetime, timedelta

from psycopg.types.json import Jsonb

from app import crypto as C
from app.db import connect
from app.prices.gate import load_states, save_states
from app.prices.providers import OK, Request

log = logging.getLogger("crypto")


def store_top(conn, coins: list[C.Coin]) -> None:
    """Upsert the looked-at coins; a coin that drops out of the top list stays in the table, untracked."""
    conn.execute("update crypto_assets set tracked = false where tracked")
    for c in coins:
        conn.execute(
            """insert into crypto_assets (id, symbol, name, rank, tracked, excluded_reason, market_cap_usd, provider_ids, updated_at)
               values (%s, %s, %s, %s, %s, %s, %s, %s, now())
               on conflict (id) do update set symbol = excluded.symbol, name = excluded.name, rank = excluded.rank,
                 tracked = excluded.tracked, excluded_reason = excluded.excluded_reason, market_cap_usd = excluded.market_cap_usd,
                 provider_ids = crypto_assets.provider_ids || excluded.provider_ids, updated_at = now()""",
            (c.id, c.symbol, c.name, c.rank, c.tracked, c.excluded, c.market_cap, Jsonb({"coingecko": C.gecko_id(c.id, c.name)})))


def store_bars(conn, asset_id: str, res) -> int:
    n = 0
    for b in res.bars:
        conn.execute(
            """insert into crypto_prices (asset_id, date, close_usd, volume_usd, provider, fetched_at) values (%s, %s, %s, %s, %s, now())
               on conflict (asset_id, date) do update set close_usd = excluded.close_usd, volume_usd = excluded.volume_usd,
                 provider = excluded.provider, fetched_at = now()""", (asset_id, b.date, b.close, b.volume, res.provider))
        n += 1
    return n


def run_prices(conn) -> dict:
    started = datetime.now(UTC)
    providers = C.chain()
    if not providers:
        log.info("no crypto provider enabled (CRYPTO_PROVIDERS)")
        return {"targets": 0}
    gates = [p.gate for p in providers]
    load_states(conn, gates)
    counts = {"targets": 0, "ok": 0, "not_found": 0, "rate_limited": 0, "error": 0, "bars": 0}
    paprika = next((p for p in providers if p.name == "coinpaprika"), None)
    if paprika:
        try:
            coins = C.select(C.parse_tickers(paprika.tickers()), C.top_n())
            store_top(conn, coins)
            conn.commit()
            log.info("top list: %s", ", ".join(c.symbol + ("" if c.tracked else f" ({c.excluded})") for c in coins))
        except Exception as e:  # noqa: BLE001 - the stored list is used when the ranking cannot be read
            log.warning("top list not read (%s); using the stored list", e)
    today = datetime.now(UTC).date()
    rows = conn.execute(
        """select a.id, a.symbol, a.provider_ids, (select max(date) from crypto_prices p where p.asset_id = a.id) as last
           from crypto_assets a where a.tracked order by a.rank""").fetchall()
    for r in rows:
        since = (r["last"] + timedelta(days=1)) if r["last"] else today - timedelta(days=C.FREE_HISTORY_DAYS)
        if since >= today:
            continue                                     # yesterday's close is there: nothing to load
        counts["targets"] += 1
        res = C.fetch(providers, Request(r["id"], since, ticker=(r["provider_ids"] or {}).get("coingecko"), mic=C.MIC))
        counts[res.status] = counts.get(res.status, 0) + 1
        if res.status == OK:
            counts["bars"] += store_bars(conn, r["id"], res)
        else:
            log.warning("%s: %s %s", r["symbol"], res.status, res.message or "")
        conn.commit()
    save_states(conn, gates)
    conn.execute(
        """insert into price_runs (kind, started_at, finished_at, providers, targets, ok, not_found, rate_limited, error, note)
           values ('crypto', %s, now(), %s, %s, %s, %s, %s, %s, %s)""",
        (started, ",".join(p.name for p in providers), counts["targets"], counts["ok"], counts["not_found"], counts["rate_limited"],
         counts["error"], f"{counts['bars']} closes"))
    conn.commit()
    return counts


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s crypto %(message)s")
    argv = list(sys.argv[1:] if argv is None else argv)
    what = argv[0] if argv else "all"
    t0 = time.monotonic()
    rc = 0
    with connect() as conn:
        if what in ("all", "prices"):
            c = run_prices(conn)
            print(f"crypto prices: {c}")
            if c.get("targets") and not c.get("ok"):
                rc = 1                                   # every asset failed: the run is a failure
        if what in ("all", "holdings"):
            from app.crypto import holdings
            h = holdings.run(conn)
            print(f"crypto holdings: {h}")
    print(f"done in {time.monotonic() - t0:.0f}s")
    return rc


if __name__ == "__main__":
    sys.exit(main())
