"""US federal contract awards from the USAspending API (public domain, no key; see app/procurement/__init__.py).

Incremental: awards modified on each day since the last run (date_type last_modified_date), so new awards and changed
amounts of older ones arrive. Backfill: awards signed in seven-day windows going back to PROCUREMENT_SINCE (date_signed).
Only contracts (award types A-D) of at least PROCUREMENT_US_MIN_AMOUNT USD. Recipient profiles (parents, location) are
read once per recipient.
"""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta

from app.procurement import env_float, get_state, iso2_map, save_state
from app.procurement.match import norm_name

API = "https://api.usaspending.gov/api/v2"
AWARD_URL = "https://www.usaspending.gov/award/{}"
CONTRACT_TYPES = ["A", "B", "C", "D"]   # BPA call, purchase order, delivery order, definitive contract
FIELDS = ["Award ID", "Recipient Name", "Recipient UEI", "recipient_id", "Award Amount", "Awarding Agency", "Awarding Sub Agency",
          "Start Date", "End Date", "Last Modified Date", "Base Obligation Date", "Contract Award Type", "NAICS", "PSC",
          "generated_internal_id", "Recipient Location", "Description"]
PAGE = 100


def min_amount() -> float:
    return env_float("PROCUREMENT_US_MIN_AMOUNT", 1_000_000)


def search_body(start: date, end: date, date_type: str, page: int, lower: float) -> dict:
    return {"filters": {"award_type_codes": CONTRACT_TYPES,
                        "time_period": [{"start_date": start.isoformat(), "end_date": end.isoformat(), "date_type": date_type}],
                        "award_amounts": [{"lower_bound": lower}]},
            "fields": FIELDS, "limit": PAGE, "page": page, "sort": "Award Amount", "order": "desc"}


def _d(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _ts(v) -> datetime | None:
    try:
        return datetime.fromisoformat(str(v).replace(" ", "T")) if v else None
    except ValueError:
        return None


def parse_award(row: dict, iso2: dict[str, str]) -> tuple[dict, dict] | None:
    """(supplier, award) of one search result; None without a recipient or an award id."""
    gid, name = row.get("generated_internal_id"), (row.get("Recipient Name") or "").strip()
    if not gid or not name:
        return None
    loc = row.get("Recipient Location") or {}
    cc = iso2.get((loc.get("location_country_code") or "").upper())
    uei = (row.get("Recipient UEI") or "").strip().upper() or None
    rid = row.get("recipient_id")
    supplier = {"source": "usaspending", "supplier_key": uei or rid or f"name:{norm_name(name)}", "name": name,
                "name_norm": norm_name(name), "country_code": cc, "uei": uei, "identifiers": [rid] if rid else None}
    naics, psc = row.get("NAICS") or {}, row.get("PSC") or {}
    if isinstance(naics, dict) and naics.get("code"):
        scheme, code, label = "naics", naics.get("code"), naics.get("description")
    elif isinstance(psc, dict) and psc.get("code"):
        scheme, code, label = "psc", psc.get("code"), psc.get("description")
    else:
        scheme = code = label = None
    signed = _d(row.get("Base Obligation Date")) or _d(row.get("Start Date"))
    if signed is None:
        return None
    amount = row.get("Award Amount")
    award = {"source": "usaspending", "award_key": gid, "award_ref": row.get("Award ID"),
             "title": (row.get("Description") or "")[:500] or None, "buyer_name": row.get("Awarding Sub Agency"),
             "buyer_country": "US", "agency": row.get("Awarding Agency"), "category_scheme": scheme, "category_code": code,
             "category_label": (label or "").capitalize() or None, "award_date": signed, "end_date": _d(row.get("End Date")),
             "amount": round(float(amount), 2) if amount is not None else None, "currency": "USD",
             "amount_basis": "obligated", "notice_amount": None, "winners": 1, "source_url": AWARD_URL.format(gid),
             "source_modified": _ts(row.get("Last Modified Date"))}
    return supplier, award


def parse_recipient(p: dict, iso2: dict[str, str]) -> dict:
    """Parents and location of a recipient profile (GET /recipient/{id}/)."""
    parents = []
    for x in p.get("parents") or []:
        if x.get("parent_name") and not any(y["name"] == x["parent_name"] and y["uei"] == x.get("parent_uei") for y in parents):
            parents.append({"name": x["parent_name"], "uei": x.get("parent_uei")})
    if not parents and p.get("parent_name"):
        parents = [{"name": p["parent_name"], "uei": p.get("parent_uei")}]
    loc = p.get("location") or {}
    return {"parent_name": p.get("parent_name"), "parent_uei": p.get("parent_uei"), "parents": parents,
            "country_code": iso2.get((loc.get("country_code") or "").upper())}


# ───────────────────────── storage ─────────────────────────

def upsert_supplier(conn, s: dict) -> int:
    from psycopg.types.json import Jsonb
    return conn.execute(
        """insert into procurement_suppliers (source, supplier_key, name, name_norm, country_code, uei, identifiers, parents,
                                              parent_name, parent_uei)
           values (%(source)s, %(supplier_key)s, %(name)s, %(name_norm)s, %(country_code)s, %(uei)s, %(identifiers)s, %(parents)s,
                   %(parent_name)s, %(parent_uei)s)
           on conflict (source, supplier_key) do update set
             name = excluded.name, name_norm = excluded.name_norm,
             country_code = coalesce(procurement_suppliers.country_code, excluded.country_code),
             identifiers = coalesce(excluded.identifiers, procurement_suppliers.identifiers),
             match_status = case when procurement_suppliers.name_norm is distinct from excluded.name_norm then 'pending'
                                 else procurement_suppliers.match_status end,
             updated_at = case when procurement_suppliers.name_norm is distinct from excluded.name_norm then now()
                               else procurement_suppliers.updated_at end
           returning id""",
        {"uei": None, "identifiers": None, "parent_name": None, "parent_uei": None, "country_code": None, **s,
         "parents": Jsonb(s["parents"]) if s.get("parents") else None}).fetchone()["id"]


def upsert_award(conn, a: dict, supplier_id: int) -> None:
    conn.execute(
        """insert into procurement_awards (source, award_key, supplier_id, award_ref, title, buyer_name, buyer_country, agency,
               category_scheme, category_code, category_label, award_date, end_date, amount, currency, amount_basis,
               notice_amount, winners, source_url, source_modified)
           values (%(source)s, %(award_key)s, %(supplier_id)s, %(award_ref)s, %(title)s, %(buyer_name)s, %(buyer_country)s, %(agency)s,
               %(category_scheme)s, %(category_code)s, %(category_label)s, %(award_date)s, %(end_date)s, %(amount)s, %(currency)s,
               %(amount_basis)s, %(notice_amount)s, %(winners)s, %(source_url)s, %(source_modified)s)
           on conflict (source, award_key) do update set
             supplier_id = excluded.supplier_id, award_ref = excluded.award_ref, title = excluded.title,
             buyer_name = excluded.buyer_name, agency = excluded.agency, category_scheme = excluded.category_scheme,
             category_code = excluded.category_code, category_label = excluded.category_label, award_date = excluded.award_date,
             end_date = excluded.end_date, amount = excluded.amount, currency = excluded.currency,
             amount_basis = excluded.amount_basis, notice_amount = excluded.notice_amount, winners = excluded.winners,
             source_url = excluded.source_url, source_modified = excluded.source_modified, fetched_at = now()""",
        {**a, "supplier_id": supplier_id})


def store(conn, pairs: list[tuple[dict, dict]]) -> int:
    ids: dict[str, int] = {}
    for s, a in pairs:
        if s["supplier_key"] not in ids:
            ids[s["supplier_key"]] = upsert_supplier(conn, s)
        upsert_award(conn, a, ids[s["supplier_key"]])
    conn.commit()
    return len(pairs)


# ───────────────────────── run ─────────────────────────

def fetch_window(http, conn, iso2, start: date, end: date, date_type: str, lower: float) -> int:
    n, page = 0, 1
    while True:
        body = http.post(f"{API}/search/spending_by_award/", json=search_body(start, end, date_type, page, lower)).json()
        pairs = [p for p in (parse_award(r, iso2) for r in body.get("results") or []) if p]
        n += store(conn, pairs)
        if not (body.get("page_metadata") or {}).get("hasNext"):
            return n
        page += 1


def fetch_details(http, conn, iso2, limit: int, deadline: float) -> int:
    """Recipient profiles of suppliers not read yet (the parents decide the link); the supplier is matched again."""
    from psycopg.types.json import Jsonb
    rows = conn.execute(
        """select s.id, s.identifiers from procurement_suppliers s where s.source = 'usaspending' and s.details_at is null
             and s.identifiers is not null
           order by (select coalesce(sum(a.amount), 0) from procurement_awards a where a.supplier_id = s.id) desc limit %s""",
        (limit,)).fetchall()
    n = 0
    for r in rows:
        if time.monotonic() > deadline:
            break
        rid = r["identifiers"][0]
        try:
            d = parse_recipient(http.get(f"{API}/recipient/{rid}/").json(), iso2)
        except Exception as e:  # noqa: BLE001 - one recipient must not stop the run
            if getattr(getattr(e, "response", None), "status_code", None) == 404:
                conn.execute("update procurement_suppliers set details_at = now() where id = %s", (r["id"],))
                continue
            print(f"  recipient {rid} failed: {e}")
            continue
        conn.execute(
            """update procurement_suppliers set parent_name = %s, parent_uei = %s, parents = %s,
                      country_code = coalesce(%s, country_code), details_at = now(), match_status = 'pending', updated_at = now()
               where id = %s""",
            (d["parent_name"], d["parent_uei"], Jsonb(d["parents"]) if d["parents"] else None, d["country_code"], r["id"]))
        n += 1
        if n % 50 == 0:
            conn.commit()
    conn.commit()
    return n


def run(conn, http, since: date, deadline: float, today: date | None = None, details_limit: int = 2000) -> dict:
    today = today or date.today()
    iso2 = iso2_map(conn)
    lower = min_amount()
    st = get_state(conn, "usaspending")
    covered_to = st["covered_to"] or today - timedelta(days=8)
    covered_from = st["covered_from"] or today - timedelta(days=7)
    stats = {"incremental": 0, "backfill": 0, "details": 0}
    d = covered_to                                   # the last day again: it may have been read before it ended
    while d <= today and time.monotonic() < deadline:
        stats["incremental"] += fetch_window(http, conn, iso2, d, d, "last_modified_date", lower)
        covered_to = d
        save_state(conn, "usaspending", covered_to=covered_to, covered_from=covered_from)
        d += timedelta(days=1)
    while covered_from > since and time.monotonic() < deadline:
        end = covered_from - timedelta(days=1)
        start = max(since, end - timedelta(days=6))
        stats["backfill"] += fetch_window(http, conn, iso2, start, end, "date_signed", lower)
        covered_from = start
        save_state(conn, "usaspending", covered_from=covered_from)
    stats["details"] = fetch_details(http, conn, iso2, details_limit, deadline)
    stats.update(covered_from=covered_from.isoformat(), covered_to=covered_to.isoformat(), min_amount_usd=lower)
    return stats
