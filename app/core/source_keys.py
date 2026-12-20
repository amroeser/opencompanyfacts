"""Data-source credentials: one registry, one settings page (Settings › Data sources & API keys).

Every external key, contact or opt-in setting a data source needs is declared in app/source_keys.yaml and read with

    from app.core.source_keys import get_key
    key = get_key("OPENFIGI_API_KEY")      # stored value, else environment / .env, else None

Order: a value saved on the settings page (table source_keys, Fernet-encrypted with OPENCOMPANYFACTS_SECRET_KEY) wins
over the environment variable named in the spec (also read from .env). Without the secret the page cannot store values
and the instance runs in env-only mode. Values are never returned by the API, logged, exported or passed to MCP; the
API shows only a status and the last four characters of secret values.

To add a key: append one entry to app/source_keys.yaml (sorted by name) and, optionally, a connectivity test in
app/source_keys_tests.py.
"""
from __future__ import annotations

import logging
import threading
import time
from functools import lru_cache
from pathlib import Path

import yaml

log = logging.getLogger(__name__)

SPEC_FILE = Path(__file__).resolve().parent.parent / "source_keys.yaml"
CACHE_SECONDS = 30
_lock = threading.Lock()
_cache: dict = {"ts": 0.0, "rows": {}}


@lru_cache(maxsize=1)
def _load_specs() -> dict[str, dict]:
    raw = yaml.safe_load(SPEC_FILE.read_text(encoding="utf-8")) or []
    specs = {}
    for e in raw:
        e.setdefault("env_var", e["name"])
        e.setdefault("used_by", [])
        e.setdefault("required", False)
        e.setdefault("secret", True)
        e.setdefault("choices", None)
        for f in ("help_url", "signup_note", "licence_note"):
            e.setdefault(f, "")
        specs[e["name"]] = e
    return specs


class _Specs:
    """Mapping view of the registry, re-read when the YAML file changes (tests and dev reloads)."""

    def __getitem__(self, name: str) -> dict:
        return _load_specs()[name]

    def __contains__(self, name: object) -> bool:
        return name in _load_specs()

    def __iter__(self):
        return iter(_load_specs())

    def values(self):
        return _load_specs().values()

    def items(self):
        return _load_specs().items()

    def __len__(self) -> int:
        return len(_load_specs())


SPECS = _Specs()


def can_store() -> bool:
    """True when OPENCOMPANYFACTS_SECRET_KEY is set, so values can be saved encrypted."""
    from app.ai import _fernet
    return _fernet() is not None


def _rows() -> dict[str, dict]:
    now = time.monotonic()
    with _lock:
        if now - _cache["ts"] < CACHE_SECONDS:
            return _cache["rows"]
    rows: dict[str, dict] = {}
    try:
        from app.db import connect
        with connect() as conn:
            exists = conn.execute("select to_regclass('public.source_keys') is not null as ok").fetchone()["ok"]
            if exists:
                for r in conn.execute("select name, value_enc, updated_at, updated_by, last_test_at, last_test_ok "
                                      "from source_keys").fetchall():
                    rows[r["name"]] = dict(r)
    except Exception as e:  # database down: fall back to the environment, never fail the caller
        log.debug("source_keys: database not available (%s)", type(e).__name__)
        return _cache["rows"]
    with _lock:
        _cache.update(ts=now, rows=rows)
    return rows


def invalidate() -> None:
    with _lock:
        _cache["ts"] = 0.0


def _env(spec: dict) -> str | None:
    from app.prices import env
    v = env(spec["env_var"])
    return v.strip() if isinstance(v, str) and v.strip() else None


def _stored(name: str) -> str | None:
    row = _rows().get(name)
    if not row:
        return None
    from app.ai import decrypt_key
    return decrypt_key(row["value_enc"])


def get_key(name: str) -> str | None:
    """The value for a registered key: saved on the settings page, else the environment (or .env), else None."""
    spec = _load_specs().get(name)
    v = _stored(name)
    if v:
        return v
    return _env(spec) if spec else _env({"env_var": name})


def _mask(value: str | None, secret: bool) -> str | None:
    if not value:
        return None
    if not secret:
        return value
    from app.ai import mask
    return mask(value)


def key_status(name: str) -> dict:
    """Status of one key without its value: set (stored) / env / missing, masked last four, last test."""
    spec = _load_specs()[name]
    row = _rows().get(name)
    stored = _stored(name) if row else None
    env_value = _env(spec)
    if stored:
        status, shown = "set", stored
    elif env_value:
        status, shown = "env", env_value
    else:
        status, shown = "missing", None
    return {
        "name": name,
        "status": status,
        "masked": _mask(shown, spec["secret"]),
        "stored_unreadable": bool(row and not stored),  # saved with a different secret
        "updated_at": row["updated_at"].isoformat() if row and row.get("updated_at") else None,
        "updated_by": row.get("updated_by") if row else None,
        "last_test_at": row["last_test_at"].isoformat() if row and row.get("last_test_at") else None,
        "last_test_ok": row.get("last_test_ok") if row else None,
    }


def set_key(name: str, value: str, actor: str) -> None:
    from app.ai import encrypt_key
    from app.db import connect
    token = encrypt_key(value)  # raises AIUnavailable("no_secret") without OPENCOMPANYFACTS_SECRET_KEY
    with connect() as conn:
        conn.execute("""insert into source_keys (name, value_enc, updated_at, updated_by)
                        values (%s, %s, now(), %s)
                        on conflict (name) do update set value_enc = excluded.value_enc, updated_at = now(),
                          updated_by = excluded.updated_by, last_test_at = null, last_test_ok = null""",
                     (name, token, actor))
        conn.commit()
    invalidate()


def delete_key(name: str) -> bool:
    from app.db import connect
    with connect() as conn:
        n = conn.execute("delete from source_keys where name = %s", (name,)).rowcount
        conn.commit()
    invalidate()
    return n > 0


def record_test(name: str, ok: bool) -> None:
    from app.db import connect
    with connect() as conn:
        conn.execute("update source_keys set last_test_at = now(), last_test_ok = %s where name = %s", (ok, name))
        conn.commit()
    invalidate()
