"""Source registry. Access priority: official API > RSS/Atom > sitemap. Sources we may not or cannot read
politely (robots.txt disallow, bot protection, no machine-readable channel) stay listed with their status,
so the gap is visible instead of hidden."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Source:
    key: str
    name: str
    authority: str
    jurisdiction: str  # INT | EU | DE | US
    access_method: str  # rss | api | sitemap | html | sparql | hys | none
    url: str | None
    doc_type: str = "publication"
    status_if_disabled: str | None = None  # robots_blocked | bot_protection | no_feed | pending
    detail: str = ""
    terms_note: str = ""
    options: dict = field(default_factory=dict)

    @property
    def enabled(self) -> bool:
        return self.status_if_disabled is None


# BIS list pages share one layout (cards with date, heading, description)
BIS_LIST = {"block": r'<div class="card-wrapper">', "link": r'<a href="(?P<href>[^"]+)" class="card-link"',
            "title": r'class="card-heading">(.*?)</h5>', "teaser": r'class="card-description">(.*?)</div>'}
# EU sites on the Commission's design system (DG FISMA, EIOPA): content items with a title link and a description
ECL_LIST = {"block": r'<article\s+class="ecl-content-item"', "link": r'<a\s+href="(?P<href>[^"]+)"\s+class="ecl-link[^"]*"[^>]*>(?P<title>.*?)</a>',
            "teaser": r'ecl-content-block__description"><p>(.*?)</p>'}
# ECB, ECB Banking Supervision and ESRB publish one press-release list per year (<dt isoDate=…> + title link)
ECB_YEAR = {"method": "html", "block": r"<dt ", "date": r'isoDate="([0-9-]{10})"',
            "link": r'class="title"><a href="(?P<href>[^"]+)"\s*>(?P<title>.*?)</a>'}


def paged(url: str, param: str = "page", **over) -> dict:
    """Archive spec: the list page with a page number (Drupal views count from 0)."""
    return {"url": f"{url}{'&' if '?' in url else '?'}{param}={{n}}", **over}


SOURCES: list[Source] = [
    # ── international ──
    Source("ifrs", "IFRS Foundation news (IASB, ISSB)", "IFRS Foundation", "INT", "sitemap",
           "https://www.ifrs.org/sitemap.xml", "news",
           detail="No RSS feed; news URLs and dates come from the public sitemap (title derived from the URL slug).",
           terms_note="Sitemap is published for crawlers; robots.txt allows it.",
           options={"pattern": r"/news-and-events/news/(\d{4})/(\d{2})/[^/]+/$", "archive": {"call": True}}),
    Source("fsb", "Financial Stability Board", "FSB", "INT", "rss", "https://www.fsb.org/feed/", "publication",
           options={"archive": paged("https://www.fsb.org/feed/", "paged", start=1)}),
    Source("bis_bcbs", "Basel Committee publications", "BIS", "INT", "html", "https://www.bis.org/committees/bcbs/publications",
           "publication", detail="Public list page (the old BCBS RSS feed is no longer published). The legacy *.htm pages return a bot check and are not used.",
           options={**BIS_LIST, "archive": paged("https://www.bis.org/committees/bcbs/publications")}),
    Source("bis_cpmi", "CPMI publications", "BIS", "INT", "html", "https://www.bis.org/committees/cpmi/publications", "publication",
           options={**BIS_LIST, "archive": paged("https://www.bis.org/committees/cpmi/publications")}),
    Source("bis_fsi", "FSI publications", "BIS", "INT", "html", "https://www.bis.org/about/fsi/publications", "publication",
           options={**BIS_LIST, "archive": paged("https://www.bis.org/about/fsi/publications")}),
    Source("iosco", "IOSCO media releases", "IOSCO", "INT", "html", "https://www.iosco.org/media_room/?subsection=media_releases", "media release",
           detail="Media-release list page (allowed). IOSCO's report library sits behind a bot check and is not used.",
           options={"block": r"<li>\s*<strong>", "link": r'<a href="(?P<href>[^"]+)"[^>]*class="text-reset">(?P<title>.*?)</a>',
                    "archive": {"url": "https://www.iosco.org/media_room/?subsection=media_releases&year={year}"}}),
    # ── United States ──
    Source("sec_press", "SEC press releases", "U.S. SEC", "US", "rss", "https://www.sec.gov/news/pressreleases.rss",
           "press release", terms_note="SEC fair-access policy: declared User-Agent with contact, < 10 requests/s.",
           options={"sec": True, "archive": paged(
               "https://www.sec.gov/newsroom/press-releases", method="html", block=r'<tr class="pr-list-page-row">',
               link=r'<a href="(?P<href>/newsroom/press-releases/[^"]+)"[^>]*>(?P<title>.*?)</a>',
               ref=r'field-release-number">\s*(.*?)\s*</td>')}),
    Source("sec_proposed", "SEC proposed rules", "U.S. SEC", "US", "rss", "https://www.sec.gov/rss/rules/proposed.xml",
           "proposed rule", terms_note="SEC fair-access policy.",
           options={"sec": True, "archive": paged(  # rulemaking list filtered to proposed rules (the site's own filter value)
               "https://www.sec.gov/rules-regulations/rulemaking-activity?rulemaking_status=178631", method="html", block=r"<tr>",
               link=r'<a class="node node--type-regulation[^"]*" href="(?P<href>[^"]+)"', title=r'regulation-node-title[^"]*">(.*?)</div>',
               ref=r'field-release-file-number">\s*(.*?)\s*</td>')}),
    Source("federal_register", "Federal Register: rules, proposed rules and notices of US financial regulators",
           "Office of the Federal Register (NARA)", "US", "api", "https://www.federalregister.gov/api/v1/documents.json", "rule",
           detail="Official JSON API. Agencies by their API slugs (checked against /api/v1/agencies.json): SEC (its orders on PCAOB "
                  "rules included), Federal Reserve, OCC, FDIC, CFTC, Treasury (with IRS). Notices are kept only when a topic matches.",
           terms_note="Federal Register content is public domain; the API is free and needs no key.",
           options={"adapter": "federal_register", "recent_days": 21, "types": ["RULE", "PRORULE", "NOTICE"],
                    "agencies": ["securities-and-exchange-commission", "federal-reserve-system", "comptroller-of-the-currency",
                                 "federal-deposit-insurance-corporation", "commodity-futures-trading-commission", "treasury-department"],
                    "archive": {"months": True}}),
    Source("fasb", "FASB news", "FASB", "US", "none", "https://www.fasb.org/",
           status_if_disabled="bot_protection", detail="HTTP 403 for automated clients; not bypassed."),
    Source("pcaob", "PCAOB news releases", "PCAOB", "US", "none", "https://pcaobus.org/",
           status_if_disabled="bot_protection", detail="HTTP 403 for automated clients; not bypassed."),
    # ── European Union ──
    Source("eurlex_oj", "EUR-Lex Official Journal feed", "Publications Office of the EU", "EU", "rss",
           "https://eur-lex.europa.eu/EN/display-feed.rss?rssId=162", "legal act",
           terms_note="EUR-Lex content may be reused (Commission Decision 2011/833/EU), source must be acknowledged.",
           options={"celex": True, "archive": {"note": "the Official Journal feed has no paging; the same acts are read back "
                                                                "through the CELLAR SPARQL endpoint (eurlex_sparql)"}}),
    Source("esma", "ESMA news", "ESMA", "EU", "rss", "https://www.esma.europa.eu/rss.xml", "news",
           options={"archive": paged("https://www.esma.europa.eu/press-news/esma-news", method="html",
                                     block=r'<article class="node node--type-news', link=r'<a href="(?P<href>[^"]+)" rel="bookmark">',
                                     title=r'field--name-title[^>]*>(.*?)</span>', date=r'search-date">\s*([^<]+)<',
                                     teaser=r'news-introduction[^>]*>(.*?)</div>')}),
    Source("esma_library", "ESMA library (documents)", "ESMA", "EU", "html", "https://www.esma.europa.eu/databases-library/esma-library",
           "document", detail="Library table sorted by creation date; list page only.",
           options={"block": r"<tr>", "link": r'views-field-title"><a href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>',
                    "ref": r'views-field-field-document-reference">(.*?)</td>',
                    "archive": paged("https://www.esma.europa.eu/databases-library/esma-library")}),
    Source("eurlex_sparql", "EUR-Lex: new legal acts (CELLAR SPARQL)", "Publications Office of the EU", "EU", "sparql",
           "https://publications.europa.eu/webapi/rdf/sparql", "legal act",
           terms_note="Official SPARQL endpoint of the Publications Office; EUR-Lex reuse policy (Decision 2011/833/EU).",
           options={"archive": {"call": True, "kwargs": {"limit": 3000}}}),
    Source("hys", "EU Have Your Say: initiatives and consultations", "European Commission", "EU", "hys",
           "https://ec.europa.eu/info/law/better-regulation/brpapi/searchInitiatives", "consultation",
           terms_note="Public JSON behind the Better Regulation portal; only initiatives matching our topics are kept.",
           options={"archive": {"call": True, "kwargs": {"pages": 60, "skip_failed": True}}}),
    Source("fisma", "DG FISMA news", "European Commission (DG FISMA)", "EU", "html", "https://finance.ec.europa.eu/finance-news_en", "news",
           options={**ECL_LIST, "archive": paged("https://finance.ec.europa.eu/finance-news_en")}),
    Source("eba", "EBA news", "EBA", "EU", "rss", "https://www.eba.europa.eu/rss.xml", "news",
           options={"archive": paged("https://www.eba.europa.eu/publications-and-media/press-releases", method="html",
                                     block=r'<article class="teaser-columns"', title=r'teaser-columns__title"[^>]*>(.*?)</h3>',
                                     link=r'teaser-columns__title"[^>]*><a href="(?P<href>[^"]+)"', date=r'link-icon--calendar">\s*([^<]+?)\s*<',
                                     teaser=r'teaser-columns__text"[^>]*>(.*?)</div>')}),
    Source("eba_pubs", "EBA publications", "EBA", "EU", "html", "https://www.eba.europa.eu/publications-and-media/publications", "publication",
           options={"block": r'<article class="teaser">', "link": r'teaser__title"><a href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>',
                    "archive": paged("https://www.eba.europa.eu/publications-and-media/publications")}),
    Source("eba_qa", "EBA Single Rulebook Q&A", "EBA", "EU", "html", "https://www.eba.europa.eu/single-rule-book-qa/all", "Q&A",
           options={"block": r'<article class="teaser-qa"', "link": r'teaser-qa__subject"><a href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>',
                    "ref": r"<b>ID: </b>\s*([0-9_]+)", "teaser": r"<b>Legal act: </b>(.*?)</li>",
                    "archive": paged("https://www.eba.europa.eu/single-rule-book-qa/all")}),
    Source("eiopa", "EIOPA news", "EIOPA", "EU", "rss", "https://www.eiopa.europa.eu/node/4816/rss_en", "news",
           options={"archive": paged("https://www.eiopa.europa.eu/media/news_en", method="html", **ECL_LIST)}),
    Source("ecb_ssm", "ECB Banking Supervision press", "ECB", "EU", "rss",
           "https://www.bankingsupervision.europa.eu/rss/press.html", "press release",
           options={"archive": {"url": "https://www.bankingsupervision.europa.eu/press/pr/date/{year}/html/index_include.en.html", **ECB_YEAR}}),
    Source("ecb_press", "ECB press", "ECB", "EU", "rss", "https://www.ecb.europa.eu/rss/press.xml", "press release",
           options={"archive": {"note": "the ECB's press list is drawn by JavaScript from an internal database (the year pages "
                                        "of the ESRB and SSM layout answer 404 here); the sitemap lists navigation pages only"}}),
    Source("esrb", "ESRB press", "ESRB", "EU", "rss", "https://www.esrb.europa.eu/rss/press.xml", "press release",
           options={"archive": {"url": "https://www.esrb.europa.eu/news/pr/date/{year}/html/index_include.en.html", **ECB_YEAR}}),
    Source("srb", "Single Resolution Board", "SRB", "EU", "rss", "https://www.srb.europa.eu/en/rss", "news",
           options={"archive": {"note": "the news page shows only the latest items; the paged news search answers 403 to "
                                        "automated clients (not bypassed)"}}),
    Source("cssf", "CSSF publications (Luxembourg)", "CSSF", "EU", "rss", "https://www.cssf.lu/en/feed/publications", "publication",
           options={"archive": {"note": "robots.txt disallows every URL with a query string, so feed and list pages cannot be paged"}}),
    Source("curia", "Court of Justice of the EU: press releases", "CJEU", "EU", "html", "https://curia.europa.eu/site/jcms/d2_5158/en/",
           "press release", detail="Press-release list page (allowed by robots.txt); links point to the PDF releases.",
           options={"block": r'<li class="curia-itemlist-item"', "link": r'<a href="(?P<href>[^"]+)"[^>]*>\s*<h3>(?P<title>.*?)</h3>',
                    "teaser": r'curia-itemlist-item-description">\s*<div class="wysiwyg">(.*?)</div>',
                    "ref": r"<p>\s*(No\.\s*\d+/\d{4})",
                    "archive": {"url": "https://curia.europa.eu/site/jcms/d2_5158/en/?year={year}"}}),
    Source("efrag", "EFRAG news (ESRS, IFRS endorsement advice)", "EFRAG", "EU", "html", "https://www.efrag.org/en/news-and-calendar/news",
           "news", detail="No RSS feed; public news list page (allowed by robots.txt).",
           options={"block": r'<article class="node node--article', "link": r'node--teaser__title">\s*<a[^>]*href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>',
                    "ref": r'field--name-field-category[^>]*>\s*(.*?)\s*</div>',
                    "archive": paged("https://www.efrag.org/en/news-and-calendar/news")}),
    # ── Germany ──
    Source("dip", "DIP Bundestag: legislative procedures", "Deutscher Bundestag", "DE", "api",
           "https://search.dip.bundestag.de/api/v1/vorgang", "legislative procedure",
           terms_note="Official public API; public key published on dip.bundestag.de (valid until end of May 2027).",
           options={"api_key_env": "DIP_API_KEY", "archive": {"call": True, "kwargs": {"max_pages": 400}}}),
    Source("bgbl", "Bundesgesetzblatt (recht.bund.de)", "Bundesamt für Justiz", "DE", "rss",
           "https://www.recht.bund.de/rss/feeds/rss_bgbl-1-2.xml", "legal act",
           terms_note="Official promulgation platform; only acts matching our topics are kept.",
           options={"archive": {"note": "the feed carries the latest 500 promulgations (about eight months); the sitemap lists "
                                        "numbers without titles or dates, and reading each act's page is out of scope"}}),
    Source("rii", "Rechtsprechung im Internet (federal courts)", "Bundesamt für Justiz", "DE", "none", "https://www.rechtsprechung-im-internet.de/",
           status_if_disabled="robots_blocked", detail="robots.txt disallows the feed path for our User-Agent; respected."),
    Source("bmf", "Federal Ministry of Finance press releases", "BMF", "DE", "html",
           "https://www.bundesfinanzministerium.de/Web/DE/Presse/Pressemitteilungen/pressemitteilungen.html", "press release",
           detail="Press-release list page (allowed); the RSS feeds sit under /SiteGlobals/, which robots.txt disallows. "
                  "robots.txt asks for a 180 s crawl delay, which we keep.",
           options={"block": r'<li class="bmf-list-entry"', "language": "de",
                    "link": r'<a href="(?P<href>[^"]+)" class="bmf-resultlist-teaser-link"\s*>\s*<span>(?P<title>.*?)</span>',
                    "teaser": r'class="bmf-plaintext">(.*?)</div>',
                    # the list's own pager (robots.txt allows it); 180 s between requests, as robots.txt asks
                    "archive": {"url": "https://www.bundesfinanzministerium.de/Web/DE/Presse/Pressemitteilungen/pressemitteilungen.html"
                                       "?gtp=245848_list%253D{n}", "start": 1}}),
    Source("bundesbank", "Deutsche Bundesbank", "Deutsche Bundesbank", "DE", "rss",
           "https://www.bundesbank.de/service/rss/de/633286/feed.rss", "publication",
           options={"archive": paged("https://www.bundesbank.de/action/en/730186/bbksearch", "pageNumString", method="html",
                                     block=r'<li class="resultlist__item', title=r'class="h2">(.*?)</div>',
                                     link=r'teasable__data">\s*<a href="(?P<href>[^"]+)"', date=r'metadata__date">([^<]+)<',
                                     teaser=r'class="richtext">(.*?)</div>')}),
    Source("bafin", "BaFin news", "BaFin", "DE", "none", "https://www.bafin.de/",
           status_if_disabled="robots_blocked",
           detail="robots.txt disallows /SiteGlobals/, where BaFin's RSS feeds live; list pages render their items with JavaScript; the sitemap lists navigation pages only. Respected, not bypassed."),
]

BY_KEY = {s.key: s for s in SOURCES}

# Public key published by the Bundestag on https://dip.bundestag.de/über-dip/hilfe/api (valid until end of May 2027).
DIP_PUBLIC_KEY = "R2BZaee.DjdCyihKZMf8AOjtScubP2EVydegzjmBIQ"
