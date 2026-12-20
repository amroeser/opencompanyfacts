"""In-process singleflight with a short result cache, for expensive read endpoints.

Many requests for the same key while the value is being computed wait for that one computation instead of each
running it (one lock per key); the result is kept for `ttl` seconds. Per process: each API worker has its own cache,
which is fine for a few seconds of reuse. Errors are not cached: the next caller computes again.

    _flight = Flight("health_data", ttl=30)
    body = _flight.get(("all",), lambda: expensive(conn))

Routes that use it are sync (FastAPI runs them in a thread pool), so the locks are threading locks.
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Any

_ALL: list[Flight] = []


class Flight:
    def __init__(self, name: str, ttl: float, max_entries: int = 512):
        self.name, self.ttl, self.max_entries = name, float(ttl), max_entries
        self._lock = threading.Lock()
        self._keys: dict[Hashable, list] = {}            # key -> [lock, waiters]
        self._cache: OrderedDict[Hashable, tuple[float, Any]] = OrderedDict()
        self.stats = {"hits": 0, "computed": 0, "shared": 0}
        _ALL.append(self)

    def _fresh(self, key: Hashable) -> tuple[bool, Any]:
        hit = self._cache.get(key)
        if hit is not None and time.monotonic() - hit[0] < self.ttl:
            self._cache.move_to_end(key)
            return True, hit[1]
        return False, None

    def get(self, key: Hashable, compute: Callable[[], Any]) -> Any:
        """The cached value of key, or compute it once for every concurrent caller of the same key."""
        if self.ttl <= 0:
            return compute()
        with self._lock:
            ok, val = self._fresh(key)
            if ok:
                self.stats["hits"] += 1
                return val
            slot = self._keys.setdefault(key, [threading.Lock(), 0])
            slot[1] += 1
        try:
            with slot[0]:
                with self._lock:
                    ok, val = self._fresh(key)
                if ok:   # another caller computed it while this one waited
                    with self._lock:
                        self.stats["shared"] += 1
                    return val
                val = compute()
                with self._lock:
                    self.stats["computed"] += 1
                    self._cache[key] = (time.monotonic(), val)
                    self._cache.move_to_end(key)
                    while len(self._cache) > self.max_entries:
                        self._cache.popitem(last=False)
                return val
        finally:
            with self._lock:
                slot[1] -= 1
                if slot[1] <= 0 and self._keys.get(key) is slot:
                    del self._keys[key]

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()


def reset_all() -> None:
    """Empty every cache (tests, or after an operator fixed data and wants it seen at once)."""
    for f in _ALL:
        f.clear()
