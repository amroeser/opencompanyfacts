"""API keys: generation, hashing, lookup, scopes.

Format: `of_<env>_<32 url-safe random chars>` (e.g. `of_live_…`). Only an HMAC-SHA256 of the key (with a
server-side pepper) is stored; the full key is shown once at creation. High-entropy random keys do not
need a slow password hash; HMAC lookups stay O(1) per request.

Keys are read from `X-API-Key` or `Authorization: Bearer of_…`. Keys in query strings are refused
(they end up in logs and browser history).
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass, field

from app.core.config import settings
from app.db import connect

SCOPES = {"read", "export", "admin:keys"}
PREFIX_LEN = 8
_CACHE: dict[str, tuple[float, KeyInfo | None]] = {}
_CACHE_TTL = 30.0


@dataclass(frozen=True)
class KeyInfo:
    id: str
    prefix: str
    name: str
    tier: str
    scopes: frozenset[str] = field(default_factory=frozenset)
    rate_limit_per_min: int | None = None
    daily_quota: int | None = None
    owner_email: str | None = None


def new_key() -> str:
    env = "live" if settings().is_production else "dev"
    return f"of_{env}_{secrets.token_urlsafe(24)}"


def hash_key(key: str) -> str:
    return hmac.new(settings().api_key_pepper.encode(), key.encode(), hashlib.sha256).hexdigest()


def key_prefix(key: str) -> str:
    """First characters after the `of_<env>_` marker; shown in the UI and logs instead of the key."""
    body = key.split("_", 2)[-1]
    return body[:PREFIX_LEN]


def extract_key(headers) -> str | None:
    k = headers.get("x-api-key")
    if k:
        return k.strip()
    auth = headers.get("authorization") or ""
    if auth.lower().startswith("bearer ") and auth[7:].strip().startswith("of_"):
        return auth[7:].strip()
    return None


def lookup(key: str) -> KeyInfo | None:
    """Valid, unrevoked, unexpired key -> KeyInfo (cached 30 s); else None."""
    h = hash_key(key)
    now = time.monotonic()
    hit = _CACHE.get(h)
    if hit and now - hit[0] < _CACHE_TTL:
        return hit[1]
    with connect() as conn:
        r = conn.execute(
            """select k.id::text, k.key_prefix, k.name, k.tier, k.scopes, k.rate_limit_per_min, k.daily_quota, u.email
               from api_keys k join users u on u.id = k.user_id
               where k.key_hash = %s and k.revoked_at is null and (k.expires_at is null or k.expires_at > now())""",
            (h,)).fetchone()
        info = None
        if r:
            info = KeyInfo(id=r["id"], prefix=r["key_prefix"].strip(), name=r["name"], tier=r["tier"],
                           scopes=frozenset(r["scopes"] or []), rate_limit_per_min=r["rate_limit_per_min"],
                           daily_quota=r["daily_quota"], owner_email=r["email"])
            conn.execute("update api_keys set last_used_at = now() where id = %s and (last_used_at is null or last_used_at < now() - interval '1 minute')", (r["id"],))
            conn.commit()
    _CACHE[h] = (now, info)
    return info


def invalidate_cache() -> None:
    _CACHE.clear()


def is_admin_token(headers) -> bool:
    token = settings().admin_token
    if not token:
        return False
    auth = headers.get("authorization") or ""
    given = auth[7:].strip() if auth.lower().startswith("bearer ") else (headers.get("x-admin-token") or "")
    return bool(given) and hmac.compare_digest(given, token)
