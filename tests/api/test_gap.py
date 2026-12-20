"""Sandboxed originals, near-realtime EDGAR, batch resolve/search, webhooks, saved searches.

Runs against the dev database. Test keys belong to *@gap-test.example.org, test webhooks carry the description
marker below; both are deleted afterwards. No network calls except to a local HTTP receiver.
"""
from __future__ import annotations

import http.server
import itertools
import json
import threading
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import originals, webhooks
from app.core import auth
from app.core.config import settings
from app.db import connect
from app.edgar_live import Entry, enqueue_annual, new_by_company
from app.main import app
from app.sandbox import app as sandbox_app
from app.worker import _every

_ip = itertools.count(10)
TEST_DOMAIN = "gap-test.example.org"
MARK = "pytest-gap"
ASML = {"lei": "724500Y6DUVHQD6OXN27", "cik": "0000937966", "isin": "NL0010273215", "figi": "BBG000C1HT47", "slug": "asml-holding-n-v"}


def client() -> TestClient:
    return TestClient(app, client=(f"203.0.113.{next(_ip)}", 40000))


def admin_headers() -> dict[str, str]:
    token = settings().admin_token
    if not token:
        pytest.skip("ADMIN_TOKEN not configured")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module", autouse=True)
def _cleanup():
    with connect() as conn:
        cursor = conn.execute("select last_seen from webhook_cursor where id").fetchone()["last_seen"]
    yield
    with connect() as conn:
        conn.execute("delete from webhook_endpoints where description = %s", (MARK,))
        conn.execute("update webhook_cursor set last_seen = greatest(last_seen, %s) where id", (cursor,))
        conn.execute("delete from saved_searches where user_id in (select id from users where email like %s)", (f"%@{TEST_DOMAIN}",))
        ids = [r["id"] for r in conn.execute(
            "select k.id::text as id from api_keys k join users u on u.id = k.user_id where u.email like %s", (f"%@{TEST_DOMAIN}",)).fetchall()]
        if ids:
            conn.execute("delete from api_usage where identity = any(%s)", (ids,))
            conn.execute("delete from api_audit_log where target = any(%s)", (ids,))
        conn.execute("delete from api_keys where user_id in (select id from users where email like %s)", (f"%@{TEST_DOMAIN}",))
        conn.execute("delete from users where email like %s", (f"%@{TEST_DOMAIN}",))
        conn.commit()
    auth.invalidate_cache()


def one(sql: str, args=()) -> dict | None:
    with connect() as conn:
        return conn.execute(sql, args).fetchone()


# ───────────────────────── 1. sandboxed originals ─────────────────────────

def test_asset_paths_stay_inside_the_document_folder():
    remote = originals.Original(name="doc.htm", mime="text/html", url="https://www.sec.gov/Archives/edgar/data/1/2/doc.htm")
    assert originals.asset_location(remote, "img_g1.gif") == ("remote", "https://www.sec.gov/Archives/edgar/data/1/2/img_g1.gif")
    for bad in ("../x.gif", "../../etc/passwd", "/etc/passwd.png", "https://evil.example/x.png", "x.js", "x.html", "a/../../b.png", ""):
        assert originals.asset_location(remote, bad) is None, bad


def test_sandbox_serves_html_with_strict_csp_and_refuses_the_rest():
    small = one("""select f.id::text as id, d.original_name from filing_documents d join filings f on f.id = d.filing_id
                   where d.stored and d.mime_type like '%%xhtml%%' order by d.size_bytes limit 1""")
    if not small:
        pytest.skip("no stored XHTML original")
    sb = TestClient(sandbox_app)
    r = sb.get(f"/f/{small['id']}", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"].endswith(small["original_name"])
    r = sb.get(f"/f/{small['id']}/{small['original_name']}")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/xhtml+xml")
    csp = r.headers["content-security-policy"]
    assert csp.startswith("sandbox;") and "default-src 'none'" in csp and "script-src" not in csp
    assert "frame-ancestors" in csp and "form-action 'none'" in csp
    assert r.headers["x-content-type-options"] == "nosniff"
    assert sb.get(f"/f/{small['id']}/evil.js").status_code == 404
    assert sb.get(f"/f/{small['id']}/..%2F..%2F..%2Fsecret.png").status_code == 404
    assert sb.get("/f/not-a-uuid/x.htm").status_code == 404
    assert sb.post(f"/f/{small['id']}/{small['original_name']}").status_code == 405


def test_pdf_originals_are_not_rendered_inline():
    pdf = one("select filing_id::text as id from filing_documents where role = 'main' and mime_type = 'application/pdf' limit 1")
    if not pdf:
        pytest.skip("no PDF original")
    r = client().get(f"/v1/filings/{pdf['id']}/original")
    assert r.status_code == 200 and r.json()["renderable"] is False and r.json()["sandbox_url"] is None
    orig = originals.resolve(pdf["id"])
    assert TestClient(sandbox_app).get(f"/f/{pdf['id']}/{orig.name}").status_code == 415


def test_original_route_points_at_the_sandbox_origin():
    sec = one("select filing_id::text as id from sec_filing_meta where primary_document ~* '\\.htm$' limit 1")
    r = client().get(f"/v1/filings/{sec['id']}/original")
    assert r.status_code == 200
    body = r.json()
    assert body["renderable"] and body["sandbox_url"].startswith(settings().sandbox_origin + f"/f/{sec['id']}/")
    assert client().get("/v1/filings/00000000-0000-0000-0000-000000000000/original").status_code == 404


# ───────────────────────── 2. near-realtime EDGAR ─────────────────────────

def _entry(form, cik, acc):
    return Entry(form=form, cik=cik, name="x", accession=acc, updated="")


def test_only_new_accessions_of_tracked_companies_are_ingested():
    known = one("select s.accession, s.cik from sec_filing_meta s join sec_company_meta m on m.cik = s.cik limit 1")
    es = [_entry("10-Q", "0000937966", "0009999999-26-000001"), _entry("8-K", "0009999999", "0009999999-26-000003"),
          _entry("10-K", known["cik"], known["accession"])]
    with connect() as conn:
        todo = new_by_company(conn, es)
        assert list(todo) == ["0000937966"]  # untracked CIK and the already stored accession are skipped
        assert [e.accession for e in todo["0000937966"]] == ["0009999999-26-000001"]
        assert enqueue_annual(conn, ["0009999999-26-000001"]) == 0  # not stored, nothing queued
        conn.rollback()


def test_every_five_minutes():
    t = datetime(2026, 11, 8, 10, 7, 30, tzinfo=UTC)
    assert _every(t, minutes=5) == datetime(2026, 11, 8, 10, 10, tzinfo=UTC)
    assert _every(datetime(2026, 11, 8, 10, 55, tzinfo=UTC), minutes=5) == datetime(2026, 11, 8, 11, 0, tzinfo=UTC)


# ───────────────────────── 3. batch resolve and batch search ─────────────────────────

def test_batch_resolve_all_identifier_types():
    items = [{"value": ASML["lei"]}, {"value": ASML["isin"]}, {"value": "937966"}, {"value": ASML["figi"]},
             {"value": "ASML", "id_type": "ticker", "mic": "XAMS"}, {"value": "ASML Holding NV", "id_type": "name"},
             {"value": "AAL", "id_type": "ticker"}, {"value": "ZZZZZZZZZZZZZZZZZZ00"}, {"value": "??", "id_type": "isin"}]
    r = client().post("/v1/companies/resolve", json={"items": items})
    assert r.status_code == 200, r.text
    res = r.json()["results"]
    for i, method in enumerate(["lei", "isin", "cik", "figi", "ticker"]):
        assert res[i]["status"] == "matched" and res[i]["company"]["slug"] == ASML["slug"] and res[i]["method"] == method, res[i]
    assert res[5]["status"] == "matched" and res[5]["company"]["slug"] == ASML["slug"]
    assert res[6]["status"] == "ambiguous" and len(res[6]["candidates"]) >= 2
    assert res[7]["status"] == "not_found" and res[7]["id_type"] == "lei"
    assert res[8]["status"] == "invalid"
    body = r.json()
    assert body["matched"] == 6 and body["ambiguous"] == 1 and body["not_found"] == 1 and body["invalid"] == 1


def test_batch_resolve_limits():
    assert client().post("/v1/companies/resolve", json={"items": []}).status_code == 422
    assert client().post("/v1/companies/resolve", json={"items": [{"value": "x"}] * 501}).status_code == 422


def test_batch_search_per_filing():
    with connect() as conn:
        ids = [r["id"] for r in conn.execute(
            """select f.id::text as id from filings f where exists (select 1 from filing_chunks ch where ch.filing_id = f.id
               and ch.tsv @@ websearch_to_tsquery('english', 'revenue')) limit 2""").fetchall()]
    if len(ids) < 2:
        pytest.skip("not enough filings with text")
    bogus = "00000000-0000-0000-0000-000000000001"
    r = client().post("/v1/search/batch", json={"q": "revenue", "filing_ids": [*ids, bogus], "mode": "text", "k_per_filing": 2})
    assert r.status_code == 200, r.text
    fs = r.json()["filings"]
    assert [f["filing_id"] for f in fs] == [*ids, bogus]
    for f in fs[:2]:
        assert f["found"] and f["has_text"] and 1 <= len(f["passages"]) <= 2
        assert all(p["chunk_id"] and p["char_start"] >= 0 for p in f["passages"])
    assert fs[2] == {**fs[2], "found": False, "passages": []}
    assert client().post("/v1/search/batch", json={"q": "revenue", "filing_ids": [bogus] * 51}).status_code == 422
    assert client().post("/v1/search/batch", json={"q": "revenue", "filing_ids": ["nope"]}).status_code == 422


# ───────────────────────── 4. webhooks ─────────────────────────

def test_signature_roundtrip_window_and_tamper():
    body = b'{"a":1}'
    h = webhooks.sign("whsec_x", body, ts=1_000_000)
    assert webhooks.verify("whsec_x", h, body, now=1_000_100)
    assert not webhooks.verify("whsec_x", h, body, now=1_000_000 + 301)  # outside the 300 s window
    assert not webhooks.verify("whsec_x", h, b'{"a":2}', now=1_000_100)
    assert not webhooks.verify("whsec_y", h, body, now=1_000_100)
    assert not webhooks.verify("whsec_x", "garbage", body)


def test_url_policy(monkeypatch):
    monkeypatch.delenv("WEBHOOKS_ALLOW_PRIVATE_TARGETS", raising=False)
    assert "private" in webhooks.url_problem("http://127.0.0.1:9/x", production=False)   # private: refused everywhere
    assert "private" in webhooks.url_problem("http://169.254.169.254/latest/meta-data/", production=False)
    monkeypatch.setenv("WEBHOOKS_ALLOW_PRIVATE_TARGETS", "1")
    assert webhooks.url_problem("http://127.0.0.1:9/x", production=False) is None        # opt-in on a dev machine only
    assert "private" in webhooks.url_problem("https://127.0.0.1/x", production=True)     # never in production
    assert webhooks.url_problem("http://example.org/x", production=True) == "production endpoints must use https"
    assert webhooks.url_problem("https://user:pw@example.org/", production=False)
    assert webhooks.url_problem("ftp://example.org/", production=False)


class _Receiver(http.server.BaseHTTPRequestHandler):
    got: list[tuple[dict, bytes]] = []
    status = 200

    def do_POST(self):  # noqa: N802
        body = self.rfile.read(int(self.headers["content-length"]))
        _Receiver.got.append((dict(self.headers), body))
        self.send_response(_Receiver.status)
        self.end_headers()

    def log_message(self, *a):
        pass


@pytest.fixture()
def receiver(monkeypatch):
    monkeypatch.setenv("WEBHOOKS_ALLOW_PRIVATE_TARGETS", "1")   # the receiver listens on 127.0.0.1
    srv = http.server.HTTPServer(("127.0.0.1", 0), _Receiver)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _Receiver.got, _Receiver.status = [], 200
    yield f"http://127.0.0.1:{srv.server_address[1]}/hook"
    srv.shutdown()


def test_webhook_admin_test_delivery_retry_and_replay(receiver):
    c = client()
    assert c.post("/v1/admin/webhooks", json={"url": receiver}).status_code == 401  # admin only
    r = c.post("/v1/admin/webhooks", json={"url": receiver, "description": MARK}, headers=admin_headers())
    assert r.status_code == 201, r.text
    hook = r.json()
    secret = hook["secret"]
    assert secret.startswith("whsec_")
    listed = c.get("/v1/admin/webhooks", headers=admin_headers()).json()
    assert all("secret" not in w for w in listed) and any(w["id"] == hook["id"] for w in listed)

    # test delivery: signed, verifiable, logged
    d = c.post(f"/v1/admin/webhooks/{hook['id']}/test", headers=admin_headers()).json()
    with connect() as conn:
        conn.execute("update webhook_deliveries set next_attempt_at = now() - interval '1 second' where id = %s", (d["id"],))
        conn.commit()
        webhooks.send_due(conn, limit=20, max_seconds=10)
    headers, body = next((h, b) for h, b in _Receiver.got if h.get("X-OpenCompanyFacts-Delivery") == d["id"])
    assert webhooks.verify(secret, headers["X-OpenCompanyFacts-Signature"], body)
    assert json.loads(body)["type"] == "webhook.test" and headers["X-OpenCompanyFacts-Event"] == "webhook.test"
    detail = c.get(f"/v1/admin/webhooks/deliveries/{d['id']}", headers=admin_headers()).json()
    assert detail["status"] == "delivered" and detail["attempts"] == 1 and detail["attempt_log"][0]["status_code"] == 200

    # failing receiver: pending with backoff, attempt logged; replay after recovery delivers
    _Receiver.status = 500
    d2 = c.post(f"/v1/admin/webhooks/{hook['id']}/test", headers=admin_headers()).json()
    with connect() as conn:
        conn.execute("update webhook_deliveries set next_attempt_at = now() - interval '1 second' where id = %s", (d2["id"],))
        conn.commit()
        webhooks.send_due(conn, limit=20, max_seconds=10)
    det = c.get(f"/v1/admin/webhooks/deliveries/{d2['id']}", headers=admin_headers()).json()
    assert det["status"] == "pending" and det["last_status_code"] == 500 and det["attempts"] == 1
    assert datetime.fromisoformat(det["next_attempt_at"]) > datetime.now(UTC) + timedelta(seconds=30)
    _Receiver.status = 200
    rep = c.post(f"/v1/admin/webhooks/deliveries/{d2['id']}/replay", headers=admin_headers()).json()
    assert rep["status"] == "delivered" and rep["attempts"] == 2 and rep["attempt_log"][0]["replay"] is True

    log = c.get(f"/v1/admin/webhooks/{hook['id']}/deliveries", headers=admin_headers(), params={"status": "delivered"}).json()
    assert {x["id"] for x in log} >= {d["id"], d2["id"]}

    # rotate: the new secret signs; pause and delete
    new = c.post(f"/v1/admin/webhooks/{hook['id']}/rotate-secret", headers=admin_headers()).json()["secret"]
    assert new != secret
    assert c.patch(f"/v1/admin/webhooks/{hook['id']}", json={"active": False}, headers=admin_headers()).json()["active"] is False
    assert c.post("/v1/admin/webhooks", json={"url": "ftp://x"}, headers=admin_headers()).status_code == 422
    assert c.delete(f"/v1/admin/webhooks/{hook['id']}", headers=admin_headers()).status_code == 204
    assert c.get(f"/v1/admin/webhooks/{hook['id']}", headers=admin_headers()).status_code == 404


def test_filing_processed_events_are_collected_once_per_endpoint():
    f = one("""select f.id::text, f.company_id::text, f.updated_at from filings f where f.status = 'completed'
               order by f.updated_at desc limit 1""")
    with connect() as conn:
        ep = conn.execute(
            """insert into webhook_endpoints (url, secret, filter, description, created_by, created_at)
               values ('http://127.0.0.1:9/never', 'whsec_t', %s, %s, 'pytest', %s) returning id::text""",
            (json.dumps({"company_ids": [f["company_id"]]}), MARK, f["updated_at"] - timedelta(days=1))).fetchone()["id"]
        conn.execute("update webhook_endpoints set active = false where description = %s and id <> %s", (MARK, ep))
        for _ in range(2):  # the same filing seen twice -> one delivery
            conn.execute("update webhook_cursor set last_seen = %s where id", (f["updated_at"] - timedelta(seconds=1),))
            conn.commit()
            webhooks.collect(conn)
        rows = conn.execute("select event, payload from webhook_deliveries where endpoint_id = %s", (ep,)).fetchall()
        conn.execute("update webhook_endpoints set active = false where id = %s", (ep,))
        conn.commit()
    mine = [r for r in rows if r["payload"]["data"]["filing_id"] == f["id"]]
    assert len(mine) == 1 and mine[0]["event"] == "filing.processed"
    assert all(r["payload"]["data"]["company_id"] == f["company_id"] for r in rows)  # filter honoured


# ───────────────────────── 5. saved searches ─────────────────────────

def make_key(c: TestClient, who: str) -> str:
    r = c.post("/v1/admin/keys", json={"name": "pytest-gap", "owner_email": f"{who}@{TEST_DOMAIN}"}, headers=admin_headers())
    assert r.status_code == 201, r.text
    return r.json()["key"]


def test_saved_searches_crud_and_isolation():
    c = client()
    a, b = make_key(c, "alice"), make_key(c, "bob")
    assert c.get("/v1/me/saved-searches").status_code == 401
    body = {"name": "Seminar: climate risk wording", "kind": "passages", "params": {"q": "climate risk", "type": "AR", "k": 20}}
    r = c.post("/v1/me/saved-searches", json=body, headers={"X-API-Key": a})
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["api_path"].startswith("/v1/search?") and "q=climate+risk" in s["api_path"] and s["web_path"].startswith("/search?")
    assert s["api_version"] == settings().version
    assert [x["id"] for x in c.get("/v1/me/saved-searches", headers={"X-API-Key": a}).json()] == [s["id"]]
    assert c.get("/v1/me/saved-searches", headers={"X-API-Key": b}).json() == []
    assert c.get(f"/v1/me/saved-searches/{s['id']}", headers={"X-API-Key": b}).status_code == 404
    assert c.delete(f"/v1/me/saved-searches/{s['id']}", headers={"X-API-Key": b}).status_code == 404
    assert c.post("/v1/me/saved-searches", json={**body, "params": {"token": "x"}}, headers={"X-API-Key": a}).status_code == 422
    assert c.delete(f"/v1/me/saved-searches/{s['id']}", headers={"X-API-Key": a}).status_code == 204
    assert c.get("/v1/me/saved-searches", headers={"X-API-Key": a}).json() == []


def test_document_download_covers_stored_and_unknown():
    small = one("""select f.id::text as id, d.original_name from filing_documents d join filings f on f.id = d.filing_id
                   where d.stored and d.mime_type like '%%xhtml%%' order by d.size_bytes limit 1""")
    r = client().get(f"/v1/filings/{small['id']}/document")
    assert r.status_code == 200 and r.headers["content-type"] == "application/octet-stream"  # never rendered on our origin
    assert small["original_name"] in r.headers["content-disposition"]
    assert client().get("/v1/filings/00000000-0000-0000-0000-000000000000/document").status_code == 404
    sec = one("select filing_id::text as id from sec_filing_meta where primary_doc_url is not null limit 1")
    assert originals.resolve(sec["id"]).url.startswith("https://www.sec.gov/")  # SEC originals are downloadable too
