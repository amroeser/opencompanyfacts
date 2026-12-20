"""One pace for all SEC requests of this machine: at most about 5 per second, over all processes and containers.

The SEC allows 10 requests per second per user "regardless of the number of machines". Each job used to count for
itself, so two jobs at once could reach 10. The time of the last request is now kept in one locked file in the data
folder. If that file cannot be used (read-only folder, Windows), the pace holds for this process only.
"""
from __future__ import annotations

import time
from pathlib import Path

GAP_S = 0.21
FILE = Path(__file__).resolve().parent.parent / "data" / "sec" / ".pace"
_last = 0.0


def _wait_local() -> None:
    global _last
    pause = GAP_S - (time.monotonic() - _last)
    if pause > 0:
        time.sleep(pause)
    _last = time.monotonic()


def wait() -> None:
    """Returns when the next SEC request may start."""
    try:
        import fcntl
        FILE.parent.mkdir(parents=True, exist_ok=True)
        with FILE.open("a+") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            fh.seek(0)
            try:
                last = float(fh.read().strip() or 0)
            except ValueError:
                last = 0.0
            pause = GAP_S - (time.time() - last)
            if 0 < pause <= GAP_S:      # a clock set back must not stop everything
                time.sleep(pause)
            fh.seek(0)
            fh.truncate()
            fh.write(repr(time.time()))
    except (OSError, ImportError):
        _wait_local()
