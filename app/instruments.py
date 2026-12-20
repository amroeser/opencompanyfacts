"""Securities issued by a company and its subsidiaries: equity and debt reference data from ESMA FIRDS.

    .venv/bin/python -m app.instruments                  # next companies in the queue, 40-minute budget
    .venv/bin/python -m app.instruments --minutes 10 --limit 50
    .venv/bin/python -m app.instruments --company <id>   # one company now
    .venv/bin/python -m app.instruments status

What a run does per company (companies with an LEI; never looked up first, then the oldest lookup after 7 days):
  1. Issuer LEIs: the company's own LEI plus its ultimate children from GLEIF level-2 relationship data
     (accounting-consolidation parents as reported to GLEIF). Bonds of large groups are mostly issued by finance
     subsidiaries (e.g. a group's international finance B.V.); without step 1 the debt list would be nearly empty.
  2. FIRDS instrument records for those LEIs (latest records only): shares and depositary receipts (CFI ES, EP,
     EF, EC, ED, EL) and debt that has not matured or has no maturity (CFI DB bonds, DC convertibles, DW bonds with
     warrants, DT medium-term notes, DY money-market, DA/DG asset-/mortgage-backed, DN municipal). Structured
     products (DS, DE) and derivatives are left out: banks issue them by the ten thousand and they are not credit
     of the issuer in the sense of this table.
  3. FIRDS has one record per ISIN and trading venue; records are grouped per ISIN (venues kept as a list).
At most MAX_DOCS records per company (large banks list more plain bonds than that); the lookup row says so.

Sources and terms (checked 2026-11-30)
  ESMA FIRDS (registers.esma.europa.eu, Solr interface of the public register)  ESMA legal notice: reproduction
      authorised provided the source is acknowledged. robots.txt: the host answers with the register home page,
      i.e. no rules; we still go through the robots check and pause 5 s between requests.
  GLEIF API (api.gleif.org)  LEI data under CC0 1.0.
What FIRDS does not hold: prices, yields, ratings, outstanding amounts after buy-backs, call schedules, and bonds
traded only outside the EU (US-registered notes of US issuers appear only when an EU venue admits them).
"""
from __future__ import annotations

import sys
import time
import urllib.parse
from datetime import date, datetime

from psycopg.types.json import Jsonb

from app.db import connect

FIRDS = "https://registers.esma.europa.eu/solr/esma_registers_firds/select"
GLEIF_CHILDREN = "https://api.gleif.org/api/v1/lei-records/{lei}/ultimate-children?page[size]=200&page[number]={page}"
FIRDS_LIC = "ESMA FIRDS, reproduction authorised provided the source is acknowledged (Source: ESMA)"
GLEIF_LIC = "GLEIF LEI data, CC0 1.0"

EQUITY_CFI = ("ES", "EP", "EF", "EC", "ED", "EL")
DEBT_CFI = ("DB", "DC", "DW", "DT", "DY", "DA", "DG", "DN")
DEBT_TYPE = {"DB": "bond", "DC": "convertible", "DW": "bond with warrants", "DT": "medium-term note", "DY": "money market",
             "DA": "asset-backed", "DG": "mortgage-backed", "DN": "municipal"}
SENIORITY = {"SNDB": "senior", "MZZD": "mezzanine", "SBOD": "subordinated", "JUND": "junior"}
LEIS_PER_QUERY = 20
PAGE_ROWS = 500
MAX_FAILURES = 3          # consecutive failed companies (429/5xx after retries): stop the run, try again tomorrow
MAX_DOCS = 20000
MAX_CHILDREN = 2000
REFRESH_DAYS = 7
FIELDS = ("isin,lei,mic,status,gnr_full_name,gnr_short_name,gnr_cfi_code,gnr_notional_curr_code,bnd_*,"
          "mrkt_trdng_start_date,mrkt_trdng_trmination_date,publication_date,upcoming_rca")


# ---------------------------------------------------------------- pure helpers
def class_filter(today: date) -> str:
    """Shares, plus debt maturing this year or later or without maturity. The FIRDS register indexes dates as
    tokenised text ('2031-03-15T00:00:00Z' -> '2031', '03', '15t00', '00z'): date math and ranges do not work, but the
    four-digit year is a token of its own. Debt that matured earlier this year is dropped in group_docs."""
    eq = " OR ".join(f"gnr_cfi_code:{c}*" for c in EQUITY_CFI)
    debt = " OR ".join(f"gnr_cfi_code:{c}*" for c in DEBT_CFI)
    years = " OR ".join(str(y) for y in range(today.year, today.year + 60))  # century bonds (maturity > 60 years out) are not matched
    return f"({eq}) OR (({debt}) AND (bnd_maturity_date:({years}) OR (*:* -bnd_maturity_date:[* TO *])))"


def firds_url(leis: list[str], start: int, rows: int = PAGE_ROWS, today: date | None = None) -> str:
    params = [("q", "*:*"), ("fq", "lei:(" + " OR ".join(leis) + ")"), ("fq", "latest_received_flag:1"), ("fq", class_filter(today or date.today())),
              ("fl", FIELDS), ("sort", "id asc"), ("start", str(start)), ("rows", str(rows)), ("wt", "json")]
    return FIRDS + "?" + urllib.parse.urlencode(params)


def _day(v: str | None) -> date | None:
    return date.fromisoformat(v[:10]) if v else None


def _num(v) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def asset_class(cfi: str | None) -> str:
    c = (cfi or "")[:1]
    return "equity" if c == "E" else "debt" if c == "D" else "other"


def group_docs(docs: list[dict], today: date | None = None) -> list[dict]:
    """FIRDS records (one per ISIN and venue) -> one instrument per ISIN. Reference fields come from the most recently
    published record; venues are collected; the instrument is 'active' while any venue record is not terminated.
    Debt that matured before today is dropped."""
    today = today or date.today()
    by: dict[str, list[dict]] = {}
    for d in docs:
        if d.get("isin"):
            by.setdefault(d["isin"].upper(), []).append(d)
    out = []
    for isin, recs in sorted(by.items()):
        recs.sort(key=lambda d: d.get("publication_date") or "")
        r = recs[-1]
        cfi = r.get("gnr_cfi_code")
        if asset_class(cfi) == "debt" and (m := _day(r.get("bnd_maturity_date"))) and m < today:
            continue
        active = any(x.get("status") != "TERM" for x in recs)
        ends = [x.get("mrkt_trdng_trmination_date") for x in recs]
        starts = [x.get("mrkt_trdng_start_date") for x in recs if x.get("mrkt_trdng_start_date")]
        flt = {k: v for k, v in r.items() if k.startswith("bnd_flt") or k.startswith("bnd_fltg")}
        out.append(dict(
            isin=isin, lei=r.get("lei"), full_name=r.get("gnr_full_name"), short_name=r.get("gnr_short_name"), cfi=cfi,
            asset_class=asset_class(cfi), debt_type=DEBT_TYPE.get((cfi or "")[:2]) if asset_class(cfi) == "debt" else None,
            currency=r.get("bnd_nmnl_value_curr_code") or r.get("gnr_notional_curr_code"),
            maturity_date=_day(r.get("bnd_maturity_date")), fixed_rate=_num(r.get("bnd_fixed_rate")), floating=flt or None,
            seniority=SENIORITY.get(r.get("bnd_seniority") or "", r.get("bnd_seniority")),
            nominal_total=_num(r.get("bnd_nmnl_value_total")), nominal_unit=_num(r.get("bnd_nmnl_value_unit")),
            first_trade_date=_day(min(starts)) if starts else None,
            termination_date=None if active or not all(ends) else _day(max(ends)),
            venues=sorted({x["mic"] for x in recs if x.get("mic")}), status="active" if active else "terminated",
            rca=r.get("upcoming_rca"), published_at=r.get("publication_date")))
    return out


def gleif_children(payload: dict) -> list[tuple[str, str]]:
    """GLEIF lei-records page -> [(lei, legal name)]."""
    out = []
    for d in payload.get("data") or []:
        a = d.get("attributes") or {}
        lei = a.get("lei") or d.get("id")
        name = (((a.get("entity") or {}).get("legalName")) or {}).get("name")
        if lei:
            out.append((lei, name or lei))
    return out


# ---------------------------------------------------------------- fetch
def _get_json(url: str) -> dict:
    from app.regulation.fetch import get
    return get(url, headers={"Accept": "application/json, application/vnd.api+json"}).json()


def issuer_leis(lei: str) -> tuple[list[tuple[str, str]], bool]:
    """Ultimate children of an LEI from GLEIF; second value True when MAX_CHILDREN cut the list."""
    out: list[tuple[str, str]] = []
    page = 1
    while len(out) < MAX_CHILDREN:
        payload = _get_json(GLEIF_CHILDREN.format(lei=lei, page=page))
        out += gleif_children(payload)
        last = ((payload.get("meta") or {}).get("pagination") or {}).get("lastPage") or 1
        if page >= last:
            return out, False
        page += 1
    return out[:MAX_CHILDREN], True


def firds_docs(leis: list[str]) -> tuple[list[dict], bool]:
    docs: list[dict] = []
    for i in range(0, len(leis), LEIS_PER_QUERY):
        chunk = leis[i:i + LEIS_PER_QUERY]
        start = 0
        while True:
            resp = _get_json(firds_url(chunk, start))["response"]
            docs += resp.get("docs") or []
            start += PAGE_ROWS
            if len(docs) >= MAX_DOCS:
                return docs[:MAX_DOCS], True
            if start >= resp.get("numFound", 0):
                break
    return docs, False


# ---------------------------------------------------------------- store
def store(conn, cid: str, own_lei: str, children: list[tuple[str, str]], instruments: list[dict]) -> int:
    names = dict(children)
    with conn.cursor() as cur:
        cur.execute("delete from instruments where company_id = %s", (cid,))
        cur.executemany(
            """insert into instruments (isin, company_id, lei, issuer_name, issuer_relation, full_name, short_name, cfi, asset_class,
                                        debt_type, currency, maturity_date, fixed_rate, floating, seniority, nominal_total, nominal_unit,
                                        first_trade_date, termination_date, venues, status, rca, published_at)
               values (%(isin)s, %(cid)s, %(lei)s, %(issuer_name)s, %(rel)s, %(full_name)s, %(short_name)s, %(cfi)s, %(asset_class)s,
                       %(debt_type)s, %(currency)s, %(maturity_date)s, %(fixed_rate)s, %(floating)s, %(seniority)s, %(nominal_total)s,
                       %(nominal_unit)s, %(first_trade_date)s, %(termination_date)s, %(venues)s, %(status)s, %(rca)s, %(published_at)s)""",
            [{**x, "cid": cid, "rel": "self" if x["lei"] == own_lei else "subsidiary",
              "issuer_name": None if x["lei"] == own_lei else names.get(x["lei"]),
              "floating": Jsonb(x["floating"]) if x["floating"] else None} for x in instruments])
    return len(instruments)


def queue(conn, limit: int, company: str | None) -> list[dict]:
    if company:
        return conn.execute("select id::text, name, lei from companies where id::text = %s or slug = %s", (company, company)).fetchall()
    return conn.execute(
        """select c.id::text, c.name, c.lei from companies c left join instrument_lookups l on l.company_id = c.id
           where c.lei is not null and c.merged_into_id is null
             and (l.looked_at is null or l.looked_at < now() - make_interval(days => %s))
           order by l.looked_at nulls first, exists (select 1 from de_listed l where l.company_id = c.id) desc,
                    exists (select 1 from filings f where f.company_id = c.id) desc, c.name
           limit %s""", (REFRESH_DAYS, limit)).fetchall()


def lookup(conn, c: dict) -> str:
    try:
        children, cut_children = issuer_leis(c["lei"])
    except Exception as e:  # GLEIF down: the company's own LEI still works
        children, cut_children = [], False
        print(f"  gleif children failed for {c['lei']}: {e}", file=sys.stderr)
    leis = [c["lei"]] + [lei for lei, _ in children if lei != c["lei"]]
    docs, cut_docs = firds_docs(leis)
    items = group_docs(docs)
    n = store(conn, c["id"], c["lei"], children, items)
    debt = sum(1 for x in items if x["asset_class"] == "debt")
    result = f"ok {n} instruments ({debt} debt) from {len(leis)} LEIs"
    conn.execute(
        """insert into instrument_lookups (company_id, looked_at, leis, records, instruments, truncated, result)
           values (%s, now(), %s, %s, %s, %s, %s)
           on conflict (company_id) do update set looked_at = now(), leis = excluded.leis, records = excluded.records,
             instruments = excluded.instruments, truncated = excluded.truncated, result = excluded.result""",
        (c["id"], len(leis), len(docs), n, cut_docs or cut_children, result))
    conn.commit()
    return result


def status(conn) -> dict:
    return conn.execute(
        """select (select count(*) from companies where lei is not null and merged_into_id is null) as companies_with_lei,
                  (select count(*) from instrument_lookups) as looked_up,
                  (select count(*) from instrument_lookups where looked_at > now() - interval '7 days') as fresh,
                  (select count(*) from instruments) as instruments,
                  (select count(*) from instruments where asset_class = 'debt' and status = 'active') as active_debt""").fetchone()


def main(argv: list[str]) -> int:
    if argv[:1] == ["status"]:
        with connect() as conn:
            print(status(conn))
        return 0
    opt = lambda k, d: argv[argv.index(k) + 1] if k in argv else d  # noqa: E731
    minutes, limit, company = float(opt("--minutes", "40")), int(opt("--limit", "500")), opt("--company", None)
    deadline = time.time() + minutes * 60
    done = failed = streak = 0
    with connect() as conn:
        for c in queue(conn, limit, company):
            if time.time() > deadline:
                break
            try:
                print(f"{c['name']}: {lookup(conn, c)}")
                done += 1
                streak = 0
            except Exception as e:
                conn.rollback()
                failed += 1
                streak += 1
                print(f"{c['name']}: failed: {type(e).__name__}: {str(e)[:200]}", file=sys.stderr)
                if "Blocked" in type(e).__name__ or streak >= MAX_FAILURES:
                    print("stopping: robots.txt/401/403, or the register keeps refusing (429/5xx)", file=sys.stderr)
                    break  # do not hammer a host that refuses
        print(f"{datetime.now():%Y-%m-%d %H:%M} looked up {done}, failed {failed}; {status(conn)}")
    return 0 if done or not failed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
