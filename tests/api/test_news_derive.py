"""News search config derived from the database (app/news.py). Pure unit tests: no database, no network.

    .venv/bin/python -m pytest tests/api/test_news_derive.py -q
"""
from app.news import (GdeltState, build_name_index, derive_config, gdelt_query, match_confidence, own_feeds,
                      parse_links, reg_domain, short_name, split_legal_form, _gdelt_phrase)
import app.news as news


def _co(id_, name, lei=None, **kw):
    return {"id": id_, "slug": id_, "name": name, "legal_name": name, "lei": lei, **kw}


DB = [
    _co("siemens", "Siemens Aktiengesellschaft", "W38RGI023J3WT1HWRP32"),
    _co("siemens-energy", "Siemens Energy AG", "5299005CHB6JGS7JE738"),
    _co("siemens-healthineers", "Siemens Healthineers AG", "529900QBVWXMWANH7H45"),
    _co("merck", "MERCK Kommanditgesellschaft auf Aktien", "529900OAREIOJV2Y2P88"),
    _co("merck-de", "Merck AG", "549300LZO5S6CKIEQ567"),  # a different company that also shortens to "Merck"
    _co("bmw", "Bayerische Motoren Werke Aktiengesellschaft", "YEH5ZCD6E441RHVHD759"),
    _co("rwe", "RWE Aktiengesellschaft", "529900GB7KCA94ACC940"),
    _co("enel", "ENEL - SPA", "WOCMU6HCI0OJWNPRZS33"),
    _co("munich-re", "Münchener Rückversicherungs-Gesellschaft Aktiengesellschaft in München", "529900MUF4C20K50JS49"),
    _co("db", "DEUTSCHE BANK AKTIENGESELLSCHAFT", "7LTWFZYICNSX8D621K86"),
    _co("db-dup", "DEUTSCHE BANK AKTIENGESELLSCHAFT"),  # duplicate row without LEI: not a different company
    _co("fresenius", "Fresenius SE & Co. KGaA"),
    _co("fmc", "Fresenius Medical Care AG"),
]
IDX = build_name_index(DB)
BY = {c["id"]: c for c in DB}


def cfg(id_, **kw):
    return derive_config({**BY[id_], **kw}, IDX)


def test_legal_forms_stripped():
    assert split_legal_form("Bayerische Motoren Werke Aktiengesellschaft") == ("Bayerische Motoren Werke", "AG")
    assert short_name("Fresenius SE & Co. KGaA") == "Fresenius"
    assert short_name("MERCK Kommanditgesellschaft auf Aktien") == "Merck"
    assert short_name("ENEL - SPA") == "ENEL"
    assert short_name("COMMERZBANK Aktiengesellschaft") == "Commerzbank"
    assert short_name("Münchener Rückversicherungs-Gesellschaft Aktiengesellschaft in München") == \
        "Münchener Rückversicherungs-Gesellschaft"
    assert short_name("Merck & Co., Inc.") == "Merck & Co."
    assert short_name("3M CO") == "3M"
    assert short_name("SA") == "SA"  # nothing left: name unchanged


def test_ticker_spelling_initials_becomes_alias():
    c = cfg("bmw", tickers=["BMW", "BMW3"])
    assert "BMW" in c["aliases"] and "Bayerische Motoren Werke" in c["aliases"]
    assert c["phrases"][:2] == ["Bayerische Motoren Werke", "BMW AG"]
    assert gdelt_query(c["phrases"][:2], [], themed=False) == '("Bayerische Motoren Werke" OR "BMW AG")'
    assert match_confidence("bmw", "BMW recalls 100,000 cars", c) >= 0.6
    # a ticker that is not the initials stays a ticker (0.7, case-sensitive), not an alias
    c2 = cfg("rwe", tickers=["RWEX"])
    assert "RWEX" not in c2["aliases"]


def test_index_name_first_and_short_phrase_falls_back_to_legal_form():
    c = cfg("munich-re", listed_name="Munich Re")
    assert c["phrases"][0] == "Munich Re"
    r = cfg("rwe")
    assert "RWE" not in r["phrases"] and r["phrases"][0] == "RWE AG"  # GDELT: "phrase too short"
    assert match_confidence("rwe", "RWE raises outlook", r) >= 0.6  # headline alias is still the short name


def test_gdelt_phrase_drops_lone_operators():
    assert _gdelt_phrase("ENEL - SPA") == "ENEL SPA"
    assert cfg("enel")["phrases"][0] == "ENEL"
    assert _gdelt_phrase("Mercedes-Benz Group") == "Mercedes-Benz Group"


def test_siblings_from_database():
    c = cfg("siemens", listed_name="Siemens")
    assert c["siblings"] == ["siemens energy", "siemens healthineers"]
    assert match_confidence("siemens", "Siemens Energy wins grid order", c) < 0.6
    assert match_confidence("siemens", "Siemens Healthineers profit jumps", c) < 0.6
    assert match_confidence("siemens", "Siemens lifts guidance", c) >= 0.8
    assert match_confidence("siemens", "Siemens and Siemens Energy sign deal", c) >= 0.8
    q = gdelt_query("Siemens", c["siblings"], themed=False)
    assert q == '"Siemens" -"siemens energy" -"siemens healthineers"'
    # the sibling's own config has no siblings and keeps its full name
    e = cfg("siemens-energy")
    assert e["siblings"] == [] and "Siemens Energy" in e["aliases"]
    assert cfg("fresenius")["siblings"] == ["fresenius medical care"]


def test_ambiguous_short_name_needs_legal_form():
    c = cfg("merck", listed_name="Merck")
    assert "Merck" in c["ambiguous"] and "Merck KGaA" in c["aliases"]
    assert c["phrases"][0] == "Merck KGaA"
    assert match_confidence("merck", "Merck raises forecast", c) < 0.6
    assert match_confidence("merck", "Merck KGaA raises forecast", c) >= 0.8


def test_duplicate_rows_are_not_ambiguous():
    c = cfg("db")
    assert c["ambiguous"] == [] and c["phrases"][0] == "Deutsche Bank"


def test_override_adds_and_excludes():
    c = derive_config({**BY["siemens"], "listed_name": "Siemens"}, IDX,
                      {"query_name": "Siemens AG", "exclude": ["Mobility Ltd"], "site": "https://www.siemens.com"})
    assert c["phrases"][0] == "Siemens AG" and c["site"] == "https://www.siemens.com"
    assert match_confidence("siemens", "Siemens Mobility Ltd wins tender", c) < 0.6


def test_all_caps_headline_does_not_match_tickers():
    c = {"aliases": ["Continental"], "tickers": ["CON"]}
    assert match_confidence("x", "CON shares rise after results", c) >= 0.6
    assert match_confidence("x", "PRO AND CON OF THE BUDGET", c) < 0.6


def test_reg_domain_and_own_feeds():
    assert reg_domain("www.siemens.com.mx") == "siemens.com.mx"
    assert reg_domain("group.mercedes-benz.com") == "mercedes-benz.com"
    feeds = ["https://press.example.com/rss.xml", "https://feeds.other.org/x.rss"]
    assert own_feeds(feeds, {"www.example.com"}) == ["https://press.example.com/rss.xml"]


def test_parse_links_finds_feeds_and_press_pages():
    html = """<html><head><link rel="alternate" type="application/rss+xml" href="/en/press.rss"></head><body>
      <a href="/en/newsroom/">Newsroom</a> <a href="https://other.com/press">Press</a>
      <a href="/en/about">About us</a> <a href="/feeds/all">RSS</a>
      <a href="/de/impressum">Impressum</a> <a href="/products/pressure-sensors">Pressure sensors</a></body></html>"""
    feeds, press = parse_links(html, "https://www.example.com/en/")
    assert feeds == ["https://www.example.com/en/press.rss", "https://www.example.com/feeds/all"]
    assert press == ["https://www.example.com/en/newsroom/"]


class _Resp:
    def __init__(self, text, status=200):
        self.text, self.status_code = text, status


def test_gdelt_backoff_then_budget(monkeypatch):
    calls, sleeps = [], []
    answers = iter(["Please limit requests to one every 5 seconds", '{"articles": []}', '{"articles": []}'])
    monkeypatch.setattr(news.client, "get", lambda url, params: calls.append(params["query"]) or _Resp(next(answers)))
    monkeypatch.setattr(news.time, "sleep", lambda s: sleeps.append(s))
    st = GdeltState(budget=3)
    status, arts = news.gdelt_get(st, '"Siemens"', 30)
    assert status == "ok" and arts == [] and len(calls) == 2
    assert any(s >= news.GDELT_DELAY * 2 for s in sleeps)  # backed off longer than the normal spacing
    assert news.gdelt_get(st, '"Siemens"', 30)[0] == "ok"
    assert news.gdelt_get(st, '"Siemens"', 30) == ("budget", [])


def test_gdelt_too_short_tries_next_phrase(monkeypatch):
    seen = []

    def fake(url, params):
        seen.append(params["query"])
        if '"RWE"' in params["query"]:  # alone or OR-ed with "RWE AG"
            return _Resp("The specified phrase is too short.")
        return _Resp('{"articles": [{"url": "https://n.example/a", "title": "RWE AG lifts outlook", '
                     '"seendate": "20261130T101500Z", "domain": "n.example", "language": "English"}]}')
    monkeypatch.setattr(news.client, "get", fake)
    monkeypatch.setattr(news.time, "sleep", lambda s: None)
    status, phrase, items = news.gdelt_items(GdeltState(), {"phrases": ["RWE", "RWE AG"], "siblings": []})
    assert status == "ok" and phrase == "RWE AG" and items[0]["title"] == "RWE AG lifts outlook"
    assert seen[0].startswith('("RWE" OR "RWE AG")')  # one OR query first, then the phrases one by one
