"""English report: the parts outside html.py (calculation pages, findings, checks, charts, plan labels, tables of data.py) speak
English under language("en") and stay unchanged in German. Pure: no database."""
from __future__ import annotations

import re
from datetime import date
from html import unescape

import pytest

from app.report_pdf import charts as C
from app.report_pdf import checks
from app.report_pdf import data as D
from app.report_pdf import findings as F
from app.report_pdf import planning as P
from app.report_pdf import valuation_html as V
from app.report_pdf.lang import T, language
from app.valuation import capital_market
from tests.api.test_report_pdf import hist, model

GERMAN = re.compile(r"[äöüßÄÖÜ]|\b(und|der|die|das|den|dem|des|ein|eine|ist|sind|nicht|mit|von|für|bei|nach|vor|je|bis|über|unter|oder|auf|aus|wird|"
                    r"Umsatz|Jahr|Jahre|Wert|Kurs|Mio|Zins|Aktie|Gewinn|Eigenkapital|Marge|Schnitt|Planung|Planjahr|Geschäftsjahr|Steuern|Rendite|Teil|Vorsicht|Zuversicht|Basiswert|fach|Fache)\b")


def text(html: str) -> str:
    return unescape(re.sub(r"<[^>]+>", " ", html))


def german_left(s: str) -> list[str]:
    return sorted({m.group(0) for m in GERMAN.finditer(text(s))})


class Src:
    def other(self, key: str, label: str, url: str = "") -> str:
        return f"<sup>[{label}]</sup>"

    def filing(self, fid, page=None) -> str:
        return "<sup>[1]</sup>"


class Doc:
    """The little of html.Doc the calculation pages use."""

    def __init__(self, m: dict):
        self.m, self.cur, self.src, self.out = m, m["currency"], Src(), []

    def table(self, rows, head, cls="") -> str:
        return "<table><tr>" + "".join(f"<th>{h}</th>" for h in head) + "</tr>" + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</table>"

    def money(self, x: float) -> str:
        return f"{C.de(x / 1e6, 0)} m {self.cur}"

    def section(self, title: str, body: str, part: str) -> None:
        self.out.append(f"<h1>{part}: {title}</h1>{body}")

    def html(self) -> str:
        return "".join(self.out)


def full() -> dict:
    m = model()
    h = hist()
    d, _, _ = P.drivers(h, 0.01)
    m["bridge"] = P.bridge(h, d, P.plan(h, d))
    m["finance_arm"] = {"equity": 2e9, "roe": 0.11, "idw": 1.5e9, "sources": [{"filing_id": "f", "page": 3}]}
    m["market_view"]["consensus"] = {"per_share": 23.0, "eps": 1.5, "year": 2026, "on": "2026-06-01", "url": "https://example.org"}
    m["period_end"], m["basis"] = "2025-12-31", "fy"
    m["now"] = {"pe": {"value": 18.2, "basis": "ttm", "end": "2026-03-31"}, "pb": {"value": 2.1, "basis": "quarter", "end": "2026-03-31"},
                "ev_ebitda": {"value": 9.5, "basis": "fy", "end": "2025-12-31"}, "dividend_yield": {"value": 0.0003}}
    m["peers"] = {"basis": "OICS IN", "note": "", "excluded": {"size": 2, "margin": 1, "no_margin": 1, "no_market_value": 1}, "rows": [{"margin": x} for x in (.05, .06, .07, .08, .09)], "agg": {"pe": {"median": 30.0, "n": 5}}}
    m["v"] = {**m["v"], "goodwill": {2025: 600e6}, "total_debt": {2025: 900e6}, "operating_cash_flow": {**m["v"]["operating_cash_flow"], 2025: 60e6}}
    m["segments"] = {"items": [["A", 800e6], ["B", 200e6]]}
    m["beta"] = {**m["beta"], "beta": 1.4}
    return m


def bank() -> dict:
    m = model("financial", financial="a bank")
    m["equity_value"] = {"missing": [], "items": {k: {"roe": 0.1, "idw": 12.0, "market": None if k == "down" else 13.0} for k in ("down", "base", "up")},
                         "faub": capital_market.faub_mrp(date(2026, 7, 1)), "equity": 1.1e9, "growth": 0.01, "k_after": 0.07, "k_before": 0.09, "payout": 0.4, "payout_stored": False,
                         "beta": {"beta": 0.9, "n": 60, "source": "own", "market": "Europe"}, "base_rate": {"label": "Bundesbank", "to": "2026-06-30", "url": "https://example.org", "rate": 0.0275},
                         "peers": {"agg": {"pb": {"median": 1.1, "n": 6, "per_share": 14.0}}}}
    return m


def pages(m: dict) -> str:
    doc = Doc(m)
    V.market_section(doc, lambda s: s)
    V.bridge_section(doc, lambda s: s)
    V.equity_section(doc, lambda s: s) if m.get("equity_value") else None
    out = doc.html() + V.arm_rows(doc) + V.base_line(m, str, lambda s: s) + V.base_line({**m, "basis": "ttm", "ltm": {"balance": "quarter"}}, str, lambda s: s)
    out += " ".join(" ".join(r) for r in V.now_rows(m)) + V.peer_notes(m["peers"]) + V.faub_label(m["faub"])
    return out


def test_calculation_pages_are_english():
    with language("en"):
        for m in (full(), bank()):
            s = pages(m)
            assert german_left(s) == [], (german_left(s), text(s)[:3000])
        s, b = pages(full()), pages(bank())
    assert "Market view" in s and "Earnings value based on IDW S 1" in s and "Part B" in s and "m EUR" in s and "below 0.1%" in s and "First plan year" in s
    assert "Cautious" in b and "Value from equity and returns" in b and "Part A" in b
    s = pages(full())
    assert "Marktsicht" in s and "Ergebnis der Aktionäre, Mio. EUR" in s and "unter 0,1 %" in s and "Kurs-Gewinn-Verhältnis (vier Quartale bis 31.03.2026)" in s


def test_missing_shares_on_the_equity_page_is_english():
    m = bank()
    m["equity_value"] = {"missing": ["shares", "loss_year"]}
    with language("en"):
        doc = Doc(m)
        V.equity_section(doc, lambda s: s)
    assert "No value is calculated" in doc.html() and german_left(doc.html()) == []


def test_tables_made_at_import_have_both_languages():
    for table in (V.LIMITS, V.MISSING, V.KIND, V.EXCLUDED, V.MULT, D.ESG):
        for k, pair in table.items():
            assert isinstance(pair, tuple) and len(pair) == 2, k
            with language("en"):
                assert german_left(T(pair)) == [], (k, T(pair))
            assert T(pair) == pair[0]
    assert T(D.CURVES["EUR"][1]).startswith("Deutsche Bundesbank, Zinsstruktur")


def test_findings_are_english_with_the_same_keys():
    de_fs = F.findings(full())
    with language("en"):
        en_fs = F.findings(full())
    assert [f["key"] for f in de_fs] == [f["key"] for f in en_fs] and len(en_fs) >= 6
    assert [f["value"] for f in de_fs] == [f["value"] for f in en_fs]
    for f in en_fs:
        s = " ".join(str(f[k]) for k in ("title", "label", "bench_label", "text", "why", "value_text", "bench_text"))
        assert german_left(s) == [], (f["key"], s)
    g = {f["key"]: f for f in de_fs}
    assert g["gap"]["title"] == "Wert gegen Kurs" and g["debt"]["text"].startswith("Die Nettoschuld beträgt das ") and g["debt"]["value_text"].endswith("-fach")
    assert F.money(1466e6, "EUR") == "1.466 Mio. EUR"
    with language("en"):
        assert F.money(1466e6, "EUR") == "1,466 m EUR"


def test_check_messages_are_english():
    m = full()
    m["period_end"], m["date"] = "2027-01-01", "2026-07-01"
    m["v"] = {**m["v"], "total_assets": {2025: -1.0}}
    m["now"] = {"pe": {"value": 30.7}}
    m["bridge"] = {**m["bridge"], "rest": 0.0, "change": 0.4}
    m["content"] = {"plan": {"available": True, "kind": "integrated", "checks": [], "rows": [{"cash": -5.0, "year": 2027}]},
                    "hypotheses": [{"evidence_for": ["a"], "evidence_against": ["a"], "measure": "growth", "threshold": 0.5}]}
    m["qual"] = {"evidence": [{"kind": "people", "text": "Anna A, Chief Executive Officer"}, {"kind": "people", "text": "Bob B, Chief Executive Officer"}]}
    de_out = checks.run(m, {"pe": 19.2})
    with language("en"):
        en_out = checks.run(m, {"pe": 19.2})
    assert [x["key"] for x in de_out] == [x["key"] for x in en_out] and len(en_out) >= 7
    for x in en_out:
        assert german_left(x["text"]) == [], x
    assert any(x["text"] == "Die Bilanzsumme ist nicht positiv." for x in de_out)


def test_charts_and_plan_labels_are_english():
    items = [("LTM 06/2026", 1.0), ("2027", None), ("to 06/2027", 2.0)]
    with language("en"):
        svg = C.bars(items, "Revenue", split=2) + C.ranges([{"name": "Base", "low": 1, "high": 3, "mid": 2}], 2.5, "Values") + C.tornado([("Margin", 1.0, 3.0)], 2.0, "Effect")
    assert "to 06/2026" in svg and "Plan" in svg and "n/a" in svg and "Price 2.50" in svg and "Base value 2.0" in svg and german_left(svg) == []
    svg = C.bars([("LTM 06/2026", 1.0), ("2027", None)], "Umsatz", split=1) + C.tornado([("Marge", 1.0, 3.0)], 2.0, "Wirkung")
    assert "bis 06/2026" in svg and "Planung" in svg and "n. v." in svg and "Basiswert 2,0" in svg


@pytest.mark.parametrize("lang,want", [("de", "bis 06/2027"), ("en", "to 06/2027")])
def test_plan_years_after_four_quarters_are_named_in_the_language(lang, want):
    h = hist()
    k = P.Period(2026, "LTM 06/2026")
    for c in h.v:
        if 2025 in h.v[c]:
            h.v[c][k] = h.v[c][2025]
    h.years = [*h.years, k]
    h.ltm = {"end": date(2026, 6, 30), "frac": 0.5, "py": {"revenue": 1200e6}, "balance": "quarter"}
    with language(lang):
        d, _, _ = P.drivers(h, 0.01)
        rows = P.plan(h, d)
        b = P.bridge(h, d, rows)
    assert str(rows[0]["year"]) == want
    first = b["steps"][0]["text"]
    assert first == ("Letzte zwölf Monate" if lang == "de" else "Last twelve months")
    if lang == "en":
        assert all(german_left(s["text"]) == [] for s in b["steps"])
