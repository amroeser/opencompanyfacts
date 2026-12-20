"""Connectivity tests for the settings page (POST /v1/admin/source-keys/{name}/test).

Register a test with @test("NAME"). A test gets the current value and returns (ok, message). It must not print, log
or return the value, and it should finish within a few seconds. Keys without a test report "no test available".
"""
from __future__ import annotations

import re
from collections.abc import Callable

import httpx

TESTS: dict[str, Callable[[str], tuple[bool, str]]] = {}
TIMEOUT = 8.0


def test(name: str):
    def deco(fn: Callable[[str], tuple[bool, str]]):
        TESTS[name] = fn
        return fn
    return deco


def _contact_ok(value: str) -> tuple[bool, str]:
    if re.search(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", value, re.I) or re.search(r"https?://", value):
        return True, "Contains a contact (e-mail or URL)."
    return False, 'Add a contact, e.g. "My Project you@example.org".'


@test("SEC_USER_AGENT")
def _sec(value: str) -> tuple[bool, str]:
    return _contact_ok(value)


@test("WIKIMEDIA_USER_AGENT")
def _wikimedia(value: str) -> tuple[bool, str]:
    return _contact_ok(value)


@test("PRICES_PROVIDER")
def _prices_provider(value: str) -> tuple[bool, str]:
    if value in ("", "yfinance"):
        return True, "Valid setting."
    return False, 'Allowed values: empty or "yfinance".'


@test("OPENFIGI_API_KEY")
def _openfigi(value: str) -> tuple[bool, str]:
    r = httpx.post("https://api.openfigi.com/v3/mapping", timeout=TIMEOUT,
                   headers={"X-OPENFIGI-APIKEY": value, "Content-Type": "application/json"},
                   json=[{"idType": "ID_ISIN", "idValue": "US0378331005"}])
    if r.status_code == 200:
        return True, "OpenFIGI accepted the key."
    if r.status_code in (401, 403):
        return False, "OpenFIGI rejected the key."
    return False, f"OpenFIGI answered HTTP {r.status_code}."


@test("TWELVEDATA_API_KEY")
def _twelvedata(value: str) -> tuple[bool, str]:
    r = httpx.get("https://api.twelvedata.com/api_usage", params={"apikey": value}, timeout=TIMEOUT)
    body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code == 200 and body.get("status") != "error":
        return True, "Twelve Data accepted the key."
    return False, "Twelve Data rejected the key." if body.get("code") in (401, 403) else f"Twelve Data answered HTTP {r.status_code}."


def run(name: str, value: str | None) -> tuple[bool | None, str]:
    fn = TESTS.get(name)
    if fn is None:
        return None, "No test available for this key."
    if not value:
        return False, "No value set."
    try:
        return fn(value)
    except httpx.HTTPError as e:
        return False, f"Connection failed ({type(e).__name__})."


# ── analyst estimates (licensed, opt-in) ───────────────────────────────────────────────────────────────

@test("ESTIMATES_PROVIDER")
def _estimates_provider(value: str) -> tuple[bool, str]:
    from app.estimates.providers import PROVIDERS
    if value == "" or (value in PROVIDERS and value != "fake"):
        return True, "Valid setting." if value else "No provider: analyst estimates are off."
    return False, "Allowed values: empty, lseg, factset, fmp or finnhub."


@test("LSEG_SESSION")
def _lseg_session(value: str) -> tuple[bool, str]:
    if value in ("desktop", "platform"):
        return True, "Valid setting."
    return False, 'Allowed values: "desktop" or "platform".'


@test("ESTIMATES_ALLOW_AI")
def _estimates_allow_ai(value: str) -> tuple[bool, str]:
    if value in ("", "1"):
        return True, "Licensed estimates may be sent to the AI provider." if value else "Licensed estimates stay out of AI prompts."
    return False, 'Allowed values: empty or "1".'


@test("FINNHUB_API_KEY")
def _finnhub(value: str) -> tuple[bool, str]:
    r = httpx.get("https://finnhub.io/api/v1/stock/recommendation", params={"symbol": "AAPL"},
                  headers={"X-Finnhub-Token": value}, timeout=TIMEOUT)
    if r.status_code == 200:
        return True, "Finnhub accepted the key (recommendation trends)."
    if r.status_code in (401, 403):
        return False, "Finnhub rejected the key."
    return False, f"Finnhub answered HTTP {r.status_code}."


@test("FMP_API_KEY")
def _fmp(value: str) -> tuple[bool, str]:
    r = httpx.get("https://financialmodelingprep.com/stable/grades-consensus", params={"symbol": "AAPL", "apikey": value},
                  timeout=TIMEOUT)
    if r.status_code == 200:
        return True, "Financial Modeling Prep accepted the key."
    if r.status_code in (401, 402, 403):
        return False, "Financial Modeling Prep rejected the key or the plan lacks analyst data."
    return False, f"Financial Modeling Prep answered HTTP {r.status_code}."
