"""News API + matching tests. Runs in-process against the dev DB."""
from datetime import UTC, datetime

import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.news import clean, drop_comment_items, is_comment, is_comment_feed, match_confidence, norm_title, own_feeds, parse_feed

client = TestClient(app)

NOKIA = {"query_name": "Nokia", "aliases": ["Nokia Oyj", "Nokia"], "tickers": ["NOKIA", "NOK"]}
SIEMENS = {"query_name": "Siemens AG", "aliases": ["Siemens AG", "Siemens"], "tickers": ["SIE"]}


def test_match_headline_alias():
    assert match_confidence("nokia-oyj", "Nokia raises 2026 outlook after strong quarter", NOKIA) >= 0.8


def test_match_ticker_case_sensitive():
    assert match_confidence("nokia-oyj", "NOK shares jump", NOKIA) >= 0.6
    assert match_confidence("nokia-oyj", "nok shares jump", NOKIA) < 0.6


def test_no_headline_hit_is_dropped():
    assert match_confidence("nokia-oyj", "Telecom equipment makers face tariffs", NOKIA) < 0.6


def test_sibling_company_is_dropped():
    # siblings come from the database (derive_config); here given by hand
    SIEMENS["siblings"] = ["siemens energy", "siemens healthineers"]
    assert match_confidence("siemens-aktiengesellschaft", "Siemens Energy wins grid order", SIEMENS) < 0.6
    assert match_confidence("siemens-aktiengesellschaft", "Siemens AG lifts guidance", SIEMENS) >= 0.8


def test_clean_caps_description():
    long = "word " * 200
    out = clean(long)
    assert out is not None and len(out) <= 300
    assert clean("<p>Hello <b>world</b></p>") == "Hello world"


def test_norm_title():
    assert norm_title("Nokia: Q3 results!") == norm_title("nokia  q3 results")


def test_company_news_route_shape():
    r = client.get("/v1/companies/nokia-oyj/news?limit=5")
    assert r.status_code == 200
    body = r.json()
    # the three original keys stay; story fields (sort, group, activity) are additions
    assert {"total", "attribution", "items"} <= set(body) <= {"total", "attribution", "items", "sort", "group", "activity", "window_from"}
    assert body["sort"] == "date" and body["group"] is None
    assert "gdeltproject.org" in body["attribution"]
    for it in body["items"]:
        assert it["company_slug"] == "nokia-oyj"
        assert it["url"].startswith("http")
        assert it["match_confidence"] >= 0.6
        assert it["description"] is None or len(it["description"]) <= 300
    dates = [it["published_at"] for it in body["items"]]
    assert dates == sorted(dates, reverse=True)


def test_company_news_unknown_company():
    assert client.get("/v1/companies/does-not-exist/news").status_code == 404


def test_news_filters():
    r = client.get("/v1/news", params={"limit": 3, "from": datetime.now(UTC).date().isoformat()})
    assert r.status_code == 200
    assert r.json()["total"] >= 0
    assert client.get("/v1/news", params={"limit": 101}).status_code == 422


@pytest.mark.live  # needs fetched news headlines, which are not redistributable
def test_news_some_data_present():
    r = client.get("/v1/news", params={"limit": 1})
    assert r.status_code == 200
    assert r.json()["total"] > 0, "news fetch has not stored anything yet"

def test_comment_feeds_and_comments_are_not_news():
    assert is_comment_feed("https://newscorp.com/comments/feed/") and is_comment_feed("https://x.com/?feed=comments-rss2")
    assert not is_comment_feed("https://newscorp.com/feed/") and not is_comment_feed("https://x.com/news/rss")
    assert own_feeds(["https://newscorp.com/feed/", "https://newscorp.com/comments/feed/"], {"newscorp.com"}) == ["https://newscorp.com/feed/"]
    spam = "Comment on News Corp Reports Third Quarter Results for Fiscal 2015 by binance"
    assert is_comment(spam, "https://newscorp.com/2015/05/05/q3/#comment-10038")
    assert is_comment(spam, "https://newscorp.com/2015/05/05/q3/")                       # the title form on an issuer feed
    assert is_comment("Kommentar zu Hauptversammlung 2026 von Max", "https://x.de/hv/")
    assert is_comment("A reply", "https://x.com/post/?replytocom=12", "gdelt")
    assert not is_comment(spam, "https://news.example/story", "gdelt")                  # an outlet may write such a title
    assert not is_comment("News Corp Reports Third Quarter Results", "https://newscorp.com/2015/05/05/q3/")
    feed = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>c</title>
      <item><title>Comment on Q3 results by spammer</title><link>https://ex.com/q3/#comment-1</link><pubDate>Tue, 05 May 2015 10:00:00 GMT</pubDate></item>
      <item><title>Example Corp reports third quarter results</title><link>https://ex.com/q3/</link><pubDate>Tue, 05 May 2015 10:00:00 GMT</pubDate></item>
    </channel></rss>"""
    assert [i["title"] for i in parse_feed("Example Corp", "https://ex.com/feed/", feed)] == ["Example Corp reports third quarter results"]


def test_job_rule_drops_stored_comments():
    from app.db import connect
    with connect() as conn:
        cid = conn.execute("select id::text from companies order by id limit 1").fetchone()["id"]
        tag = datetime.now(UTC).strftime("%H%M%S%f")
        rows = [("Comment on Results by spam " + tag, f"https://ex.invalid/{tag}/a#comment-7", "issuer_rss"),
                ("Comment on Results by someone " + tag, f"https://ex.invalid/{tag}/b", "issuer_press"),
                ("Comments on the draft rule by the SEC " + tag, f"https://ex.invalid/{tag}/c", "gdelt"),
                ("Example results " + tag, f"https://ex.invalid/{tag}/d", "issuer_rss")]
        for title, url, src in rows:
            conn.execute("""insert into news_items (company_id, source_key, source_name, title, url, title_norm, published_at, match_confidence)
                            values (%s, %s, 'test', %s, %s, %s, now(), 1)""", (cid, src, title, url, norm_title(title)))
        assert drop_comment_items(conn) >= 2
        left = [r["url"] for r in conn.execute("select url from news_items where url like %s order by url", (f"https://ex.invalid/{tag}/%",))]
        conn.rollback()
    assert left == [f"https://ex.invalid/{tag}/c", f"https://ex.invalid/{tag}/d"]



def test_future_dates_are_clamped_hidden_and_corrected():
    from datetime import timedelta

    from fastapi.testclient import TestClient

    from app import news
    from app.db import connect
    from app.main import app

    now = datetime.now(UTC)
    it = {"published_at": now + timedelta(days=60), "title": "x"}
    got = news.clamp_future(it, now)
    assert got["published_at"] == now and got["published_at_source"] == it["published_at"]
    soon = {"published_at": now + timedelta(hours=30)}
    assert news.clamp_future(soon, now) is soon                               # within two days: kept as given
    tag = now.strftime("%H%M%S%f")
    with connect() as conn:
        c = conn.execute("select id::text, slug from companies order by id limit 1").fetchone()
        for title, when in ((f"Far future {tag}", now + timedelta(days=60)), (f"Tomorrow {tag}", now + timedelta(hours=20)),
                            (f"Today {tag}", now - timedelta(hours=1))):
            conn.execute("""insert into news_items (company_id, source_key, source_name, title, url, title_norm, published_at, match_confidence)
                            values (%s, 'gdelt', 'test', %s, %s, %s, %s, 1)""", (c["id"], title, f"https://ex.invalid/{tag}/{title[:3]}",
                                                                                  norm_title(title), when))
        conn.commit()
        try:
            client = TestClient(app)
            titles = [i["title"] for i in client.get(f"/v1/companies/{c['slug']}/news", params={"limit": 100}).json()["items"]]
            assert f"Today {tag}" in titles and f"Tomorrow {tag}" not in titles and f"Far future {tag}" not in titles
            titles = [i["title"] for i in client.get(f"/v1/companies/{c['slug']}/news", params={"limit": 100, "include_future": 1}).json()["items"]]
            assert f"Tomorrow {tag}" in titles and f"Far future {tag}" in titles
            assert news.fix_future_dates(conn, now) >= 1                         # the job rule for rows stored before the clamp
            r = conn.execute("select published_at, published_at_source from news_items where title = %s", (f"Far future {tag}",)).fetchone()
            assert r["published_at"] <= now and r["published_at_source"] > now + timedelta(days=59)
            assert conn.execute("select published_at_source from news_items where title = %s", (f"Tomorrow {tag}",)).fetchone()["published_at_source"] is None
        finally:
            conn.rollback()
            conn.execute("delete from news_items where url like %s", (f"https://ex.invalid/{tag}/%",))
            conn.commit()
