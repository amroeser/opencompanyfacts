"""JavaScript-rendered pages (app.jsrender): the rendering rules, and how the static jobs ask for and read renderings
behind the capability flag JSRENDER. Pure: no browser, no network, no database (the client functions are replaced).

    .venv/bin/python -m pytest tests/api/test_jsrender.py -q
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app import jsrender
from app.jsrender import policy as P
from app.jsrender.__main__ import interleave

NOW = datetime(2026, 12, 2, tzinfo=UTC)


# ── what a rendered page may load ────────────────────────────────────────────

def test_eqs_hosts_are_never_loaded_for_any_request_type():
    for url in ("https://irpages2.eqs.com/websites/x/English/1/list.html", "https://ir-api.eqs.com/v1/news?x=1",
                "https://www.eqs-news.com/news/x", "https://eqs-cockpit.com/api", "https://charts3.equitystory.com/eqsfeed.min.js",
                "https://www.dgap.de/x"):
        for rt in ("document", "script", "xhr", "fetch"):
            assert P.decide(url, rt) == "terms", (url, rt)
    assert P.decide("https://www.eqs.company.example/x", "document") == "load"  # a lookalike name is not EQS


def test_only_documents_scripts_and_data_requests_are_loaded():
    assert P.decide("https://www.issuer.example/list", "document") == "load"
    assert P.decide("https://www.issuer.example/app.js", "script") == "load"
    assert P.decide("https://www.issuer.example/api/news?page=1", "xhr") == "load"
    assert P.decide("https://www.issuer.example/api/list.json", "fetch") == "load"
    for rt in ("image", "font", "stylesheet", "media", "websocket", "manifest", "other"):
        assert P.decide("https://www.issuer.example/a", rt) == "type"
    assert P.decide("https://www.issuer.example/icons/close.svg", "fetch") == "type"  # icons a web component fetches
    assert P.decide("https://www.issuer.example/theme.css?v=2", "xhr") == "type"
    assert P.decide("data:image/png;base64,AAAA", "image") == "scheme"
    assert P.decide("blob:https://www.issuer.example/1", "fetch") == "scheme"


def test_trackers_and_consent_managers_are_not_loaded():
    assert P.decide("https://www.googletagmanager.com/gtm.js?id=X", "script") == "tracker"
    assert P.decide("https://consent.cookiebot.com/uc.js", "script") == "tracker"
    assert P.decide("https://app.usercentrics.eu/browser-ui/latest/loader.js", "script") == "tracker"
    assert P.decide("https://www.youtube.com/embed/x", "document") == "tracker"
    assert P.decide("https://www.issuer.example/investors/tracking-notices", "document") == "load"  # a path word, not a host


def test_host_gap_follows_crawl_delay():
    assert P.gap_for("document") == 5.0 and P.gap_for("xhr") == 5.0 and P.gap_for("script") == 1.0
    assert P.gap_for("script", 8) == 8 and P.gap_for("fetch", 3) == 5.0
    assert P.gap_for("document", 600) == 60.0


# ── refusals are recognised and not worked around ────────────────────────────

def test_status_codes_of_refusal():
    for status in (401, 403, 429):
        assert P.challenge(status, "Investors", "<html>long page</html>", 9000) == f"HTTP {status}"
    assert P.challenge(200, "Voting rights", "<html>...</html>", 9000) is None
    assert P.challenge(404, "Not found", "<html></html>", 10) is None  # an error, not a refusal


def test_challenge_pages():
    cf = '<html><head><title>Just a moment...</title></head><body><script src="/cdn-cgi/challenge-platform/h/b/orchestrate"></script></body></html>'
    assert P.challenge(200, "Just a moment...", cf, 40).startswith("challenge page")
    dd = '<html><body><iframe src="https://geo.captcha-delivery.com/captcha/?initialCid=x"></iframe></body></html>'
    assert P.challenge(200, "", dd, 0) == "challenge page"
    # a normal page with a reCAPTCHA on its contact form is content, not a challenge
    page = "<html><title>Directors' Dealings</title><script src='https://www.recaptcha.net/recaptcha/api.js'></script>" + "x" * 5000
    assert P.challenge(200, "Directors' Dealings", page, 8000) is None
    assert P.challenge(200, "Access denied", "<html>Access denied</html>", 13).startswith("challenge page")


# ── caching and cadence ──────────────────────────────────────────────────────

def test_rendered_again_only_when_due():
    assert P.next_due("press", "ok", NOW) == NOW + timedelta(days=1)
    assert P.next_due("notices", "ok", NOW) == NOW + timedelta(days=7)
    assert P.next_due("consensus", "ok", NOW) == NOW + timedelta(days=14)
    assert P.next_due("nav", "ok", NOW) == NOW + timedelta(days=30)
    assert P.next_due("press", "challenge", NOW) == NOW + timedelta(days=30)
    assert P.next_due("press", "robots_blocked", NOW) == NOW + timedelta(days=30)
    assert P.next_due("notices", "timeout", NOW) == NOW + timedelta(days=3)
    assert P.cadence(["nav", "notices", "press"]) == "press" and P.cadence("consensus") == "consensus"


def test_frames_are_appended_with_their_address():
    s = P.frame_section('https://p.example/a"b', "<html><head></head><body><a href='https://p.example/x'>x</a></body></html>")
    assert s == '<section data-rendered-frame="https://p.example/a%22b"><a href=\'https://p.example/x\'>x</a></section>'
    assert "a.setAttribute('href', a.href)" in P.STRIP_JS and "script" in P.STRIP_JS


def test_pages_of_one_host_are_spread_over_the_run():
    rows = [{"url": u} for u in ("https://a.com/1", "https://a.com/2", "https://a.com/3", "https://b.com/1", "https://c.com/1")]
    assert [r["url"] for r in interleave(rows)] == ["https://a.com/1", "https://b.com/1", "https://c.com/1",
                                                    "https://a.com/2", "https://a.com/3"]


# ── the capability flag ──────────────────────────────────────────────────────

def test_flag_off_means_no_requests_and_no_renderings(monkeypatch):
    monkeypatch.delenv("JSRENDER", raising=False)
    monkeypatch.setattr(jsrender, "_connect", lambda: pytest.fail("no database access with the flag off"))
    assert not jsrender.enabled()
    assert jsrender.request("https://x.com/a", "press") is False
    assert jsrender.cached("https://x.com/a") is None and jsrender.ready("c", "press") == []
    for v in ("1", "true", "ON", "yes"):
        monkeypatch.setenv("JSRENDER", v)
        assert jsrender.enabled()
    monkeypatch.setenv("JSRENDER", "1")
    assert jsrender.request("ftp://x.com/a", "press") is False and jsrender.request("https://x.com/a", "other") is False


@pytest.fixture
def rendered(monkeypatch):
    """JSRENDER=1 with an in-memory store instead of the rendered_pages table."""
    monkeypatch.setenv("JSRENDER", "1")
    store: dict[str, str] = {}
    asked: list[tuple] = []
    monkeypatch.setattr(jsrender, "cached", lambda url: store.get(url))
    monkeypatch.setattr(jsrender, "request", lambda url, purpose, company_id=None: asked.append((url, purpose)) or True)
    monkeypatch.setattr(jsrender, "ready", lambda cid, purpose: [u for u in store])
    return store, asked


# ── issuer notices ───────────────────────────────────────────────────────────

LIST_URL = "https://www.issuer.example/en/investors/voting-rights"
EMPTY_LIST = "<html><body><h1>Voting rights notifications</h1><div id='eqs-list'></div></body></html>"
RENDERED_LIST = ("<html><body><h1>Voting rights notifications</h1><ul>"
                 '<li><a href="https://www.issuer.example/en/investors/voting-rights/2026-11-03-blackrock">Voting rights notification '
                 'BlackRock, Inc. 03.11.2026</a></li></ul></body></html>')


def test_notice_list_static_when_the_flag_is_off(monkeypatch):
    from app.issuer_notices import ir
    monkeypatch.delenv("JSRENDER", raising=False)
    assert ir.listing_html(LIST_URL, EMPTY_LIST, "vr", set(), {LIST_URL}, "c1") == (EMPTY_LIST, "static")


def test_empty_notice_list_is_read_from_its_rendering(rendered):
    from app.issuer_notices import ir
    store, asked = rendered
    assert ir.listing_html(LIST_URL, EMPTY_LIST, "vr", set(), {LIST_URL}, "c1") == (EMPTY_LIST, "requested")
    assert asked == [(LIST_URL, "notices")]
    store[LIST_URL] = RENDERED_LIST
    html, how = ir.listing_html(LIST_URL, EMPTY_LIST, "vr", set(), {LIST_URL}, "c1")
    assert how == "rendered" and html == RENDERED_LIST
    from app.issuer_notices import parse as NP
    assert NP.doc_links(html, LIST_URL, "vr", set(), {LIST_URL}) == ["https://www.issuer.example/en/investors/voting-rights/2026-11-03-blackrock"]


def test_a_static_list_with_links_is_never_rendered(rendered):
    from app.issuer_notices import ir
    store, asked = rendered
    assert ir.listing_html(LIST_URL, RENDERED_LIST, "vr", set(), {LIST_URL}, "c1") == (RENDERED_LIST, "static")
    assert asked == []


def test_a_static_table_of_transactions_is_never_rendered(rendered):
    from app.issuer_notices import ir
    store, asked = rendered
    table = ("<table><tr><th>Datum</th><th>Name</th><th>Funktion</th><th>Transaktionsart</th><th>Stückzahl</th><th>Kurs</th>"
             "<th>Volumen</th></tr><tr><td>19.06.2026</td><td>Erika Muster</td><td>Aufsichtsrat</td><td>Verkauf</td>"
             "<td>3.880</td><td>29,17</td><td>113.179,60</td></tr></table>")
    assert ir.listing_html(LIST_URL, table, "dd", set(), {LIST_URL}, "c1") == (table, "static") and asked == []


def test_listing_pages_found_in_the_rendered_menu(rendered, monkeypatch):
    from app.issuer_notices import ir
    store, asked = rendered
    home = "https://www.issuer.example/"
    store[home] = ("<nav><a href='/en/investors/managers-transactions'>Managers' transactions</a>"
                   "<a href='/en/investors'>Investors</a></nav>")
    monkeypatch.setattr(ir, "get_html", lambda u: "<a href='/en/investors/voting-rights'>Voting rights</a>")
    found: dict = {"dd": [], "vr": []}

    def add(cands, via):
        for kind, urls in cands.items():
            found[kind] += [(u, via) for u in urls if (u, via) not in found[kind]]

    ir.rendered_nav({"id": "c1"}, home, ["https://www.issuer.example/en/ir"], add, deadline=float("inf"))
    assert found["dd"] == [("https://www.issuer.example/en/investors/managers-transactions", "rendered")]
    assert found["vr"] == [("https://www.issuer.example/en/investors/voting-rights", "rendered-ir")]
    assert (home, "nav") in asked and ("https://www.issuer.example/en/ir", "nav") in asked


# ── press releases ───────────────────────────────────────────────────────────

PRESS = "https://www.issuer.example/en/press/"
PRESS_RENDERED = ("<html><body><ul>"
                  "<li><span>27.11.2026</span> <a href='https://www.issuer.example/en/press/q3-results'>X AG raises its outlook after a strong quarter</a></li>"
                  "<li><span>12.11.2026</span> <a href='https://www.issuer.example/en/press/new-plant'>X AG opens a new plant in Saxony with 400 jobs</a></li>"
                  "<li><span>03.11.2026</span> <a href='https://www.issuer.example/en/press/bond'>X AG places a 500 million euro bond today</a></li>"
                  "</ul></body></html>")


def test_press_list_from_its_rendering(rendered, monkeypatch):
    from app import news
    store, asked = rendered
    monkeypatch.setattr(news, "PRESS_LIST_MAX_AGE", 10_000)
    cfg = {"company_id": "c1", "site": "https://www.issuer.example/"}
    assert news.rendered_press(cfg, [PRESS]) is None and asked == [(PRESS, "press")]
    store[PRESS] = PRESS_RENDERED
    ch = news.rendered_press(cfg, [PRESS])
    assert ch == news.RENDERED_CHANNEL + PRESS
    items = news.rendered_items("c1", "X AG", ch)
    assert {it["url"].rsplit("/", 1)[-1] for it in items} == {"q3-results", "new-plant", "bond"}
    assert all(it["source_key"] == "issuer_press" for it in items)


def test_press_pages_named_only_in_the_rendered_homepage(rendered, monkeypatch):
    from app import news
    store, asked = rendered
    monkeypatch.setattr(news, "PRESS_LIST_MAX_AGE", 10_000)
    store["https://www.issuer.example/"] = "<nav><a href='https://www.issuer.example/en/press/'>Press releases</a></nav>"
    monkeypatch.setattr(news, "feed_items", lambda name, url: [])  # the press page is empty in its static HTML
    cfg = {"company_id": "c1", "site": "https://www.issuer.example/"}
    assert news.rendered_press(cfg, []) is None
    assert ("https://www.issuer.example/", "nav") in asked and (PRESS, "press") in asked
    store[PRESS] = PRESS_RENDERED
    assert news.rendered_press(cfg, []) == news.RENDERED_CHANNEL + PRESS


def test_rendered_channel_reads_nothing_when_the_flag_is_off(monkeypatch):
    from app import news
    monkeypatch.delenv("JSRENDER", raising=False)
    assert news.rendered_press({"company_id": "c1", "site": "https://www.issuer.example/"}, [PRESS]) is None
    assert news.rendered_items("c1", "X AG", news.RENDERED_CHANNEL + PRESS) == []


# ── consensus ────────────────────────────────────────────────────────────────

CONSENSUS_PAGE = "https://www.issuer.example/en/investors/share/consensus"
CONSENSUS_RENDERED = ("<html><body><p>Consensus as of: 2026-10-23</p><table>"
                      "<tr><td>KPI</td><td>FY 2026 E</td><td>FY 2027 E</td></tr>"
                      "<tr><td>Revenue</td><td>Consensus</td><td>100</td><td>110</td></tr>"
                      "<tr><td>Revenue</td><td>Highest</td><td>105</td><td>120</td></tr>"
                      "<tr><td>Revenue</td><td>Lowest</td><td>95</td><td>100</td></tr>"
                      "<tr><td>Revenue</td><td>Number of Estimates</td><td>9</td><td>8</td></tr></table></body></html>")


def test_consensus_page_filled_by_script_is_read_from_its_rendering(rendered):
    from app.consensus import discover as D
    store, asked = rendered
    assert D.rendered_candidate(CONSENSUS_PAGE, "c1") is None and asked == [(CONSENSUS_PAGE, "consensus")]
    store[CONSENSUS_PAGE] = CONSENSUS_RENDERED
    status, rec = D.rendered_candidate(CONSENSUS_PAGE, "c1")
    assert status == "found" and rec["format"] == "html" and rec["page_url"] == CONSENSUS_PAGE
    assert "rendered" in rec["notes"]


def test_consensus_rendering_unused_when_the_flag_is_off(monkeypatch):
    from app.consensus import discover as D
    monkeypatch.delenv("JSRENDER", raising=False)
    assert D.rendered_candidate(CONSENSUS_PAGE, "c1") is None


def test_sources_without_static_figures_are_ingested_only_with_the_flag():
    from app import consensus as C
    rows = [{"source_key": "LA", "name": "A", "status": "no_static_data", "page_url": CONSENSUS_PAGE, "format": "html"},
            {"source_key": "LB", "name": "B", "status": "no_static_data", "page_url": None},
            {"source_key": "LC", "name": "C", "status": "found", "page_url": "https://c.com/x", "format": "pdf"}]
    assert [s["name"] for s in C.merge_sources([], rows)] == ["C"]
    assert sorted(s["name"] for s in C.merge_sources([], rows, rendered=True)) == ["A", "C"]


def test_ingest_reads_the_rendered_page_when_the_static_one_has_no_figures(rendered, monkeypatch):
    from app import consensus as C
    from app.consensus import discover as D
    store, asked = rendered
    store[CONSENSUS_PAGE] = CONSENSUS_RENDERED
    monkeypatch.setattr(D, "fetch", lambda url, max_bytes=0: (b"<html><div id='app'></div></html>", "text/html", url))
    monkeypatch.setattr(C, "robots_allows", lambda url: True)
    out = C.ingest({"name": "X AG", "page_url": CONSENSUS_PAGE, "format": "html", "status": "no_static_data"}, dry_run=True)
    assert out["status"] == "parsed" and out["values"] >= 2 and out["url"] == CONSENSUS_PAGE
    assert (CONSENSUS_PAGE, "consensus") in asked
