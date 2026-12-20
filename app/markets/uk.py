"""United Kingdom: Companies House numbers for UK issuers, accounts filed at Companies House, and the FTSE 100 gap report.

    .venv/bin/python -m app.markets uk link [--limit N]      # company numbers from GLEIF (no key)
    .venv/bin/python -m app.markets uk gaps                  # FTSE 100: who has figures, who does not
    .venv/bin/python -m app.markets uk accounts [--limit N] [--all]   # accounts via the Companies House API (key)

Listed UK issuers publish their annual financial report in ESEF through the FCA's National Storage Mechanism, and
filings.xbrl.org already republishes those reports (country GB), so the ESEF pipeline covers them. This module adds what
is missing:
1. `link`: the Companies House company number of every UK company with an LEI, read from the LEI record
   (GLEIF field registeredAs, registration authority RA000585 = Companies House). GLEIF data is CC0; no key needed.
2. `accounts`: for UK companies without current figures, the latest accounts filing at Companies House
   (filing history, category accounts). If the document is inline XBRL (application/xhtml+xml), its tagged facts
   are read with the same IFRS concept map as ESEF, plus a short FRS 102 map; PDF-only accounts are recorded as a
   filing without values. Companies House API: free key (COMPANIES_HOUSE_API_KEY), HTTP basic auth with the key as
   user name, 600 requests per 5 minutes. Data: Open Government Licence v3.0.

The FCA National Storage Mechanism is not read: filings.xbrl.org already carries its ESEF reports, and the NSM website
offers no documented API.
"""
from __future__ import annotations

import re
import sys
from datetime import date, datetime, timezone

from lxml import etree

from app.db import connect
from app.markets import (Throttle, Value, add_identifier, client, finish_filing, missing_key, source_id, store_values,
                         upsert_filing)

CH_API = "https://api.company-information.service.gov.uk"
CH_DOC = "https://document-api.company-information.service.gov.uk"
KEY = "COMPANIES_HOUSE_API_KEY"
GLEIF = "https://api.gleif.org/api/v1/lei-records"
RA_COMPANIES_HOUSE = "RA000585"

FRS_MAP = {  # FRS 102 / UK GAAP taxonomy (core) for accounts that do not use IFRS
    "TurnoverRevenue": "revenue", "GrossProfitLoss": "gross_profit", "OperatingProfitLoss": "operating_income",
    "ProfitLossOnOrdinaryActivitiesBeforeTax": "profit_before_tax", "ProfitLoss": "net_income",
    "CurrentAssets": "total_current_assets", "Equity": "total_equity", "NetAssetsLiabilities": "total_equity",
    "CashBankOnHand": "cash", "TotalAssets": "total_assets",
}
IX = "http://www.xbrl.org/2013/inlineXBRL"
XBRLI = "http://www.xbrl.org/2003/instance"


# ---------------------------------------------------------------- 1. company numbers (GLEIF, no key)

def link(limit: int | None = None) -> dict:
    """Store uk_company_number for UK companies with an LEI that have none yet."""
    stats = {"checked": 0, "linked": 0, "not_companies_house": 0}
    throttle = Throttle(2.0)
    with client() as http, connect() as conn:
        src = source_id(conn, "uk_companies_house")
        rows = conn.execute(
            """select c.id, c.name, c.lei from companies c
               where c.country_code = 'GB' and c.lei is not null and c.merged_into_id is null
                 and not exists (select 1 from company_identifiers ci where ci.company_id = c.id and ci.scheme = 'uk_company_number')
               order by exists (select 1 from index_members im where im.company_id = c.id) desc, c.name
               limit %s""", (limit or 100000,)).fetchall()
        for r in rows:
            throttle.wait()
            stats["checked"] += 1
            try:
                resp = http.get(f"{GLEIF}/{r['lei']}")
                resp.raise_for_status()
            except Exception as e:  # noqa: BLE001
                print(f"  {r['name']}: GLEIF {e.__class__.__name__}")
                continue
            ent = resp.json()["data"]["attributes"]["entity"]
            number = company_number(ent)
            if not number:
                stats["not_companies_house"] += 1
                continue
            add_identifier(conn, r["id"], "uk_company_number", number, src)
            conn.commit()
            stats["linked"] += 1
    return stats


def company_number(entity: dict) -> str | None:
    """Companies House number from a GLEIF entity block, normalised to 8 characters (leading zeros, SC/NI prefixes)."""
    ra = (entity.get("registeredAt") or {}).get("id")
    num = (entity.get("registeredAs") or "").strip().upper().replace(" ", "")
    if ra != RA_COMPANIES_HOUSE or not num:
        return None
    m = re.fullmatch(r"([A-Z]{2})?(\d{1,8})", num)
    if not m:
        return None
    prefix, digits = m.group(1) or "", m.group(2)
    return prefix + digits.zfill(8 - len(prefix))


# ---------------------------------------------------------------- 2. FTSE 100 gaps (database only)

def gaps() -> dict:
    with connect() as conn:
        rows = conn.execute(
            """select im.name_as_listed as name, c.slug,
                      exists (select 1 from filings f join sources s on s.id = f.source_id
                              where f.company_id = c.id and s.key = 'xbrl_org_esef') as esef,
                      (select max(fiscal_year) from financial_values v where v.company_id = c.id and v.known_to is null
                         and v.line_item_code in ('total_assets', 'revenue', 'net_income') and v.fiscal_period = 'FY') as latest_fy,
                      (select value from company_identifiers ci where ci.company_id = c.id and ci.scheme = 'uk_company_number'
                         limit 1) as company_number
               from index_members im join companies c on c.id = im.company_id
               where im.index_code = 'UKX' order by latest_fy nulls first, im.name_as_listed""").fetchall()
    have = [r for r in rows if r["latest_fy"]]
    return {"members": len(rows), "with_figures": len(have), "esef_filings": sum(r["esef"] for r in rows),
            "with_company_number": sum(bool(r["company_number"]) for r in rows),
            "missing": [{"name": r["name"], "esef": r["esef"], "company_number": r["company_number"]}
                        for r in rows if not r["latest_fy"]]}


# ---------------------------------------------------------------- 3. accounts at Companies House (key)

def parse_ixbrl(xhtml: bytes, concepts: dict[str, str]) -> list[Value]:
    """Tagged numeric facts of an inline XBRL document -> values (plain contexts only, no dimensions)."""
    root = etree.fromstring(xhtml, parser=etree.XMLParser(recover=True, huge_tree=True))
    contexts: dict[str, tuple[date | None, date]] = {}
    for c in root.iter(f"{{{XBRLI}}}context"):
        if c.find(f".//{{{XBRLI}}}segment") is not None or c.find(f".//{{{XBRLI}}}scenario") is not None:
            continue
        p = c.find(f"{{{XBRLI}}}period")
        if p is None:
            continue
        inst, start, end = (p.findtext(f"{{{XBRLI}}}{t}") for t in ("instant", "startDate", "endDate"))
        try:
            contexts[c.get("id")] = (date.fromisoformat(start) if start else None, date.fromisoformat(inst or end))
        except (TypeError, ValueError):
            continue
    units = {}
    for u in root.iter(f"{{{XBRLI}}}unit"):
        measure = u.findtext(f"{{{XBRLI}}}measure") or ""
        units[u.get("id")] = measure.split(":")[-1].upper()
    out: list[Value] = []
    for f in root.iter(f"{{{IX}}}nonFraction"):
        name = f.get("name") or ""
        prefix, _, local = name.partition(":")
        code = concepts.get(local) if prefix == "ifrs-full" else FRS_MAP.get(local) if prefix in ("core", "uk-core", "frs-core") else None
        ctx = contexts.get(f.get("contextRef") or "")
        if not code or not ctx:
            continue
        text = "".join(f.itertext()).strip()
        if f.get("{http://www.w3.org/2001/XMLSchema-instance}nil") == "true" or not text:
            continue
        num = re.sub(r"[^\d.]", "", text.replace(",", "") if "comma" not in (f.get("format") or "") else text.replace(".", "").replace(",", "."))
        if not num:
            continue
        value = float(num) * 10 ** int(f.get("scale") or 0)
        if f.get("sign") == "-":
            value = -value
        start, end = ctx
        currency = units.get(f.get("unitRef") or "", "GBP")
        out.append(Value(code=code, fiscal_year=end.year, period_end=end, value=value,
                         currency=currency if len(currency) == 3 else "GBP",
                         standard="ifrs" if prefix == "ifrs-full" else "local_gaap", concept=name, period_start=start))
    return out


def accounts(limit: int | None = None, include_covered: bool = False) -> dict:
    if missing_key(KEY, "Companies House (UK)"):
        return {"skipped": f"no {KEY}"}
    from app.core.source_keys import get_key
    from app.markets.edinet import _ifrs_full_map
    key = get_key(KEY)
    throttle = Throttle(1.5)  # 600 requests per 5 minutes = 2/s; stay below
    stats = {"companies": 0, "filings": 0, "values": 0, "pdf_only": 0, "errors": 0}
    concepts = _ifrs_full_map()
    with client() as http, connect() as conn:
        http.auth = (key, "")
        src = source_id(conn, "uk_companies_house")
        rows = conn.execute(
            f"""select c.id, c.name, ci.value as number from companies c
                join company_identifiers ci on ci.company_id = c.id and ci.scheme = 'uk_company_number'
                where c.merged_into_id is null
                  {'' if include_covered else "and not exists (select 1 from financial_values v where v.company_id = c.id and v.known_to is null)"}
                order by exists (select 1 from index_members im where im.company_id = c.id and im.index_code = 'UKX') desc, c.name
                limit %s""", (limit or 100,)).fetchall()
        for r in rows:
            try:
                throttle.wait()
                hist = http.get(f"{CH_API}/company/{r['number']}/filing-history",
                                params={"category": "accounts", "items_per_page": 5})
                hist.raise_for_status()
                items = [i for i in hist.json().get("items") or [] if (i.get("type") or "").startswith("AA")]
                if not items:
                    continue
                item = items[0]
                filed = datetime.fromisoformat(item["date"]).replace(tzinfo=timezone.utc)
                made_up = (item.get("description_values") or {}).get("made_up_date")
                period_end = date.fromisoformat(made_up) if made_up else None
                fid = upsert_filing(conn, company_id=r["id"], src=src, source_filing_id=item["transaction_id"],
                                    url=f"https://find-and-update.company-information.service.gov.uk/company/{r['number']}/filing-history",
                                    title=f"Annual accounts filed at Companies House{f', made up to {period_end}' if period_end else ''}",
                                    released_at=filed, fiscal_year=period_end.year if period_end else None,
                                    period_end=period_end, form=item.get("type"), language="en", precision="day")
                stats["filings"] += 1
                meta_url = (item.get("links") or {}).get("document_metadata")
                values: list[Value] = []
                if meta_url:
                    throttle.wait()
                    meta = http.get(meta_url if meta_url.startswith("http") else f"{CH_DOC}{meta_url}")
                    meta.raise_for_status()
                    resources = meta.json().get("resources") or {}
                    if "application/xhtml+xml" in resources:
                        throttle.wait()
                        doc = http.get(meta.json()["links"]["document"], headers={"Accept": "application/xhtml+xml"})
                        doc.raise_for_status()
                        values = parse_ixbrl(doc.content, concepts)
                    else:
                        stats["pdf_only"] += 1
                own = period_end.year if period_end else None
                n = store_values(conn, company_id=r["id"], filing_id=fid, values=values, known_from=filed, own_fiscal_year=own)
                finish_filing(conn, fid, r["id"], n, f"Companies House accounts ({'inline XBRL' if values else 'PDF only'}): {n} values")
                conn.commit()
                stats["companies"] += 1
                stats["values"] += n
                print(f"  {r['name']} ({r['number']}): {n} values")
            except Exception as e:  # noqa: BLE001
                conn.rollback()
                print(f"  {r['name']}: {e.__class__.__name__}: {e}")
                stats["errors"] += 1
    return stats


if __name__ == "__main__":
    from app.markets.__main__ import main
    main(["uk", *sys.argv[1:]])
