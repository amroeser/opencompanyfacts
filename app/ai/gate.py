"""The cost lock: no AI call without a person's click. Closed by default, so a job, a page view or a prefetch cannot spend money.

  confirmed()  opened by the endpoints that start one company's report after the user confirmed the estimate
  action()     set by the API for every other request that changes something (POST, PUT, DELETE); lets only free providers through,
               unless AI_OTHER_FEATURES=1 (chat, drafts, connection test and the like were not confirmed with an estimate)
Threads do not inherit it: work that belongs to a confirmed click is started with contextvars.copy_context()."""
from __future__ import annotations

import hashlib
import os
from contextlib import contextmanager
from contextvars import ContextVar

_level: ContextVar[str] = ContextVar("ai_gate", default="closed")
SAFE = {"GET", "HEAD", "OPTIONS"}


def level() -> str:
    return _level.get()


@contextmanager
def _at(value: str):
    token = _level.set(value)
    try:
        yield
    finally:
        _level.reset(token)


def confirmed():
    return _at("confirmed")


def action():
    return _at("action")


def require(provider: str, free: bool) -> None:
    """Raises when this call was not started by a person (or is paid and was not confirmed)."""
    from app.ai import AIUnavailable
    now = _level.get()
    if now == "confirmed" or now == "action" and (free or os.environ.get("AI_OTHER_FEATURES") == "1"):
        return
    raise AIUnavailable("not_confirmed", "AI starts only after you click 'Generate investment report' for one company and confirm the estimated cost.")


def token(*parts) -> str:
    """What the user confirms: exactly this evidence, profile, model and estimate."""
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:24]


class Middleware:
    """Plain ASGI: every request starts closed; a request that changes something is an action of a person."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        with _at("closed" if scope["method"] in SAFE else "action"):
            await self.app(scope, receive, send)
