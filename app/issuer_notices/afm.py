"""Managers' transactions and major holdings of issuers supervised by the Dutch AFM (home member state NL).

    .venv/bin/python -m app.issuer_notices --source afm [--afm-details 400] [--max-minutes 45]

Source (checked 2026-12-01): AFM public registers, https://www.afm.nl/en/sector/registers/meldingenregisters
- "Transacties leidinggevenden (MAR 19)": XML export (notification id, issuer LEI, person, position, date) at
  /export.aspx?type=0ee836dc-5520-459d-bcf4-a4a689de6614&format=xml; prices and volumes are on each register entry's
  detail page (/details?id=<notification id>), read once per notification.
- "Substantiële deelnemingen": CSV export (date, issuer, holder, capital and voting-rights percentages) at
  /export.aspx?type=1331d46f-3fb6-4a36-b903-9584972675af&format=csv (about 115 MB, read whole).
robots.txt of www.afm.nl allows everything except /sitecore. Terms ("About this website", Copyright): "The information
on this website may only be copied and/or distributed in whole or in part ... with the explicit acknowledgement of the
AFM as the source" - every row keeps source = afm and the API names the AFM as source.
Issuers are matched by LEI (MAR 19 export) and, for the holdings export which has no LEI, by the issuer name the
MAR 19 export pairs with that LEI or by a unique normalised company name. Covers e.g. Airbus SE and QIAGEN N.V. (DAX).
"""
from __future__ import annotations

import time
from datetime import date

import httpx

from app import ingest_ir
from app.ingest_ir import download, robots_allows
from app.issuer_notices import parse as P
from app.issuer_notices.ir import insert_dd, insert_vr

BASE = "https://www.afm.nl"
MAR19_XML = BASE + "/export.aspx?type=0ee836dc-5520-459d-bcf4-a4a689de6614&format=xml"
MAR19_DETAIL = BASE + "/en/sector/registers/meldingenregisters/transacties-leidinggevenden-mar19-/details?id={id}"
SUBST_CSV = BASE + "/export.aspx?type=1331d46f-3fb6-4a36-b903-9584972675af&format=csv"
SUBST_PAGE = BASE + "/en/sector/registers/meldingenregisters/substantiele-deelnemingen"
LEGAL_TOKENS = {"nv", "n", "v", "se", "plc", "sa", "s", "a", "ag", "bv", "b", "limited", "ltd", "inc", "the", "holding", "holdings",
                "group", "company", "co", "corporation", "corp"}


def company_key(name: str) -> str:
    """Name without legal-form words: 'QIAGEN N.V.' and 'Qiagen NV' give the same key."""
    return " ".join(w for w in P.name_key(name).split() if w not in LEGAL_TOKENS)


def _company_maps(conn) -> tuple[dict[str, str], dict[str, str]]:
    by_lei = {r["lei"]: r["id"] for r in conn.execute(
        "select lei, id::text from companies where lei is not null and merged_into_id is null").fetchall()}
    names: dict[str, set[str]] = {}
    for r in conn.execute("select id::text, name, legal_name from companies where merged_into_id is null").fetchall():
        for n in {r["name"], r["legal_name"]} - {None}:
            k = company_key(n)
            if len(k) >= 3:
                names.setdefault(k, set()).add(r["id"])
    by_name = {k: next(iter(v)) for k, v in names.items() if len(v) == 1}
    return by_lei, by_name


def load_mar19(conn, deadline: float, max_details: int) -> dict:
    if not robots_allows(MAR19_XML):
        return {"mar19": "robots.txt disallows the export"}
    raw, _, _ = download(MAR19_XML)
    notes = P.afm_mar19_xml(raw)
    by_lei, by_name = _company_maps(conn)
    issuer_lei = {}
    for n in notes:
        if n["issuer_lei"] and n["issuer_name"]:
            issuer_lei.setdefault(n["issuer_name"], n["issuer_lei"])
    done = {r["k"] for r in conn.execute(
        "select distinct split_part(source_row, ':', 2) as k from insider_transactions where source = 'afm_mar19'").fetchall()}
    todo = []
    for n in notes:
        cid = by_lei.get(n["issuer_lei"] or "") or by_name.get(company_key(n["issuer_name"] or ""))
        if cid and n["id"] not in done:
            todo.append((cid, n))
    # index members first (the issuers the app shows most), newest first within each group
    members = {r["c"] for r in conn.execute("select distinct company_id::text as c from index_members").fetchall()}
    conn.commit()  # end the read transaction before the detail pages are fetched
    todo.sort(key=lambda x: (x[0] in members, x[1]["transaction_date"] or date.min), reverse=True)
    written = fetched = 0
    for cid, n in todo[:max_details]:
        if time.monotonic() > deadline:
            break
        url = MAR19_DETAIL.format(id=n["id"])
        if not robots_allows(url):
            continue
        try:
            html = download(url)[0].decode("utf-8", "replace")
        except (httpx.HTTPError, ValueError):
            continue
        fetched += 1
        txs = P.afm_mar19_detail(html) or [{"nature": None, "code": None}]  # no amounts published: the notice itself
        items = []
        for i, tx in enumerate(txs):
            tx.update(person_name=n["person_name"], position=n["position"], closely_associated_with=n["closely_associated_with"],
                      transaction_date=n["transaction_date"], published_on=n["transaction_date"],
                      source_row=f"afm:{n['id']}:{i}", notice_id=n["id"])
            items.append((url, tx))
        with conn.cursor() as cur:
            written += insert_dd(cur, cid, items, "afm_mar19")
        conn.commit()
    return {"mar19_notices": len(notes), "mar19_matched_new": len(todo), "mar19_details_read": fetched, "mar19_rows": written}


def load_substantial(conn) -> dict:
    if not robots_allows(SUBST_CSV):
        return {"substantial": "robots.txt disallows the export"}
    # the export's column names follow the site language, which a session cookie set by the English detail pages
    # switches to English; the parser reads the Dutch export, so the cookie goes first
    ingest_ir.client.cookies.clear()
    raw, ctype, _ = download(SUBST_CSV)
    text = raw.decode("utf-8-sig") if raw[:3] == b"\xef\xbb\xbf" else raw.decode("cp1252", "replace")
    if not text.lstrip('"').startswith("Datum meldingsplicht"):
        return {"substantial": f"unexpected export format ({len(raw)} bytes, {ctype}): {text[:80]!r}"}
    recs = P.with_previous(P.afm_substantial_csv(text))
    by_lei, by_name = _company_maps(conn)
    conn.commit()  # no open transaction during the next download
    # issuer names the MAR 19 export pairs with an LEI (same register family, same spelling)
    try:
        lei_names = {n["issuer_name"]: n["issuer_lei"] for n in P.afm_mar19_xml(download(MAR19_XML)[0]) if n["issuer_lei"]}
    except (httpx.HTTPError, ValueError):
        lei_names = {}
    per_company: dict[str, list] = {}
    for r in recs:
        cid = by_lei.get(lei_names.get(r["issuer_name"], "")) or by_name.get(company_key(r["issuer_name"]))
        if not cid:
            continue
        P.with_threshold(r, "Wft")
        r["notice_key"] = "afm:" + P.vr_key(cid, r)
        per_company.setdefault(cid, []).append((SUBST_PAGE, r))
    n = 0
    with conn.cursor() as cur:
        for cid, items in per_company.items():
            n += insert_vr(cur, cid, items, "afm", "Wft")
    conn.commit()
    return {"substantial_notices": len(recs), "substantial_companies": len(per_company), "substantial_rows": n}


def run(conn, max_minutes: float, max_details: int = 400) -> dict:
    deadline = time.monotonic() + max_minutes * 60
    out = load_mar19(conn, deadline, max_details)
    if time.monotonic() < deadline:
        out.update(load_substantial(conn))
    return out
