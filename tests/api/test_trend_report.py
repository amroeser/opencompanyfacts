"""The industry trend report (app.report_pdf.trends): selection of topics, fixed sentence frames in German and English, and
the whole page made from a synthetic model (no database). The API part checks the request rules."""
from __future__ import annotations

import re

from fastapi.testclient import TestClient

from app.main import app
from app.report_pdf import audit
from app.report_pdf import trends as TR
from app.report_pdf.lang import language

FID = "00000000-0000-0000-0000-000000000001"


def topic(i: int, label: str, before: int, now: int, gained: int, lost: int, q: float | None = 0.001, expected: float = 0.0, panel: int = 100,
          lens: str = "business", **kw) -> dict:
    return {"id": i, "label": label, "phrases": [label, f"{label} risk"], "lens": lens, "companies": now + 5, "base": panel + 20, "panel": panel,
            "panel_before": before, "panel_now": now, "gained": gained, "lost": lost, "expected": expected, "q_value": q, **kw}


def rows() -> list[dict]:
    return [topic(1, "tariffs", 20, 40, 22, 2, name_en="US tariffs", name_de="US-Zölle", summary_en="Companies describe the cost of new US tariffs.",
                  summary_de="Unternehmen beschreiben die Kosten neuer US-Zölle.", named_by="model"),
            topic(2, "generative AI", 10, 18, 9, 1),
            topic(3, "ESRS", 30, 45, 16, 1, lens="reporting"),
            topic(4, "energy prices", 50, 35, 2, 17),
            topic(5, "inflation", 40, 42, 4, 2, q=0.6),                        # not significant
            topic(6, "steady", 30, 29, 8, 9, q=0.01, expected=-12.0)]          # rises against a fall expected


def model() -> dict:
    rising, fading = TR.classify(rows(), 0.05, 3)
    series = [{"year": 2023, "companies": 10, "base": 90, "panel": 80, "panel_before": 8, "panel_now": 12},
              {"year": 2024, "companies": 25, "base": 100, "panel": 90, "panel_before": 15, "panel_now": 22},
              {"year": 2025, "companies": 45, "base": 120, "panel": 100, "panel_before": 20, "panel_now": 40}]
    quote = {"company_id": "c1", "name": "Alpha AG", "filing_id": FID, "page": 12, "at": 345, "phrase": None, "closeness": 0.9,
             "snippet": "We expect the new US tariffs to weigh on our margins in North America in the coming year."}
    quote2 = {**quote, "company_id": "c2", "name": "Beta SE", "page": None, "snippet": "Die neuen US-Zölle belasten unsere Margen in Nordamerika im kommenden Jahr deutlich."}
    big = {"n": 6, "named": 4, "absent": [{"name": "Gamma plc"}, {"name": "Delta AG"}], "present": [{"name": "Alpha AG"}]}
    return {"scope": "IN", "scope_name": "Industrials", "level": "sector", "year": 2025, "base_year": 2022, "panel": 100, "base": 120, "tested": 6,
            "rising": rising, "fading": fading, "watch": TR.watch_list(rows(), rising, 3), "alpha": 0.05, "min_net": 3, "min_panel": 8,
            "date": "2026-12-05", "computed_at": "2026-12-04", "web": "https://example.org",
            "details": {1: {"series": series, "quotes": [quote, quote2], "leaders": [], "first": [{"name": "Alpha AG"}], "first_n": 3, "largest": big}},
            "signals": {1: {"phase": "peak", "research_n": 40, "media_n": 25, "min_hits": 10}},
            "elsewhere": {1: [{"scope": "CE", "name": "Consumer Essentials", "panel": 20, "gained": 6, "lost": 1}]},
            "megatrends": TR.rank_megatrends([{"id": 1, "label": "trade", "phrases": ["trade"], "members": [1, 2, 9], "size": 3}], {t["id"]: t for t in rising}),
            "largest": [{"name": n, "mcap": 1e9, "names": [1] if n != "Gamma plc" else []} for n in ("Alpha AG", "Beta SE", "Gamma plc", "Delta AG", "Epsilon AG")],
            "detail_ids": [t["id"] for t in rising], "filings": {FID: {"title": "Alpha AG: Annual report 2025", "released": "2026-03-01", "url": "https://example.org/ar.pdf"}}}


def test_classify_needs_significance_and_the_net_beyond_the_expectation():
    rising, fading = TR.classify(rows(), 0.05, 3)
    assert [t["label"] for t in rising] == ["tariffs", "ESRS", "generative AI", "steady"]     # largest net change of the same companies first
    assert [t["label"] for t in fading] == ["energy prices"]
    assert "inflation" not in {t["label"] for t in rising}
    assert [t["label"] for t in TR.by_lens(rising, "reporting")] == ["ESRS"]
    assert [t["label"] for t in TR.watch_list(rows(), rising, 3)] == []                    # inflation: +2 only, below the minimum


def test_shares_use_the_same_companies():
    t = rows()[0]
    assert TR.share_now(t) == 0.4 and TR.share_before(t) == 0.2 and TR.net(t) == 0.2
    assert TR.share_before({**t, "panel_before": None}) is None
    assert TR.share_now({**t, "panel_now": None}) == 45 / 120          # without panel counts: among all reports


def test_numbers_follow_the_language():
    with language("de"):
        assert TR.pc(0.334) == "33 %" and TR.pts(0.25) == "+25 Prozentpunkte" and TR.short_pts(0.05) == "+5,0"
        assert TR.listing(["A", "B", "C"]) == "A, B und C" and TR.companies(1) == "1 Unternehmen"
    with language("en"):
        assert TR.pc(0.334) == "33%" and TR.pts(-0.05) == "−5.0 pts" and TR.listing(["A", "B"]) == "A and B"
        assert TR.companies(1) == "1 company" and TR.companies(3) == "3 companies"


def test_change_sentences_name_before_now_and_the_expectation():
    t = rows()[0]
    with language("en"):
        s = " ".join(TR.change_sentences({**t, "q_value": 0.0005, "base_year": 2022}, 2025))
        assert "Of the 100 companies with an annual report for both 2022 and 2025, 40 (40%) name the topic in 2025, against 20 (20%) in 2022." in s
        assert "22 companies took it up, 2 dropped it." in s
        assert "no net change would have been expected; it was +20." in s
        assert "can hardly be explained by chance" in s
    with language("de"):
        s = " ".join(TR.change_sentences({**t, "expected": -4.2, "q_value": 0.03}, 2025))
        assert "wären netto etwa −4 zu erwarten gewesen, tatsächlich waren es +20." in s
        assert "nicht mit großem Abstand (Falscherkennungsrate 3,0 %)" in s.replace(" ", " ")


def test_certainty_words():
    with language("en"):
        assert "below 0.1%" in TR.certainty(0.0002)
        assert "very unlikely" in TR.certainty(0.004)
        assert "fall" in TR.certainty(0.02, up=False)
        assert TR.certainty(None) == ""
        assert TR.change_sentences(rows()[5], 2025)[-1].startswith("That it holds up against the expected fall is statistically significant")
        assert TR.certainty(0.02, up=False, held=True).startswith("That it falls short of the expected rise")


def test_series_points_start_with_the_year_before_and_skip_thin_years():
    s = [{"year": 2022, "panel": 5, "panel_before": 1, "panel_now": 2}, {"year": 2023, "panel": 10, "panel_before": 2, "panel_now": 4},
         {"year": 2024, "panel": 20, "panel_before": 5, "panel_now": 10}]
    assert TR.series_points(s, 8) == [("2022", 0.2), ("2023", 0.4), ("2024", 0.5)]


def test_quotes_are_sentences_from_different_companies_in_the_reports_language_first():
    good = "We expect the new US tariffs to weigh on our margins in North America next year."
    rows_ = [{"company_id": "a", "snippet": good, "closeness": 0.5},
             {"company_id": "a", "snippet": good + " Again.", "closeness": 0.9},
             {"company_id": "b", "snippet": "Umsatz 2025 2024 Veränderung 12,3 11,0 Prozent und weitere Angaben in Mio. EUR", "closeness": 0.99},
             {"company_id": "c", "snippet": "Die neuen US-Zölle belasten die Margen unseres Geschäfts in Nordamerika deutlich.", "closeness": 0.4},
             {"company_id": "d", "snippet": "Tariffs", "closeness": 1.0}]
    q = TR.choose_quotes(rows_, 3, foreign=lambda s: " the " in s)
    assert [r["company_id"] for r in q] == ["c", "a"]                          # table row and heading out; German first; one per company
    assert q[1]["closeness"] == 0.9


def test_quote_text_marks_a_cut():
    assert TR.quote_text("and the margins fell sharply in the second half of the year") == "… and the margins fell sharply in the second half of the year …"
    assert TR.quote_text("Margins fell sharply.") == "Margins fell sharply."


def test_leaders_and_largest_companies():
    sub = [{"scope": "IN.EQ", "panel": 20, "gained": 8, "lost": 0}, {"scope": "IN.TR", "panel": 10, "gained": 2, "lost": 0},
           {"scope": "IN.XX", "panel": 4, "gained": 4, "lost": 0}, {"scope": "IN.YY", "panel": 30, "gained": 1, "lost": 3}]
    assert [s["scope"] for s in TR.leaders(sub, 8)] == ["IN.EQ", "IN.TR"]
    assert [c["name"] for c in TR.by_size([{"name": "B", "mcap": None}, {"name": "A", "mcap": 5.0}, {"name": "C", "mcap": 9.0}])] == ["C", "A", "B"]
    with language("en"):
        big = {"n": 6, "named": 4, "absent": [{"name": "Gamma plc"}, {"name": "Delta AG"}], "present": []}
        assert TR.largest_sentence(big) == "Of the 6 largest companies of the comparison by market value, 4 name it; it is not named by Gamma plc and Delta AG."
        assert TR.largest_sentence({**big, "named": 1, "present": [{"name": "Alpha AG"}]}).endswith("only 1 names it: Alpha AG.")
        assert TR.largest_sentence({**big, "named": 6}).startswith("All 6")
        assert TR.largest_sentence({**big, "named": 0}).startswith("Not one of the 6")


def test_megatrends_rank_by_rising_members():
    rising, _ = TR.classify(rows(), 0.05, 3)
    up = {t["id"]: t for t in rising}
    m = TR.rank_megatrends([{"id": 1, "label": "a", "members": [2]}, {"id": 2, "label": "b", "members": [1, 3]}, {"id": 3, "label": "c", "members": [5]}], up)
    assert [x["label"] for x in m] == ["b", "a"] and len(m[0]["rising"]) == 2


def test_summary_states_the_strongest_findings():
    m = model()
    with language("en"):
        s = " ".join(TR.summary_sentences(m))
        assert "The comparison covers the 100 companies in the sector Industrials with an annual report for both 2022 and 2025." in s
        assert "3 business topics are named significantly more often in 2025, plus 1 reporting and regulation topic; 1 is named less often." in s
        assert "The strongest rise is “US tariffs”: it stands in 40% of the reports, against 20% in 2022 (22 took it up, 2 dropped it)." in s
        assert "The clearest fall is “energy prices”: from 50% to 35% of the reports." in s
        assert "1 of the 4 rising topics also rises significantly in other sectors" in s
    with language("de"):
        s = " ".join(TR.summary_sentences(m))
        assert "Am stärksten steigt „US tariffs“" in s


def test_nothing_rises():
    m = {**model(), "rising": [], "fading": [], "watch": [topic(5, "inflation", 40, 46, 8, 2, q=0.3)]}
    with language("en"):
        s = TR.summary_sentences(m)
        assert s[0].startswith("Among the 100 companies in the sector Industrials with an annual report for both 2022 and 2025, no topic")
        assert "“inflation” (+6.0 pts)" in s[1]


def test_whole_report_reads_cleanly_in_both_languages():
    for lang in ("de", "en"):
        with language(lang):
            html, info = TR.render(model())
        found = audit.check(html, {}, lang)
        assert not audit.hard(found), found
        bad = [f for f in found if f["key"] in ("placeholder", "raw_code", "markdown", "empty_paren", "number_format", "lang_mix", "empty_section", "double_word")]
        assert not bad, bad
        text = re.sub(r"<[^>]+>", " ", html)
        assert "None" not in text and "{" not in re.sub(r"<style>.*?</style>", "", html, flags=re.S).split("<body>")[1]
        assert "example.org/filings/" + FID + "?at=345" in html                  # the quote links to its passage
        assert ("Alpha AG: Annual report 2025" in html) and ("p. 12" in html or "S. 12" in html)
        assert info["pages"] >= 12
        assert ("peak of expectations" if lang == "en" else "Gipfel der Erwartungen") in html
        assert ("AI text" if lang == "en" else "KI-Text") in html


def test_empty_chapters_are_left_out():
    m = {**model(), "fading": [], "elsewhere": {}, "signals": {}, "megatrends": [], "watch": []}
    with language("en"):
        html, _ = TR.render(m)
    for head in ("Named less often", "Other industries", "Early signals", "Megatrends", "Below the threshold"):
        assert f"<h1>{head}</h1>" not in html and f"<h2>{head}</h2>" not in html


client = TestClient(app)


def test_api_checks_the_scope_and_queues(monkeypatch):
    assert client.post("/v1/trends/report-pdf", json={"scope": "all; drop"}).status_code == 422
    assert client.post("/v1/trends/report-pdf", json={"scope": "all", "language": "fr"}).status_code == 422
    assert client.post("/v1/trends/report-pdf", json={"scope": "ZZ.ZZ"}).status_code == 404
    from app.report_pdf import jobs
    seen = {}
    monkeypatch.setattr(jobs, "create_trends", lambda conn, scope, opt: seen.update(scope=scope, **opt) or "00000000-0000-0000-0000-00000000abcd")
    monkeypatch.setattr("app.report_pdf.trends.latest_year", lambda conn, scope: 2025)
    from app.db import connect
    with connect() as conn:
        has = conn.execute("select 1 from trend_stats where scope = 'all' and year = 2025 and panel >= 8 limit 1").fetchone()
    r = client.post("/v1/trends/report-pdf", json={"scope": "all", "language": "en"})
    if has:
        assert r.status_code == 202 and r.json()["year"] == 2025
        assert seen == {"scope": "all", "year": 2025, "language": "en"}
    else:
        assert r.status_code == 404


def test_series_points_mark_a_year_still_being_reported():
    s = [{"year": 2024, "panel": 500, "panel_now": 100, "panel_before": 90},
         {"year": 2025, "panel": 520, "panel_now": 140},
         {"year": 2026, "panel": 90, "panel_now": 38}]
    from app.report_pdf.lang import language
    with language("en"):
        assert [p[0] for p in TR.series_points(s, 8)] == ["2023", "2024", "2025", "2026 so far"]


def test_a_topic_profile_is_the_one_topic_without_the_report_around_it():
    m = model()
    m["theme"] = {**m["rising"][0], "rising": True, "fading": False}
    with language("de"):
        html, info = TR.render(m)
    assert "Themensteckbrief" in html and f"seit {m['base_year']} signifikant" in html
    assert "Inhalt" not in html and "Auf einen Blick" not in html     # no contents, no overview chapters
    assert info["pages"] <= 6
