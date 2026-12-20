"""Webhook administration (admin only: Bearer ADMIN_TOKEN or a key with the admin:keys scope; see app/webhooks.py).

  POST   /v1/admin/webhooks                              create an endpoint; the signing secret is returned once
  GET    /v1/admin/webhooks                              list endpoints (never secrets)
  GET    /v1/admin/webhooks/events                       the event types, what fires them and which filter fields apply
  GET    /v1/admin/webhooks/{id}                         one endpoint with delivery counts
  PATCH  /v1/admin/webhooks/{id}                         change url, events, filter, description, active
  DELETE /v1/admin/webhooks/{id}                         delete the endpoint and its delivery log
  POST   /v1/admin/webhooks/{id}/rotate-secret           new secret (returned once); the old one stops working
  POST   /v1/admin/webhooks/{id}/test                    queue a `webhook.test` delivery
  GET    /v1/admin/webhooks/{id}/deliveries              delivery log, newest first (filter by status)
  GET    /v1/admin/webhooks/deliveries/{delivery_id}     one delivery with payload and every attempt
  POST   /v1/admin/webhooks/deliveries/{delivery_id}/replay   send it again now
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator

from app import webhooks as wh
from app.db import connect
from app.routers.keys import require_admin

router = APIRouter(prefix="/v1/admin/webhooks", tags=["webhooks"])

EventName = Literal["filing.processed", "price_move.explained", "price_move.silent_divergence", "news.story.important",
                    "news.company.spike", "data.health.alarm", "sanctions.match"]

EVENT_INFO: dict[str, tuple[str, list[str]]] = {   # event -> (what fires it, filter fields that apply)
    "filing.processed": ("A filing was processed (once per filing).", ["company_ids", "countries", "indices", "types"]),
    "price_move.explained": ("An abnormal price move with a headline on the day or the day before (once per company and "
                             "trading day; index members by default).", ["company_ids", "countries", "indices", "min_z"]),
    "price_move.silent_divergence": ("An abnormal price move without a headline (once per company and trading day; index "
                                     "members by default).", ["company_ids", "countries", "indices", "min_z"]),
    "news.story.important": ("A news story reached the importance threshold for the first time (once per story).",
                             ["company_ids", "countries", "indices", "min_importance"]),
    "news.company.spike": ("A company's news volume of the last 48 h is at spike level (at most once per company and day).",
                           ["company_ids", "countries", "indices"]),
    "data.health.alarm": ("A data kind of /v1/health/data turned STALE or CRITICAL (at most once per kind, status and day).",
                          ["datasets"]),
    "sanctions.match": ("The daily sanctions screening found a new exact-identifier match for a company, a subsidiary or a "
                        "supply-chain partner (once per company, subject and list entry; never for name hints).",
                        ["company_ids", "countries"]),
}


def _uuid(v: str, what: str = "Webhook") -> str:
    try:
        return str(uuid.UUID(v))
    except ValueError as exc:
        raise HTTPException(404, f"{what} not found") from exc


class WebhookEventFilter(BaseModel):
    """Optional filter; each field applies to the events that carry it (GET /v1/admin/webhooks/events), others pass."""
    company_ids: list[str] = Field(default_factory=list, max_length=500)
    countries: list[str] = Field(default_factory=list, max_length=100)
    types: list[str] = Field(default_factory=list, max_length=50, description="filing type codes, e.g. AR, IR")
    indices: list[str] = Field(default_factory=list, max_length=50, description="index codes the company belongs to, e.g. DAX")
    min_importance: int | None = Field(None, ge=0, le=100, description="news.story.important: own importance threshold")
    min_z: float | None = Field(None, ge=0, le=50, description="price_move.*: at least this |excess return / volatility|")
    datasets: list[str] = Field(default_factory=list, max_length=50, description="data.health.alarm: data kinds, e.g. prices")


class WebhookIn(BaseModel):
    url: str = Field(max_length=2000)
    events: list[EventName] = Field(default_factory=lambda: ["filing.processed"], min_length=1)
    filter: WebhookEventFilter = Field(default_factory=WebhookEventFilter)
    description: str | None = Field(None, max_length=200)

    @field_validator("url")
    @classmethod
    def _url_ok(cls, v: str) -> str:
        problem = wh.url_problem(v)
        if problem:
            raise ValueError(problem)
        return v


class WebhookPatch(BaseModel):
    url: str | None = Field(None, max_length=2000)
    events: list[EventName] | None = Field(None, min_length=1)
    filter: WebhookEventFilter | None = None
    description: str | None = Field(None, max_length=200)
    active: bool | None = None

    @field_validator("url")
    @classmethod
    def _url_ok(cls, v: str | None) -> str | None:
        if v is not None and (problem := wh.url_problem(v)):
            raise ValueError(problem)
        return v


class EventType(BaseModel):
    event: str
    description: str
    filter_fields: list[str]


class Webhook(BaseModel):
    id: str
    url: str
    events: list[str]
    filter: dict[str, Any]
    description: str | None
    active: bool
    created_by: str
    created_at: datetime
    deliveries: dict[str, int] = Field(default_factory=dict)


class WebhookCreated(Webhook):
    secret: str = Field(description="HMAC signing secret. Shown only now; store it safely.")


class Attempt(BaseModel):
    attempted_at: datetime
    status_code: int | None
    error: str | None
    duration_ms: int | None
    replay: bool


class Delivery(BaseModel):
    id: str
    endpoint_id: str
    event_id: str
    event: str
    status: str
    attempts: int
    next_attempt_at: datetime | None
    last_status_code: int | None
    last_error: str | None
    created_at: datetime
    delivered_at: datetime | None


class DeliveryDetail(Delivery):
    payload: dict[str, Any]
    attempt_log: list[Attempt]


COLS = "id::text, url, events, filter, description, active, created_by, created_at"
DCOLS = """id::text, endpoint_id::text, event_id::text, event, status, attempts,
           case when status = 'pending' then next_attempt_at end as next_attempt_at,
           last_status_code, last_error, created_at, delivered_at"""


def _counts(conn, ids: list[str]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for r in conn.execute("select endpoint_id::text as e, status, count(*) as n from webhook_deliveries where endpoint_id = any(%s::uuid[]) group by 1, 2",
                          (ids,)).fetchall():
        out.setdefault(r["e"], {})[r["status"]] = r["n"]
    return out


def _get(conn, wid: str) -> dict:
    r = conn.execute(f"select {COLS} from webhook_endpoints where id = %s", (wid,)).fetchone()
    if not r:
        raise HTTPException(404, "Webhook not found")
    return {**r, "deliveries": _counts(conn, [wid]).get(wid, {})}


@router.post("", response_model=WebhookCreated, status_code=201)
def create_webhook(body: WebhookIn, actor: str = Depends(require_admin)) -> dict:
    """Register an endpoint for signed event deliveries. The secret is returned once."""
    secret = wh.new_secret()
    with connect() as conn:
        r = conn.execute(
            f"""insert into webhook_endpoints (url, secret, events, filter, description, created_by)
                values (%s, %s, %s, %s, %s, %s) returning {COLS}""",
            (body.url, secret, list(body.events), json.dumps(body.filter.model_dump()), body.description, actor)).fetchone()
        conn.commit()
    return {**r, "deliveries": {}, "secret": secret}


@router.get("", response_model=list[Webhook])
def list_webhooks(_: str = Depends(require_admin)) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(f"select {COLS} from webhook_endpoints order by created_at desc").fetchall()
        counts = _counts(conn, [r["id"] for r in rows])
    return [{**r, "deliveries": counts.get(r["id"], {})} for r in rows]


@router.get("/events", response_model=list[EventType])
def list_event_types(_: str = Depends(require_admin)) -> list[dict]:
    """The event types an endpoint can subscribe to (payloads and settings: app/webhooks.py)."""
    return [{"event": k, "description": d, "filter_fields": f} for k, (d, f) in EVENT_INFO.items()]


@router.get("/deliveries/{delivery_id}", response_model=DeliveryDetail)
def get_delivery(delivery_id: str, _: str = Depends(require_admin)) -> dict:
    did = _uuid(delivery_id, "Delivery")
    with connect() as conn:
        d = conn.execute(f"select {DCOLS}, payload from webhook_deliveries where id = %s", (did,)).fetchone()
        if not d:
            raise HTTPException(404, "Delivery not found")
        log = conn.execute("""select attempted_at, status_code, error, duration_ms, replay from webhook_attempts
                              where delivery_id = %s order by attempted_at desc limit 100""", (did,)).fetchall()
    return {**d, "attempt_log": log}


@router.post("/deliveries/{delivery_id}/replay", response_model=DeliveryDetail)
async def replay_delivery(delivery_id: str, _: str = Depends(require_admin)) -> dict:
    """Send this delivery again now, whatever its status. The attempt is logged as a replay."""
    did = _uuid(delivery_id, "Delivery")

    def run():
        with connect() as conn:
            return wh.replay(conn, did)
    if await run_in_threadpool(run) is None:
        raise HTTPException(404, "Delivery not found")
    return await run_in_threadpool(get_delivery, did, "")


@router.get("/{webhook_id}", response_model=Webhook)
def get_webhook(webhook_id: str, _: str = Depends(require_admin)) -> dict:
    with connect() as conn:
        return _get(conn, _uuid(webhook_id))


@router.patch("/{webhook_id}", response_model=Webhook)
def patch_webhook(webhook_id: str, body: WebhookPatch, _: str = Depends(require_admin)) -> dict:
    wid = _uuid(webhook_id)
    sets, args = [], []
    for col, val in (("url", body.url), ("description", body.description), ("active", body.active)):
        if val is not None:
            sets.append(f"{col} = %s")
            args.append(val)
    if body.events is not None:
        sets.append("events = %s")
        args.append(list(body.events))
    if body.filter is not None:
        sets.append("filter = %s")
        args.append(json.dumps(body.filter.model_dump()))
    with connect() as conn:
        if sets:
            n = conn.execute(f"update webhook_endpoints set {', '.join(sets)}, updated_at = now() where id = %s", (*args, wid)).rowcount
            if not n:
                raise HTTPException(404, "Webhook not found")
            conn.commit()
        return _get(conn, wid)


@router.delete("/{webhook_id}", status_code=204)
def delete_webhook(webhook_id: str, _: str = Depends(require_admin)) -> None:
    with connect() as conn:
        if not conn.execute("delete from webhook_endpoints where id = %s", (_uuid(webhook_id),)).rowcount:
            raise HTTPException(404, "Webhook not found")
        conn.commit()


@router.post("/{webhook_id}/rotate-secret", response_model=WebhookCreated)
def rotate_secret(webhook_id: str, _: str = Depends(require_admin)) -> dict:
    wid = _uuid(webhook_id)
    secret = wh.new_secret()
    with connect() as conn:
        if not conn.execute("update webhook_endpoints set secret = %s, updated_at = now() where id = %s", (secret, wid)).rowcount:
            raise HTTPException(404, "Webhook not found")
        conn.commit()
        return {**_get(conn, wid), "secret": secret}


@router.post("/{webhook_id}/test", response_model=Delivery, status_code=202)
def test_webhook(webhook_id: str, _: str = Depends(require_admin)) -> dict:
    """Queue a `webhook.test` delivery; the worker sends it within a minute (or replay it to send now)."""
    wid = _uuid(webhook_id)
    with connect() as conn:
        _get(conn, wid)
        did = wh.enqueue_test(conn, wid)
        return conn.execute(f"select {DCOLS} from webhook_deliveries where id = %s", (did,)).fetchone()


@router.get("/{webhook_id}/deliveries", response_model=list[Delivery])
def list_deliveries(webhook_id: str, status: Literal["pending", "delivered", "dead"] | None = None,
                    limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0, le=100_000),
                    _: str = Depends(require_admin)) -> list[dict]:
    wid = _uuid(webhook_id)
    with connect() as conn:
        _get(conn, wid)
        return conn.execute(
            f"""select {DCOLS} from webhook_deliveries where endpoint_id = %s and (%s::text is null or status = %s)
                order by created_at desc limit %s offset %s""", (wid, status, status, limit, offset)).fetchall()
