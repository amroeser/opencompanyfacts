"""Trend radar early signals: matching by meaning, arXiv and feed parsing, the hype-phase rule, and the API routes."""
import math
from datetime import date

import numpy as np
from fastapi.testclient import TestClient

from app.main import app

from app.trends.signals import (MIN_HITS, SAMPLE, assign, floors_of, headline_text, in_sample, metrics, month_add,
                                panel_sources, paper_text, phase_of, quantile, topic_key, thresholds, window_start)
from app.trends.sources.arxiv import month_of, parse_records
from app.trends.sources.media import parse, teaser_of

client = TestClient(app)


def test_texts_go_to_the_nearest_topic_when_close_enough():
    cent = np.array([[1, 0, 0], [0, 1, 0]], dtype=np.float32)
    floors = np.array([0.8, 0.5], dtype=np.float32)
    v = np.array([[0.9, 0.1, 0.42], [0.7, 0.71, 0.0], [0.6, 0.0, 0.8], [np.nan] * 3], dtype=np.float32)
    v[:3] /= np.linalg.norm(v[:3], axis=1, keepdims=True)
    a, sim = assign(v, cent, floors)
    assert a.tolist() == [0, 1, -1, -1]          # third: nearest is topic 0 but below its floor; fourth: not embedded
    assert abs(sim[0] - v[0, 0]) < 1e-6


def test_source_floors_keep_each_topics_strictness_but_move_to_the_source():
    from app.trends.signals import source_floors
    cent = np.eye(3, dtype=np.float32)
    rng = np.random.default_rng(0)
    v = rng.normal(size=(500, 3)).astype(np.float32)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    f = source_floors(v, cent, np.array([0.8, 0.9, 0.85], dtype=np.float32))
    assert np.allclose(f[1] - f[0], 0.1) and f[2] == np.quantile((v @ cent.T).max(axis=1), 0.9).astype(np.float32)


def test_floors_are_each_topics_own_bound():
    assert np.allclose(floors_of([[0.6, 0.7], [], [0.5]]), [0.6, 0.55, 0.5])


def test_sample_and_texts():
    ids = [f"2403.{i:05d}" for i in range(4000)]
    share = sum(map(in_sample, ids)) / len(ids)
    assert abs(share - 1 / SAMPLE) < 0.03 and in_sample(ids[0]) == in_sample(ids[0])
    assert paper_text("On X", "We study X. Then Y follows.") == "On X. We study X."
    assert headline_text("A", None) == "A" and headline_text("A", "b") == "A. b"
    assert topic_key({"signature": "abc", "label": "L"}) == "abc" and topic_key({"signature": None, "label": "Big  AI"}) == "label:big ai"


def test_months():
    assert window_start(date(2026, 12, 5)) == date(2023, 12, 1)
    assert month_add(date(2026, 1, 1), -1) == date(2025, 12, 1)
    assert month_of("2403.01234") == date(2024, 3, 1) and month_of("hep-th/0601001") is None and month_of("2413.00001") is None


def test_oai_records_and_resumption():
    xml = b"""<?xml version="1.0"?><OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/"><ListRecords>
      <record><header><identifier>oai:arXiv.org:2403.01234</identifier></header><metadata>
        <arXiv xmlns="http://arxiv.org/OAI/arXiv/"><id>2403.01234</id><title>On  generative
        AI</title><abstract> We study it. </abstract></arXiv></metadata></record>
      <record><header status="deleted"><identifier>oai:arXiv.org:2403.09999</identifier></header></record>
      <resumptionToken cursor="0">tok123</resumptionToken></ListRecords></OAI-PMH>"""
    recs, tok = parse_records(xml)
    assert recs == [{"id": "2403.01234", "title": "On generative AI", "abstract": "We study it."}] and tok == "tok123"
    empty = b"""<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/"><error code="noRecordsMatch">none</error></OAI-PMH>"""
    assert parse_records(empty) == ([], None)


def test_feed_keeps_headline_and_teaser_never_the_body():
    rss = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>X</title>
      <item><title>Chips &amp; tariffs</title><link>https://ex.com/a</link><pubDate>Fri, 04 Dec 2026 10:00:00 +0000</pubDate>
        <description>&lt;p&gt;Short teaser.&lt;/p&gt; The post Chips appeared first on X.</description></item>
      <item><title>Long</title><link>https://ex.com/b</link><pubDate>Fri, 04 Dec 2026 11:00:00 +0000</pubDate>
        <description>""" + b"word " * 400 + b"""</description></item>
      <item><title>No date</title><link>https://ex.com/c</link></item></channel></rss>"""
    items = parse(rss, {"key": "x", "name": "X", "language": "en"})
    assert [i["title"] for i in items] == ["Chips & tariffs", "Long"]
    assert items[0]["teaser"] == "Short teaser." and items[1]["teaser"] is None
    assert teaser_of("a " * 200) is not None and len(teaser_of("abc " * 200)) <= 300


def _months(last, values):
    """{month: value} for the months ending at `last`, oldest first."""
    return {month_add(last, -(len(values) - 1 - i)): v for i, v in enumerate(values)}


LAST = date(2026, 11, 1)
TOTAL = _months(LAST, [1000] * 36)
MEDIA_TOTAL = _months(LAST, [200] * 36)


def _report(breadth, change, risk=(0.1, 0.1)):
    return [{"year": 2024, "companies": 10, "base": 100, "panel": 90, "gained": 1, "lost": 1, "risk_share": risk[0]},
            {"year": 2025, "companies": int(breadth * 100), "base": 100, "panel": 100, "gained": max(0, int(change * 100)),
             "lost": max(0, -int(change * 100)), "risk_share": risk[1]}]


def _flat_theme(i):
    """Background themes: flat research and media, middling breadth, neutral tone."""
    r = _months(LAST, [5 + i % 3] * 36)
    m = _months(LAST, [3] * 36)
    return metrics(r, TOTAL, m, MEDIA_TOTAL, {k: 0.0 for k in m}, _report(0.2 + 0.01 * (i % 20), 0.0), LAST)


def test_phase_trigger_when_research_rises_alone():
    rising = metrics(_months(LAST, [2] * 24 + [30] * 12), TOTAL, _months(LAST, [3] * 36), MEDIA_TOTAL, {}, _report(0.05, 0.0), LAST)
    background = [_flat_theme(i) for i in range(30)]
    th = thresholds(background + [rising])
    p = phase_of(rising, th)
    assert p["phase"] == "trigger", p
    assert all(c["holds"] for c in p["reasons"]) and all("value" in c and "threshold" in c for c in p["reasons"])
    assert rising["research_growth"] > math.log(10)


def test_phase_peak_and_slope_and_plateau():
    background = [_flat_theme(i) for i in range(30)]
    m = _months(LAST, [2] * 30 + [40] * 6)
    peak = metrics(_months(LAST, [5] * 36), TOTAL, m, MEDIA_TOTAL, {k: 0.8 * v for k, v in m.items()}, _report(0.05, 0.0), LAST)
    slope = metrics(_months(LAST, [5] * 36), TOTAL, _months(LAST, [3] * 36), MEDIA_TOTAL, {}, _report(0.4, 0.2), LAST)
    plateau = metrics(_months(LAST, [5] * 36), TOTAL, _months(LAST, [3] * 36), MEDIA_TOTAL, {}, _report(0.9, 0.0), LAST)
    th = thresholds(background + [peak, slope, plateau])
    assert phase_of(peak, th)["phase"] == "peak"
    assert phase_of(slope, th)["phase"] == "slope"
    assert phase_of(plateau, th)["phase"] == "plateau"


def test_phase_trough_after_a_media_peak():
    background = [_flat_theme(i) for i in range(30)]
    m = _months(LAST, [3] * 18 + [40] * 6 + [4] * 12)
    tone = {k: (0.6 if v == 40 else -0.5) * v for k, v in m.items()}
    trough = metrics(_months(LAST, [5] * 36), TOTAL, m, MEDIA_TOTAL, tone, _report(0.3, 0.0, risk=(0.1, 0.5)), LAST)
    th = thresholds(background + [trough])
    p = phase_of(trough, th)
    assert p["phase"] == "trough", p
    assert trough["media_peak_age"] >= 12 and trough["media_vs_peak"] < 0.2


def test_phase_unknown_when_thin():
    thin = metrics(_months(LAST, [0] * 36), TOTAL, {}, MEDIA_TOTAL, {}, _report(0.1, 0.0), LAST)
    p = phase_of(thin, thresholds([_flat_theme(i) for i in range(10)]))
    assert p["phase"] == "unknown" and "Too little data" in p["reasons"][0]["text"]
    assert thin["research_n"] < MIN_HITS


def test_media_panel_is_the_feeds_covering_the_window():
    since, last = date(2023, 12, 1), date(2026, 11, 1)
    every = {month_add(since, i) for i in range(36)}
    seen = {"techcrunch": every, "heise": {date(2026, 11, 1)}, "zdnet": {date(2022, 12, 1), date(2026, 11, 1)}}
    assert panel_sources(seen, since, last) == {"techcrunch"}


def test_quantile():
    assert quantile([1, 2, 3, 4, 5], 0.5) == 3 and quantile([0, 10], 0.25) == 2.5


def test_api_phases_and_signals():
    r = client.get("/v1/trends/signals/phases")
    assert r.status_code == 200
    body = r.json()
    assert body["phases"] == ["trigger", "peak", "trough", "slope", "plateau"] and "method" in body
    assert client.get("/v1/trends/999999999/signals").status_code == 404
    if body["themes"]:
        t = body["themes"][0]
        s = client.get(f"/v1/trends/{t['id']}/signals")
        assert s.status_code == 200
        j = s.json()
        assert len(j["series"]) == 37 and j["series"][-1]["partial"] is True
        assert j["phase"]["name"] == t["phase"] and {"papers", "headlines"} <= set(j["evidence"])
    if body["megatrends"]:
        g = client.get(f"/v1/trends/megatrends/{body['megatrends'][0]['id']}/signals")
        assert g.status_code == 200 and len(g.json()["series"]) == 37


def test_research_months_count_only_once_the_harvest_caught_up():
    from app.trends.signals import _complete_research_months
    totals = {date(2023, 12, 1): 10, date(2026, 11, 1): 20, date(2026, 12, 1): 5}
    assert _complete_research_months(totals, date(2024, 2, 1), date(2026, 12, 5)) == {}
    assert _complete_research_months(totals, date(2026, 12, 5), date(2026, 12, 5)) == {date(2023, 12, 1): 10, date(2026, 11, 1): 20}


def test_phase_reads_the_last_full_year_not_one_still_being_reported():
    rows = [{"year": 2024, "companies": 100, "base": 500, "panel": 500, "gained": 20, "lost": 10, "risk_share": 0.5},
            {"year": 2025, "companies": 140, "base": 520, "panel": 520, "gained": 52, "lost": 0, "risk_share": 0.6},
            {"year": 2026, "companies": 40, "base": 90, "panel": 90, "gained": 30, "lost": 0, "risk_share": 0.9}]
    m = metrics({}, {}, {}, {}, {}, rows, date(2026, 11, 1))
    assert m["report_year"] == 2025 and m["report_change"] == 0.1
    assert abs(m["risk_change"] - 0.1) < 1e-9
