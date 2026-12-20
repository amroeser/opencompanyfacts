"""Deprecation and sunset of routes and fields (app.deprecation): RFC 9745 / RFC 8594 headers, OpenAPI flags, 410 after the sunset."""
from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app import deprecation
from app.main import app as main_app


class Item(BaseModel):
    id: str
    old_name: str | None = None
    name: str


def build():
    app = FastAPI()
    future = (date.today() + timedelta(days=200)).isoformat()

    @app.get("/v1/things/{key}/old")
    @deprecation.deprecated(since="2026-11-01", sunset=future, successor="/v1/things/{key}/new", reason=("Use new.", "Bitte new nutzen."))
    def old(key: str):
        return {"key": key}

    @app.get("/v1/things/{key}/gone")
    @deprecation.deprecated(since="2025-01-01", sunset="2025-07-01", successor="/v1/things/{key}/new")
    def gone(key: str):
        return {"key": key}

    @app.get("/v1/items/{key}", response_model=Item)
    @deprecation.deprecated(since="2026-12-15", fields={"old_name": "name"})
    def item(key: str):
        return Item(id=key, old_name="x", name="x")

    @app.get("/v1/fine")
    def fine():
        return {}

    deprecation.install(app)
    app.add_middleware(deprecation.Middleware)
    return app


@pytest.fixture
def client():
    saved = list(deprecation.REGISTRY)
    yield TestClient(build())
    deprecation.REGISTRY[:] = saved     # the main app's registry for the other tests


def test_route_headers(client):
    r = client.get("/v1/things/abc/old")
    assert r.status_code == 200 and r.json() == {"key": "abc"}
    assert r.headers["deprecation"] == "@1793491200"                     # 2026-11-01T00:00:00Z as an RFC 9745 date
    assert r.headers["sunset"].endswith(" 00:00:00 GMT")                  # RFC 8594 HTTP-date
    links = r.headers.get_list("link")
    assert '</v1/things/abc/new>; rel="successor-version"' in links       # path parameters filled in
    assert any('rel="deprecation"' in v and "/v1/deprecations#get-v1-things-key-old" in v for v in links)
    assert any('rel="sunset"' in v for v in links)
    assert "deprecation" not in client.get("/v1/fine").headers


def test_gone_after_sunset(client):
    r = client.get("/v1/things/abc/gone")
    assert r.status_code == 410 and r.headers["content-type"] == "application/problem+json"
    body = r.json()
    assert body["status"] == 410 and body["successor"] == "/v1/things/abc/new" and "2025-07-01" in body["detail"]
    assert r.headers["deprecation"] and 'rel="successor-version"' in r.headers["link"]


def test_field_deprecation(client):
    r = client.get("/v1/items/7")
    assert r.status_code == 200 and r.json()["old_name"] == "x"           # the field is still served
    assert r.headers["deprecated-fields"] == "old_name"
    assert "deprecation" not in r.headers and 'rel="deprecation"' in r.headers["link"]
    s = client.get("/openapi.json").json()
    assert s["paths"]["/v1/things/{key}/old"]["get"]["deprecated"] is True
    assert not s["paths"]["/v1/items/{key}"]["get"].get("deprecated")
    deprecation.annotate_openapi(s)
    assert s["components"]["schemas"]["Item"]["properties"]["old_name"]["deprecated"] is True
    assert s["paths"]["/v1/items/{key}"]["get"]["x-deprecated-fields"][0]["successor"] == "name"
    assert s["paths"]["/v1/things/{key}/old"]["get"]["x-successor"] == "/v1/things/{key}/new"


def test_registry_status_and_validation(client):
    by_path = {d.path: d for d in deprecation.REGISTRY}
    assert by_path["/v1/things/{key}/gone"].status() == "sunset" and by_path["/v1/things/{key}/old"].status() == "deprecated"
    assert deprecation.describe(by_path["/v1/things/{key}/old"], "de")["reason"] == "Bitte new nutzen."
    with pytest.raises(ValueError):
        deprecation.deprecated(since="2026-01-01", sunset="2025-01-01")


def test_main_app_registry_lists_the_old_peers_route():
    c = TestClient(main_app)
    d = c.get("/v1/deprecations").json()
    peers = next(i for i in d["items"] if i["path"] == "/v1/companies/{key}/peers")
    assert peers["sunset"] == "2027-05-01" and peers["successor"] == "/v1/companies/{key}/peers/industry"
    s = c.get("/v1/openapi.json").json()
    assert s["paths"]["/v1/companies/{key}/peers"]["get"]["x-sunset"] == "2027-05-01"


def test_non_latin_path_parameter_is_percent_encoded_in_the_link_header():
    """/v1/companies/%C5%81odz/peers answered 500: the decoded path parameter went into the Link header as is."""
    r = TestClient(main_app).get("/v1/companies/%C5%81odz/peers")
    assert r.status_code < 500, r.text
    link = ",".join(r.headers.get_list("link"))
    assert "/v1/companies/%C5%81odz/peers/industry" in link and link.isascii()
    try:
        c = TestClient(build())
        r = c.get("/v1/things/a%20b%E2%82%AC/old")
        assert r.status_code == 200 and '</v1/things/a%20b%E2%82%AC/new>; rel="successor-version"' in r.headers.get_list("link")
    finally:
        deprecation.install(main_app)   # build() installed its own registry


def test_header_helpers_are_ascii():
    from app.core import headers

    assert headers.url("/v1/companies/Łodz") == "/v1/companies/%C5%81odz"
    assert headers.url("/v1/x?q=a%20b") == "/v1/x?q=a%20b"                 # already encoded stays
    assert headers.content_disposition("report.pdf") == 'attachment; filename="report.pdf"'
    cd = headers.content_disposition("Łódź Geschäftsbericht.pdf")
    assert cd.isascii() and "filename*=UTF-8''%C5%81%C3%B3d%C5%BA%20Gesch%C3%A4ftsbericht.pdf" in cd and 'filename="Lodz Geschaeftsbericht.pdf"' in cd
