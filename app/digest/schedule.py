"""When a subscription is due, and which window of time its next digest covers."""
from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

CADENCES = ("daily", "twice_daily", "weekly")
PERIOD = {"daily": timedelta(days=1), "twice_daily": timedelta(hours=12), "weekly": timedelta(days=7)}
# cooldown: never two digests closer than this (a changed send hour must not send twice on one day)
MIN_GAP = {"daily": timedelta(hours=20), "twice_daily": timedelta(hours=10), "weekly": timedelta(days=6)}
# a digest never reaches back further than this (after a pause or failures: recent news, not an archive)
MAX_LOOKBACK = {"daily": timedelta(days=2), "twice_daily": timedelta(days=1), "weekly": timedelta(days=8)}


def zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def valid_timezone(name: str) -> bool:
    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError):
        return False


def next_slot(now: datetime, cadence: str, hour: int, weekday: int = 0, tz: str | None = "UTC") -> datetime:
    """The first send time strictly after `now` (UTC), from the local hour in the subscriber's time zone."""
    z = zone(tz)
    local = now.astimezone(z)
    hours = sorted({hour % 24, (hour + 12) % 24}) if cadence == "twice_daily" else [hour % 24]
    best: datetime | None = None
    for d in range(0, 9):
        day = local.date() + timedelta(days=d)
        if cadence == "weekly" and day.weekday() != weekday:
            continue
        for h in hours:
            at = datetime.combine(day, time(h), tzinfo=z).astimezone(UTC)
            if at > now and (best is None or at < best):
                best = at
        if best is not None:
            return best
    raise ValueError("no slot found")  # unreachable for valid input


# rows committed late (a long ingest transaction stamps created_at at its start) still fall into the next window;
# the dedupe table keeps the overlap from sending anything twice
OVERLAP = timedelta(hours=3)


def window(now: datetime, cadence: str, last_sent_at: datetime | None) -> tuple[datetime, datetime]:
    """(since, until) of the next digest: from the end of the last one sent (minus OVERLAP), at most MAX_LOOKBACK
    back; the first digest covers one period."""
    since = (last_sent_at - OVERLAP) if last_sent_at else (now - PERIOD[cadence])
    return max(since, now - MAX_LOOKBACK[cadence]), now


def in_cooldown(now: datetime, cadence: str, last_sent_at: datetime | None) -> bool:
    return last_sent_at is not None and now - last_sent_at < MIN_GAP[cadence]
