"""Fund history: every N-PORT quarter the SEC lists (2019q4 onwards), loaded once each, newest first.

    python -m app.funds.history                 # all quarters not loaded yet
    python -m app.funds.history 2024q1 2023q4   # these quarters (again)
    python -m app.funds.history --classes       # share-class tickers and names only

A quarter: download the zip (420-900 MB), app.funds.lookthrough.load (every filing with portfolio, flows, returns, risk, weights),
record it in fund_quarters, delete the zip. Afterwards the newest filing of each series is marked, the share classes and the
peers by overlap are refreshed. Nothing here is a list kept by hand: quarters come from the SEC listing page, tickers and class
names from the SEC's own files. Source: U.S. SEC, Form N-PORT data sets and company_tickers_mf.json (public domain)."""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

from app.funds import LISTING, ROOT, _ZIP_LINK

CLASSES_URL = "https://www.sec.gov/files/company_tickers_mf.json"
NEED_GB = 3.0     # zip plus what the quarter adds to the database


def quarters(html: str) -> list[tuple[str, str]]:
    """[(quarter, absolute zip URL)] from the SEC listing page, newest first. Pure."""
    return sorted({(q, f"https://www.sec.gov{href}") for href, q in _ZIP_LINK.findall(html)}, reverse=True)


def loaded(conn) -> set[str]:
    return {r["quarter"] for r in conn.execute("select quarter from fund_quarters").fetchall()}


def download(url: str, dest: Path) -> Path:
    from app.ingest_edgar import client, sec_throttle
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(".part")
    for attempt in range(4):
        sec_throttle.wait()
        try:
            with client().stream("GET", url, timeout=1800) as r:
                r.raise_for_status()
                with part.open("wb") as f:
                    for chunk in r.iter_bytes(1 << 20):
                        f.write(chunk)
            part.rename(dest)
            return dest
        except Exception as e:  # noqa: BLE001 - network: try again a few times
            print(f"download {url}: {e.__class__.__name__}: {str(e)[:120]}; retry", flush=True)
            time.sleep(30 * (attempt + 1))
    raise RuntimeError(f"giving up on {url}")


def load_quarter(quarter: str, url: str) -> dict:
    from app.db import connect
    from app.funds import lookthrough
    from app.ingest_edgar import disk_ok
    if not disk_ok(NEED_GB):
        raise SystemExit("disk too full for another quarter")
    dest = ROOT / "data" / "sec" / f"{quarter}_nport.zip"
    if not dest.exists():
        t = time.monotonic()
        download(url, dest)
        print(f"{quarter}: downloaded {dest.stat().st_size / 1e6:.0f} MB in {time.monotonic() - t:.0f} s", flush=True)
    t = time.monotonic()
    res = lookthrough.load(dest)
    with connect() as conn:
        conn.execute("""insert into fund_quarters (quarter, filings) values (%s, %s)
                        on conflict (quarter) do update set filings = excluded.filings, loaded_at = now()""", (quarter, res["stored"]))
        conn.commit()
    dest.unlink(missing_ok=True)
    print(f"{quarter}: {res} in {time.monotonic() - t:.0f} s", flush=True)
    return res


def classes() -> int:
    """Share classes with ticker from the SEC's mutual fund ticker file: {fields: [cik, seriesId, classId, symbol], data: [...]}.
    Class names are not in it; the ticker is what a reader looks for."""
    from app.db import connect
    from app.ingest_edgar import sec_get
    js = sec_get(CLASSES_URL).json()
    idx = {f: n for n, f in enumerate(js["fields"])}
    rows = [(r[idx["classId"]], r[idx["seriesId"]], str(r[idx["cik"]]), r[idx["symbol"]]) for r in js["data"] if r[idx["classId"]]]
    with connect() as conn, conn.cursor() as cur:
        cur.executemany("""insert into fund_classes (class_id, series_id, cik, ticker) values (%s, %s, %s, %s)
                           on conflict (class_id) do update set series_id = excluded.series_id, cik = excluded.cik, ticker = excluded.ticker, updated_at = now()""", rows)
        conn.commit()
    print(f"share classes: {len(rows)}", flush=True)
    return len(rows)


def main(argv: list[str]) -> int:
    from app.db import connect
    from app.ingest_edgar import sec_get
    if "--classes" in argv:
        classes()
        return 0
    want = [a for a in argv if re.fullmatch(r"\d{4}q[1-4]", a)]
    listed = quarters(sec_get(LISTING).text)
    with connect() as conn:
        done = loaded(conn)
    todo = [(q, u) for q, u in listed if (q in want if want else q not in done)]
    print(f"N-PORT quarters listed {len(listed)}, loaded {len(done)}, to load {[q for q, _ in todo]}", flush=True)
    for q, u in todo:
        load_quarter(q, u)
    from app.funds import refresh_extras
    refresh_extras()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
