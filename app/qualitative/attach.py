"""Adds the prepared analysis to the data of a report. Called by the report worker; a failure leaves the report without it."""
from __future__ import annotations

from datetime import date

from app.qualitative import overlay, store

LAYOUT = "2026-12-04.1"       # part of the file's hash: a changed layout makes a new file


def attach(conn, m: dict, options: dict) -> dict:
    cid, on = m["company"]["id"], date.fromisoformat(m["date"])
    try:
        q = store.get_or_build(conn, cid, on)
    except Exception as e:  # noqa: BLE001 - figures without texts are still a report
        conn.rollback()
        m["qual_error"] = e.__class__.__name__
        return _content(m)
    if options.get("ai_text", True):
        q["ai"] = store.get_ai(conn, cid, q["hash"], lang=options.get("language"))       # the AI text in the language of the report
    q.pop("computed_at", None)
    m["qual"], m["qual_layout"] = q, LAYOUT
    m["what_if"] = overlay.what_if(m)
    if options.get("events_overlay"):
        eff = [{**x, "date": date.fromisoformat(str(x["date"])[:10])} for x in q["effects"]]
        m["overlay"] = overlay.overlay(m["what_if"], eff, on)
    return _content(m)


def _content(m: dict) -> dict:
    """The shared content object; PDF and presentation both read it."""
    from app.report_content import build
    m["content"] = build(m)
    from app.report_pdf import checks

    def rebuild(x: dict) -> None:
        x["content"] = build(x)
    return checks.apply(m, rebuild, m.pop("stored_ratios", None))
