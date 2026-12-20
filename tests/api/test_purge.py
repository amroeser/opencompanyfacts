"""Erasure of a key holder (DELETE /v1/admin/keys/{id}?purge=true): key, usage, saved searches and the holder go."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core import auth
from app.core.config import settings
from app.db import connect
from app.main import app

DOMAIN = "purge-test.example.org"


def admin() -> dict[str, str]:
    if not settings().admin_token:
        pytest.skip("ADMIN_TOKEN not configured")
    return {"Authorization": f"Bearer {settings().admin_token}"}


@pytest.fixture(autouse=True)
def _cleanup():
    yield
    with connect() as conn:
        conn.execute("delete from api_keys where user_id in (select id from users where email like %s)", (f"%@{DOMAIN}",))
        conn.execute("delete from users where email like %s", (f"%@{DOMAIN}",))
        conn.commit()
    auth.invalidate_cache()


def test_purge_erases_key_holder_and_their_data():
    c = TestClient(app, client=("203.0.113.250", 40000))
    r = c.post("/v1/admin/keys", json={"name": "purge", "owner_email": f"student@{DOMAIN}"}, headers=admin())
    assert r.status_code == 201, r.text
    key = r.json()
    r = c.post("/v1/me/saved-searches", json={"name": "mine", "params": {"q": "revenue"}}, headers={"X-API-Key": key["key"]})
    assert r.status_code == 201, r.text

    r = c.delete(f"/v1/admin/keys/{key['id']}", params={"purge": "true"}, headers=admin())
    assert r.status_code == 204, r.text
    with connect() as conn:
        assert conn.execute("select count(*) as n from api_keys where id = %s", (key["id"],)).fetchone()["n"] == 0
        assert conn.execute("select count(*) as n from users where email = %s", (f"student@{DOMAIN}",)).fetchone()["n"] == 0
        assert conn.execute("select count(*) as n from api_usage where identity = %s", (key["id"],)).fetchone()["n"] == 0
        audit = conn.execute("select detail from api_audit_log where target = %s and action = 'key.purge'", (key["id"],)).fetchone()
        assert audit and DOMAIN not in str(audit["detail"])
    # the erased key no longer authenticates
    assert c.get("/v1/me/saved-searches", headers={"X-API-Key": key["key"]}).status_code == 401


def test_delete_without_purge_only_revokes():
    c = TestClient(app, client=("203.0.113.251", 40000))
    key = c.post("/v1/admin/keys", json={"name": "revoke", "owner_email": f"other@{DOMAIN}"}, headers=admin()).json()
    r = c.delete(f"/v1/admin/keys/{key['id']}", headers=admin())
    assert r.status_code == 200 and r.json()["status"] == "revoked"
