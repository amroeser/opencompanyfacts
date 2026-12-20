"""Companies' crypto holdings, read automatically from filings (no hand-kept list of holders).

1. SEC XBRL frames (data.sec.gov/api/xbrl/frames): one request per concept and calendar quarter returns every filer that
   tagged it. Concepts of ASU 2023-08 (crypto assets at fair value): CryptoAssetFairValue, or its current and noncurrent
   parts; CryptoAssetCost. Stored as asset 'CRYPTO' (the frames carry no split by coin).
   Platform operators (a safeguarding asset for customers' crypto tagged in any of these quarters, or SIC 6211
   brokers) are flagged: their tagged value may include customers' assets, and the ranking leaves them out.
2. Report text (filing_chunks of the last two years, SEC and ESEF alike): a holding sentence with a quantity of bitcoin
   or ether ("As of September 30, 2025, we held approximately 640,031 bitcoins", "hielt ... 1.200 Bitcoin"). Strict:
   the reporting entity as the holder ("we", "the Company", "the Trust" right before the verb), a holding verb before
   the number, at most 21 million BTC; when one report gives several quantities only the one in the sentence that names
   the balance-sheet date is taken, otherwise the report is skipped as ambiguous. The date is the one the sentence
   states (a later update in the same report counts with its own date), else the balance-sheet date; a sentence that
   only names a date more than a month before the balance-sheet date (history) is skipped.

Metrics (position, with_market): value at the latest close (quantity x price where a quantity is known, else the
reported fair value), share of market capitalisation, mNAV (market cap / crypto value) and the change of that share
for a 10 % move in the coin price.
"""
from __future__ import annotations

import logging
import re
from datetime import UTC, date, datetime, timedelta

import httpx

from app import sec_throttle

log = logging.getLogger("crypto.holdings")

FRAMES = "https://data.sec.gov/api/xbrl/frames/{taxonomy}/{concept}/USD/{period}.json"
# platform operators safeguard customers' crypto (SAB 121/122); their tagged fair value may hold customers' assets
SAFEGUARDING = ("srt", "SafeguardingAssetPlatformOperatorCryptoAsset")
BROKER_SIC = ("6211",)          # security brokers and dealers
FV, FV_CURRENT, FV_NONCURRENT, COST = "CryptoAssetFairValue", "CryptoAssetFairValueCurrent", "CryptoAssetFairValueNoncurrent", "CryptoAssetCost"
CONCEPTS = (FV, FV_CURRENT, FV_NONCURRENT, COST)
QUARTERS = 8
MAX_UNITS = {"BTC": 21_000_000, "ETH": 200_000_000}
SENSITIVITY_MOVE = 0.10


def quarters(today: date, n: int = QUARTERS) -> list[str]:
    """Frame periods of the last n completed calendar quarters, newest first ("CY2025Q3I"). Pure."""
    y, q = today.year, (today.month - 1) // 3       # the current quarter is not complete
    out = []
    for _ in range(n):
        if q == 0:
            y, q = y - 1, 4
        out.append(f"CY{y}Q{q}I")
        q -= 1
    return out


def combine_frames(frames: dict[str, list[dict]]) -> dict[tuple[int, str], dict]:
    """{concept: frame rows} of one period -> {(cik, end): holding}. Fair value: the total when tagged, else current plus
    noncurrent. Pure."""
    out: dict[tuple[int, str], dict] = {}
    for concept, rows in frames.items():
        for r in rows:
            k = (int(r["cik"]), r["end"])
            h = out.setdefault(k, {"cik": int(r["cik"]), "end": r["end"], "name": r.get("entityName"), "accn": r.get("accn"), "parts": {}})
            h["parts"][concept] = float(r["val"])
    for h in out.values():
        p = h["parts"]
        if FV in p:
            h["fair_value"] = p[FV]
        elif FV_CURRENT in p or FV_NONCURRENT in p:
            h["fair_value"] = p.get(FV_CURRENT, 0.0) + p.get(FV_NONCURRENT, 0.0)
        else:
            h["fair_value"] = None
        h["cost_basis"] = p.get(COST)
        h["concept"] = "+".join(c for c in CONCEPTS if c in p)
    return out


def _sec_get(url: str, ua: str) -> httpx.Response:
    sec_throttle.wait()
    return httpx.get(url, headers={"User-Agent": ua, "Accept-Encoding": "gzip, deflate"}, timeout=60)


def load_sec(conn, ua: str, today: date | None = None) -> int:
    today = today or datetime.now(UTC).date()
    ciks = {r["cik"]: r["id"] for r in conn.execute("select id::text, cik from companies where cik is not null").fetchall()}
    platforms = {r["cik"] for r in conn.execute("select cik from sec_company_meta where sic = any(%s)", (list(BROKER_SIC),)).fetchall()}
    by_period: dict[str, dict[str, list[dict]]] = {}
    for period in quarters(today):
        frames = {}
        for taxonomy, concept in [("us-gaap", c) for c in CONCEPTS] + [SAFEGUARDING]:
            r = _sec_get(FRAMES.format(taxonomy=taxonomy, concept=concept, period=period), ua)
            if r.status_code == 404:
                continue                                  # nobody tagged it for that quarter
            r.raise_for_status()
            frames[concept] = r.json().get("data") or []
        platforms |= {f"{int(x['cik']):010d}" for x in frames.pop(SAFEGUARDING[1], [])}
        by_period[period] = frames
    n = 0
    for frames in by_period.values():
        for (cik, _end), h in combine_frames(frames).items():
            cid = ciks.get(f"{cik:010d}")
            if not cid or (h["fair_value"] is None and h["cost_basis"] is None):
                continue
            fid = conn.execute("select id from filings where source_filing_id = %s limit 1", (h["accn"],)).fetchone()
            conn.execute(
                """insert into company_crypto_holdings (company_id, as_of, asset, fair_value, cost_basis, currency, source, concept, accession,
                                                        filing_id, platform_operator)
                   values (%s, %s, 'CRYPTO', %s, %s, 'USD', 'sec_xbrl', %s, %s, %s, %s)
                   on conflict (company_id, as_of, asset, source) do update set fair_value = excluded.fair_value,
                     cost_basis = excluded.cost_basis, concept = excluded.concept, accession = excluded.accession,
                     filing_id = excluded.filing_id, platform_operator = excluded.platform_operator, fetched_at = now()""",
                (cid, h["end"], h["fair_value"], h["cost_basis"], h["concept"], h["accn"], fid["id"] if fid else None, f"{cik:010d}" in platforms))
            n += 1
        conn.commit()
    return n


# ───────────────────────── report text ─────────────────────────

_QTY = r"(\d[\d.,\N{NO-BREAK SPACE} ]*\d|\d)"
_NOT_UNITS = r"(?!\s*(?:-|miners?|mining|ATMs?|machines?|prices?|treasury|Miner|Mining|Automaten|Kurs))"   # "3 bitcoin miners"
_EN = re.compile(r"\b(?:held|holds|hold|holding|owned|owns|own)\s+(?:(?:a total of|an aggregate of|aggregate|approximately|about|roughly|"
                 r"total|in total)\s+){0,3}" + _QTY + r"\s+(bitcoins?|btc|ether|eth)\b" + _NOT_UNITS, re.I)
# German word order puts the subject between verb and number ("hielt die Gesellschaft insgesamt 1.200 Bitcoin")
_DE = re.compile(r"\b(?:hielt|hielten|hält|halten|besaß|besitzt|besitzen|Bestand von)\s+(?:[^\W\d]+\.?\s+){0,4}"
                 + _QTY + r"\s+(Bitcoins?|BTC|Ether|ETH)\b" + _NOT_UNITS, re.I)
_ASSET = {"bitcoin": "BTC", "bitcoins": "BTC", "btc": "BTC", "ether": "ETH", "eth": "ETH"}
_MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
_MONTHS_DE = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember")


def parse_number(s: str, lang: str) -> float | None:
    """'640,031' -> 640031; German '1.200' -> 1200, '1.200,5' -> 1200.5; English '11.5' -> 11.5. Pure."""
    s = s.replace("\N{NO-BREAK SPACE}", "").replace(" ", "")
    thousands, decimal = (".", ",") if (lang or "").lower().startswith(("de", "fr", "es", "it", "nl")) else (",", ".")
    parts = s.split(decimal)
    if len(parts) > 2:
        return None
    groups = parts[0].split(thousands)
    if len(groups) > 1 and not all(len(g) == 3 for g in groups[1:]):
        return None                                       # "1,23,456": not a number we trust
    try:
        return float("".join(groups) + ("." + parts[1] if len(parts) == 2 else ""))
    except ValueError:
        return None


def date_phrases(d: date) -> list[str]:
    return [f"{_MONTHS_EN[d.month - 1]} {d.day}, {d.year}", f"{d.day} {_MONTHS_EN[d.month - 1]} {d.year}",
            f"{d.day}. {_MONTHS_DE[d.month - 1]} {d.year}", f"{d.day:02d}.{d.month:02d}.{d.year}"]


def _sentence(text: str, start: int, end: int) -> str:
    a = max(text.rfind(". ", 0, start), text.rfind("\n", 0, start))
    ends = [i for i in (text.find(". ", end), text.find("\n", end)) if i >= 0]
    b = min(ends) if ends else len(text)
    return re.sub(r"\s+", " ", text[a + 1:b + 1]).strip()[:400]


# the holder must be the reporting entity: "we", "the Company", "the Trust" ... shortly before the verb ("which owns
# 641,692 BTC" about another company, or "companies collectively holding" in a market overview, do not count)
_SUBJECT = re.compile(r"\b(we|our|us|the company|the trust|the fund|the group|the custodian|wir|die gesellschaft|der konzern|"
                      r"das unternehmen|die gruppe)\b", re.I)
_MONTH = {m.lower(): i + 1 for i, m in enumerate(_MONTHS_EN)} | {m.lower(): i + 1 for i, m in enumerate(_MONTHS_DE)} | {"maerz": 3}
_DATES = re.compile(r"\b(?:(?P<m1>[A-Z][a-zä]+) (?P<d1>\d{1,2}), (?P<y1>\d{4})|(?P<d2>\d{1,2})\.? (?P<m2>[A-Z][a-zä]+) (?P<y2>\d{4}))\b")
STALE_DAYS, LATER_DAYS = 31, 150     # a stated date this far before / after the balance-sheet date


def sentence_dates(s: str) -> list[date]:
    """Dates written out in a sentence ("December 31, 2025", "31 December 2025", "31. Dezember 2025"). Pure."""
    out = []
    for m in _DATES.finditer(s):
        mon = _MONTH.get((m["m1"] or m["m2"]).lower())
        try:
            if mon:
                out.append(date(int(m["y1"] or m["y2"]), mon, int(m["d1"] or m["d2"])))
        except ValueError:
            continue
    return out


def _as_of(sentence: str, period_end: date | None) -> date | None:
    """The date the quantity refers to: the one the sentence states (up to LATER_DAYS after the balance-sheet date: a
    later update in the same report), else the balance-sheet date. None when the sentence only names an old date. Pure."""
    ds = sentence_dates(sentence)
    if not period_end:
        return max(ds) if ds else None
    if not ds or period_end in ds:
        return period_end
    near = [d for d in ds if period_end - timedelta(days=STALE_DAYS) <= d <= period_end + timedelta(days=LATER_DAYS)]
    return max(near) if near else None


def quantities(text: str, lang: str, period_end: date | None) -> dict[str, tuple[float, str, date]]:
    """{asset: (quantity, sentence, as_of)} read from one report's text by the strict rule. Pure."""
    found: dict[str, dict[float, str]] = {}
    for rx in (_EN, _DE):
        for m in rx.finditer(text):
            asset = _ASSET.get(m.group(2).lower())
            q = parse_number(m.group(1), lang)
            if not asset or q is None or q <= 0 or q > MAX_UNITS[asset]:
                continue
            if not _SUBJECT.search(text[max(0, m.start() - 70):m.start(1)]):      # German: "hielt die Gesellschaft ..."
                continue
            found.setdefault(asset, {}).setdefault(q, _sentence(text, m.start(), m.end()))
    out = {}
    for asset, vals in found.items():
        if len(vals) > 1 and period_end:
            vals = {q: s for q, s in vals.items() if any(p in s for p in date_phrases(period_end))}
        if len(vals) != 1:
            continue                                      # several quantities and none (or several) at the balance-sheet date
        q, s = next(iter(vals.items()))
        as_of = _as_of(s, period_end)
        if as_of:
            out[asset] = (q, s, as_of)
    return out


TEXT_SQL = """
select f.id::text as filing_id, f.company_id::text as company_id, f.period_end, coalesce(f.language_code, 'en') as lang,
       string_agg(c.content, E'\\n' order by c.ordinal) as text
from filing_chunks c join filings f on f.id = c.filing_id
where c.tsv @@ to_tsquery('simple', 'bitcoin | bitcoins | ether | ethereum')
  and f.period_end >= current_date - interval '2 years' and f.withdrawn_at is null
group by f.id
order by f.period_end desc
limit %s"""


def load_text(conn, limit: int = 3000) -> int:
    n = 0
    for r in conn.execute(TEXT_SQL, (limit,)).fetchall():
        if not r["period_end"]:
            continue
        for asset, (q, sentence, as_of) in quantities(r["text"] or "", r["lang"], r["period_end"]).items():
            conn.execute(
                """insert into company_crypto_holdings (company_id, as_of, asset, quantity, source, concept, filing_id, excerpt)
                   values (%s, %s, %s, %s, 'report_text', 'text:holding-sentence', %s, %s)
                   on conflict (company_id, as_of, asset, source) do update set quantity = excluded.quantity,
                     filing_id = excluded.filing_id, excerpt = excluded.excerpt, fetched_at = now()""",
                (r["company_id"], as_of, asset, q, r["filing_id"], sentence))
            n += 1
    conn.commit()
    return n


def run(conn) -> dict:
    from app.core.source_keys import get_key
    out: dict = {}
    ua = get_key("SEC_USER_AGENT")
    if ua:
        try:
            out["sec_xbrl"] = load_sec(conn, ua)
        except httpx.HTTPError as e:
            conn.rollback()
            log.warning("SEC frames: %s", e)
            out["sec_xbrl_error"] = str(e)[:200]
    else:
        out["sec_xbrl"] = "skipped: SEC_USER_AGENT not set"
    out["report_text"] = load_text(conn)
    return out


# ───────────────────────── metrics (API) ─────────────────────────

def latest_closes(conn) -> dict[str, dict]:
    """Symbol -> latest close of the tracked (else best-ranked) asset with that symbol."""
    rows = conn.execute(
        """select distinct on (a.symbol) a.symbol, a.id, p.date, p.close_usd, p.provider
           from crypto_assets a join lateral (select date, close_usd, provider from crypto_prices p where p.asset_id = a.id
                                              order by date desc limit 1) p on true
           order by a.symbol, a.tracked desc, a.rank nulls last""").fetchall()
    return {r["symbol"]: dict(r) for r in rows}


def fx_rate(conn, frm: str, to: str) -> float | None:
    """Units of 'to' per unit of 'frm' from the latest ECB reference rates (fx_rates, per EUR)."""
    frm, to = (frm or "").upper()[:3], (to or "").upper()[:3]
    if frm == to:
        return 1.0
    rows = {r["currency"]: float(r["rate"]) for r in conn.execute(
        """select distinct on (currency) currency, rate from fx_rates where base = 'EUR' and currency = any(%s)
           order by currency, day desc""", ([frm, to],)).fetchall()}
    rows["EUR"] = 1.0
    if frm in rows and to in rows and rows[frm]:
        return rows[to] / rows[frm]
    return None


def position(rows: list[dict], closes: dict[str, dict]) -> dict | None:
    """The latest holding of one company valued now. rows: its holdings. Pure."""
    if not rows:
        return None
    as_of = max(r["as_of"] for r in rows)
    latest = [r for r in rows if r["as_of"] == as_of]
    priced = [(r, closes.get(r["asset"])) for r in latest if r["quantity"] and r["asset"] in closes]
    if priced:
        return {"as_of": as_of, "value_usd": sum(r["quantity"] * c["close_usd"] for r, c in priced), "basis": "quantity_x_latest_close",
                "price_date": max(c["date"] for _, c in priced),
                "assets": [{"asset": r["asset"], "quantity": r["quantity"], "close_usd": c["close_usd"]} for r, c in priced]}
    reported = [r for r in latest if r["fair_value"] is not None]
    total = [r for r in reported if r["asset"] == "CRYPTO"]
    if total:            # 'CRYPTO' is the reported total of all digital assets (XBRL frames): it alone, never added to parts
        reported = total[:1]
    if reported:
        # every asset reported on that date counts (not only the first row); a value in another currency than USD makes
        # the sum unknown rather than wrong
        usd = all((r["currency"] or "USD") == "USD" for r in reported)
        return {"as_of": as_of, "value_usd": sum(r["fair_value"] for r in reported) if usd else None, "basis": "reported_fair_value",
                "price_date": None,
                "assets": [{"asset": r["asset"], "quantity": r["quantity"], "fair_value": r["fair_value"], "currency": r["currency"] or "USD"}
                           for r in reported]}
    return None


def with_market(p: dict | None, market_cap: float | None, mcap_currency: str | None, usd_to_mcap: float | None) -> dict | None:
    """Adds share of market cap, mNAV and the 10 % sensitivity. Pure."""
    if p is None:
        return None
    p = dict(p, market_cap=market_cap, market_cap_currency=mcap_currency, share_of_market_cap=None, mnav=None, sensitivity_10pct=None)
    if p.get("value_usd") and market_cap and usd_to_mcap:
        v = p["value_usd"] * usd_to_mcap
        p["share_of_market_cap"] = v / market_cap
        p["mnav"] = market_cap / v
        p["sensitivity_10pct"] = SENSITIVITY_MOVE * v / market_cap
    return p
