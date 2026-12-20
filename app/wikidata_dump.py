"""Wikidata items for LEIs and CIKs, from the official dump (dumps.wikimedia.org, CC0).

    python -m app.wikidata_dump [--max-hours 12] [--bytes N]      # N: only the first N compressed bytes (a trial)

The query service and the API are closed to bots by robots.txt, so an item can be found by LEI only in the dump. The job
streams latest-truthy.nt.bz2 (about 44 GB, nothing is stored), keeps LEI (P1278), CIK (P5531) and ISIN (P946) triples of our
companies and fills companies.wikidata_id where it is empty and the match is unique. One core for about six hours;
run it a few times a year (worker job wikidata_dump, not more than one connection).
"""
from __future__ import annotations

import bz2
import re
import sys
import time

import httpx

from app.db import connect
from app.wikimedia import user_agent

URL = "https://dumps.wikimedia.org/wikidatawiki/entities/latest-truthy.nt.bz2"
TRIPLE = re.compile(rb'^<http://www\.wikidata\.org/entity/(Q\d+)> <http://www\.wikidata\.org/prop/direct/(P1278|P5531|P946)> "([^"]+)"', re.M)


class Scanner:
    """Feed compressed bytes; yields (property, value, item). Handles multi-stream bz2 and lines cut by a block."""

    def __init__(self):
        self.dec, self.rest, self.plain = bz2.BZ2Decompressor(), b"", 0

    def feed(self, chunk: bytes):
        while chunk:
            out = self.dec.decompress(chunk)
            chunk = b""
            if self.dec.eof:
                chunk, self.dec = self.dec.unused_data, bz2.BZ2Decompressor()
            self.plain += len(out)
            data = self.rest + out
            cut = data.rfind(b"\n") + 1
            self.rest = data[cut:]
            for q, p, v in TRIPLE.findall(data[:cut]):
                yield p.decode(), v.decode("utf-8", "replace"), q.decode()


def stream(client, limit: int | None, deadline: float):
    """Compressed bytes of the dump; a broken connection goes on at the same byte (same file: ETag checked)."""
    pos, etag, fails = 0, None, 0
    while limit is None or pos < limit:
        try:
            with client.stream("GET", URL, headers={"Range": f"bytes={pos}-"} if pos else {}) as r:
                if r.status_code not in (200, 206) or (pos and r.status_code != 206):
                    raise RuntimeError(f"dump: HTTP {r.status_code}")
                if etag and r.headers.get("etag") != etag:
                    raise RuntimeError("dump was replaced during the run; start again")
                etag = r.headers.get("etag")
                for chunk in r.iter_bytes(1 << 20):
                    pos, fails = pos + len(chunk), 0
                    yield chunk
                    if time.monotonic() > deadline or (limit and pos >= limit):
                        return
                return
        except httpx.TransportError:
            fails += 1
            if fails > 5:
                raise
            time.sleep(30 * fails)


def apply(conn, found: dict[str, dict[str, set[str]]]) -> dict[str, int]:
    """Set wikidata_id where it is empty: LEI first, then CIK; only unique matches, an item is given to one company."""
    n = {"lei": 0, "cik": 0}
    for prop, col in (("P1278", "lei"), ("P5531", "cik")):
        for value, qids in found.get(prop, {}).items():
            if len(qids) != 1:
                continue
            q = next(iter(qids))
            r = conn.execute(
                f"""update companies set wikidata_id = %s where {col} = %s and wikidata_id is null and merged_into_id is null
                      and not exists (select 1 from companies o where o.wikidata_id = %s and o.merged_into_id is null)""",
                (q, value.zfill(10) if col == "cik" else value, q))
            n[col] += r.rowcount
    conn.commit()
    return n


def main() -> None:
    a = sys.argv
    hours = float(a[a.index("--max-hours") + 1]) if "--max-hours" in a else 12
    limit = int(a[a.index("--bytes") + 1]) if "--bytes" in a else None
    with connect() as conn:
        rows = conn.execute("""select lei, cik from companies where merged_into_id is null and wikidata_id is null
                                 and (lei is not null or cik is not null)""").fetchall()
    want = {"P1278": {r["lei"] for r in rows if r["lei"]}, "P5531": {r["cik"] for r in rows if r["cik"]}}
    found: dict[str, dict[str, set[str]]] = {"P1278": {}, "P5531": {}}
    s, t0, seen = Scanner(), time.monotonic(), 0
    with httpx.Client(headers={"User-Agent": user_agent()}, timeout=120, follow_redirects=True) as client:
        for chunk in stream(client, limit, t0 + hours * 3600):
            seen += len(chunk)
            for prop, value, q in s.feed(chunk):
                v = value.zfill(10) if prop == "P5531" else value.strip().upper()
                if v in want.get(prop, ()):
                    found[prop].setdefault(v, set()).add(q)
    print(f"read {seen / 1e9:.2f} GB compressed ({s.plain / 1e9:.1f} GB text) in {(time.monotonic() - t0) / 60:.0f} min; "
          f"matches: {({p: len(v) for p, v in found.items()})} of {({p: len(v) for p, v in want.items()})}", flush=True)
    with connect() as conn:
        print("companies linked:", apply(conn, found))


if __name__ == "__main__":
    main()
