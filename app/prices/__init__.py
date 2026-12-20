"""Stock prices from an opt-in provider (teaching/research instance only).

Providers (app/prices/providers.py):
  - manual      user-supplied CSV (date,close[,volume]); nothing is fetched
  - yfinance    Yahoo Finance via the yfinance library (Apache-2.0). Unofficial endpoints; Yahoo's terms
                allow personal/educational use only. Enabled only when PRICES_PROVIDERS names it (or the former
                PRICES_PROVIDER=yfinance).
  - twelvedata  Twelve Data REST API, only when TWELVEDATA_API_KEY is set.
PRICES_PROVIDERS=yfinance,twelvedata sets the order: a symbol the first provider does not have is asked at the next.
Each provider has a gate (app/prices/gate.py: spacing, Retry-After, backoff, circuit breaker).

Price data are shown in the app but never redistributed: the `price_bars` table must stay excluded
from app/exports.py.
"""
import os
import re
from pathlib import Path

# Yahoo symbol suffix per ISO 10383 MIC (US exchanges: no suffix). The Twelve Data provider asks by our local code
# (provider_ticker) and the MIC itself. Exchanges outside Europe and the US: their home-register loaders (EDINET: XTKS,
# OpenDART: XKRX) and OpenFIGI (app.identifiers.EXCH_TO_MIC) store tickers with these MICs.
MIC_SUFFIX = {
    "XETR": ".DE", "XFRA": ".F", "XAMS": ".AS", "XPAR": ".PA", "XMAD": ".MC", "XMIL": ".MI", "XCSE": ".CO",
    "XHEL": ".HE", "XSTO": ".ST", "XOSL": ".OL", "XLON": ".L", "XSWX": ".SW", "XBRU": ".BR", "XWBO": ".VI",
    "XDUB": ".IR", "XLIS": ".LS", "XWAR": ".WA", "XATH": ".AT", "XPRA": ".PR", "XBUD": ".BD",
    "XNYS": "", "XNAS": "", "BATS": "", "XASE": "", "ARCX": "",
    # further Europe: Athens under its other MIC, SIX Swiss (Virt-X), German regional exchanges, Istanbul, Iceland, Baltics
    "ATHX": ".AT", "XVTX": ".SW", "XDUS": ".DU", "XSTU": ".SG", "XHAM": ".HM", "XBER": ".BE", "XMUN": ".MU",
    "XIST": ".IS", "XICE": ".IC", "XTAL": ".TL", "XRIS": ".RG", "XLIT": ".VS",
    # Asia-Pacific
    "XTKS": ".T", "XJPX": ".T", "XKRX": ".KS", "XKOS": ".KQ", "XHKG": ".HK", "XSHG": ".SS", "XSHE": ".SZ",
    "XNSE": ".NS", "XBOM": ".BO", "XTAI": ".TW", "ROCO": ".TWO", "XASX": ".AX", "XSES": ".SI", "XNZE": ".NZ",
    "XIDX": ".JK",
    # Americas, Middle East, Africa
    "XTSE": ".TO", "XTSX": ".V", "BVMF": ".SA", "XMEX": ".MX", "XSAU": ".SR", "XTAE": ".TA", "XJSE": ".JO",
}
# country of each exchange: the home-exchange rule of pick_listing and the benchmark of app.price_moves
MIC_COUNTRY = {
    "XETR": "DE", "XFRA": "DE", "XDUS": "DE", "XSTU": "DE", "XHAM": "DE", "XBER": "DE", "XMUN": "DE",
    "XAMS": "NL", "XPAR": "FR", "XMAD": "ES", "XMIL": "IT", "XCSE": "DK", "XHEL": "FI", "XSTO": "SE", "XOSL": "NO",
    "XLON": "GB", "XSWX": "CH", "XVTX": "CH", "XBRU": "BE", "XWBO": "AT", "XDUB": "IE", "XLIS": "PT", "XWAR": "PL",
    "XATH": "GR", "ATHX": "GR", "XPRA": "CZ", "XBUD": "HU", "XIST": "TR", "XICE": "IS", "XTAL": "EE", "XRIS": "LV",
    "XLIT": "LT",
    "XNYS": "US", "XNAS": "US", "BATS": "US", "XASE": "US", "ARCX": "US",
    "XTKS": "JP", "XJPX": "JP", "XKRX": "KR", "XKOS": "KR", "XHKG": "HK", "XSHG": "CN", "XSHE": "CN", "XNSE": "IN",
    "XBOM": "IN", "XTAI": "TW", "ROCO": "TW", "XASX": "AU", "XSES": "SG", "XNZE": "NZ", "XIDX": "ID",
    "XTSE": "CA", "XTSX": "CA", "BVMF": "BR", "XMEX": "MX", "XSAU": "SA", "XTAE": "IL", "XJSE": "ZA",
}
# venues that are a second choice within their country (regional floors, the Frankfurt floor, a junior market)
SECONDARY_MICS = {"XFRA", "XDUS", "XSTU", "XHAM", "XBER", "XMUN", "XVTX", "XBOM", "XTSX", "ATHX"}
US_MICS = {"XNYS", "XNAS", "BATS", "XASE", "ARCX"}
# (English, German): resolve with app.i18n.pick when a response is built
ATTRIBUTION = {
    "yfinance": ("Prices: Yahoo Finance via yfinance — personal/educational use; not redistributed",
                 "Kurse: Yahoo Finance über yfinance – nur für private und Lehrzwecke; nicht weitergegeben"),
    "twelvedata": ("Prices: Twelve Data — under the instance's API licence; not redistributed",
                   "Kurse: Twelve Data – unter der API-Lizenz dieser Instanz; nicht weitergegeben"),
    "manual": ("Prices: entered by the user", "Kurse: vom Nutzer eingegeben"),
}


def env(name: str, default: str | None = None) -> str | None:
    """Read from the environment, falling back to the project's .env file (and to the deprecated former variable name)."""
    from app.core.config import _get
    if name.startswith("OPENCOMPANYFACTS_"):
        return _get(name, default or "") or default
    if os.environ.get(name):
        return os.environ[name]
    f = Path(__file__).resolve().parent.parent.parent / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if line.startswith(f"{name}="):
                return line.split("=", 1)[1].strip().strip('"') or default  # "NAME=" (as copied from .env.example) is unset
    return default


def _int(name: str, default: int) -> int:
    try:
        return int(env(name, str(default)) or default)
    except ValueError:
        return default


def overlap_days() -> int:
    return max(0, _int("PRICES_OVERLAP_DAYS", 10))


def recheck_days() -> int:
    return max(1, _int("PRICES_NOT_FOUND_RECHECK_DAYS", 30))


NORDIC_MICS = {"XCSE", "XSTO", "XHEL", "XOSL"}
_DIGITS = re.compile(r"^\d+$")


def local_code(ticker: str, mic: str | None) -> str:
    """Our stored ticker in the form the exchange itself uses (without a Yahoo suffix). Pure.

    Rules per exchange, not per company: Hong Kong 4 digits with leading zeros (5 -> 0005, 00700 -> 0700), Korea and
    mainland China 6 digits (5930 -> 005930), Japan the 4-character securities code (EDINET's 5-digit form 72030 ->
    7203, new alphanumeric codes such as 130A stay), Taiwan and Tadawul at least 4 digits, Mexico the series written
    without a separator (GFNORTE O -> GFNORTEO), Toronto share classes with a hyphen (BBD.B -> BBD-B)."""
    t = (ticker or "").strip().upper()
    m = (mic or "").upper()
    if m == "XHKG" and _DIGITS.match(t):
        return t.lstrip("0").zfill(4) if int(t) < 10000 else t
    if m in ("XKRX", "XKOS", "XSHG", "XSHE") and _DIGITS.match(t):
        return t.zfill(6)
    if m in ("XTKS", "XJPX"):
        if len(t) == 5 and t.endswith("0") and t[:4].isalnum():
            t = t[:4]                     # EDINET / JPX 5-digit securities code: the 4-digit code plus a check 0
        return t.zfill(4) if _DIGITS.match(t) else t
    if m in ("XTAI", "ROCO", "XSAU") and _DIGITS.match(t):
        return t.zfill(4)
    if m == "XMEX":
        return re.sub(r"[\s.*]+", "", t)
    if m in ("XTSE", "XTSX"):
        return re.sub(r"[./\s]+", "-", t)
    return t


def china_suffix(code: str) -> str | None:
    """Shanghai or Shenzhen from the 6-digit A/B-share code (6xxxxx and 9xxxxx Shanghai, 0/2/3xxxxx Shenzhen): the
    code decides, whichever of the two MICs a source stored. Pure."""
    if not _DIGITS.match(code or "") or len(code) != 6:
        return None
    return ".SS" if code[0] in "69" else ".SZ" if code[0] in "023" else None


def yahoo_symbol(ticker: str, mic: str | None) -> str | None:
    """Our ticker + MIC -> Yahoo symbol. Unknown MIC -> None (never guess an exchange)."""
    if not ticker:
        return None
    t = ticker.strip().upper().replace("/", "-").replace(" ", "-")
    if mic is None:
        return None
    if mic not in MIC_SUFFIX:
        return None
    suffix = MIC_SUFFIX[mic]
    if mic in US_MICS:
        t = t.replace(".", "-")  # BRK.B -> BRK-B on Yahoo
    elif mic in NORMALISED_MICS:
        t = local_code(ticker, mic)
        if mic in ("XSHG", "XSHE"):
            suffix = china_suffix(t) or suffix
    return f"{t}{suffix}"


def provider_ticker(ticker: str, mic: str | None) -> str:
    """The ticker for providers with their own symbology (Twelve Data: symbol + mic_code): the exchange's local code
    for the exchanges whose codes we normalise, else the stored ticker as before. Pure."""
    return local_code(ticker, mic) if (mic or "").upper() in NORMALISED_MICS else (ticker or "").strip().upper()


# exchanges whose tickers go through local_code (the European and US ones keep their former rule)
# (BSE: Yahoo lists the NSE-style symbol with .BO, not the numeric scrip code, so BSE tickers stay as stored)
NORMALISED_MICS = {"XHKG", "XKRX", "XKOS", "XSHG", "XSHE", "XTKS", "XJPX", "XTAI", "ROCO", "XSAU", "XMEX", "XTSE", "XTSX"}
# one exchange code, two boards a source does not tell apart: OpenDART stores KOSPI and KOSDAQ shares as XKRX, a Taiwan
# code can trade on TWSE or on the Taipei Exchange (TPEx). Asked once at the other board when the first has no data.
OTHER_BOARD = {".KS": ".KQ", ".KQ": ".KS", ".TW": ".TWO", ".TWO": ".TW"}


def yahoo_alternatives(symbol: str) -> list[str]:
    """Symbols to try once when the plain symbol has no data, in order. Pure.

    Nordic share classes: NOVOB.CO -> NOVO-B.CO, ERICA.ST -> ERIC-A.ST (never applied first: NOKIA.HE is a real
    symbol); Korea KOSPI/KOSDAQ and Taiwan TWSE/TPEx: the same code on the other board (005930.KS -> 005930.KQ)."""
    base, _, suffix = symbol.rpartition(".")
    out = []
    other = OTHER_BOARD.get(f".{suffix}")
    if other and base:
        out.append(f"{base}{other}")
    if f".{suffix}" in {MIC_SUFFIX[m] for m in NORDIC_MICS} and "-" not in base and len(base) >= 3:
        if base[-1] in "ABC" and base[:-1].isalpha():
            out.append(f"{base[:-1]}-{base[-1]}.{suffix}")
    return out


def yahoo_alternative(symbol: str) -> str | None:
    """The first of yahoo_alternatives (former interface)."""
    alts = yahoo_alternatives(symbol)
    return alts[0] if alts else None


def home_mics(country: str | None) -> set[str]:
    """The exchanges of a country (MIC_COUNTRY); Luxembourg issuers list mostly in Frankfurt, Paris or Amsterdam."""
    c = (country or "").upper()
    return {m for m, cc in MIC_COUNTRY.items() if cc == c}


def pick_listing(listings: list[dict], country: str | None) -> dict | None:
    """Prefer the primary listing, then a home-country exchange, then any known exchange; within a rule the main venue
    of a country before its regional floors or junior market (Xetra before Frankfurt and Düsseldorf, NSE before BSE)."""
    home = home_mics(country)
    known = [x for x in listings if x.get("mic") in MIC_SUFFIX]
    if not known:
        return None
    for rule in (
        lambda x: x.get("is_primary") and x["mic"] in home,
        lambda x: x["mic"] in home,
        lambda x: x.get("is_primary"),
        lambda x: x["mic"] in ("XETR", "XAMS", "XPAR", "XLON"),
        lambda x: True,
    ):
        hit = [x for x in known if rule(x)]
        if hit:
            return sorted(hit, key=lambda x: (x["mic"] in SECONDARY_MICS, x["mic"] == "XFRA"))[0]
    return None
