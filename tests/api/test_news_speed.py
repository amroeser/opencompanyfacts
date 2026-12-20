"""Concurrent reading of issuer sites: politeness per host, memory between runs, order. Local HTTP server, no internet."""
import threading
import time
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from app import news

NOW = datetime(2026, 12, 2, tzinfo=UTC)


@pytest.fixture
def site(monkeypatch):
    """A server under many names (localhost ports): pages[path] = (status, headers, body); every request is recorded."""
    pages, seen = {}, []

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            started = time.monotonic()
            # noted before the answer goes out: a client that has read it may look at the list at once
            seen.append((self.headers["Host"], self.path, started))
            status, headers, body = pages.get(self.path, (404, {}, b""))
            if callable(body):
                body = body()
            if headers.get("ETag") and self.headers.get("If-None-Match") == headers["ETag"]:
                status, body = 304, b""
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    servers = [ThreadingHTTPServer(("127.0.0.1", 0), H) for _ in range(3)]
    for s in servers:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    for name in ("_robots", "_host_delay", "_last_call", "_down", "_new_down", "_locks"):
        monkeypatch.setattr(news, name, {})
    monkeypatch.setattr(news, "_answered", set())
    monkeypatch.setattr(news, "_deadline", float("inf"))
    monkeypatch.setattr(news, "HOST_DELAY", 0.2)
    monkeypatch.setattr(news._tls, "s", None, raising=False)
    hosts = [f"http://127.0.0.1:{s.server_port}" for s in servers]
    yield pages, seen, hosts
    for s in servers:
        s.shutdown()
        s.server_close()


def _all(jobs):
    ts = [threading.Thread(target=j) for j in jobs]
    [t.start() for t in ts]
    [t.join() for t in ts]


def test_one_request_per_host_at_a_time_and_the_delay_between_starts(site, monkeypatch):
    pages, _, hosts = site
    seen, read = [], news._read

    def timed(url, headers=None):  # measured where the request is made; the server's own clock lags under load
        a = time.monotonic()
        page = read(url, headers)
        seen.append((url.split("/")[2], url, a, time.monotonic()))
        return page
    monkeypatch.setattr(news, "_read", timed)
    pages["/robots.txt"] = (200, {}, b"")
    for i in range(3):
        pages[f"/p{i}"] = (200, {}, b"x")
    _all([lambda h=h, i=i: news.polite_get(f"{h}/p{i}") for h in hosts[:2] for i in range(3)])
    for h in hosts[:2]:
        mine = sorted((a, b) for host, _, a, b in seen if h.endswith(host))
        assert len(mine) == 4  # one robots.txt, three pages
        assert all(later[0] - earlier[0] >= 0.18 for earlier, later in zip(mine, mine[1:]))
        assert all(later[0] >= earlier[1] for earlier, later in zip(mine, mine[1:]))


def test_different_hosts_wait_side_by_side(site, monkeypatch):
    pages, seen, hosts = site
    pages["/robots.txt"], pages["/p"] = (200, {}, b""), (200, {}, b"x")
    monkeypatch.setattr(news, "HOST_DELAY", 0.6)
    t = time.monotonic()
    _all([lambda h=h: news.polite_get(h + "/p") for h in hosts])
    assert time.monotonic() - t < 3 * 0.6
    assert len(seen) == 6


def test_crawl_delay_still_wins_and_robots_still_forbids(site):
    pages, seen, hosts = site
    pages["/robots.txt"] = (200, {}, b"User-agent: *\nCrawl-delay: 1\nDisallow: /private")
    pages["/p"] = pages["/private/x"] = (200, {}, b"x")
    assert news.polite_get(hosts[0] + "/private/x") is None
    assert news.polite_get(hosts[0] + "/p") is not None
    assert [p for _, p, *_ in seen] == ["/robots.txt", "/p"]
    assert seen[1][2] - seen[0][2] >= 0.95


def test_a_redirect_asks_the_robots_of_the_host_it_leads_to(site):
    pages, seen, hosts = site
    pages["/robots.txt"] = (200, {}, b"User-agent: *\nDisallow: /forbidden")
    pages["/go"] = (302, {"Location": hosts[1] + "/forbidden"}, b"")
    pages["/ok"] = (302, {"Location": hosts[1] + "/page"}, b"")
    pages["/page"] = pages["/forbidden"] = (200, {}, b"x")
    assert news.polite_get(hosts[0] + "/go") is None
    assert news.polite_get(hosts[0] + "/ok").url == hosts[1] + "/page"
    assert "/forbidden" not in [p for _, p, *_ in seen]


def test_a_page_is_read_once_per_company(site):
    pages, seen, hosts = site
    pages["/robots.txt"], pages["/p"] = (200, {}, b""), (200, {}, b"x")
    for _ in range(3):
        news.polite_get(hosts[0] + "/p")
    assert [p for _, p, *_ in seen].count("/p") == 1


FEED = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>x</title><item><title>X AG raises its outlook</title>
<link>https://x.example/a</link><pubDate>Tue, 01 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>"""


def test_an_unchanged_feed_is_asked_with_its_etag(site):
    pages, seen, hosts = site
    pages["/robots.txt"], pages["/feed"] = (200, {}, b""), (200, {"ETag": '"1"'}, FEED)
    url = hosts[0] + "/feed"
    row = {"name": "X AG", "feeds": [url], "feeds_checked_at": datetime.now(UTC), "http": {}, "read_urls": []}
    first = news.read_issuer(row, {"site": None, "feeds": []}, set())
    assert len(first.items) == 1 and first.s.http[url][0] == '"1"'
    second = news.read_issuer({**row, "http": first.s.http}, {"site": None, "feeds": []}, set())
    assert second.items == [] and second.s.unchanged == 1 and second.s.http == first.s.http
    old = {url: ['"1"', None, (datetime.now(UTC) - timedelta(days=8)).isoformat()]}
    assert len(news.read_issuer({**row, "http": old}, {"site": None, "feeds": []}, set()).items) == 1


def test_a_feed_without_items_keeps_no_validator(site):
    pages, _, hosts = site
    pages["/robots.txt"], pages["/feed"] = (200, {}, b""), (200, {"ETag": '"1"'}, b"<rss></rss>")
    s = news._tls.s = news.Session()
    assert news.feed_items("X", hosts[0] + "/feed") == [] and s.http == {}


def test_an_unreachable_host_is_tried_once_per_run(monkeypatch, site):
    calls = []

    def dead(url, headers=None):
        calls.append(url)
        raise httpx.ConnectError("no route")
    monkeypatch.setattr(news, "_read", dead)
    for i in range(4):
        assert news.polite_get(f"https://dead.example/{i}") is None
    assert calls == ["https://dead.example/robots.txt"]
    assert news._new_down["dead.example"][0] == "ConnectError"


def test_an_unreachable_site_is_no_verdict_about_its_channels(monkeypatch, site):
    monkeypatch.setattr(news, "_read", lambda url, headers=None: (_ for _ in ()).throw(httpx.ConnectError("x")))
    row = {"name": "X AG", "feeds": [], "feeds_checked_at": None, "empty_checks": 1}
    res = news.read_issuer(row, {"site": "https://dead.example/", "feeds": []}, set())
    assert res.checked is None and res.empty is None and "not reached" in res.note and res.error is None


def test_429_ends_the_host_for_this_run_and_its_retry_after_is_kept(site):
    pages, seen, hosts = site
    pages["/robots.txt"], pages["/p"] = (200, {}, b""), (429, {"Retry-After": "7200"}, b"")
    host = hosts[0].removeprefix("http://")
    news.polite_get(hosts[0] + "/p")
    news.polite_get(hosts[0] + "/q")
    assert [p for _, p, *_ in seen] == ["/robots.txt", "/p"]
    assert news._new_down[host] == ("HTTP 429", 2.0)


def test_retry_grows_from_the_next_run_to_a_week():
    assert [news.retry_hours(n) for n in (1, 2, 3, 4)] == [5, 11, 23, 47]
    assert news.retry_hours(50) == 168


def test_relative_addresses_in_a_sitemap_belong_to_the_sitemap(site):
    pages, seen, hosts = site
    today = datetime.now(UTC).date().isoformat()
    pages["/robots.txt"] = (200, {}, b"")
    pages["/sitemap.xml"] = (200, {}, b"<sitemapindex><sitemap><loc>/sitemap-news.xml</loc></sitemap>"
                                      b"<sitemap><loc>https:///sitemap-x.xml</loc></sitemap></sitemapindex>")
    pages["/sitemap-news.xml"] = (200, {}, f"<urlset><url><loc>/news/results-of-2026</loc><lastmod>{today}</lastmod></url></urlset>".encode())
    assert news.sitemap_release_urls(hosts[0] + "/") == [hosts[0] + "/news/results-of-2026"]
    n = len(seen)
    news.sitemap_release_urls(hosts[0] + "/")
    assert len(seen) == n  # discovery and the reading after it share the answer


def test_a_sitemap_address_that_is_a_mistake_is_not_asked(site):
    pages, seen, hosts = site
    pages["/robots.txt"] = (200, {}, b"")
    pages["/sitemap.xml"] = (200, {}, b"<sitemapindex><sitemap><loc>undefined/post/sitemap.xml</loc></sitemap></sitemapindex>")
    s = news._tls.s = news.Session()
    assert news.sitemap_release_urls(hosts[0] + "/") == []
    assert [p for _, p, *_ in seen] == ["/robots.txt", "/sitemap.xml"] and s.refused == ["undefined/post/sitemap.xml"]


def test_a_redirected_robots_file_is_read_once(site, monkeypatch):
    asked = []

    def read(url, headers=None):
        asked.append(url)
        if url == "https://x.example/robots.txt":
            return news.Page(url, 301, httpx.Headers({"location": "https://www.x.example/robots.txt"}), b"")
        return news.Page(url, 200, httpx.Headers(), b"User-agent: *\nDisallow: /no")
    monkeypatch.setattr(news, "_read", read)
    assert news.robots_ok("https://x.example/a") and not news.robots_ok("https://www.x.example/no")
    assert asked == ["https://x.example/robots.txt", "https://www.x.example/robots.txt"]
    news._robots.pop("https://x.example")
    assert not news.robots_ok("https://x.example/no") and len(asked) == 3  # www was known: only the redirect again


@pytest.mark.parametrize("url", ["https://.x.com/a", "http://x:y/a", "http://[x/a", "/a", "", "http:///a"])
def test_broken_addresses_are_refused_quietly(url, site):
    assert news.polite_get(url) is None


def test_a_release_page_is_read_once(site, monkeypatch):
    pages, _, hosts = site
    pages["/robots.txt"], pages["/r"] = (200, {}, b""), (200, {"Content-Type": "text/html"}, b"<title>no date</title>")
    monkeypatch.setattr(news, "sitemap_release_urls", lambda s: [hosts[0] + "/r", hosts[0] + "/old"])
    s = news._tls.s = news.Session(read={hosts[0] + "/old"})
    assert news.sitemap_items("X", hosts[0], set()) == [] and s.new_read == [hosts[0] + "/r"]


def test_the_budget_stops_a_company_without_storing_half_of_it(site, monkeypatch):
    monkeypatch.setattr(news, "_deadline", time.monotonic() - 1)
    with pytest.raises(news.OutOfTime):
        news.read_issuer({"name": "X", "feeds": [site[2][0] + "/feed"], "feeds_checked_at": datetime.now(UTC)},
                         {"site": None, "feeds": []}, set())


def test_empty_rechecks_become_rarer():
    due = lambda days, n: news.feeds_due([], NOW - timedelta(days=days), NOW, n)  # noqa: E731
    assert due(8, 0) and due(8, 1) and not due(8, 2) and due(15, 2) and not due(27, 5) and due(29, 5)


class _R:
    status_code, text = 200, "Please limit requests to one every 5 seconds"


def test_gdelt_gives_up_soon_and_a_remembered_throttle_gets_one_request(monkeypatch):
    calls, sleeps = [], []
    monkeypatch.setattr(news.client, "get", lambda url, params: calls.append(1) or _R())
    monkeypatch.setattr(news.time, "sleep", sleeps.append)
    monkeypatch.setattr(news, "_wait", lambda k, d: None)
    st = news.GdeltState(50)
    status, _ = news.gdelt_get(st, "x", 30)
    st.result(status)
    assert (status, len(calls), sleeps, st.off) == ("throttled", 2, [news.GDELT_BACKOFF], True)
    calls.clear(), sleeps.clear()
    st = news.GdeltState(50)
    st.probe = True
    assert news.gdelt_get(st, "x", 30) == ("throttled", []) and len(calls) == 1 and sleeps == []
    st.result("ok")
    assert not st.probe


def test_three_gdelt_errors_in_a_row_switch_it_off():
    st = news.GdeltState(50)
    for s in ("error", "error", "ok", "error", "error"):
        st.result(s)
    assert not st.off
    st.result("error")
    assert st.off
