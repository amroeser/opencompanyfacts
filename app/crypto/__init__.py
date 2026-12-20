"""Crypto assets: the automatic top list and the daily closes (EOD), through a provider chain like the share prices.

Which coins: the CRYPTO_TOP_N (default 10) largest by market capitalisation at the provider, read on every run, never a
hand-kept list. Left out by rule, so that the list holds distinct assets:
  pegged      a stablecoin: price within 3 % of 1 USD and less than 3 % change over 30 days (USDT, USDC)
  derivative  a wrapped or staked copy of a larger tracked asset: price within 2 % of it and the same 30-day change
              within 2 points (stETH next to ETH, WBTC next to BTC)

Providers (CRYPTO_PROVIDERS, default "coinpaprika,coingecko"), each behind its own Gate (app/prices/gate.py: spacing,
Retry-After, backoff, circuit breaker; state shared with the share price providers in price_providers):
  coinpaprika  api.coinpaprika.com, free plan without a key: daily history of the last 365 days, about 20,000 calls a
               month, attribution "Data: CoinPaprika" required. robots.txt: none (404), so every path is allowed.
  coingecko    api.coingecko.com with a demo key (COINGECKO_API_KEY). Its robots.txt disallows /api/v3 for every
               robot, and app.robots_gate refuses the request until the operator of this instance records a decision
               in app/robots_exceptions.json. Off without a key.

Licence: provider prices are shown with their attribution and never exported (app/exports.py). Crypto trades every day:
its calendar is XCRY in app.market_calendar (every day a session, the close is the price at 00:00 UTC).
"""
from __future__ import annotations

import email.utils
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import httpx

from app.prices.gate import Gate
from app.prices.providers import ERROR, NOT_FOUND, OK, RATE_LIMITED, BaseProvider, Bar, Request, Result

MIC = "XCRY"
UA = "opencompanyfacts/0.1 (open-source research project)"
PAPRIKA = "https://api.coinpaprika.com/v1"
GECKO = "https://api.coingecko.com/api/v3"
FREE_HISTORY_DAYS = 364       # CoinPaprika free plan: daily history of the last year only
ATTRIBUTION = {"coinpaprika": "Data: CoinPaprika (coinpaprika.com)", "coingecko": "Data: CoinGecko (coingecko.com)"}
PEG_BAND, PEG_MOVE = 0.03, 3.0
COPY_BAND, COPY_MOVE = 0.02, 2.0


def env(name: str, default: str | None = None) -> str | None:
    from app.core.source_keys import get_key
    try:
        return get_key(name) or default
    except Exception:  # noqa: BLE001 - no registry entry (tests, old database): environment only
        from app.prices import env as plain
        return plain(name, default)


def top_n() -> int:
    try:
        return max(1, min(50, int(env("CRYPTO_TOP_N") or 10)))
    except ValueError:
        return 10


# ───────────────────────── the top list (pure) ─────────────────────────

@dataclass
class Coin:
    id: str
    symbol: str
    name: str
    rank: int
    price: float | None
    change_30d: float | None
    market_cap: float | None
    excluded: str | None = None
    tracked: bool = False


def parse_tickers(rows: list[dict]) -> list[Coin]:
    """CoinPaprika /v1/tickers -> coins with a rank, ascending. Pure."""
    out = []
    for r in rows or []:
        q = (r.get("quotes") or {}).get("USD") or {}
        if not r.get("id") or not r.get("rank"):
            continue
        out.append(Coin(r["id"], str(r.get("symbol") or "").upper(), r.get("name") or r["id"], int(r["rank"]),
                        _num(q.get("price")), _num(q.get("percent_change_30d")), _num(q.get("market_cap"))))
    return sorted(out, key=lambda c: c.rank)


def _num(v) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def pegged(c: Coin) -> bool:
    return c.price is not None and abs(c.price - 1.0) <= PEG_BAND and abs(c.change_30d or 0.0) < PEG_MOVE


def copy_of(c: Coin, kept: list[Coin]) -> Coin | None:
    """The larger tracked coin this one follows (same price and same 30-day change), else None."""
    if c.price is None:
        return None
    for k in kept:
        if k.price and abs(c.price / k.price - 1) <= COPY_BAND and abs((c.change_30d or 0) - (k.change_30d or 0)) <= COPY_MOVE:
            return k
    return None


def select(coins: list[Coin], n: int) -> list[Coin]:
    """Mark the n largest distinct assets as tracked and say why the others among them are left out. Pure; returns
    every coin looked at (tracked ones and the excluded ones ranked above the last tracked)."""
    kept: list[Coin] = []
    seen: list[Coin] = []
    for c in sorted(coins, key=lambda x: x.rank):
        if len(kept) >= n:
            break
        if pegged(c):
            c.excluded = "pegged"
        elif copy_of(c, kept):
            c.excluded = "derivative"
        else:
            c.tracked = True
            kept.append(c)
        seen.append(c)
    return seen


# ───────────────────────── providers ─────────────────────────

def _retry_after(r: httpx.Response) -> float | None:
    v = r.headers.get("retry-after")
    if not v:
        return None
    try:
        return float(v)
    except ValueError:
        when = email.utils.parsedate_to_datetime(v)
        return max(0.0, (when - datetime.now(UTC)).total_seconds()) if when else None


def _status(r: httpx.Response) -> Result | None:
    if r.status_code == 429:
        return Result(RATE_LIMITED, message="HTTP 429", retry_after=_retry_after(r))
    if r.status_code == 404:
        return Result(NOT_FOUND, message="HTTP 404")
    if r.status_code >= 400:
        return Result(ERROR, message=f"HTTP {r.status_code}: {r.text[:200]}")
    return None


def paprika_bars(rows: list[dict], today: date) -> list[Bar]:
    """CoinPaprika daily history -> bars. A price stamped 00:00 UTC of day D is the close of day D-1; days not yet
    closed are left out. Pure."""
    out: dict[date, Bar] = {}
    for r in rows or []:
        ts, price = r.get("timestamp"), _num(r.get("price"))
        if not ts or price is None or price <= 0:
            continue
        t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if (t.hour, t.minute) != (0, 0):
            continue                         # only the midnight snapshot is a close
        d = t.date() - timedelta(days=1)
        if d >= today:
            continue
        vol = _num(r.get("volume_24h"))
        out[d] = Bar(d, None, None, None, price, price, int(vol) if vol is not None else None)
    return [out[d] for d in sorted(out)]


class CoinPaprika(BaseProvider):
    name = "coinpaprika"
    default_min_interval = 1.5           # well inside the free plan's limits

    def enabled(self) -> bool:
        return self.name in configured()

    def _fetch_once(self, req: Request) -> Result:
        today = datetime.now(UTC).date()
        start = max(req.since, today - timedelta(days=FREE_HISTORY_DAYS)) + timedelta(days=1)  # close of D = 00:00 of D+1
        r = httpx.get(f"{PAPRIKA}/tickers/{req.symbol}/historical", params={"start": start.isoformat(), "interval": "1d"},
                      headers={"User-Agent": UA}, timeout=30)
        bad = _status(r)
        if bad:
            return bad
        bars = paprika_bars(r.json(), today)
        return Result(OK, bars=bars, currency="USD") if bars else Result(NOT_FOUND, message="no closed day in the window")

    def tickers(self) -> list[dict]:
        """Every coin with rank and USD quote (one request of about 2 MB)."""
        why = self.gate.unavailable()
        if why:
            raise RuntimeError(why)
        self.gate.wait()
        r = httpx.get(f"{PAPRIKA}/tickers", params={"quotes": "USD"}, headers={"User-Agent": UA}, timeout=60)
        bad = _status(r)
        if bad:
            self.gate.failure(bad.status, bad.retry_after, bad.message)
            raise RuntimeError(bad.message)
        self.gate.success()
        return r.json()


def gecko_bars(body: dict, today: date) -> list[Bar]:
    """CoinGecko market_chart (prices [[ms, price]], total_volumes) -> bars of closed UTC days. Pure."""
    vols = {int(ms): v for ms, v in (body or {}).get("total_volumes") or []}
    out: dict[date, Bar] = {}
    for ms, price in (body or {}).get("prices") or []:
        t = datetime.fromtimestamp(ms / 1000, UTC)
        if (t.hour, t.minute) != (0, 0) or not price:
            continue
        d = t.date() - timedelta(days=1)
        if d >= today:
            continue
        v = vols.get(int(ms))
        out[d] = Bar(d, None, None, None, float(price), float(price), int(v) if v is not None else None)
    return [out[d] for d in sorted(out)]


class CoinGecko(BaseProvider):
    name = "coingecko"
    default_min_interval = 2.5           # demo plan: about 30 calls a minute

    def enabled(self) -> bool:
        return self.name in configured() and bool(env("COINGECKO_API_KEY"))

    def can_serve(self, req: Request) -> bool:
        return bool(req.ticker)          # the CoinGecko id, from crypto_assets.provider_ids

    def _fetch_once(self, req: Request) -> Result:
        today = datetime.now(UTC).date()
        days = max(2, min(365, (today - req.since).days + 2))
        r = httpx.get(f"{GECKO}/coins/{req.ticker}/market_chart", params={"vs_currency": "usd", "days": days, "interval": "daily"},
                      headers={"User-Agent": UA, "x-cg-demo-api-key": env("COINGECKO_API_KEY") or ""}, timeout=30)
        bad = _status(r)
        if bad:
            return bad
        bars = [b for b in gecko_bars(r.json(), today) if b.date >= req.since]
        return Result(OK, bars=bars, currency="USD", provider_symbol=req.ticker) if bars else Result(NOT_FOUND, message="no closed day")


def gecko_id(coin_id: str, name: str) -> str:
    """CoinGecko id guessed from the name ("Bitcoin" -> "bitcoin", "BNB" -> "bnb"); kept in provider_ids. Pure."""
    import re
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or coin_id.split("-", 1)[-1]


KNOWN = {"coinpaprika": CoinPaprika, "coingecko": CoinGecko}


def configured() -> list[str]:
    raw = env("CRYPTO_PROVIDERS") or "coinpaprika,coingecko"
    out: list[str] = []
    for n in (p.strip().lower() for p in raw.split(",")):
        if n in KNOWN and n not in out:
            out.append(n)
    return out


def chain(gates: dict[str, Gate] | None = None) -> list[BaseProvider]:
    out = []
    for n in configured():
        p = KNOWN[n](gates.get(n) if gates else None)
        if p.enabled():
            out.append(p)
    return out


def fetch(providers: list[BaseProvider], req: Request) -> Result:
    """First provider that answers ok; a not_found or error moves on to the next. The last answer when none has bars."""
    last = Result(ERROR, message="no crypto provider enabled")
    for p in providers:
        res = p.fetch(req)
        if res.status == OK and res.bars:
            return res
        last = res if res.attempted or last.status == ERROR else last
    return last
