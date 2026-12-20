"""robots.txt gate for every httpx request, and Wikimedia through permitted pages only"""
import asyncio
import re
from pathlib import Path

import httpx
import pytest

from app import robots_gate as G
from app import wikimedia as W

APP = Path(__file__).resolve().parents[2] / "app"
WM = "User-agent: *\nDisallow: /w/\nDisallow: /api/\nDisallow: /wiki/Special:\n"


@pytest.fixture
def sent(monkeypatch):
    """Requests that would really leave, with fixed robots.txt texts."""
    out = []
    texts = {"query.wikidata.org": "User-agent: *\nDisallow: /sparql\n", "down.example.org": "User-agent: *\nDisallow: /"}
    monkeypatch.setattr(G, "robots_text", lambda url, ua: texts.get(httpx.URL(url).host, WM))

    def send(self, request):
        out.append(str(request.url))
        if request.url.path == "/wiki/redirect":
            return httpx.Response(302, headers={"location": "/w/api.php"})
        return httpx.Response(200, text="ok")

    async def asend(self, request):
        return send(self, request)
    monkeypatch.setattr(G, "_orig_sync", send)
    monkeypatch.setattr(G, "_orig_async", asend)
    return out


@pytest.mark.parametrize("url", ["https://www.wikidata.org/w/api.php?action=x", "https://en.wikipedia.org/api/rest_v1/page/html/DAX",
                                 "https://commons.wikimedia.org/w/api.php", "https://www.wikidata.org/wiki/Special:EntityData/Q1.json",
                                 "https://down.example.org/a"])
def test_disallowed_addresses_are_never_sent(sent, url):
    with pytest.raises(G.RobotsDisallowed):
        httpx.get(url)
    assert sent == []


def test_post_async_and_redirect_hops_are_checked(sent):
    with pytest.raises(G.RobotsDisallowed):
        httpx.post("https://query.wikidata.org/sparql", data={"query": "x"})

    async def go():
        async with httpx.AsyncClient() as c:
            assert (await c.get("https://en.wikipedia.org/wiki/DAX")).status_code == 200
            await c.get("https://en.wikipedia.org/w/index.php")
    with pytest.raises(G.RobotsDisallowed):
        asyncio.run(go())
    with pytest.raises(G.RobotsDisallowed):
        httpx.get("https://en.wikipedia.org/wiki/redirect", follow_redirects=True)
    assert sent == ["https://en.wikipedia.org/wiki/DAX", "https://en.wikipedia.org/wiki/redirect"]


def test_allowed_own_network_services_and_listed_apis(sent):
    httpx.get("https://www.wikidata.org/wiki/Q42")
    httpx.get("http://localhost:8765/w/x")
    httpx.get("http://10.1.2.3/w/x")
    httpx.get("https://filings.xbrl.org/api/filings")
    with G.exempt("test"):
        httpx.post("https://down.example.org/hook")
    assert len(sent) == 5
    with pytest.raises(G.RobotsDisallowed):
        httpx.post("https://down.example.org/hook")


def test_fetching_robots_txt_itself(monkeypatch):
    monkeypatch.setattr(G, "_cache", {})
    answers = {"a.example.org": httpx.Response(200, text="User-agent: *\nDisallow: /x"), "b.example.org": httpx.Response(503),
               "c.example.org": httpx.Response(404)}
    monkeypatch.setattr(G, "_orig_sync", lambda self, request: answers[request.url.host])
    assert G.allowed("https://a.example.org/y") and not G.allowed("https://a.example.org/x/1")
    assert not G.allowed("https://b.example.org/y")          # unreachable = disallowed (RFC 9309)
    assert G.allowed("https://c.example.org/x")
    assert not G.allowed("mailto:a@b.example") and not G.allowed("/relative")


def test_robots_txt_uses_the_collected_intermediate_certificates(monkeypatch, tmp_path):
    import certifi
    pem = Path(certifi.where()).read_text("utf-8")
    first = pem[pem.index("-----BEGIN"):pem.index("-----END CERTIFICATE-----") + 25]
    loaded = []
    monkeypatch.setattr(G, "INTERMEDIATES", tmp_path / "x.pem")
    assert G._ssl_context().verify_mode.name == "CERT_REQUIRED"          # no file: normal check
    (tmp_path / "x.pem").write_text(first)
    monkeypatch.setattr(G.ssl.SSLContext, "load_verify_locations", lambda self, cafile=None, *a, **k: loaded.append(cafile))
    G._ssl_context()
    assert str(tmp_path / "x.pem") in loaded
    (tmp_path / "x.pem").write_text("broken")
    monkeypatch.undo()
    monkeypatch.setattr(G, "INTERMEDIATES", tmp_path / "x.pem")
    assert G._ssl_context().check_hostname                               # unreadable file: still the normal check


def test_exceptions_are_documented():
    for e in G.exceptions():
        assert e["status"] in ("documented_api", "decided", "decision_pending") and e["reason"] and e["terms"].startswith("https://") and e["checked"]
        assert not e["host"].endswith(("wikidata.org", "wikipedia.org", "wikimedia.org"))


def test_no_closed_wikimedia_address_is_left_in_the_code():
    bad = re.compile(r"https://[^\s\"]*(wikidata|wikipedia|wikimedia)\.org/(w/api|api/|sparql|wiki/Special)|https://query\.wikidata")
    for f in APP.rglob("*.py"):
        assert not bad.search(f.read_text("utf-8")), f


ITEM = """<html><h1><span class="wikibase-title-label">Siemens</span></h1>
%s</html>"""


def _group(prop, *sts):
    return f'<div id="{prop}" class="wikibase-statementgroupview">' + "".join(sts) + "</div>"


def _snak(value, prop=""):
    p = f'<a title="Property:{prop}" href="/wiki/Property:{prop}">x</a>' if prop else ""
    return (f'<div class="wikibase-snakview wikibase-snakview-abc"><div class="wikibase-snakview-property-container">'
            f'<div class="wikibase-snakview-property" dir="auto">{p}</div></div>'
            f'<div class="wikibase-snakview-value wikibase-snakview-variation-valuesnak">{value}</div></div>')


def _st(value, rank="normal", quals="", refs=""):
    return (f'<div class="wikibase-statementview wb-{rank}"><div class="wikibase-statementview-mainsnak-container">'
            f'<div class="wikibase-statementview-mainsnak" dir="auto">{_snak(value)}</div>'
            f'<div class="wikibase-statementview-qualifiers">{quals}</div></div>'
            f'<div class="wikibase-statementview-references">{refs}</div></div>')


def _q(qid, label):
    return f'<a title="{qid}" href="/wiki/{qid}">{label}</a>'


PAGE = ITEM % (
    _group("P414", _st(_q("Q151139", "Frankfurt Stock Exchange"), quals=_snak("SIE", "P249") + _snak("1 January 1897<sup>Gregorian</sup>", "P580"),
                       refs=_snak("WRONG", "P249")), _st(_q("Q13677", "NYSE"), "deprecated", _snak("SI", "P249")))
    + _group("P946", _st('<a class="external" href="https://x">DE0007236101</a>'))
    + _group("P856", _st('<a class="external free" href="https://old.example">https://old.example</a>'),
             _st('<a class="external free" href="https://new.example">https://new.example</a>', "preferred"))
    + _group("P452", _st(_q("Q9", "Q9")), _st(_q("Q5", "automotive industry")))
    + _group("P154", _st('<a class="extiw" href="//commons.wikimedia.org/wiki/File:Siemens-logo.svg">Siemens-logo.svg</a>'))
    + _group("P169", _st(_q("Q77", "Jane Doe"), quals=_snak("May 2024", "P580")), _st(_q("Q78", "Example Holding AG"))))


def test_item_page_is_read_like_the_api():
    from app.identifiers import wikidata_listing_ids
    from app.industry import first_industry
    from app.people import wikidata_people
    e = W.parse_item(PAGE, "Q81230")
    assert e["label"] == "Siemens" and wikidata_listing_ids(e) == (["DE0007236101"], [("SIE", "XETR")])
    assert W.truthy(e, "P856") == ["https://new.example"] and W.truthy(e, "P154") == ["Siemens-logo.svg"]
    assert first_industry(e) == ("Automotive industry", "Q5", "Q81230") and first_industry(None) is None
    (p,) = wikidata_people(e)                                   # the organisation is left out
    assert p[:2] == ("Q77", "Jane Doe") and str(p[4]) == "2024-05-01" and p[5] is None


def test_wd_date():
    assert str(W.wd_date("23 May 2024")) == "2024-05-23" and str(W.wd_date("2024")) == "2024-01-01"
    assert W.wd_date("20. century") is None and W.wd_date(None) is None and W.wd_date("31 February 2024") is None


FILE = """<html><div class="fullImageLink" id="file"><a href="https://upload.wikimedia.org/wikipedia/commons/5/5f/S.svg"><img data-file-width="744" data-file-height="177"></a></div>
<a class="mw-thumbnail-link" href="https://thumb.wikimedia.org/wikipedia/commons/thumb/5/5f/S.svg/330px-S.svg.png?utm_source=x">330</a>
<a class="mw-thumbnail-link" href="https://thumb.wikimedia.org/wikipedia/commons/thumb/5/5f/S.svg/120px-S.svg.png">120</a>
<div class="fullMedia"><a href="https://upload.wikimedia.org/wikipedia/commons/5/5f/S.svg?utm=1" class="internal">Original</a></div>
<table><tr><td id="fileinfotpl&#95;aut">Author</td><td><style>.mw{a:b}</style>Jane <a>Doe</a></td></tr></table>
<table class="licensetpl"><tr><td><span class="licensetpl&#95;short">MIT</span></td></tr></table><table class="licensetpl"><tr><td><span class="licensetpl&#95;short">CC BY-SA 4.0</span><span class="licensetpl&#95;long">Creative Commons</span>
<span class="licensetpl&#95;attr&#95;req">true</span></td></tr></table></html>"""


def test_commons_file_page(monkeypatch):
    from app import wikidata_enrich as E
    f = W.parse_file_page(FILE)
    assert f["licences"] == ["MIT", "CC BY-SA 4.0"] and f["artist"] == "Jane Doe" and f["attribution_required"] and f["width"] == 744
    assert f["original"].endswith("/S.svg") and set(f["thumbs"]) == {120, 330}
    monkeypatch.setattr(W, "fetch", lambda c, u, tries=2: httpx.Response(200, text=FILE))
    i = E.commons_info(None, "S logo.svg")
    assert i["thumb"].endswith("330px-S.svg.png") and i["page"].endswith("File:S_logo.svg") and i["licence"] == "CC BY-SA 4.0"


def test_article_names_its_item_and_is_cached(monkeypatch, tmp_path):
    monkeypatch.setattr(W, "CACHE", tmp_path)
    urls = []

    def fetch(c, url, tries=2):
        urls.append(url)
        return httpx.Response(200, text='{"wgWikibaseItemId":"Q1"}') if "wikipedia" in url else httpx.Response(200, text=PAGE)
    monkeypatch.setattr(W, "fetch", fetch)
    for _ in range(2):
        assert W.item_of_article(None, "en", "Marks & Spencer") == "Q1" and W.item(None, "Q1")["label"] == "Siemens"
    assert urls == ["https://en.wikipedia.org/wiki/Marks_%26_Spencer", "https://www.wikidata.org/wiki/Q1"]
    assert W.item(None, "Q1; x") is None and W.item(None, "Q2", cached_only=True) is None


def test_constituent_links_and_lazy_facts(monkeypatch):
    from app import indices as I
    assert I.wiki_title("https://en.wikipedia.org/wiki/Puig_(company)#x") == "Puig_(company)" and I.wiki_title("/wiki/Siemens") == "Siemens"
    assert I.wiki_title("https://en.wikipedia.org/wiki/File:A.svg") is None
    calls = []
    monkeypatch.setattr(I, "article_facts", lambda c, lang, t: calls.append(t) or {"qid": "Q1"})
    row = {"wiki": "Siemens"}
    assert I.facts_of(None, I.BY_CODE["DAX"], row)["qid"] == "Q1" and I.facts_of(None, I.BY_CODE["DAX"], row) and calls == ["Siemens"]


def test_a_refused_index_page_keeps_the_stored_list(monkeypatch, capsys):
    from app.indices import __main__ as M

    class Conn:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def commit(self): pass
    monkeypatch.setattr(M, "connect", Conn)
    monkeypatch.setattr(M, "Matcher", lambda conn: None)
    monkeypatch.setattr(M, "http", lambda: None)
    monkeypatch.setattr(M, "fetch_page", lambda c, d: (_ for _ in ()).throw(W.Unavailable("HTTP 403")))
    monkeypatch.setattr(M, "upsert_index", lambda *a: pytest.fail("must not write"))
    monkeypatch.setattr(M, "load_members", lambda *a: pytest.fail("must not write"))
    monkeypatch.setattr("app.identifiers.cap_isins", lambda conn: 0)
    monkeypatch.setattr("sys.argv", ["x", "--only", "DAX", "--no-levels"])
    M.main()
    assert "stored list stays" in capsys.readouterr().out


def test_dump_scanner_across_blocks_and_streams():
    import bz2

    from app.wikidata_dump import Scanner
    t = b'<http://www.wikidata.org/entity/Q%d> <http://www.wikidata.org/prop/direct/P1278> "LEI%d" .\n'
    raw = bz2.compress(b"".join(t % (i, i) for i in range(50))) + bz2.compress(b"x y z .\n" + t % (99, 99))
    s, got = Scanner(), []
    for i in range(0, len(raw), 37):
        got += list(s.feed(raw[i:i + 37]))
    assert len(got) == 51 and got[0] == ("P1278", "LEI0", "Q0") and got[-1] == ("P1278", "LEI99", "Q99")


def test_link_needs_proof_not_a_name(monkeypatch):
    from app import wikidata_link as L
    assert L.titles("Hapag-Lloyd Aktiengesellschaft")[0] == "Hapag-Lloyd" and "Villeroy & Boch" in L.titles("Villeroy & Boch Aktiengesellschaft")
    assert L.titles("thyssenkrupp nucera AG & Co. KGaA")[0] == "thyssenkrupp nucera" and L.titles("WashTec AG") == ["WashTec", "WashTec AG"]
    e = lambda **p: {"claims": {k: [{"rank": "normal", "mainsnak": {"datavalue": {"value": v}}}] for k, v in p.items()}}  # noqa: E731
    assert L.proven({}, e(P1278="LEI1"), "LEI1", set()) == "lei"
    assert L.proven({"isins": ["DE1"]}, e(P1278="OTHER"), "LEI1", {"DE1"}) is None       # another company's LEI wins
    assert L.proven({"isins": ["DE1"]}, e(), "LEI1", {"DE1"}) == "isin" and L.proven({}, e(P946="DE1"), None, {"DE1"}) == "isin"
    assert L.proven({"isins": ["DE2"]}, e(), "LEI1", {"DE1"}) is None
    pages = {"KAP": {"qid": "Q1", "isins": []}, "KAP AG": {"qid": "Q2", "isins": ["DE1"]}}
    monkeypatch.setattr(W, "article", lambda c, lang, t: pages.get(t, {"qid": None, "isins": []}))
    monkeypatch.setattr(W, "item", lambda c, q: e())
    assert L.find(None, "KAP AG", "LEI1", {"DE1"}, {})[:2] == ("Q2", "isin") and L.find(None, "KAP AG", "LEI1", {"DE9"}, {}) is None


def test_fact_box_of_an_article():
    from app.wikidata_link import role_of
    box = """<table class="infobox"><tr><td>ISIN</td><td>DE0007236101</td></tr><tr><td>Leitung</td><td><ul><li>vakant (CEO)</li>
      <li>Matthias J. Rapp (CFO)<sup>[1]</sup></li><li>Andreas Schmid,<sup>[2]</sup> <a>Aufsichtsratsvorsitzender</a></li><li>Esther Jehle</li></ul></td></tr>
      <tr><td>Branche</td><td>Keramik</td></tr><tr><td>Website</td><td><a href="https://x.example">x</a></td></tr></table>"""
    f = W.fact_box(box)
    assert f["isins"] == ["DE0007236101"] and f["site"] == "https://x.example" and f["industry"] == "Keramik"
    assert f["leaders"] == [("Matthias J. Rapp", "CFO"), ("Andreas Schmid", "Aufsichtsratsvorsitzender"), ("Esther Jehle", "")]
    assert role_of("CFO")[1] == "executive" and role_of("Aufsichtsratsvorsitzender")[1] == "supervisory_board" and role_of("") is None
    assert W.fact_box("<p>none</p>")["leaders"] == []
