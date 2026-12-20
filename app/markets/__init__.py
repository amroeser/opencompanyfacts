"""Markets beyond the EU and the US, read from each country's official filing register through its official API.

    .venv/bin/python -m app.markets status                 # keys, sources and coverage per market
    .venv/bin/python -m app.markets edinet  [--limit N] [--days N]     # Japan (EDINET API v2, key EDINET_API_KEY)
    .venv/bin/python -m app.markets opendart [--limit N] [--years N]   # Korea (OpenDART, key OPENDART_API_KEY)
    .venv/bin/python -m app.markets uk link                # UK: Companies House numbers for UK issuers (GLEIF, no key)
    .venv/bin/python -m app.markets uk accounts [--limit N]           # UK: accounts filings (key COMPANIES_HOUSE_API_KEY)

Every market shares the same rules (this module):
- identifiers of the home register are stored with their own scheme (edinet_code, dart_corp_code, uk_company_number ...)
  and mapped to an LEI through GLEIF's registration-number field, so a company found in two registers is one company;
- a filing row keeps the register's own document id and URL; values keep the filing as their source;
- point in time: `known_from` is the date the filing was published in the register, never the ingest date;
- values go through the same plausibility checks as ESEF values (balance check, year-on-year jumps, signs);
- without the market's API key a job does nothing and says which key to set on Settings > Data sources & API keys.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import date, datetime

import httpx

from app.core.source_keys import get_key

SOURCE_KEYS = ("jp_edinet", "kr_opendart", "uk_companies_house")
GLEIF = "https://api.gleif.org/api/v1/lei-records"
MAPPING_VERSION = "markets-2026.11-1"


def user_agent() -> str:
    """Registers ask automated clients to identify themselves; the operator's contact comes from SEC_USER_AGENT."""
    contact = get_key("SEC_USER_AGENT")
    return contact or "opencompanyfacts/0.1 (open-source research project; set SEC_USER_AGENT)"


def client(timeout: float = 60.0) -> httpx.Client:
    return httpx.Client(headers={"User-Agent": user_agent()}, timeout=timeout, follow_redirects=True)


class Throttle:
    """At most `per_sec` requests per second (registers publish no hard limit for some endpoints; stay polite)."""

    def __init__(self, per_sec: float):
        self.gap = 1.0 / per_sec
        self.last = 0.0

    def wait(self) -> None:
        delay = self.last + self.gap - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self.last = time.monotonic()


def missing_key(name: str, market: str) -> bool:
    """True (and a clear note) when the market's key is not set; jobs then skip instead of failing."""
    if get_key(name):
        return False
    print(f"{market}: skipped, no {name}. Set it on Settings > Data sources & API keys (/settings/data-sources) "
          f"or in .env. The key is free; see the help link on that page.")
    return True


def source_id(conn, key: str) -> str:
    row = conn.execute("select id from sources where key = %s", (key,)).fetchone()
    if not row:
        raise RuntimeError(f"source {key} missing: run the migrations (0045_markets.sql)")
    return row["id"]


# ---------------------------------------------------------------- identifiers

_ISIN_CHARS = {c: str(i) for i, c in enumerate("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ")}


def isin_check_digit(body11: str) -> str:
    """ISO 6166 check digit for the first 11 characters (letters to numbers, then Luhn)."""
    digits = "".join(_ISIN_CHARS[c] for c in body11.upper())
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d)
        if i % 2 == 0:
            n *= 2
            n = n - 9 if n > 9 else n
        total += n
    return str((10 - total % 10) % 10)


def kr_common_isin(stock_code: str) -> str | None:
    """Korean ordinary shares: KR7 + 6-digit stock code + '00' + check digit (KRX numbering of common stock)."""
    if not re.fullmatch(r"\d{6}", stock_code or ""):
        return None
    body = f"KR7{stock_code}00"
    return body + isin_check_digit(body)


def valid_isin(isin: str) -> bool:
    return bool(re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", isin or "")) and isin_check_digit(isin[:11]) == isin[11]


def gleif_lei(http: httpx.Client, *, registered_as: str | None = None, country: str | None = None,
              name: str | None = None) -> str | None:
    """LEI of an issuer from GLEIF: first by its national registration number (exact), then by legal name in its
    country (only when exactly one active entity matches). GLEIF data is CC0."""
    queries = []
    if registered_as:
        q = {"filter[entity.registeredAs]": registered_as, "page[size]": 5}
        if country:
            q["filter[entity.legalAddress.country]"] = country
        queries.append(q)
    if name and country:
        queries.append({"filter[entity.legalName]": name, "filter[entity.legalAddress.country]": country,
                        "filter[entity.status]": "ACTIVE", "page[size]": 5})
    for q in queries:
        try:
            r = http.get(GLEIF, params=q)
            r.raise_for_status()
        except httpx.HTTPError as e:
            print(f"    GLEIF lookup failed ({e.__class__.__name__})")
            return None
        data = r.json().get("data") or []
        if len(data) == 1:
            return data[0]["id"]
        time.sleep(0.5)
    return None


def find_company(conn, scheme: str, value: str) -> str | None:
    row = conn.execute(
        """select ci.company_id from company_identifiers ci join companies c on c.id = ci.company_id
           where ci.scheme = %s and ci.value = %s and c.merged_into_id is null limit 1""", (scheme, value)).fetchone()
    return row["company_id"] if row else None


def add_identifier(conn, company_id: str, scheme: str, value: str | None, src: str | None,
                   mic: str | None = None) -> None:
    if not value:
        return
    exists = conn.execute(
        "select 1 from company_identifiers where company_id = %s and scheme = %s and value = %s",
        (company_id, scheme, value)).fetchone()
    if not exists:
        conn.execute(
            """insert into company_identifiers (company_id, scheme, value, mic, is_primary, source_id)
               values (%s, %s, %s, %s, false, %s)""", (company_id, scheme, value, mic, src))


def _slug(name: str) -> str:
    from app.slug_alias import company_slug
    return company_slug(name) or "company"


@dataclass
class Issuer:
    """What a register tells us about a filer."""
    name: str
    country: str                    # ISO alpha-2
    scheme: str                     # the register's identifier scheme
    code: str                       # the register's identifier
    lei: str | None = None
    isin: str | None = None
    ticker: str | None = None
    mic: str | None = None
    extra: tuple[tuple[str, str], ...] = ()   # further (scheme, value) pairs, e.g. corporate numbers
    fiscal_year_end_mmdd: str | None = None


def upsert_issuer(conn, issuer: Issuer, src: str) -> str:
    """One company per issuer: found by the register code, then by LEI, then by ISIN; else created.

    With an LEI the company record follows GLEIF (app.ingest_esef.upsert_company), so an issuer that also files
    elsewhere (e.g. a Japanese ADR filer at the SEC) is merged by its LEI instead of duplicated."""
    cid = find_company(conn, issuer.scheme, issuer.code)
    if not cid and issuer.lei:
        row = conn.execute("select id from companies where lei = %s and merged_into_id is null", (issuer.lei,)).fetchone()
        cid = row["id"] if row else None
        if not cid:
            from app.ingest_esef import upsert_company  # GLEIF record: legal name, country, address
            cid = upsert_company(conn, issuer.lei)
    if not cid and issuer.isin:
        cid = find_company(conn, "isin", issuer.isin)
    if not cid:
        slug = _slug(issuer.name)
        if conn.execute("select 1 from companies where slug = %s", (slug,)).fetchone():
            slug = f"{slug[:66]}-{issuer.country.lower()}-{re.sub(r'[^a-z0-9]', '', issuer.code.lower())[:10]}"
        cid = conn.execute(
            """insert into companies (slug, name, legal_name, country_code, lei, fiscal_year_end_mmdd)
               values (%s, %s, %s, (select alpha_2 from countries where alpha_2 = %s), %s, %s) returning id""",
            (slug, issuer.name, issuer.name, issuer.country, issuer.lei, issuer.fiscal_year_end_mmdd)).fetchone()["id"]
    elif issuer.fiscal_year_end_mmdd:
        conn.execute("update companies set fiscal_year_end_mmdd = coalesce(fiscal_year_end_mmdd, %s) where id = %s",
                     (issuer.fiscal_year_end_mmdd, cid))
    add_identifier(conn, cid, issuer.scheme, issuer.code, src)
    add_identifier(conn, cid, "isin", issuer.isin if valid_isin(issuer.isin or "") else None, src)
    if issuer.ticker and issuer.mic:
        add_identifier(conn, cid, "ticker", issuer.ticker, src, mic=issuer.mic)
    for scheme, value in issuer.extra:
        add_identifier(conn, cid, scheme, value, src)
    return cid


# ---------------------------------------------------------------- filings and values

def filing_type_id(conn, code: str = "AR") -> str | None:
    row = conn.execute("select id from filing_types where code = %s", (code,)).fetchone()
    return row["id"] if row else None


def upsert_filing(conn, *, company_id: str, src: str, source_filing_id: str, url: str, title: str,
                  released_at: datetime, fiscal_year: int | None, period_end: date | None, form: str | None,
                  language: str | None, type_code: str = "AR", precision: str = "minute") -> str:
    row = conn.execute(
        """insert into filings (company_id, source_id, source_filing_id, source_form, source_url, filing_type_id,
                                type_confidence, type_method, title, language_code, released_at, released_at_precision,
                                fiscal_year, fiscal_period, period_end, status, ingest_mode)
           values (%s, %s, %s, %s, %s, %s, 1.0, 'crosswalk', %s,
                   (select code from languages where code = %s), %s, %s, %s, 'FY', %s, 'extracting', 'backfill')
           on conflict (source_id, source_filing_id) do update
             set source_url = excluded.source_url, title = excluded.title, period_end = excluded.period_end,
                 fiscal_year = excluded.fiscal_year, updated_at = now()
           returning id""",
        (company_id, src, source_filing_id, form, url, filing_type_id(conn, type_code), title, language,
         released_at, precision, fiscal_year, period_end)).fetchone()
    return row["id"]


@dataclass
class Value:
    code: str                 # line_item_definitions.code
    fiscal_year: int
    period_end: date
    value: float
    currency: str
    standard: str             # us_gaap | ifrs | local_gaap | other
    concept: str              # the register's element / account id, kept in the mapping note of the run
    consolidated: bool = True
    period_start: date | None = None


def store_values(conn, *, company_id: str, filing_id: str, values: list[Value], known_from: datetime,
                 own_fiscal_year: int | None) -> int:
    """Insert values with known_from = publication date. Rules:
    - a value from the filing's own fiscal year replaces an older value of the same register source (restatement);
    - comparatives (prior years in a later report) only fill gaps, they never overwrite;
    - values of other sources (ESEF, SEC, PDF tables) are never touched: one source per value, the first one wins."""
    n = 0
    seen: set[tuple[str, int, bool]] = set()
    for v in values:
        key = (v.code, v.fiscal_year, v.consolidated)
        if key in seen:
            continue  # first mapping wins (callers order by priority)
        seen.add(key)
        consolidation = "consolidated" if v.consolidated else "standalone"
        cur = conn.execute(
            """select fv.id, fv.source_filing_id, s.key as src from financial_values fv
               join filings f on f.id = fv.source_filing_id join sources s on s.id = f.source_id
               where fv.company_id = %s and fv.line_item_code = %s and fv.fiscal_year = %s and fv.fiscal_period = 'FY'
                 and fv.consolidation = %s and fv.known_to is null""",
            (company_id, v.code, v.fiscal_year, consolidation)).fetchone()
        if cur:
            if cur["source_filing_id"] == filing_id or cur["src"] not in SOURCE_KEYS or v.fiscal_year != own_fiscal_year:
                continue
            conn.execute("update financial_values set known_to = %s where id = %s", (known_from, cur["id"]))
        conn.execute(
            """insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_start, period_end,
                                             value, currency, accounting_standard, consolidation, source_filing_id,
                                             method, mapping_version, known_from, is_restated, confidence)
               values (%s, %s, %s, 'FY', %s, %s, %s, %s, %s, %s, %s, 'xbrl', %s, %s, %s, 0.9)""",
            (company_id, v.code, v.fiscal_year, v.period_start, v.period_end, v.value, v.currency, v.standard,
             consolidation, filing_id, MAPPING_VERSION, known_from, bool(cur)))
        n += 1
    return n


def finish_filing(conn, filing_id: str, company_id: str, n_values: int, note: str) -> None:
    from app.financials.extract import run_qc
    run_qc(conn, company_id, SOURCE_KEYS)
    conn.execute("update filings set status = %s, status_detail = %s, updated_at = now() where id = %s",
                 ("completed" if n_values else "skipped", note, filing_id))


def coverage(conn) -> list[dict]:
    """Companies, filings and current values per market source (for `status` and the coverage report)."""
    return conn.execute(
        """select s.key, s.name, count(distinct f.company_id) as companies, count(distinct f.id) as filings,
                  (select count(*) from financial_values fv join filings f2 on f2.id = fv.source_filing_id
                    where f2.source_id = s.id and fv.known_to is null) as values,
                  (select count(*) from financial_values fv join filings f2 on f2.id = fv.source_filing_id
                    where f2.source_id = s.id and fv.known_to is null and fv.qc_status = 'flagged') as flagged,
                  max(f.released_at) as latest
           from sources s left join filings f on f.source_id = s.id
           where s.key = any(%s) group by s.id, s.key, s.name order by s.key""", (list(SOURCE_KEYS),)).fetchall()
