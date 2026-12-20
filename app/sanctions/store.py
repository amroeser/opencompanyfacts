"""Versioned storage of the lists: every run compares the new file with the stored entries and writes the delta
(added, removed, modified, relisted) with its date to sanctions_changes; the entries of a list's first import are
recorded as initial_import (they were on the list before this instance read it). Entries that leave a list keep their row with
removed_on, so the history stays readable.

Removal guard: a run that would remove more than MAX_REMOVED_SHARE of a list's active entries at once (a truncated or
broken download looks like that) applies the additions and changes but not the removals, and sets the list's status to
'withheld' (logged as an error). The next good file or a run with --force settles it.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date

from psycopg.types.json import Jsonb

from app.sanctions.normalize import core, id_key, is_latin
from app.sanctions.sources import ListSpec

MAX_REMOVED_SHARE = 0.10
MIN_ACTIVE_FOR_GUARD = 50
FIELDS = ("entity_type", "name", "aliases", "countries", "programs", "identifiers", "listed_on", "remarks", "source_url")


def id_keys(rec: dict) -> list[str]:
    return sorted({k for i in rec["identifiers"] if (k := id_key(i["scheme"], i["value"], i.get("country")))})


def name_keys(rec: dict) -> list[str]:
    return sorted({c for n in [rec["name"], *rec["aliases"]] if is_latin(n) and (c := core(n))})


def content_hash(rec: dict) -> str:
    body = json.dumps({f: rec.get(f) for f in FIELDS}, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(body.encode()).hexdigest()


def ensure_list(conn, spec: ListSpec) -> None:
    conn.execute(
        """insert into sanctions_lists (list_key, authority, name, url, licence, terms_url, kind) values (%s,%s,%s,%s,%s,%s,%s)
           on conflict (list_key) do update set authority = excluded.authority, name = excluded.name, url = excluded.url,
             licence = excluded.licence, terms_url = excluded.terms_url, kind = excluded.kind""",
        (spec.key, spec.authority, spec.name, spec.url, spec.licence, spec.terms_url, spec.kind))


def apply(conn, spec: ListSpec, records: list[dict], today: date, sha256: str | None = None, force: bool = False) -> dict:
    """Write one list's parsed records; returns the counts of the delta. Commits."""
    ensure_list(conn, spec)
    have = {r["source_id"]: r for r in conn.execute(
        "select id, source_id, content_hash, removed_on from sanctions_entries where list_key = %s", (spec.key,)).fetchall()}
    seen: set[str] = set()
    counts = {"added": 0, "modified": 0, "relisted": 0, "removed": 0, "unchanged": 0}
    # the first import of a list (also a list switched on later) records what was on it before: 'initial_import', not
    # 'added' with today's date
    initial = not have
    add_kind = "initial_import" if initial else "added"
    changes: list[tuple] = []
    for rec in records:
        sid = rec["source_id"]
        if sid in seen:
            continue
        seen.add(sid)
        h = content_hash(rec)
        cols = (rec["entity_type"], rec["name"], rec["aliases"], name_keys(rec), rec["countries"], rec["programs"],
                Jsonb(rec["identifiers"]), id_keys(rec), rec["listed_on"], rec["remarks"], rec["source_url"], h)
        old = have.get(sid)
        if old is None:
            row = conn.execute(
                """insert into sanctions_entries (list_key, source_id, entity_type, name, aliases, name_keys, countries, programs,
                                                  identifiers, id_keys, listed_on, remarks, source_url, content_hash, first_seen, last_seen)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id""",
                (spec.key, sid, *cols, today, today)).fetchone()
            counts["added"] += 1
            changes.append((spec.key, row["id"], sid, rec["name"], add_kind, today, Jsonb({"listed_on": str(rec["listed_on"] or "") or None})))
            continue
        kind = "relisted" if old["removed_on"] else ("modified" if old["content_hash"] != h else None)
        if kind:
            conn.execute(
                """update sanctions_entries set entity_type=%s, name=%s, aliases=%s, name_keys=%s, countries=%s, programs=%s,
                          identifiers=%s, id_keys=%s, listed_on=%s, remarks=%s, source_url=%s, content_hash=%s, last_seen=%s,
                          removed_on=null, updated_at=now() where id=%s""", (*cols, today, old["id"]))
            counts[kind] += 1
            changes.append((spec.key, old["id"], sid, rec["name"], kind, today, Jsonb({})))
        else:
            counts["unchanged"] += 1
    if counts["unchanged"]:
        conn.execute("update sanctions_entries set last_seen = %s where list_key = %s and removed_on is null and last_seen < %s",
                     (today, spec.key, today))
    gone = [r for sid, r in have.items() if sid not in seen and not r["removed_on"]]
    active = sum(1 for r in have.values() if not r["removed_on"])
    withheld = (not force and active >= MIN_ACTIVE_FOR_GUARD and len(gone) > MAX_REMOVED_SHARE * active) or not seen
    if not withheld:
        for r in gone:
            name = conn.execute("update sanctions_entries set removed_on = %s, updated_at = now() where id = %s returning name",
                                (today, r["id"])).fetchone()["name"]
            changes.append((spec.key, r["id"], r["source_id"], name, "removed", today, Jsonb({})))
        counts["removed"] = len(gone)
    conn.cursor().executemany(
        """insert into sanctions_changes (list_key, entry_id, source_id, name, change, changed_on, details)
           values (%s,%s,%s,%s,%s,%s,%s)""", changes)
    status = "withheld" if withheld and gone else "ok"
    n_active = conn.execute("select count(*) as n from sanctions_entries where list_key = %s and removed_on is null",
                            (spec.key,)).fetchone()["n"]
    conn.execute(
        """update sanctions_lists set fetched_at = now(), checked_at = now(), sha256 = coalesce(%s, sha256), entries = %s,
                  status = %s, error = %s where list_key = %s""",
        (sha256, n_active, status, f"{len(gone)} of {active} entries missing from the new file; removals withheld" if status == "withheld" else None,
         spec.key))
    conn.commit()
    return {**counts, "withheld": len(gone) if status == "withheld" else 0, "active": n_active, "status": status, "initial_import": initial}


def mark(conn, spec: ListSpec, status: str, error: str | None = None) -> None:
    ensure_list(conn, spec)
    conn.execute("update sanctions_lists set checked_at = now(), status = %s, error = %s where list_key = %s",
                 (status, error, spec.key))
    conn.commit()
