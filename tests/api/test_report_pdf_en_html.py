"""The PDF report in English: the texts html.py writes itself are English, the German report is unchanged."""
from __future__ import annotations

import re

from app.report_content import build
from app.report_pdf import html as H
from app.report_pdf.lang import language
from tests.api.test_report_content import short_model
from tests.api.test_report_pdf import YEARS, model, pages

GERMAN = re.compile(r"\b(und|der|die|das|nicht|ist|sind|mit|für|wird|werden|Umsatz|Jahr|Jahre|Seite|Kapitel|Bericht|Wert|Kurs|Mio|Aktie|Gewinn|Teil|Anhang|Quelle|Quellen|Fortsetzung|bis)\b")

# pages written by html.py itself (the other parts of the report come from other modules), found by their English heading
OWN = ("Important notices", "At a glance", "The company", "Growth", "Profitability", "Cash flow and balance sheet", "On the stock market", "Strengths and question marks",
       "Object and framework", "Analysis of the past", "Plan", "Capitalisation rate", "Earnings value", "Scenarios", "Sensitivity", "Plausibility check",
       "Why value and price differ", "Simplifications and missing data", "Sources", "Terms", "Picture credits", "Contents", "Ratios for financial companies",
       "Recommendation (AI draft)", "Recommendation", "Summary", "Strengths, weaknesses, opportunities, threats")


def text(page: str) -> str:
    """Visible text without markup, quoted passages, links and the company's own names."""
    t = re.sub(r"<svg.*?</svg>|<a [^>]*>.*?</a>", " ", page, flags=re.S)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"„[^“]*“|“[^”]*”|\"[^\"]*\"", " ", t)
    return t.replace("Müller &amp; Söhne Größe AG", " ").replace("Geschäftsbericht 2025", " ")


def own_pages(html: str) -> list[tuple[str, str]]:
    out = []
    for p in pages(html):
        h = re.search(r"<h2>(.*?)</h2>", p)
        if h and h.group(1) in OWN:
            out.append((h.group(1), p))
    return out


def narrative(confirmed: bool) -> dict:
    return {"sections": {"executive_summary": "Revenue grew [F1].", "swot": "Strong brand [F1]."},
            "citations": {"swot": [{"id": "F1", "filing_id": "00000000-0000-0000-0000-000000000001", "page": 3}]},
            "recommendation": {"rating": "Hold", "rationale": "The price reflects the plan [F1].", "horizon_months": 12, "confirmed": confirmed}}


def test_full_report_in_english_has_english_pages_and_lang():
    with language("en"):
        html, info = H.render(model(narrative=narrative(False)), [])
    assert '<html lang="en">' in html and "investment report</title>" in html
    assert "For research and private use only, not investment advice" in html and "Nur für Forschung" not in html
    titles = {t for t, _ in own_pages(html)}
    assert {"Important notices", "At a glance", "Earnings value", "Capitalisation rate", "Sources", "Terms"} <= titles
    # pages html.py writes alone: no German word at all
    for title, p in own_pages(html):
        if title in ("Important notices", "At a glance", "The company", "Growth", "Profitability", "Cash flow and balance sheet", "On the stock market", "Object and framework",
                     "Analysis of the past", "Plan", "Capitalisation rate", "Earnings value", "Scenarios", "Sensitivity", "Why value and price differ", "Simplifications and missing data",
                     "Terms", "Picture credits", "Contents", "Recommendation (AI draft)"):
            found = sorted(set(GERMAN.findall(text(p))))
            assert not found, (title, found)
    # numbers and units follow the language
    assert " m EUR" in html and "Mio. EUR" not in "".join(p for _, p in own_pages(html))
    assert "Teil A" not in html and "Teil B" not in html and "Kapitel " not in html
    assert all(t.startswith("Chapter ") or ":" not in t or t.startswith("Appendix") for lv, t, _ in info["toc"] if lv == 0)


def test_recommendation_is_a_draft_until_confirmed():
    with language("en"):
        html, info = H.render(model(narrative=narrative(False)), [])
    assert "Recommendation (AI draft)" in html and "Draft by a language model, not yet confirmed by the user. Not investment advice." in html
    assert "AI draft, checked automatically against the evidence, not yet confirmed by the user." in html
    assert "Hold" in html and "12 months" in html and "[F1]" not in html
    with language("en"):
        html, _ = H.render(model(narrative=narrative(True)), [])
    assert "<h2>Recommendation</h2>" in html and "not yet confirmed" not in html
    assert "AI draft, checked automatically against the evidence, confirmed by the user." in html
    # German
    html, _ = H.render(model(narrative=narrative(False)), [])
    assert "Empfehlung (KI-Entwurf)" in html and "Entwurf eines Sprachmodells, vom Nutzer noch nicht bestätigt. Keine Anlageberatung." in html
    assert "KI-Entwurf, automatisch gegen die Belege geprüft, vom Nutzer noch nicht bestätigt." in html
    html, _ = H.render(model(narrative=narrative(True)), [])
    assert "<h2>Empfehlung</h2>" in html and "KI-Entwurf, automatisch gegen die Belege geprüft, vom Nutzer bestätigt." in html
    # no recommendation: no section; an old narrative without one was printed only after confirmation
    n = narrative(True)
    del n["recommendation"]
    html, _ = H.render(model(narrative=n), [])
    assert "<h2>Empfehlung" not in html and "vom Nutzer bestätigt." in html


def test_short_and_financial_reports_in_english():
    m = short_model()
    m.update(indices=[], esg=[], narrative=None, web=[], financial=None, price_issue="no_price")
    m["company"]["homepage_url"] = None
    with language("en"):
        m["content"] = build(m)
        html, info = H.render(m, [])
    assert '<html lang="en">' in html and H.MISSING["history"].en in html and "None of it is estimated." in html
    assert "Teil A" not in html and "Kapitel" not in html
    fin = model("financial", financial="a bank", ratios=[{"year": y, "net_income": 9e7, "equity": 7e8, "roe": 0.12, "payout": 0.4, "total_assets": 1e9} for y in YEARS])
    with language("en"):
        html, _ = H.render(fin, [])
    assert "A different method." in html and "is a bank." in html and "Price-to-book ratio" in html
    page = next(p for t, p in own_pages(html) if t == "Ratios for financial companies")
    assert not GERMAN.findall(text(page)), GERMAN.findall(text(page))


def test_german_report_is_unchanged():
    html, _ = H.render(model(), [])
    assert '<html lang="de">' in html and ": Investmentbericht</title>" in html
    assert H.NOTICE in html and "Wichtige Hinweise" in html and "Auf einen Blick" in html and "Kapitel 4" in html
    assert "Der Kapitalisierungszins ist die Rendite, die ein Anleger bei gleichem Risiko anderswo erwarten würde" in html
    assert "Mio. EUR" in html and "n. v." in html
    assert "Begriffe" in html and "Heutiger Gegenwert eines späteren Betrags." in html
    # the tables keep their German strings for the modules that read them
    assert H.SC["down"] == "Vorsicht" and H.MISSING["tax"] == "nutzbare Steuerquote (mindestens zwei von drei Jahren)" and H.PRICE_ISSUES["no_price"] == "Kein Kurs gespeichert."
    assert H.tr(H.SC["down"]) == "Vorsicht"
    with language("en"):
        assert H.tr(H.SC["down"]) == "Cautious" and H.tr(("a", "b")) == "b" and H.tr("Name") == "Name"


def test_period_words_in_english():
    with language("en"):
        t = H.period_words("<th>LTM 07/2026</th><p>Revenue LTM 07/2026, plan to LTM 07/2031.</p>", "LTM 07/2026")
    assert "LTM" not in t and "last 4 quarters to July 2026" in t and "<th>to 07/2026</th>" in t and "12 months to July 2031" in t
