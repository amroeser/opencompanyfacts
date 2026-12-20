"""Settings › Data sources & API keys: registry, encrypted storage, environment fallback, admin-only API, no leaks.

Runs against the dev database. Test keys use a temporary registry file and are removed afterwards.
"""
from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

from app.core import source_keys as sk
from app.core.config import settings
from app.db import connect
from app.main import app

NAME = "TEST_SOURCE_KEY"
SECRET_VALUE = "sk-test-0123456789abcdefWXYZ"
CONTACT = "TEST_SOURCE_CONTACT"


@pytest.fixture
def registry(tmp_path, monkeypatch):
    spec = tmp_path / "source_keys.yaml"
    spec.write_text(f"""
- name: {CONTACT}
  label: Test contact
  env_var: {CONTACT}
  help_url: https://example.org/contact
  signup_note: none
  used_by: [tests]
  required: false
  licence_note: contact string
  secret: false
- name: {NAME}
  label: Test key
  env_var: {NAME}_ENV
  help_url: https://example.org/key
  signup_note: none
  used_by: [tests]
  required: false
  licence_note: shown on this instance only
""", encoding="utf-8")
    monkeypatch.setattr(sk, "SPEC_FILE", spec)
    sk._load_specs.cache_clear()
    sk.invalidate()
    yield
    with connect() as conn:
        conn.execute("delete from source_keys where name in (%s, %s)", (NAME, CONTACT))
        conn.execute("delete from api_audit_log where target in (%s, %s)", (NAME, CONTACT))
        conn.commit()
    sk._load_specs.cache_clear()
    sk.invalidate()


@pytest.fixture
def secret(monkeypatch):
    monkeypatch.setenv("OPENCOMPANYFACTS_SECRET_KEY", "test-secret-for-source-keys-0123456789")


def admin() -> dict[str, str]:
    if not settings().admin_token:
        pytest.skip("ADMIN_TOKEN not configured")
    return {"Authorization": f"Bearer {settings().admin_token}"}


def client() -> TestClient:
    return TestClient(app, client=("203.0.113.240", 40000))


def test_registry_has_the_seed_keys():
    sk._load_specs.cache_clear()
    for name in ("SEC_USER_AGENT", "OPENFIGI_API_KEY", "TWELVEDATA_API_KEY", "REDDIT_CLIENT_ID", "PRICES_PROVIDER"):
        assert name in sk.SPECS
    names = [s["name"] for s in sk.SPECS.values()]
    assert names == sorted(names), "keep app/source_keys.yaml sorted by name"


def test_env_fallback_and_missing(registry, monkeypatch):
    monkeypatch.delenv(f"{NAME}_ENV", raising=False)
    assert sk.get_key(NAME) is None
    assert sk.key_status(NAME)["status"] == "missing"
    monkeypatch.setenv(f"{NAME}_ENV", SECRET_VALUE)
    assert sk.get_key(NAME) == SECRET_VALUE
    st = sk.key_status(NAME)
    assert st["status"] == "env" and st["masked"].endswith("WXYZ") and SECRET_VALUE not in str(st)


def test_stored_value_is_encrypted_and_wins_over_env(registry, secret, monkeypatch):
    monkeypatch.setenv(f"{NAME}_ENV", "from-the-environment-1111")
    sk.set_key(NAME, SECRET_VALUE, "pytest")
    with connect() as conn:
        enc = conn.execute("select value_enc from source_keys where name = %s", (NAME,)).fetchone()["value_enc"]
    assert SECRET_VALUE not in enc
    assert sk.get_key(NAME) == SECRET_VALUE
    assert sk.key_status(NAME)["status"] == "set"
    assert sk.delete_key(NAME)
    assert sk.get_key(NAME) == "from-the-environment-1111"


def test_wrong_secret_reads_as_unreadable_not_as_value(registry, secret, monkeypatch):
    sk.set_key(NAME, SECRET_VALUE, "pytest")
    monkeypatch.setenv("OPENCOMPANYFACTS_SECRET_KEY", "another-secret-9876543210")
    monkeypatch.delenv(f"{NAME}_ENV", raising=False)
    sk.invalidate()
    st = sk.key_status(NAME)
    assert st["stored_unreadable"] and st["status"] == "missing" and sk.get_key(NAME) is None


def test_api_is_admin_only(registry):
    c = client()
    assert c.get("/v1/admin/source-keys").status_code == 401
    assert c.put(f"/v1/admin/source-keys/{NAME}", json={"value": SECRET_VALUE}).status_code == 401
    assert c.delete(f"/v1/admin/source-keys/{NAME}").status_code == 401
    assert c.post(f"/v1/admin/source-keys/{NAME}/test").status_code == 401


def test_api_round_trip_never_returns_the_value(registry, secret, caplog):
    caplog.set_level(logging.DEBUG)
    c = client()
    r = c.put(f"/v1/admin/source-keys/{NAME}", json={"value": SECRET_VALUE}, headers=admin())
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "set" and r.json()["masked"] == "••••••••WXYZ"
    listing = c.get("/v1/admin/source-keys", headers=admin())
    assert listing.status_code == 200
    body = listing.text
    assert SECRET_VALUE not in body and SECRET_VALUE not in r.text
    item = next(i for i in listing.json()["items"] if i["name"] == NAME)
    assert item["status"] == "set" and item["has_test"] is False
    t = c.post(f"/v1/admin/source-keys/{NAME}/test", headers=admin()).json()
    assert t["ok"] is None and "No test" in t["message"]
    with connect() as conn:
        audit = conn.execute("select action, detail::text as d from api_audit_log where target = %s", (NAME,)).fetchall()
    assert any(a["action"] == "source_key.set" for a in audit) and all(SECRET_VALUE not in a["d"] for a in audit)
    assert SECRET_VALUE not in caplog.text
    assert c.delete(f"/v1/admin/source-keys/{NAME}", headers=admin()).status_code == 204
    assert c.delete(f"/v1/admin/source-keys/{NAME}", headers=admin()).status_code == 204  # idempotent


def test_contact_is_shown_in_clear_text(registry, secret):
    c = client()
    r = c.put(f"/v1/admin/source-keys/{CONTACT}", json={"value": "My Project me@example.org"}, headers=admin())
    assert r.status_code == 200 and r.json()["masked"] == "My Project me@example.org"


def test_put_without_secret_explains_env_only_mode(registry, monkeypatch):
    monkeypatch.setenv("OPENCOMPANYFACTS_SECRET_KEY", "")
    monkeypatch.setattr("app.core.config._dotenv", lambda: {})
    r = client().put(f"/v1/admin/source-keys/{NAME}", json={"value": SECRET_VALUE}, headers=admin())
    assert r.status_code == 409 and f"{NAME}_ENV" in r.text and SECRET_VALUE not in r.text


def test_unknown_key_and_invalid_choice(registry):
    c = client()
    assert c.put("/v1/admin/source-keys/NOT_REGISTERED", json={"value": "x"}, headers=admin()).status_code == 404
    sk._load_specs.cache_clear()
    sk.SPEC_FILE.write_text(sk.SPEC_FILE.read_text() + "  choices: ['', 'a']\n", encoding="utf-8")
    sk._load_specs.cache_clear()
    assert c.put(f"/v1/admin/source-keys/{NAME}", json={"value": "b"}, headers=admin()).status_code == 422


def test_sec_contact_test_checks_format():
    from app import source_keys_tests as t
    assert t.run("SEC_USER_AGENT", "Project you@example.org")[0] is True
    assert t.run("SEC_USER_AGENT", "no contact here")[0] is False


def test_source_keys_never_exported():
    from app.exports import EXCLUDED_TABLES
    assert "source_keys" in EXCLUDED_TABLES
