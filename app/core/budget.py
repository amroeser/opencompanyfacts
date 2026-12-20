"""Run budgets that grow with the backlog, so a scheduled job finishes a large queue (new index constituents, a
freshly loaded universe) in days instead of months, and stays short once it has caught up.

    minutes = run_minutes(base=20, backlog=len(due), per_item=0.5, cap=120)
    batch = run_batch(base=12, backlog=len(due), runs=7)          # clear the queue within about a week of runs
"""
from __future__ import annotations

import math


def run_minutes(base: float, backlog: int, per_item: float, cap: float) -> float:
    """Minutes for one run: `base`, raised to what the backlog needs (backlog x per_item), at most `cap`
    (never below base, so an explicit small budget is not cut)."""
    return max(base, min(cap, backlog * per_item))


def run_batch(base: int, backlog: int, runs: int, cap: int | None = None) -> int:
    """Items for one run: at least `base`, enough to clear the backlog within `runs` runs, at most `cap`."""
    n = max(base, math.ceil(backlog / max(runs, 1)))
    return min(n, cap) if cap else n
