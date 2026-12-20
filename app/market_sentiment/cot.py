"""CFTC Commitments of Traders (legacy report, futures only): speculators' net positions in equity index, interest rate,
currency and commodity futures. US government data, public domain. Source: the CFTC Public Reporting Environment
(publicreporting.cftc.gov, Socrata dataset 6dca-aqww); robots.txt allows /resource/ and asks for a Crawl-delay of 1 s
(requests go through app.regulation.fetch.get: robots.txt, at least 5 s between requests). Published on Fridays
15:30 Eastern time with the positions of the Tuesday before.

Which contracts (rule, no hand-kept list): on the latest report date, the largest contracts by open interest of each
commodity subgroup (six in stock indices, two in interest rates and currencies, one elsewhere), leaving out
total-return, dividend and micro futures (the CFTC's consolidated rows hold the micro contracts).

    python -m app.market_sentiment.cot             # tracked contracts, new reports (first run: four years)
"""
from __future__ import annotations

import logging
import re
import sys
from datetime import date, timedelta

from app.db import connect

log = logging.getLogger("cot")

URL = "https://publicreporting.cftc.gov/resource/6dca-aqww.json"
HISTORY_DAYS = 4 * 365 + 30
PER_SUBGROUP = {"equity_index": 6, "rates": 2, "fx": 2}
# not a directional position: total-return and dividend futures; micro contracts are counted in the CFTC's "Consolidated"
# rows (S&P 500, Nasdaq-100, DJIA), which carry the subgroup while the single contracts they combine do not
NOT_DIRECTIONAL = ("DIVIDEND", "TOTL", "TOTAL RETURN", "ADJUSTED INT RATE", "MICRO")
US_EQUITY = ("S&P 500", "NASDAQ", "DJIA", "DOW JONES", "RUSSELL")
FIELDS = {"open_interest": "open_interest_all", "noncomm_long": "noncomm_positions_long_all", "noncomm_short": "noncomm_positions_short_all",
          "noncomm_spread": "noncomm_postions_spread_all", "comm_long": "comm_positions_long_all", "comm_short": "comm_positions_short_all",
          "nonrept_long": "nonrept_positions_long_all", "nonrept_short": "nonrept_positions_short_all"}


def category(group: str | None, subgroup: str | None) -> str:
    g, s = (group or "").upper(), (subgroup or "").upper()
    if "STOCK INDICES" in s or "STOCK INDEX" in s:
        return "equity_index"
    if "INTEREST RATE" in s:
        return "rates"
    if "CURRENC" in s:
        return "fx"
    if any(w in s for w in ("PETROLEUM", "NATURAL GAS", "ELECTRICITY", "ENERGY")):
        return "energy"
    if "METAL" in s:
        return "metals"
    if "AGRICULTURE" in g or any(w in s for w in ("GRAINS", "LIVESTOCK", "SOFTS", "DAIRY", "OILSEED", "FIBER")):
        return "agriculture"
    return "other"


def _int(v) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def parse_row(r: dict) -> dict:
    """One Socrata row -> position row (net speculative position and its share of open interest). Pure."""
    out = {k: _int(r.get(f)) for k, f in FIELDS.items()}
    out["code"] = (r.get("cftc_contract_market_code") or "").strip()
    out["report_date"] = date.fromisoformat((r.get("report_date_as_yyyy_mm_dd") or "")[:10])
    lo, sh = out["noncomm_long"], out["noncomm_short"]
    out["net_spec"] = lo - sh if lo is not None and sh is not None else None
    oi = out["open_interest"]
    out["net_spec_share"] = out["net_spec"] / oi if out["net_spec"] is not None and oi else None
    return out


def choose(rows: list[dict]) -> list[dict]:
    """Markets of the latest report with category, region and the tracked flag by the open-interest rule. Pure."""
    markets = []
    for r in rows:
        code = (r.get("cftc_contract_market_code") or "").strip()
        if not code:
            continue
        cat = category(r.get("commodity_group_name"), r.get("commodity_subgroup_name"))
        name = r.get("market_and_exchange_names") or code
        markets.append({"code": code, "name": name, "commodity_group": r.get("commodity_group_name"),
                        "commodity_subgroup": r.get("commodity_subgroup_name"), "category": cat,
                        "region": "US" if cat == "equity_index" and any(w in name.upper() for w in US_EQUITY) else None,
                        "open_interest": _int(r.get("open_interest_all")) or 0, "tracked": False})
    by: dict[tuple, list[dict]] = {}
    for m in markets:
        if m["category"] != "other" and not any(w in m["name"].upper() for w in NOT_DIRECTIONAL):
            by.setdefault((m["category"], m["commodity_subgroup"]), []).append(m)
    for (cat, _), ms in by.items():
        for m in sorted(ms, key=lambda x: -x["open_interest"])[:PER_SUBGROUP.get(cat, 1)]:
            m["tracked"] = True
    return markets


def percentile_3y(values: list[float], current: float) -> float | None:
    """Percentile (0..100) of the current value among the previous three years of weekly values. Pure."""
    vs = [v for v in values if v is not None]
    if len(vs) < 52:
        return None
    return 100.0 * (sum(v < current for v in vs) + 0.5 * sum(v == current for v in vs)) / len(vs)


def _get(params: dict) -> list[dict]:
    from app.regulation.fetch import get
    body = get(URL, params=params).json()
    return body if isinstance(body, list) else []


def run(conn) -> dict:
    latest = _get({"$select": "max(report_date_as_yyyy_mm_dd) as d"})
    if not latest or not latest[0].get("d"):
        return {"error": "no report date"}
    d = latest[0]["d"][:10]
    markets = choose(_get({"$where": f"report_date_as_yyyy_mm_dd = '{d}T00:00:00.000'", "$limit": 5000}))
    for m in markets:
        conn.execute(
            """insert into cot_markets (code, name, commodity_group, commodity_subgroup, category, region, tracked, open_interest, updated_at)
               values (%(code)s, %(name)s, %(commodity_group)s, %(commodity_subgroup)s, %(category)s, %(region)s, %(tracked)s, %(open_interest)s, now())
               on conflict (code) do update set name = excluded.name, commodity_group = excluded.commodity_group,
                 commodity_subgroup = excluded.commodity_subgroup, category = excluded.category, region = excluded.region,
                 tracked = excluded.tracked, open_interest = excluded.open_interest, updated_at = now()""", m)
    conn.commit()
    tracked = [m["code"] for m in markets if m["tracked"]]
    last = conn.execute("select min(x) as d from (select max(report_date) as x from cot_positions where code = any(%s) group by code) t",
                        (tracked,)).fetchone()["d"]
    have = conn.execute("select count(distinct code) as n from cot_positions where code = any(%s)", (tracked,)).fetchone()["n"]
    since = (last - timedelta(days=14)) if last and have == len(tracked) else date.fromisoformat(d) - timedelta(days=HISTORY_DAYS)
    codes = ",".join(f"'{c}'" for c in tracked if re.fullmatch(r"[A-Za-z0-9+]+", c))   # CFTC codes: "13874A", "13874+"
    rows = _get({"$where": f"cftc_contract_market_code in ({codes}) and report_date_as_yyyy_mm_dd >= '{since.isoformat()}T00:00:00.000'",
                 "$order": "report_date_as_yyyy_mm_dd", "$limit": 50000})
    n = 0
    for r in rows:
        p = parse_row(r)
        if p["code"] not in tracked:
            continue
        conn.execute(
            """insert into cot_positions (code, report_date, open_interest, noncomm_long, noncomm_short, noncomm_spread, comm_long, comm_short,
                                          nonrept_long, nonrept_short, net_spec, net_spec_share, fetched_at)
               values (%(code)s, %(report_date)s, %(open_interest)s, %(noncomm_long)s, %(noncomm_short)s, %(noncomm_spread)s, %(comm_long)s,
                       %(comm_short)s, %(nonrept_long)s, %(nonrept_short)s, %(net_spec)s, %(net_spec_share)s, now())
               on conflict (code, report_date) do update set open_interest = excluded.open_interest, noncomm_long = excluded.noncomm_long,
                 noncomm_short = excluded.noncomm_short, noncomm_spread = excluded.noncomm_spread, comm_long = excluded.comm_long,
                 comm_short = excluded.comm_short, nonrept_long = excluded.nonrept_long, nonrept_short = excluded.nonrept_short,
                 net_spec = excluded.net_spec, net_spec_share = excluded.net_spec_share, fetched_at = now()""", p)
        n += 1
    conn.commit()
    return {"report_date": d, "markets": len(markets), "tracked": len(tracked), "rows": n, "since": since.isoformat()}


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s cot %(message)s")
    with connect() as conn:
        res = run(conn)
    print(f"cot: {res}")
    return 1 if "error" in res else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
