"""Admin API for Settings › Data sources & API keys (/settings/data-sources).

    GET    /v1/admin/source-keys              every registered key with its status (never the value)
    PUT    /v1/admin/source-keys/{name}       save a value (encrypted with OPENCOMPANYFACTS_SECRET_KEY)
    DELETE /v1/admin/source-keys/{name}       remove the saved value (the environment value, if any, applies again)
    POST   /v1/admin/source-keys/{name}/test  connectivity test, if one is registered in app/source_keys_tests.py

Admin only (ADMIN_TOKEN or a key with the admin:keys scope). The audit log records which key changed, never its value.
"""
from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app import source_keys_tests
from app.ai import AIUnavailable
from app.core import source_keys as sk
from app.db import connect
from app.routers.keys import require_admin

router = APIRouter(tags=["source keys"])


class KeySpecOut(BaseModel):
    name: str
    label: str
    env_var: str
    help_url: str
    signup_note: str
    used_by: list[str]
    required: bool
    licence_note: str
    secret: bool
    choices: list[str] | None = None
    status: Literal["set", "env", "missing"]
    masked: str | None = Field(None, description="Last four characters of a secret value; contacts and settings in clear text")
    stored_unreadable: bool = Field(False, description="A saved value exists but cannot be decrypted with the current secret")
    updated_at: str | None = None
    updated_by: str | None = None
    last_test_at: str | None = None
    last_test_ok: bool | None = None
    has_test: bool


class KeyList(BaseModel):
    can_store: bool = Field(description="False when OPENCOMPANYFACTS_SECRET_KEY is not set (env-only mode)")
    items: list[KeySpecOut]


class KeyIn(BaseModel):
    value: str = Field(min_length=0, max_length=2000)


class TestOut(BaseModel):
    name: str
    ok: bool | None = Field(description="null when no test exists for this key")
    message: str


def _spec(name: str) -> dict:
    if name not in sk.SPECS:
        raise HTTPException(404, f"Unknown key '{name}'. Registered keys are listed by GET /v1/admin/source-keys.")
    return sk.SPECS[name]


def _out(name: str) -> KeySpecOut:
    spec = sk.SPECS[name]
    st = sk.key_status(name)
    return KeySpecOut(**{k: spec[k] for k in ("name", "label", "env_var", "help_url", "signup_note", "used_by",
                                              "required", "licence_note", "secret", "choices")},
                      **{k: v for k, v in st.items() if k != "name"}, has_test=name in source_keys_tests.TESTS)


def _audit(request: Request, actor: str, action: str, name: str) -> None:
    with connect() as conn:  # the key name only; values never reach the audit log
        conn.execute("insert into api_audit_log (actor, action, target, detail, request_id) values (%s,%s,%s,%s::jsonb,%s)",
                     (actor, action, name, json.dumps({}), getattr(request.state, "request_id", None)))
        conn.commit()


@router.get("/v1/admin/source-keys", response_model=KeyList, summary="Data-source keys and their status")
def list_source_keys(actor: str = Depends(require_admin)):
    return KeyList(can_store=sk.can_store(), items=[_out(n) for n in sk.SPECS])


@router.put("/v1/admin/source-keys/{name}", response_model=KeySpecOut, summary="Save a data-source key")
def put_source_key(name: str, body: KeyIn, request: Request, actor: str = Depends(require_admin)):
    spec = _spec(name)
    value = body.value.strip()
    if spec.get("choices") is not None and value not in spec["choices"]:
        raise HTTPException(422, f"Allowed values: {', '.join(repr(c) for c in spec['choices'])}")
    if not value and not spec.get("choices"):
        raise HTTPException(422, "Empty value. To remove a saved value, use DELETE.")
    try:
        sk.set_key(name, value, actor)
    except AIUnavailable as e:
        raise HTTPException(409, "OPENCOMPANYFACTS_SECRET_KEY is not set, so this instance cannot store keys. "
                                 f"Set the environment variable {spec['env_var']} instead, or set the secret and restart.") from e
    _audit(request, actor, "source_key.set", name)
    return _out(name)


@router.delete("/v1/admin/source-keys/{name}", status_code=204, summary="Remove a saved data-source key")
def delete_source_key(name: str, request: Request, actor: str = Depends(require_admin)):
    _spec(name)
    if sk.delete_key(name):
        _audit(request, actor, "source_key.delete", name)
    return Response(status_code=204)


@router.post("/v1/admin/source-keys/{name}/test", response_model=TestOut, summary="Test a data-source key")
def test_source_key(name: str, actor: str = Depends(require_admin)):
    _spec(name)
    ok, message = source_keys_tests.run(name, sk.get_key(name))
    if ok is not None and sk.key_status(name)["status"] == "set":
        sk.record_test(name, ok)
    return TestOut(name=name, ok=ok, message=message)
