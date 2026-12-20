"""Stock market indices: constituent lists from citable public sources, matched to our companies.

    .venv/bin/python -m app.indices                 # all indices: members + (opt-in) levels
    .venv/bin/python -m app.indices --only DAX,MDAX # some indices
    .venv/bin/python -m app.indices --no-levels     # skip index levels

Sources: Wikipedia constituent tables (CC BY-SA 4.0, read as ordinary article pages, which
robots.txt permits; /w/ and /api/ are closed to bots, see app.wikimedia); each list records page, language and the date it was read. Index providers' own
(licensed) composition files are not used. Index levels come from the opt-in price provider (app.prices),
like share prices: shown in the app, never exported.

Matching order per constituent: ISIN -> ticker + home exchange MIC -> normalised name (same country/region)
-> GLEIF (ISIN or name + country) -> create the company (GLEIF record if found, else minimal record).
Every member row keeps the name/ticker/ISIN as printed in the source and the match method + confidence.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

US_MICS = ("XNYS", "XNAS", "ARCX", "BATS", "XASE")
EU_COUNTRIES = ("AT", "BE", "DE", "DK", "ES", "FI", "FR", "GB", "IE", "IT", "LU", "NL", "NO", "PT", "SE", "CH")


@dataclass(frozen=True)
class IndexDef:
    code: str
    name: str
    region: str                    # country code or 'EU'
    currency: str
    yahoo: str | None
    expected: int
    lang: str                      # wikipedia language
    page: str                      # wikipedia page title (URL form)
    countries: tuple[str, ...]     # countries considered when matching by name
    mics: tuple[str, ...] = ()     # home exchanges for ticker matching
    sort: int = 100
    name_cols: tuple[str, ...] = ("Company", "Name", "Security", "Name (A–Z)", "Unternehmen")
    ticker_cols: tuple[str, ...] = ("Ticker", "Symbol")
    isin_cols: tuple[str, ...] = ("ISIN",)
    extra: dict = field(default_factory=dict)


INDICES: list[IndexDef] = [
    IndexDef("DAX", "DAX", "DE", "EUR", "^GDAXI", 40, "en", "DAX", ("DE", "NL", "LU"), ("XETR", "XFRA"), 10),
    IndexDef("MDAX", "MDAX", "DE", "EUR", "^MDAXI", 50, "de", "MDAX", ("DE", "NL", "LU", "AT"), ("XETR", "XFRA"), 11),
    IndexDef("SDAX", "SDAX", "DE", "EUR", "^SDAXI", 70, "de", "SDAX", ("DE", "NL", "LU", "AT", "GB", "CH"), ("XETR", "XFRA"), 12),
    IndexDef("TECDAX", "TecDAX", "DE", "EUR", "^TECDAX", 30, "de", "TecDAX", ("DE", "NL", "LU", "AT", "GB", "CH"), ("XETR", "XFRA"), 13),
    IndexDef("SX5E", "EURO STOXX 50", "EU", "EUR", "^STOXX50E", 50, "en", "EURO_STOXX_50", EU_COUNTRIES, (), 20),
    IndexDef("SX5P", "STOXX Europe 50", "EU", "EUR", None, 50, "en", "STOXX_Europe_50", EU_COUNTRIES, (), 21),
    IndexDef("CAC", "CAC 40", "FR", "EUR", "^FCHI", 40, "en", "CAC_40", ("FR", "NL", "LU", "BE", "GB", "CH"), ("XPAR",), 30),
    IndexDef("AEX", "AEX", "NL", "EUR", "^AEX", 25, "en", "AEX_index", ("NL", "GB", "LU", "BE"), ("XAMS",), 31),
    IndexDef("IBEX", "IBEX 35", "ES", "EUR", "^IBEX", 35, "en", "IBEX_35", ("ES", "NL", "LU", "GB"), ("XMAD",), 32),
    IndexDef("FTSEMIB", "FTSE MIB", "IT", "EUR", "FTSEMIB.MI", 40, "en", "FTSE_MIB", ("IT", "NL", "LU", "GB"), ("XMIL",), 33),
    IndexDef("SMI", "Swiss Market Index", "CH", "CHF", "^SSMI", 20, "en", "Swiss_Market_Index", ("CH",), ("XSWX",), 34),
    IndexDef("OMXS30", "OMX Stockholm 30", "SE", "SEK", "^OMX", 30, "en", "OMX_Stockholm_30", ("SE", "FI", "GB"), ("XSTO",), 35),
    IndexDef("UKX", "FTSE 100", "GB", "GBP", "^FTSE", 100, "en", "FTSE_100_Index", ("GB", "JE", "GG", "IE", "IM", "CH", "NL"), ("XLON",), 36),
    IndexDef("SPX", "S&P 500", "US", "USD", "^GSPC", 503, "en", "List_of_S%26P_500_companies", ("US",), US_MICS, 40),
    IndexDef("NDX", "Nasdaq-100", "US", "USD", "^NDX", 101, "de", "NASDAQ-100", ("US",), US_MICS, 41),
    IndexDef("DJI", "Dow Jones Industrial Average", "US", "USD", "^DJI", 30, "de", "Dow_Jones_Industrial_Average", ("US",), US_MICS, 42),
    # benchmarks only (no member list): the main index of each further exchange app.prices loads, for the price moves
    # (app.price_moves: the main index of the listing's country) and the index charts. Symbols checked against the
    # provider on 2026-12-13. Not there as a daily series (only the latest quote): TOPIX, the CSI 300, the Tadawul All
    # Share (TASI) and the OMX Iceland 15, so Japan and mainland China take the Nikkei 225 and the SSE Composite, and
    # Saudi and Icelandic shares have no benchmark (price moves use the raw return). Sort order: the first index of a
    # region is its main index.
    *(IndexDef(code, name, region, ccy, yahoo, 0, "", "", (region,), mics, sort) for code, name, region, ccy, yahoo, mics, sort in (
        ("N225", "Nikkei 225", "JP", "JPY", "^N225", ("XTKS", "XJPX"), 50),
        ("KOSPI", "KOSPI Composite", "KR", "KRW", "^KS11", ("XKRX",), 52),
        ("KOSDAQ", "KOSDAQ Composite", "KR", "KRW", "^KQ11", ("XKOS",), 53),
        ("HSI", "Hang Seng Index", "HK", "HKD", "^HSI", ("XHKG",), 54),
        ("SSEC", "SSE Composite", "CN", "CNY", "000001.SS", ("XSHG",), 55),
        ("SZSC", "SZSE Component", "CN", "CNY", "399001.SZ", ("XSHE",), 56),
        ("NIFTY50", "NIFTY 50", "IN", "INR", "^NSEI", ("XNSE",), 57),
        ("SENSEX", "BSE SENSEX", "IN", "INR", "^BSESN", ("XBOM",), 58),
        ("TAIEX", "TAIEX", "TW", "TWD", "^TWII", ("XTAI",), 59),
        ("ASX200", "S&P/ASX 200", "AU", "AUD", "^AXJO", ("XASX",), 60),
        ("STI", "Straits Times Index", "SG", "SGD", "^STI", ("XSES",), 61),
        ("NZX50", "S&P/NZX 50", "NZ", "NZD", "^NZ50", ("XNZE",), 62),
        ("JKSE", "IDX Composite", "ID", "IDR", "^JKSE", ("XIDX",), 63),
        ("TSX", "S&P/TSX Composite", "CA", "CAD", "^GSPTSE", ("XTSE",), 64),
        ("IBOV", "Ibovespa", "BR", "BRL", "^BVSP", ("BVMF",), 65),
        ("IPC", "S&P/BMV IPC", "MX", "MXN", "^MXX", ("XMEX",), 66),
        ("TA35", "TA-35", "IL", "ILS", "TA35.TA", ("XTAE",), 68),
        ("JALSH", "FTSE/JSE All Share", "ZA", "ZAR", "^J203.JO", ("XJSE",), 69),
        ("XU100", "BIST 100", "TR", "TRY", "XU100.IS", ("XIST",), 70),
        ("OMXT", "OMX Tallinn", "EE", "EUR", "^OMXTGI", ("XTAL",), 72),
        ("OMXR", "OMX Riga", "LV", "EUR", "^OMXRGI", ("XRIS",), 73),
        ("OMXV", "OMX Vilnius", "LT", "EUR", "^OMXVGI", ("XLIT",), 74),
    )),
]
BY_CODE = {d.code: d for d in INDICES}


def main_index(mic: str | None) -> str | None:
    """The main index of an exchange: of the indices listed on it (IndexDef.mics, aliases folded by
    app.market_calendar: XFRA and the regional exchanges take the DAX, XKOS the KOSDAQ, XBOM the SENSEX) the one with
    the lowest sort order; None for an exchange no index lists (the caller may take its country's first index)."""
    from app import market_calendar as cal
    if not mic or not mic.strip():
        return None
    home = cal.resolve(mic.strip()).mic
    cands = [d for d in INDICES if any(cal.resolve(m).mic == home for m in d.mics)]
    return min(cands, key=lambda d: d.sort).code if cands else None

ISIN_RX = re.compile(r"\b([A-Z]{2}[A-Z0-9]{9}\d)\b")


def clean_text(v) -> str:
    s = "" if v is None else str(v)
    if s.lower() == "nan":
        return ""
    s = re.sub(r"\[\w+\]", "", s)          # footnote markers [1], [a]
    return re.sub(r"\s+", " ", s).strip()


def clean_ticker(v, us: bool = False) -> str | None:
    s = clean_text(v).upper()
    if not s:
        return None
    s = s.split()[0]
    s = re.split(r"[:]", s)[-1]            # "XETR:SIE" -> SIE
    if not us:
        s = s.split(".")[0]                 # "SIE.DE" -> SIE
    else:
        s = s.replace(".", "-")             # BRK.B -> BRK-B is how SEC tickers are stored? keep both forms in matching
    return s or None


def clean_isin(v) -> str | None:
    m = ISIN_RX.search(clean_text(v).upper())
    return m.group(1) if m else None


# ---------------------------------------------------------------- source: Wikipedia constituent tables
NAME_COLS = ("company", "security", "name (a–z)", "name", "unternehmen", "constituent name")
TICKER_COLS = ("ticker", "symbol", "ticker symbol", "kürzel")
SECTOR_COLS = ("gics sector", "prime standard sector", "icb sector", "supersector", "sector", "branche", "industry",
               "ftse industry classification benchmark sector", "ftse industry classification", "icb industry")
COUNTRY_COLS = ("country", "registered office", "land", "sitz")
LISTING_COLS = ("main listing", "exchange")

# exchange names (as printed in "Main listing" columns) -> MIC
LISTING_MIC = {
    "xetra": "XETR", "frankfurt": "XETR", "euronext paris": "XPAR", "paris": "XPAR", "euronext amsterdam": "XAMS",
    "amsterdam": "XAMS", "euronext brussels": "XBRU", "brussels": "XBRU", "borsa italiana": "XMIL", "milan": "XMIL",
    "euronext milan": "XMIL", "bolsa de madrid": "XMAD", "madrid": "XMAD", "bme": "XMAD", "euronext dublin": "XDUB",
    "euronext lisbon": "XLIS", "nasdaq helsinki": "XHEL", "helsinki": "XHEL", "london stock exchange": "XLON",
    "london": "XLON", "six swiss exchange": "XSWX", "six": "XSWX", "nasdaq stockholm": "XSTO", "stockholm": "XSTO",
    "nasdaq copenhagen": "XCSE", "copenhagen": "XCSE", "oslo": "XOSL", "oslo børs": "XOSL", "vienna": "XWBO",
}
# Yahoo-style suffixes in ticker columns -> MIC
SUFFIX_MIC = {"DE": "XETR", "F": "XFRA", "PA": "XPAR", "AS": "XAMS", "BR": "XBRU", "MI": "XMIL", "MC": "XMAD",
              "L": "XLON", "SW": "XSWX", "ST": "XSTO", "CO": "XCSE", "HE": "XHEL", "OL": "XOSL", "IR": "XDUB", "LS": "XLIS"}
COUNTRY_WORDS = {
    "germany": "DE", "deutschland": "DE", "france": "FR", "netherlands": "NL", "niederlande": "NL", "spain": "ES",
    "italy": "IT", "belgium": "BE", "finland": "FI", "ireland": "IE", "luxembourg": "LU", "luxemburg": "LU",
    "united kingdom": "GB", "switzerland": "CH", "schweiz": "CH", "sweden": "SE", "denmark": "DK", "norway": "NO",
    "austria": "AT", "österreich": "AT", "portugal": "PT", "jersey": "JE", "guernsey": "GG",
}


def _col(s) -> str:
    if isinstance(s, tuple):
        s = s[-1]
    return clean_text(s).lower()


def _pick(cols: list[str], wanted: tuple[str, ...]) -> str | None:
    for w in wanted:
        for c in cols:
            if c == w:
                return c
    for w in wanted:
        for c in cols:
            if c.startswith(w):
                return c
    return None


def country_from_text(s: str) -> str | None:
    t = clean_text(s).lower()
    for w, cc in COUNTRY_WORDS.items():
        if w in t:
            return cc
    m = re.fullmatch(r"[a-z]{2}", t)
    return t.upper() if m else None


def parse_table(defn: IndexDef, html: str) -> list[dict]:
    """Constituent rows from the source page: the table with a name column whose size is closest to the index size."""
    from io import StringIO

    import pandas as pd
    # footnotes (<sup class="reference">, {{FN}}) would otherwise end up in names ("Apple 4")
    html = re.sub(r"<sup\b.*?</sup>", "", html, flags=re.S)
    best, best_score = None, None
    for df in pd.read_html(StringIO(html), extract_links="body"):
        cols = [_col(c) for c in df.columns]
        if not _pick(cols, NAME_COLS) or not (0.75 * defn.expected <= len(df) <= 1.35 * defn.expected):
            continue
        score = (abs(len(df) - defn.expected), -len(cols))
        if best_score is None or score < best_score:
            best, best_score = df, score
    if best is None:
        raise ValueError(f"{defn.code}: no constituent table with about {defn.expected} rows found")
    df = best
    df.columns = [_col(c) for c in df.columns]
    df = df.loc[:, ~df.columns.duplicated()]
    cols = list(df.columns)
    c_name, c_tick, c_isin = _pick(cols, NAME_COLS), _pick(cols, TICKER_COLS), _pick(cols, ("isin",))
    c_sec, c_cty, c_lst = _pick(cols, SECTOR_COLS), _pick(cols, COUNTRY_COLS), _pick(cols, LISTING_COLS)
    us = defn.region == "US"
    out, seen = [], set()
    for _, raw in df.iterrows():
        r = {k: (v[0] if isinstance(v, tuple) else v) for k, v in raw.items()}
        link = raw[c_name][1] if isinstance(raw[c_name], tuple) else None
        name = clean_text(r[c_name])
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        raw_tick = clean_text(r[c_tick]) if c_tick else ""
        mic = None
        m = re.search(r"\.([A-Z]{1,2})\b", raw_tick.upper())
        if m and not us:
            mic = SUFFIX_MIC.get(m.group(1))
        if c_lst and not mic:
            mic = LISTING_MIC.get(clean_text(r[c_lst]).lower())
        if not mic and len(defn.mics) and not us:
            mic = defn.mics[0]
        country = country_from_text(r[c_cty]) if c_cty else None
        out.append({
            "name": name,
            "ticker": clean_ticker(raw_tick, us) if raw_tick else None,
            "isin": clean_isin(r[c_isin]) if c_isin else None,
            "sector": clean_text(r[c_sec]) if c_sec else None,
            "country": country or (defn.region if defn.region not in ("EU",) else None),
            "mic": mic,
            "wiki": wiki_title(link),
        })
    return out


def wiki_title(href: str | None) -> str | None:
    """Article title from a link ("./Puig_(company)", "/wiki/…" or "https://en.wikipedia.org/wiki/…" -> "Puig_(company)");
    red links, anchors and other sites are ignored."""
    m = re.match(r"(?:\./|/wiki/|(?:https?:)?//[a-z]{2}\.wikipedia\.org/wiki/)(.+)", href or "")
    if not m or "redlink" in href or "action=edit" in href:
        return None
    from urllib.parse import unquote
    t = unquote(m.group(1).split("#")[0].split("?")[0])
    return t if t and ":" not in t else None


# ---------------------------------------------------------------- matching constituents to companies
def isin_country(isin: str | None) -> str | None:
    return isin[:2] if isin and isin[:2] not in ("XS", "EU") else None


def de_hints() -> dict[str, dict]:
    """Curated DAX/MDAX/SDAX list: normalised index name -> {lei, isin}. Optional."""
    import json
    from pathlib import Path

    from app.dedupe import norm
    p = Path(__file__).resolve().parent.parent / "ir_sources_de_index.json"
    if not p.exists():
        return {}
    out: dict[str, dict] = {}
    ambiguous: set[str] = set()
    for c in json.loads(p.read_text()).get("companies", []):
        hint = {"lei": c.get("lei"), "isin": c.get("isin")}
        for n in (c.get("index_name"), c.get("name"), *c.get("aliases", [])):  # aliases: other index names (DHL = Deutsche Post)
            if not n:
                continue
            out["=" + n.strip().lower()] = hint  # exact name first: "Porsche SE" and "Porsche AG" both normalise to "porsche"
            k = norm(n)
            if k in out and out[k]["lei"] != hint["lei"]:
                ambiguous.add(k)
            out[k] = hint
    for k in ambiguous:  # a normalised name shared by two issuers is no hint at all
        del out[k]
    return out


def de_hint(hints: dict, defn, row: dict) -> dict | None:
    """Curated hint for a German constituent: exact name, then normalised name."""
    from app.dedupe import norm
    if not (defn.region == "DE" or row.get("country") == "DE"):
        return None
    return hints.get("=" + row["name"].strip().lower()) or hints.get(norm(row["name"]))


EXTRA_WORDS = r"\b(koninklijke|groep|gruppe|grupo|gruppo|nederland|international|industries|aktiengesellschaft|kommanditgesellschaft auf aktien|kgaa|reit|bancorp)\b"


def name_key(name: str) -> str:
    """Comparable name: dedupe.norm, minus share class markers and a few generic words, without spaces."""
    from app.dedupe import norm
    s = re.sub(r"\((class|klasse|serie|series|participation)[^)]*\)|\b(class|series) [a-z]\b|\b(vz|st|pref)\b|\s[ABC]$", " ", name, flags=re.I)
    k = norm(s)
    k2 = re.sub(EXTRA_WORDS, " ", k).replace(" ", "")
    return k2 if len(k2) >= 2 else k.replace(" ", "")


class Matcher:
    """Finds the company for a constituent row. Loads names once per run (about 13k live companies)."""

    def __init__(self, conn):
        self.conn = conn
        self.by_name: dict[str, list[dict]] = {}
        rows = conn.execute(
            """select c.id::text as id, c.name, c.legal_name, c.country_code, c.lei, c.cik,
                      (select count(*) from filings f where f.company_id = c.id) as filings
               from companies c where c.merged_into_id is null""").fetchall()
        for r in rows:
            self.add(r)
        self.hints = de_hints()

    def add(self, r: dict) -> None:
        for n in {r["name"], r.get("legal_name")} - {None}:
            k = name_key(n)
            if k and r not in self.by_name.setdefault(k, []):
                self.by_name[k].append(r)

    def _live(self, cid: str | None) -> str | None:
        while cid:
            r = self.conn.execute("select merged_into_id::text as m from companies where id = %s", (cid,)).fetchone()
            if not r or not r["m"]:
                return cid
            cid = r["m"]
        return None

    def by_isin(self, isin: str | None) -> str | None:
        if not isin:
            return None
        r = self.conn.execute("select company_id::text as id from company_identifiers where scheme = 'isin' and value = %s limit 1",
                              (isin,)).fetchone()
        return self._live(r["id"]) if r else None

    def by_lei(self, lei: str | None) -> str | None:
        if not lei:
            return None
        r = self.conn.execute("select id::text as id from companies where lei = %s", (lei,)).fetchone()
        return self._live(r["id"]) if r else None

    def by_cik(self, cik: str | None) -> str | None:
        if not cik:
            return None
        r = self.conn.execute("select id::text as id from companies where cik = %s", (cik.zfill(10),)).fetchone()
        return self._live(r["id"]) if r else None

    def by_ticker(self, ticker: str | None, mics: tuple[str, ...]) -> str | None:
        if not ticker or not mics:
            return None
        variants = list(dict.fromkeys([ticker, ticker.replace("-", "."), ticker.replace(".", "-"), ticker.replace("-", " "),
                                       ticker.replace("-", "")]))
        r = self.conn.execute(
            """select company_id::text as id from company_identifiers where scheme = 'ticker' and value = any(%s) and mic = any(%s)
               order by is_primary desc limit 1""", (variants, list(mics))).fetchone()
        return self._live(r["id"]) if r else None

    def by_name_(self, name: str, countries: tuple[str, ...], us: bool) -> tuple[str, float] | None:
        """Exact normalised name in the expected countries (1.0; records without a country 0.9), then a
        word-prefix match there (0.8), then an exact name elsewhere with an LEI or CIK (0.8; never across the
        US / non-US line, so 'Merck' in the DAX cannot become Merck & Co.)."""
        k = name_key(name)
        if len(k) < 2:
            return None

        def best(cands: list[dict]) -> dict:
            return sorted(cands, key=lambda r: (r["country_code"] in countries, bool(r["lei"] or r["cik"]), r["filings"]),
                          reverse=True)[0]
        exact = self.by_name.get(k, [])
        local = [r for r in exact if r["country_code"] in countries]
        if local:
            return best(local)["id"], 1.0
        nocountry = [r for r in exact if r["country_code"] is None]
        if nocountry:
            return best(nocountry)["id"], 0.9
        from app.dedupe import norm
        words = norm(name).split()
        if len(k) >= 5 and len(words) >= 2:   # one-word prefixes are ambiguous (Porsche AG vs Porsche Automobil Holding)
            pref = []
            for key, cands in self.by_name.items():
                if key.startswith(k) and key != k:
                    pref += [r for r in cands if r["country_code"] in countries
                             and norm(r["name"]).split()[:len(words)] == words]
            if pref and len({r["id"] for r in pref}) <= 2:
                return best(pref)["id"], 0.8
        other = [r for r in exact if (r["lei"] or r["cik"]) and ((r["country_code"] == "US") == us)]
        if other:
            return best(other)["id"], 0.8
        return None


# ---------------------------------------------------------------- creating missing companies
GLEIF = "https://api.gleif.org/api/v1/lei-records"


def http():
    import httpx

    from app.wikimedia import user_agent
    return httpx.Client(headers={"User-Agent": user_agent(), "Accept": "application/vnd.api+json, application/json, text/html"},
                        timeout=60, follow_redirects=True)


def gleif_lookup(client, isin: str | None, name: str, country: str | None) -> dict | None:
    """GLEIF level-1 record for an ISIN (exact) or a name in a country (normalised exact name only)."""
    from app.dedupe import norm
    tries = []
    if isin:
        tries.append(({"filter[isin]": isin}, False))
    if name and country:
        tries.append(({"filter[entity.legalName]": name, "filter[entity.legalAddress.country]": country, "page[size]": 10}, True))
        tries.append(({"filter[fulltext]": name, "filter[entity.legalAddress.country]": country, "page[size]": 10}, True))
    for params, check in tries:
        try:
            r = client.get(GLEIF, params=params)
            if r.status_code != 200:
                continue
            data = r.json().get("data") or []
        except Exception:
            continue
        for d in data:
            ent = d["attributes"]["entity"]
            if ent.get("status") != "ACTIVE":
                continue
            if check and norm(ent["legalName"]["name"]) != norm(name):
                continue
            return {"lei": d["attributes"]["lei"], "name": ent["legalName"]["name"], "country": ent["legalAddress"]["country"],
                    "city": (ent.get("headquartersAddress") or {}).get("city") or ent["legalAddress"].get("city")}
    return None


def article_facts(client, lang: str, title: str | None) -> dict:
    """Wikidata (CC0) facts of the article linked from a constituent row: {qid, lei, isins, cik, tickers, country}, or {}.
    Two permitted pages (the article names its item, the item page holds the facts), both cached on disk."""
    from app import wikimedia as W
    if not title:
        return {}
    try:
        q = W.item_of_article(client, lang, title)
        e = W.item(client, q) if q else None
    except W.Unavailable as ex:
        print(f"    {title}: {ex}", flush=True)
        return {}
    if not e:
        return {}
    tickers = [str(v["datavalue"]["value"]).upper() for c in e["claims"].get("P414", [])
               for v in c["qualifiers"].get("P249", [])]                  # ticker qualifier of the stock exchange
    vals = lambda p: [c["mainsnak"]["datavalue"]["value"] for c in e["claims"].get(p, []) if c["rank"] != "deprecated"]  # noqa: E731
    country = next((W.COUNTRY[v["id"]] for v in vals("P17") if isinstance(v, dict) and v["id"] in W.COUNTRY), None)
    return {"qid": q, "lei": (vals("P1278") or [None])[0], "isins": vals("P946"), "cik": (vals("P5531") or [None])[0],
            "tickers": tickers, "country": country}


def facts_of(client, defn: IndexDef, row: dict) -> dict:
    """Facts of the row's article, read only when they are needed (most rows match by ISIN or ticker without them)."""
    if row.get("wd") is None:
        row["wd"] = article_facts(client, defn.lang, row.get("wiki"))
    return row["wd"]


def unique_slug(conn, name: str) -> str:
    from app.ingest_esef import slugify
    base = slugify(name) or "company"
    slug, n = base, 1
    while conn.execute("select 1 from companies where slug = %s", (slug,)).fetchone():
        n += 1
        slug = f"{base[:74]}-{n}"
    return slug


def create_company(conn, name: str, country: str | None, lei: str | None = None, legal_name: str | None = None,
                   cik: str | None = None, city: str | None = None, matcher: "Matcher | None" = None) -> str:
    display = name
    row = conn.execute(
        """insert into companies (slug, name, legal_name, country_code, lei, cik, description, listing_status)
           values (%s, %s, %s, (select alpha_2 from countries where alpha_2 = %s), %s, %s, %s, 'listed')
           returning id::text as id""",
        (unique_slug(conn, display), display, legal_name, country, lei, cik.zfill(10) if cik else None,
         f"Headquarters: {city}, {country}" if city and country else None)).fetchone()
    if matcher is not None:
        matcher.add({"id": row["id"], "name": display, "legal_name": legal_name, "country_code": country, "lei": lei,
                     "cik": cik, "filings": 0})
    return row["id"]


def release_from_orphans(conn, cid: str, isin: str | None, ticker: str | None, mic: str | None) -> int:
    """An identifier of this constituent held by an empty company (no filings, no figures, in no index) moves to the
    matched company. Such shells come from an earlier wrong match: "Deutsche Post" was once created with another
    entity's LEI and kept DHL@XETR, so DHL AG got no ticker and no prices (2026-12-01)."""
    moved = 0
    for scheme, value, m in (("isin", isin, None), ("ticker", ticker, mic)):
        if not value:
            continue
        rows = conn.execute(
            """select ci.id from company_identifiers ci where ci.scheme = %s and ci.value = %s
                 and coalesce(ci.mic, '') = coalesce(%s, coalesce(ci.mic, '')) and ci.company_id <> %s
                 and not exists (select 1 from filings f where f.company_id = ci.company_id)
                 and not exists (select 1 from financial_values v where v.company_id = ci.company_id)
                 and not exists (select 1 from index_members im where im.company_id = ci.company_id)""",
            (scheme, value, m, cid)).fetchall()
        for r in rows:
            conn.execute("update company_identifiers set company_id = %s, is_primary = false where id = %s", (cid, r["id"]))
            moved += 1
    return moved


def add_identifiers(conn, cid: str, isin: str | None, ticker: str | None, mic: str | None) -> None:
    from app.identifiers import MAX_ISINS_STORED
    release_from_orphans(conn, cid, isin, ticker, mic)
    if isin and not conn.execute("select 1 from company_identifiers where scheme = 'isin' and value = %s", (isin,)).fetchone() \
            and conn.execute("select count(*) as n from company_identifiers where company_id = %s and scheme = 'isin'",
                             (cid,)).fetchone()["n"] < MAX_ISINS_STORED:   # same cap as app.identifiers
        conn.execute("insert into company_identifiers (company_id, scheme, value, is_primary) values (%s, 'isin', %s, false)",
                     (cid, isin))
    if ticker and mic and (mic in US_MICS or (conn.execute("select country_code from companies where id = %s", (cid,)).fetchone()
                                              or {}).get("country_code") != "US") and not conn.execute(
            """select 1 from company_identifiers where scheme = 'ticker' and mic = %s and (company_id = %s or value = %s)""",
            (mic, cid, ticker)).fetchone():
        conn.execute("insert into company_identifiers (company_id, scheme, value, mic, is_primary) values (%s, 'ticker', %s, %s, false)",
                     (cid, ticker, mic))


def sec_tickers(client) -> dict[str, dict]:
    """SEC company_tickers_exchange.json: ticker -> {cik, name, exchange}. Public US government data."""
    from app.core.source_keys import get_key
    ua = get_key("SEC_USER_AGENT") or "opencompanyfacts/0.1 research"
    try:
        r = client.get("https://www.sec.gov/files/company_tickers_exchange.json", headers={"User-Agent": ua})
        r.raise_for_status()
        j = r.json()
    except Exception:
        return {}
    f = j["fields"]
    out = {}
    for row in j["data"]:
        d = dict(zip(f, row))
        out[str(d["ticker"]).upper().replace(".", "-")] = {"cik": str(d["cik"]).zfill(10), "name": d["name"], "exchange": d["exchange"]}
    return out


def resolve(conn, m: Matcher, client, defn: IndexDef, row: dict, sec: dict, log=print) -> tuple[str, str, float]:
    """(company_id, method, confidence) for one constituent row; creates the company if nothing matches.
    A curated LEI (German index list) fills a matched company that has none, with its country."""
    cid, method, conf = _resolve(conn, m, client, defn, row, sec, log)
    # the item of the constituent's own article: trusted for a confident match and for a company created from this row
    # (a minimal record without LEI otherwise never gets the item, so no website, ISIN or industry follows)
    if (conf >= 0.9 or method == "created") and conn.execute(
            "select 1 from companies where id = %s and wikidata_id is null", (cid,)).fetchone() and facts_of(client, defn, row).get("qid"):
        conn.execute("update companies set wikidata_id = %s where id = %s and wikidata_id is null", (row["wd"]["qid"], cid))
    hint = de_hint(m.hints, defn, row)
    if hint and hint.get("lei") and method != "lei" and not m.by_lei(hint["lei"]):
        conn.execute("update companies set lei = %s, country_code = coalesce(country_code, 'DE') where id = %s and lei is null",
                     (hint["lei"], cid))
    return cid, method, conf


def _resolve(conn, m: Matcher, client, defn: IndexDef, row: dict, sec: dict, log=print) -> tuple[str, str, float]:
    us = defn.region == "US"
    hint = de_hint(m.hints, defn, row)
    isin = row.get("isin") or (hint or {}).get("isin")
    countries = tuple(dict.fromkeys([c for c in (row.get("country"), isin_country(isin)) if c] + list(defn.countries)))
    if (cid := m.by_isin(isin)):
        return cid, "isin", 1.0
    if hint and (cid := m.by_lei(hint.get("lei"))):
        return cid, "lei", 1.0
    mics = US_MICS if us else ((row["mic"],) if row.get("mic") else defn.mics)
    if (cid := m.by_ticker(row.get("ticker"), mics)):
        return cid, "ticker", 0.95
    s = sec.get((row.get("ticker") or "").upper()) if us else None
    if s and (cid := m.by_cik(s["cik"])):
        return cid, "cik", 1.0
    wd = facts_of(client, defn, row)
    if wd:
        if (cid := m.by_lei(wd.get("lei"))):
            return cid, "lei", 0.95
        for i in wd.get("isins") or []:
            if (cid := m.by_isin(i)):
                return cid, "isin", 0.95
        if (cid := m.by_cik(wd.get("cik"))):
            return cid, "cik", 0.95
        if us:
            for t in wd.get("tickers") or []:
                if (cid := m.by_ticker(t.replace(".", "-"), US_MICS)):
                    return cid, "ticker", 0.9
    if (hit := m.by_name_(row["name"], countries, us)):
        return hit[0], "name", hit[1]
    # nothing in the database: look the issuer up, then create it
    if s:
        cid = create_company(conn, s["name"].title() if s["name"].isupper() else s["name"], "US", cik=s["cik"], matcher=m)
        log(f"    + created {s['name']} (SEC CIK {s['cik']})")
        return cid, "created", 0.9
    if us and wd.get("cik"):
        cid = create_company(conn, row["name"], "US", cik=str(wd["cik"]), matcher=m)
        log(f"    + created {row['name']} (Wikidata {wd['qid']}, CIK {wd['cik']})")
        return cid, "created", 0.9
    lei = (hint or {}).get("lei") or wd.get("lei")
    g = None
    if lei:
        g = {"lei": lei, "name": row["name"], "country": wd.get("country") or (countries[0] if countries else None), "city": None}
        try:
            r = client.get(f"{GLEIF}/{lei}")
            if r.status_code == 200:
                ent = r.json()["data"]["attributes"]["entity"]
                g = {"lei": lei, "name": ent["legalName"]["name"], "country": ent["legalAddress"]["country"],
                     "city": (ent.get("headquartersAddress") or {}).get("city")}
        except Exception:
            pass
    if not g and not us:
        g = gleif_lookup(client, isin or next(iter(wd.get("isins") or []), None), row["name"],
                         wd.get("country") or (countries[0] if countries else None))
    if g:
        if (cid := m.by_lei(g["lei"])):
            return cid, "lei", 1.0
        cid = create_company(conn, row["name"], g["country"], lei=g["lei"], legal_name=g["name"], city=g["city"], matcher=m)
        log(f"    + created {row['name']} (GLEIF {g['lei']}, {g['name']})")
        return cid, "created", 0.9
    cid = create_company(conn, row["name"], countries[0] if countries else None, matcher=m)
    log(f"    + created {row['name']} (no LEI found; minimal record)")
    return cid, "created", 0.5


# ---------------------------------------------------------------- run: members + levels
LICENCE = "CC BY-SA 4.0 (Wikipedia contributors)"


def source_url(defn: IndexDef, revision: str | None = None) -> str:
    base = f"https://{defn.lang}.wikipedia.org/wiki/{defn.page}"
    return f"https://{defn.lang}.wikipedia.org/w/index.php?title={defn.page}&oldid={revision}" if revision else base


def fetch_page(client, defn: IndexDef) -> tuple[str, str | None]:
    """HTML of the article page plus the revision id (for a permanent citation link)."""
    from app.wikimedia import wiki_page
    return wiki_page(client, defn.lang, defn.page)


def upsert_index(conn, defn: IndexDef, revision: str | None, as_of) -> None:
    conn.execute(
        """insert into indices (code, name, region, currency, yahoo_symbol, members_expected, source_name, source_url,
                                source_licence, members_as_of, sort_order)
           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           on conflict (code) do update set name = excluded.name, region = excluded.region, currency = excluded.currency,
             yahoo_symbol = excluded.yahoo_symbol, members_expected = excluded.members_expected,
             source_name = coalesce(excluded.source_name, indices.source_name),
             source_url = coalesce(excluded.source_url, indices.source_url),
             source_licence = coalesce(excluded.source_licence, indices.source_licence),
             members_as_of = coalesce(excluded.members_as_of, indices.members_as_of), sort_order = excluded.sort_order""",
        (defn.code, defn.name, defn.region, defn.currency, defn.yahoo, defn.expected,
         f"Wikipedia ({defn.lang}): {defn.page.replace('%26', '&').replace('_', ' ')}" if as_of else None,
         source_url(defn, revision) if as_of else None, LICENCE if as_of else None, as_of, defn.sort))


def load_members(conn, m: Matcher, client, defn: IndexDef, rows: list[dict], as_of, sec: dict, log=print) -> dict:
    """Replace the member list of one index. Returns counts by method."""
    stats = {"rows": len(rows), "companies": 0, "isin": 0, "lei": 0, "ticker": 0, "cik": 0, "name": 0, "created": 0}
    resolved = []
    for row in rows:
        cid, method, conf = resolve(conn, m, client, defn, row, sec, log)
        mic = row.get("mic") if defn.region != "US" else None
        add_identifiers(conn, cid, row.get("isin"), row.get("ticker"), mic)
        resolved.append((cid, method, conf, row))
    # a company this loader created earlier is found by name on the next run: keep its original provenance
    prior = {r["cid"]: (r["match_method"], r["match_confidence"]) for r in conn.execute(
        "select company_id::text as cid, match_method, match_confidence from index_members where index_code = %s and match_method = 'created'",
        (defn.code,)).fetchall()}
    # (its ISIN/ticker were copied from this same table, so an ISIN/ticker hit is not independent evidence)
    resolved = [(cid, *prior[cid], row) if method in ("name", "isin", "ticker") and cid in prior else (cid, method, conf, row)
                for cid, method, conf, row in resolved]
    conn.execute("delete from index_members where index_code = %s", (defn.code,))
    seen = set()
    for cid, method, conf, row in resolved:
        if cid in seen:           # share classes (GOOGL/GOOG, FOXA/FOX, NWSA/NWS) are one company
            continue
        seen.add(cid)
        stats[method] += 1
        conn.execute(
            """insert into index_members (index_code, company_id, name_as_listed, ticker_as_listed, isin_as_listed,
                                          match_method, match_confidence, as_of) values (%s,%s,%s,%s,%s,%s,%s,%s)""",
            (defn.code, cid, row["name"], row.get("ticker"), row.get("isin"), method, conf, as_of))
    stats["companies"] = len(seen)
    return stats


def load_levels(conn, defn: IndexDef, since) -> int:
    """Daily index levels from the opt-in price providers (never exported; see app/exports.py).

    Incremental like share prices (app.prices): from the last stored level minus PRICES_OVERLAP_DAYS, the full history
    from `since` for a provider without stored levels; the request goes through the provider chain and its gates
    (spacing, backoff, circuit breaker). Commits the caller's transaction before the download."""
    from datetime import timedelta

    from app.prices import overlap_days
    from app.prices.freshness import provisional
    from app.prices.gate import load_states, save_states
    from app.prices.providers import OK, Request, fetch_chain, provider_chain
    chain = provider_chain()
    if not chain or not defn.yahoo:
        return 0
    last = {r["provider"]: r["d"] for r in conn.execute(
        "select provider, max(date) as d from index_levels where index_code = %s group by provider", (defn.code,)).fetchall()}
    load_states(conn, [p.gate for p in chain])
    conn.commit()                 # no open transaction during the download
    lap = overlap_days()

    def request_for(p):
        ld = last.get(p.name)
        return Request(defn.yahoo, max(since, ld - timedelta(days=lap)) if ld else since, need_currency=False)

    res, _ = fetch_chain(chain, request_for)
    save_states(conn, [p.gate for p in chain])
    if res.status == OK and res.bars:   # a level during the session (Riyadh, Tokyo at a European noon) is no close
        res.bars = [b for b in res.bars if not provisional(b.date, defn.mics[0] if defn.mics else None)]
    if res.status != OK or not res.bars:
        if res.status != OK:
            print(f"{defn.code}: levels not loaded ({res.status}: {res.message})", flush=True)
        return 0
    with conn.cursor() as cur:
        cur.executemany(
            """insert into index_levels (index_code, date, open, high, low, close, volume, provider)
               values (%s,%s,%s,%s,%s,%s,%s,%s)
               on conflict (index_code, date, provider) do update set open = excluded.open, high = excluded.high,
                 low = excluded.low, close = excluded.close, volume = excluded.volume, fetched_at = now()""",
            [(defn.code, b.date, b.open, b.high, b.low, b.close, b.volume, res.provider) for b in res.bars if b.close is not None])
    return len(res.bars)


LEVELS_SINCE = "2015-01-01"   # full history for an index (or provider) without stored levels


def refresh_levels(conn, only: list[str] | None = None, since=None, now=None, log=print) -> int:
    """The daily index-level job (app.worker index_levels, after the prices) and the one way levels are loaded:
    every index with a symbol that is in the indices table, incremental through load_levels; an index whose newest
    level is already the latest closed session (app.prices.freshness) is not asked again. Commits per index."""
    from datetime import date

    from app.prices.freshness import trading_days_behind
    from app.prices.providers import provider_chain
    if not provider_chain():
        return 0
    since = since or date.fromisoformat(LEVELS_SINCE)
    for d in INDICES:          # benchmark-only indices have no member job that would add their row: add it here
        if not d.page and d.yahoo and (not only or d.code in only):
            upsert_index(conn, d, None, None)
    conn.commit()
    known = {r["code"] for r in conn.execute("select code from indices")}
    n = 0
    for d in INDICES:
        if not d.yahoo or d.code not in known or (only and d.code not in only):
            continue
        last = conn.execute("select max(date) as d from index_levels where index_code = %s", (d.code,)).fetchone()["d"]
        if last and trading_days_behind(last, now, d.mics[0] if d.mics else None) == 0:
            continue
        try:
            got = load_levels(conn, d, since)
            conn.commit()
        except Exception as e:  # noqa: BLE001 - one index without levels must not stop the others
            conn.rollback()
            log(f"{d.code}: levels not refreshed: {e}")
            continue
        if got:
            log(f"{d.code}: {got} level rows")
        n += got
    return n


def levels_by_date(conn, code: str, since) -> list[tuple]:
    """(date, close) of an index from every provider that has it: per date the level of the provider that comes first
    in the provider chain (PRICES_PROVIDERS), else the most recently fetched one. Independent of the provider a share's
    prices come from (a share via Twelve Data, its index via yfinance)."""
    from app.prices.providers import configured_names
    order = list(configured_names())
    rows = conn.execute(
        """select distinct on (date) date, close::float8 as close from index_levels
           where index_code = %s and date >= %s and close is not null
           order by date, array_position(%s::text[], provider) nulls last, fetched_at desc nulls last, provider""",
        (code, since, order)).fetchall()
    return [(r["date"], r["close"]) for r in rows if r["close"]]
