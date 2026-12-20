"""Full coverage: every filing and every issuer on filings.xbrl.org as metadata, then queued work.

    .venv/bin/python -m app.ingest_fxo_all                 # resume paging, upsert filings + companies, enrich via GLEIF, enqueue jobs
    .venv/bin/python -m app.ingest_fxo_all --restart       # page from the start again (still idempotent)
    .venv/bin/python -m app.ingest_fxo_all --no-enqueue    # metadata only
    .venv/bin/python -m app.ingest_fxo_all --plan-only     # only (re)plan queue jobs

Polite: one request at a time, >= 2.5 s between filings.xbrl.org pages, backoff on 429/5xx.
Resumable: the last completed page is stored in ingest_cursors (source xbrl_org_esef, key "all_pages").
Idempotent: filings are unique on (source_id, source_filing_id = fxo_id); companies unique on LEI.

Text and facts are NOT fetched here (that is 27k+ packages); they are queued in `jobs` with priorities
and processed by `python -m app.queue run`.
"""
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

import httpx
from psycopg.types.json import Jsonb

from app.db import connect
from app.queue import enqueue

FXO = "https://filings.xbrl.org"
GLEIF = "https://api.gleif.org/api/v1/lei-records"
UA = "opencompanyfacts/0.1 (open-source research project)"
PAGE_SIZE = 1000          # largest page size the API accepts (checked 2026-11-07)
FXO_DELAY = 2.5
GLEIF_DELAY = 1.0

client = httpx.Client(headers={"User-Agent": UA, "Accept": "application/vnd.api+json, application/json"},
                      timeout=180, follow_redirects=True)


def polite_get(url: str, delay: float, **kw) -> httpx.Response:
    """GET with a fixed pause before each request and exponential backoff on network errors, 429 and 5xx."""
    for attempt in range(6):
        time.sleep(delay * (2 ** attempt))
        try:
            r = client.get(url, **kw)
        except httpx.TransportError as e:
            print(f"  network error ({e.__class__.__name__}), retry {attempt + 1}/5", flush=True)
            continue
        if r.status_code == 429 or r.status_code >= 500:
            ra = r.headers.get("retry-after")
            if ra and ra.isdigit():
                time.sleep(min(int(ra), 120))
            print(f"  HTTP {r.status_code}, retry {attempt + 1}/5", flush=True)
            continue
        r.raise_for_status()
        return r
    raise RuntimeError(f"giving up on {url}")


def slugify(name: str) -> str:
    """The slug of a new company: its name in ASCII (app.slug_alias.company_slug)."""
    from app.slug_alias import company_slug
    return company_slug(name) or "company"


def unique_slug(conn, base: str, suffix: str) -> str:
    """Readable slug; on collision append the identifier tail, then a counter."""
    slug = base
    if conn.execute("select 1 from companies where slug = %s", (slug,)).fetchone():
        slug = f"{base[:66]}-{re.sub(r'[^a-z0-9]', '', suffix.lower())[-8:]}"
    n = 2
    while conn.execute("select 1 from companies where slug = %s", (slug,)).fetchone():
        slug = f"{base[:60]}-{re.sub(r'[^a-z0-9]', '', suffix.lower())[-8:]}-{n}"
        n += 1
    return slug


def ts(v: str | None) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(v.replace(" ", "T")).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


# ───────────────────────── companies ─────────────────────────

def ensure_company(conn, lei: str, name: str, country: str | None, cache: dict[str, str]) -> str:
    """Company id for a LEI; creates a minimal row from the filings.xbrl.org entity name (GLEIF enriches later)."""
    if lei in cache:
        return cache[lei]
    row = conn.execute("select id::text from companies where lei = %s", (lei,)).fetchone()
    if row:
        cache[lei] = row["id"]
        return row["id"]
    slug = unique_slug(conn, slugify(name), lei)
    row = conn.execute(
        """insert into companies (slug, name, legal_name, country_code, lei)
           values (%s, %s, %s, (select alpha_2 from countries where alpha_2 = %s), %s)
           on conflict (lei) do update set name = companies.name returning id::text""",
        (slug, name.strip()[:300], name.strip()[:300], country, lei),
    ).fetchone()
    cache[lei] = row["id"]
    return row["id"]


def ensure_company_local(conn, scheme: str, ident: str, name: str, country: str | None, cache: dict[str, str]) -> str:
    """Company without LEI (e.g. Ukrainian issuer with EDRPOU code): keyed by company_identifiers(local_id, 'SCHEME:ID')."""
    key = f"{scheme}:{ident}"
    if key in cache:
        return cache[key]
    # same national code under another scheme label = same company
    row = conn.execute(
        """select company_id::text as id from company_identifiers
           where scheme = 'local_id' and (value = %s or value like %s) order by value = %s desc limit 1""",
        (key, f"%:{ident}", key)).fetchone()
    if row:
        cache[key] = row["id"]
        return row["id"]
    slug = unique_slug(conn, slugify(name), ident)
    cid = conn.execute(
        """insert into companies (slug, name, legal_name, country_code, description)
           values (%s, %s, %s, (select alpha_2 from countries where alpha_2 = %s), %s) returning id::text""",
        (slug, name.strip()[:300], name.strip()[:300], country, f"{scheme} {ident} (no LEI in the source)"),
    ).fetchone()["id"]
    conn.execute("insert into company_identifiers (company_id, scheme, value, is_primary) values (%s, 'local_id', %s, true)", (cid, key))
    cache[key] = cid
    return cid


def enrich_gleif(conn, only_missing: bool = True) -> int:
    """Batch GLEIF lookups (200 LEIs per request): legal name, legal country, headquarters city."""
    where = "where lei is not null and description is null" if only_missing else "where lei is not null"
    leis = [r["lei"] for r in conn.execute(f"select lei from companies {where} order by lei").fetchall() if r["lei"]]
    done = 0
    for i in range(0, len(leis), 200):
        batch = leis[i:i + 200]
        r = polite_get(GLEIF, GLEIF_DELAY, params={"filter[lei]": ",".join(batch), "page[size]": 200})
        found = set()
        for rec in r.json().get("data", []):
            a = rec["attributes"]
            ent = a["entity"]
            lei = a["lei"]
            found.add(lei)
            name = ent["legalName"]["name"]
            country = ent["legalAddress"].get("country")
            city = (ent.get("headquartersAddress") or {}).get("city") or ent["legalAddress"].get("city")
            hq_country = (ent.get("headquartersAddress") or {}).get("country") or country
            conn.execute(
                """update companies set legal_name = %s,
                          country_code = coalesce((select alpha_2 from countries where alpha_2 = %s), country_code),
                          description = %s
                   where lei = %s""",
                (name[:300], country, f"Headquarters: {city}, {hq_country}" if city else f"Registered in {country}", lei),
            )
            done += 1
        for lei in set(batch) - found:  # not (or no longer) in GLEIF: mark so we do not ask again every run
            conn.execute("update companies set description = coalesce(description, 'No GLEIF record found') where lei = %s", (lei,))
        conn.commit()
        print(f"  GLEIF {min(i + 200, len(leis))}/{len(leis)}", flush=True)
    return done


# ───────────────────────── filings ─────────────────────────

def ref_ids(conn) -> tuple[str, str, str]:
    src = conn.execute("select id::text from sources where key = 'xbrl_org_esef'").fetchone()["id"]
    ar = conn.execute("select id::text from filing_types where code = 'AR'").fetchone()["id"]
    ir = conn.execute("select id::text from filing_types where code = 'IR'").fetchone()["id"]
    return src, ar, ir


def annual_day(period_ends: list[str]) -> str:
    """Provisional fiscal-year-end day: the month-day seen in the most distinct years; ties prefer 12-31.
    Final classification comes from the facts (period length) when a filing is extracted."""
    years = defaultdict(set)
    for pe in period_ends:
        years[pe[5:]].add(pe[:4])
    return max(years, key=lambda d: (len(years[d]), d == "12-31", d))


def upsert_page(conn, data: list[dict], included: list[dict], refs, cache: dict[str, str]) -> int:
    src, ar_id, ir_id = refs
    names = {e["id"]: e["attributes"] for e in included if e.get("type") == "entity"}
    n = 0
    for f in data:
        a = f["attributes"]
        ent_ref = ((f.get("relationships") or {}).get("entity") or {}).get("data") or {}
        ent = names.get(ent_ref.get("id")) or {}
        ident = (ent.get("identifier") or a["fxo_id"].split("-", 1)[0]).strip()
        # fxo_id: "<LEI>-<period>-<taxonomy>-<country>-<n>" or "<SCHEME>-<ID>-<period>-<taxonomy>-<country>-<n>"
        parts = a["fxo_id"].split("-")
        taxonomy = parts[-3] if len(parts) >= 6 else "ESEF"
        if re.fullmatch(r"[A-Z0-9]{20}", ident):
            lei, scheme = ident, "LEI"
            cid = ensure_company(conn, lei, ent.get("name") or lei, a.get("country"), cache)
        else:
            lei, scheme = None, parts[0] if not re.fullmatch(r"[A-Z0-9]{20}", parts[0]) else "ID"
            cid = ensure_company_local(conn, scheme, ident, ent.get("name") or ident, a.get("country"), cache)
        pe = a["period_end"]
        label = "ESEF" if taxonomy == "ESEF" else {"UAIFRS": "UA IFRS", "UKSEF": "UKSEF"}.get(taxonomy, taxonomy)
        released = ts(a.get("published")) or ts(a.get("date_added")) or datetime(int(pe[:4]), int(pe[5:7]), 1, tzinfo=timezone.utc)
        row = conn.execute(
            """insert into filings (company_id, source_id, source_filing_id, source_form, source_url, filing_type_id,
                                    type_confidence, type_method, title, released_at, released_at_precision,
                                    fiscal_year, fiscal_period, period_end, status, ingest_mode)
               values (%s,%s,%s,%s,%s,%s,0.5,'rule',%s,%s,'minute',%s,'FY',%s,'skipped','backfill')
               on conflict (source_id, source_filing_id) do update set source_url = excluded.source_url
               returning id::text, (xmax = 0) as inserted""",
            (cid, src, a["fxo_id"], taxonomy[:20], FXO + (a.get("viewer_url") or ""), ar_id,
             f"Annual financial report {pe[:4]} ({label})", released, int(pe[:4]), pe),
        ).fetchone()
        conn.execute(
            """insert into fxo_filing_meta (filing_id, fxo_id, fxo_numeric_id, lei, country, period_end, date_added, published,
                                            processed, sha256, viewer_url, package_url, report_url, json_url,
                                            error_count, warning_count, inconsistency_count, entity_scheme,
                                            entity_identifier, taxonomy, fetched_at)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, now())
               on conflict (filing_id) do update set processed = excluded.processed, sha256 = excluded.sha256,
                 package_url = excluded.package_url, report_url = excluded.report_url, json_url = excluded.json_url,
                 error_count = excluded.error_count, warning_count = excluded.warning_count,
                 inconsistency_count = excluded.inconsistency_count, entity_scheme = excluded.entity_scheme,
                 entity_identifier = excluded.entity_identifier, taxonomy = excluded.taxonomy, fetched_at = now()""",
            (row["id"], a["fxo_id"], int(f["id"]) if str(f.get("id", "")).isdigit() else None, lei, a.get("country"), pe,
             ts(a.get("date_added")), ts(a.get("published")), ts(a.get("processed")), a.get("sha256"),
             a.get("viewer_url"), a.get("package_url"), a.get("report_url"), a.get("json_url"),
             a.get("error_count"), a.get("warning_count"), a.get("inconsistency_count"), scheme, ident, taxonomy),
        )
        if row["inserted"]:
            conn.execute("insert into filing_events (filing_id, event, changes) values (%s,'created',%s)",
                         (row["id"], Jsonb({"source": "filings.xbrl.org", "fxo_id": a["fxo_id"], "via": "ingest_fxo_all"})))
        n += 1
    return n


def _label(form: str | None) -> str:
    return {"UAIFRS": "UA IFRS"}.get(form or "ESEF", form or "ESEF")


def classify_provisional(conn, refs) -> int:
    """AR/IR per company from period ends (only rows still on the provisional rule; facts-based rows are left alone)."""
    _src, ar_id, ir_id = refs
    rows = conn.execute(
        """select f.company_id::text, f.id::text, f.period_end::text from filings f join sources s on s.id = f.source_id
           where s.key = 'xbrl_org_esef'""").fetchall()
    forms = {r["filing_id"]: r["source_form"] for r in conn.execute(
        """select f.id::text as filing_id, coalesce(f.source_form, 'ESEF') as source_form from filings f
           join sources s on s.id = f.source_id where s.key = 'xbrl_org_esef'""").fetchall()}
    by_company = defaultdict(list)
    for r in rows:
        by_company[r["company_id"]].append(r)
    changed = 0
    for fs in by_company.values():
        day = annual_day([r["period_end"] for r in fs])
        for r in fs:
            annual = r["period_end"][5:] == day
            res = conn.execute(
                """update filings set filing_type_id = %s, fiscal_period = %s, title = %s, type_confidence = %s
                   where id = %s and type_method = 'rule' and coalesce(type_confidence, 0) < 0.9
                     and (filing_type_id is distinct from %s or fiscal_period is distinct from %s)""",
                (ar_id if annual else ir_id, "FY" if annual else None,
                 f"Annual financial report {r['period_end'][:4]} ({_label(forms.get(r['id']))})" if annual
                 else f"Interim financial report, period ended {r['period_end']} ({_label(forms.get(r['id']))})",
                 0.7 if annual else 0.6, r["id"], ar_id if annual else ir_id, "FY" if annual else None),
            )
            changed += res.rowcount
    return changed


def page_all(conn, restart: bool) -> tuple[int, int]:
    refs = ref_ids(conn)
    cur = conn.execute("select cursor from ingest_cursors where source_id = %s", (refs[0],)).fetchone()
    state = (cur["cursor"] if cur else {}) or {}
    page = 1 if restart else int(state.get("all_pages_next", 1))
    cache: dict[str, str] = {}
    total_rows, pages = 0, None
    while True:
        r = polite_get(f"{FXO}/api/filings", FXO_DELAY,
                       params={"page[size]": PAGE_SIZE, "page[number]": page, "include": "entity", "sort": "id"})
        d = r.json()
        data = d.get("data", [])
        if pages is None:
            pages = -(-int(d.get("meta", {}).get("count", 0)) // PAGE_SIZE)
        if not data:
            break
        n = upsert_page(conn, data, d.get("included", []), refs, cache)
        total_rows += n
        state = {**state, "all_pages_next": page + 1, "all_pages_count": pages,
                 "all_pages_at": datetime.now(timezone.utc).isoformat()}
        conn.execute(
            """insert into ingest_cursors (source_id, cursor, last_success_at, updated_at) values (%s,%s,now(),now())
               on conflict (source_id) do update set cursor = excluded.cursor, last_success_at = now(), updated_at = now()""",
            (refs[0], Jsonb(state)))
        conn.commit()
        print(f"  page {page}/{pages}: {n} filings", flush=True)
        if not d.get("links", {}).get("next"):
            break
        page += 1
    # next run starts again from page 1 (new filings arrive at the end when sorted by id; re-paging is cheap and idempotent)
    state["all_pages_next"] = 1
    conn.execute("update ingest_cursors set cursor = %s where source_id = %s", (Jsonb(state), refs[0]))
    conn.commit()
    return total_rows, pages or 0


# ───────────────────────── queue planning ─────────────────────────

def plan_jobs(conn) -> Counter:
    """extract_facts for the latest annual report per company; fetch_text for the latest filing (annual first).
    Priority proxy for 'large / established issuer' (no licensed index lists used): number of distinct
    fiscal years with an annual ESEF report on filings.xbrl.org (consistent ESEF history every year since 2020/21)."""
    rows = conn.execute(
        """with base as (
             select f.company_id, f.id, f.period_end, f.released_at, f.fiscal_year, t.code
             from filings f join sources s on s.id = f.source_id left join filing_types t on t.id = f.filing_type_id
             where s.key = 'xbrl_org_esef' and f.withdrawn_at is null),
           yrs as (select company_id, count(distinct fiscal_year) filter (where code = 'AR') as years from base group by company_id),
           ann as (
             select b.*, y.years,
                    row_number() over (partition by b.company_id order by (b.code = 'AR') desc, b.period_end desc, b.released_at desc) as rn
             from base b join yrs y on y.company_id = b.company_id)
           select a.company_id::text, a.id::text as filing_id, a.code, a.years,
                  exists (select 1 from financial_values v where v.company_id = a.company_id and v.known_to is null) as has_fin,
                  exists (select 1 from filing_texts t where t.filing_id = a.id and t.is_current) as has_text
           from ann a where a.rn = 1""").fetchall()
    stats = Counter()
    for r in rows:
        prio = 100 + min(int(r["years"] or 0), 6) * 50  # 100..400
        if r["code"] == "AR" and not r["has_fin"]:
            stats["extract_facts"] += enqueue(conn, "extract_facts", {"filing_id": r["filing_id"], "company_id": r["company_id"]},
                                              f"extract_facts:{r['filing_id']}", priority=prio)
        if not r["has_text"]:
            stats["fetch_text"] += enqueue(conn, "fetch_text", {"filing_id": r["filing_id"], "company_id": r["company_id"]},
                                           f"fetch_text:{r['filing_id']}", priority=prio - 50)
    conn.commit()
    return stats


def main(argv: list[str]) -> None:
    t0 = time.time()
    with connect() as conn:
        if "--plan-only" in argv:
            print(f"jobs enqueued: {dict(plan_jobs(conn))}", flush=True)
            return
        rows, pages = page_all(conn, "--restart" in argv)
        print(f"filings upserted: {rows} over {pages} pages", flush=True)
        changed = classify_provisional(conn, ref_ids(conn))
        conn.commit()
        print(f"provisional AR/IR changes: {changed}", flush=True)
        print(f"GLEIF enriched: {enrich_gleif(conn)}", flush=True)
        if "--no-enqueue" not in argv:
            print(f"jobs enqueued: {dict(plan_jobs(conn))}", flush=True)
    print(f"done in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main(sys.argv[1:])
