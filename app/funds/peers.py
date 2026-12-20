"""Comparable funds by what they hold, not by a category list: among the newest filing of each series, the funds whose
portfolios overlap most (sum of the smaller weight of each common issuer, issuers keyed by LEI / CUSIP issuer part / name).

    python -m app.funds.peers

Candidates by cosine similarity of the weight vectors (sparse product in blocks), then the exact overlap for the best of them.
Fund families that put the same portfolio in several series (feeder, share class series) are peers of each other too; the
page says so by the overlap near 100 %."""
from __future__ import annotations

import sys
import time

import numpy as np

PEERS = 10
CANDIDATES = 40
BLOCK = 512
MIN_OVERLAP = 5.0       # % of net assets: less is no comparable portfolio


def exact(a_keys, a_pct, b_keys, b_pct) -> tuple[float, int]:
    """Overlap in % of net assets and the number of common issuers; long weights only. Pure."""
    da = {k: w for k, w in zip(a_keys, a_pct) if w > 0}
    tot, n = 0.0, 0
    for k, w in zip(b_keys, b_pct):
        if w > 0 and k in da:
            tot += min(da[k], w)
            n += 1
    return tot, n


def refresh() -> dict:
    from scipy import sparse

    from app.db import connect
    t = time.monotonic()
    with connect() as conn:
        rows = conn.execute("""select w.fund_id::text as id, f.series_id, w.keys, w.pct from fund_weights w join funds f on f.id = w.fund_id
                               where f.is_latest and coalesce(f.total_net_assets, 0) > 0""").fetchall()
    ids = [r["id"] for r in rows]
    series = [r["series_id"] for r in rows]
    col: dict[int, int] = {}
    ri, ci, vals = [], [], []
    for n, r in enumerate(rows):
        for k, w in zip(r["keys"], r["pct"]):
            if w > 0:
                ri.append(n)
                ci.append(col.setdefault(k, len(col)))
                vals.append(w)
    m = sparse.csr_matrix((np.asarray(vals, dtype=np.float32), (ri, ci)), shape=(len(rows), len(col)))
    norm = np.sqrt(np.asarray(m.multiply(m).sum(axis=1)).ravel())
    norm[norm == 0] = 1.0
    mn = sparse.diags(1.0 / norm) @ m
    mt = mn.T.tocsr()
    out: list[tuple] = []
    for s in range(0, len(rows), BLOCK):
        sim = (mn[s:s + BLOCK] @ mt).toarray()
        for j in range(sim.shape[0]):
            i = s + j
            sim[j, i] = -1
            cand = np.argpartition(-sim[j], min(CANDIDATES, len(rows) - 1))[:CANDIDATES]
            scored = []
            for c in cand:
                if sim[j, c] <= 0 or (series[c] and series[c] == series[i]):
                    continue
                ov, common = exact(rows[i]["keys"], rows[i]["pct"], rows[c]["keys"], rows[c]["pct"])
                if ov >= MIN_OVERLAP:
                    scored.append((ov, common, c))
            scored.sort(key=lambda x: -x[0])
            out += [(ids[i], ids[c], rank + 1, round(ov, 4), common) for rank, (ov, common, c) in enumerate(scored[:PEERS])]
    with connect() as conn:
        conn.execute("truncate fund_peers")
        with conn.cursor() as cur:
            cur.executemany("insert into fund_peers (fund_id, peer_id, rank, overlap_pct, common) values (%s, %s, %s, %s, %s)", out)
        conn.commit()
    return {"funds": len(rows), "issuers": len(col), "peer_rows": len(out), "seconds": round(time.monotonic() - t)}


if __name__ == "__main__":
    print(refresh())
    sys.exit(0)
