"""Saved searches for reproducible coursework (owned by the user behind the calling API key).

  GET    /v1/me/saved-searches          list, newest first
  POST   /v1/me/saved-searches          save {name, kind, params}; the server stamps the date and data version
  GET    /v1/me/saved-searches/{id}     one saved search (with a ready-to-run API path)
  DELETE /v1/me/saved-searches/{id}

A saved search stores what was asked (route kind + parameters) and when, so a seminar paper can cite it and anyone can
re-run it. Results are not frozen: re-running shows today's data; `saved_at` and `api_version` record the context.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from app.core import auth
from app.core.config import settings
from app.db import connect
from app.i18n import tl
from app.routers.keys import require_key

router = APIRouter(prefix="/v1/me/saved-searches", tags=["saved searches"])

Kind = Literal["passages", "filings", "companies", "screener"]
API_PATH = {"passages": "/v1/search", "filings": "/v1/filings", "companies": "/v1/companies", "screener": "/v1/screener"}
WEB_PATH = {"passages": "/search", "filings": "/filings", "companies": "/companies", "screener": "/screener"}
MAX_PER_USER = 500


class SavedSearchIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: Kind = "passages"
    params: dict[str, str | int | float | bool | list[str]] = Field(default_factory=dict)

    @field_validator("params")
    @classmethod
    def _small(cls, v: dict) -> dict:
        if len(json.dumps(v)) > 4000:
            raise ValueError(tl("parameters too large (max 4000 characters as JSON)", "Parameter zu groß (höchstens 4000 Zeichen als JSON)"))
        if any(k.lower() in ("api_key", "key", "token", "apikey") for k in v):
            raise ValueError(tl("never store keys or tokens in a saved search", "Schlüssel oder Tokens nie in einer gespeicherten Suche ablegen"))
        return v


class SavedSearch(BaseModel):
    id: str
    name: str
    kind: str
    params: dict[str, Any]
    saved_at: datetime
    api_version: str | None
    api_path: str
    web_path: str


def _user_id(key: auth.KeyInfo) -> str:
    with connect() as conn:
        r = conn.execute("select user_id::text from api_keys where id = %s", (key.id,)).fetchone()
    if not r:
        raise HTTPException(401, tl("Unknown API key", "Unbekannter API-Schlüssel"))
    return r["user_id"]


def _out(r: dict) -> SavedSearch:
    q = r["query"] or {}
    kind, params = q.get("kind", "passages"), q.get("params", {})
    qs = urlencode(params, doseq=True)
    return SavedSearch(id=r["id"], name=r["name"], kind=kind, params=params, saved_at=r["created_at"],
                       api_version=q.get("api_version"), api_path=f"{API_PATH.get(kind, '/v1/search')}{'?' + qs if qs else ''}",
                       web_path=f"{WEB_PATH.get(kind, '/search')}{'?' + qs if qs else ''}")


def _uuid(v: str) -> str:
    try:
        return str(uuid.UUID(v))
    except ValueError as exc:
        raise HTTPException(404, tl("Saved search not found", "Gespeicherte Suche nicht gefunden")) from exc


@router.get("", response_model=list[SavedSearch])
def list_saved(key: auth.KeyInfo = Depends(require_key)) -> list[SavedSearch]:
    uid = _user_id(key)
    with connect() as conn:
        rows = conn.execute("select id::text, name, query, created_at from saved_searches where user_id = %s order by created_at desc",
                            (uid,)).fetchall()
    return [_out(r) for r in rows]


@router.post("", response_model=SavedSearch, status_code=201)
def create_saved(body: SavedSearchIn, key: auth.KeyInfo = Depends(require_key)) -> SavedSearch:
    uid = _user_id(key)
    query = {"kind": body.kind, "params": body.params, "api_version": settings().version}
    with connect() as conn:
        n = conn.execute("select count(*) as n from saved_searches where user_id = %s", (uid,)).fetchone()["n"]
        if n >= MAX_PER_USER:
            raise HTTPException(409, tl(f"At most {MAX_PER_USER} saved searches per user; delete some first.",
                                         f"Höchstens {MAX_PER_USER} gespeicherte Suchen je Nutzer; bitte zuerst einige löschen."))
        r = conn.execute("insert into saved_searches (user_id, name, query) values (%s, %s, %s) returning id::text, name, query, created_at",
                         (uid, body.name, json.dumps(query))).fetchone()
        conn.commit()
    return _out(r)


@router.get("/{search_id}", response_model=SavedSearch)
def get_saved(search_id: str, key: auth.KeyInfo = Depends(require_key)) -> SavedSearch:
    uid = _user_id(key)
    with connect() as conn:
        r = conn.execute("select id::text, name, query, created_at from saved_searches where id = %s and user_id = %s",
                         (_uuid(search_id), uid)).fetchone()
    if not r:
        raise HTTPException(404, tl("Saved search not found", "Gespeicherte Suche nicht gefunden"))
    return _out(r)


@router.delete("/{search_id}", status_code=204)
def delete_saved(search_id: str, key: auth.KeyInfo = Depends(require_key)) -> None:
    uid = _user_id(key)
    with connect() as conn:
        if not conn.execute("delete from saved_searches where id = %s and user_id = %s", (_uuid(search_id), uid)).rowcount:
            raise HTTPException(404, tl("Saved search not found", "Gespeicherte Suche nicht gefunden"))
        conn.commit()
