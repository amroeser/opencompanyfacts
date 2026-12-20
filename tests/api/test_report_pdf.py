"""PDF report: planning, scenarios, document and contents page, picture licences, cost control, web research. Pure tests need no
database; the ones marked `throwaway` write rows and run only against a throwaway database (TEST_DB_THROWAWAY=1)."""
from __future__ import annotations

import os
import re
from datetime import date
from types import SimpleNamespace as NS

import pytest

from app import ai
from app.ai import batch as ai_batch
from app.ai import cost, grounding, webresearch
from app.ai import report_pipeline as rp
from app.report_pdf import html as H
from app.report_pdf import pictures as I
from app.report_pdf import planning as P
from app.valuation import capital_market

throwaway = pytest.mark.skipif(os.environ.get("TEST_DB_THROWAWAY") != "1", reason="writes rows: throwaway database only")
YEARS = list(range(2020, 2026))


def hist(**over) -> P.Hist:
    rev = [1000, 1050, 1100, 1120, 1180, 1250]
    v = {"revenue": rev, "ebit": [100, 110, 115, 100, 130, 140], "profit_before_tax": [90, 100, 105, 90, 120, 130], "income_tax": [25, 28, 30, 26, 34, 36],
         "net_income": [65, 72, 75, 64, 86, 94], "net_income_parent": [64, 71, 74, 63, 85, 93], "dividends_paid": [30, 32, 34, 34, 36, 40], "equity_parent": [500, 540, 580, 610, 660, 710],
         "d_and_a": [40, 42, 44, 45, 47, 50], "capex": [50, 52, 55, 56, 60, 63], "trade_receivables": [150] * 6, "inventories": [120] * 6, "trade_payables": [100] * 6,
         "operating_cash_flow": [100, 105, 110, 100, 130, 140], "total_assets": [1500] * 6, "cash": [80] * 6}
    v.update(over)
    return P.Hist(YEARS, {k: {y: float(x) * 1e6 for y, x in zip(YEARS, xs) if x is not None} for k, xs in v.items()})


def params(**over) -> P.Params:
    return P.Params(**{**dict(base_rate=0.0375, mrp=0.0575, beta=1.0, shares=1e8, fy_end=date(2025, 12, 31), valuation_date=date(2026, 7, 1)), **over})


# ---------- planning ----------

def test_value_needs_every_required_input_and_names_the_missing_one():
    assert P.run(hist(), params()).ok
    for h, code in ((hist(income_tax=[None] * 6), "tax"), (hist(equity_parent=[None] * 6), "equity"), (hist(net_income_parent=[None] * 6), "net_income_parent")):
        r = P.run(h, params())
        assert not r.ok and code in r.missing and r.value is None
    assert P.run(hist(), params(beta=None)).missing == ["beta"]
    assert P.run(hist(), params(base_rate=None)).missing == ["base_rate"]


def test_without_ebit_the_plan_uses_profit_before_tax_and_says_so():
    r = P.run(hist(ebit=[100, 110, 115, 100, None, None]), params())
    assert r.ok and "ebit" in r.limits and r.drivers["basis"] == "pbt" and r.drivers["finance"] == 0
    assert all(x["finance"] == 0 for x in r.plan)


def test_incomplete_capex_is_not_used():
    r = P.run(hist(capex=[1, 1, 1, 1, 1, 1]), params())       # only intangibles stored: 1 against 45 of depreciation
    assert "capex" in r.limits and r.drivers["capex_pct"] is None


def test_plan_adds_up_and_owners_never_get_more_than_the_earnings():
    r = P.run(hist(), params())
    for x in r.plan:
        assert x["dividends"] + x["attributed"] + x["reinvestment"] == pytest.approx(x["earnings"])
        assert x["ebt"] - x["tax"] - x["minorities"] == pytest.approx(x["earnings"])
    v = r.value
    assert v["equity_value"] == pytest.approx((v["pv_detailed"] + v["terminal"]["pv"]) * (1 + v["k"]) ** (182 / 365))
    assert v["k"] == pytest.approx(0.0375 * (1 - 0.26375) + 0.0575)
    assert r.plan[-1]["growth"] == pytest.approx(0.01)


def test_losses_give_no_value():
    r = P.run(hist(ebit=[-50] * 6, profit_before_tax=[-60] * 6, income_tax=[-10] * 6, net_income=[-50] * 6, net_income_parent=[-50] * 6), params())
    assert not r.ok and r.value is None


def test_a_negative_value_is_not_shown_as_a_value():
    h, p = hist(capex=[400] * 6), params()
    d, _, _ = P.drivers(h, p.growth)
    s = P.scenarios(h, {**d, "margin": 0.026, "all_margins": [0.026] * 6}, p, 0.15)
    for it in s["items"].values():
        assert it["per_share"] is None or it["per_share"] > 0


def test_user_planning_replaces_the_extrapolation():
    h = hist()
    rows = [{"year": 2026 + i, "revenue": 1300e6 + i * 50e6, "ebit": 170e6} for i in range(3)]
    r = P.run(h, params(), rows)
    assert r.user_plan and [x["revenue"] for x in r.plan] == [x["revenue"] for x in rows] and r.plan[0]["ebit"] == pytest.approx(170e6)
    with pytest.raises(ValueError):
        P.run(h, params(), [{"year": 2028, "revenue": 1, "ebit": 1}])


def test_scenarios_are_ordered_and_react_to_the_user():
    h, p = hist(), params()
    d, missing, _ = P.drivers(h, p.growth)
    assert not missing
    s = P.scenarios(h, d, p, 0.15)
    v = {k: s["items"][k]["per_share"] for k in P.SCENARIOS}
    assert v["down"] < v["base"] < v["up"] and s["weighted"] is None and s["probabilities"] is None
    assert v["base"] == pytest.approx(P.run(h, p).value["per_share"])
    s2 = P.scenarios(h, d, p, 0.15, overrides={"base": {"margin": 0.2}}, probabilities={"down": 0.25, "base": 0.5, "up": 0.25})
    assert s2["items"]["base"]["per_share"] > v["base"] and s2["items"]["down"]["per_share"] == pytest.approx(v["down"])
    assert s2["weighted"] == pytest.approx(0.25 * v["down"] + 0.5 * s2["items"]["base"]["per_share"] + 0.25 * v["up"])
    g = P.scenarios(h, d, p, 0.15, outlook={"kind": "guidance", "low": 0.02, "mid": 0.03, "high": 0.04})
    assert [round(g["items"][k]["drivers"]["g0"], 3) for k in P.SCENARIOS] == [0.02, 0.03, 0.04]


@pytest.mark.parametrize("bad", [{"base": {"margin": 5}}, {"base": {"nonsense": 1}}, {"other": {"margin": 0.1}}, {"base": {"beta": "1"}}])
def test_bad_overrides_are_refused(bad):
    with pytest.raises(ValueError):
        P.clean_overrides(bad)


def test_probabilities_only_complete_and_only_from_the_user():
    assert P.clean_probabilities(None) is None
    for bad in ({"down": 0.5, "base": 0.5}, {"down": 0.5, "base": 0.5, "up": 0.5}):
        with pytest.raises(ValueError):
            P.clean_probabilities(bad)


def test_gap_analysis_finds_the_assumption_that_gives_the_price():
    h, p = hist(), params()
    d, _, _ = P.drivers(h, p.growth)
    base = P.run(h, p).value["per_share"]
    g = P.gap_analysis(h, d, p, base, base * 1.3)
    assert g["implied_k"] < g["k"] and g["implied_margin"] > d["margin"]
    assert P.value(P.plan(h, {**d, "margin": g["implied_margin"], "margin0": g["implied_margin"]}), p)["per_share"] == pytest.approx(base * 1.3, rel=1e-4)


# ---------- the document ----------

def model(kind: str = "full", **over) -> dict:
    h, p = hist(), params()
    d, _, _ = P.drivers(h, p.growth)
    s = P.scenarios(h, d, p, 0.15)
    b = s["items"]["base"]
    price = {"date": "2026-06-30", "close": b["per_share"] * 1.6, "currency": "EUR", "avg_3m": 20.0, "low_52w": 12.0, "high_52w": 25.0, "provider": "test", "symbol": "T.DE",
             "history": [[f"20{22 + i // 52}-{1 + (i % 52) // 5:02d}-01", 15 + i % 7] for i in range(200)]}
    fid = "00000000-0000-0000-0000-000000000001"
    m = {"template": "t", "date": "2026-07-01", "type": kind, "company": {"id": "x", "slug": "muster", "name": "Müller & Söhne Größe AG", "country_code": "DE", "country_name": "Germany", "oics_code": "IN.EQ",
         "industry_label": "", "description": "Headquarters: Köln, DE", "homepage_url": "https://example.org", "isin": "DE0000000001", "indices": ["DAX"]}, "currency": "EUR", "years": YEARS, "v": h.v,
         "src": {c: {y: {"filing_id": fid, "page": 10, "title": "Bericht"} for y in ys} for c, ys in h.v.items()}, "base": 2025, "shares": 1e8, "price": price, "price_issue": None, "financial": None,
         "narrative": None, "web": [], "missing": [], "limits": ["non_operating"], "segments": None, "esg": [], "filings": {fid: {"id": fid, "title": "Geschäftsbericht 2025", "released": "2026-03-01", "code": "AR", "url": "https://example.org/gb.pdf"}},
         "params": {k: (x.isoformat() if isinstance(x, date) else x) for k, x in p.__dict__.items()}, "base_rate": {"raw": 0.0371, "rate": 0.0375, "label": "Bundesbank", "url": "https://example.org", "days": 60, "from": "2026-04-01", "to": "2026-06-30", "curve": "bbk_bund",
         "points": [[1, 0.02], [10, 0.03], [30, 0.035]]}, "beta": {"raw": 1.0, "beta": 1.0, "se": 0.15, "t": 6, "r2": 0.4, "n": 60, "from": "2021-06", "to": "2026-05", "market": "Europe", "usable": True, "source": "own"},
         "faub": capital_market.faub_mrp(date(2026, 7, 1)), "idw_s1": capital_market.idw_s1(date(2026, 7, 1)), "net_debt": None, "finance_arm": None,
         "market_view": {"dcf": {"k": 0.09, "growth": 0.013, "per_share": 21.0}, "dcf_last_margin": {"margin": 0.112, "per_share": 22.0}, "consensus": None, "mrp_range": [0.0525, 0.0675],
                         "multiples": {k: {"median": 15.0, "low": 12.0, "high": 18.0, "n": 5, "per_share": 20.0, "ps_low": 16.0, "ps_high": 24.0} for k in ("pe", "pb", "ev_ebit")}},
         "mrp_range": [0.05, 0.065], "outlook": None, "drivers": d, "user_plan": False, "scenarios": {"changed": {}, "probabilities": None, "weighted": None,
         "items": {k: {x: it[x] for x in ("drivers", "rows", "k", "per_share", "equity_value")} for k, it in s["items"].items()}}, "value": b["value"], "sensitivity": P.sensitivity(b["rows"], b["params"]),
         "tornado": P.drivers_of_value(h, b["d"], b["params"], b["per_share"]), "gap": P.gap_analysis(h, b["d"], b["params"], b["per_share"], price["close"]), "peers": {"basis": "OICS IN", "rows": [], "agg": {}}}
    m.update(over)
    return m


def pages(html: str) -> list[str]:
    return re.split(r'<section class="page ', html)[1:]


def test_contents_page_has_the_right_page_numbers():
    html, info = H.render(model(), [])
    ps = pages(html)
    assert len(ps) == info["pages"] and info["art"] >= 4
    entries = re.findall(r'<a href="#p(\d+)">([^<]+)</a><i></i><span>(\d+)</span>', html)
    assert len(entries) >= 18
    for a, title, shown in entries:
        assert a == shown
        head = title.split(": ", 1)[-1]
        assert re.search(rf"<h[12]>{re.escape(head)}</h[12]>", ps[int(a) - 1]), (title, a)
    for i, p in enumerate(ps, start=1):
        assert f'id="p{i}"' in p
        assert "bleed" in p[:30] or f"<span>{i}</span></footer>" in p


def test_mandatory_notices_are_on_cover_notice_page_and_every_footer():
    html, _ = H.render(model(), [])
    ps = pages(html)
    assert H.NOTICE in ps[0] and H.NOTICE in ps[1]
    assert all(H.NOTICE in p for p in ps if "bleed" not in p[:30])
    assert "in Anlehnung an IDW S 1" in ps[1] and "kein Gutachten eines Wirtschaftsprüfers" in ps[1] and "Fortschreibung" in ps[1]
    assert "Müller &amp; Söhne Größe AG" in html and '<meta charset="utf-8">' in html


def test_large_gap_is_warned_about_and_explained():
    html, _ = H.render(model(), [])
    assert "Wert und Kurs liegen weit auseinander" in html and "Warum Wert und Kurs abweichen" in html
    m = model()
    m["gap"] = {**m["gap"], "deviation": 0.05}
    html, _ = H.render(m, [])
    assert "weit auseinander" not in html and "Warum Wert und Kurs abweichen" not in html


def test_short_and_financial_reports_have_no_valuation_part():
    html, _ = H.render(model("short", missing=["tax", "beta"]), [])
    assert "Teil B" not in pages(html)[2] and H.MISSING["tax"] in html and "Nichts davon wird geschätzt" in html
    html, _ = H.render(model("financial", financial="a bank", ratios=[{"year": y, "net_income": 9e7, "equity": 7e8, "roe": 0.12, "payout": 0.4, "total_assets": 1e9} for y in YEARS]), [])
    assert "Anderer Rechenweg" in html and "Kurs-Buchwert-Verhältnis" in html and "Ertragswert je Aktie" not in html


def test_a_company_without_any_figures_still_gets_a_document():
    html, info = H.render(model("short", missing=["history"], years=[], v={}, src={}, base=None, shares=None, price=None, price_issue="no_price", gap=None), [])
    assert info["pages"] >= 6 and H.MISSING["history"] in html


def test_every_code_of_the_calculation_has_a_german_text():
    for code in ("history", "stale", "revenue", "ebit", "tax", "net_income_parent", "equity", "base_rate", "beta", "shares", "gap_in_years", "no_value", "mrp"):
        assert code in H.MISSING
    for code in ("ebit", "capex", "working_capital", "dividends", "fy_end", "non_operating", "shares_weighted"):
        assert code in H.LIMITS


def test_ai_text_keeps_its_sources_and_is_labelled():
    n = {"sections": {"swot": "Der Umsatz stieg [F1].\n\nMehr <b>Text</b> [P9]."}, "citations": {"swot": [{"id": "F1", "filing_id": "00000000-0000-0000-0000-000000000001", "page": 3}]}}
    html, _ = H.render(model(narrative=n), [])
    assert "KI-Entwurf" in html and "&lt;b&gt;" in html and "[P9]" not in html and ", S. 3]" in html


def test_long_text_is_split_into_pages():
    text = "\n\n".join("Ein Satz mit Inhalt. " * 60 for _ in range(6))
    parts = H.split_text(text)
    assert len(parts) >= 3 and all(sum(len(x) for x in p) <= H.CHUNK for p in parts)
    assert "".join("".join(p) for p in parts).count("Inhalt") == 360


def test_ai_markdown_becomes_formatting_not_raw_marks():
    text = ("# Bewertung\n\n## Methoden\n\n| Verfahren | je Aktie |\n|---|---|\n| DCF | 212,06 EUR [F1] |\n| <x> | 39,11 EUR |\n\n"
            "**Inputs:**\n- WACC 6,17 % [F1]\n- Netto-\n  verschuldung\n\n1. eins\n2. zwei\n\nEin *kursiver* Satz\nüber zwei Zeilen, snake_case bleibt.")
    html = H.md_html(H.md_blocks(text), lambda m: "<sup>1</sup>")
    assert "<h3>Bewertung</h3><h3>Methoden</h3>" in html
    assert "<th>Verfahren</th>" in html and "<td>212,06 EUR <sup>1</sup></td>" in html and "---" not in html and "&lt;x&gt;" in html
    assert "<p><b>Inputs:</b></p><ul><li>WACC 6,17 % <sup>1</sup></li><li>Netto- verschuldung</li></ul>" in html
    assert "<ol><li>eins</li><li>zwei</li></ol>" in html
    assert "<p>Ein <i>kursiver</i> Satz über zwei Zeilen, snake_case bleibt.</p>" in html
    assert "|" not in html and "**" not in html and "#" not in html


def test_a_long_ai_table_is_split_with_its_head_and_a_heading_never_ends_a_page():
    rows = "\n".join(f"| Zeile {i} | {'Wert ' * 20} |" for i in range(40))
    pages = H.split_blocks(H.md_blocks(f"{'Satz. ' * 300}\n\n## Tabelle\n\n| A | B |\n|---|---|\n{rows}"))
    tables = [b for p in pages for b in p if b[0] == "table"]
    assert len(tables) >= 2 and all(b[1][0] == ["A", "B"] for b in tables)
    assert sum(len(b[1][1]) for b in tables) == 40
    assert all(p[-1][0] != "h" for p in pages)


def test_titles_cannot_inject_markup():
    m = model()
    m["company"]["name"] = "<script>alert(1)</script>"
    html, _ = H.render(m, [])
    assert "<script>" not in html


def test_printed_pdf_has_no_overflow_and_the_same_number_of_pages(tmp_path):
    pytest.importorskip("playwright")
    import pypdfium2
    from app.report_pdf.pdf import Printer
    pr = Printer()
    try:
        html, info = H.render(model(), [])
        r = pr.print(html, tmp_path / "x.pdf")
    finally:
        pr.close()
    assert r["overflow"] == [] and r["empty"] == []
    pdf = pypdfium2.PdfDocument(str(tmp_path / "x.pdf"))
    assert len(pdf) == info["pages"]
    assert "Söhne" in pdf[0].get_textpage().get_text_bounded()


# ---------- pictures ----------

@pytest.mark.parametrize("s,ok", [("CC BY-SA 4.0", True), ("CC BY 2.0", True), ("CC0", True), ("Public domain", True), ("CC BY-SA 3.0 de", True), ("CC BY-NC 2.0", False),
                                  ("CC BY-ND 4.0", False), ("CC BY-NC-SA 4.0", False), ("GFDL", False), ("Fair use", False), ("", False), (None, False), ("Copyrighted", False)])
def test_licence_filter(s, ok):
    assert I.licence_ok(s) is ok


def test_no_network_while_a_report_is_made(tmp_path, monkeypatch):
    monkeypatch.setattr(I.Source, "_page", lambda *a, **k: pytest.fail("network"))
    assert I.choose({"slug": "x", "oics_code": "HC.X"}, 5, tmp_path, art=False) == []


# ---------- cost control ----------

def test_prices_and_long_haiku_prompts():
    assert cost.usd("claude-opus-5-5", 1_000_000, 0) == pytest.approx(4.0) and cost.usd("claude-sonnet-5-5", 0, 1_000_000) == pytest.approx(10.0)
    assert cost.usd("claude-haiku-5-5", 100_000, 0) == pytest.approx(0.01) and cost.usd("claude-haiku-5-5", 200_000, 0) == pytest.approx(0.10)
    assert cost.usd("claude-haiku-5-5", 0, 1000, batch=True) == pytest.approx(0.00025) and cost.usd("unknown", 1, 1) is None
    assert cost.result_usd("anthropic", "unknown", 1_000_000, 0, {}) == pytest.approx(10.0)      # never free because unknown
    assert cost.result_usd("ollama", "x", 1_000_000, 1_000_000, {}) == 0


def test_budget_is_hard():
    assert cost.reserve("anthropic", "claude-haiku-5-5", "x" * 4000, 4000, 1.0, 0.0) == 4000
    assert cost.reserve("anthropic", "claude-opus-5-5", "x" * 4000, 4000, None, 99.0) == 4000
    small = cost.reserve("anthropic", "claude-opus-5-5", "x" * 4000, 4000, 0.06, 0.0)
    assert 1500 <= small < 4000
    assert cost.safe_tokens("x" * 4000) * 4 * 1.25 / 1e6 + small * 20 / 1e6 <= 0.06 + 1e-9
    with pytest.raises(cost.BudgetExceeded):
        cost.reserve("anthropic", "claude-opus-5-5", "x" * 4000, 4000, 0.06, 0.055)
    with pytest.raises(cost.BudgetExceeded):
        cost.reserve("openai_compatible", "mystery", "x", 4000, 1.0, 0.0)


def test_default_profile_changes_no_model():
    for step in cost.STEPS:
        assert cost.model_for(step, cost.PROFILES["standard"], "anthropic", "claude-opus-5-5") == "claude-opus-5-5"
        assert cost.model_for(step, cost.PROFILES["sparsam"], "anthropic", "claude-opus-5-5") == "claude-haiku-5-5"
        assert cost.model_for(step, cost.PROFILES["sparsam"], "ollama", "llama3.1") == "llama3.1"
    assert cost.model_for("draft", cost.PROFILES["sparsam"], "anthropic", "x", {"draft": "claude-sonnet-5-5"}) == "claude-sonnet-5-5"
    assert ai.DEFAULT_MODELS["anthropic"] == ("claude-opus-5-5", "claude-sonnet-5-5")


def evidence() -> dict:
    figs = [{"kind": "figure", "line_item": "revenue", "fiscal_year": 2015 + i, "value": 1e9 + i * 1e6, "currency": "EUR", "filing_id": "f", "page": 1, "filing_title": "Report"} for i in range(26)]
    return {"company": {"slug": "x", "name": "X"}, "name": "X", "currency": "EUR", "workbench": None, "sources": [], "disclaimer": "",
            "sections": {k: figs + [{"kind": "fact", "label": k, "text": "fact"}] + [{"kind": "passage", "chunk_id": f"{k}{j}", "filing_id": "f", "filing_title": "Report", "page": j, "text": "word " * 400} for j in range(5)] for k in rp.ORDER}}


def test_shared_prefix_is_identical_for_all_sections_and_long_enough_to_cache():
    ev = evidence()
    for prof in cost.PROFILES.values():
        pre = {rp.evidence_for(ev, k, prof)[0] for k in rp.ORDER}
        assert len(pre) == 1
        assert cost.tokens(grounding.SYSTEM_BASE + rp._prefix(ev, pre.pop(), "de")) >= cost.MIN_CACHE_TOKENS
        figs, part, cmap = rp.evidence_for(ev, "swot", prof)
        ids = set(re.findall(r"^\[([FP]\d+)\]", f"{figs}\n\n{part}", re.M))
        assert ids == set(cmap)        # the fact check sees exactly the blocks the model saw
    kw = ai.anthropic_params("claude-haiku-5-5", "sys", [{"role": "user", "content": "x"}], 100, "low", "prefix", {"type": "object"})
    assert kw["system"][1]["cache_control"] == {"type": "ephemeral"} and kw["output_config"] == {"effort": "low", "format": {"type": "json_schema", "schema": {"type": "object"}}}
    assert "tool_choice" not in kw and kw["thinking"] == {"type": "adaptive"} and kw["messages"][-1]["role"] == "user"


def test_cheaper_profiles_are_cheaper_and_send_less():
    ev = evidence()
    e = {k: rp.estimate(ev, "claude-opus-5-5", "anthropic", {"profile": k}) for k in cost.PROFILES}
    assert e["sparsam"]["cost_usd"] < e["ausgewogen"]["cost_usd"] < e["standard"]["cost_usd"]
    assert e["sparsam"]["input_tokens"] < e["standard"]["input_tokens"] and e["sparsam"]["calls"] < e["standard"]["calls"]
    b = rp.estimate(ev, "claude-opus-5-5", "anthropic", {"profile": "standard", "batch": True})
    assert b["cost_usd"] < e["standard"]["cost_usd"]
    assert rp.estimate(ev, "llama3.1", "ollama", {})["cost_usd"] == 0


def job(**over) -> dict:
    return {"id": "j1", "owner": "byok", "provider": "fake", "options": {"profile": "standard"}, "report": {"sections_full": {}}, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0, "steps": rp._steps_init(),
            "versions": [], "status": "running", **over}


@pytest.fixture
def fake_calls(monkeypatch):
    """The fake provider behind a counter, an in-memory answer cache, a personal key instead of the database."""
    store, calls = {}, []
    real = ai.complete

    def complete(prompt, **kw):
        calls.append(kw)
        return real(prompt, **{**kw, "byok": {"key": "fake", "provider": "fake"}})

    monkeypatch.setattr(ai, "complete", complete)
    monkeypatch.setattr(ai, "settings", lambda: {"provider": "fake", "model": "fake-model", "allow_byok": True, "features": {}, "_key": None, "base_url": "", "cheap_model": "", "monthly_token_budget": None})
    monkeypatch.setattr(ai, "_record", lambda *a: None)
    monkeypatch.setattr(cost, "cache_get", lambda k: store.get(k))
    monkeypatch.setattr(cost, "cache_put", lambda k, m, t, i, o: store.__setitem__(k, {"model": m, "text": t}))
    monkeypatch.setitem(rp._SECRETS, "j1", {"key": "fake", "provider": "fake"})
    return calls


def test_an_unchanged_section_is_never_paid_twice(fake_calls):
    ev, j = evidence(), job()
    a = rp.draft_section(j, ev, "swot", [], "de")
    n = len(fake_calls)
    assert n == 2 and cost_free(a)                              # draft with an invented number, then one correction
    b = rp.draft_section(job(), ev, "swot", [], "de")
    assert len(fake_calls) == n and b["text"] == a["text"]      # same evidence: both answers come from the cache
    ev["sections"]["swot"][-1] = {**ev["sections"]["swot"][-1], "text": "changed"}
    rp.draft_section(job(), ev, "swot", [], "de")
    assert len(fake_calls) > n
    n = len(fake_calls)
    rp.draft_section(job(owner="user:other"), ev, "swot", [], "de")
    assert len(fake_calls) > n                                  # another user's answers are not shared
    n = len(fake_calls)
    rp.draft_section(job(options={"use_cache": False}), ev, "swot", [], "de")
    assert len(fake_calls) > n


def cost_free(section: dict) -> bool:
    return "123,456,789" not in section["text"] and not section["unverified_numbers"]


def test_the_fact_check_stays_mandatory_in_every_profile(fake_calls):
    for p in cost.PROFILES:
        assert cost_free(rp.draft_section(job(options={"profile": p, "use_cache": False}), evidence(), "swot", [], "de"))


def test_a_budget_that_is_used_up_stops_before_the_call(fake_calls, monkeypatch):
    monkeypatch.setitem(rp._SECRETS, "j1", {"key": "k", "provider": "anthropic", "model": "claude-opus-5-5"})
    with pytest.raises(rp.Budget):
        rp.draft_section(job(provider="anthropic", budget_usd=0.01), evidence(), "swot", [], "de")
    assert fake_calls == []


def test_batch_answers_reach_the_normal_drafting_step_at_half_price(fake_calls, monkeypatch):
    monkeypatch.setitem(rp._SECRETS, "j1", {"key": "k", "provider": "anthropic", "model": "claude-opus-5-5"})
    monkeypatch.setattr(rp, "_save", lambda *a, **k: None)
    monkeypatch.setattr(rp, "_cancelled", lambda *_: False)
    sent = {}
    monkeypatch.setattr(ai_batch, "submit", lambda key, reqs: sent.update({r["custom_id"]: r for r in reqs}) or "b1")
    monkeypatch.setattr(ai_batch, "ended", lambda *_: True)
    monkeypatch.setattr(ai_batch, "results", lambda *_: {k: {"text": "Umsatz [F1].", "model": "claude-haiku-5-5", "stop": "refusal" if k == "swot" else "end_turn", "tin": 1000, "tout": 1000, "meta": {}} for k in sent})
    ev, j = evidence(), job(provider="anthropic", options={"profile": "sparsam", "batch": True}, budget_usd=1.0)
    rp._batch_drafts(j, ev, {}, "de")
    assert set(sent) == set(rp.ORDER) - {"executive_summary"} and all("fallbacks" not in r["params"] and "stream" not in r["params"] for r in sent.values())
    assert j["cost_usd"] == pytest.approx(8 * cost.usd("claude-haiku-5-5", 1000, 1000) / 2)
    assert rp.draft_section(j, ev, "management", [], "de")["text"] == "Umsatz [F1]." and fake_calls == []
    rp._batch_drafts(job(provider="anthropic", options={"profile": "sparsam", "batch": True}), ev, {}, "de")
    with pytest.raises(rp.Budget):
        rp._batch_drafts(job(provider="anthropic", options={"profile": "standard", "batch": True}, budget_usd=0.01), ev, {}, "de")


# ---------- web research ----------

def block(text, cited, url="https://example.org/a"):
    return NS(type="text", text=text, citations=[NS(type="web_search_result_location", url=url, title="Seite", cited_text=cited)])


class FakeAnthropic:
    def __init__(self, content, stop="end_turn"):
        self.seen, self.content, self.stop = [], content, stop
        self.messages = NS(create=self.create)

    def create(self, **kw):
        self.seen.append(kw)
        return NS(content=self.content, stop_reason=self.stop, model=kw["model"], usage=NS(input_tokens=1000, output_tokens=200, server_tool_use=NS(web_search_requests=2)))


def test_web_research_is_off_by_default(monkeypatch):
    monkeypatch.delenv("WEB_RESEARCH", raising=False)
    with pytest.raises(ai.AIUnavailable):
        webresearch.run("k", "X", client=FakeAnthropic([]))


def test_web_claims_need_link_date_and_numbers_in_the_quote(monkeypatch):
    monkeypatch.setenv("WEB_RESEARCH", "1")
    c = FakeAnthropic([NS(type="web_search_tool_result", content=[NS(url="https://example.org/a", page_age="2026-10-01")]), NS(type="web_search_tool_result", content=NS(error_code="max_uses_exceeded")),
                       block("Das Unternehmen eröffnete ein Werk für 250 Millionen Euro.", "opened a plant for 250 million euros"), block("Der Umsatz stieg auf 999 Millionen Euro.", "sales grew"),
                       block("Eine Seite ohne sichere Verbindung sagt etwas.", "x", "http://example.org"), NS(type="text", text="Unbelegter Satz über das Unternehmen.", citations=None)])
    r = webresearch.run("k", "X", client=c, max_uses=3)
    assert [x["claim"][:15] for x in r["claims"]] == ["Das Unternehmen"] and r["claims"][0]["published"] == "2026-10-01" and r["claims"][0]["url"].startswith("https://")
    assert r["cost_usd"] == pytest.approx(0.0203, abs=1e-3) and r["searches"] == 2
    kw = c.seen[0]
    assert kw["tools"] == [{"type": "web_search_20250305", "name": "web_search", "max_uses": 3}] and kw["output_config"] == {"effort": "low"} and "tool_choice" not in kw
    with pytest.raises(cost.BudgetExceeded):
        webresearch.run("k", "X", client=c, max_uses=8, budget_usd=0.05)
    with pytest.raises(ai.AIUnavailable):
        webresearch.run("k", "X", client=FakeAnthropic([], "refusal"))


# ---------- database: jobs, gate, cache (throwaway only) ----------

@throwaway
def test_jobs_gate_and_answer_cache():
    import json

    from fastapi.testclient import TestClient

    from app.db import connect
    from app.main import app
    from app.report_pdf import jobs

    with connect() as conn:
        cid = conn.execute("insert into companies (name, slug, country_code) values ('Wegwerf AG', 'wegwerf-ag', 'DE') returning id::text").fetchone()["id"]
        rid = conn.execute("insert into research_jobs (company_id, status, provider, report) values (%s, 'running', 'fake', %s::jsonb) returning id::text",
                           (cid, json.dumps({"final": {"sections": {"swot": "Text"}, "citations": {}, "recommendation": {"ai_draft": True, "confirmed": False, "rating": "Halten"}}}))).fetchone()["id"]
        conn.commit()
        c = TestClient(app)
        assert c.post("/v1/companies/wegwerf-ag/report-pdf", json={"research_job_id": rid}).status_code == 409       # not finished yet
        conn.execute("update research_jobs set status = 'done' where id = %s", (rid,))
        conn.commit()
        assert jobs.narrative_for(conn, rid, cid)["recommendation"]["confirmed"] is False     # a draft goes in, named as a draft
        conn.execute("update research_jobs set report = jsonb_set(report, '{final,recommendation,confirmed}', 'true')  where id = %s", (rid,))
        conn.commit()
        assert jobs.narrative_for(conn, rid, cid)["recommendation"] == {"rating": "Halten", "rationale": None, "horizon_months": None, "confirmed": True}
        r = c.post("/v1/companies/wegwerf-ag/report-pdf", json={"research_job_id": rid})
        assert r.status_code == 202
        jid = r.json()["id"]
        assert c.get(f"/v1/report-pdf/{jid}").json()["status"] == "queued" and c.get(f"/v1/report-pdf/{jid}/download").status_code == 409
        j = jobs.claim(conn)
        assert j["id"] == jid and jobs.claim(conn) is None
        assert jobs.narrative_for(conn, rid, cid)["sections"] == {"swot": "Text"}
        jobs.finish(conn, jid, "../../etc/passwd", {"pages": 1})
        assert c.get(f"/v1/report-pdf/{jid}/download").status_code == 409                                             # only our own file names
        assert c.post("/v1/companies/wegwerf-ag/report-pdf", json={"overrides": {"base": {"margin": 9}}}).status_code == 422
        s = c.post("/v1/companies/wegwerf-ag/report-pdf/scenarios", json={}).json()
        assert s["type"] == "short" and s["missing"] == ["history"] and s["scenarios"] is None
        assert c.get("/v1/report-pdf/not-a-uuid").status_code == 404
        cost.cache_put("k1", "m", "answer", 1, 2)
        assert cost.cache_get("k1")["text"] == "answer" and cost.cache_get("k2") is None
        n = webresearch.store(conn, cid, [{"claim": "Satz", "quote": "q", "url": "https://example.org", "title": "T", "published": None}])
        assert n == 1 and "abgerufen am" in jobs.web_claims(conn, cid)[0]["date_label"]
        conn.execute("delete from companies where id = %s", (cid,))
        conn.execute("delete from ai_response_cache where key = 'k1'")
        conn.commit()


def test_grounding_is_the_same_check_as_before():
    assert grounding.check("Umsatz 5,0 billion [F1].", "[F1] revenue FY2025: 4,000,000,000 EUR", {"F1": {}})["unverified_numbers"] == ["5,0"]


def test_a_financial_company_with_gaps_in_revenue_still_gets_a_report():
    h = hist(revenue=[1000, None, 1100, None, 1180, None])
    doc, info = H.render(model("financial", v=h.v, financial="an insurer", ratios=[], equity_value={"missing": ["shares"]}), [])
    assert info["pages"] > 3 and "Ein Wert ist nicht berechnet" in doc


def test_warm_signal_reaches_the_report_service():
    """Opening the research page (it asks for scenarios) wakes the report service, so the click meets a running browser."""
    import psycopg

    from app.db import DSN
    from app.report_pdf import jobs as J
    try:
        listener = psycopg.connect(DSN, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("no database")
    with listener, psycopg.connect(DSN) as conn:
        listener.execute(f"listen {J.CHANNEL}")
        J.warm(conn)
        conn.commit()
        got = [n.payload for n in listener.notifies(timeout=5, stop_after=1)]
    assert got == [J.WARM]


def test_report_bullets_in_a_quote_become_punctuation():
    from app.qualitative.build import unbullet
    s = "plant wie folgt: > Umsatzerlöse: 1,35 bis 1,45 Mrd. € > EBITDA: 105 bis 125 Mio. € Die Marge > 8 % bleibt."
    assert unbullet(s) == "plant wie folgt: Umsatzerlöse: 1,35 bis 1,45 Mrd. €; EBITDA: 105 bis 125 Mio. € Die Marge > 8 % bleibt."


def test_a_new_layout_is_a_new_file():
    from app.report_pdf.data import evidence_hash
    m = {"a": 1}
    assert evidence_hash(m, [], "<p>alt</p>") != evidence_hash(m, [], "<p>neu</p>")
    assert evidence_hash(m, [], "<p>x</p>") == evidence_hash(m, [], "<p>x</p>")
