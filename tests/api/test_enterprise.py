"""Enterprise API standards: problem+json, request ids, keys, scopes, rate limits, ETag, health, metrics.

Runs against the dev database. Test keys belong to *@ent-test.example.org and are deleted afterwards.
Requests come from non-trusted client addresses (TEST-NET-3) so the anonymous limits apply.
"""
from __future__ import annotations

import dataclasses
import itertools

import pytest
from fastapi.testclient import TestClient

from app.core import auth, middleware, pagination
from app.core.config import settings
from app.db import connect
from app.main import app

_ip = itertools.count(10)
TEST_DOMAIN = "ent-test.example.org"


def client(ip: str | None = None) -> TestClient:
    return TestClient(app, client=(ip or f"203.0.113.{next(_ip)}", 40000))


def admin_headers() -> dict[str, str]:
    token = settings().admin_token
    if not token:
        pytest.skip("ADMIN_TOKEN not configured")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module", autouse=True)
def _cleanup():
    yield
    with connect() as conn:
        ids = [r["id"] for r in conn.execute(
            "select k.id::text as id from api_keys k join users u on u.id = k.user_id where u.email like %s", (f"%@{TEST_DOMAIN}",)).fetchall()]
        if ids:
            conn.execute("delete from api_usage where identity = any(%s)", (ids,))
            conn.execute("delete from api_audit_log where target = any(%s)", (ids,))
        conn.execute("delete from api_keys where user_id in (select id from users where email like %s)", (f"%@{TEST_DOMAIN}",))
        conn.execute("delete from users where email like %s", (f"%@{TEST_DOMAIN}",))
        conn.commit()
    auth.invalidate_cache()


def make_key(c: TestClient, **body) -> dict:
    payload = {"name": "pytest", "owner_email": f"student@{TEST_DOMAIN}", **body}
    r = c.post("/v1/admin/keys", json=payload, headers=admin_headers())
    assert r.status_code == 201, r.text
    return r.json()


# ── errors and ids ──────────────────────────────────────────────

def test_404_is_problem_json_with_request_id():
    r = client().get("/v1/filings/not-a-uuid")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["status"] == 404 and body["title"] == "Not Found"
    assert isinstance(body["detail"], str)  # web reads detail as a string
    assert body["request_id"] == r.headers["x-request-id"]
    assert body["instance"] == "/v1/filings/not-a-uuid"


def test_validation_error_is_problem_json():
    r = client().get("/v1/filings", params={"limit": 0})
    assert r.status_code == 422
    body = r.json()
    assert r.headers["content-type"].startswith("application/problem+json")
    assert body["type"].endswith("/validation-error") and body["errors"] and isinstance(body["detail"], str)


def test_unknown_route_is_problem_json():
    r = client().get("/v1/does-not-exist")
    assert r.status_code == 404 and r.json()["status"] == 404


def test_request_id_is_echoed_or_generated():
    c = client()
    assert c.get("/healthz", headers={"X-Request-ID": "trace-abc-12345"}).headers["x-request-id"] == "trace-abc-12345"
    generated = c.get("/healthz", headers={"X-Request-ID": "bad id with spaces\n"}).headers["x-request-id"]
    assert generated != "bad id with spaces\n" and len(generated) == 32


def test_security_and_version_headers():
    r = client().get("/v1/stats")
    assert r.status_code == 200
    h = r.headers
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
    assert "default-src 'none'" in h["content-security-policy"]
    assert h["x-api-version"] == settings().version
    assert h["cache-control"].startswith("public")


# ── health and metrics ──────────────────────────────────────────

def test_health_and_ready():
    c = client()
    assert c.get("/healthz").json()["status"] == "ok"
    r = c.get("/readyz")
    assert r.status_code == 200 and r.json()["checks"]["database"] == "ok"


def test_metrics_protected():
    assert client().get("/metrics").status_code == 401
    r = client().get("/metrics", headers=admin_headers())
    assert r.status_code == 200 and "opencompanyfacts_http_requests_total" in r.text
    assert TestClient(app).get("/metrics").status_code == 200  # trusted dev client


# ── caching ─────────────────────────────────────────────────────

def test_etag_304():
    c = client()
    r = c.get("/v1/filing-types")
    tag = r.headers["etag"]
    assert tag.startswith('W/"')
    r2 = c.get("/v1/filing-types", headers={"If-None-Match": tag})
    assert r2.status_code == 304 and r2.content == b""


def test_gzip():
    r = client().get("/v1/filing-types", headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip"


# ── rate limits ─────────────────────────────────────────────────

def test_anonymous_rate_limit_headers_and_429(monkeypatch):
    low = dataclasses.replace(settings(), rate_anon_per_min=3)
    monkeypatch.setattr(middleware, "settings", lambda: low)
    c = client()
    seen = [c.get("/v1/filing-types") for _ in range(4)]
    assert [r.status_code for r in seen[:3]] == [200, 200, 200]
    assert seen[0].headers["ratelimit-limit"] == "3"
    assert int(seen[2].headers["ratelimit-remaining"]) == 0
    r = seen[3]
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1
    assert r.headers["content-type"].startswith("application/problem+json")
    # another client has its own bucket
    assert client().get("/v1/filing-types").status_code == 200


def test_key_raises_limit(monkeypatch):
    c = client()
    k = make_key(c, tier="research")
    low = dataclasses.replace(settings(), rate_anon_per_min=2)
    monkeypatch.setattr(middleware, "settings", lambda: low)
    keyed = [c.get("/v1/filing-types", headers={"X-API-Key": k["key"]}) for _ in range(4)]
    assert all(r.status_code == 200 for r in keyed)
    assert keyed[0].headers["ratelimit-limit"] == str(settings().rate_tier_per_min["research"])


def test_daily_quota():
    c = client()
    k = make_key(c, daily_quota=2)
    h = {"X-API-Key": k["key"]}
    assert c.get("/v1/filing-types", headers=h).status_code == 200
    assert c.get("/v1/filing-types", headers=h).status_code == 200
    r = c.get("/v1/filing-types", headers=h)
    assert r.status_code == 429 and r.json()["title"] == "Quota Exceeded"


# ── keys ────────────────────────────────────────────────────────

def test_key_lifecycle():
    c = client()
    k = make_key(c, scopes=["read", "export"], description="lifecycle")
    secret = k["key"]
    assert secret.startswith("of_") and k["prefix"] == auth.key_prefix(secret)
    assert k["status"] == "active" and k["scopes"] == ["export", "read"]
    with connect() as conn:  # only the HMAC is stored
        row = conn.execute("select key_hash from api_keys where id = %s", (k["id"],)).fetchone()
    assert row["key_hash"] == auth.hash_key(secret) and secret not in row["key_hash"]

    listed = c.get("/v1/admin/keys", params={"q": k["prefix"]}, headers=admin_headers()).json()
    assert any(i["id"] == k["id"] for i in listed["items"])
    assert all("key" not in i and "key_hash" not in i for i in listed["items"])

    me = c.get("/v1/me", headers={"X-API-Key": secret})
    assert me.status_code == 200 and me.json()["prefix"] == k["prefix"] and me.headers["cache-control"] == "no-store"
    assert c.get("/v1/me", headers={"Authorization": f"Bearer {secret}"}).status_code == 200

    rot = c.post(f"/v1/admin/keys/{k['id']}/rotate", headers=admin_headers())
    assert rot.status_code == 201 and rot.json()["key"] != secret
    assert c.get("/v1/me", headers={"X-API-Key": secret}).status_code == 401  # old key revoked
    new = rot.json()

    assert c.post(f"/v1/admin/keys/{new['id']}/revoke", headers=admin_headers()).json()["status"] == "revoked"
    r = c.get("/v1/stats", headers={"X-API-Key": new["key"]})
    assert r.status_code == 401 and r.headers["content-type"].startswith("application/problem+json")

    audit = c.get("/v1/admin/audit", headers=admin_headers()).json()
    actions = {(a["action"], a["target"]) for a in audit}
    assert ("key.create", k["id"]) in actions and ("key.rotate", k["id"]) in actions and ("key.revoke", new["id"]) in actions


def test_unknown_key_is_401_and_anonymous_still_works():
    c = client()
    assert c.get("/v1/stats", headers={"X-API-Key": "of_dev_doesnotexist"}).status_code == 401
    assert c.get("/v1/stats").status_code == 200


def test_key_in_query_string_refused():
    r = client().get("/v1/stats", params={"api_key": "of_dev_whatever"})
    assert r.status_code == 400 and "header" in r.json()["detail"]


def test_admin_requires_token():
    c = client()
    assert c.get("/v1/admin/keys").status_code == 401
    assert c.get("/v1/admin/keys", headers={"Authorization": "Bearer wrong-token"}).status_code == 401
    assert c.post("/v1/admin/keys", json={"name": "x", "owner_email": f"x@{TEST_DOMAIN}"}).status_code == 401


def test_second_identity_cannot_manage_or_see_other_keys():
    c = client()
    a = make_key(c, owner_email=f"alice@{TEST_DOMAIN}")
    b = make_key(c, owner_email=f"bob@{TEST_DOMAIN}")
    hb = {"X-API-Key": b["key"]}
    # a read-only key is refused in the admin area
    assert c.get("/v1/admin/keys", headers=hb).status_code == 403
    assert c.post(f"/v1/admin/keys/{a['id']}/revoke", headers=hb).status_code == 403
    assert c.get(f"/v1/admin/keys/{a['id']}/usage", headers=hb).status_code == 403
    # /v1/me only ever describes the caller
    c.get("/v1/filing-types", headers={"X-API-Key": a["key"]})
    mine = c.get("/v1/me/usage", headers=hb).json()
    assert mine["identity"] == b["prefix"]
    assert all(row["route"] != "/v1/filing-types" for row in mine["rows"])
    assert c.get("/v1/me/usage", headers={"X-API-Key": a["key"]}).json()["requests"] >= 1
    # anonymous gets nothing
    assert c.get("/v1/me").status_code == 401


def test_admin_scope_key_can_manage():
    c = client()
    k = make_key(c, scopes=["read", "admin:keys"])
    r = c.get("/v1/admin/keys", headers={"X-API-Key": k["key"]})
    assert r.status_code == 200


def test_create_validation():
    c = client()
    h = admin_headers()
    assert c.post("/v1/admin/keys", json={"name": "x", "owner_email": "not-an-email"}, headers=h).status_code == 422
    assert c.post("/v1/admin/keys", json={"name": "x", "owner_email": f"x@{TEST_DOMAIN}", "scopes": ["root"]}, headers=h).status_code == 422
    assert c.post("/v1/admin/keys", json={"name": "x", "owner_email": f"x@{TEST_DOMAIN}", "tier": "gold"}, headers=h).status_code == 422
    assert c.get("/v1/admin/keys/not-a-uuid", headers=h).status_code == 404


def test_usage_metered_per_route():
    c = client()
    k = make_key(c)
    h = {"X-API-Key": k["key"]}
    for _ in range(3):
        c.get("/v1/filing-types", headers=h)
    u = c.get(f"/v1/admin/keys/{k['id']}/usage", headers=admin_headers()).json()
    row = next(r for r in u["rows"] if r["route"] == "/v1/filing-types")
    assert row["requests"] == 3 and u["today"] >= 3


# ── pagination, versioning, OpenAPI ─────────────────────────────

def test_cursor_pagination_matches_offset():
    c = client()
    p1 = c.get("/v1/filings", params={"limit": 5}).json()
    if p1["total"] < 10:
        pytest.skip("not enough filings")
    assert p1["next_cursor"]
    p2 = c.get("/v1/filings", params={"limit": 5, "cursor": p1["next_cursor"]}).json()
    by_offset = c.get("/v1/filings", params={"limit": 5, "offset": 5}).json()
    assert [i["id"] for i in p2["items"]] == [i["id"] for i in by_offset["items"]]
    assert c.get("/v1/filings", params={"cursor": "%%%"}).status_code == 400
    assert c.get("/v1/filings", params={"cursor": pagination.encode({"id": "nope"})}).status_code == 400


def test_deprecated_route_headers():
    c = client()
    any_company = c.get("/v1/companies", params={"limit": 1}).json()["items"]
    if not any_company:
        pytest.skip("no companies")
    r = c.get(f"/v1/companies/{any_company[0]['slug']}/peers")
    assert r.status_code == 200 and "deprecation" in r.headers and "sunset" in r.headers
    assert 'rel="successor-version"' in r.headers["link"]


def test_openapi_policy():
    s = client().get("/v1/openapi.json").json()
    assert {"ApiKey", "AdminToken"} <= set(s["components"]["securitySchemes"])
    assert "Problem" in s["components"]["schemas"]
    assert s["paths"]["/v1/companies/{key}/peers"]["get"]["deprecated"] is True
    assert "Versioning" in s["info"]["description"]
    tags = {t["name"] for t in s["tags"]}
    assert {"companies", "filings", "keys", "meta"} <= tags
