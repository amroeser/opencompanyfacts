"""Health of the data: how fresh each kind of data is and how the news channels are doing.

    GET /v1/health/data             every data kind (fetch age, content age, status) + news channel health
    GET /v1/health/data?strict=1    the same, HTTP 503 when a data kind is STALE, CRITICAL or EMPTY (for monitoring)

The last run of the MCP tool canary (app/mcp_canary.py) is added as mcp_canary: counts and the failed tools.

Logic: app/freshness.py (register, statuses), app/news_health.py (news channels), app/market_calendar.py (trading days).
"""
from __future__ import annotations

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from app import freshness, mcp_canary, news_health
from app.core.config import _get
from app.core.singleflight import Flight
from app.db import connect
from app.i18n import pick, tl

router = APIRouter(tags=["meta"])
# one measurement for all concurrent callers, reused for a few seconds (HEALTH_DATA_CACHE_S, 0 = off); the labels are
# added per request, so both languages share it
_flight = Flight("health_data", ttl=float(_get("HEALTH_DATA_CACHE_S", "30") or 30))


def _measure() -> tuple[dict, dict, dict | None]:
    with connect() as conn:
        return freshness.data_health(conn), news_health.summary(conn), mcp_canary.last_run(conn)


STATUS_TEXT = {
    "OK": ("current", "aktuell"),
    "AGING": ("getting old", "wird alt"),
    "FUTURE_DATED": ("rows dated in the future (left out of the newest data point)", "Einträge mit Datum in der Zukunft (beim jüngsten Datenpunkt nicht mitgezählt)"),
    "STALE": ("out of date", "veraltet"),
    "CRITICAL": ("far out of date", "stark veraltet"),
    "EMPTY": ("no data although the job ran", "keine Daten, obwohl der Auftrag lief"),
    "NOT_YET_RUN": ("not run on this instance yet", "auf dieser Instanz noch nicht gelaufen"),
    "DISABLED": ("switched off on this instance", "auf dieser Instanz abgeschaltet"),
}


@router.get("/v1/health/data")
def data_health(strict: bool = Query(False, description="answer 503 when a data kind is STALE, CRITICAL or EMPTY")):
    """Freshness of every data kind: when its job last ran (fetch age) and how old its newest data point is
    (content age; share prices and other daily market data in trading days), each against what is expected, with
    a status OK / AGING / FUTURE_DATED / STALE / CRITICAL / EMPTY / NOT_YET_RUN / DISABLED; plus the health of the news
    channels and the last MCP tool check."""
    res, feeds, canary = _flight.get("all", _measure)
    out = []
    for r in res["datasets"]:
        ds = freshness.BY_KEY[r["key"]]
        out.append({**r, "label": pick(ds.label), "status_text": pick(STATUS_TEXT[r["status"]]),
                    **({"note": pick(ds.note)} if ds.note else {})})
    body = {**res, "datasets": out, "news_feeds": feeds, "mcp_canary": canary,
            "alarm": [r["key"] for r in out if r["status"] in freshness.ALARM],
            "notes": [tl("Fetch age: since the job last ran. Content age: since the newest data point. Ratio = age / expected; "
                         "OK up to 1, AGING up to 2, STALE up to 4, CRITICAL above; content age in days is AGING from 0.8 already. "
                         "Rows dated after now are left out of the newest data point and reported as FUTURE_DATED.",
                         "Abrufalter: seit dem letzten Lauf des Auftrags. Inhaltsalter: seit dem jüngsten Datenpunkt. Verhältnis = Alter / "
                         "Erwartung; OK bis 1, AGING bis 2, STALE bis 4, CRITICAL darüber; Inhaltsalter in Tagen ist schon ab 0,8 AGING. "
                         "Einträge mit Datum nach jetzt zählen nicht als jüngster Datenpunkt und werden als FUTURE_DATED gemeldet."),
                      tl("A data kind whose job never ran and that holds no rows is not activated here and raises no alarm.",
                         "Eine Datenart, deren Auftrag nie lief und die keine Zeilen hat, ist hier nicht aktiviert und löst keinen Alarm aus.")]}
    if strict and body["alarm"]:
        return JSONResponse(body, status_code=503)
    return body
