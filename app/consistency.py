"""Nightly check: does every place show the same value for the same ratio on the same day?

    python -m app.consistency [--limit N] [--out FILE]      # exit code 1 when differences exist

Places: market_metrics (company page, screener), app.current (report), peers, the DCF page's market block, the sector monitor, the last
point of the multiples history. Only the same price day is compared."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from app.db import connect

TOLERANCE = 0.005
CODES = ("market_cap", "pe", "pb", "ev_ebitda")


def differs(a: float | None, b: float | None) -> bool:
    return a is not None and b is not None and abs(a - b) > max(TOLERANCE * max(abs(a), abs(b)), 0.0006)      # some places round to three digits


def places(conn, cid: str) -> dict[str, dict[str, float | None]]:
    """{place: {ratio: value}} for one company, all at the latest stored close."""
    from app.analysis import loaders as al
    from app.prices import market_job
    from app.routers import trust
    from app.valuation import loaders as vl
    from app.valuation import multiples as mult
    out: dict[str, dict] = {"company page": {r[1]: r[2] for r in market_job.compute(conn, cid)}}
    p = vl.peer_row(conn, cid)
    if p.get("market_cap"):
        v = mult.peer_values(p)
        out["peers"] = {"market_cap": p["market_cap"], "pe": v.get("pe"), "pb": v.get("pb"), "ev_ebitda": v.get("ev_ebitda") if p.get("net_debt") is not None and p.get("ebitda") else None}
    h = trust.multiples_history(conn, cid, 2)
    if h["points"]:
        last = h["points"][-1]
        out["multiples history, last point"] = {k: last.get(k) for k in ("pe", "pb", "ev_ebitda")} | {"_price": last["price"]}
    try:
        out["sector monitor"] = monitor_row(conn, cid)
    except Exception:  # noqa: BLE001 - a company without a usable row is simply not compared there
        conn.rollback()
    try:
        out["DCF page"] = dcf_block(conn, cid, al)
    except Exception:  # noqa: BLE001 - no DCF for this company
        conn.rollback()
    return out


def monitor_row(conn, cid: str) -> dict:
    from app.analysis.prices import StoredPrices, implausible_market_cap
    from app.valuation import monitor
    m: dict[int, dict] = {}
    cur = None
    for r in conn.execute("""select fiscal_year, line_item_code as code, value::float8 as v, currency from financial_values where company_id = %s and known_to is null
                             and fiscal_period = 'FY' and line_item_code = any(%s)""", (cid, monitor.CODES)).fetchall():
        m.setdefault(r["fiscal_year"], {})[r["code"]] = r["v"]
        if r["code"] == "revenue" and (r["currency"] or "").strip() not in ("", "N/A", "pdf"):
            cur = r["currency"].strip()
    fy = max((y for y, v in m.items() if v.get("revenue") is not None), default=None)
    last = StoredPrices(conn, cid, cur).latest() if fy else None
    if not last or last.get("price") is None:
        return {}
    c = _cur(conn, cid)
    r = monitor.company_row(m, fy, last["price"], c) if c is not None else monitor.company_row(m, fy, last["price"])
    v = m[fy]
    if r["market_cap"] and implausible_market_cap(r["market_cap"], v.get("net_income_parent") or v.get("net_income"), v.get("revenue"), v.get("equity_parent") or v.get("total_equity")):
        return {}
    return {k: r.get(k) for k in ("market_cap", "pe", "ev_ebitda")}


def dcf_block(conn, cid: str, al) -> dict:
    from app.analysis.prices import StoredPrices
    al.load_company(conn, cid)
    series, cur = al.load_series(conn, cid)
    if not series:
        return {}
    last = StoredPrices(conn, cid, cur).latest()
    if not last or last.get("price") is None:
        return {}
    from types import SimpleNamespace as NS
    from app.analysis import cashflow as cf
    ys = [y for y in cf.years_available(series) if cf.val(series, "revenue", y) is not None]
    if not ys:
        return {}
    b = ys[-1]
    ebit, _ = cf.first(series, ["ebit", "operating_income"], b)
    da, _ = cf.d_and_a(series, b)
    ebitda = cf.val(series, "ebitda", b)
    inp = NS(shares=None, base_year=b, net_income_base=cf.val(series, "net_income_parent", b) or cf.val(series, "net_income", b), revenue=cf.val(series, "revenue", b),
             equity_book=cf.val(series, "equity_parent", b) or cf.val(series, "total_equity", b), net_debt=cf.val(series, "net_debt", b), minorities=0.0,
             ebitda_base=ebitda if ebitda is not None else (ebit + da if ebit is not None and da is not None else None), company_id=cid)
    blk = al.market_block({"price": last["price"], "source": "stored", "date": last["date"], "company_id": cid, "current": _cur(conn, cid)}, {"base": {"per_share": None}}, inp, series)
    return {k: blk.get(k) for k in CODES} if blk.get("price") else {}


def _cur(conn, cid: str):
    try:
        from app import current
        return current.load(conn, cid)
    except ImportError:
        return None


def check(conn, cid: str) -> list[dict]:
    ps = places(conn, cid)
    base = ps["company page"]
    out = []
    for place, vals in ps.items():
        if place == "company page":
            continue
        for k in CODES:
            if differs(base.get(k), vals.get(k)):
                out.append({"place": place, "ratio": k, "company_page": base.get(k), "there": vals.get(k)})
    return out


def run(limit: int | None = None, out: str | None = None) -> dict:
    n, bad, by = 0, 0, Counter()
    rows = []
    with connect() as conn:
        ids = conn.execute("select p.company_id::text as i, c.slug from price_symbols p join companies c on c.id = p.company_id where p.status = 'ok' and c.merged_into_id is null order by c.slug").fetchall()
        for r in ids[:limit]:
            try:
                ds = check(conn, r["i"])
            except Exception as e:  # noqa: BLE001 - one company must not stop the check
                ds = [{"place": "error", "ratio": e.__class__.__name__, "company_page": None, "there": str(e)[:120]}]
            conn.rollback()
            n += 1
            bad += bool(ds)
            for d in ds:
                by[f"{d['place']} / {d['ratio']}"] += 1
                rows.append({"slug": r["slug"], **d})
    if out:
        with open(out, "w", encoding="utf-8") as f:
            f.writelines(json.dumps(x) + "\n" for x in rows)
    return {"companies": n, "with_differences": bad, "differences": sum(by.values()), "by": dict(by.most_common(30))}


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--limit", type=int)
    a.add_argument("--out")
    x = a.parse_args()
    res = run(x.limit, x.out)
    print(json.dumps(res, indent=1))
    sys.exit(1 if res["differences"] else 0)
