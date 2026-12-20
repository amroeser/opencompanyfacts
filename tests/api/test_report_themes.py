"""Industry themes in the PDF report (app.report_pdf.themes): fixed sentence frames from the trend counts, German and English."""
from __future__ import annotations

from app.report_pdf import audit
from app.report_pdf import html as H
from app.report_pdf import themes as TH
from app.report_pdf.lang import language
from tests.api.test_report_pdf import model

FID = "00000000-0000-0000-0000-000000000001"


def rising(i: int, label: str, companies: int, gained: int, lost: int = 0, panel: int = 40, base: int = 50, risk: float | None = 0.2) -> dict:
    return {"id": i, "label": label, "companies": companies, "base": base, "gained": gained, "lost": lost, "panel": panel, "risk_share": risk}


def passage(section: str = "mdna", passages: int = 3, page: int | None = 42) -> dict:
    return {"filing_id": FID, "page": page, "at": 1234, "phrase": "künstliche Intelligenz", "section": section,
            "snippet": "Wir setzen künstliche Intelligenz in allen Produkten ein.", "passages": passages}


def data() -> dict:
    rows = [rising(1, "künstliche Intelligenz", 30, 8), rising(2, "cyber security", 20, 12, 2), rising(3, "Zölle", 15, 6, 1, risk=0.7)]
    return TH.split(rows, {1: passage(), 3: passage("risk_factors", 1, 7)}, 2025, "IN", "Industrials")


def test_split_orders_by_rise_and_keeps_the_passage():
    t = data()
    assert [r["label"] for r in t["named"]] == ["künstliche Intelligenz", "Zölle"]      # 8/40 before 5/40
    assert [r["label"] for r in t["not_named"]] == ["cyber security"]
    assert t["named"][0]["passage"]["page"] == 42 and t["not_named"][0]["passage"] is None
    assert t["not_named"][0]["change"] == 10 / 40


def test_points_follow_the_language():
    with language("en"):
        assert TH.points(0.25) == "+25 pts" and TH.points(0.05) == "+5.0 pts" and TH.points(None) == ""
    with language("de"):
        assert TH.points(0.25) == "+25 Prozentpunkte" and TH.points(0.05) == "+5,0 Prozentpunkte"


def test_peers_do_not_count_the_company_itself():
    t = data()
    with language("en"):
        assert TH.peers(t["not_named"][0], "IN", False) == "named by 20 of 49 sector peers, +25 pts on the year before"
        assert TH.peers(t["named"][0], "IN", True) == "also named by 29 of 49 sector peers, +20 pts on the year before"
        assert TH.peers(t["not_named"][0], "all", False).startswith("named by 20 of 49 other companies")
    with language("de"):
        assert TH.peers(t["not_named"][0], "IN", False) == "von 20 der 49 Vergleichsunternehmen der Branche genannt, +25 Prozentpunkte gegenüber dem Vorjahr"


def test_risk_section_is_flagged():
    t = data()
    ai, tariffs = t["named"]
    assert TH.risk_note(ai) == ""
    with language("en"):
        assert TH.risk_note(tariffs) == "The company names it only in its risk section. Across the sector, 70% of the passages naming it stand in risk sections."
        assert "3 passages in all" in TH.risk_note({**tariffs, "passage": passage("risk_factors", 3)})
        assert "Across all companies, 70%" in TH.risk_note(tariffs, "all")
    with language("de"):
        assert TH.risk_note(tariffs).startswith("Das Unternehmen nennt es nur im Risikobericht. In der Branche stehen 70 %")


def test_snippet_loses_markdown():
    assert TH.plain("**Our Actions and Targets** | x\n## Risks") == "Our Actions and Targets x Risks"


def test_filing_url_points_at_the_passage():
    assert TH.filing_url(passage(), "https://x.org") == f"https://x.org/filings/{FID}?at=1234&hl=k%C3%BCnstliche%20Intelligenz"


def test_blocks_in_both_languages():
    assert TH.blocks(None, "A", "Industrie", "https://x.org") == {}
    assert TH.blocks({"year": 2025, "scope": "IN", "named": [], "not_named": []}, "A", "Industrie", "https://x.org") == {}
    t = data()
    with language("en"):
        b = TH.blocks(t, "Acme AG", "Industrials", "https://x.org", lambda fid, page: f"<sup>[1, p. {page}]</sup>")
        assert "more companies in the sector Industrials name" in b["lead"] and "annual report 2025 of Acme AG" in b["lead"]
        assert "“Wir setzen künstliche Intelligenz in allen Produkten ein.”<sup>[1, p. 42]</sup>" in b["named"]
        assert f'href="https://x.org/filings/{FID}?at=1234&amp;hl=k%C3%BCnstliche%20Intelligenz">Passage on p. 42</a>' in b["named"]
        assert "<b>cyber security</b>: named by 20 of 49 sector peers, +25 pts on the year before.</li>" in b["missing"]
        assert "Not named means only" in b["missing"]
    with language("de"):
        b = TH.blocks(t, "Acme AG", "Industrie", "https://x.org")
        assert "mehr Unternehmen der Branche Industrie in" in b["lead"] and "„Wir setzen" in b["named"] and "Stelle auf S. 42" in b["named"]
        assert "Nicht genannt heißt nur" in b["missing"]
    only_named = {**t, "not_named": []}
    with language("en"):
        assert TH.blocks(only_named, "A", None, "https://x.org")["missing"] == ""


def test_long_lists_are_cut_and_counted():
    rows = [rising(i, f"theme {i}", 10, 5) for i in range(TH.MAX_ROWS + 3)]
    t = TH.split(rows, {}, 2025, "all", None)
    with language("en"):
        b = TH.blocks(t, "A", None, "https://x.org")
    assert b["missing"].count("<li>") == TH.MAX_ROWS and "And 3 more." in b["missing"] and "more of the companies covered name" in b["lead"]


def test_report_has_the_section_and_reads_clean():
    for lang, head, sub in (("de", "Branchenthemen", "Steigende Themen, die das Unternehmen nicht nennt"), ("en", "Industry themes", "Rising themes the company does not name")):
        with language(lang):
            html, info = H.render({**model(), "themes": data()}, [])
            assert f"<h2>{head}</h2>" in html and f"<h2>{sub}</h2>" in html
            assert any(t == head for _, t, _ in info["toc"])
            found = audit.hard(audit.check(html, model(), lang))
            assert not [f for f in found if "Intelligenz" in f["text"] or "themes" in f["text"].lower()], found


def test_report_without_trend_data_has_no_section():
    with language("en"):
        html, _ = H.render({**model(), "themes": None}, [])
    assert "Industry themes" not in html
