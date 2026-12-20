"""One gate per price provider: spacing between requests, Retry-After, jittered backoff and a circuit breaker.

- every request waits for the provider's minimum interval (PRICES_MIN_INTERVAL_<PROVIDER>, seconds) plus up to a
  quarter of it as jitter, so a run never fires requests back to back;
- a failure (rate limit or error) pushes the next request out by an exponential backoff with jitter, or by the
  provider's Retry-After when it sent one;
- after PRICES_BREAKER_FAILURES failures in a row (default 5) the provider is paused for PRICES_BREAKER_MINUTES
  (default 30) instead of being asked again; a Retry-After longer than the backoff cap pauses it as well;
- an optional request budget per run (PRICES_MAX_REQUESTS_<PROVIDER>) keeps a metered fallback within its plan.

The state of the breaker is kept in `price_providers` (load_states / save_states), so the next run and the status
endpoint (/v1/prices/status) see a paused provider.
"""
from __future__ import annotations

import random
import time
from datetime import UTC, datetime


def _num(name: str, default: float | None) -> float | None:
    from app.prices import env
    raw = env(name)
    if raw in (None, ""):
        return default
    try:
        return float(raw)
    except ValueError:
        return default


class Gate:
    def __init__(self, name: str, min_interval: float = 1.0, max_requests: int | None = None, breaker_failures: int = 5,
                 breaker_minutes: float = 30.0, backoff_base: float = 5.0, backoff_max: float = 300.0,
                 clock=time.time, sleep=time.sleep, rand=random.random):
        self.name = name
        self.min_interval = max(0.0, min_interval)
        self.max_requests = max_requests
        self.breaker_failures = max(1, breaker_failures)
        self.breaker_minutes = breaker_minutes
        self.backoff_base = backoff_base
        self.backoff_max = backoff_max
        self.clock, self.sleep, self.rand = clock, sleep, rand
        self.consecutive_failures = 0
        self.open_until = 0.0          # epoch seconds; the breaker is open while clock() < open_until
        self.next_at = 0.0             # earliest start of the next request
        self.requests = 0              # requests sent in this run
        self.last_error: str | None = None
        self.last_error_at: float | None = None
        self.last_ok_at: float | None = None

    @classmethod
    def from_env(cls, name: str, min_interval: float, max_requests: int | None = None, **kw) -> Gate:
        key = name.upper()
        budget = _num(f"PRICES_MAX_REQUESTS_{key}", max_requests)
        return cls(name, min_interval=_num(f"PRICES_MIN_INTERVAL_{key}", min_interval) or 0.0,
                   max_requests=int(budget) if budget is not None and budget >= 0 else None,
                   breaker_failures=int(_num("PRICES_BREAKER_FAILURES", 5) or 5),
                   breaker_minutes=_num("PRICES_BREAKER_MINUTES", 30.0) or 30.0, **kw)

    # ---- state ----
    def is_open(self) -> bool:
        return self.clock() < self.open_until

    def unavailable(self) -> str | None:
        """Why no request may be sent now (breaker open, budget used up), else None."""
        if self.is_open():
            until = datetime.fromtimestamp(self.open_until, UTC).strftime("%Y-%m-%d %H:%M UTC")
            return f"{self.name} paused until {until} after {self.consecutive_failures} failures in a row"
        if self.max_requests is not None and self.requests >= self.max_requests:
            return f"{self.name}: request budget of this run used up ({self.max_requests})"
        return None

    # ---- around each request ----
    def wait(self) -> None:
        now = self.clock()
        if self.next_at > now:
            self.sleep(self.next_at - now)
        self.requests += 1
        self.next_at = self.clock() + self.min_interval * (1.0 + 0.25 * self.rand())

    def success(self) -> None:
        self.consecutive_failures = 0
        self.last_ok_at = self.clock()

    def failure(self, kind: str, retry_after: float | None = None, message: str | None = None) -> None:
        now = self.clock()
        self.consecutive_failures += 1
        self.last_error = f"{kind}: {message}" if message else kind
        self.last_error_at = now
        # exponential backoff with jitter (half fixed, half random), capped
        cap = min(self.backoff_max, self.backoff_base * 2 ** (self.consecutive_failures - 1))
        delay = cap * (0.5 + 0.5 * self.rand())
        if retry_after is not None and retry_after > 0:
            if retry_after > self.backoff_max:         # a long Retry-After: pause instead of sleeping in the run
                self.open_until = max(self.open_until, now + retry_after)
            delay = max(retry_after, self.min_interval)
        self.next_at = max(self.next_at, now + min(delay, self.backoff_max))
        if self.consecutive_failures >= self.breaker_failures:
            self.open_until = max(self.open_until, now + self.breaker_minutes * 60)

    # ---- persistence (price_providers) ----
    def restore(self, row: dict) -> None:
        self.consecutive_failures = int(row.get("consecutive_failures") or 0)
        self.open_until = row["open_until"].timestamp() if row.get("open_until") else 0.0
        self.last_error = row.get("last_error")
        self.last_error_at = row["last_error_at"].timestamp() if row.get("last_error_at") else None
        self.last_ok_at = row["last_ok_at"].timestamp() if row.get("last_ok_at") else None

    def state(self) -> dict:
        ts = lambda x: datetime.fromtimestamp(x, UTC) if x else None  # noqa: E731
        return {"provider": self.name, "consecutive_failures": self.consecutive_failures,
                "open_until": ts(self.open_until) if self.open_until > self.clock() else None,
                "last_error": self.last_error, "last_error_at": ts(self.last_error_at), "last_ok_at": ts(self.last_ok_at)}


def load_states(conn, gates) -> None:
    gates = list(gates)
    if not gates:
        return
    rows = conn.execute("select * from price_providers where provider = any(%s)", ([g.name for g in gates],)).fetchall()
    by = {r["provider"]: r for r in rows}
    for g in gates:
        if g.name in by:
            g.restore(by[g.name])


def save_states(conn, gates) -> None:
    for g in gates:
        s = g.state()
        conn.execute(
            """insert into price_providers (provider, consecutive_failures, open_until, last_error, last_error_at, last_ok_at, updated_at)
               values (%(provider)s, %(consecutive_failures)s, %(open_until)s, %(last_error)s, %(last_error_at)s, %(last_ok_at)s, now())
               on conflict (provider) do update set consecutive_failures = excluded.consecutive_failures,
                 open_until = excluded.open_until, last_error = excluded.last_error, last_error_at = excluded.last_error_at,
                 last_ok_at = coalesce(excluded.last_ok_at, price_providers.last_ok_at), updated_at = now()""", s)
