"""The shared content object and its PDF pages in English: no German left in what the reader sees, German unchanged."""
from __future__ import annotations

import html as H
import json
import re

import pytest

from app.report_content import build
from app.report_content import pages as RP
from app.report_pdf.lang import language
from tests.api.test_report_content import bank_model, full_model, short_model

# common German words and units; each would be a sure sign of a sentence left untranslated
GERMAN = re.compile(r"\b(und|oder|der|die|das|dem|den|des|ein|eine|einen|nicht|kein|keine|ist|sind|wird|mit|für|über|unter|vom|zum|nach|je|im|auf|als|bis|"
                    r"Umsatz|Jahr|Jahre|Wert|Kurs|Mio|wächst|Gewinn|Marge|Annahme|Zahlen|fehlt|gestützt|offen|prüfbar|Planung|Schulden|Eigenkapital|Bilanz|Quelle|Kapitel|"
                    r"Aktie|Vorsicht|Zuversicht|Treiber|Zeitraum|Herkunft|Regel|Rendite|Vergleich|Risiken|Empfehlung)\b|n\. v\.|[äöüß]", re.I)


class Src:
    def __init__(self):
        self.filings: dict = {}

    def filing(self, key, page=None) -> str:
        return ""

    def other(self, key, text, url) -> str:
        return f"<sup>{H.escape(text)}</sup>"


class Doc:
    """Just enough of the report document to collect what the pages print."""

    def __init__(self):
        self.src, self.toc, self.pages = Src(), [], []

    def table(self, rows, cols, cls="") -> str:
        return "<table><tr>" + "".join(f"<th>{c}</th>" for c in cols) + "</tr>" + "".join("<tr>" + "".join(f"<td>{x}</td>" for x in r) + "</tr>" for r in rows) + "</table>"

    def section(self, title, body, part) -> int:
        self.pages.append(f"<p>{H.escape(part)}</p><h2>{H.escape(title)}</h2>{body}")
        return len(self.pages)

    def page(self, body, kind="text", part="") -> int:
        self.pages.append(body)
        return len(self.pages)


def rich_model() -> dict:
    """The full test company with peers, segments, sensitivity and an investment case that has arguments."""
    m = full_model()
    m["peers"] = {"basis": "OICS", "rows": [{"name": f"Peer {i}", "pe": 10.0 + i, "pb": 1.5, "margin": 0.08 + i / 100} for i in range(5)]}
    m["segments"] = {"year": m["base"], "label": "Region", "items": [("Europe", 800e6), ("Americas", 450e6)], "filing_id": None, "page": None}
    m["tornado"] = [{"key": k, "low": 15.0, "high": 25.0} for k in ("margin", "g0", "beta", "mrp", "base_rate", "growth")]
    src = {"type": "news", "title": "Example News", "url": "https://example.org/a", "date": "2026-11-02"}
    ev = [{"id": "E1", "kind": "quote", "text": "Our strong market position lets revenue grow faster than the market.", "lang": "en", "claim": True, "source": src},
          {"id": "E2", "kind": "quote", "text": "Higher costs and weak demand put pressure on margins.", "lang": "en", "claim": False, "source": src}]
    m["qual"] = {"evidence": ev, "events": [{"date": "2026-11-02", "title": "Results for the third quarter", "evidence": "E1"}], "rules_matched": [],
                 "chapters": [{"key": "market", "title": "Market", "blocks": [{"key": "position", "label": "Position", "items": ["E1"]}, {"key": "weakness", "label": "Weakness", "items": ["E2"]}], "gaps": []}],
                 "ai": {"summary": {"sentences": [{"text": "Revenue grew and the market position is strong.", "ids": ["E1"]}]},
                        "chapters": {"market": {"sentences": [{"text": "The company leads its market.", "ids": ["E1"], "claim": True}]}}}}
    return m


def visible(c: dict) -> str:
    doc = Doc()
    for no in range(1, 6):
        RP.sections(doc, c, no)
    RP.together(doc, c, [(1, {"hypotheses"}), (5, {"for", "against", "gaps"})])
    text = " ".join(doc.pages)
    text = re.sub(r"<svg.*?</svg>", " ", text, flags=re.S)
    return H.unescape(re.sub(r"<[^>]+>", " ", text))


MODELS = [rich_model, bank_model, short_model]


@pytest.mark.parametrize("make", MODELS, ids=["full", "financial", "short"])
def test_the_english_pages_hold_no_german(make):
    with language("en"):
        c = build(make())
        text = visible(c)
    assert c["language"] == "en" and c["chapters"][0]["title"] == "Company overview and hypotheses"
    left = sorted({x.group(0) for x in GERMAN.finditer(text.replace("Test AG", "").replace("Leer AG", ""))})
    assert not left, (left, [s for s in re.split(r"(?<=[.:])\s+", text) if GERMAN.search(s.replace("Test AG", "").replace("Leer AG", ""))][:8])
    assert " %" not in text and not re.search(r"\d,\d %|\d+,\d{1,2}(?!\d)", text)      # 12.3%, 1,234.5: English numbers


@pytest.mark.parametrize("make", MODELS, ids=["full", "financial", "short"])
def test_texts_outside_the_pages_are_english_too(make):
    with language("en"):
        c = build(make())
    inv = c["investment_case"]
    words = [c["notice"], inv["thesis"], inv["recommendation_note"], *c["gaps"], *inv["must_be_true"], *(h[k] for h in c["hypotheses"] for k in ("statement", "why", "status_text", "measure_text", "threshold_text", "refuted_text", "origin", "driver_text"))]
    if c["plan"].get("available"):
        words += [c["plan"]["note"], *(d[k] for d in c["plan"]["drivers"] for k in ("line", "driver", "text")), *(x["text"] for x in c["plan"]["checks"])]
    else:
        words.append(c["plan"]["why"])
    left = [w for w in words if GERMAN.search(w.replace("Leer AG", ""))]
    assert not left, left


def test_structure_is_the_same_in_both_languages():
    def shape(c):
        return [(ch["no"], ch["key"], [(s["key"], [b["kind"] for b in s["blocks"]]) for s in ch["sections"]]) for ch in c["chapters"]], [(h["id"], h["status"], h["measure"]) for h in c["hypotheses"]], \
               [(r["year"], r["phase"]) for r in c["plan"]["rows"]]
    m = rich_model()
    de = build(m)
    with language("en"):
        en = build(rich_model())
    assert shape(de) == shape(en) and de["language"] == "de"
    assert [x["key"] for x in de["plan"]["checks"]] == [x["key"] for x in en["plan"]["checks"]]


def test_german_stays_as_it_was():
    c = build(rich_model())
    s = json.dumps(c, ensure_ascii=False, default=str)
    assert c["chapters"][0]["title"] == "Unternehmensüberblick und Hypothesen" and c["notice"].startswith("Nur für Forschung")
    assert {d["line"] for d in c["plan"]["drivers"]} >= {"Umsatz", "EBIT", "Investitionen", "Dividende"} and all(h["origin"] == "Regel" for h in c["hypotheses"])
    assert re.search(r"\d %", s) and re.search(r"\d%", s) is None and " Mio. EUR" in s and ("gestützt" in s or "offen" in s)
    text = visible(c)
    assert "Warum es zählt:" in text and "Was die Zahlen zu den Hypothesen sagen" in text and "Kapitel 3" in text and "Vorsicht" in text
    assert re.search(r"\d,\d %", text)
    from app.report_content.content import money
    assert money(18.147e6, "EUR") == "18,1 Mio. EUR" and money(1465e6, "EUR") == "1.465 Mio. EUR"
    with language("en"):
        assert money(18.147e6, "EUR") == "18.1 m EUR" and money(1465e6, "EUR") == "1,465 m EUR"
