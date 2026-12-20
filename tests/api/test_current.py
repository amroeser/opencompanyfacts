"""One place for today's figures; roles; growth and margin paths; checks on every report. No database unless stated."""
from __future__ import annotations

from datetime import date

import pytest

from app import current, people, ttm
from app.report_content import hypotheses as HY
from app.report_content import plan as PL
from app.report_pdf import checks
from app.report_pdf import planning as P
from tests.api.test_report_pdf import hist, model, params


class Rows:
    def __init__(self, fy, rows, quarters):
        self.fy, self.rows, self.q = fy, rows, quarters

    def execute(self, sql, args=()):
        self.sql = sql
        return self

    def fetchone(self):
        return {"y": self.fy}

    def fetchall(self):
        if "company_ttm" in self.sql:
            return [{"c": c, "v": v, "period_end": date(2026, 7, 26), "fy_end": date(2026, 1, 25), "accession": "a"} for c, v in self.q.items()]
        return [{"code": c, "v": v, "currency": "USD", "period_end": date(2026, 1, 25)} for c, v in self.rows.items()]


FY = {"net_income_parent": 120.0, "net_income": 120.0, "revenue": 216.0, "operating_income": 130.0, "eps_diluted": 4.9, "equity_parent": 157.0, "total_assets": 207.0, "shares_outstanding": 24.3,
      "total_debt": 11.0, "cash": 10.6, "dividends_per_share": 0.04, "depreciation_amortisation": 2.8}
Q = {"net_income_parent": 193.0, "net_income": 193.0, "revenue": 303.0, "operating_income": 198.0, "eps_diluted": 7.91, "ebitda": 201.0, "revenue_py": 165.0}


def test_flows_are_never_mixed():
    c = current.load(Rows(2026, FY, Q), "x")
    assert c.basis == "ttm" and c.values["revenue"] == 303.0 and "depreciation_amortisation" not in c.values      # the quarters do not give it
    assert c.values["equity_parent"] == 157.0 and c.on["equity_parent"][0] == "fy"                                 # no complete quarter balance sheet
    r = current.ratios(c, 151.72)
    assert r["pe"]["value"] == pytest.approx(19.18, abs=0.01) and r["pe"]["basis"] == "ttm" and r["pb"]["basis"] == "fy"
    full = current.load(Rows(2026, FY, {**Q, "equity_parent": 229.0, "total_assets": 300.0, "shares_outstanding": 24.1}), "x")
    assert full.on["equity_parent"][0] == "quarter" and "cash" not in full.values and full.shares == 24.1
    assert current.load(Rows(2026, FY, {}), "x").basis == "fy"


def test_the_quarter_gives_more_and_the_year_before():
    def f(start, end, val, form="10-Q", filed="2026-08-27"):
        return {"start": start, "end": end, "val": val, "form": form, "filed": filed, "accn": "a"}
    rev = [f("2025-01-27", "2026-01-25", 216, "10-K"), f("2026-01-26", "2026-07-26", 178), f("2025-01-27", "2025-07-27", 91, filed="2025-08-27"),
           f("2024-01-29", "2025-01-26", 130, "10-K", "2025-02-20"), f("2024-01-29", "2024-07-28", 56, filed="2024-08-28")]
    assert ttm.trailing(rev)["value"] == 303 and ttm.trailing(rev, date(2025, 9, 1))["value"] == 165
    out = ttm.more({"Assets": {"units": {"USD": [{"end": "2026-07-26", "val": 300, "form": "10-Q", "filed": "2026-08-27"}]}}, "Revenues": {"units": {"USD": rev}},
                    "PaymentsToAcquireProductiveAssets": {"units": {"USD": rev}}}, date(2026, 7, 26), date(2026, 1, 25), "USD", None)
    assert out["total_assets"]["value"] == 300 and out["revenue_py"]["value"] == 165 and out["capex"]["value"] == 303


# ---------- plan ----------

def test_a_new_level_fades_instead_of_jumping():
    h = hist(ebit=[100, 110, 115, 400, 500, 700], profit_before_tax=[90, 100, 105, 390, 490, 690], income_tax=[25, 28, 30, 100, 120, 170], net_income=[65, 72, 75, 290, 370, 520], net_income_parent=[64, 71, 74, 289, 369, 519])
    d, _, limits = P.drivers(h, 0.01)
    rows = P.plan(h, d)
    m = [r["ebit"] / r["revenue"] for r in rows]
    assert abs(m[0] - 0.56) <= 0.06 and all(a >= b for a, b in zip(m, m[1:])) and m[-1] == pytest.approx(d["margin"])


def test_growth_above_the_cap_halves_and_ends_at_the_deduction():
    assert P.first_year_growth(0.10) == 0.10 and P.first_year_growth(0.35) == pytest.approx(0.25) and P.first_year_growth(3.0) == P.GROWTH_MAX
    g = P.growth_path(0.40, 0.01, 10)
    assert g[0] == pytest.approx(0.40) and all(a > b for a, b in zip(g, g[1:])) and g[-1] == pytest.approx(0.01)


def test_the_bridge_adds_up():
    h = hist()
    d, _, _ = P.drivers(h, 0.01)
    b = P.bridge(h, d, P.plan(h, d))
    assert sum(s["value"] for s in b["steps"]) == pytest.approx(b["end"]) and abs(b["rest"]) < 1


def test_four_quarters_are_not_a_fiscal_year():
    h = hist()
    k = P.Period(2026, "LTM 06/2026")
    h.years = [*h.years, k]
    h.v["revenue"][k] = 1400e6
    h.ltm = {"end": date(2026, 6, 30), "frac": 0.5, "py": {"revenue": 1200e6}}
    assert h.growth("revenue", k) == pytest.approx(1400 / 1200 - 1) and h.time(k) == 2025.5 and f"{k}" == "LTM 06/2026" and k == 2026


def test_gains_on_investments_are_not_planned():
    h = hist(profit_before_tax=[110, 120, 125, 110, 150, 400], interest_income=[5] * 6, interest_expense=[2] * 6)
    d, _, limits = P.drivers(h, 0.01)
    assert "finance_gains" in limits and d["finance"] == pytest.approx(3e6)


def test_the_plan_never_runs_out_of_cash():
    m = model()
    m["drivers"] = {**m["drivers"], "nwc_pct": 0.9}
    p = PL.integrated(m)
    assert all(r["cash"] >= 0 and abs(r["diff"]) < 1 for r in p["rows"]) and any(r["debt"] > 0 for r in p["rows"])


# ---------- checks ----------

def test_checks_hold_back_a_value_that_does_not_add_up():
    m = model()
    assert not [x for x in checks.run(m) if x["level"] == "hold"]
    m["value"] = {**m["value"], "operating": m["value"]["operating"] * 2}
    rebuilt = []
    checks.apply(m, rebuilt.append)
    assert m["type"] == "short" and m["missing"] == ["check_failed"] and rebuilt


def test_checks_find_a_ratio_that_differs_from_the_company_page():
    m = model(now={"pe": {"value": 30.7, "basis": "fy", "end": "2026-01-25"}})
    assert any(x["key"] == "app_differs" for x in checks.run(m, {"pe": 19.2})) and not any(x["key"] == "app_differs" for x in checks.run(m, {"pe": 30.7}))


# ---------- roles ----------

@pytest.mark.parametrize("role,want", [("Chief Executive Officer", people.CEO), ("President and CEO", people.CEO), ("EVP & Chief Financial Officer", people.CFO), ("CEO Worldwide Amazon Stores", None),
                                       ("Chief Executive Officer, Southern Nuclear", None), ("Chief Operating Officer", None), ("", None)])
def test_only_the_head_of_the_whole_company_is_the_head(role, want):
    assert people.top_role(role) == want


def test_one_person_one_top_role_and_filings_before_wikidata():
    ps = {"k": {"name": "Colette Kress", "roles": [("Chief Executive Officer", "wikidata", None), ("EVP & Chief Financial Officer", "sec_form345", None)]},
          "h": {"name": "Jensen Huang", "roles": [("President and CEO", "sec_form345", None)]}}
    people.settle(ps)
    assert [people.top_role(r[0]) for r in ps["k"]["roles"]] == [people.CFO] and [people.top_role(r[0]) for r in ps["h"]["roles"]] == [people.CEO]
    alone = {"j": {"name": "Hubert Joly", "roles": [("Chief Executive Officer", "wikidata", None)]}, "c": {"name": "Disclosure Committee", "roles": [("Chief Executive Officer", "annual_report", None)]}}
    people.settle(alone)
    assert alone["j"]["roles"] == [] and alone["c"]["roles"] == []
    two = {"a": {"name": "Ann Archer", "roles": [("CEO", "sec_form345", None)]}, "b": {"name": "Bob Baker", "roles": [("CEO", "sec_form345", None)]}}
    people.settle(two)
    assert not two["a"]["roles"] and not two["b"]["roles"]       # unsure: no role


# ---------- hypotheses ----------

def test_a_quote_fits_by_topic_and_direction_and_is_used_once():
    assert HY.fits("margin", "evidence_against", "Rising costs put pressure on our margins.") and not HY.fits("margin", "evidence_for", "Rising costs put pressure on our margins.")
    assert not HY.fits("cash", "evidence_against", "A cyberattack could harm our reputation.")
    qual = {"evidence": [{"id": "E1", "text": "Higher costs put pressure on margins and demand declines."}], "chapters": [{"blocks": [{"key": "competition", "items": ["E1"]}]}]}
    used: set = set()
    hs = [{"driver": "margin", "evidence_for": [], "evidence_against": []}, {"driver": "growth", "evidence_for": [], "evidence_against": []}]
    for h in hs:
        HY.link(h, qual, used)
    assert hs[0]["evidence_against"] == ["E1"] and hs[1]["evidence_against"] == []


def test_the_growth_test_is_not_above_the_plan():
    m = model()
    r = {"growth": {y: 0.6 for y in range(2020, 2026)}}
    h = next(x for x in HY.by_rule(m, r, None) if x["measure"] == "growth")
    assert h["threshold"] < 0.15


def test_no_scenario_is_missing_or_out_of_order_when_growth_costs_value():
    h, p = hist(ppe=[3000] * 6, total_debt=[0] * 6), params()
    d, _, _ = P.drivers(h, p.growth)
    s = P.scenarios(h, d, p, 0.15)
    v = [s["items"][k]["per_share"] for k in P.SCENARIOS]
    assert None not in v and v == sorted(v)
