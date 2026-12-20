"""Settings of the digest, read from the environment (and .env) on every call, so tests can change them.

DIGEST_SECRET (or, if unset, API_KEY_PEPPER) signs the links in messages and the manage tokens. Without either the
digest is switched off: the API answers 503 with that reason and the job sends nothing. To rotate, set the new value
as DIGEST_SECRET and the old one in DIGEST_SECRET_PREVIOUS (comma-separated, several allowed): links and manage
tokens signed with an old secret stay valid; new ones are signed with the new secret.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.core.config import _get


@dataclass(frozen=True)
class DigestConfig:
    secret: str                     # signs links and manage tokens; empty: the digest is switched off
    previous_secrets: tuple[str, ...]  # still accepted (rotation: old links and manage tokens keep working)
    api_url: str
    web_url: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    smtp_from: str
    smtp_tls: str  # starttls | ssl | none
    telegram_token: str
    any_webhook_host: bool
    max_bytes: int

    @property
    def enabled(self) -> bool:
        return bool(self.secret)

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_host and self.smtp_from)

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.telegram_token)


def config() -> DigestConfig:
    tls = (_get("DIGEST_SMTP_TLS", "starttls") or "starttls").lower()
    return DigestConfig(
        # no built-in fallback: a secret known from the source code would let anybody forge unsubscribe and confirm links
        secret=(_get("DIGEST_SECRET") or _get("API_KEY_PEPPER") or "").strip(),
        previous_secrets=tuple(s.strip() for s in (_get("DIGEST_SECRET_PREVIOUS") or "").split(",") if s.strip()),
        api_url=_get("DIGEST_API_URL", "http://localhost:8765").rstrip("/"),
        web_url=_get("OPENCOMPANYFACTS_WEB", "http://localhost:3000").rstrip("/"),
        smtp_host=_get("DIGEST_SMTP_HOST"),
        smtp_port=int(_get("DIGEST_SMTP_PORT", "465" if tls == "ssl" else "587")),
        smtp_user=_get("DIGEST_SMTP_USER"),
        smtp_password=_get("DIGEST_SMTP_PASSWORD"),
        smtp_from=_get("DIGEST_SMTP_FROM"),
        smtp_tls=tls if tls in ("starttls", "ssl", "none") else "starttls",
        telegram_token=_get("DIGEST_TELEGRAM_BOT_TOKEN"),
        any_webhook_host=_get("DIGEST_ANY_WEBHOOK_HOST", "0") == "1",
        max_bytes=max(5000, int(_get("DIGEST_MAX_BYTES", "90000"))),
    )
