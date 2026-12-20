"""Price providers behind one protocol, with an explicit outcome per symbol.

A provider answers one request (symbol, first date) with a Result whose status is
  ok            bars (and the quote currency when asked for)
  not_found     the provider says it has no such symbol, or no rows for it in the window
  rate_limited  the provider throttled the request (HTTP 429, Yahoo's rate-limit error); try again later
  error         anything else: network, malformed answer, credentials; try again later
Only not_found is evidence that a symbol has no prices; app.prices never marks a symbol as without data on a rate
limit or an error. Each provider sends its requests through its Gate (app/prices/gate.py): minimum spacing,
Retry-After, jittered backoff, circuit breaker.

Configured order: PRICES_PROVIDERS=yfinance,twelvedata (a provider without its key or opt-in is left out). The
former PRICES_PROVIDER=yfinance still works and means "yfinance, then Twelve Data when its key is set".
"""
from __future__ import annotations

import csv
import email.utils
import io
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Protocol

import httpx

from app.core.source_keys import get_key
from app.prices.gate import Gate

OK, NOT_FOUND, RATE_LIMITED, ERROR = "ok", "not_found", "rate_limited", "error"
CANNOT_SERVE, UNAVAILABLE = "cannot_serve", "unavailable"   # why a provider was not asked


def quote_currency(code: str | None) -> str | None:
    """The quote currency as the provider gives it, minor units kept: London quotes in pence come as 'GBp', and upper-
    casing them to 'GBP' makes every price, market value and multiple a hundred times too large. Pure."""
    from app.analysis.prices import MINOR_UNITS
    code = (code or "").strip()
    if not code:
        return None
    return code if code in MINOR_UNITS else code.upper()[:3]


@dataclass
class Bar:
    date: date
    open: float | None
    high: float | None
    low: float | None
    close: float
    adj_close: float | None
    volume: int | None


@dataclass
class Request:
    symbol: str                   # Yahoo-style symbol, our canonical one (app.prices.yahoo_symbol)
    since: date                   # first date asked for
    ticker: str | None = None     # our ticker and the listing's MIC, for providers with their own symbology
    mic: str | None = None
    need_currency: bool = True    # False when the quote currency is already known


@dataclass
class Result:
    status: str                                   # ok | not_found | rate_limited | error
    bars: list[Bar] = field(default_factory=list)
    currency: str | None = None
    dividends: list[tuple[date, float]] = field(default_factory=list)
    message: str | None = None
    retry_after: float | None = None              # seconds, when the provider said so
    skipped: str | None = None                    # set when the provider was not asked: cannot_serve | unavailable
    provider: str | None = None
    provider_symbol: str | None = None
    attempts: list = field(default_factory=list, repr=False)   # set by app.prices: every provider answer for the symbol
    reloaded: bool = False                                      # full history loaded again after a re-adjustment
    incremental: bool = False                                   # only the days since the last stored bar

    @property
    def attempted(self) -> bool:
        return self.skipped is None


class Provider(Protocol):
    name: str
    gate: Gate

    def enabled(self) -> bool: ...

    def can_serve(self, req: Request) -> bool: ...

    def fetch(self, req: Request) -> Result: ...


def configured_names() -> list[str]:
    """Provider names in order of preference (PRICES_PROVIDERS, else the former PRICES_PROVIDER + Twelve Data)."""
    raw = (get_key("PRICES_PROVIDERS") or "").strip()
    if raw:
        names = [n.strip().lower() for n in raw.split(",") if n.strip()]
    else:
        legacy = (get_key("PRICES_PROVIDER") or "").strip().lower()
        names = [legacy] if legacy in KNOWN else []
        names.append("twelvedata")     # as before: used when TWELVEDATA_API_KEY is set
    out: list[str] = []
    for n in names:
        if n in KNOWN and n not in out:
            out.append(n)
    return out


class BaseProvider:
    name = ""
    default_min_interval = 1.0
    default_max_requests: int | None = None
    attempts = 2                     # per symbol and run; the gate spaces them

    def __init__(self, gate: Gate | None = None) -> None:
        self.gate = gate or Gate.from_env(self.name, self.default_min_interval, self.default_max_requests)

    def enabled(self) -> bool:
        return self.name in configured_names()

    def can_serve(self, req: Request) -> bool:
        return bool(req.symbol)

    def _fetch_once(self, req: Request) -> Result:  # pragma: no cover - each provider has its own
        raise NotImplementedError

    def fetch(self, req: Request) -> Result:
        if not self.can_serve(req):
            return Result(ERROR, message=f"{self.name} does not serve {req.symbol}", skipped=CANNOT_SERVE, provider=self.name)
        last: Result | None = None
        for _ in range(max(1, self.attempts)):
            why = self.gate.unavailable()
            if why:
                return last or Result(ERROR, message=why, skipped=UNAVAILABLE, provider=self.name)
            self.gate.wait()
            try:
                res = self._fetch_once(req)
            except Exception as e:  # a network or parsing failure must not end the run
                res = Result(ERROR, message=f"{type(e).__name__}: {e}"[:300])
            res.provider = self.name
            res.provider_symbol = res.provider_symbol or req.symbol
            if res.skipped:                       # the provider answered that its plan does not cover the symbol
                self.gate.success()
                return res
            if res.status in (OK, NOT_FOUND):    # the provider answered
                self.gate.success()
                return res
            self.gate.failure(res.status, res.retry_after, res.message)
            last = res
        return last  # type: ignore[return-value]

    def daily(self, symbols: list[str], since: date) -> dict[str, tuple[list[Bar], str | None]]:
        """Former interface: symbol -> (bars ascending, currency) for the symbols with data."""
        out = {}
        for s in symbols:
            r = self.fetch(Request(s, since))
            if r.status == OK and r.bars:
                out[s] = (r.bars, r.currency)
        return out


class ManualProvider:
    """User-supplied CSV `date,close[,volume]` — parse only; nothing is fetched or stored server-side."""
    name = "manual"

    def enabled(self) -> bool:
        return True

    @staticmethod
    def parse(text: str) -> list[Bar]:
        out = []
        for row in csv.reader(io.StringIO(text.strip())):
            if not row or not row[0][:4].isdigit():
                continue  # header or blank
            try:
                d = date.fromisoformat(row[0].strip()[:10])
                close = float(row[1].replace(",", ""))
            except (ValueError, IndexError):
                continue
            vol = int(float(row[2])) if len(row) > 2 and row[2].strip() else None
            out.append(Bar(d, None, None, None, close, close, vol))
        return sorted(out, key=lambda b: b.date)

    def daily(self, symbols, since):
        return {}


def classify_yahoo_error(e: Exception) -> Result:
    """yfinance exception -> outcome. Its rate-limit error is a throttle; its "ticker missing" family (no time zone, no
    price data: "possibly delisted") is a not_found; everything else is an error. Matched by class name so the
    classification needs no yfinance import. Pure."""
    names = {c.__name__ for c in type(e).__mro__}
    msg = f"{type(e).__name__}: {e}"[:300]
    if "YFRateLimitError" in names or "Too Many Requests" in str(e):
        return Result(RATE_LIMITED, message=msg)
    if "YFTickerMissingError" in names:
        return Result(NOT_FOUND, message=msg)
    return Result(ERROR, message=msg)


class YFinanceProvider(BaseProvider):
    """Yahoo Finance via yfinance (opt-in: PRICES_PROVIDERS contains yfinance, or PRICES_PROVIDER=yfinance). Personal/
    educational use only.

    One history request per symbol (as yf.download with threads=False did), so each symbol gets its own outcome. The
    same request returns the cash dividends per share by ex-date (actions=True); Yahoo adjusts them for later splits,
    like the adjusted close."""
    name = "yfinance"
    default_min_interval = 0.5

    def _history(self, symbol: str, since: date):
        """The one call of yfinance for prices (tests replace it). Errors are raised, not logged and swallowed."""
        import warnings

        import yfinance as yf
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")   # raise_errors is deprecated in favour of a process-wide switch
            return yf.Ticker(symbol).history(start=since.isoformat(), interval="1d", auto_adjust=False, actions=True,
                                             raise_errors=True)

    def _currency(self, symbol: str) -> str | None:
        import yfinance as yf
        return yf.Ticker(symbol).fast_info.get("currency")

    def _fetch_once(self, req: Request) -> Result:
        try:
            df = self._history(req.symbol, req.since)
        except Exception as e:
            return classify_yahoo_error(e)
        if df is None or "Close" not in getattr(df, "columns", ()):
            return Result(NOT_FOUND, message="no price rows")
        sub = df.dropna(subset=["Close"])
        bars = [Bar(idx.date() if hasattr(idx, "date") else idx, _f(r.get("Open")), _f(r.get("High")), _f(r.get("Low")),
                    float(r["Close"]), _f(r.get("Adj Close")), _i(r.get("Volume")))
                for idx, r in sub.iterrows()]
        if not bars:
            return Result(NOT_FOUND, message="no price rows in the window")
        cur = None
        if req.need_currency and not self.gate.unavailable():   # one light call; a failure only costs the currency
            self.gate.wait()
            try:
                cur = quote_currency(self._currency(req.symbol))
            except Exception as e:
                if classify_yahoo_error(e).status == RATE_LIMITED:
                    self.gate.failure(RATE_LIMITED, None, "currency look-up")
        return Result(OK, bars, cur, cash_dividends(sub))


def parse_retry_after(value: str | None, now: datetime | None = None) -> float | None:
    """Retry-After as seconds: a number, or an HTTP date. Pure."""
    if not value:
        return None
    value = value.strip()
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - (now or datetime.now(UTC))).total_seconds())


_TD_NOT_FOUND = re.compile(r"symbol|not found|no data is available", re.I)
_TD_PLAN = re.compile(r"\bplan\b|upgrade|pro or|enterprise|grow", re.I)


class TwelveDataProvider(BaseProvider):
    """Twelve Data time_series (only when TWELVEDATA_API_KEY is set). Symbols by our ticker and the listing's MIC
    (`mic_code`), not by Yahoo suffix; index levels are not asked for. The free plan allows 8 requests a minute and
    800 a day: spacing 8 s, at most 400 requests per run unless PRICES_MAX_REQUESTS_TWELVEDATA says otherwise."""
    name = "twelvedata"
    default_min_interval = 8.0
    default_max_requests = 400
    URL = "https://api.twelvedata.com/time_series"

    def __init__(self, gate: Gate | None = None, client: httpx.Client | None = None, key: str | None = None) -> None:
        super().__init__(gate)
        self._client = client
        self._key = key

    def key(self) -> str | None:
        return self._key or get_key("TWELVEDATA_API_KEY")

    def enabled(self) -> bool:
        return bool(self.key()) and self.name in configured_names()

    def can_serve(self, req: Request) -> bool:
        return bool(req.ticker and req.mic) and not req.symbol.startswith("^")

    def _fetch_once(self, req: Request) -> Result:
        # req.ticker is the exchange's local code (app.prices.provider_ticker: 0700 in Hong Kong, 005930 in Korea)
        params = {"symbol": (req.ticker or "").strip().upper(), "mic_code": req.mic, "interval": "1day",
                  "start_date": req.since.isoformat(), "outputsize": 5000, "apikey": self.key()}
        if self._client is not None:
            r = self._client.get(self.URL, params=params)
        else:
            with httpx.Client(timeout=30) as c:
                r = c.get(self.URL, params=params)
        sym = f"{params['symbol']}:{req.mic}"
        if r.status_code == 429:
            return Result(RATE_LIMITED, message="HTTP 429", retry_after=parse_retry_after(r.headers.get("Retry-After")), provider_symbol=sym)
        if r.status_code in (401, 403):
            try:
                msg = str((r.json() or {}).get("message") or "")[:200]
            except (ValueError, AttributeError):
                msg = ""
            if _TD_PLAN.search(msg):
                return Result(ERROR, message=f"HTTP {r.status_code}: {msg}", skipped=CANNOT_SERVE, provider_symbol=sym)
        if r.status_code != 200:
            return Result(ERROR, message=f"HTTP {r.status_code}", provider_symbol=sym)
        try:
            j = r.json()
        except ValueError:
            return Result(ERROR, message="malformed JSON", provider_symbol=sym)
        if not isinstance(j, dict):
            return Result(ERROR, message="invalid payload", provider_symbol=sym)
        if j.get("status") == "error":
            code, msg = j.get("code"), str(j.get("message") or "")[:200]
            if code == 429 or "credits" in msg.lower():
                return Result(RATE_LIMITED, message=msg, provider_symbol=sym)
            if code in (401, 403) and _TD_PLAN.search(msg):
                # an exchange outside the instance's plan: not a failure of the provider (no breaker), not evidence
                # that the symbol has no prices; the next provider of the chain is asked
                return Result(ERROR, message=f"{code}: {msg}", skipped=CANNOT_SERVE, provider_symbol=sym)
            if code in (400, 404) and _TD_NOT_FOUND.search(msg):
                return Result(NOT_FOUND, message=msg, provider_symbol=sym)
            return Result(ERROR, message=f"{code}: {msg}", provider_symbol=sym)
        vals = j.get("values")
        if not isinstance(vals, list):
            return Result(ERROR, message="invalid payload", provider_symbol=sym)
        bars = []
        for v in vals:
            try:
                bars.append(Bar(date.fromisoformat(str(v["datetime"])[:10]), _f(v.get("open")), _f(v.get("high")), _f(v.get("low")),
                                float(v["close"]), None, _i(v.get("volume"))))
            except (KeyError, TypeError, ValueError):
                continue
        if not bars:
            return Result(NOT_FOUND, message="no rows", provider_symbol=sym)
        return Result(OK, sorted(bars, key=lambda b: b.date), quote_currency((j.get("meta") or {}).get("currency")), provider_symbol=sym)


KNOWN: dict[str, type[BaseProvider]] = {"yfinance": YFinanceProvider, "twelvedata": TwelveDataProvider}


def provider_chain(names: list[str] | None = None) -> list[BaseProvider]:
    """The enabled providers in configured order."""
    out = []
    for n in names or configured_names():
        p = KNOWN[n]()
        if p.enabled():
            out.append(p)
    return out


def active_provider() -> BaseProvider | None:
    """The primary provider (first of the chain), or None when prices are off."""
    chain = provider_chain()
    return chain[0] if chain else None


def fetch_chain(providers: list, request_for: Callable[[object], Request],
                fallback_on: frozenset[str] = frozenset({NOT_FOUND, RATE_LIMITED, ERROR})) -> tuple[Result, list[Result]]:
    """Ask the providers in order until one has the symbol.

    Like a cascade of quote providers: ok wins at once; not_found only when every provider that could serve the
    symbol was asked and said so; rate_limited when nobody had it and one throttled; else the last error. A provider
    that cannot serve the symbol is skipped without counting; one that is paused (breaker, budget) makes a
    not_found inconclusive. `fallback_on`: the outcomes after which the next provider is asked (app.prices keeps an
    established symbol with its provider on a passing error). Returns (result, every attempt)."""
    attempts: list[Result] = []
    stopped = False
    for p in providers:
        if attempts and attempts[-1].attempted and attempts[-1].status not in fallback_on:
            stopped = True
            break
        res = p.fetch(request_for(p))
        attempts.append(res)
        if res.status == OK:
            return res, attempts
    asked = [a for a in attempts if a.attempted]
    if not asked:
        why = "; ".join(a.message or "" for a in attempts if a.skipped == UNAVAILABLE) or "no provider serves this symbol"
        return Result(ERROR, message=why, skipped=UNAVAILABLE if any(a.skipped == UNAVAILABLE for a in attempts) else CANNOT_SERVE), attempts
    inconclusive = stopped or any(a.skipped == UNAVAILABLE for a in attempts)
    if all(a.status == NOT_FOUND for a in asked) and not inconclusive:
        return asked[-1], attempts
    if any(a.status == RATE_LIMITED for a in asked):
        return next(a for a in reversed(asked) if a.status == RATE_LIMITED), attempts
    errors = [a for a in asked if a.status == ERROR]
    if errors:
        return errors[-1], attempts
    last = asked[-1]
    return Result(ERROR, message=f"not found at {last.provider}, other providers not asked", provider=last.provider), attempts


def cash_dividends(frame) -> list[tuple[date, float]]:
    """(ex_date, amount per share) for the rows of a yfinance frame whose "Dividends" column is positive."""
    if frame is None or "Dividends" not in getattr(frame, "columns", ()):
        return []
    out = []
    for idx, v in frame["Dividends"].items():
        x = _f(v)
        if x is not None and x > 0:
            out.append((idx.date() if hasattr(idx, "date") else idx, x))
    return out


def _f(v):
    try:
        x = float(v)
        return None if x != x else x  # NaN -> None
    except (TypeError, ValueError):
        return None


def _i(v):
    x = _f(v)
    return int(x) if x is not None else None
