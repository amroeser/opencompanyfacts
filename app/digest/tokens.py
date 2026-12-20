"""Signed links (confirm, unsubscribe), manage tokens and chat confirmation codes of digest subscriptions.

A link token is "<base64url payload>.<base64url HMAC-SHA256 (first 16 bytes)>" with the payload
"<purpose>.<subscription id>.<expiry unix seconds or 0>". It needs no table: the server recomputes the MAC with
DIGEST_SECRET. An unsubscribe token never expires (an old mail must still work); a confirmation token expires after
7 days. A manage token ("dg_" + 32 random characters) is the password of an anonymous subscription: shown once,
stored only as an HMAC, sent back in the X-Digest-Token header. A chat confirmation code (6 digits, sent to the
Slack, Discord or Telegram target) is stored only as an HMAC bound to its subscription.

Rotation: DIGEST_SECRET_PREVIOUS lists secrets that are still accepted when verifying (app.digest.config); signing
always uses DIGEST_SECRET. Without a secret every function raises DigestDisabled.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import secrets
import time

from app.digest.config import config

PURPOSES = {"unsub", "confirm"}
CONFIRM_TTL_S = 7 * 86400


class DigestDisabled(RuntimeError):
    """No DIGEST_SECRET (nor API_KEY_PEPPER): links cannot be signed, so the digest is off."""


def _secrets(secret: str | None = None) -> list[str]:
    if secret:
        return [secret]
    cfg = config()
    if not cfg.secret:
        raise DigestDisabled("the digest is switched off: set DIGEST_SECRET (or API_KEY_PEPPER)")
    return [cfg.secret, *[s for s in cfg.previous_secrets if s != cfg.secret]]


def _key(secret: str | None = None) -> bytes:
    return _keys(secret)[0]


def _keys(secret: str | None = None) -> list[bytes]:
    return [hashlib.sha256(b"ocf-digest:" + s.encode()).digest() for s in _secrets(secret)]


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign(purpose: str, subscription_id: str, ttl_s: int | None = None, now: int | None = None, secret: str | None = None) -> str:
    if purpose not in PURPOSES:
        raise ValueError(f"unknown purpose {purpose!r}")
    exp = 0 if ttl_s is None else int(now if now is not None else time.time()) + ttl_s
    payload = f"{purpose}.{subscription_id}.{exp}".encode()
    mac = hmac.new(_key(secret), payload, hashlib.sha256).digest()[:16]
    return f"{_b64(payload)}.{_b64(mac)}"


def verify(token: str, purpose: str, now: int | None = None, secret: str | None = None) -> str | None:
    """The subscription id of a valid, unexpired token of this purpose (signed with the current or a previous
    secret), else None."""
    try:
        p64, m64 = token.split(".", 1)
        payload, mac = _unb64(p64), _unb64(m64)
        got_purpose, sid, exp = payload.decode().split(".")
        exp_i = int(exp)
    except (ValueError, UnicodeDecodeError, binascii.Error):
        return None
    if not any(hmac.compare_digest(hmac.new(k, payload, hashlib.sha256).digest()[:16], mac) for k in _keys(secret)):
        return None
    if got_purpose != purpose:
        return None
    if exp_i and exp_i < int(now if now is not None else time.time()):
        return None
    return sid


def new_manage_token() -> str:
    return "dg_" + secrets.token_urlsafe(24)


def manage_hash(token: str) -> str:
    """The stored form of a manage token (current secret)."""
    return manage_hashes(token)[0]


def manage_hashes(token: str) -> list[str]:
    """The stored forms under the current and every previous secret (a token from before a rotation still works)."""
    return [hmac.new(k, b"manage:" + token.encode(), hashlib.sha256).hexdigest() for k in _keys()]


def new_code() -> str:
    """A 6-digit confirmation code for a chat target."""
    return f"{secrets.randbelow(1_000_000):06d}"


def code_hash(subscription_id: str, code: str) -> str:
    return code_hashes(subscription_id, code)[0]


def code_hashes(subscription_id: str, code: str) -> list[str]:
    msg = f"code:{subscription_id}:{code.strip()}".encode()
    return [hmac.new(k, msg, hashlib.sha256).hexdigest() for k in _keys()]
