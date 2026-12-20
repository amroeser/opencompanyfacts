"""CJEU and BMF list pages (app/regulation/sources.py options) and robots.txt Crawl-delay. No network.

    .venv/bin/python -m pytest tests/api/test_regulation_sources.py -q
"""
from datetime import UTC, datetime

from app import robots
from app.regulation import adapters
from app.regulation.sources import BY_KEY

CURIA = """<html><head><base href="https://curia.europa.eu/site/"   /></head><body><ul class="curia-itemlist-items">
<li class="curia-itemlist-item" >
  <div class="curia-itemlist-item-numdate"><p>No. 174/2026
       : <time datetime="26/11/2026">26 Nov 2026</time></p></div>
  <div class="curia-itemlist-item-title">
     <a href="upload/docs/application/pdf/2026-11/cp260174en.pdf" target="_blank" rel="noopener">
        <h3>Judgment in Case C-123/25 on the Transparency Directive </h3></a></div>
  <div class="curia-itemlist-item-description"><div class="wysiwyg"> <p>Periodic financial reporting by issuers</p></div></div>
</li></ul></body></html>"""

BMF = """<ol id="searchResult" class="bmf-list bmf-list--search" start="1">
<li class="bmf-list-entry">
 <div class="bmf-entry"><h3 class="bmf-entry-title">
   <a href="Content/DE/Pressemitteilungen/Finanzpolitik/2026/11/2026-11-18-finanzbildungsstrategie.html" class="bmf-resultlist-teaser-link"
      >
      <span>Bundesregierung beschließt erste Finanzbildungsstrategie des Bundes</span>
   </a></h3>
   <div class="bmf-plaintext"><p>Mehr Finanzkompetenz</p></div>
   <div class="bmf-entry-footer"><div class="bmf-date"><time datetime="2026-11-18T15:15">18.11.2026</time></div></div>
 </div></li></ol>"""


class _R:
    def __init__(self, text):
        self.text = text


def test_curia_list_page(monkeypatch):
    monkeypatch.setattr(adapters, "get", lambda url, **kw: _R(CURIA))
    items = adapters.html_list(BY_KEY["curia"], datetime(2026, 1, 1, tzinfo=UTC))
    assert len(items) == 1
    it = items[0]
    assert it["url"] == "https://curia.europa.eu/site/upload/docs/application/pdf/2026-11/cp260174en.pdf"  # <base href>
    assert it["title"].startswith("Judgment in Case C-123/25") and it["published_at"].date().isoformat() == "2026-11-26"
    assert it["doc_ref"] == "No. 174/2026" and it["teaser"] == "Periodic financial reporting by issuers"


def test_bmf_list_page(monkeypatch):
    monkeypatch.setattr(adapters, "get", lambda url, **kw: _R(BMF))
    items = adapters.html_list(BY_KEY["bmf"], datetime(2026, 1, 1, tzinfo=UTC))
    assert len(items) == 1
    it = items[0]
    assert it["url"] == ("https://www.bundesfinanzministerium.de/Content/DE/Pressemitteilungen/Finanzpolitik/2026/11/"
                         "2026-11-18-finanzbildungsstrategie.html")
    assert it["language"] == "de" and it["published_at"].date().isoformat() == "2026-11-18"
    assert BY_KEY["bmf"].enabled and BY_KEY["curia"].enabled


def test_crawl_delay_and_wildcard_disallow():
    txt = "User-agent: *\nDisallow: */SiteGlobals\nCrawl-delay: 180\n\nUser-agent: MJ12bot\nDisallow: /\n"
    ua = "opencompanyfacts/0.1 (open-source research project)"
    assert robots.crawl_delay(txt, ua) == 180.0
    assert not robots.can_fetch(txt, ua, "https://www.bundesfinanzministerium.de/SiteGlobals/Functions/RSSFeed/x.xml")
    assert robots.can_fetch(txt, ua, "https://www.bundesfinanzministerium.de/Web/DE/Presse/Pressemitteilungen/pressemitteilungen.html")
