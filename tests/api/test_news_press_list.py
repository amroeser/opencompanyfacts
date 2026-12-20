"""Issuers' press-release list pages as a news channel (app.news.press_list_items): pure, no network."""
from datetime import UTC, datetime

from app.news import find_dates, press_list_items

NOW = datetime(2026, 12, 1, tzinfo=UTC)
PAGE = """<html><body>
<nav><a href="/en/press/2026/board-member-appointed.html">Board member appointed to lead the new region 01.11.2026</a></nav>
<h1>Press releases</h1>
<ul class="list">
 <li><span class="date">27.11.2026</span> <a href="/en/press/2026/q3-results.html">Example AG raises its outlook after a strong third quarter</a></li>
 <li><span class="date">12.11.2026</span> <a href="/en/press/2026/new-plant.html">Example AG opens a new plant in Saxony with 400 jobs</a></li>
 <li><a href="/en/press/2026/bond.html">Example AG places a 500 million euro bond, 3 November 2026</a></li>
 <li><span>2024-01-05</span><a href="/en/press/old.html">An old release from long ago that is out of the window</a></li>
 <li><a href="https://other.example.org/en/press/x.html">A release on another site that must not count at all 10.11.2026</a></li>
 <li><a href="/en/press/2026/contact.html">Contact</a> 10.11.2026</li>
</ul>
<footer><a href="/en/imprint/legal-notice.html">Legal notice of Example AG with address 01.01.2026</a></footer>
</body></html>"""


def test_dated_release_links_are_read():
    items = press_list_items(PAGE, "https://www.example.com/en/press/", "Example AG", now=NOW)
    got = {it["url"].rsplit("/", 1)[-1]: (it["title"], it["published_at"].date().isoformat()) for it in items}
    assert got == {
        "q3-results.html": ("Example AG raises its outlook after a strong third quarter", "2026-11-27"),
        "new-plant.html": ("Example AG opens a new plant in Saxony with 400 jobs", "2026-11-12"),
        "bond.html": ("Example AG places a 500 million euro bond", "2026-11-03"),
    }
    assert all(it["source_key"] == "issuer_press" and it["confidence"] == 1.0 for it in items)


def test_a_page_without_enough_dated_releases_is_no_list():
    two = PAGE.replace('<li><a href="/en/press/2026/bond.html">', '<li><a href="/en/press/2026/bond.html" x="">').split("<li><a href=\"/en/press/2026/bond")[0]
    assert press_list_items(two + "</ul></body></html>", "https://www.example.com/en/press/", now=NOW) == []


def test_date_formats():
    assert [d.date().isoformat() for d in find_dates("am 3. März 2026 und Nov 12, 2026 sowie 2026-01-31")] == \
        ["2026-03-03", "2026-11-12", "2026-01-31"]
    assert find_dates("31.02.2026") == []


def test_sitemap_release_pages_and_their_own_metadata():
    from app.news import release_candidates, release_meta, sitemap_entries
    idx = "<sitemapindex><sitemap><loc>https://www.example.com/sitemap-pages.xml</loc></sitemap></sitemapindex>"
    assert sitemap_entries(idx) == ([], ["https://www.example.com/sitemap-pages.xml"])
    xml = """<urlset>
      <url><loc>https://www.example.com/en/press/2026/example-raises-outlook</loc><lastmod>2026-11-27T08:00:00Z</lastmod></url>
      <url><loc>https://www.example.com/en/press/</loc><lastmod>2026-11-30</lastmod></url>
      <url><loc>https://www.example.com/en/presse/2026/neues-werk-in-sachsen</loc><lastmod>2026-11-12</lastmod></url>
      <url><loc>https://www.example.com/en/press/2023/old-release-text</loc><lastmod>2023-03-01</lastmod></url>
      <url><loc>https://www.example.com/en/products/new-adhesive-range</loc><lastmod>2026-11-29</lastmod></url>
    </urlset>"""
    entries, children = sitemap_entries(xml)
    assert len(entries) == 5 and children == []
    assert release_candidates(entries, NOW) == ["https://www.example.com/en/press/2026/example-raises-outlook",
                                                "https://www.example.com/en/presse/2026/neues-werk-in-sachsen"]
    page = """<html><head><title>Example raises outlook | Example AG</title>
      <meta property="og:title" content="Example AG raises its outlook for 2026">
      <meta property="article:published_time" content="2026-11-27T07:30:00+01:00"></head><body>...</body></html>"""
    title, when = release_meta(page)
    assert title == "Example AG raises its outlook for 2026" and when.isoformat() == "2026-11-27T07:30:00+01:00"
    ld = '<html><head><title>Neues Werk – Example AG</title><script type="application/ld+json">{"datePublished":"2026-11-12"}</script></head></html>'
    assert release_meta(ld)[0] == "Neues Werk" and release_meta(ld)[1].date().isoformat() == "2026-11-12"
    assert release_meta("<html><head><title>No date here</title></head></html>") is None



def test_release_dates_must_agree_with_the_address_and_titles_must_be_headlines():
    from app.news import date_agrees_with_url, plausible_title
    when = datetime(2026, 11, 26, tzinfo=UTC)
    assert not date_agrees_with_url("https://www.example.com/presse/2021-05-28-drei-projekte", when)
    assert date_agrees_with_url("https://www.example.com/en/press/20261126-new-plant/", when)
    assert not date_agrees_with_url("https://www.example.com/media/news-releases/global/2026/05/p-26-195", when)
    assert date_agrees_with_url("https://www.example.com/media/news-releases/2026/11/p-26-200", when)
    assert date_agrees_with_url("https://www.example.com/en/press/new-plant-opened", when)
    assert not plausible_title("1 December 2026 News Investor Relations")
    assert not plausible_title("01.12.2026 News Investor Relations")
    assert plausible_title("RWE and TotalEnergies merge three sites into an offshore hub")


def test_issuers_without_a_channel_are_checked_again_within_a_week():
    from datetime import timedelta

    from app.news import feeds_due
    assert feeds_due([], None) and feeds_due([], NOW - timedelta(days=8), NOW)
    assert not feeds_due(["https://x.example/feed"], NOW - timedelta(days=8), NOW)
    assert feeds_due(["https://x.example/feed"], NOW - timedelta(days=31), NOW)


FLAT = """<html><body><div class="news">
<h3>Example AG raises its outlook after a strong quarter</h3><p>27.11.2026 | Press release</p><p>Teaser text.</p>
<a href="/en/press/q3-results">read more</a>
<h3>Example AG opens a new plant in Saxony with 400 jobs</h3><p>12.11.2026 | Press release</p>
<a href="/en/press/new-plant">read more</a>
<div class="entry"><h4>Example AG places a 500 million euro bond</h4><span>03.11.2026</span><a href="/en/press/bond">Mehr</a></div>
</div></body></html>"""


def test_read_more_links_take_the_headline_of_their_entry():
    items = press_list_items(FLAT, "https://www.example.com/en/press/", "Example AG", now=NOW)
    got = {it["url"].rsplit("/", 1)[-1]: (it["title"], it["published_at"].date().isoformat()) for it in items}
    assert got == {
        "q3-results": ("Example AG raises its outlook after a strong quarter", "2026-11-27"),
        "new-plant": ("Example AG opens a new plant in Saxony with 400 jobs", "2026-11-12"),
        "bond": ("Example AG places a 500 million euro bond", "2026-11-03"),
    }
