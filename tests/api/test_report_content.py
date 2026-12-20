"""Shared content object: structure for every company type, hypotheses, integrated plan, investment case, AI hypotheses, PDF agreement."""
from __future__ import annotations

import json
from datetime import date

import pytest

from app.qualitative import agents as AG
from app.report_content import build
from app.report_content import hypotheses as H
from app.report_content import metrics as M
from app.report_content import plan as PL
from app.report_pdf import planning as P
from tests.api.test_report_pdf import hist, params


def full_model(**over) -> dict:
    h, p = hist(), params()
    r = P.run(h, p)
    base = {"drivers": {k: r.drivers[k] for k in ("g0", "margin", "capex_pct")} | {"growth": p.growth, "beta": p.beta}, "rows": r.plan, "k": r.value["k"], "per_share": r.value["per_share"], "equity_value": r.value["equity_value"]}
    m = {"type": "full", "date": "2026-12-03", "company": {"id": "x", "slug": "t", "name": "Test AG", "country_code": "DE", "oics_code": "IN", "isin": None, "indices": []}, "currency": "EUR", "years": h.years, "v": h.v, "src": {}, "base": h.years[-1],
         "shares": 1e8, "price": {"close": 20.0, "date": "2026-12-01", "currency": "EUR"}, "missing": [], "limits": r.limits, "drivers": r.drivers, "params": {k: (x.isoformat() if isinstance(x, date) else x) for k, x in p.__dict__.items()},
         "scenarios": {"changed": {}, "items": {k: base for k in ("down", "base", "up")}}, "filings": {}, "segments": None, "peers": {"rows": []}, "market_view": {"dcf": {"k": 0.08, "per_share": 12.0}}}
    return {**m, **over}


def short_model() -> dict:
    return {"type": "short", "date": "2026-12-03", "company": {"id": "x", "slug": "t", "name": "Leer AG", "country_code": None, "oics_code": None, "isin": None, "indices": []}, "currency": None, "years": [], "v": {}, "src": {}, "base": None, "shares": None,
            "price": None, "missing": ["history"], "limits": [], "filings": {}, "segments": None}


def bank_model() -> dict:
    v = {"net_income_parent": {2023: 90e6, 2024: 100e6, 2025: 110e6}, "net_income": {2023: 90e6, 2024: 100e6, 2025: 110e6}, "equity_parent": {2023: 1e9, 2024: 1.05e9, 2025: 1.1e9}, "total_assets": {2023: 2e10, 2024: 2.1e10, 2025: 2.2e10}, "revenue": {2023: 3e8, 2024: 3e8, 2025: 3e8}}
    rows, eq = [], 1.1e9
    for t in range(1, 11):
        rows.append({"t": t, "roe": 0.1, "equity_open": eq, "earnings": eq * 0.1, "retained": eq * 0.01, "to_owners": eq * 0.09})
        eq += rows[-1]["retained"]
    e = {"missing": [], "items": {k: {"roe": 0.1, "idw": 12.0, "market": 13.0} for k in ("down", "base", "up")}, "rows": rows, "equity": 1.1e9, "growth": 0.01, "k_before": 0.09, "peers": {"rows": []}}
    return {**short_model(), "type": "financial", "years": [2023, 2024, 2025], "base": 2025, "v": v, "currency": "EUR", "price": {"close": 11.0, "date": "2026-12-01"}, "missing": [], "equity_value": e}


@pytest.mark.parametrize("m", [full_model(), bank_model(), short_model()], ids=["full", "financial", "short"])
def test_every_company_type_gets_the_five_chapters_and_three_to_five_hypotheses(m):
    c = build(m)
    assert [x["no"] for x in c["chapters"]] == [1, 2, 3, 4, 5] and [x["title"] for x in c["chapters"]][0] == "Unternehmensüberblick und Hypothesen"
    assert 3 <= len(c["hypotheses"]) <= 5 and all(x["sections"] for x in c["chapters"])
    for h in c["hypotheses"]:
        assert h["statement"] and h["why"] and h["threshold_text"] and h["horizon"] and h["status"] in H.STATUS and h["origin"] == "Regel"
    views = [b["view"] for x in c["chapters"] for s in x["sections"] for b in s["blocks"] if b["kind"] == "hypotheses"]
    assert views == ["intro", "evidence", "numbers", "result"]
    assert c["investment_case"]["recommendation"] is None and c["investment_case"]["thesis"]
    json.dumps(c, default=str)
    ids = {s["id"] for s in c["sources"]}
    assert all(r["s"] in ids for x in c["chapters"] for s in x["sections"] for b in s["blocks"] for r in b.get("refs") or [])


def test_missing_parts_are_named_not_filled():
    c = build(short_model())
    assert all(h["status"] == "not_testable" and h["missing"] for h in c["hypotheses"]) and c["plan"]["available"] is False
    assert any("Kurs" in g for g in c["gaps"]) and any("qualitative" in g for g in c["gaps"])
    assert c["investment_case"]["values"]["base"] is None and c["investment_case"]["for_gap"] == 3


@pytest.mark.parametrize("s,want", [({2023: .12, 2024: .13, 2025: .14}, "supported"), ({2023: .08, 2024: .09, 2025: .09}, "not_supported"), ({2023: .12, 2024: .12, 2025: .09}, "open"), ({2023: .08, 2024: .08, 2025: .12}, "open"), ({2025: .2}, "not_testable")])
def test_the_status_follows_from_the_numbers_alone(s, want):
    assert H.judge(s, 2025, ">=", 0.10)[0] == want


def test_the_balance_sheet_balances_and_cash_links_the_statements():
    pl = PL.integrated(full_model())
    assert pl["available"] and len(pl["rows"]) >= 5
    cash = pl["opening"]["cash"]
    for x in pl["rows"]:
        assert abs(x["diff"]) < 1e-3 and abs(x["cash"] - cash - x["d_cash"]) < 1e-3 and abs(x["fixed"] + x["nwc"] + x["cash"] + x["other"] - x["equity"]) < 1e-3
        cash = x["cash"]
    assert next(c for c in pl["checks"] if c["key"] == "balance")["ok"] and {d["line"] for d in pl["drivers"]} >= {"Umsatz", "EBIT", "Investitionen", "Dividende"}


def test_a_broken_plan_is_reported_not_hidden():
    m = full_model()
    m["scenarios"]["items"]["base"] = {**m["scenarios"]["items"]["base"], "rows": [{**x, "equity": x["equity"] + 1e7} for x in m["scenarios"]["items"]["base"]["rows"]]}
    assert next(c for c in PL.integrated(m)["checks"] if c["key"] == "balance")["ok"] is False


def test_the_plan_uses_the_rows_of_the_valuation():
    m = full_model()
    assert [x["revenue"] for x in PL.integrated(m)["rows"]] == [x["revenue"] for x in m["scenarios"]["items"]["base"]["rows"]]


def test_segments_only_when_their_revenue_adds_up():
    m = full_model()
    m["segments"] = {"label": "Feld", "year": m["base"], "items": [["A", 750e6], ["B", 500e6]], "filing_id": None, "page": None}
    assert len(PL.integrated(m)["segments"]["items"]) == 2
    m["segments"]["items"] = [["A", 100e6], ["B", 100e6]]
    assert PL.integrated(m)["segments"] is None


def test_the_bank_plan_is_built_on_equity_and_says_what_it_leaves_out():
    pl = PL.integrated(bank_model())
    assert pl["kind"] == "equity" and pl["checks"][0]["ok"] and not pl["checks"][1]["ok"]


def test_percent_signs_are_german_and_every_text_is_complete():
    c = json.dumps(build(full_model()), ensure_ascii=False, default=str)
    assert __import__("re").search(r"\d%", c) is None and "operating_cash_flow\"]" not in c


def test_ratios_without_inputs_are_missing():
    m = full_model()
    r = M.ratios(m)
    assert r["roic"] == {} and M.missing(m, r)["roic"] == ["total_debt"] and r["ebit_margin"][m["base"]] == pytest.approx(140 / 1250)


def test_no_recommendation_without_the_users_confirmation():
    for rec, want in ((None, None), ({"rating": "Kaufen", "confirmed": False}, None), ({"rating": "Kaufen", "confirmed": True}, "Kaufen")):
        c = build(full_model(narrative={"recommendation": rec}))
        got = c["investment_case"]["recommendation"]
        assert (got["rating"] if got else None) == want


EVS = [{"id": "E1", "kind": "quote", "text": "Revenue grew by 8.0 % in China.", "gid": "X1", "source": {"type": "filing"}}, {"id": "E2", "kind": "figure", "text": "EBIT-Marge: 2025: 11,2 %; Schnitt der 5 Jahre davor: 10,1 %.", "gid": "M1", "source": {"type": "table"}}]
GOOD = {"statement": "Die EBIT-Marge bleibt mindestens bei 10,1 %.", "why": "Die Marge wirkt auf jeden Euro Umsatz.", "measure": "ebit_margin", "op": ">=", "threshold": 0.101, "test": "", "horizon": "2026 bis 2028", "for": ["E2"], "against": ["E1"]}


@pytest.mark.parametrize("change,ok", [({}, True), ({"threshold": 0.2}, False), ({"against": []}, False), ({"against": ["E9"]}, False), ({"statement": "Die Marge steigt auf 37,5 %."}, False), ({"measure": "price"}, False)])
def test_ai_hypotheses_need_evidence_on_both_sides_and_a_threshold_from_it(change, ok):
    got = AG.check_hypotheses({"hypotheses": [{**GOOD, **change}]}, EVS)
    assert bool(got) is ok and (not ok or got[0]["for"] == ["M1"])


def test_ai_hypotheses_are_tested_by_the_same_rule():
    m = full_model()
    x = {**GOOD, "threshold": 0.101}
    m["qual"] = {"evidence": [], "chapters": [], "ai": {"hypotheses": [x, {**x, "statement": "Zweite Annahme."}, {**x, "statement": "Dritte Annahme."}]}, "events": [], "rules_matched": []}
    c = build(m)
    assert len(c["hypotheses"]) == 3 and all("KI" in h["origin"] and h["status"] == H.judge(M.ratios(m)["ebit_margin"], m["base"], ">=", 0.101)[0] for h in c["hypotheses"])


def test_the_short_pdf_shows_the_hypotheses_of_the_object():
    from app.report_pdf import html
    m = short_model()
    m.update(indices=[], esg=[], narrative=None, web=[], financial=None, price_issue="no_price")
    m["company"]["homepage_url"] = None
    m["content"] = build(m)
    doc, info = html.render(m, [])
    assert m["type"] == "short" and info["pages"] <= 14      # a profile without a value has no picture pages of chapters
    assert not any(t.startswith("Kapitel ") for _, t, _ in info["toc"])
    assert "Teil A" not in doc and "Teil B" not in doc
    for h in m["content"]["hypotheses"]:
        assert h["statement"] in doc and h["status_text"] in doc
