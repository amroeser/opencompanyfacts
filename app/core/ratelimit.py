"""Token-bucket rate limiting per identity (API key or anonymous client).

In-process buckets: exact per API worker process. With N worker processes the effective limit is up to
N × the configured value; the deployment runs one process per pod and scales pods behind a gateway that
enforces the global limit. Headers follow the IETF
RateLimit-* draft plus Retry-After on 429.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass


@dataclass
class Bucket:
    capacity: float
    tokens: float
    rate: float  # tokens per second
    updated: float


class Limiter:
    def __init__(self) -> None:
        self._buckets: dict[str, Bucket] = {}
        self._lock = threading.Lock()

    def hit(self, identity: str, per_minute: int) -> tuple[bool, int, int, int]:
        """-> (allowed, limit, remaining, reset_seconds). per_minute <= 0 means unlimited."""
        if per_minute <= 0:
            return True, 0, 0, 0
        now = time.monotonic()
        with self._lock:
            b = self._buckets.get(identity)
            if b is None or b.capacity != per_minute:
                b = Bucket(capacity=per_minute, tokens=per_minute, rate=per_minute / 60.0, updated=now)
                self._buckets[identity] = b
            b.tokens = min(b.capacity, b.tokens + (now - b.updated) * b.rate)
            b.updated = now
            if b.tokens >= 1:
                b.tokens -= 1
                return True, per_minute, int(b.tokens), int((b.capacity - b.tokens) / b.rate)
            wait = (1 - b.tokens) / b.rate
            return False, per_minute, 0, max(1, int(wait + 0.999))
            # (bucket map grows with identities; pruned below)

    def prune(self, idle_seconds: float = 900) -> None:
        cutoff = time.monotonic() - idle_seconds
        with self._lock:
            for k in [k for k, b in self._buckets.items() if b.updated < cutoff]:
                del self._buckets[k]


limiter = Limiter()
