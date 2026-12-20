"""Exchange calendars: trading days, holidays with their source, early closes, sessions and weekends per exchange
(app/market_calendar.py; learned closures from app/exchange_closures.py).

    GET /v1/exchanges                      every exchange with rules (MIC, name, country, time zone, complete)
    GET /v1/exchanges/{mic}/calendar       one exchange and year: closed weekdays (rule, special, learned, pattern),
                                           early closes, sessions; an unknown MIC answers with the fallback calendar
"""
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query

from app import market_calendar as cal
from app.db import connect
from app.i18n import pick, tl

router = APIRouter(tags=["meta"])

SOURCE_TEXT = {
    "rule": ("holiday rule of the exchange", "Feiertagsregel der Börse"),
    "special": ("one-off closure announced by the exchange", "einmalige, von der Börse angekündigte Schließung"),
    "learned": ("learned from the stored prices: no bar for the index and more than 90 % of the shares",
                "aus den gespeicherten Kursen gelernt: kein Kurs für den Index und mehr als 90 % der Aktien"),
    "pattern": ("expected: closed on this date in most past years, not observed yet",
                "erwartet: an diesem Datum in den meisten Vorjahren geschlossen, noch nicht beobachtet"),
}


def _refresh() -> None:
    try:
        with connect() as conn:
            cal.refresh_learned(conn)
    except Exception:  # noqa: BLE001 - the rules answer without the database
        pass


@router.get("/v1/exchanges")
def exchanges():
    """Every exchange the calendar has rules for. complete = false: lunar or announced holidays exist that the rules do
    not know; they are learned from the stored prices."""
    return [{"mic": x.mic, "name": x.name, "country": x.country, "time_zone": x.tz, "complete": x.complete}
            for x in sorted(cal.EXCHANGES.values(), key=lambda x: (x.country, x.mic))]


@router.get("/v1/exchanges/{mic}/calendar")
def exchange_calendar(mic: str, year: int | None = Query(None, ge=1990, le=2099),
                      country: str | None = Query(None, min_length=2, max_length=2, description="country of an exchange without rules (its local time)")):
    """Closed weekdays of a year with their source, early closes and sessions of one exchange (ISO 10383 MIC)."""
    m = mic.strip().upper()
    if not m.isalnum() or len(m) > 8:
        raise HTTPException(422, tl("Not a MIC", "Kein MIC"))
    _refresh()
    y = year or datetime.now(UTC).year
    info = cal.describe(m, country)
    closed = [{"date": c["date"].isoformat(), "weekday": c["date"].strftime("%a").lower(), "source": c["source"],
               "source_text": pick(SOURCE_TEXT[c["source"]])} for c in cal.closures(m, y)]
    early = cal.early_closes(m, y).items()
    notes = []
    if not info["known"]:
        notes.append(tl("No rules for this exchange: fallback calendar, Monday to Friday, 09:00-17:30 local time, "
                        "holidays only as learned from the stored prices.",
                        "Keine Regeln für diese Börse: Ersatzkalender, Montag bis Freitag, 09:00-17:30 Ortszeit, "
                        "Feiertage nur, soweit aus den gespeicherten Kursen gelernt."))
    elif not info["complete"]:
        notes.append(tl("Some holidays of this exchange follow the lunar calendar or are announced each year: they are "
                        "learned from the stored prices; staleness checks forgive one session for days not yet observed.",
                        "Einige Feiertage dieser Börse folgen dem Mondkalender oder werden jährlich festgelegt: Sie werden aus "
                        "den gespeicherten Kursen gelernt; Aktualitätsprüfungen verzeihen für noch nicht beobachtete Tage eine Sitzung."))
    return {**info, "year": y, "closed": closed,
            "early_closes": [{"date": d.isoformat(), "close": t.strftime("%H:%M")} for d, t in early],
            "notes": notes}
