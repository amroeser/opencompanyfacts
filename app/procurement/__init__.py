"""Public procurement per company: awarded US federal contracts and EU contract award notices, linked to companies.

    python -m app.procurement                          # weekly job: new awards of both sources, then backfill, then matching
    python -m app.procurement --source ted --max-minutes 20
    python -m app.procurement --since 2024-01-01       # backfill floor for this run (default PROCUREMENT_SINCE, else 2025-01-01)
    python -m app.procurement --match-only             # link suppliers again (after new companies), no download
    python -m app.procurement status

Sources and terms (checked 2026-12-13)
- USAspending API (https://api.usaspending.gov/api/v2, U.S. Department of the Treasury): prime contract awards (award types
  A-D) with recipient UEI, awarding agency, NAICS/PSC and the amount obligated so far; recipient profiles name the parent
  (UEI, name). US government work, public domain; no key. api.usaspending.gov has no robots.txt (404); the API is
  documented for programs. We send at most one request per PROCUREMENT_DELAY_S seconds (default 1) and back off on 429.
  Only awards of at least PROCUREMENT_US_MIN_AMOUNT USD (default 1,000,000) are read: smaller awards are almost never
  made to listed companies' parents, and the search API pages 100 awards at a time.
- TED API v3 (https://api.ted.europa.eu/v3/notices/search, Publications Office of the European Union): contract award
  notices (eForms types can-standard, can-social, can-desg, can-tran) with winners, their country and registration
  numbers, the notice value and CPV codes. Reuse is authorised provided the source is acknowledged (Commission Decision
  2011/833/EU; TED legal notice); anonymous search needs no key. api.ted.europa.eu has no robots.txt (404); ted.europa.eu
  is only linked (notice pages), never read. Winners are only in eForms notices (from 25 October 2023): older notices are
  not read. Same pacing as above.
- GLEIF API (api.gleif.org, CC0 1.0): the LEI of an EU winner by its exact legal name and country, and its ultimate parent.
- SAM.gov Entity API (api.sam.gov): optional, off unless SAM_GOV_API_KEY is set; asks for the ultimate parent of a US
  recipient whose USAspending profile names several parents.

Attribution (app/procurement/match.py): a supplier is linked only by an unambiguous key: its LEI, the single parent the
source names, a normalised name that exactly one company in the same country carries, or a GLEIF parent that is a company.
Several candidates, a name only found in another country, or a name that merely starts with a company's name: not linked,
listed for review (GET /v1/procurement/review). Amounts are the source's: US obligated amount of the award so far, EU
notice value (only for a single winner; several winners: the value is not split).
"""
from __future__ import annotations

import os
import random
import time
from datetime import date

import httpx

SOURCES = ("usaspending", "ted")
LICENCES = {  # (English, German), resolved per request with app.i18n.pick
    "usaspending": ("USAspending.gov (U.S. Department of the Treasury), US public domain",
                    "USAspending.gov (US-Finanzministerium), gemeinfrei (US-Regierung)"),
    "ted": ("TED - Tenders Electronic Daily, Publications Office of the European Union; reuse with acknowledgement of the source",
            "TED - Tenders Electronic Daily, Amt für Veröffentlichungen der EU; Weiterverwendung mit Quellenangabe"),
}
SOURCE_NAMES = {"usaspending": "USAspending", "ted": "TED"}
TED_EFORMS_FROM = date(2023, 10, 25)  # winners are published in the search API only for eForms notices
DEFAULT_SINCE = date(2025, 1, 1)  # TED alone is about 50 MB of awards per month: a longer history is a setting


def env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return default


def since_default() -> date:
    try:
        return date.fromisoformat(os.environ.get("PROCUREMENT_SINCE") or DEFAULT_SINCE.isoformat())
    except ValueError:
        return DEFAULT_SINCE


def user_agent() -> str:
    from app.core.source_keys import get_key
    contact = get_key("SEC_USER_AGENT")  # the operator's declared contact, reused for all public sources
    return f"opencompanyfacts/0.1 ({contact})" if contact else "opencompanyfacts/0.1 (self-hosted research instance)"


class Paced:
    """One httpx client with a pause between requests and a few retries on 429 and 5xx (Retry-After honoured)."""

    RETRY = (429, 500, 502, 503, 504)

    def __init__(self, client: httpx.Client, delay_s: float | None = None, tries: int = 4, sleep=time.sleep):
        self.client, self.tries, self.sleep = client, tries, sleep
        self.delay_s = env_float("PROCUREMENT_DELAY_S", 1.0) if delay_s is None else delay_s
        self._last = 0.0
        self.requests = 0

    def request(self, method: str, url: str, **kw) -> httpx.Response:
        for attempt in range(self.tries):
            wait = self.delay_s - (time.monotonic() - self._last)
            if wait > 0:
                self.sleep(wait)
            self._last = time.monotonic()
            self.requests += 1
            try:
                r = self.client.request(method, url, **kw)
            except httpx.TransportError:
                if attempt == self.tries - 1:
                    raise
                self.sleep(2 ** attempt * 5)
                continue
            if r.status_code in self.RETRY and attempt < self.tries - 1:
                ra = r.headers.get("retry-after", "")
                self.sleep(min(float(ra), 300.0) if ra.replace(".", "", 1).isdigit() else 2 ** attempt * 5 + random.random())
                continue
            r.raise_for_status()
            return r
        raise RuntimeError("unreachable")

    def get(self, url: str, **kw) -> httpx.Response:
        return self.request("GET", url, **kw)

    def post(self, url: str, **kw) -> httpx.Response:
        return self.request("POST", url, **kw)


def client(timeout: float = 90.0) -> httpx.Client:
    return httpx.Client(timeout=timeout, headers={"User-Agent": user_agent(), "Accept": "application/json"}, follow_redirects=True)


def iso2_map(conn) -> dict[str, str]:
    """ISO 3166 alpha-3 -> alpha-2 from the countries table (both sources write alpha-3)."""
    return {r["alpha_3"].upper(): r["alpha_2"].upper() for r in conn.execute("select alpha_2, alpha_3 from countries").fetchall()}


def get_state(conn, source: str) -> dict:
    row = conn.execute("select * from procurement_state where source = %s", (source,)).fetchone()
    return dict(row) if row else {"source": source, "covered_from": None, "covered_to": None, "stats": {}}


def save_state(conn, source: str, **kw) -> None:
    cols = ("covered_from", "covered_to", "last_run_at", "last_error", "stats")
    vals = {c: kw.get(c) for c in cols if c in kw}
    if "stats" in vals:
        from psycopg.types.json import Jsonb
        vals["stats"] = Jsonb(vals["stats"])
    conn.execute("insert into procurement_state (source) values (%s) on conflict do nothing", (source,))
    if vals:
        sets = ", ".join(f"{c} = %({c})s" for c in vals)
        conn.execute(f"update procurement_state set {sets}, updated_at = now() where source = %(source)s", {**vals, "source": source})
    conn.commit()
