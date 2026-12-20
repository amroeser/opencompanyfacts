"""Listing status for every company, with the evidence (basis) and the date of the check.

    .venv/bin/python -m app.listing                 # GLEIF refresh (stale > 7 days) + SEC exchange list + derive all
    .venv/bin/python -m app.listing --skip-fetch    # derive only, from data already in the database
    .venv/bin/python -m app.listing --company <slug>

Rules, first match wins ( "v4"):

| status    | rule (basis text names the evidence) |
| --------- | ------------------------------------- |
| inactive  | GLEIF Level 1 entity status INACTIVE |
| delisted  | SEC Form 25 / 25-NSE / 15-12B / 15-12G / 15-15D filed after the last periodic report (10-K/10-Q/20-F/40-F) |
| listed    | daily prices within 14 calendar days (about 10 trading days) of the latest market date in the database |
| delisted  | prices stopped more than 30 days before the latest market date |
| listed    | CIK on the SEC exchange list (company_tickers_exchange.json: NYSE, Nasdaq, Cboe, NYSE American, NYSE Arca) |
| listed    | constituent of a stock index (index_members, with its as-of date) |
| listed    | share on a German regulated market (company_listings, ESMA FIRDS; app.listed_universe) |
| delisted  | its shares left the German regulated market (company_listings, all ended) and no prices |
| listed    | equity listing found by OpenFIGI (ticker with MIC; an ESEF issuer with an equity ISIN) |
| debt_only | ESEF / regulated-market filer whose ISINs (GLEIF ISIN-LEI mapping) have no equity listing in OpenFIGI |
| unknown   | otherwise, with the reason (e.g. OpenFIGI lookup pending, UA IFRS filer without listing source) |

Sources are open: GLEIF (CC0), SEC EDGAR (public domain), OpenFIGI (public domain identifiers); prices come from
the opt-in provider and are only used as a signal (never exported).
"""
import argparse
import time
from datetime import date, timedelta

import httpx

from app.db import connect

GLEIF = "https://api.gleif.org/api/v1/lei-records"
SEC_EXCHANGE = "https://www.sec.gov/files/company_tickers_exchange.json"
EXCHANGES = {"NYSE", "Nasdaq", "CBOE", "NYSE American", "NYSE Arca"}
DEREG_FORMS = ("25", "25-NSE", "15-12B", "15-12G", "15-15D")
PERIODIC = ("10-K", "10-K/A", "10-Q", "10-Q/A", "20-F", "20-F/A", "40-F", "40-F/A")
RECENT_DAYS, STOPPED_DAYS = 14, 30


def refresh_gleif(conn, max_age_days: int = 7) -> int:
    """Entity status for every LEI company not checked within max_age_days (batches of 200, 1 s apart)."""
    leis = [r["lei"] for r in conn.execute(
        """select lei from companies where lei is not null and merged_into_id is null
             and (gleif_checked_at is null or gleif_checked_at < now() - make_interval(days => %s)) order by lei""",
        (max_age_days,)).fetchall()]
    n = 0
    with httpx.Client(timeout=60, headers={"User-Agent": "opencompanyfacts/0.1 research (listing status)"}) as client:
        for i in range(0, len(leis), 200):
            batch = leis[i:i + 200]
            for attempt in range(4):
                r = client.get(GLEIF, params={"filter[lei]": ",".join(batch), "page[size]": 200})
                if r.status_code == 200:
                    break
                time.sleep(2 ** attempt * 3)
            else:
                print(f"  GLEIF batch {i // 200} failed: HTTP {r.status_code}")
                continue
            got = {d["id"]: (d["attributes"].get("entity") or {}).get("status") for d in r.json().get("data", [])}
            with conn.cursor() as cur:
                cur.executemany("update companies set gleif_entity_status = %s, gleif_checked_at = now() where lei = %s",
                                [(got.get(lei) or "NOT_FOUND", lei) for lei in batch])
            conn.commit()
            n += len(batch)
            time.sleep(1)
    print(f"  GLEIF entity status refreshed for {n} LEIs")
    return n


def sec_exchange_ciks() -> dict[str, str]:
    from app.ingest_edgar import sec_get  # SEC fair-access client (User-Agent from .env)
    data = sec_get(SEC_EXCHANGE).json()
    rows = [dict(zip(data["fields"], r, strict=True)) for r in data["data"]]
    return {str(r["cik"]).zfill(10): r["exchange"] for r in rows if r.get("exchange") in EXCHANGES}


SQL = """
with ref as (select max(date) as d from price_bars)
select c.id::text, c.slug, c.country_code, c.lei, c.cik, c.gleif_entity_status, c.gleif_checked_at::date as gleif_date,
       pb.last_bar, pb.provider,
       sec.last_periodic, dereg.form as dereg_form, dereg.filed as dereg_filed,
       im.index_code, im.as_of as index_as_of,
       tk.value as ticker, tk.mic, dl.active as de_active, dl.isin as de_isin, dl.ended_on as de_ended, dl.seen as de_seen,
       lk.result as figi_result, lk.isins_tried, lk.looked_up_at::date as figi_date,
       (select count(*) from company_identifiers i where i.company_id = c.id and i.scheme = 'isin') as isins,
       exists (select 1 from filings f join sources s on s.id = f.source_id
               where f.company_id = c.id and s.key = 'xbrl_org_esef' and f.source_form = 'ESEF') as esef,
       exists (select 1 from filings f where f.company_id = c.id and f.source_form = 'UAIFRS') as ua_ifrs,
       exists (select 1 from sec_company_meta m where m.company_id = c.id) as sec_meta,
       (select d from ref) as ref_date
from companies c
left join lateral (select max(date) as last_bar, max(provider) as provider from price_bars p where p.company_id = c.id) pb on true
left join lateral (select max(s.filing_date) as last_periodic from sec_filing_meta s
                   where s.cik = c.cik and s.form = any(%(periodic)s)) sec on c.cik is not null
left join lateral (select s.form, s.filing_date as filed from sec_filing_meta s
                   where s.cik = c.cik and s.form = any(%(dereg)s) order by s.filing_date desc limit 1) dereg on c.cik is not null
left join lateral (select index_code, as_of from index_members m where m.company_id = c.id order by as_of desc limit 1) im on true
left join lateral (select value, mic from company_identifiers i where i.company_id = c.id and i.scheme = 'ticker' and i.mic is not null
                   order by is_primary desc limit 1) tk on true
left join identifier_lookups lk on lk.company_id = c.id
left join lateral (select bool_or(status = 'active') as active, max(isin) filter (where status = 'active') as isin,
                          max(ended_on) as ended_on, max(last_seen)::date as seen
                   from company_listings l where l.company_id = c.id having count(*) > 0) dl on true
where c.merged_into_id is null and (%(slug)s::text is null or c.slug = %(slug)s)
"""


def derive(r: dict, sec_list: dict[str, str] | None, today: date) -> tuple[str, str]:
    """Pure rule set: (status, basis) for one company row."""
    if r["gleif_entity_status"] == "INACTIVE":
        return "inactive", f"GLEIF entity status INACTIVE (checked {r['gleif_date']})"
    if r["dereg_form"] and (r["last_periodic"] is None or r["dereg_filed"] >= r["last_periodic"]):
        return "delisted", f"SEC Form {r['dereg_form']} filed {r['dereg_filed']}" + (
            f", after the last periodic report ({r['last_periodic']})" if r["last_periodic"] else "")
    ref = r["ref_date"]
    if r["last_bar"] and ref:
        if r["last_bar"] >= ref - timedelta(days=RECENT_DAYS):
            return "listed", f"daily prices: last close {r['last_bar']} ({r['provider']})"
        if r["last_bar"] < ref - timedelta(days=STOPPED_DAYS):
            return "delisted", f"daily prices stopped on {r['last_bar']} (latest market date {ref}, {r['provider']})"
    if sec_list is not None and r["cik"] and r["cik"] in sec_list:
        return "listed", f"SEC exchange list: {sec_list[r['cik']]} (company_tickers_exchange.json, {today})"
    if r["index_code"]:
        return "listed", f"constituent of {r['index_code']} (list as of {r['index_as_of']})"
    if r.get("de_active"):
        return "listed", f"share {r['de_isin']} on a German regulated market (ESMA FIRDS, {r['de_seen']})"
    if r.get("de_ended"):
        return "delisted", f"left the German regulated market by {r['de_ended']} (ESMA FIRDS)"
    if r["ticker"] and r["figi_result"] and r["figi_result"].startswith("ok"):
        return "listed", f"OpenFIGI equity listing {r['ticker']} on {r['mic']} (looked up {r['figi_date']})"
    if r["sec_meta"] and sec_list is not None:
        return "unknown", "SEC registrant no longer on the SEC exchange list and no Form 25 found (possibly OTC or pending)"
    if r["esef"]:
        if r["figi_result"] and not r["figi_result"].startswith("ok"):
            if r["isins"]:
                return "debt_only", (f"regulated-market ESEF filer; OpenFIGI found no equity listing for {r['isins_tried']} of "
                                     f"{r['isins']} ISINs (GLEIF ISIN-LEI), looked up {r['figi_date']}")
            return "unknown", "ESEF filer without ISIN in the GLEIF ISIN-LEI mapping"
        if r["isins"]:
            return "unknown", "ESEF filer: OpenFIGI equity lookup pending (python -m app.identifiers)"
        return "unknown", "ESEF filer without ISIN in the GLEIF ISIN-LEI mapping"
    if r["ua_ifrs"]:
        return "unknown", "UA IFRS filer identified by EDRPOU only: no open listing source"
    if r["ticker"]:
        return "unknown", f"ticker {r['ticker']} ({r['mic']}) without prices or exchange confirmation"
    return "unknown", "no ticker, prices, exchange list or index membership"


def run(skip_fetch: bool, slug: str | None) -> dict:
    t0 = time.time()
    with connect() as conn:
        sec_list = None
        if not skip_fetch:
            refresh_gleif(conn)
            try:
                sec_list = sec_exchange_ciks()
                print(f"  SEC exchange list: {len(sec_list)} CIKs")
            except Exception as e:  # SEC down or no User-Agent: derive without it
                print(f"  SEC exchange list unavailable ({e.__class__.__name__}); continuing without it")
        rows = conn.execute(SQL, {"periodic": list(PERIODIC), "dereg": list(DEREG_FORMS), "slug": slug}).fetchall()
        today = date.today()
        out = [(s, b, r["id"]) for r in rows for s, b in [derive(r, sec_list, today)]]
        with conn.cursor() as cur:
            cur.executemany(
                """update companies set listing_status = %s, listing_basis = %s, listing_checked_at = now()
                   where id = %s and (listing_status is distinct from %s or listing_basis is distinct from %s
                                      or listing_checked_at is null or listing_checked_at < now() - interval '1 hour')""",
                [(s, b, cid, s, b) for s, b, cid in out])
        conn.commit()
    counts: dict[str, int] = {}
    for s, _, _ in out:
        counts[s] = counts.get(s, 0) + 1
    print(f"listing status for {len(out)} companies in {time.time() - t0:.0f}s: {dict(sorted(counts.items()))}")
    return counts


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-fetch", action="store_true")
    ap.add_argument("--company")
    a = ap.parse_args()
    run(a.skip_fetch, a.company)


if __name__ == "__main__":
    main()
