"""Market sentiment job: the OCF sentiment index per region, the whole history recomputed (a few seconds per region).
Runs after the daily prices (app.worker prices slot).

    python -m app.market_sentiment                # every region
    python -m app.market_sentiment --region US
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import UTC, datetime

from app import market_sentiment as M
from app.db import connect

log = logging.getLogger("market_sentiment")


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s market_sentiment %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--region", choices=sorted(M.REGIONS))
    a = ap.parse_args(argv)
    today = datetime.now(UTC).date()
    t0 = time.monotonic()
    with connect() as conn:
        for code, reg in M.REGIONS.items():
            if a.region and a.region != code:
                continue
            data = M.load_region(conn, reg, today)
            raw, pct = M.compute(data)
            n = M.store(conn, code, raw, pct, data["sources"]) if len(pct) else 0
            conn.commit()
            last = pct["score"].dropna() if len(pct) else []
            print(f"{code}: {n} days stored, latest {round(float(last.iloc[-1]), 1) if len(last) else None} "
                  f"({data['sources']}, {len(data['px'].columns) if len(data['px']) else 0} companies with prices)")
    print(f"done in {time.monotonic() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
