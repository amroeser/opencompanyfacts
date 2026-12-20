"""Webhook event sanctions.match: one delivery per new identifier match and subscribed endpoint (name hints never send).

Deliveries go into webhook_deliveries like every other event; app.webhooks sends them (signature, retries, replay).
Endpoint filters: company_ids and countries as for filing.processed. The event id is stable per company, subject and
list entry, so a match that closes and opens again is not sent twice to the same endpoint.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime

from app import webhooks

EVENT = "sanctions.match"


def payload(m: dict, info: dict, eid: str) -> dict:
    return {
        "id": eid, "type": EVENT, "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "data": {
            "company_id": m["company_id"], "company_name": info["company_name"], "company_slug": info["slug"],
            "country_code": info["country_code"], "subject_kind": m["subject_kind"], "subject_name": m["subject_name"],
            "identifier": m["identifier"], "list": info["list_key"], "authority": info["authority"],
            "entry": {"source_id": info["source_id"], "name": info["entry_name"], "programs": info["programs"],
                      "listed_on": info["listed_on"].isoformat() if info["listed_on"] else None, "source_url": info["source_url"]},
            "api_url": f"/v1/companies/{info['slug']}/sanctions-screening",
            "note": "Automatic screening by an exact identifier; not legal advice. Check the official list before acting.",
        },
    }


def enqueue(conn, matches: list[dict]) -> int:
    """Deliveries for new identifier matches. Does not commit."""
    if not matches:
        return 0
    endpoints = conn.execute(
        "select id, filter from webhook_endpoints where active and %s = any(events)", (EVENT,)).fetchall()
    if not endpoints:
        return 0
    made = 0
    for m in matches:
        info = conn.execute(
            """select c.name as company_name, c.slug, c.country_code, e.list_key, l.authority, e.source_id, e.name as entry_name,
                      e.programs, e.listed_on, e.source_url
               from companies c, sanctions_entries e join sanctions_lists l on l.list_key = e.list_key
               where c.id = %s and e.id = %s and e.removed_on is null""", (m["company_id"], m["entry_id"])).fetchone()
        if not info:
            continue
        eid = webhooks.event_id(EVENT, f"{m['company_id']}:{m['subject_kind']}:{m['subject_ref']}:{m['entry_id']}")
        body = None
        for ep in endpoints:
            # the same filter rules as every other event (country codes case-insensitive, UK = GB)
            if not webhooks.matches(ep["filter"] or {}, {"company_ids": {m["company_id"]}, "countries": {(info["country_code"] or "").strip()}}):
                continue
            body = body or payload(m, info, eid)
            made += conn.execute(
                """insert into webhook_deliveries (endpoint_id, event_id, event, payload) values (%s, %s, %s, %s)
                   on conflict (endpoint_id, event_id) do nothing returning id""", (ep["id"], eid, EVENT, json.dumps(body))).rowcount or 0
    return made
