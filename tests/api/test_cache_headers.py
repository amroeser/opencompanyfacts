"""Cache-Control per route class, Vary, ETag/304 and the in-process singleflight cache (app/core/middleware.py,
app/core/singleflight.py)."""
import threading
import time

from fastapi.testclient import TestClient

from app.core import singleflight as sf
from app.core.middleware import CACHE_CLASSES, cache_control, etag_matches
from app.main import app

client = TestClient(app)


def _class(path: str) -> str:
    return next(n for n, rx, *_ in CACHE_CLASSES if rx.match(path))


def test_route_classes():
    assert _class("/v1/companies/x/research/jobs") == "job"
    assert _class("/v1/report-pdf/abc") == "job"
    assert _class("/v1/health/data") == "live"
    assert _class("/v1/market/moves/scorecard") == "live"
    assert _class("/v1/companies/siemens/price-moves/lead-lag") == "live"
    assert _class("/v1/companies/siemens/news") == "live"
    assert _class("/v1/filings/feed.atom") == "live"
    assert _class("/v1/filings/123/markdown") == "reference"
    assert _class("/v1/filing-types") == "reference"
    assert _class("/v1/filings/123") == "daily"          # its processing status can still change
    assert _class("/v1/companies/siemens/financials") == "daily"
    assert _class("/v1/companies/siemens") == "daily"
    assert _class("/v1/indices/DAX") == "daily"
    assert _class("/v1/exchanges") == "daily" and _class("/v1/exchanges/XETR/calendar") == "daily"
    assert _class("/v1/market/breadth") == "daily" and _class("/v1/market/sectors") == "daily" and _class("/v1/market/reports") == "daily"
    assert _class("/v1/market/moves") == "live" and _class("/v1/news/stories/0b6b3f0e-0000-4000-8000-000000000000") == "live"
    assert _class("/v1/exchangesx") == "default"
    assert _class("/v1/search") == "default"
    assert _class("/v1/companies") == "default"


def test_route_classes_of_the_round_three_routes():
    for path in ("/v1/accuracy", "/v1/accuracy/breakdown", "/v1/companies/x/accuracy", "/v1/methods", "/v1/methods/roe",
                 "/v1/methods/gold-sets.md", "/v1/known-limitations", "/v1/corrections", "/v1/deprecations",
                 "/v1/sanctions/lists", "/v1/sanctions/changes", "/v1/companies/x/sanctions-screening",
                 "/v1/procurement/top", "/v1/procurement/review", "/v1/companies/x/procurement",
                 "/v1/crypto/assets", "/v1/crypto/holders", "/v1/crypto/assets/btc/prices", "/v1/companies/x/crypto-holdings",
                 "/v1/prediction-markets", "/v1/prediction-markets/themes", "/v1/companies/x/prediction-markets",
                 "/v1/market/sentiment", "/v1/market/sentiment/history", "/v1/market/cot", "/v1/market/cot/x/history"):
        assert _class(path) == "daily", path
    # /v1/me is no-store, /v1/methods is not; digests (addresses, manage tokens) never stored
    assert cache_control("/v1/methods", "GET", 200, False).startswith("public, max-age=300, ")
    assert cache_control("/v1/me/digests", "GET", 200, True) == "no-store"
    assert cache_control("/v1/digests/x/preview", "GET", 200, False) == "no-store"
    assert cache_control("/v1/digests/options", "GET", 200, False) == "no-store"
    assert cache_control("/v1/admin/webhooks", "GET", 200, True) == "no-store"


def test_deprecated_route_answers_with_both_headers():
    """app.deprecation and the cache middleware together: the deprecated peers route keeps its Deprecation, Sunset and
    Link headers and gets the Cache-Control of its route class; a 404 on it is cached only briefly."""
    from app.db import connect
    with connect() as conn:
        row = conn.execute("select slug from companies where slug is not null and merged_into_id is null limit 1").fetchone()
    if not row:
        return
    r = client.get(f"/v1/companies/{row['slug']}/peers")
    assert r.status_code == 200
    assert r.headers["deprecation"].startswith("@") and r.headers["sunset"].endswith(" GMT")
    assert any('rel="successor-version"' in v for v in r.headers.get_list("link"))
    assert r.headers["cache-control"].startswith("public, max-age=300, stale-while-revalidate=")
    assert r.headers["etag"].startswith('W/"')
    r2 = client.get(f"/v1/companies/{row['slug']}/peers", headers={"If-None-Match": r.headers["etag"]})
    assert r2.status_code == 304 and r2.headers["deprecation"] == r.headers["deprecation"]
    gone = client.get("/v1/companies/no-such-company-anywhere/peers")
    assert gone.status_code == 404 and gone.headers["cache-control"] == "private, max-age=30"
    assert "deprecation" in gone.headers


def test_cache_control_rules():
    assert cache_control("/v1/health/data", "GET", 200, False) == "public, max-age=60, stale-while-revalidate=60, stale-if-error=600"
    assert cache_control("/v1/filing-types", "GET", 200, False).startswith("public, max-age=3600, ")
    assert cache_control("/v1/filing-types", "GET", 200, True) == "private, max-age=3600"      # keyed: no shared cache
    assert cache_control("/v1/report-pdf/x", "GET", 200, False) == "no-cache"
    assert cache_control("/v1/report-pdf/x", "GET", 200, True) == "private, no-cache"
    assert cache_control("/v1/companies/x", "GET", 404, False) == "private, max-age=30"        # never public, never stale
    assert cache_control("/v1/companies/x", "GET", 422, False) == "no-store"
    assert cache_control("/v1/companies/x", "GET", 400, True) == "no-store"
    assert cache_control("/v1/prices/x", "GET", 429, False) == "no-store"
    assert cache_control("/v1/companies/x", "GET", 503, False) == "no-store"
    assert cache_control("/v1/companies/x", "POST", 200, False) == "no-store"
    assert cache_control("/v1/me/usage", "GET", 200, True) == "no-store"
    assert cache_control("/v1/admin/keys", "GET", 200, True) == "no-store"
    assert cache_control("/healthz", "GET", 200, False) is None


def test_etag_weak_comparison():
    assert etag_matches('W/"abc"', 'W/"abc"')
    assert etag_matches('"abc"', 'W/"abc"')
    assert etag_matches('"x", W/"abc"', 'W/"abc"')
    assert etag_matches("*", 'W/"abc"')
    assert not etag_matches('W/"abd"', 'W/"abc"')


def test_headers_etag_and_304():
    r = client.get("/v1/filing-types")
    assert r.status_code == 200
    assert r.headers["cache-control"].startswith("public, max-age=3600, stale-while-revalidate=")
    vary = {v.strip().lower() for v in r.headers["vary"].split(",")}
    assert {"accept-language", "x-api-key", "authorization"} <= vary
    tag = r.headers["etag"]
    assert tag.startswith('W/"')
    r2 = client.get("/v1/filing-types", headers={"If-None-Match": tag})
    assert r2.status_code == 304 and r2.content == b"" and r2.headers["etag"] == tag
    assert r2.headers["cache-control"] == r.headers["cache-control"]
    r3 = client.get("/v1/filing-types", headers={"If-None-Match": tag.removeprefix("W/")})
    assert r3.status_code == 304
    assert client.get("/v1/filing-types", headers={"If-None-Match": 'W/"nope"'}).status_code == 200
    de = client.get("/v1/filing-types", headers={"Accept-Language": "de"})
    assert de.headers.get("content-language", "de") == "de"


def test_no_etag_for_no_store_and_errors():
    r = client.get("/v1/me")
    assert r.headers.get("cache-control") == "no-store" and "etag" not in r.headers
    r = client.get("/v1/filings/00000000-0000-0000-0000-000000000000")
    assert r.status_code == 404 and "etag" not in r.headers and "stale" not in r.headers.get("cache-control", "")


def test_singleflight_computes_once_for_concurrent_callers():
    f = sf.Flight("t", ttl=5)
    calls = []
    gate = threading.Event()

    def slow():
        calls.append(1)
        gate.wait(2)
        return {"n": len(calls)}

    out = []
    threads = [threading.Thread(target=lambda: out.append(f.get("k", slow))) for _ in range(8)]
    for t in threads:
        t.start()
    time.sleep(0.2)
    gate.set()
    for t in threads:
        t.join()
    assert len(calls) == 1 and all(o is out[0] for o in out) and len(out) == 8
    assert f.get("k", slow) is out[0] and f.stats["hits"] >= 1          # cached
    assert f.get("other", lambda: 2) == 2                              # per key


def test_singleflight_ttl_errors_and_bound():
    f = sf.Flight("t2", ttl=0.05, max_entries=2)
    n = []
    assert f.get("a", lambda: n.append(1) or len(n)) == 1
    time.sleep(0.08)
    assert f.get("a", lambda: n.append(1) or len(n)) == 2              # expired: computed again

    def boom():
        raise ValueError("x")
    for _ in range(2):
        try:
            f.get("e", boom)
        except ValueError:
            pass
    assert "e" not in f._cache and not f._keys                         # errors are not cached, no lock left behind
    f.get("b", lambda: 1)
    f.get("c", lambda: 1)
    assert len(f._cache) == 2                                          # bounded
    off = sf.Flight("t3", ttl=0)
    assert off.get("a", lambda: 1) == 1 and not off._cache
    sf.reset_all()
    assert not f._cache
