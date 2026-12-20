"""Sanctions and export-control screening (app/sanctions).

    GET /v1/companies/{key}/sanctions-screening   identifier hits and unchecked name hints for a company, its subsidiaries,
                                                  holders, supply-chain partners and people
    GET /v1/sanctions/changes                     entries added to, removed from or changed on the lists, newest first
    GET /v1/sanctions/lists                       the lists read, their licence, state and size

Automatic screening, not legal advice: the official lists decide.
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Query

from app.db import connect
from app.i18n import tl
from app.main import _company_id

router = APIRouter(tags=["sanctions"])


def note() -> str:
    return tl("Automatic screening against official sanctions and export-control lists, not legal advice. Only a match by an "
              "exact identifier (LEI, ISIN, company number) is shown as a hit; name matches are unchecked hints and most of "
              "them concern someone else. Check the official list before drawing conclusions.",
              "Automatischer Abgleich mit amtlichen Sanktions- und Exportkontrolllisten, keine Rechtsberatung. Nur ein Treffer "
              "über eine exakte Kennung (LEI, ISIN, Registernummer) gilt als Treffer; Namensübereinstimmungen sind ungeprüfte "
              "Hinweise und betreffen meist jemand anderen. Vor Schlussfolgerungen die amtliche Liste prüfen.")


def method() -> str:
    from app.sanctions import screen as s
    return tl(f"Names are compared after removing legal forms and stop words; a hint needs a similarity of at least {s.NAME_MIN_SCORE:g} "
              f"after adjustments (country overlap +{s.COUNTRY_MATCH:g}, country mismatch -{s.COUNTRY_MISMATCH:g}, common name "
              f"-{s.COMMON_PENALTY:g}). Names made only of generic words are not compared; people need the same name words.",
              f"Namen werden ohne Rechtsform und Füllwörter verglichen; ein Hinweis braucht nach Anpassungen eine Ähnlichkeit von "
              f"mindestens {str(s.NAME_MIN_SCORE).replace('.', ',')} (gleiches Land +{str(s.COUNTRY_MATCH).replace('.', ',')}, "
              f"abweichendes Land -{str(s.COUNTRY_MISMATCH).replace('.', ',')}, häufiger Name -{str(s.COMMON_PENALTY).replace('.', ',')}). "
              "Namen nur aus allgemeinen Wörtern werden nicht verglichen; bei Personen müssen die Namenswörter übereinstimmen.")


SUBJECTS = {"company": ("Company", "Unternehmen"), "subsidiary": ("Subsidiary (GLEIF)", "Tochtergesellschaft (GLEIF)"),
            "holder": ("Holder", "Anteilseigner"), "supplier": ("Supplier", "Lieferant"), "customer": ("Customer", "Kunde"),
            "person": ("Board or management", "Vorstand oder Aufsichtsrat")}
CHANGES = {"initial_import": ("First import of the list", "Erstimport der Liste"), "added": ("Added", "Aufgenommen"), "removed": ("Removed", "Gestrichen"), "modified": ("Changed", "Geändert"),
           "relisted": ("Listed again", "Erneut gelistet")}


def reason_text(r: dict) -> str:
    c = r.get("code")
    if c == "identifier":
        return tl(f"Same identifier: {r.get('key')}", f"Gleiche Kennung: {r.get('key')}")
    if c == "exact_name":
        return tl(f"Same name after normalisation ('{r.get('ours')}')", f"Gleicher Name nach Normalisierung ('{r.get('ours')}')")
    if c == "similar_name":
        return tl(f"Similar name: '{r.get('ours')}' / '{r.get('theirs')}' ({r.get('similarity')})",
                  f"Ähnlicher Name: '{r.get('ours')}' / '{r.get('theirs')}' ({str(r.get('similarity')).replace('.', ',')})")
    if c == "country_match":
        return tl(f"Same country: {', '.join(r.get('countries') or [])}", f"Gleiches Land: {', '.join(r.get('countries') or [])}")
    if c == "country_mismatch":
        return tl(f"Different country: ours {', '.join(r.get('ours') or [])}, list {', '.join(r.get('theirs') or [])}",
                  f"Anderes Land: bei uns {', '.join(r.get('ours') or [])}, Liste {', '.join(r.get('theirs') or [])}")
    if c == "country_unknown":
        return tl("One-word name without a country on both sides: cannot tell two firms of that name apart",
                  "Ein-Wort-Name ohne Land auf beiden Seiten: zwei Firmen dieses Namens sind nicht zu unterscheiden")
    if c == "common_name":
        return tl("Common name: many records carry it", "Häufiger Name: viele Einträge tragen ihn")
    return str(c)


def _entry(r: dict) -> dict:
    return {"id": r["entry_id"], "list": r["list_key"], "list_name": r["list_name"], "authority": r["authority"],
            "kind": r["list_kind"], "source_id": r["source_id"], "name": r["entry_name"], "entity_type": r["entity_type"],
            "programs": r["programs"], "countries": r["countries"], "listed_on": r["listed_on"].isoformat() if r["listed_on"] else None,
            "source_url": r["source_url"]}


@router.get("/v1/companies/{key}/sanctions-screening", tags=["companies"])
def company_screening(key: str, include_hints: bool = Query(True, description="Also unchecked name hints")):
    """Hits (exact identifier on a list) and hints (similar names) for the company, its subsidiaries, holders, supply-chain
    partners and board and management. Automatic screening, not legal advice."""
    from app.sanctions import screen as s
    from app.sanctions.sources import LISTS
    with connect() as conn:
        cid = _company_id(conn, key)
        rows = conn.execute(
            """select m.subject_kind, m.subject_name, m.match_kind, m.identifier, m.score, m.reasons, m.first_seen, m.last_seen,
                      m.entry_id, e.list_key, e.source_id, e.name as entry_name, e.entity_type, e.programs, e.countries, e.listed_on,
                      e.source_url, l.name as list_name, l.authority, l.kind as list_kind
               from sanctions_matches m join sanctions_entries e on e.id = m.entry_id join sanctions_lists l on l.list_key = e.list_key
               where m.company_id = %s and m.status = 'open' and e.removed_on is null and (%s or m.match_kind = 'identifier')
               order by m.match_kind, m.score desc, m.subject_kind, m.subject_name""", (cid, include_hints)).fetchall()
        lists = conn.execute("select list_key, authority, name, status, entries, fetched_at, checked_at from sanctions_lists order by list_key").fetchall()
    def out(r: dict) -> dict:
        return {"subject_kind": r["subject_kind"], "subject_label": tl(*SUBJECTS[r["subject_kind"]]), "subject_name": r["subject_name"],
                "match_kind": r["match_kind"], "identifier": r["identifier"], "score": round(float(r["score"]), 3),
                "reasons": [reason_text(x) for x in r["reasons"] or []], "first_seen": r["first_seen"].isoformat(timespec="seconds"),
                "entry": _entry(r)}
    hits = [out(r) for r in rows if r["match_kind"] == "identifier"]
    # name hints about people only with SANCTIONS_PERSON_HINTS=1 (stored ones from before the switch stay hidden too)
    hints = [out(r) for r in rows if r["match_kind"] == "name" and (r["subject_kind"] != "person" or s.person_hints())]
    checked = max((x["checked_at"] for x in lists if x["checked_at"]), default=None)
    return {"company_id": cid, "note": note(), "method": method(), "status": "hit" if hits else ("hint" if hints else "clear"),
            "hits": hits, "hints": hints, "hint_min_score": s.NAME_MIN_SCORE,
            "checked_at": checked.isoformat(timespec="seconds") if checked else None,
            "lists": [{"list": x["list_key"], "authority": x["authority"], "name": x["name"], "status": x["status"],
                       "entries": x["entries"], "fetched_at": x["fetched_at"].isoformat(timespec="seconds") if x["fetched_at"] else None}
                      for x in lists],
            "lists_configured": [x.key for x in LISTS]}


@router.get("/v1/sanctions/changes")
def sanctions_changes(since: date | None = Query(None, description="Changes seen on or after this day"),
                      list_key: str | None = Query(None, alias="list", max_length=20),
                      change: Literal["added", "removed", "modified", "relisted", "initial_import"] | None = None,
                      include_initial: bool = Query(False, description="Also the entries of a list's first import (or of a list switched "
                                                                           "on later): they were on the list before, not added that day"),
                      limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    """Entries added to or removed from the lists (and changed or listed again), with the day the daily run saw it. The
    first import of a list is not a change of the list and is left out unless include_initial=true (or change=initial_import)."""
    with connect() as conn:
        rows = conn.execute(
            """select c.change, c.changed_on, c.detected_at, c.entry_id, e.list_key, e.source_id, e.name as entry_name, e.entity_type,
                      e.programs, e.countries, e.listed_on, e.source_url, l.name as list_name, l.authority, l.kind as list_kind,
                      count(*) over () as total
               from sanctions_changes c join sanctions_entries e on e.id = c.entry_id join sanctions_lists l on l.list_key = c.list_key
               where (%(since)s::date is null or c.changed_on >= %(since)s) and (%(list)s::text is null or c.list_key = %(list)s)
                 and (%(change)s::text is null or c.change = %(change)s)
                 and (%(initial)s or %(change)s::text = 'initial_import' or c.change <> 'initial_import')
               order by c.changed_on desc, c.id desc limit %(limit)s offset %(offset)s""",
            {"since": since, "list": list_key, "change": change, "initial": include_initial, "limit": limit, "offset": offset}).fetchall()
    return {"note": note(), "total": rows[0]["total"] if rows else 0,
            "items": [{"change": r["change"], "label": tl(*CHANGES[r["change"]]), "changed_on": r["changed_on"].isoformat(),
                       "entry": _entry(r)} for r in rows]}


@router.get("/v1/sanctions/lists")
def sanctions_lists():
    """The lists this instance reads, with licence and terms, their state and the number of active entries."""
    with connect() as conn:
        rows = conn.execute("select * from sanctions_lists order by list_key").fetchall()
    return {"note": note(), "lists": [{"list": r["list_key"], "authority": r["authority"], "name": r["name"], "kind": r["kind"],
                                       "url": r["url"], "licence": r["licence"], "terms_url": r["terms_url"], "status": r["status"],
                                       "error": r["error"], "entries": r["entries"],
                                       "fetched_at": r["fetched_at"].isoformat(timespec="seconds") if r["fetched_at"] else None,
                                       "checked_at": r["checked_at"].isoformat(timespec="seconds") if r["checked_at"] else None}
                                      for r in rows]}
