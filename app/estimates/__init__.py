"""Analyst estimates from a licensed provider the operator brings: consensus, ratings, price targets.

Open Company Facts has no open source for analyst consensus. An instance whose operator holds a licence (for example a
university with LSEG Workspace or FactSet, or an API plan at Financial Modeling Prep or Finnhub) can connect it on
Settings > Data sources & API keys. Nothing is fetched until a provider is chosen there (ESTIMATES_PROVIDER).

Licence rules, enforced here and in the API:
  - results are cached in `estimates_cache` only (provider, fetched_at, TTL); the table is excluded from the bulk
    export and from the CI fixture
  - every response names the provider: "Source: <provider>, licensed to this instance"
  - licensed values reach the AI layer only when the operator enables ESTIMATES_ALLOW_AI (default off),
    see `for_ai()`; MCP tools always return them with the attribution
  - nothing is ever redistributed

    from app.estimates import get_estimates
    result = get_estimates(company_id)          # None when no provider is configured
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta

from app.core.source_keys import get_key
from app.db import connect
from app.i18n import tl

log = logging.getLogger(__name__)

PROVIDER_LABELS = {
    "lseg": "LSEG Data (Workspace / Data Platform)",
    "factset": "FactSet Estimates",
    "fmp": "Financial Modeling Prep",
    "finnhub": "Finnhub",
    "fake": "Fake provider (tests only)",
}
DEFAULT_TTL_HOURS = 24


class EstimatesUnavailable(Exception):
    """No provider configured, missing credentials, or the provider has no data for this instrument."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class Instrument:
    """What a provider needs to find the security: our identifiers, mapped per provider."""
    company_id: str
    name: str
    country: str | None
    ticker: str | None = None
    mic: str | None = None
    isin: str | None = None
    lei: str | None = None


@dataclass
class Consensus:
    metric: str                     # eps, revenue, ebitda, ebit, net_income, dps
    fiscal_period: str              # e.g. "FY2026"
    period_end: str | None
    mean: float | None
    median: float | None
    high: float | None
    low: float | None
    n: int | None
    currency: str | None
    as_of: str | None


@dataclass
class Ratings:
    strong_buy: int | None
    buy: int | None
    hold: int | None
    sell: int | None
    strong_sell: int | None
    mean: float | None              # 1 = strong buy ... 5 = strong sell (normalised across providers)
    label: str | None
    as_of: str | None


@dataclass
class PriceTarget:
    mean: float | None
    median: float | None
    high: float | None
    low: float | None
    n: int | None
    currency: str | None
    as_of: str | None


@dataclass
class EstimatesResult:
    provider: str
    instrument: str                 # the symbol the provider was queried with
    consensus: list[Consensus] = field(default_factory=list)
    ratings: Ratings | None = None
    price_target: PriceTarget | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def provider_name() -> str | None:
    p = (get_key("ESTIMATES_PROVIDER") or "").strip().lower()
    return p or None


def attribution(provider: str) -> str:
    name = PROVIDER_LABELS.get(provider, provider)
    return tl(f"Source: {name}, licensed to this instance. Not redistributed.",
              f"Quelle: {name}, für diese Instanz lizenziert. Keine Weitergabe.")


def ttl_hours() -> float:
    try:
        return float(get_key("ESTIMATES_CACHE_HOURS") or DEFAULT_TTL_HOURS)
    except ValueError:
        return DEFAULT_TTL_HOURS


def allowed_in_ai() -> bool:
    """Operator switch "allow licensed data in AI prompts" (ESTIMATES_ALLOW_AI); default off."""
    return (get_key("ESTIMATES_ALLOW_AI") or "").strip().lower() in ("1", "true", "yes", "on")


def instrument(conn, company_id: str) -> Instrument:
    from app.prices import pick_listing
    c = conn.execute("select id::text, name, country_code, lei from companies where id = %s", (company_id,)).fetchone()
    ids = conn.execute(
        """select scheme, value, mic, is_primary from company_identifiers
           where company_id = %s and scheme in ('ticker', 'isin') and valid_to is null
           order by is_primary desc nulls last""",
        (company_id,)).fetchall()
    listings = [{"ticker": r["value"], "mic": r["mic"], "is_primary": r["is_primary"]} for r in ids if r["scheme"] == "ticker"]
    best = pick_listing(listings, c["country_code"]) if listings else None
    isin = next((r["value"] for r in ids if r["scheme"] == "isin"), None)
    return Instrument(company_id=c["id"], name=c["name"], country=c["country_code"],
                      ticker=best["ticker"] if best else None, mic=best["mic"] if best else None, isin=isin,
                      lei=c["lei"])


def _cached(conn, company_id: str, provider: str) -> dict | None:
    row = conn.execute(
        "select payload, fetched_at from estimates_cache where company_id = %s and provider = %s",
        (company_id, provider)).fetchone()
    if row and row["fetched_at"] > datetime.now(UTC) - timedelta(hours=ttl_hours()):
        return {**row["payload"], "fetched_at": row["fetched_at"].isoformat(), "cached": True}
    return None


def _store(conn, company_id: str, provider: str, payload: dict) -> datetime:
    row = conn.execute(
        """insert into estimates_cache (company_id, provider, payload, fetched_at) values (%s, %s, %s, now())
           on conflict (company_id, provider) do update set payload = excluded.payload, fetched_at = excluded.fetched_at
           returning fetched_at""", (company_id, provider, json.dumps(payload))).fetchone()
    conn.commit()
    return row["fetched_at"]


def get_estimates(company_id: str, refresh: bool = False) -> dict:
    """Estimates for one company from the configured provider, via the cache. Raises EstimatesUnavailable."""
    from app.estimates.providers import get_provider
    provider = provider_name()
    if not provider:
        raise EstimatesUnavailable("no_provider", tl("No estimates provider configured", "Kein Anbieter für Analystenschätzungen eingerichtet"))
    impl = get_provider(provider)
    with connect() as conn:
        if not refresh:
            hit = _cached(conn, company_id, provider)
            if hit:
                return hit
        inst = instrument(conn, company_id)
        result = impl.fetch(inst)
        payload = result.to_dict()
        fetched = _store(conn, company_id, provider, payload)
    return {**payload, "fetched_at": fetched.isoformat(), "cached": False}


def for_ai(company_id: str) -> dict | None:
    """Licensed estimates for an AI prompt, or None unless the operator allowed it (ESTIMATES_ALLOW_AI)."""
    if not allowed_in_ai():
        return None
    try:
        d = get_estimates(company_id)
    except EstimatesUnavailable:
        return None
    return {**d, "attribution": attribution(d["provider"])}
