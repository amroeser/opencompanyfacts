"""Opaque cursor pagination helper.

A cursor is URL-safe base64 of a small JSON object (e.g. the id of the last row returned). It is
opaque to clients: they pass `next_cursor` back as `cursor`. Cursors carry row positions only,
never user data. Keyset queries stay stable while new rows arrive, unlike offset pagination.
"""
from __future__ import annotations

import base64
import json

from fastapi import HTTPException


def encode(data: dict) -> str:
    raw = json.dumps(data, separators=(",", ":"), sort_keys=True).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode(cursor: str | None, required: tuple[str, ...] = ("id",)) -> dict | None:
    if not cursor:
        return None
    try:
        pad = "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(cursor + pad))
        if not isinstance(data, dict) or any(k not in data for k in required):
            raise ValueError
        return data
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(400, "Invalid cursor; pass the next_cursor value from the previous page unchanged.") from exc
