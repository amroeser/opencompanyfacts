"""Security identifiers per company: ISIN (GLEIF ISIN-to-LEI files), ticker + MIC and FIGI (OpenFIGI).

    .venv/bin/python -m app.identifiers                    # ISINs from GLEIF, then OpenFIGI for up to 40 min
    .venv/bin/python -m app.identifiers --limit 200        # at most 200 companies in the OpenFIGI step
    .venv/bin/python -m app.identifiers --minutes 10       # time budget for the OpenFIGI step
    .venv/bin/python -m app.identifiers --skip-gleif       # only the OpenFIGI step
    .venv/bin/python -m app.identifiers status             # counts + remaining queue
    .venv/bin/python -m app.identifiers --isin-minutes 5   # budget for step 3 (primary share ISIN), default 10
    .venv/bin/python -m app.identifiers --skip-wikidata    # no Wikidata step (ISINs + home tickers by Wikidata item)

Sources and terms (checked 2026-11-07):
  - GLEIF ISIN-to-LEI relationship files (daily full file, provided free of charge by GLEIF and ANNA):
    https://mapping.gleif.org/api/v2/isin-lei  (we keep only rows for our LEIs; the raw zip is deleted)
  - Wikidata (CC0): ISIN (P946) and ticker on a stock exchange (P414 + qualifier P249) of the company's item
    (companies.wikidata_id, set by app.indices / app.wikidata_enrich), for companies without any ISIN: index
    constituents read from Wikipedia tables without an ISIN column (MDAX, SDAX) get one before the OpenFIGI step.
  - OpenFIGI mapping API v3 (FIGI identifiers dedicated to the public domain by Bloomberg).
    Without an API key: 25 requests per 60 s window and 10 jobs per request -> we send one request
    every 2.6 s (~23/min) and back off on HTTP 429.

Resumable: every company looked up is recorded in `identifier_lookups`; the next run continues with the
companies not yet looked up (priority: index members, then companies with financials, then with text). Nothing is overwritten
from a weaker source; existing SEC tickers stay and get FIGIs added.
"""
from __future__ import annotations

import csv
import io
import re
import sys
import time
import zipfile
from pathlib import Path

import httpx

from app.db import connect

UA = "opencompanyfacts/0.1 (open-source research project)"
REF = Path(__file__).resolve().parent.parent / "data" / "reference"
GLEIF_LIST = "https://mapping.gleif.org/api/v2/isin-lei"
OPENFIGI = "https://api.openfigi.com/v3/mapping"
REQUEST_GAP = 2.6          # seconds between OpenFIGI requests (25/min allowed without key)
JOBS_PER_REQUEST = 10      # without API key
ISINS_PER_COMPANY = 12     # first pass: home-country ISINs first (equity ISINs carry the issuer's country prefix)
MAX_ISINS_STORED = 200     # per company in the DB (banks issue 10^4–10^5 structured products); full list in the CSV
SEARCH_GAP = 12.5          # OpenFIGI /v3/search: 5 requests per minute without key
OPENFIGI_SEARCH = "https://api.openfigi.com/v3/search"
# ISINs that look like shares come first: country prefix = home country, then '0000' right after the prefix
ISIN_ORDER = "(left(value, 2) = coalesce(%s, '')) desc, (substr(value, 3, 4) = '0000') desc, value"

# Bloomberg exchange codes -> ISO 10383 MIC (only codes we can map with confidence; others: no ticker stored)
EXCH_TO_MIC = {
    "GY": "XETR", "GR": "XFRA", "GF": "XFRA", "GS": "XSTU", "GD": "XDUS", "GH": "XHAM", "GB": "XBER", "GM": "XMUN",
    "NA": "XAMS", "FP": "XPAR", "SM": "XMAD", "IM": "XMIL", "DC": "XCSE", "FH": "XHEL", "SS": "XSTO", "NO": "XOSL",
    "LN": "XLON", "SW": "XSWX", "SE": "XSWX", "VX": "XVTX", "BB": "XBRU", "AV": "XWBO", "ID": "XDUB", "PL": "XLIS",
    "LX": "XLUX", "PW": "XWAR", "CP": "XPRA", "HB": "XBUD", "GA": "ATHX", "IR": "XDUB", "EB": "XLIS",
    "UN": "XNYS", "UW": "XNAS", "UQ": "XNAS", "UR": "XNAS", "UA": "XASE", "UP": "ARCX", "UF": "BATS",
    "CT": "XTSE", "CV": "XTSX", "AT": "XASX", "JT": "XTKS", "HK": "XHKG", "SP": "XSES", "IT": "XTAE",
}
# preferred home exchanges per country (first = primary)
HOME_EXCH = {
    "DE": ["GY", "GR", "GF"], "NL": ["NA"], "FR": ["FP"], "ES": ["SM"], "IT": ["IM"], "DK": ["DC"], "FI": ["FH"],
    "SE": ["SS"], "NO": ["NO"], "GB": ["LN"], "CH": ["SW", "SE", "VX"], "BE": ["BB"], "AT": ["AV"], "IE": ["ID", "IR"],
    "PT": ["PL", "EB"], "LU": ["LX"], "PL": ["PW"], "CZ": ["CP"], "HU": ["HB"], "GR": ["GA"], "US": ["UN", "UW", "UQ", "UR", "UA"],
    "JE": ["LN"], "GG": ["LN"], "IM": ["LN"], "BM": ["UN", "UW", "LN"], "CY": ["GA", "LN"], "MT": ["LN"],
}
EQUITY_TYPES = {"Common Stock", "Ordinary Shares", "Preference", "Registered Shs", "Bearer Shs"}
# Wikidata stock-exchange items (P414) whose tickers map to a MIC with confidence; other exchanges are left to OpenFIGI
WD_EXCHANGE_MIC = {
    "Q151139": "XETR",   # Frankfurt Stock Exchange (Xetra is its electronic venue; Yahoo .DE)
}
WD_ISINS_PER_COMPANY = 5


def _ensure_sources(conn) -> dict[str, str]:
    rows = [
        ("gleif_isin_lei", "GLEIF ISIN-to-LEI relationship files", "https://www.gleif.org/en/lei-data/lei-mapping/download-isin-to-lei-relationship-files",
         "Free of charge (GLEIF and ANNA ISIN-to-LEI relationship files)"),
        ("openfigi", "OpenFIGI (Bloomberg) mapping API", "https://www.openfigi.com/api",
         "FIGI identifiers dedicated to the public domain by Bloomberg (OpenFIGI terms)"),
        ("wikidata_ids", "Wikidata (ISIN P946, ticker P414/P249)", "https://www.wikidata.org/", "CC0 1.0"),
    ]
    out = {}
    for key, name, url, licence in rows:
        r = conn.execute(
            """insert into sources (key, name, url, licence) values (%s, %s, %s, %s)
               on conflict (key) do update set name = excluded.name, url = excluded.url, licence = excluded.licence
               returning id::text""", (key, name, url, licence)).fetchone()
        out[key] = r["id"]
    conn.execute(
        """create table if not exists identifier_lookups (
             company_id uuid primary key references companies(id) on delete cascade,
             looked_up_at timestamptz not null default now(),
             isins_tried int not null default 0,
             result text not null)""")
    conn.commit()
    return out


# ───────────────────────── step 1: ISINs from GLEIF ─────────────────────────

def latest_gleif_file(client: httpx.Client) -> tuple[str, str]:
    j = client.get(GLEIF_LIST, params={"page[size]": 5}).json()
    for d in j["data"]:
        a = d["attributes"]
        if a.get("processed") and a.get("valid"):
            return a["fileName"], a["downloadLink"]
    raise RuntimeError("no valid ISIN-to-LEI file listed")


def load_isins(conn, src_id: str) -> int:
    """Download the newest daily full file once, keep only our LEIs, delete the raw zip (disk is tight)."""
    REF.mkdir(parents=True, exist_ok=True)
    leis = {r["lei"]: r["id"] for r in conn.execute(
        "select lei, id::text from companies where lei is not null and merged_into_id is null").fetchall()}
    with httpx.Client(headers={"User-Agent": UA}, timeout=600, follow_redirects=True) as client:
        name, link = latest_gleif_file(client)
        raw = REF / name
        if not raw.exists() and not any(REF.glob("isin-lei-*.zip")):
            print(f"  downloading {name} …")
            with client.stream("GET", link) as r:
                r.raise_for_status()
                with raw.open("wb") as f:
                    for chunk in r.iter_bytes(1 << 20):
                        f.write(chunk)
        raw = raw if raw.exists() else sorted(REF.glob("isin-lei-*.zip"))[-1]
    kept = []
    with zipfile.ZipFile(raw) as z:
        member = z.namelist()[0]
        with z.open(member) as fh:
            for row in csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8")):
                cid = leis.get(row["LEI"])
                if cid:
                    kept.append((cid, row["ISIN"].strip()))
    with conn.cursor() as cur:
        cur.executemany(
            """insert into company_identifiers (company_id, scheme, value, source_id)
               values (%s, 'isin', %s, %s) on conflict do nothing""",
            [(cid, isin, src_id) for cid, isin in kept])
    conn.commit()
    cap_isins(conn)
    # keep a small filtered copy for reproducibility, drop the 300 MB raw file
    with (REF / f"{raw.stem}-ours.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["company_id", "isin"])
        w.writerows(kept)
    raw.unlink(missing_ok=True)
    print(f"  ISINs kept for our companies: {len(kept)} (raw file deleted)")
    return len(kept)


def cap_isins(conn) -> int:
    """Keep at most MAX_ISINS_STORED ISINs per company (share-like and home-country first, primary always kept)."""
    n = conn.execute(
        f"""with ranked as (
              select i.id, row_number() over (partition by i.company_id
                       order by i.is_primary desc, (left(i.value, 2) = coalesce(c.country_code, '')) desc,
                                (substr(i.value, 3, 4) = '0000') desc, i.value) as rn
              from company_identifiers i join companies c on c.id = i.company_id where i.scheme = 'isin')
            delete from company_identifiers d using ranked r where d.id = r.id and r.rn > {MAX_ISINS_STORED}
            returning d.id""").fetchall()
    conn.commit()
    print(f"  ISINs capped at {MAX_ISINS_STORED} per company: {len(n)} rows removed from the DB (kept in the CSV)")
    return len(n)


# ───────────────────────── step 1b: ISINs and home tickers from Wikidata ─────────────────────────

def wikidata_listing_ids(entity: dict) -> tuple[list[str], list[tuple[str, str]]]:
    """(ISINs, [(ticker, MIC)]) of a Wikidata company item: P946 values, and P414 statements whose exchange maps to a
    MIC (WD_EXCHANGE_MIC) with their P249 ticker qualifier. Deprecated statements and malformed ISINs are skipped."""
    import re as _re
    claims = entity.get("claims") or {}
    isins = []
    for c in claims.get("P946", []):
        v = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if c.get("rank") != "deprecated" and isinstance(v, str) and _re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", v.strip().upper()):
            isins.append(v.strip().upper())
    tickers = []
    for c in claims.get("P414", []):
        if c.get("rank") == "deprecated":
            continue
        exch = (((c.get("mainsnak") or {}).get("datavalue") or {}).get("value") or {})
        mic = WD_EXCHANGE_MIC.get(exch.get("id") if isinstance(exch, dict) else None)
        if not mic:
            continue
        for q in (c.get("qualifiers") or {}).get("P249", []):
            t = ((q.get("datavalue") or {}).get("value") or "").strip().upper()
            if t and " " not in t and len(t) <= 12:
                tickers.append((t, mic))
    return list(dict.fromkeys(isins)), list(dict.fromkeys(tickers))


def store_wikidata_ids(conn, cid: str, country: str | None, isins: list[str], tickers: list[tuple[str, str]],
                       src_id: str | None) -> tuple[int, int]:
    """Insert Wikidata ISINs and tickers for one company; nothing another company already holds is taken over. The ISIN
    with the home-country prefix becomes primary when the company has none; a ticker becomes primary when the
    company has no primary ticker. Returns (isins added, tickers added)."""
    n_i = n_t = 0
    has_primary_isin = conn.execute("select 1 from company_identifiers where company_id = %s and scheme = 'isin' and is_primary",
                                    (cid,)).fetchone() is not None
    home = sorted(isins[:WD_ISINS_PER_COMPANY], key=lambda x: x[:2] != (country or ""))
    for i, isin in enumerate(home):
        if conn.execute("select 1 from company_identifiers where scheme = 'isin' and value = %s", (isin,)).fetchone():
            continue
        primary = not has_primary_isin and i == 0 and isin[:2] == (country or isin[:2])
        conn.execute("insert into company_identifiers (company_id, scheme, value, is_primary, source_id) values (%s, 'isin', %s, %s, %s)",
                     (cid, isin, primary, src_id))
        has_primary_isin = has_primary_isin or primary
        n_i += 1
    for ticker, mic in tickers:
        if conn.execute("select 1 from company_identifiers where scheme = 'ticker' and mic = %s and (value = %s or company_id = %s)",
                        (mic, ticker, cid)).fetchone():
            continue
        primary = not conn.execute("select 1 from company_identifiers where company_id = %s and scheme = 'ticker' and is_primary",
                                   (cid,)).fetchone()
        conn.execute("""insert into company_identifiers (company_id, scheme, value, mic, is_primary, source_id)
                        values (%s, 'ticker', %s, %s, %s, %s)""", (cid, ticker, mic, primary, src_id))
        n_t += 1
    return n_i, n_t


def run_wikidata(conn, src_id: str | None, minutes: float = 5.0) -> dict:
    """Companies with a Wikidata item and no ISIN (index members first, then companies with figures): ISINs and home
    tickers from the item page (one page per 5 seconds, cached; see app.wikimedia)."""
    from app import wikimedia as W
    todo = conn.execute(
        """select c.id::text as id, c.wikidata_id as qid, c.country_code from companies c
           where c.merged_into_id is null and c.wikidata_id ~ '^Q[0-9]+$'
             and not exists (select 1 from company_identifiers i where i.company_id = c.id and i.scheme = 'isin')
             and (exists (select 1 from index_members m where m.company_id = c.id) or exists (select 1 from de_listed l where l.company_id = c.id)
                  or exists (select 1 from financial_values v where v.company_id = c.id))
           order by exists (select 1 from index_members m where m.company_id = c.id) desc, exists (select 1 from de_listed l where l.company_id = c.id) desc, c.name""").fetchall()
    conn.commit()
    stats = {"companies": len(todo), "isins": 0, "tickers": 0}
    deadline = time.monotonic() + minutes * 60
    with W.new_client() as client:
        for r in todo:
            if time.monotonic() > deadline:
                break
            try:
                ent = W.item(client, r["qid"])
            except W.Unavailable as e:
                print(f"  Wikidata: {e}; the rest on the next run")
                break
            isins, tickers = wikidata_listing_ids(ent or {})
            a, b = store_wikidata_ids(conn, r["id"], r["country_code"], isins, tickers, src_id)
            stats["isins"] += a
            stats["tickers"] += b
            conn.commit()
    return stats


# ───────────────────────── step 2: OpenFIGI ─────────────────────────

class FigiClient:
    def __init__(self) -> None:
        headers = {"User-Agent": UA, "Content-Type": "application/json"}
        from app.core.source_keys import get_key
        if figi_key := get_key("OPENFIGI_API_KEY"):  # Settings › Data sources, else env / .env
            headers["X-OPENFIGI-APIKEY"] = figi_key
        self.http = httpx.Client(headers=headers, timeout=60)
        self.last = 0.0
        self.calls = 0

    def map(self, jobs: list[dict]) -> list[dict]:
        for attempt in range(6):
            wait = REQUEST_GAP - (time.monotonic() - self.last)
            if wait > 0:
                time.sleep(wait)
            self.last = time.monotonic()
            try:
                r = self.http.post(OPENFIGI, json=jobs)
            except httpx.TransportError:
                time.sleep(5 * (attempt + 1))
                continue
            self.calls += 1
            if r.status_code == 429:
                reset = int(r.headers.get("ratelimit-reset", "60") or 60)
                print(f"    429 from OpenFIGI, waiting {reset} s")
                time.sleep(min(max(reset, 5), 70))
                continue
            if r.status_code >= 500:
                time.sleep(10 * (attempt + 1))
                continue
            r.raise_for_status()
            return r.json()
        raise RuntimeError("OpenFIGI unavailable")


def _search_home(self, name: str, country: str, prefer: list[str] | None = None) -> dict | None:
    """Fallback when GLEIF has no share ISIN: search by name on the index or home exchange (5 requests/min)."""
    import re as _re
    q = _re.sub(r"\b(aktiengesellschaft|ag|se|sa|s\.a\.|n\.v\.|nv|plc|oyj|abp|a/s|asa|ab|spa|s\.p\.a\.|kgaa|gmbh)\b", " ", name, flags=_re.I)
    q = " ".join(q.split())[:60]
    for exch in list(dict.fromkeys((prefer or [])[:1] + HOME_EXCH.get(country, [])[:1])):
        wait = SEARCH_GAP - (time.monotonic() - getattr(self, "last_search", 0.0))
        if wait > 0:
            time.sleep(wait)
        self.last_search = time.monotonic()
        try:
            r = self.http.post(OPENFIGI_SEARCH, json={"query": q, "exchCode": exch, "marketSecDes": "Equity"})
        except httpx.TransportError:
            return None
        if r.status_code != 200:
            return None
        pick = pick_primary(r.json().get("data") or [], country, prefer)
        if pick:
            return pick
    return None


FigiClient.search_home = _search_home  # type: ignore[attr-defined]


def index_exchanges(mics) -> list[str]:
    """Bloomberg exchange codes for the home exchanges of the indices a company belongs to (IndexDef.mics, e.g. XETR for
    the MDAX): Aroundtown (LU) or Redcare (NL) are index members because they trade on Xetra."""
    out: list[str] = []
    for mic in mics or []:
        out += [code for code, m in EXCH_TO_MIC.items() if m == mic and code not in out]
    return out


def member_mics(conn, cid: str) -> list[str]:
    from app.indices import BY_CODE
    codes = [r["index_code"] for r in conn.execute("select index_code from index_members where company_id = %s", (cid,)).fetchall()]
    return list(dict.fromkeys(m for c in codes if c in BY_CODE for m in BY_CODE[c].mics))


def pick_primary(results: list[dict], country: str | None, prefer: list[str] | None = None) -> dict | None:
    """Listing on an exchange in `prefer` (the company's index exchanges), then home-exchange common stock, then any
    mapped common-stock listing."""
    eq = [x for x in results if x.get("marketSector") == "Equity" and
          (x.get("securityType2") in EQUITY_TYPES or x.get("securityType") in EQUITY_TYPES or x.get("securityType2") == "Common Stock")]
    if not eq:
        return None
    prefs = list(prefer or []) + HOME_EXCH.get(country or "", [])
    for code in prefs:
        for x in eq:
            if x.get("exchCode") == code:
                return x
    mapped = [x for x in eq if x.get("exchCode") in EXCH_TO_MIC]
    return (mapped or eq)[0]


def store_listing(conn, cid: str, x: dict, src_id: str, isin: str | None) -> None:
    mic = EXCH_TO_MIC.get(x.get("exchCode", ""))
    rows = []
    if x.get("figi"):
        rows.append(("figi", x["figi"], None))
    if x.get("compositeFIGI"):
        rows.append(("composite_figi", x["compositeFIGI"], None))
    if x.get("ticker") and mic:
        rows.append(("ticker", x["ticker"], mic))
    for scheme, value, m in rows:
        # one primary per scheme: demote others first (keeps SEC tickers, adds the home listing as primary)
        conn.execute("update company_identifiers set is_primary = false where company_id = %s and scheme = %s", (cid, scheme))
        conn.execute(
            """insert into company_identifiers (company_id, scheme, value, mic, is_primary, source_id)
               values (%s, %s, %s, %s, true, %s)
               on conflict (scheme, value, coalesce(mic, ''), coalesce(valid_from, '1900-01-01')) do update set is_primary = true""",
            (cid, scheme, value, m, src_id))
    if isin:
        conn.execute("update company_identifiers set is_primary = (value = %s) where company_id = %s and scheme = 'isin'", (isin, cid))


def repair_primaries(conn) -> int:
    """Data repair: at most one primary identifier per company and scheme. Keeps the home-exchange listing
    (HOME_EXCH, e.g. XETR for a German issuer), then an ISIN with the home-country prefix, then the oldest row;
    the others are demoted (the rows stay). Run by app.identifiers and app.ingest_edgar companies, the jobs that
    set is_primary. Returns the number of rows demoted."""
    home = sorted({f"{cc}:{EXCH_TO_MIC[x]}" for cc, codes in HOME_EXCH.items() for x in codes if x in EXCH_TO_MIC})
    n = conn.execute(
        """with dup as (select company_id, scheme from company_identifiers where is_primary group by 1, 2 having count(*) > 1),
                ranked as (
                  select i.id, row_number() over (
                           partition by i.company_id, i.scheme
                           order by (coalesce(c.country_code, '') || ':' || coalesce(i.mic, '')) = any(%s) desc,
                                    (i.scheme = 'isin' and left(i.value, 2) = coalesce(c.country_code, '')) desc,
                                    i.created_at, i.id) as rn
                  from company_identifiers i join dup using (company_id, scheme) join companies c on c.id = i.company_id
                  where i.is_primary)
           update company_identifiers set is_primary = false where id in (select id from ranked where rn > 1)""",
        (home,)).rowcount
    conn.commit()
    return n


def queue(conn, limit: int | None, slug: str | None = None) -> list[dict]:
    return conn.execute(
        f"""select c.id::text, c.name, c.country_code, c.lei,
                   exists (select 1 from filing_texts ft join filings f on f.id = ft.filing_id where f.company_id = c.id) as has_text,
                   exists (select 1 from financial_values v where v.company_id = c.id and v.known_to is null) as has_fin,
                   exists (select 1 from index_members m where m.company_id = c.id) as in_index,
                   exists (select 1 from de_listed l where l.company_id = c.id) as listed
            from companies c
            where c.merged_into_id is null and (%s::text is null or c.slug = %s)
              and (not exists (select 1 from identifier_lookups l where l.company_id = c.id)
                   -- an index member or listed company still without a ticker is retried daily (new ISINs, index exchange preference)
                   or ((exists (select 1 from index_members m where m.company_id = c.id) or exists (select 1 from de_listed l where l.company_id = c.id))
                       and not exists (select 1 from company_identifiers t where t.company_id = c.id and t.scheme = 'ticker')
                       and exists (select 1 from identifier_lookups l where l.company_id = c.id
                                   and l.looked_up_at < now() - interval '20 hours')))
              and (exists (select 1 from company_identifiers i where i.company_id = c.id and i.scheme in ('isin', 'ticker')))
            order by in_index desc, listed desc, has_fin desc, has_text desc,
                     (select count(*) from filings f where f.company_id = c.id) desc
            {'limit ' + str(int(limit)) if limit else ''}""", (slug, slug)).fetchall()


def run_openfigi(conn, src_id: str, limit: int | None, minutes: float, slug: str | None = None) -> dict:
    fc = FigiClient()
    deadline = time.monotonic() + minutes * 60
    stats = {"companies": 0, "figi": 0, "no_equity": 0}
    todo = queue(conn, limit, slug)
    print(f"  OpenFIGI queue: {len(todo)} companies, budget {minutes:.0f} min")
    for c in todo:
        if time.monotonic() > deadline:
            break
        cid, country = c["id"], c["country_code"]
        prefer = index_exchanges(member_mics(conn, cid)) if c["in_index"] else []
        sec_tickers = conn.execute(
            "select value, mic from company_identifiers where company_id = %s and scheme = 'ticker' and mic in ('XNYS', 'XNAS', 'XASE', 'ARCX', 'BATS') order by is_primary desc limit 1",
            (cid,)).fetchone()
        conn.commit()  # no transaction stays open during the OpenFIGI requests
        found, tried = None, 0
        found_isin = None
        if sec_tickers and (country in (None, "US")):
            res = fc.map([{"idType": "TICKER", "idValue": sec_tickers["value"], "exchCode": "US", "marketSecDes": "Equity"}])
            tried = 1
            data = res[0].get("data") or []
            found = pick_primary(data, "US")
            if found:
                # US composite listing: keep the SEC exchange (MIC) for the ticker
                found = {**found, "exchCode": {"XNYS": "UN", "XNAS": "UW", "XASE": "UA", "ARCX": "UP", "BATS": "UF"}.get(sec_tickers["mic"], "UN")}
        else:
            isins = [r["value"] for r in conn.execute(
                """select value from company_identifiers where company_id = %s and scheme = 'isin'
                   order by """ + ISIN_ORDER + """ limit %s""",
                (cid, country, ISINS_PER_COMPANY)).fetchall()]
            conn.commit()
            for i in range(0, len(isins), JOBS_PER_REQUEST):
                batch = isins[i:i + JOBS_PER_REQUEST]
                res = fc.map([{"idType": "ID_ISIN", "idValue": x, "marketSecDes": "Equity"} for x in batch])
                tried += len(batch)
                for isin, r in zip(batch, res, strict=False):
                    pick = pick_primary(r.get("data") or [], country, prefer)
                    if pick and pick.get("exchCode") in EXCH_TO_MIC:
                        found, found_isin = pick, isin
                        break
                    if pick and not found:   # equity, but on an exchange without a MIC: keep looking at the other ISINs
                        found, found_isin = pick, isin
                if found or time.monotonic() > deadline:
                    break
        if (not found or found.get("exchCode") not in EXCH_TO_MIC) and (c["has_fin"] or c["has_text"] or c["in_index"] or c["listed"]) \
                and (country in HOME_EXCH or prefer):
            found = fc.search_home(c["name"], country, prefer) or found
            tried += 1
        if found:
            store_listing(conn, cid, found, src_id, found_isin)
            stats["figi"] += 1
            result = f"ok {found.get('ticker')} {found.get('exchCode')} {found.get('figi')}"
        else:
            stats["no_equity"] += 1
            result = "no equity listing found"
        conn.execute(
            """insert into identifier_lookups (company_id, isins_tried, result) values (%s, %s, %s)
               on conflict (company_id) do update set looked_up_at = now(), isins_tried = excluded.isins_tried, result = excluded.result""",
            (cid, tried, result))
        conn.commit()
        stats["companies"] += 1
        if stats["companies"] % 25 == 0:
            print(f"    {stats['companies']} companies, {stats['figi']} with FIGI, {fc.calls} requests")
    stats["requests"] = fc.calls
    stats["remaining"] = len(queue(conn, None))
    return stats


# ───────────────────────── step 3: primary equity ISIN ─────────────────────────

ISINS_FOR_EQUITY = 30  # per company in step 3 (3 OpenFIGI requests, twice that for index members): bonds can come first


def pick_equity_isin(mapped: list[tuple[str, list[dict]]], figis: set[str], country: str | None,
                     mics: frozenset[str] = frozenset()) -> tuple[str, str] | None:
    """(isin, method) of the share among ISINs mapped by OpenFIGI: an ISIN whose equity listings carry one of the
    company's stored FIGIs wins; otherwise the first ISIN with an equity listing on a home exchange or on the exchange
    of one of the company's stored tickers (`mics`, e.g. Airbus: Dutch ISIN, listed in Paris). Bonds and
    structured products have no equity listing in OpenFIGI and are never picked."""
    home = set(HOME_EXCH.get(country or "", [])) | {code for code, mic in EXCH_TO_MIC.items() if mic in mics}
    fallback = None
    for isin, data in mapped:
        eq = [x for x in data if x.get("marketSector") == "Equity" and
              (x.get("securityType2") in EQUITY_TYPES or x.get("securityType") in EQUITY_TYPES)]
        if any(x.get("figi") in figis or x.get("compositeFIGI") in figis for x in eq):
            return isin, "figi"
        if fallback is None and eq and (not home or any(x.get("exchCode") in home for x in eq)):
            fallback = (isin, "home exchange")
    return fallback


def run_equity_isins(conn, minutes: float) -> dict:
    """Mark the share ISIN as primary for listed companies whose ISINs (GLEIF) have none marked, e.g. because their
    OpenFIGI lookup ran by name or before the ISINs were loaded. Index members first; a company without a result is
    checked again after 30 days (isin_checks)."""
    conn.execute("set lock_timeout = '5s'")
    conn.execute("""create table if not exists isin_checks (company_id uuid primary key,
                      checked_at timestamptz not null default now(), result text not null)""")
    todo = conn.execute(
        """select c.id::text, c.country_code,
                  array(select value from company_identifiers i where i.company_id = c.id
                        and i.scheme in ('figi', 'composite_figi')) as figis,
                  array(select mic from company_identifiers i where i.company_id = c.id
                        and i.scheme = 'ticker' and i.mic is not null) as mics
                  , exists (select 1 from index_members m where m.company_id = c.id) as in_index, exists (select 1 from de_listed l where l.company_id = c.id) as listed
           from companies c
           where c.merged_into_id is null
             and exists (select 1 from company_identifiers i where i.company_id = c.id and i.scheme = 'isin')
             and not exists (select 1 from company_identifiers i where i.company_id = c.id and i.scheme = 'isin' and i.is_primary)
             and exists (select 1 from company_identifiers i where i.company_id = c.id and i.scheme in ('ticker', 'figi'))
             and not exists (select 1 from isin_checks k where k.company_id = c.id and k.checked_at > now() - interval '30 days')
           order by in_index desc, listed desc, c.name""").fetchall()
    conn.commit()  # no open transaction during the OpenFIGI requests
    fc = FigiClient()
    deadline = time.monotonic() + minutes * 60
    stats = {"companies": 0, "primary_isin": 0}
    for c in todo:
        if time.monotonic() > deadline:
            break
        # newer German share ISINs carry the ticker (DE000CBK1001, DE000BASF111): those first, then the usual order
        isins = [r["value"] for r in conn.execute(
            """select value from company_identifiers i where company_id = %s and scheme = 'isin'
               order by exists (select 1 from company_identifiers t where t.company_id = i.company_id and t.scheme = 'ticker'
                                and length(t.value) >= 3 and position(upper(t.value) in substr(i.value, 3, 9)) > 0) desc,
                        (substr(value, 3, 4) = '0000') desc, """ + ISIN_ORDER + " limit %s",
            (c["id"], c["country_code"], ISINS_FOR_EQUITY * (2 if c["in_index"] else 1))).fetchall()]
        conn.commit()
        mapped, hit = [], None
        for i in range(0, len(isins), JOBS_PER_REQUEST):
            batch = isins[i:i + JOBS_PER_REQUEST]
            res = fc.map([{"idType": "ID_ISIN", "idValue": x} for x in batch])
            mapped += [(isin, r.get("data") or []) for isin, r in zip(batch, res, strict=False)]
            hit = pick_equity_isin(mapped, set(c["figis"] or []), c["country_code"], frozenset(c["mics"] or []))
            if hit and hit[1] == "figi":
                break
        if hit:
            conn.execute("update company_identifiers set is_primary = (value = %s) where company_id = %s and scheme = 'isin'",
                         (hit[0], c["id"]))
            stats["primary_isin"] += 1
        conn.execute(
            """insert into isin_checks (company_id, result) values (%s, %s)
               on conflict (company_id) do update set checked_at = now(), result = excluded.result""",
            (c["id"], f"primary {hit[0]} ({hit[1]})" if hit else f"no equity ISIN among {len(isins)}"))
        conn.commit()
        stats["companies"] += 1
    stats["remaining"] = max(0, len(todo) - stats["companies"])
    return stats


# the indices whose members' annual reports app.discover_reports looks for (by LEI)
LEI_INDICES = ("DAX", "MDAX", "SDAX", "TECDAX")
LEGAL_FORMS = {"ag", "se", "kgaa", "gmbh", "plc", "inc", "corp", "corporation", "ltd", "limited", "nv", "sa", "spa", "ab", "asa", "oyj"}


def legal_form(name: str) -> str | None:
    """The legal form a company name ends in ("SAF-HOLLAND SE" -> "se", "Accenture plc" -> "plc"), None without one."""
    words = re.findall(r"[a-z]+", (name or "").lower().replace(".", ""))
    if words and words[-1] in LEGAL_FORMS:
        return {"corporation": "corp", "limited": "ltd"}.get(words[-1], words[-1])
    return None


def fill_index_leis(conn, client=None, log=print) -> int:
    """LEIs for index members that have none (matched by ISIN or name and never given one: SAF-HOLLAND, 2026-12). Their
    annual reports are never looked for: app.discover_reports and app.ingest_ir file reports by LEI. The GLEIF level-1
    record of the listed ISIN (exact) or of the exact normalised legal name, in the ISIN's country, the company's or the
    index's; set only when no other company holds that LEI. Network work first, then one short write per company."""
    from app.indices import gleif_lookup, http, isin_country

    rows = conn.execute(
        """select c.id::text as cid, c.name, c.country_code, array_agg(distinct m.isin_as_listed) filter (where m.isin_as_listed is not null) as isins,
                  array_agg(distinct m.name_as_listed) as names, array_agg(distinct i.region) as regions
           from index_members m join companies c on c.id = m.company_id join indices i on i.code = m.index_code
           where c.lei is null and c.merged_into_id is null and m.index_code = any(%s)
           group by c.id, c.name, c.country_code""", (list(LEI_INDICES),)).fetchall()
    conn.commit()  # no transaction stays open during the lookups
    if not rows:
        return 0
    own = client is None
    client = client or http()
    found = []
    try:
        for r in rows:
            isins = r["isins"] or []
            countries = list(dict.fromkeys([c for c in [*(isin_country(i) for i in isins), (r["country_code"] or "").strip() or None,
                                                         *[g for g in r["regions"] if len(g or "") == 2]] if c]))
            names = list(dict.fromkeys([r["name"], *[n for n in r["names"] if n]]))
            g = None
            for isin in isins:
                if (g := gleif_lookup(client, isin, "", None)):
                    break
            for name in names if not g else []:
                for country in countries:
                    g = gleif_lookup(client, None, name, country)
                    if g and legal_form(name) not in (None, legal_form(g["name"])):
                        g = None  # "Accenture plc" is not ACCENTURE INC.: the normalised names agree, the entities do not
                    if g:
                        break
                if g:
                    break
            time.sleep(1)  # GLEIF allows 60 requests a minute
            if g:
                found.append((r, g))
            else:
                log(f"  {r['name']}: no LEI found at GLEIF (ISIN {', '.join(isins) or '-'}, countries {', '.join(countries) or '-'})")
    finally:
        if own:
            client.close()
    n = 0
    for r, g in found:
        done = conn.execute(
            """update companies set lei = %s where id = %s and lei is null
               and not exists (select 1 from companies o where o.lei = %s) returning id""", (g["lei"], r["cid"], g["lei"])).fetchone()
        conn.commit()
        if done:
            n += 1
            log(f"  {r['name']}: LEI {g['lei']} ({g['name']}, {g['country']}) from GLEIF")
    return n


def one_primary_ticker(conn) -> int:
    """Companies with more than one primary ticker (an SEC listing added after the home listing): keep the listing
    app.prices.pick_listing prefers (home exchange first) and demote the others."""
    from app.prices import pick_listing
    groups = conn.execute(
        """select i.company_id::text as cid, c.country_code,
                  json_agg(json_build_object('id', i.id::text, 'ticker', i.value, 'mic', i.mic, 'is_primary', true)) as listings
           from company_identifiers i join companies c on c.id = i.company_id
           where i.scheme = 'ticker' and i.is_primary group by i.company_id, c.country_code having count(*) > 1""").fetchall()
    for g in groups:
        keep = pick_listing(g["listings"], g["country_code"]) or g["listings"][0]
        conn.execute("update company_identifiers set is_primary = (id = %s::uuid) where company_id = %s and scheme = 'ticker' and is_primary",
                     (keep["id"], g["cid"]))
    conn.commit()
    return len(groups)


def status(conn) -> dict:
    r = conn.execute(
        """select count(*) filter (where exists (select 1 from company_identifiers i where i.company_id = c.id and i.scheme = 'isin')) as with_isin,
                  count(*) filter (where exists (select 1 from company_identifiers i where i.company_id = c.id and i.scheme = 'ticker')) as with_ticker,
                  count(*) filter (where exists (select 1 from company_identifiers i where i.company_id = c.id and i.scheme = 'figi')) as with_figi,
                  count(*) as companies
           from companies c where c.merged_into_id is null""").fetchone()
    r["looked_up"] = conn.execute("select count(*) as n from identifier_lookups").fetchone()["n"]
    r["remaining"] = len(queue(conn, None))
    return dict(r)


def main(argv: list[str]) -> None:
    limit = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else None
    minutes = float(argv[argv.index("--minutes") + 1]) if "--minutes" in argv else 40.0
    with connect() as conn:
        srcs = _ensure_sources(conn)
        if "status" in argv:
            print(status(conn))
            return
        if "--company" in argv:  # one company (app.company_load): the ticker step alone
            print(run_openfigi(conn, srcs["openfigi"], limit, minutes, argv[argv.index("--company") + 1]))
            return
        print(f"primary identifiers repaired: {repair_primaries(conn)}")
        if "--skip-gleif" not in argv:
            print(f"index members given their LEI: {fill_index_leis(conn)}")
            load_isins(conn, srcs["gleif_isin_lei"])
        if "--skip-wikidata" not in argv:
            print("Wikidata ISINs/tickers:", run_wikidata(conn, srcs["wikidata_ids"]))
        print(run_openfigi(conn, srcs["openfigi"], limit, minutes))
        isin_minutes = float(argv[argv.index("--isin-minutes") + 1]) if "--isin-minutes" in argv else 10.0
        print(run_equity_isins(conn, isin_minutes))
        print(f"  companies with several primary tickers fixed: {one_primary_ticker(conn)}")
        print(status(conn))


if __name__ == "__main__":
    main(sys.argv[1:])
