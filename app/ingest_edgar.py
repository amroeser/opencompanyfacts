"""SEC EDGAR ingest: US companies, filings metadata, XBRL financials, 10-K text.

    .venv/bin/python -m app.ingest_edgar companies          # all exchange-listed issuers (company_tickers_exchange.json)
    .venv/bin/python -m app.ingest_edgar rank               # revenue ranking for all filers via the XBRL frames API
    .venv/bin/python -m app.ingest_edgar submissions --top 500
    .venv/bin/python -m app.ingest_edgar facts --top 500
    .venv/bin/python -m app.ingest_edgar text --enqueue 500 --limit 50
    .venv/bin/python -m app.ingest_edgar text --history 2021 --limit 2000   # earlier reports for the trend radar
    .venv/bin/python -m app.ingest_edgar all --top 500 --text-limit 50

Fair access: every request carries SEC_USER_AGENT (from the environment or .env; the command refuses to run
without it) and requests are throttled to <= 5 per second with backoff on 429/503.

Disk: the SEC bulk archives (submissions.zip ~1.5 GB, companyfacts.zip ~1.2 GB) are NOT downloaded by default,
because they do not fit on small dev disks; per-company JSON is streamed instead and never cached. Pass
--bulk on a machine with room to use the archives. Every step checks free disk
space and stops below MIN_FREE_GB.
"""
import argparse
import json
import os
import shutil
import sys
import time
import uuid
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from psycopg.types.json import Jsonb

from app import basis, sec_throttle, ttm
from app.basis import is_rounding_of
from app.db import connect
from app.financials.template import CONCEPT_TO_CORE, DERIVED
from app.financials_us.mapping import CONCEPT_INDEX, CORE_INFO, INSTANT, US_MAPPING_VERSION
from app.ingest_esef import OBJECTS, chunk, slugify, to_markdown

ROOT = Path(__file__).resolve().parent.parent
SEC_DIR = ROOT / "data" / "sec"
MIN_FREE_GB = float(os.environ.get("MIN_FREE_GB") or "8")  # v4: stop every step below 8 GB free (was 1.2)
SINCE = date(2019, 1, 1)
EASTERN = ZoneInfo("America/New_York")

FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A", "20-F", "20-F/A", "40-F", "40-F/A", "8-K", "8-K/A", "6-K", "6-K/A",
         "DEF 14A", "DEFA14A", "SC 13D", "SC 13D/A", "SC 13G", "SC 13G/A",
         "SCHEDULE 13D", "SCHEDULE 13D/A", "SCHEDULE 13G", "SCHEDULE 13G/A",  # EDGAR form names since Dec 2024
         "25", "25-NSE", "15-12B", "15-12G", "15-15D"}  # deregistration / delisting notices (app.listing)
PERIODIC = {"10-K", "10-K/A", "10-Q", "10-Q/A", "20-F", "20-F/A", "40-F", "40-F/A"}
EXCHANGE_MIC = {"NYSE": "XNYS", "Nasdaq": "XNAS", "CBOE": "BATS", "NYSE American": "XASE", "NYSE Arca": "ARCX"}
US_STATES = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY PR".split())
REVENUE_CONCEPTS = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet", "RevenuesNetOfInterestExpense"]
# Foreign private issuers that file IFRS (20-F/40-F) report ifrs-full:Revenue in their own currency. For the ranking
# only, a rough USD rate puts them in line with US filers (SAP, Novartis, Toyota ... were missing from the top N).
# The frames API has no ifrs-full taxonomy, so cmd_rank reads these per company (companyconcept).
# The rates order filers; they are never stored as values.
IFRS_REVENUE_USD_RATES = {"USD": 1.0, "EUR": 1.1, "GBP": 1.27, "CHF": 1.13, "JPY": 0.0067, "CAD": 0.73, "AUD": 0.66,
                          "DKK": 0.147, "SEK": 0.095, "NOK": 0.093, "CNY": 0.14, "HKD": 0.128, "INR": 0.012,
                          "BRL": 0.18, "KRW": 0.00073, "TWD": 0.031, "MXN": 0.055, "ZAR": 0.055, "ILS": 0.27}

COUNTRY_ALIASES = {"united kingdom": "GB", "england": "GB", "scotland": "GB", "korea, republic of": "KR", "korea (south)": "KR",
                   "taiwan, province of china": "TW", "virgin islands, british": "VG", "british virgin islands": "VG",
                   "hong kong": "HK", "russian federation": "RU", "netherlands": "NL", "cayman islands": "KY",
                   "switzerland": "CH", "germany": "DE", "france": "FR", "israel": "IL", "china": "CN", "japan": "JP"}


# ── HTTP ───────────────────────────────────────────────────────────────────────
def user_agent() -> str:
    from app.core.source_keys import get_key
    ua = get_key("SEC_USER_AGENT")  # Settings › Data sources, else env / .env
    if not ua:
        sys.exit("SEC_USER_AGENT is not set (env or .env). The SEC requires a declared contact; refusing to run.")
    return ua


_client: httpx.Client | None = None


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(headers={"User-Agent": user_agent(), "Accept-Encoding": "gzip, deflate"},
                               timeout=120, follow_redirects=True)
    return _client


def sec_get(url: str, headers: dict | None = None) -> httpx.Response:
    """Throttled GET (<= 5 req/s over all jobs, app.sec_throttle) with backoff on 429/5xx and network errors."""
    for attempt in range(6):
        if attempt:
            time.sleep(min(60, 2 ** attempt))
        sec_throttle.wait()
        try:
            r = client().get(url, headers=headers)
        except httpx.TransportError as e:
            print(f"    network error {e.__class__.__name__}, retry", flush=True)
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            print(f"    HTTP {r.status_code} for {url}, backing off", flush=True)
            continue
        return r
    raise RuntimeError(f"giving up on {url}")


def disk_ok(need_gb: float = 0.0) -> bool:
    free = shutil.disk_usage(ROOT).free / 1e9
    if free - need_gb < MIN_FREE_GB:
        print(f"!! free disk {free:.2f} GB (need {need_gb:.2f} + reserve {MIN_FREE_GB}) - stopping this step", flush=True)
        return False
    return True


# ── helpers ────────────────────────────────────────────────────────────────────
def pad(cik: int | str) -> str:
    return f"{int(cik):010d}"


def source_id(conn) -> str:
    return conn.execute("select id from sources where key = 'sec_edgar'").fetchone()["id"]


def type_ids(conn) -> dict[str, str]:
    return {r["code"]: r["id"] for r in conn.execute("select code, id from filing_types").fetchall()}


def form_type(form: str, items: str | None) -> str:
    base = form.replace("/A", "")
    if base in ("10-K", "20-F", "40-F"):
        return "AR"
    if base == "10-Q":
        return "IR"
    if base == "8-K":
        return "ER" if items and "2.02" in items else "CR"
    if base == "6-K":
        return "CR"
    if base in ("DEF 14A", "DEFA14A"):
        return "REM"
    if base.startswith(("SC 13", "SCHEDULE 13")):
        return "MAJ"
    return "CR"


def form_title(form: str, report_date: str | None, items: str | None) -> str:
    base = form.replace("/A", "")
    amend = " (amendment)" if form.endswith("/A") else ""
    if base in ("10-K", "20-F", "40-F"):
        return f"Annual report ({base}), period ended {report_date}{amend}" if report_date else f"Annual report ({base}){amend}"
    if base == "10-Q":
        return f"Quarterly report (10-Q), period ended {report_date}{amend}" if report_date else f"Quarterly report (10-Q){amend}"
    if base == "8-K":
        return f"Current report (8-K), items {items}{amend}" if items else f"Current report (8-K){amend}"
    if base == "6-K":
        return f"Report of foreign issuer (6-K){amend}"
    if base in ("DEF 14A", "DEFA14A"):
        return f"Proxy statement incl. executive compensation ({base}){amend}"
    if base.startswith(("SC 13", "SCHEDULE 13")):
        return f"Beneficial ownership report ({base}){amend}"
    return form


def acceptance_utc(s: str) -> datetime:
    # EDGAR's acceptanceDateTime is UTC, as its 'Z' says (checked against the live feed and the filing index pages on
    # 2026-12-03); reading it as US Eastern time stored every filing 4-5 hours too late (fixed by migration 0068)
    return datetime.fromisoformat(s.split(".")[0].replace("Z", "") + "+00:00").astimezone(ZoneInfo("UTC"))


# ── 1. companies ───────────────────────────────────────────────────────────────
def cmd_companies() -> int:
    data = sec_get("https://www.sec.gov/files/company_tickers_exchange.json").json()
    fields = data["fields"]
    rows = [dict(zip(fields, r, strict=True)) for r in data["data"]]
    listed = [r for r in rows if r.get("exchange") in EXCHANGE_MIC]
    print(f"tickers: {len(rows)} rows, {len(listed)} on regulated exchanges (OTC excluded)")
    by_cik: dict[int, list[dict]] = {}
    for r in listed:
        by_cik.setdefault(int(r["cik"]), []).append(r)
    n_new = 0
    with connect() as conn:
        slugs = {r["slug"]: r["cik"] for r in conn.execute("select slug, cik from companies").fetchall()}
        for cik, recs in by_cik.items():
            name = recs[0]["name"]
            p = pad(cik)
            slug = slugify(name) or f"cik-{cik}"
            if slug in slugs and slugs[slug] != p:
                slug = f"{slug}-{recs[0]['ticker'].lower()}"[:80]
            if slug in slugs and slugs[slug] != p:
                slug = f"{slugify(name)}-cik{cik}"[:80]
            row = conn.execute(
                """insert into companies (slug, name, legal_name, cik, listing_status)
                   values (%s,%s,%s,%s,'listed')
                   on conflict (cik) do update set name = excluded.name, listing_status = 'listed'
                   returning id, (xmax = 0) as inserted""",
                (slug, name, name, p),
            ).fetchone()
            slugs[slug] = p
            n_new += int(row["inserted"])
            for r in recs:
                # the first SEC ticker is primary only for a company without one: a foreign issuer's US listing
                # (SAP on XNYS) must not become a second primary next to its home listing (XETR, app.identifiers)
                conn.execute(
                    """insert into company_identifiers (company_id, scheme, value, mic, is_primary)
                       values (%s,'ticker',%s,%s, %s and not exists (select 1 from company_identifiers p where p.company_id = %s
                               and p.scheme = 'ticker' and p.is_primary)) on conflict do nothing""",  # keep an existing primary (e.g. the home listing)
                    (row["id"], r["ticker"], EXCHANGE_MIC[r["exchange"]], r is recs[0], row["id"]),
                )
            conn.execute(
                "insert into sec_company_meta (company_id, cik) values (%s,%s) on conflict (company_id) do nothing",
                (row["id"], p),
            )
        conn.commit()
        from app.identifiers import repair_primaries
        print(f"primary identifiers repaired: {repair_primaries(conn)}")
    print(f"companies: {len(by_cik)} listed CIKs, {n_new} new")
    return len(by_cik)


# ── 2. ranking by revenue (frames API: one request per concept and year covers every filer) ──────────
def cmd_rank() -> None:
    best: dict[str, float] = {}
    for year in (2024, 2025):
        for concept in REVENUE_CONCEPTS:
            r = sec_get(f"https://data.sec.gov/api/xbrl/frames/us-gaap/{concept}/USD/CY{year}.json")
            if r.status_code != 200:
                continue
            for d in r.json().get("data", []):
                p = pad(d["cik"])
                best[p] = max(best.get(p, 0.0), float(d["val"]))
    # the frames API serves us-gaap only (ifrs-full answers 404): ask listed filers without a US-GAAP revenue
    # one by one (one request each, throttled like every SEC request)
    with connect() as conn:
        listed = [r["cik"] for r in conn.execute("select cik from sec_company_meta where cik is not null").fetchall()]
    n_ifrs = 0
    for p in listed:
        if p in best:
            continue
        r = sec_get(f"https://data.sec.gov/api/xbrl/companyconcept/CIK{p}/ifrs-full/Revenue.json")
        if r.status_code != 200:
            continue
        for unit, vals in (r.json().get("units") or {}).items():
            rate = IFRS_REVENUE_USD_RATES.get(unit)
            if rate is None:
                continue
            for v in vals:
                if v.get("form", "").replace("/A", "") in ("20-F", "40-F") and v.get("frame") in ("CY2024", "CY2025"):
                    best[p] = max(best.get(p, 0.0), float(v["val"]) * rate)
                    n_ifrs += 1
    print(f"rank: {n_ifrs} IFRS revenue values from filers without US-GAAP revenue")
    ranked = sorted(best.items(), key=lambda kv: kv[1], reverse=True)
    with connect() as conn:
        conn.execute("update sec_company_meta set revenue_rank = null, revenue_usd = null")
        for i, (p, v) in enumerate(ranked, start=1):
            conn.execute("update sec_company_meta set revenue_rank = %s, revenue_usd = %s where cik = %s", (i, v, p))
        conn.commit()
        n = conn.execute("select count(*) as n from sec_company_meta where revenue_rank is not null").fetchone()["n"]
    print(f"rank: {len(ranked)} filers with revenue; {n} of them are listed companies in the DB")


def top_companies(conn, top: int, skip_done: str | None = None) -> list[dict]:
    """Companies by revenue rank; top <= 0 means every listed SEC company (unranked ones last, by name).
    skip_done='submissions'|'facts' skips companies fetched within the last 7 days (resumable full runs)."""
    done = {"submissions": "m.submissions_fetched_at", "facts": "m.facts_fetched_at"}.get(skip_done or "")
    return conn.execute(
        f"""select m.company_id::text, m.cik, c.name from sec_company_meta m join companies c on c.id = m.company_id
           where c.merged_into_id is null and (%(all)s or m.revenue_rank is not null)
             {f"and ({done} is null or {done} < now() - interval '7 days')" if done else ""}
           order by m.revenue_rank nulls last, c.name limit %(top)s""",
        {"all": top <= 0, "top": top if top > 0 else 1_000_000}).fetchall()


# ── 3. submissions → filings ───────────────────────────────────────────────────
def iter_filings(sub: dict, recent_only: bool = False):
    """Yields filing dicts from the 'recent' block and any older files (fetched only if still >= SINCE)."""
    def rows(block):
        keys = list(block.keys())
        for i in range(len(block["accessionNumber"])):
            yield {k: block[k][i] for k in keys}
    yield from rows(sub["filings"]["recent"])
    if recent_only:  # live rounds: the older files are known already
        return
    for f in sub["filings"].get("files", []):
        if f.get("filingTo") and f["filingTo"] < SINCE.isoformat():
            continue
        r = sec_get(f"https://data.sec.gov/submissions/{f['name']}")
        if r.status_code == 200:
            yield from rows(r.json())


_COUNTRY_NAMES: dict[str, str] | None = None


def sec_country(sub: dict) -> str | None:
    """ISO country from an EDGAR submissions record: business address, then mailing address, then state of
    incorporation. Codes: US states -> US, the verified European codes in app.dedupe.EDGAR_COUNTRY; otherwise
    EDGAR's own description is matched against the countries table ("ONTARIO, CANADA" -> CA)."""
    global _COUNTRY_NAMES
    from app.dedupe import EDGAR_COUNTRY
    if _COUNTRY_NAMES is None:
        with connect() as c:
            _COUNTRY_NAMES = {r["name"].lower(): r["alpha_2"] for r in c.execute("select alpha_2, name from countries").fetchall()}
        _COUNTRY_NAMES.update(COUNTRY_ALIASES)
    addrs = sub.get("addresses") or {}
    places = [((addrs.get(k) or {}).get("stateOrCountry"), (addrs.get(k) or {}).get("stateOrCountryDescription"))
              for k in ("business", "mailing")]
    places.append((sub.get("stateOfIncorporation"), sub.get("stateOfIncorporationDescription")))
    for code, desc in places:
        if code in US_STATES:
            return "US"
        if code in EDGAR_COUNTRY:
            return EDGAR_COUNTRY[code]
        d = (desc or "").strip().lower()
        if d.endswith(", canada") or d == "canada (federal level)":
            return "CA"
        if d in _COUNTRY_NAMES:
            return _COUNTRY_NAMES[d]
    return None


def ingest_submissions(conn, comp: dict, src: str, types: dict[str, str], sub: dict | None = None,
                       recent_only: bool = False) -> tuple[int, int]:
    """`sub`: a submissions answer already at hand (no request). `recent_only`: without the older files."""
    if sub is None:
        r = sec_get(f"https://data.sec.gov/submissions/CIK{comp['cik']}.json")
        if r.status_code != 200:
            print(f"  {comp['name']}: submissions HTTP {r.status_code}")
            return 0, 0
        sub = r.json()
    biz = (sub.get("addresses") or {}).get("business") or {}
    country = sec_country(sub)
    conn.execute(
        """update companies set name = %s, legal_name = %s, country_code = coalesce(country_code, %s),
                  fiscal_year_end_mmdd = %s, description = coalesce(description, %s),
                  industry_code = %s, industry_scheme = case when %s::text is not null then 'sic' else industry_scheme end
           where id = %s""",
        (sub.get("name") or comp["name"], sub.get("name") or comp["name"], country, sub.get("fiscalYearEnd"),
         f"Headquarters: {biz.get('city')}, {biz.get('stateOrCountry')}" if biz.get("city") else None,
         sub.get("sic") or None, sub.get("sic") or None, comp["company_id"]),
    )
    conn.execute(
        """update sec_company_meta set sic = %s, sic_description = %s, state_of_incorporation = %s,
                  fiscal_year_end = %s, submissions_fetched_at = now() where company_id = %s""",
        (sub.get("sic"), sub.get("sicDescription"), sub.get("stateOfIncorporation"), sub.get("fiscalYearEnd"), comp["company_id"]),
    )
    cik_int = int(comp["cik"])
    batch, form4 = [], 0
    for f in iter_filings(sub, recent_only):
        form = f.get("form", "")
        if f.get("filingDate", "") < SINCE.isoformat():
            continue
        if form in ("4", "4/A"):
            form4 += 1
            continue
        if form not in FORMS:
            continue
        acc = f["accessionNumber"]
        nodash = acc.replace("-", "")
        items = f.get("items") or None
        code = form_type(form, items)
        rep = f.get("reportDate") or None
        try:
            released = acceptance_utc(f["acceptanceDateTime"]) if f.get("acceptanceDateTime") else None
        except ValueError:
            released = None
        precision = "minute" if released else "day"
        released = released or datetime.fromisoformat(f["filingDate"]).replace(tzinfo=EASTERN)
        prim = f.get("primaryDocument") or None
        batch.append({
            "id": str(uuid.uuid4()), "acc": acc, "form": form, "code": code, "rep": rep, "items": items,
            "title": form_title(form, rep, items), "released": released, "precision": precision,
            "fy": int(rep[:4]) if rep and code in ("AR", "IR") else None,
            "fp": "FY" if code == "AR" else None,
            "index": f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{nodash}/{acc}-index.htm",
            "prim": prim, "prim_url": f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{nodash}/{prim}" if prim else None,
            "filed": f.get("filingDate"),
        })
    if not batch:
        return 0, form4
    with conn.cursor() as cur:
        cur.executemany(
            """insert into filings (id, company_id, source_id, source_filing_id, source_form, source_url, filing_type_id,
                                    type_confidence, type_method, title, language_code, released_at, released_at_precision,
                                    fiscal_year, fiscal_period, period_end, status, ingest_mode)
               values (%(id)s, %(cid)s, %(src)s, %(acc)s, %(form)s, %(index)s, %(tid)s, 1.0, 'crosswalk', %(title)s, 'en',
                       %(released)s, %(precision)s, %(fy)s, %(fp)s, %(rep)s, 'skipped', 'backfill')
               on conflict (source_id, source_filing_id) do nothing""",
            [{**b, "cid": comp["company_id"], "src": src, "tid": types.get(b["code"])} for b in batch],
        )
    accs = [b["acc"] for b in batch]
    ids = {r["source_filing_id"]: r["id"] for r in conn.execute(
        "select source_filing_id, id::text from filings where source_id = %s and source_filing_id = any(%s)", (src, accs)).fetchall()}
    with conn.cursor() as cur:
        cur.executemany(
            """insert into sec_filing_meta (filing_id, cik, accession, form, primary_document, primary_doc_url, items, report_date, filing_date)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict (accession) do nothing""",
            [(ids[b["acc"]], comp["cik"], b["acc"], b["form"], b["prim"], b["prim_url"], b["items"], b["rep"], b["filed"])
             for b in batch if b["acc"] in ids],
        )
    return len(batch), form4


def cmd_submissions(top: int, resume: bool = False) -> dict:
    t0, n_f, n_4 = time.time(), 0, 0
    with connect() as conn:
        src, types = source_id(conn), type_ids(conn)
        comps = top_companies(conn, top, "submissions" if resume else None)
        for i, comp in enumerate(comps, 1):
            if i % 25 == 0 and not disk_ok():
                break
            nf, n4 = ingest_submissions(conn, comp, src, types)
            conn.commit()
            n_f += nf
            n_4 += n4
            if i % 50 == 0:
                print(f"  submissions {i}/{len(comps)}: {n_f} filings so far ({time.time() - t0:.0f}s)", flush=True)
    print(f"submissions: {len(comps)} companies, {n_f} filings, {n_4} Form 4 skipped, {time.time() - t0:.0f}s")
    return {"companies": len(comps), "filings": n_f, "form4_skipped": n_4}


# ── 4. companyfacts → xbrl_facts + financial_values ────────────────────────────
def _dur(s: str | None, e: str) -> int | None:
    return (date.fromisoformat(e) - date.fromisoformat(s)).days if s else None


def select_values(cf: dict) -> tuple[dict, list[dict]]:
    """First-reported value per (code, fiscal_year, fiscal_period) from 10-K/10-Q/20-F/40-F facts.

    Returns ({(code, fy, fp): row}, facts_used). A row: value, unit, concept, taxonomy, accn, start, end, filed.
    """
    chosen: dict[tuple, dict] = {}
    facts = cf.get("facts", {})
    for taxonomy in ("us-gaap", "ifrs-full"):
        for concept, body in facts.get(taxonomy, {}).items():
            if taxonomy == "us-gaap":
                targets = CONCEPT_INDEX.get(concept, [])
            else:
                hit = CONCEPT_TO_CORE.get(concept)
                targets = [hit] if hit else []
            if not targets:
                continue
            for unit, recs in body.get("units", {}).items():
                for code, prio in targets:
                    kind = CORE_INFO.get(code, {}).get("unit_kind", "monetary")
                    if kind == "shares" and unit != "shares":
                        continue
                    if kind == "per_share" and "/shares" not in unit:
                        continue
                    if kind == "monetary" and (len(unit) != 3 or not unit.isalpha()):
                        continue
                    instant = code in INSTANT
                    # primary period of each filing = latest end date among that concept's facts in the filing
                    by_accn: dict[str, list[dict]] = {}
                    for rec in recs:
                        if rec.get("form", "").replace("/A", "") not in ("10-K", "10-Q", "20-F", "40-F"):
                            continue
                        if rec.get("fp") not in ("FY", "Q1", "Q2", "Q3") or not rec.get("fy"):
                            continue
                        by_accn.setdefault(rec["accn"], []).append(rec)
                    for accn, rs in by_accn.items():
                        end = max(r["end"] for r in rs)
                        for rec in rs:
                            if rec["end"] != end:
                                continue
                            # the primary period must belong to the filing's fiscal year (end year = fy, or fy + 1 for
                            # fiscal years ending early in the calendar year); comparatives-only filings are skipped
                            if int(rec["end"][:4]) not in (int(rec["fy"]), int(rec["fy"]) + 1):
                                continue
                            d = _dur(rec.get("start"), rec["end"])
                            fp = rec["fp"]
                            if instant:
                                if d is not None:
                                    continue
                            else:
                                if d is None:
                                    continue
                                if fp == "FY" and not 330 <= d <= 380:
                                    continue
                                if fp != "FY" and not 80 <= d <= 100:  # quarter, not year-to-date
                                    continue
                            key = (code, int(rec["fy"]), fp)
                            cand = {"value": float(rec["val"]), "unit": unit, "concept": concept, "taxonomy": taxonomy,
                                    "prio": prio + (0 if taxonomy == "us-gaap" else 50), "accn": accn,
                                    "start": rec.get("start"), "end": rec["end"], "filed": rec.get("filed", "")}
                            old = chosen.get(key)
                            # first reported wins; among the same filing, the higher-priority concept wins; the same
                            # concept tagged twice (statement and a sentence with a rounded figure): the exact one wins
                            if old is None or (cand["filed"], cand["prio"]) < (old["filed"], old["prio"]) or (
                                    cand["accn"] == old["accn"] and cand["concept"] == old["concept"]
                                    and cand["unit"] == old["unit"] and is_rounding_of(old["value"], cand["value"])):
                                chosen[key] = cand
    return chosen, list(chosen.values())


def published(released_at: datetime | None, filed: str | None) -> datetime:
    """When a value from an SEC filing became public: the filing's acceptance time (filings.released_at); without it the
    filing date of the fact (end of that day UTC, so never earlier than the real publication); without both, now.
    Point in time (known_from) is the publication, not the moment this instance read the value."""
    if released_at:
        return released_at
    if filed:
        return datetime.combine(date.fromisoformat(filed[:10]), datetime.max.time().replace(microsecond=0), tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


def latest(times) -> datetime:
    return max(times)


def currency_of(code: str, unit: str) -> str:
    kind = CORE_INFO.get(code, {}).get("unit_kind", "monetary")
    if kind == "shares":
        return "N/A"
    if kind == "per_share":
        return unit.split("/")[0][:3].upper()
    return unit[:3].upper()


def ingest_facts(conn, comp: dict) -> tuple[int, int]:
    r = sec_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{comp['cik']}.json")
    if r.status_code != 200:
        return 0, 0
    cf = r.json()
    ttm.store(conn, comp["company_id"], cf)
    chosen, _ = select_values(cf)
    if not chosen:
        return 0, 0
    meta = conn.execute("""select m.accession, m.filing_id::text, f.released_at from sec_filing_meta m
                           join filings f on f.id = m.filing_id where m.cik = %s""", (comp["cik"],)).fetchall()
    acc_map = {row["accession"]: row["filing_id"] for row in meta}
    released = {row["filing_id"]: row["released_at"] for row in meta}
    cid = comp["company_id"]
    conn.execute("delete from financial_values where company_id = %s and mapping_version = %s", (cid, US_MAPPING_VERSION))
    conn.execute("delete from xbrl_facts where company_id = %s and filing_id in (select filing_id from sec_filing_meta where cik = %s)",
                 (cid, comp["cik"]))
    facts_rows, values = [], []
    fp_updates: dict[str, tuple[int, str]] = {}
    for (code, fy, fp), c in chosen.items():
        fid = acc_map.get(c["accn"])
        if not fid:
            continue  # filing older than SINCE or not a stored form
        fact_id = str(uuid.uuid4())
        facts_rows.append((fact_id, fid, cid, c["taxonomy"], c["concept"], c["start"], c["end"], c["start"] is None,
                           Jsonb({}), c["unit"], c["value"]))
        values.append((cid, code, fy, fp, c["end"], c["start"], c["value"], currency_of(code, c["unit"]),
                       "ifrs" if c["taxonomy"] == "ifrs-full" else "us_gaap", fid, fact_id, "xbrl",
                       published(released.get(fid), c["filed"])))
        fp_updates[fid] = (fy, fp)
    # Q4 = FY - (Q1 + Q2 + Q3) for flow items, when all three quarters and the FY value exist (same unit)
    by = {(k[0], k[1], k[2]): v for k, v in chosen.items()}
    for (code, fy, fp), c in list(by.items()):
        if fp != "FY" or code in INSTANT or CORE_INFO[code]["unit_kind"] in ("per_share", "shares"):
            continue
        qs = [by.get((code, fy, q)) for q in ("Q1", "Q2", "Q3")]
        fid = acc_map.get(c["accn"])
        if fid and all(q and q["unit"] == c["unit"] for q in qs):
            v = c["value"] - sum(q["value"] for q in qs)
            known = latest(published(released.get(acc_map.get(x["accn"])), x["filed"]) for x in (c, *qs))
            values.append((cid, code, fy, "Q4", c["end"], None, v, currency_of(code, c["unit"]),
                           "ifrs" if c["taxonomy"] == "ifrs-full" else "us_gaap", fid, None, "derived", known))
    # derived template items (EBITDA, FCF, net debt, ...) per period
    per: dict[tuple[int, str], dict] = {}
    src_of: dict[tuple[int, str], tuple[str, str, str]] = {}
    known_of: dict[tuple[int, str], list] = {}
    for v in values:
        per.setdefault((v[2], v[3]), {})[v[1]] = v[6]
        known_of.setdefault((v[2], v[3]), []).append(v[12])
        # filing, period end, currency and standard of the monetary inputs (a share count has no currency)
        if v[7] != "N/A" and CORE_INFO.get(v[1], {}).get("unit_kind", "monetary") == "monetary":
            src_of.setdefault((v[2], v[3]), (v[9], v[4], v[7], v[8]))
    from app.financials.extract import safe_eval
    for (fy, fp), vals in per.items():
        if (fy, fp) not in src_of:
            continue  # no monetary value: nothing to derive
        for code, _label, _st, expr in DERIVED:
            if code in vals:
                continue
            val = safe_eval(expr, vals)
            if val is not None:
                fid, end, cur, std = src_of[(fy, fp)]
                # known once every input of the period was published (a derived figure is never older than its inputs)
                values.append((cid, code, fy, fp, end, None, val, cur, std, fid, None, "derived", latest(known_of[(fy, fp)])))
    with conn.cursor() as cur:
        cur.executemany(
            """insert into xbrl_facts (id, filing_id, company_id, taxonomy, concept, period_start, period_end, instant,
                                       dimensions, unit, value) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", facts_rows)
        cur.executemany(
            """insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_end, period_start,
                                             value, currency, accounting_standard, source_filing_id, source_fact_id, method,
                                             known_from, mapping_version, confidence)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,1.0)
               on conflict do nothing""",
            [(*v, US_MAPPING_VERSION) for v in values])
        cur.executemany(
            "update filings set fiscal_year = %s, fiscal_period = %s where id = %s",
            [(fy, fp, fid) for fid, (fy, fp) in fp_updates.items()])
    basis.apply(conn, cid)  # an issuer with a home annual report: no second accounting basis in the same year
    conn.execute("update sec_company_meta set facts_fetched_at = now() where company_id = %s", (cid,))
    return len(facts_rows), len(values)


def repair_derived_currency(conn) -> int:
    """Derived values written before 2026-12 carry USD when the period's first value was a share count. They take the
    currency of the period's own monetary SEC values (only where that is a single one). Idempotent."""
    return conn.execute(
        """with m as (
             select v.company_id, v.fiscal_year, v.fiscal_period, min(v.currency) as currency
             from financial_values v join line_item_definitions d on d.code = v.line_item_code
             where v.mapping_version = %(mv)s and v.method like 'xbrl%%' and v.currency <> 'N/A' and d.unit_kind = 'monetary'
             group by 1, 2, 3 having min(v.currency) = max(v.currency)),
           w as (
             select d.id, m.currency from financial_values d join m using (company_id, fiscal_year, fiscal_period)
             where d.mapping_version = %(mv)s and d.method = 'derived' and d.currency <> m.currency)
           update financial_values f set currency = w.currency from w where f.id = w.id""", {"mv": US_MAPPING_VERSION}).rowcount


def run_qc(conn, company_ids: list[str]) -> int:
    """Same checks as the IFRS pipeline (app.qc), limited to the given companies and the US mapping version; owns
    yoy_jump and bs_not_balanced there, other flags stay."""
    from app import qc

    return qc.run(conn, "f.mapping_version = %(mv)s and f.company_id = any(%(ids)s::uuid[])",
                  {"mv": US_MAPPING_VERSION, "ids": list(company_ids)}, flags=("yoy_jump", "bs_not_balanced"))["flagged"]


def cmd_facts(top: int, resume: bool = False) -> dict:
    t0, nf, nv, done = time.time(), 0, 0, []
    with connect() as conn:
        comps = top_companies(conn, top, "facts" if resume else None)
        # issuers whose SEC and home report differ (app.basis) are read in every run, whatever their rank: a year the home
        # report does not cover gets its SEC values back here
        have = {c["company_id"] for c in comps}
        comps += [r for r in conn.execute(
            """select m.company_id::text, m.cik, c.name from sec_company_meta m join companies c on c.id = m.company_id
               where c.merged_into_id is null and m.cik is not null and exists (
                 select 1 from financial_values v where v.company_id = c.id and v.known_to is not null
                   and 'other_basis' = any(v.qc_flags))""").fetchall() if r["company_id"] not in have]
        if (n := repair_derived_currency(conn)):
            print(f"  currency of {n} derived values corrected", flush=True)
        conn.commit()
        flags = 0
        for i, comp in enumerate(comps, 1):
            if i % 25 == 0 and not disk_ok():
                break
            if i % 100 == 0:  # QC in slices, so an interrupted full run still leaves checked values
                flags += run_qc(conn, done[-100:])
                conn.commit()
            try:
                a, b = ingest_facts(conn, comp)
                conn.commit()
            except Exception as e:  # one bad company must not stop the run
                conn.rollback()
                print(f"  {comp['name']}: facts failed ({e.__class__.__name__}: {e})", flush=True)
                continue
            nf += a
            nv += b
            done.append(comp["company_id"])
            if i % 50 == 0:
                print(f"  facts {i}/{len(comps)}: {nv} values ({time.time() - t0:.0f}s)", flush=True)
        flags += run_qc(conn, done[-100:])  # everything since the last slice (QC is idempotent)
        conn.commit()
    print(f"facts: {len(done)} companies, {nf} facts, {nv} values, {flags} QC flags, {time.time() - t0:.0f}s")
    return {"companies": len(done), "facts": nf, "values": nv, "qc_flags": flags}


# ── 5. text for 10-K primary documents ─────────────────────────────────────────
def enqueue_text(conn, top: int) -> int:
    res = conn.execute(
        """insert into sec_text_queue (filing_id, priority)
           select distinct on (f.company_id) f.id, 1000 - m.revenue_rank
           from filings f join sec_company_meta m on m.company_id = f.company_id
           join filing_types t on t.id = f.filing_type_id join sec_filing_meta s on s.filing_id = f.id
           where t.code = 'AR' and s.form in ('10-K', '20-F', '40-F') and m.revenue_rank <= %s and s.primary_doc_url is not null
           order by f.company_id, f.released_at desc
           on conflict (filing_id) do nothing returning filing_id""", (top,)).fetchall()
    return len(res)


def enqueue_history(conn, since: int) -> int:
    """Earlier annual reports of the companies whose latest one has text, from fiscal year `since` on: the trend radar
    compares each company with its own report of the year before (app.trends), so one year alone counts nothing. The
    newest years first (they complete the pairs of the latest year), then by revenue rank."""
    res = conn.execute(
        """insert into sec_text_queue (filing_id, priority)
           select f.id, 500 + 10 * (f.fiscal_year - %s) + (100 - least(coalesce(m.revenue_rank, 1000), 1000) / 10)
           from filings f join filing_types t on t.id = f.filing_type_id join sec_filing_meta s on s.filing_id = f.id
           left join sec_company_meta m on m.company_id = f.company_id
           where t.code = 'AR' and s.form in ('10-K', '20-F', '40-F') and s.primary_doc_url is not null
             and f.fiscal_year >= %s and f.withdrawn_at is null
             and not exists (select 1 from filing_texts x where x.filing_id = f.id)
             and exists (select 1 from filings g join filing_types gt on gt.id = g.filing_type_id join filing_texts gx on gx.filing_id = g.id
                         where g.company_id = f.company_id and gt.code = 'AR')
           on conflict (filing_id) do nothing returning filing_id""", (since, since)).fetchall()
    return len(res)


def enqueue_window(conn) -> int:
    """Every SEC annual report of the trend window (app.trends.window): the latest fiscal year most companies have
    reported, and the WINDOW years before it, for every company, not only those with text already. The radar compares
    each company with its own report WINDOW years earlier, so those two years come first, then the years between
    (the series), each by revenue rank."""
    from app.trends.window import WINDOW
    years = conn.execute(
        """select f.fiscal_year as y, count(*) as n from filings f join filing_types t on t.id = f.filing_type_id
           join sec_filing_meta s on s.filing_id = f.id
           where t.code = 'AR' and s.form in ('10-K', '20-F', '40-F') and f.fiscal_year is not null group by 1""").fetchall()
    if not years:
        return 0
    most = max(r["n"] for r in years)
    latest = max(r["y"] for r in years if r["n"] >= most / 2)  # a year still being filed has far fewer reports
    res = conn.execute(
        """insert into sec_text_queue (filing_id, priority)
           select f.id, case when f.fiscal_year in (%(latest)s, %(base)s) then 800 else 600 end
                        + (100 - least(coalesce(m.revenue_rank, 1000), 1000) / 10)
           from filings f join filing_types t on t.id = f.filing_type_id join sec_filing_meta s on s.filing_id = f.id
           left join sec_company_meta m on m.company_id = f.company_id
           where t.code = 'AR' and s.form in ('10-K', '20-F', '40-F') and s.primary_doc_url is not null
             and f.fiscal_year between %(base)s and %(latest)s and f.withdrawn_at is null
             and not exists (select 1 from filing_texts x where x.filing_id = f.id)
           on conflict (filing_id) do nothing returning filing_id""", {"latest": latest, "base": latest - WINDOW}).fetchall()
    return len(res)


def fetch_text(conn, filing_id: str) -> int:
    meta = conn.execute(
        """select s.primary_doc_url, s.accession, f.company_id::text from sec_filing_meta s join filings f on f.id = s.filing_id
           where s.filing_id = %s""", (filing_id,)).fetchone()
    r = sec_get(meta["primary_doc_url"])
    r.raise_for_status()
    md = to_markdown(r.content)
    if len(md) < 2000:
        raise ValueError("document too short after conversion")
    key = f"markdown/sec/{meta['accession']}.md"  # originals stay at the SEC (A: no raw copy on small disks)
    (OBJECTS / key).parent.mkdir(parents=True, exist_ok=True)
    (OBJECTS / key).write_text(md, encoding="utf-8")
    conn.execute("update filing_texts set is_current = false where filing_id = %s", (filing_id,))
    text_id = conn.execute(
        """insert into filing_texts (filing_id, converter, converter_version, storage_key, char_count, page_markers)
           values (%s,'edgar-html-markdownify','0.1',%s,%s,false) returning id""", (filing_id, key, len(md))).fetchone()["id"]
    rows = chunk(md)
    with conn.cursor() as cur:
        cur.executemany(
            """insert into filing_chunks (filing_text_id, filing_id, company_id, ordinal, char_start, char_end, section_path,
                                          kind, content, tsv) values (%s,%s,%s,%s,%s,%s,%s,'text',%s, to_tsvector('english', %s))""",
            [(text_id, filing_id, meta["company_id"], i, s, e, path, t, t) for i, (s, e, t, path) in enumerate(rows)])
    conn.execute("update filings set status = 'completed' where id = %s", (filing_id,))
    return len(rows)


def cmd_text(enqueue: int, limit: int, history: int | None = None, shard: tuple[int, int] = (0, 1), window: bool = False) -> dict:
    t0, ok, failed = time.time(), 0, 0
    with connect() as conn:
        queued = enqueue_text(conn, enqueue) + (enqueue_history(conn, history) if history else 0) + (enqueue_window(conn) if window else 0)
        conn.commit()
        todo = conn.execute(
            """select filing_id::text from sec_text_queue where status = 'queued' and abs(hashtext(filing_id::text)) %% %s = %s
               order by priority desc limit %s""", (shard[1], shard[0], limit)).fetchall()
        for row in todo:
            if not disk_ok(0.05):
                break
            try:
                n = fetch_text(conn, row["filing_id"])
                conn.execute("update sec_text_queue set status = 'done', attempts = attempts + 1, updated_at = now() where filing_id = %s",
                             (row["filing_id"],))
                conn.commit()
                ok += 1
                print(f"  text {ok}: {n} chunks", flush=True)
            except Exception as e:
                conn.rollback()
                conn.execute("""update sec_text_queue set status = 'failed', attempts = attempts + 1, last_error = %s, updated_at = now()
                                where filing_id = %s""", (f"{e.__class__.__name__}: {e}"[:500], row["filing_id"]))
                conn.commit()
                failed += 1
        left = conn.execute("select count(*) as n from sec_text_queue where status = 'queued'").fetchone()["n"]
    print(f"text: {queued} enqueued, {ok} converted, {failed} failed, {left} still queued, {time.time() - t0:.0f}s")
    return {"enqueued": queued, "converted": ok, "failed": failed, "queued_left": left}


# ── bulk (optional, only with enough disk) ─────────────────────────────────────
def cmd_bulk() -> None:
    SEC_DIR.mkdir(parents=True, exist_ok=True)
    for name, url, size_gb in (("submissions.zip", "https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip", 1.6),
                               ("companyfacts.zip", "https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip", 1.3)):
        if not disk_ok(size_gb):
            print(f"skip {name}: not enough disk")
            continue
        dest = SEC_DIR / name
        with client().stream("GET", url) as r:
            r.raise_for_status()
            with open(dest, "wb") as fh:
                for part in r.iter_bytes(1 << 20):
                    fh.write(part)
        zipfile.ZipFile(dest).testzip()
        print(f"downloaded {name}: {dest.stat().st_size / 1e9:.2f} GB")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["companies", "rank", "submissions", "facts", "text", "all", "bulk"])
    ap.add_argument("--top", type=int, default=500)
    ap.add_argument("--enqueue", type=int, default=500)
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--text-limit", type=int, default=50)
    ap.add_argument("--resume", action="store_true", help="skip companies fetched within 7 days (use with --top 0 = all)")
    ap.add_argument("--shard", default="0/1", help="text: this worker's share of the queue, i/n (parallel workers)")
    ap.add_argument("--window", action="store_true", help="text: queue every annual report of the trend window, all companies")
    ap.add_argument("--history", type=int, help="text: also queue earlier annual reports from this fiscal year on (trend radar)")
    a = ap.parse_args()
    user_agent()  # fail fast without a declared contact
    report: dict = {}
    if a.cmd in ("companies", "all"):
        report["companies"] = cmd_companies()
    if a.cmd in ("rank", "all"):
        cmd_rank()
    if a.cmd in ("submissions", "all"):
        report["submissions"] = cmd_submissions(a.top, a.resume)
    if a.cmd in ("facts", "all"):
        report["facts"] = cmd_facts(a.top, a.resume)
    if a.cmd in ("text", "all"):
        i, n = (int(x) for x in a.shard.split("/"))
        report["text"] = cmd_text(a.enqueue, a.text_limit if a.cmd == "all" else a.limit, a.history, (i, n), a.window)
    if a.cmd == "bulk":
        cmd_bulk()
    if report:
        print(json.dumps(report, default=str))


if __name__ == "__main__":
    main()
