"""API key management and usage.

Admin (Bearer ADMIN_TOKEN, or an API key with the `admin:keys` scope; enforced in the gateway and again here):
  POST   /v1/admin/keys                 create a key; the secret is returned once
  GET    /v1/admin/keys                 list keys (prefix only, never secrets or hashes)
  GET    /v1/admin/keys/{id}            one key
  POST   /v1/admin/keys/{id}/revoke     revoke (also DELETE /v1/admin/keys/{id})
  POST   /v1/admin/keys/{id}/rotate     new secret, same settings; the old key is revoked
  GET    /v1/admin/keys/{id}/usage      daily usage per route
  GET    /v1/admin/usage                usage summary per identity
  GET    /v1/admin/audit                audit log of key operations
Key holders (X-API-Key):
  GET    /v1/me                         the calling key: tier, scopes, limits
  GET    /v1/me/usage                   the calling key's own usage
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core import auth
from app.core.config import settings
from app.core.metering import meter
from app.db import connect

router = APIRouter()

Tier = Literal["standard", "research", "enterprise", "internal"]


def _uuid(v: str) -> str:
    import uuid

    try:
        return str(uuid.UUID(v))
    except ValueError as exc:
        raise HTTPException(404, "Key not found") from exc


def require_admin(request: Request) -> str:
    """Actor string for the audit log. Defence in depth: the gateway already checked this."""
    if auth.is_admin_token(request.headers):
        return "admin-token"
    key = getattr(request.state, "api_key", None)
    if key is not None and "admin:keys" in key.scopes:
        return f"key:{key.prefix}"
    raise HTTPException(401, "Admin credentials required", headers={"WWW-Authenticate": 'Bearer realm="opencompanyfacts-admin"'})


def require_key(request: Request) -> auth.KeyInfo:
    key = getattr(request.state, "api_key", None)
    if key is None:
        raise HTTPException(401, "Send an API key in the X-API-Key header.", headers={"WWW-Authenticate": 'ApiKey realm="opencompanyfacts"'})
    return key


class KeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80, description="Label, e.g. the project or course.", examples=["Thesis: ESG and cost of capital"])
    owner_email: EmailStr = Field(description="Who the key belongs to. Stored, shown to admins only, never logged.")
    tier: Tier = "standard"
    scopes: list[str] = Field(default_factory=lambda: ["read"], max_length=len(auth.SCOPES))
    rate_limit_per_min: int | None = Field(None, ge=1, le=100_000, description="Override of the tier limit.")
    daily_quota: int | None = Field(None, ge=1, le=100_000_000)
    expires_in_days: int | None = Field(365, ge=1, le=1825, description="Null = never expires (not recommended).")
    description: str | None = Field(None, max_length=500)

    @field_validator("scopes")
    @classmethod
    def _scopes(cls, v: list[str]) -> list[str]:
        bad = sorted(set(v) - auth.SCOPES)
        if bad:
            raise ValueError(f"unknown scopes {bad}; allowed: {sorted(auth.SCOPES)}")
        return sorted(set(v) | {"read"})


class KeyOut(BaseModel):
    id: str
    prefix: str = Field(description="First characters of the key, safe to show and log.")
    name: str
    owner_email: str | None = None
    tier: str
    scopes: list[str]
    rate_limit_per_min: int | None
    effective_rate_limit_per_min: int
    daily_quota: int | None
    created_at: str
    expires_at: str | None
    last_used_at: str | None
    revoked_at: str | None
    description: str | None = None
    status: Literal["active", "revoked", "expired"]


class KeyCreated(KeyOut):
    key: str = Field(description="The secret. Shown once; store it in an environment variable, never in code.")


class KeyList(BaseModel):
    total: int
    items: list[KeyOut]


class UsageRow(BaseModel):
    day: str
    method: str
    route: str
    requests: int
    errors: int
    avg_ms: float


class Usage(BaseModel):
    identity: str
    days: int
    requests: int
    errors: int
    today: int
    daily_quota: int | None = None
    rows: list[UsageRow]


class Me(BaseModel):
    prefix: str
    name: str
    tier: str
    scopes: list[str]
    rate_limit_per_min: int
    daily_quota: int | None
    used_today: int


class AuditEntry(BaseModel):
    at: str
    actor: str
    action: str
    target: str | None
    detail: dict
    request_id: str | None


KEY_SQL = """select k.id::text, k.key_prefix, k.name, u.email as owner_email, k.tier, k.scopes, k.rate_limit_per_min,
                    k.daily_quota, k.description,
                    to_char(k.created_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') as created_at,
                    to_char(k.expires_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') as expires_at,
                    to_char(k.last_used_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') as last_used_at,
                    to_char(k.revoked_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') as revoked_at,
                    case when k.revoked_at is not null then 'revoked'
                         when k.expires_at is not null and k.expires_at <= now() then 'expired' else 'active' end as status
             from api_keys k join users u on u.id = k.user_id"""


def _out(r) -> KeyOut:
    cfg = settings()
    eff = r["rate_limit_per_min"] or cfg.rate_tier_per_min.get(r["tier"], cfg.rate_key_per_min)
    return KeyOut(id=r["id"], prefix=r["key_prefix"].strip(), name=r["name"], owner_email=r["owner_email"], tier=r["tier"],
                  scopes=list(r["scopes"] or []), rate_limit_per_min=r["rate_limit_per_min"], effective_rate_limit_per_min=eff,
                  daily_quota=r["daily_quota"], created_at=r["created_at"], expires_at=r["expires_at"],
                  last_used_at=r["last_used_at"], revoked_at=r["revoked_at"], description=r["description"], status=r["status"])


def _audit(conn, request: Request, actor: str, action: str, target: str | None, detail: dict) -> None:
    conn.execute("insert into api_audit_log (actor, action, target, detail, request_id) values (%s,%s,%s,%s::jsonb,%s)",
                 (actor, action, target, json.dumps(detail), getattr(request.state, "request_id", None)))


def _get_key(conn, key_id: str):
    r = conn.execute(KEY_SQL + " where k.id = %s", (_uuid(key_id),)).fetchone()
    if not r:
        raise HTTPException(404, "Key not found")
    return r


def _insert_key(conn, body: KeyCreate, actor: str) -> tuple[str, str]:
    email = str(body.owner_email).lower()
    user = conn.execute(
        """insert into users (email, display_name, auth_provider, auth_subject, role) values (%s, %s, 'api', %s, 'student')
           on conflict (email) do update set updated_at = now() returning id::text""", (email, None, email)).fetchone()
    secret = auth.new_key()
    expires = datetime.now(UTC) + timedelta(days=body.expires_in_days) if body.expires_in_days else None
    row = conn.execute(
        """insert into api_keys (user_id, name, key_prefix, key_hash, scopes, tier, rate_limit_per_min, daily_quota,
                                 expires_at, description, created_by)
           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id::text""",
        (user["id"], body.name, auth.key_prefix(secret), auth.hash_key(secret), body.scopes, body.tier, body.rate_limit_per_min,
         body.daily_quota, expires, body.description, actor)).fetchone()
    return row["id"], secret


@router.post("/v1/admin/keys", response_model=KeyCreated, status_code=201, tags=["keys"],
             summary="Create an API key (secret shown once)")
def create_key(body: KeyCreate, request: Request, response: Response, actor: str = Depends(require_admin)):
    with connect() as conn:
        key_id, secret = _insert_key(conn, body, actor)
        _audit(conn, request, actor, "key.create", key_id, {"tier": body.tier, "scopes": body.scopes, "name": body.name})
        conn.commit()
        r = _get_key(conn, key_id)
    response.headers["Location"] = f"/v1/admin/keys/{key_id}"
    return KeyCreated(**_out(r).model_dump(), key=secret)


@router.get("/v1/admin/keys", response_model=KeyList, tags=["keys"], summary="List API keys")
def list_keys(status: Literal["active", "revoked", "expired", "all"] = "active", q: str | None = Query(None, max_length=100),
              limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0), _: str = Depends(require_admin)):
    where = " where (%(q)s::text is null or k.name ilike '%%' || %(q)s || '%%' or u.email ilike '%%' || %(q)s || '%%' or k.key_prefix = %(q)s)"
    sql = f"select * from ({KEY_SQL}{where}) x where (%(st)s = 'all' or status = %(st)s)"
    params = {"q": q, "st": status, "limit": limit, "offset": offset}
    with connect() as conn:
        total = conn.execute(f"select count(*) as n from ({sql}) y", params).fetchone()["n"]
        rows = conn.execute(sql + " order by created_at desc limit %(limit)s offset %(offset)s", params).fetchall()
    return KeyList(total=total, items=[_out(r) for r in rows])


@router.get("/v1/admin/keys/{key_id}", response_model=KeyOut, tags=["keys"], summary="One API key")
def get_key(key_id: str, _: str = Depends(require_admin)):
    with connect() as conn:
        return _out(_get_key(conn, key_id))


def _revoke(key_id: str, request: Request, actor: str) -> KeyOut:
    with connect() as conn:
        r = _get_key(conn, key_id)
        if r["status"] != "revoked":
            conn.execute("update api_keys set revoked_at = now() where id = %s", (r["id"],))
            _audit(conn, request, actor, "key.revoke", r["id"], {"prefix": r["key_prefix"].strip()})
            conn.commit()
        auth.invalidate_cache()
        return _out(_get_key(conn, key_id))


@router.post("/v1/admin/keys/{key_id}/revoke", response_model=KeyOut, tags=["keys"], summary="Revoke an API key")
def revoke_key(key_id: str, request: Request, actor: str = Depends(require_admin)):
    return _revoke(key_id, request, actor)


@router.delete("/v1/admin/keys/{key_id}", response_model=KeyOut | None, tags=["keys"],
               summary="Revoke an API key; with purge=true erase it and its holder's data",
               responses={204: {"description": "purged"}})
def delete_key(key_id: str, request: Request, purge: bool = Query(False, description=(
        "Erase instead of revoke: the key, its usage and MCP audit rows; when it was the holder's last key also the "
        "holder (e-mail), saved searches, watchlist, AI credentials and missing-filing reports. Cannot be undone.")),
        actor: str = Depends(require_admin)):
    if not purge:
        return _revoke(key_id, request, actor)
    with connect() as conn:
        r = _get_key(conn, key_id)
        kid = str(r["id"])
        uid = conn.execute("select user_id from api_keys where id = %s", (r["id"],)).fetchone()["user_id"]
        conn.execute("delete from api_usage where identity = %s", (kid,))
        conn.execute("delete from mcp_audit where identity = %s", (kid,))
        conn.execute("delete from api_keys where id = %s", (r["id"],))
        last = uid is not None and conn.execute(
            "select count(*) as n from api_keys where user_id = %s", (uid,)).fetchone()["n"] == 0
        if last:
            for table in ("saved_searches", "watchlists", "ai_user_credentials", "missing_filing_reports"):
                conn.execute(f"delete from {table} where user_id = %s", (uid,))
            conn.execute("delete from users where id = %s", (uid,))
        # the admin audit keeps that an erasure happened, without personal data
        _audit(conn, request, actor, "key.purge", kid, {"holder_erased": bool(last)})
        conn.commit()
    auth.invalidate_cache()
    return Response(status_code=204)


@router.post("/v1/admin/keys/{key_id}/rotate", response_model=KeyCreated, status_code=201, tags=["keys"],
             summary="Rotate: new secret with the same settings, old key revoked")
def rotate_key(key_id: str, request: Request, actor: str = Depends(require_admin)):
    with connect() as conn:
        r = _get_key(conn, key_id)
        if r["status"] != "active":
            raise HTTPException(409, f"Key is {r['status']}; only active keys can be rotated")
        days = None
        if r["expires_at"]:
            left = datetime.fromisoformat(r["expires_at"].replace("Z", "+00:00")) - datetime.now(UTC)
            days = max(1, min(1825, left.days or 1))
        body = KeyCreate(name=r["name"], owner_email=r["owner_email"], tier=r["tier"], scopes=list(r["scopes"]),
                         rate_limit_per_min=r["rate_limit_per_min"], daily_quota=r["daily_quota"], expires_in_days=days,
                         description=r["description"])
        new_id, secret = _insert_key(conn, body, actor)
        conn.execute("update api_keys set revoked_at = now() where id = %s", (r["id"],))
        _audit(conn, request, actor, "key.rotate", r["id"], {"new_key": new_id})
        conn.commit()
        auth.invalidate_cache()
        return KeyCreated(**_out(_get_key(conn, new_id)).model_dump(), key=secret)


def _usage(identity: str, days: int, quota: int | None = None) -> Usage:
    meter.flush()
    since = (datetime.now(UTC) - timedelta(days=days - 1)).date()
    with connect() as conn:
        rows = conn.execute(
            """select day::text, method, route, requests, errors, round(total_ms::numeric / greatest(requests, 1), 1)::float as avg_ms
               from api_usage where identity = %s and day >= %s order by day desc, requests desc limit 1000""",
            (identity, since)).fetchall()
    today = datetime.now(UTC).date().isoformat()
    return Usage(identity=identity, days=days, requests=sum(r["requests"] for r in rows), errors=sum(r["errors"] for r in rows),
                 today=sum(r["requests"] for r in rows if r["day"] == today), daily_quota=quota, rows=[UsageRow(**r) for r in rows])


@router.get("/v1/admin/keys/{key_id}/usage", response_model=Usage, tags=["keys"], summary="Usage of one key per day and route")
def key_usage(key_id: str, days: int = Query(30, ge=1, le=366), _: str = Depends(require_admin)):
    with connect() as conn:
        r = _get_key(conn, key_id)
    return _usage(r["id"], days, r["daily_quota"])


class IdentityUsage(BaseModel):
    identity: str
    prefix: str | None
    name: str | None
    requests: int
    errors: int
    avg_ms: float


@router.get("/v1/admin/usage", response_model=list[IdentityUsage], tags=["keys"], summary="Usage per identity (keys and anonymous)")
def usage_summary(days: int = Query(7, ge=1, le=366), _: str = Depends(require_admin)):
    meter.flush()
    since = (datetime.now(UTC) - timedelta(days=days - 1)).date()
    with connect() as conn:
        rows = conn.execute(
            """select u.identity, k.key_prefix as prefix, k.name, sum(u.requests)::bigint as requests, sum(u.errors)::bigint as errors,
                      round(sum(u.total_ms)::numeric / greatest(sum(u.requests), 1), 1)::float as avg_ms
               from api_usage u left join api_keys k on k.id::text = u.identity
               where u.day >= %s group by 1, 2, 3 order by 4 desc limit 500""", (since,)).fetchall()
    return [IdentityUsage(**{**r, "prefix": r["prefix"].strip() if r["prefix"] else None}) for r in rows]


@router.get("/v1/admin/audit", response_model=list[AuditEntry], tags=["keys"], summary="Audit log of key operations")
def audit_log(limit: int = Query(100, ge=1, le=1000), _: str = Depends(require_admin)):
    with connect() as conn:
        rows = conn.execute(
            """select to_char(at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') as at, actor, action, target, detail, request_id
               from api_audit_log order by at desc, id desc limit %s""", (limit,)).fetchall()
    return [AuditEntry(**r) for r in rows]


@router.get("/v1/me", response_model=Me, tags=["keys"], summary="The calling API key")
def me(key: auth.KeyInfo = Depends(require_key)):
    cfg = settings()
    return Me(prefix=key.prefix, name=key.name, tier=key.tier, scopes=sorted(key.scopes),
              rate_limit_per_min=key.rate_limit_per_min or cfg.rate_tier_per_min.get(key.tier, cfg.rate_key_per_min),
              daily_quota=key.daily_quota, used_today=meter.used_today(key.id))


@router.get("/v1/me/usage", response_model=Usage, tags=["keys"], summary="The calling key's own usage")
def me_usage(days: int = Query(30, ge=1, le=366), key: auth.KeyInfo = Depends(require_key)):
    u = _usage(key.id, days, key.daily_quota)
    return u.model_copy(update={"identity": key.prefix})
