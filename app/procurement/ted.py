"""EU contract award notices from the TED API v3 (Publications Office of the EU; reuse with acknowledgement).

One publication day per request series (expert query on publication-date, iteration pagination). Incremental: the days
since the last run up to yesterday. Backfill: one day after another back to PROCUREMENT_SINCE, never before eForms
(25 October 2023: older notices carry no winners in the search API).

Each distinct winner of a notice becomes one award row. The notice value is attributed only when the notice names one
winner; with several winners the value stays in notice_amount and amount is empty (TED's search fields do not say which
lot value belongs to which winner).
"""
from __future__ import annotations

import time
from datetime import date, timedelta

from app.procurement import TED_EFORMS_FROM, get_state, iso2_map, save_state
from app.procurement.match import norm_name
from app.procurement.usaspending import store

API = "https://api.ted.europa.eu/v3/notices/search"
NOTICE_URL = "https://ted.europa.eu/en/notice/-/detail/{}"
NOTICE_TYPES = ("can-standard", "can-social", "can-desg", "can-tran")
FIELDS = ["publication-number", "notice-type", "publication-date", "buyer-name", "buyer-country", "winner-name", "winner-country",
          "winner-identifier", "total-value", "total-value-cur", "result-value-notice", "result-value-cur-notice", "notice-title",
          "classification-cpv", "contract-conclusion-date", "winner-decision-date"]
PAGE = 250
MIN_VALUE = 100.0   # "1" or "0.01": placeholders for a value the buyer did not want to publish


def query(day: date) -> str:
    return f"notice-type IN ({' '.join(NOTICE_TYPES)}) AND publication-date={day.strftime('%Y%m%d')}"


def search_body(day: date, token: str | None) -> dict:
    body = {"query": query(day), "fields": FIELDS, "limit": PAGE, "scope": "ALL", "paginationMode": "ITERATION"}
    if token:
        body["iterationNextToken"] = token
    else:
        body["page"] = 1
    return body


def _first_lang(v) -> list[str]:
    """Values of a multilingual field: the English list if there is one, else the first language's."""
    if isinstance(v, dict):
        if not v:
            return []
        vals = v.get("eng") or next(iter(v.values()))
        return [vals] if isinstance(vals, str) else list(vals or [])
    if isinstance(v, str):
        return [v]
    return list(v or [])


def _distinct(xs) -> list:
    out = []
    for x in xs:
        if x not in (None, "") and x not in out:
            out.append(x)
    return out


def _day(v) -> date | None:
    vals = v if isinstance(v, list) else [v]
    days = []
    for x in vals:
        try:
            days.append(date.fromisoformat(str(x)[:10]))
        except (ValueError, TypeError):
            continue
    return min(days) if days else None


def _num(v) -> float | None:
    if isinstance(v, list):
        v = v[0] if len(v) == 1 else None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f >= MIN_VALUE else None


def _cur(v) -> str | None:
    vals = _distinct(v if isinstance(v, list) else [v])
    return vals[0].upper()[:3] if len(vals) == 1 and isinstance(vals[0], str) else None


def parse_notice(n: dict, iso2: dict[str, str]) -> list[tuple[dict, dict]]:
    """(supplier, award) per distinct winner of one notice; [] for a notice without a winner."""
    pub = n.get("publication-number")
    names = _distinct(x.strip() for x in _first_lang(n.get("winner-name")) if isinstance(x, str))
    if not pub or not names:
        return []
    countries = [iso2.get(str(c).upper()) for c in (n.get("winner-country") or [])]
    ids = _distinct(str(x).strip() for x in (n.get("winner-identifier") or []))
    distinct_cc = _distinct(countries)
    single = len(names) == 1
    if single:
        value = _num(n.get("result-value-notice")) or _num(n.get("total-value"))
        currency = _cur(n.get("result-value-cur-notice")) or _cur(n.get("total-value-cur"))
    else:
        value = None
        currency = _cur(n.get("result-value-cur-notice")) or _cur(n.get("total-value-cur"))
    notice_total = None if single else (_num(n.get("result-value-notice")) or _num(n.get("total-value")))
    published = _day(n.get("publication-date"))
    awarded = _day(n.get("winner-decision-date")) or _day(n.get("contract-conclusion-date")) or published
    if awarded is None:
        return []
    buyers = _first_lang(n.get("buyer-name"))
    buyer_cc = _distinct(iso2.get(str(c).upper()) for c in (n.get("buyer-country") or []))
    cpv = _distinct(n.get("classification-cpv") or [])
    title = _first_lang(n.get("notice-title"))
    out = []
    for i, name in enumerate(names):
        if single or len(countries) == len(names):
            cc = countries[i] if len(countries) == len(names) else (distinct_cc[0] if len(distinct_cc) == 1 else None)
        else:
            cc = distinct_cc[0] if len(distinct_cc) == 1 else None
        nn = norm_name(name)
        supplier = {"source": "ted", "supplier_key": f"{cc or '--'}|{nn}", "name": name, "name_norm": nn, "country_code": cc,
                    "identifiers": (ids if single else ([ids[i]] if len(ids) == len(names) else None)) or None}
        award = {"source": "ted", "award_key": f"{pub}#{i}", "award_ref": pub, "title": (title[0][:300] if title else None),
                 "buyer_name": buyers[0] if buyers else None, "buyer_country": buyer_cc[0] if len(buyer_cc) == 1 else None,
                 "agency": buyers[0] if buyers else None, "category_scheme": "cpv" if cpv else None,
                 "category_code": cpv[0] if cpv else None, "category_label": None, "award_date": awarded, "end_date": None,
                 "amount": round(value, 2) if value is not None else None, "currency": currency,
                 "amount_basis": "notice_total" if value is not None else "none",
                 "notice_amount": round(notice_total, 2) if notice_total is not None else None, "winners": len(names),
                 "source_url": NOTICE_URL.format(pub), "source_modified": None}
        out.append((supplier, award))
    return out


def fetch_day(http, conn, iso2, day: date) -> int:
    n, token, seen = 0, None, 0
    while True:
        body = http.post(API, json=search_body(day, token)).json()
        notices = body.get("notices") or []
        seen += len(notices)
        pairs = [p for x in notices for p in parse_notice(x, iso2)]
        n += store(conn, pairs)
        token = body.get("iterationNextToken")
        if not notices or not token or seen >= (body.get("totalNoticeCount") or 0):
            return n


def run(conn, http, since: date, deadline: float, today: date | None = None) -> dict:
    today = today or date.today()
    iso2 = iso2_map(conn)
    floor = max(since, TED_EFORMS_FROM)
    st = get_state(conn, "ted")
    covered_to = st["covered_to"] or today - timedelta(days=8)
    covered_from = st["covered_from"] or today - timedelta(days=7)
    stats = {"incremental": 0, "backfill": 0}
    d = covered_to + timedelta(days=1)
    while d < today and time.monotonic() < deadline:     # today's edition may still grow: read tomorrow
        stats["incremental"] += fetch_day(http, conn, iso2, d)
        covered_to = d
        save_state(conn, "ted", covered_to=covered_to, covered_from=covered_from)
        d += timedelta(days=1)
    while covered_from > floor and time.monotonic() < deadline:
        day = covered_from - timedelta(days=1)
        stats["backfill"] += fetch_day(http, conn, iso2, day)
        covered_from = day
        save_state(conn, "ted", covered_from=covered_from)
    stats.update(covered_from=covered_from.isoformat(), covered_to=covered_to.isoformat())
    return stats
