"""Authentication, rate limiting, quotas and audit for MCP tool calls.

Two layers, one key store:

1. HTTP layer (`app.core.middleware`): every HTTP request to `/mcp` is already authenticated there.
   An unknown, revoked or expired key gets HTTP 401 (problem+json) before any MCP message is parsed; the request
   counts against the caller's REST bucket.
2. Tool layer (this module): every `tools/call` is checked again with the same key record (`app.core.auth.lookup`),
   the same token-bucket limiter (`app.core.ratelimit.limiter`, bucket `mcp:<identity>`) and the same daily quota
   counter (`app.core.metering.meter`, route `mcp:<tool>`). A tool call can fan out into several REST calls, so it
   has its own per-minute budget; the daily quota is shared with REST.

Identity comes from the HTTP request that carries the MCP message:
    X-API-Key: of_live_…            or    Authorization: Bearer of_live_…
stdio sessions (local Claude Desktop / Claude Code) have no HTTP request and run as the local `stdio` identity.

OAuth-ready: a Bearer token that is not an Open Company Facts key is handed to `_validate_oauth`, the single hook where an
OAuth 2.1 resource-server check (JWT/introspection against an authorisation server) plugs in. Until one is
configured such tokens are refused with `unsupported_token`. The tools never see how the caller authenticated.

Policy (env):
    MCP_REQUIRE_KEY=1        reject anonymous HTTP calls (default 0: allowed with the anonymous limit)
    MCP_ANON_PER_MIN=30      anonymous tool calls per minute per client
    MCP_KEY_PER_MIN          default per-key tool calls per minute (default: the key's REST limit / 4, min 60)
"""
from __future__ import annotations

import json
import logging
import os
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime

log = logging.getLogger("opencompanyfacts.mcp.audit")

ANON_PER_MIN = int(os.environ.get("MCP_ANON_PER_MIN") or "30")  # an empty value (copied .env.example) means the default
_KEY_PER_MIN_ENV = os.environ.get("MCP_KEY_PER_MIN")
READ_SCOPES = {"read", "mcp", "*"}


def require_key() -> bool:
    return os.environ.get("MCP_REQUIRE_KEY", "0") == "1"


@dataclass(frozen=True)
class Principal:
    identity: str                     # 'anon:<client>', '<key id>', 'stdio', 'trusted'
    kind: str                         # anonymous | key | stdio | trusted
    tier: str = "anonymous"
    scopes: tuple[str, ...] = ("read",)
    per_minute: int = ANON_PER_MIN    # 0 = unlimited
    daily_quota: int | None = None
    key_prefix: str | None = None     # safe to log; the full key never is
    raw_key: str | None = field(default=None, repr=False)  # forwarded to the REST API, never logged


current_principal: ContextVar[Principal | None] = ContextVar("mcp_principal", default=None)


class AuthError(Exception):
    def __init__(self, code: str, message: str, status: int = 401):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


class RateLimited(Exception):
    def __init__(self, retry_after: int, limit: int, reason: str = "rate"):
        msg = (f"Daily quota of {limit} requests reached; resets at 00:00 UTC." if reason == "quota"
               else f"Rate limit of {limit} tool calls per minute reached. Retry after {retry_after} s.")
        super().__init__(msg)
        self.retry_after, self.limit, self.reason = retry_after, limit, reason


# ───────────────────────── identity ─────────────────────────

def _bearer(headers: dict[str, str]) -> str | None:
    auth = headers.get("authorization", "")
    return auth[7:].strip() if auth.lower().startswith("bearer ") else None


def _validate_oauth(token: str):
    """OAuth 2.1 resource-server hook. Return a KeyInfo-like record for a valid access token, else None.
    Not configured in this prototype (no authorisation server yet)"""
    return None


def _key_limit(info) -> int:
    from app.core.config import settings

    cfg = settings()
    if _KEY_PER_MIN_ENV:
        default = int(_KEY_PER_MIN_ENV)
    else:
        rest = info.rate_limit_per_min or cfg.rate_tier_per_min.get(info.tier, cfg.rate_key_per_min)
        default = 0 if rest == 0 else max(60, rest // 4)
    # a key with an explicit small REST limit keeps it for MCP too (no escalation via MCP)
    if info.rate_limit_per_min and info.rate_limit_per_min < default:
        return info.rate_limit_per_min
    return default


def principal_from_request(headers: dict[str, str] | None, client: str = "unknown", key_info=None) -> Principal:
    """headers=None means stdio. key_info is what the HTTP middleware already resolved (request.state.api_key)."""
    if headers is None:
        return Principal(identity="stdio", kind="stdio", tier="internal", per_minute=0)
    from app.core import auth

    h = {k.lower(): v for k, v in headers.items()}
    raw = auth.extract_key(h)
    info = key_info
    if raw and info is None:
        try:
            info = auth.lookup(raw)
        except Exception:  # noqa: BLE001 - DB down: fail closed for keyed calls
            raise AuthError("auth_unavailable", "Key verification is unavailable; retry shortly.", status=503) from None
        if info is None:
            raise AuthError("invalid_key", "The API key is unknown, revoked or expired.")
    if info is None:
        token = _bearer(h)
        if token:
            info = _validate_oauth(token)
            if info is None:
                raise AuthError("unsupported_token", "Bearer tokens must be Open Company Facts API keys (of_…); "
                                "OAuth access tokens are not accepted by this deployment yet.")
    if info is None:
        if require_key():
            raise AuthError("auth_required", "This MCP server requires an API key (X-API-Key or Authorization: Bearer).")
        from app.core.config import settings

        if client in settings().rate_trusted_ips:
            return Principal(identity="trusted", kind="trusted", tier="trusted", per_minute=0)
        return Principal(identity=f"anon:{client}", kind="anonymous")
    scopes = tuple(sorted(info.scopes or ("read",)))
    if not READ_SCOPES & set(scopes):
        raise AuthError("insufficient_scope", "The API key lacks the 'read' scope.", status=403)
    return Principal(identity=info.id, kind="key", tier=info.tier, scopes=scopes, per_minute=_key_limit(info),
                     daily_quota=info.daily_quota, key_prefix=info.prefix, raw_key=raw)


# ───────────────────────── limits ─────────────────────────

def check_rate(p: Principal) -> int:
    """Raise RateLimited when over the per-minute budget or the shared daily quota; return remaining calls (-1 = unlimited)."""
    from app.core.metering import meter
    from app.core.ratelimit import limiter

    remaining = -1
    if p.per_minute > 0:
        ok, limit, remaining, reset = limiter.hit(f"mcp:{p.identity}", p.per_minute)
        if not ok:
            raise RateLimited(reset, limit)
    if p.daily_quota:
        if meter.used_today(p.identity) >= p.daily_quota:
            raise RateLimited(3600, p.daily_quota, reason="quota")
    return remaining


def meter_call(p: Principal, tool: str, ok: bool, ms: int) -> None:
    """Count the tool call in the shared usage table (api_usage), so per-key usage reports include MCP."""
    if p.kind not in ("key", "anonymous"):
        return
    try:
        from app.core.metering import meter

        meter.record(p.identity if p.kind == "key" else "anon", "MCP", f"mcp:{tool}", 200 if ok else 500, ms)
    except Exception:  # noqa: BLE001
        pass


# ───────────────────────── audit ─────────────────────────

_SECRET_ARGS = {"api_key", "key", "token", "authorization", "password"}


def audit(p: Principal | None, tool: str, args: dict | None, outcome: str, ms: int, detail: str | None = None,
          request_id: str | None = None) -> None:
    """One row per tool call in `mcp_audit` plus one JSON log line: who (key id, never the key), what, how long,
    outcome. Argument values are kept (public identifiers and queries); secret-looking argument names are dropped.
    Anonymous identities carry the client address only in the audit table (security purpose, 90-day retention)."""
    rec = {"at": datetime.now(UTC).isoformat(), "identity": p.identity if p else "unknown", "tier": p.tier if p else None,
           "key_prefix": p.key_prefix if p else None, "tool": tool, "outcome": outcome, "ms": ms, "request_id": request_id,
           "args": {k: v for k, v in (args or {}).items() if k.lower() not in _SECRET_ARGS}}
    if detail:
        rec["detail"] = detail[:500]
    log.info(json.dumps(rec, default=str))
    try:
        from app.db import connect

        with connect() as conn:
            conn.execute(
                """insert into mcp_audit (identity, tier, key_prefix, tool, outcome, duration_ms, args, detail, request_id)
                   values (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)""",
                (rec["identity"], rec["tier"], rec["key_prefix"], tool, outcome, ms,
                 json.dumps(rec["args"], default=str)[:8000], rec.get("detail"), request_id),
            )
            conn.commit()
    except Exception:  # noqa: BLE001 - audit must never break a tool call (table may not exist on a fresh DB yet)
        log.debug("mcp_audit insert failed", exc_info=True)
