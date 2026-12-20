"""Usage metering: request counts per identity / day / route, aggregated in memory, flushed to Postgres.

Identity is the API key id or 'anon' — never an IP address or e-mail (privacy). Route is the route
template (`/v1/companies/{key}`), never the concrete URL with query string.
Daily quotas are checked against the flushed table plus the unflushed in-memory counts.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict
from datetime import UTC, date, datetime

from app.db import connect

log = logging.getLogger("opencompanyfacts.metering")
FLUSH_EVERY = 15.0


class Meter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending: dict[tuple[str, date, str, str], list[int]] = defaultdict(lambda: [0, 0, 0])
        self._today_counts: dict[tuple[str, date], int] = {}
        self._last_flush = time.monotonic()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    @staticmethod
    def today() -> date:
        return datetime.now(UTC).date()

    def record(self, identity: str, method: str, route: str, status: int, ms: int) -> None:
        d = self.today()
        with self._lock:
            row = self._pending[(identity, d, method, route)]
            row[0] += 1
            row[1] += 1 if status >= 400 else 0
            row[2] += ms
            if (identity, d) in self._today_counts:
                self._today_counts[(identity, d)] += 1

    def used_today(self, identity: str) -> int:
        d = self.today()
        with self._lock:
            if (identity, d) in self._today_counts:
                return self._today_counts[(identity, d)]
        try:
            with connect() as conn:
                n = conn.execute("select coalesce(sum(requests), 0)::bigint as n from api_usage where identity = %s and day = %s",
                                 (identity, d)).fetchone()["n"]
        except Exception:  # noqa: BLE001 - quota check must not take the API down
            n = 0
        with self._lock:
            pending = sum(v[0] for (i, dd, _, _), v in self._pending.items() if i == identity and dd == d)
            self._today_counts[(identity, d)] = int(n) + pending
            return self._today_counts[(identity, d)]

    def flush(self) -> int:
        with self._lock:
            rows = [(i, d, m, r, v[0], v[1], v[2]) for (i, d, m, r), v in self._pending.items()]
            self._pending.clear()
            # drop yesterday's quota cache
            today = self.today()
            self._today_counts = {k: v for k, v in self._today_counts.items() if k[1] == today}
        if not rows:
            return 0
        try:
            with connect() as conn, conn.cursor() as cur:
                cur.executemany(
                    """insert into api_usage (identity, day, method, route, requests, errors, total_ms)
                       values (%s,%s,%s,%s,%s,%s,%s)
                       on conflict (identity, day, method, route) do update set
                         requests = api_usage.requests + excluded.requests,
                         errors = api_usage.errors + excluded.errors,
                         total_ms = api_usage.total_ms + excluded.total_ms""", rows)
                conn.commit()
        except Exception:  # noqa: BLE001
            log.exception("usage flush failed; %d rows dropped", len(rows))
        return len(rows)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()

        def loop():
            while not self._stop.wait(FLUSH_EVERY):
                self.flush()

        self._thread = threading.Thread(target=loop, name="usage-flush", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.flush()


meter = Meter()
