"""A broken issuer address is refused before any request."""
import pytest

from app import news


@pytest.mark.parametrize("url", ["/robots.txt", "", "/press/feed.xml", "mailto:ir@example.com", "http:///feed"])
def test_address_without_host_is_refused(url, monkeypatch):
    def no_request(*a, **k):
        raise AssertionError("no request may be made")
    monkeypatch.setattr(news.client, "get", no_request)
    assert news.robots_ok(url) is False
