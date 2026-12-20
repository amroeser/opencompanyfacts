"""Rules of the report's calculation: dated parameters, gap filling, capital need, equity model, finance arm, market view. No database."""
from __future__ import annotations

from datetime import date

import pytest

from app.report_pdf import inputs, market_view, shares_text
from app.report_pdf import planning as P
from app.valuation import beta_source, capital_market, equity_model, finance_arm, idw, standards
from tests.api.test_report_pdf import YEARS, hist, params


@pytest.mark.parametrize("on,after,before", [(date(2025, 9, 21), (0.05, 0.065), (0.06, 0.08)), (date(2025, 9, 22), (0.045, 0.0575), (0.0525, 0.0675)),
                                             (date(2026, 10, 18), (0.045, 0.0575), (0.0525, 0.0675)), (date(2026, 12, 3), (0.04, 0.0525), (0.045, 0.06))])
def test_the_recommendation_of_the_valuation_date_applies(on, after, before):
    r = capital_market.faub_mrp(on)
    assert tuple(r["after_personal_tax"]) == after and tuple(r["before_personal_tax"]) == before and r["url"].startswith("https://www.idw.de/")
    assert standards.faub_range(on)["after_personal_tax"] == after


def test_no_recommendation_before_the_first_stored_one():
    with pytest.raises(LookupError):
        capital_market.faub_mrp(date(2010, 1, 1))
    assert capital_market.idw_s1(date(2026, 4, 7))["label"].endswith("2008") and capital_market.idw_s1(date(2026, 4, 8))["label"].endswith("2026")


def test_the_value_can_be_recomputed_by_hand():
    """Independent of the module: discount the owners' flows and the perpetuity with plain arithmetic."""
    r = P.run(hist(), params(base_rate=0.0375, mrp=0.04625, beta=1.2))
    v, sd, sg = r.value, 0.26375, 0.131875
    k = 0.0375 * (1 - sd) + 1.2 * 0.04625
    pv = sum((x["dividends"] * (1 - sd) + x["attributed"] * (1 - sg)) / (1 + k) ** i for i, x in enumerate(r.plan, 1))
    last = r.plan[-1]
    e = (last["earnings"] + last["lasting_adj"]) * 1.01 - 0.01 * last["capital"]
    tv = e * (0.5 * (1 - sd) + 0.5 * (1 - sg)) / (k - 0.01 * (1 - sg))
    assert v["k"] == pytest.approx(k)
    assert v["equity_value"] == pytest.approx((pv + tv / (1 + k) ** len(r.plan)) * (1 + k) ** (182 / 365), rel=1e-9)


def test_growth_costs_capital_and_fast_growers_get_a_transition():
    d = {"g0": 0.10, "g_end": 0.01}
    assert P.horizon(d) == 10 and P.horizon({"g0": 0.015, "g_end": 0.01}) == 5
    base = P.drivers(hist(ppe=[400] * 6, total_debt=[0] * 6), 0.01)[0]
    lo, hi = (P.value(P.plan(hist(), {**base, "assets_pct": a}), params())["equity_value"] for a in (0.2, 1.0))
    assert hi < lo


def test_growth_without_profit_does_not_create_value():
    """Return on new capital below the cost of equity: more growth must lower the value."""
    h = hist(ppe=[3000] * 6, total_debt=[0] * 6)
    d = P.drivers(h, 0.01)[0]
    slow, fast = (P.value(P.plan(h, {**d, "g0": g}, 10), params())["equity_value"] for g in (0.01, 0.08))
    assert fast < slow


def test_a_shortfall_is_paid_in_by_the_owners():
    h = hist(ppe=[9000] * 6, total_debt=[0] * 6)
    d = P.drivers(h, 0.01)[0]
    v = P.value(P.plan(h, {**d, "g0": 0.10}), params())
    assert v["paid_in"] > 0


def test_a_fall_from_a_peak_is_not_a_trend():
    d = P.drivers(hist(revenue=[1000, 1000, 1800, 1600, 1300, 1250]), 0.01)[0]
    assert d["g0"] == 0.0
    d = P.drivers(hist(revenue=[2000, 1900, 1800, 1700, 1600, 1500]), 0.01)[0]
    assert d["g0"] < -0.04


def test_one_large_impairment_is_not_the_usual_level():
    h = hist(impairment_loss=[2, 2, 2, 2, 2, 60], ebit=[100, 110, 115, 100, 130, 80])
    assert P.impairment_years(h) == {2025: pytest.approx(58e6)}
    assert P.impairment_years(hist(impairment_loss=[20] * 6)) == {}


def test_amortisation_of_purchases_is_released_only_in_the_lasting_result():
    h = hist(goodwill=[500] * 6, intangible_assets=[400] * 6, ppe=[300] * 6, right_of_use_assets=[50] * 6, current_lease_liabilities=[10] * 6,
             d_and_a=[120] * 6, capex=[60] * 6, total_debt=[0] * 6)
    d = P.drivers(h, 0.01)[0]
    assert 0 < d["excess_da"] <= 0.15 * 400 / 1250 + 1e-9
    assert P.drivers(hist(d_and_a=[120] * 6, capex=[60] * 6), 0.01)[0]["excess_da"] == 0      # no purchases stored: nothing is released


def test_minimum_tax_only_in_the_lasting_result():
    h = hist(income_tax=[5] * 6)
    d = {**P.drivers(h, 0.01)[0], "minimum_tax": 0.15}
    rows = P.plan(h, d)
    assert rows[0]["tax"] == pytest.approx(rows[0]["ebt"] * d["tax"]) and rows[-1]["lasting_adj"] < 0


def test_the_gain_of_the_value_is_taxed_in_the_terminal_phase():
    kw = dict(earnings=[100.0], payout=[0.5], base_rate=0.0375, beta=1.0, mrp=0.04625, growth=0.01)
    a, b = idw.ertragswert(idw.IdwInputs(**kw)), idw.ertragswert(idw.IdwInputs(**kw, tax_growth_gains=True))
    assert b["terminal"]["value_at_n"] < a["terminal"]["value_at_n"]
    assert idw.ertragswert(idw.IdwInputs(**kw, equity_book_n=-500.0))["terminal"]["growth_retention"] == 0      # negative equity is no source of money


# ---------- gaps ----------

def filled(raw: dict, stat=0.3, text=None, **over):
    h = hist(**over)
    src: dict = {}
    h.v.setdefault("shares", {})
    lim = inputs.fill(h, src, lambda c, y: raw.get((c, y)), stat, text)
    return h, lim, src


def test_tax_and_profit_before_tax_are_identities():
    h, lim, src = filled({}, income_tax=[None] * 6)
    assert h.get("income_tax", 2025) == pytest.approx(36e6) and src["income_tax"][2025]["method"] == "derived" and "tax_statutory" not in lim
    h, _, _ = filled({}, profit_before_tax=[None] * 6)
    assert h.get("profit_before_tax", 2025) == pytest.approx(130e6)


def test_a_wrong_sign_is_proven_by_three_figures():
    h, _, _ = filled({}, profit_before_tax=[90, 100, 105, 90, 120, -20], income_tax=[25, 28, 30, 26, 34, 6], net_income=[65, 72, 75, 64, 86, -14])
    assert h.get("income_tax", 2025) == pytest.approx(-6e6)


def test_discontinued_business_does_not_become_a_tax():
    h, _, _ = filled({("profit_continuing", 2025): 94e6}, income_tax=[25, 28, 30, 26, 34, None], net_income=[65, 72, 75, 64, 86, 20])
    assert h.get("income_tax", 2025) == pytest.approx(36e6)


def test_losses_get_the_statutory_rate_and_say_so():
    h, lim, _ = filled({}, profit_before_tax=[90, 100, 105, -10, -20, -30], income_tax=[25, 28, 30, 1, 1, 1], net_income=[65, 72, 75, -11, -21, -31])
    assert "tax_statutory" in lim
    assert "tax" in P.drivers(h, 0.01)[1] and "tax" not in P.drivers(h, 0.01, 0.3)[1]


def test_minorities_and_equity():
    h, lim, _ = filled({("net_income_nci", 2025): 4e6}, net_income_parent=[64, 71, 74, 63, 85, None])
    assert h.get("net_income_parent", 2025) == pytest.approx(90e6) and "minority_estimated" not in lim
    h, lim, _ = filled({("nci", 2025): 14.2e6, ("total_equity", 2025): 710e6}, net_income_parent=[64, 71, 74, 63, 85, None])
    assert h.get("net_income_parent", 2025) == pytest.approx(94e6 * 0.98) and "minority_estimated" in lim
    assert h.get("equity_parent", 2025) == pytest.approx(695.8e6)
    h, _, _ = filled({("net_income_nci", 2025): 80e6}, net_income_parent=[64, 71, 74, 63, 85, None])
    assert h.get("net_income_parent", 2025) is None        # a minority larger than half of the profit is not believed


def test_shares_from_eps_need_a_second_opinion_when_there_is_one():
    h, lim, _ = filled({("eps_basic", 2025): 0.93})
    assert h.get("shares", 2025) == pytest.approx(1e8) and "shares_implied" in lim
    h, lim, _ = filled({("eps_basic", 2025): 930.0, ("shares_outstanding", 2024): 1e8})      # wrong unit of the EPS
    assert h.get("shares", 2025) is None
    h, lim, _ = filled({("eps_basic", 2025): 0.05})
    assert h.get("shares", 2025) is None                    # too coarse
    hit = {"count": 1e8, "filing_id": "f", "page": 3}
    h, lim, _ = filled({}, text=lambda: hit)
    assert h.get("shares", 2025) == 1e8 and "shares_text" in lim
    h, lim, _ = filled({("eps_basic", 2025): 0.2}, text=lambda: hit)
    assert h.get("shares", 2025) is None                    # the report's number does not fit the earnings per share


@pytest.mark.parametrize("text,want", [
    ("Das Grundkapital beträgt 48,0 Mio. Euro und ist eingeteilt in 102.000.000 auf den Inhaber lautende Stückaktien.", [102000000]),
    ("The share capital is divided into 54,000,000 ordinary shares and 48,000,000 preferred shares.", [102000000]),
    ("The share capital is divided into 18,760,000 no-par shares, of which 10,160,000 common shares and 8,600,000 preferred shares.", [18760000]),
    ("Das Grundkapital ist eingeteilt in 10.160.000 Aktien, darunter Vorzugsaktien.", []),
    ("The Board consists of 12 members holding shares.", []),
])
def test_share_capital_sentence(text, want):
    assert shares_text.counts(text) == want


# ---------- equity model ----------

KW = dict(base_rate=0.0375, beta=1.0, mrp_after=0.04625, mrp_before=0.0525, payout=0.5)


def test_return_equal_to_cost_is_worth_the_book():
    assert equity_model.run(1000.0, 0.09, **KW)["market"] == pytest.approx(1000.0)


def test_excess_return_fades_and_a_low_return_stays_low():
    hi, lo = equity_model.run(1000.0, 0.15, **KW), equity_model.run(1000.0, 0.05, **KW)
    assert hi["market"] > 1000 > lo["market"] > 0 and hi["rows"][-1]["roe"] == pytest.approx(0.09) and lo["rows"][-1]["roe"] == 0.05
    with pytest.raises(ValueError):
        equity_model.run(1000.0, 0.005, **KW)


# ---------- finance arm ----------

TABLE = [["Revenue", "132,214", "145,594", "107,589", "120,511", "24,625", "25,083"], ["Cost of sales", "-109,881", "-117,018", "-87,067", "-94,264", "-22,814", "-22,754"],
         ["EBIT", "5,820", "13,599", "5,130", "12,465", "690", "1,134"], ["Equity", "94,240", "93,630", "82,187", "80,268", "12,053", "13,362"]]


def test_a_split_must_add_up():
    t = finance_arm.split_table(TABLE)
    assert t["EBIT"][0] == (5820.0, 5130.0, 690.0)
    assert finance_arm.split_table([[r[0], r[1], r[2], r[3], r[4], "1", "2"] for r in TABLE]) is None
    assert finance_arm.number("(1.234)") == -1234 and finance_arm.number("–") is None


# ---------- market view, beta ----------

def test_market_view_has_no_investor_tax():
    r = P.run(hist(), params(base_rate=0.0375, mrp=0.04625))
    d = market_view.dcf(r.plan, base_rate=0.0375, beta=1.0, mrp_before=0.0525, days=182, shares=1e8)
    assert d["k"] == pytest.approx(0.09)
    k, g, last = 0.09, d["growth"], r.plan[-1]
    pv = sum((x["earnings"] - x["need"]) / (1 + k) ** i for i, x in enumerate(r.plan, 1))
    tv = ((last["earnings"] + last["lasting_adj"]) * (1 + g) - g * last["capital"]) / (k - g) / (1 + k) ** len(r.plan)
    assert d["equity_value"] == pytest.approx((pv + tv) * (1 + k) ** (182 / 365))


def test_peers_that_do_not_agree_give_no_multiple():
    def peers(xs):
        return [{"name": str(i), "market_cap": x, "net_income": 1.0} for i, x in enumerate(xs)]
    t = {"net_income": 10.0}
    assert "pe" in market_view.multiples(peers([10, 11, 12, 13]), t, 1.0, None)
    assert market_view.multiples(peers([2, 3, 30, 45]), t, 1.0, None) == {} and market_view.multiples(peers([10, 11, 12]), t, 1.0, None) == {}


def test_market_returns_are_turned_into_the_currency_of_the_share():
    r = beta_source.to_currency({"2026-01": 0.10, "2025-11": 0.5}, {"2025-12": 1.0, "2026-01": 0.9})
    assert r == {"2026-01": pytest.approx(-0.01)}


def test_history_years_are_the_test_years():
    assert YEARS[-1] == 2025


def test_confident_growth_from_history_stays_within_the_stated_limits():
    # adesso 2025: yearly rates of 20-30 % made a confident case of 21.4 % while the report names −10 % to +15 %
    from app.report_pdf import planning as PL
    d = {"yoy": [0.28, 0.25, 0.22, 0.13, -0.2], "all_margins": [0.05] * 5, "all_capex": [0.02] * 5, "g0": 0.12, "margin": 0.05,
         "margin0": 0.05, "capex_pct": 0.02, "rules": []}
    sc = PL.scenario_inputs(d, PL.Params(base_rate=0.03, mrp=0.055, beta=1.0), None)
    assert sc["up"]["g0"] == 0.15 and sc["base"]["g0"] == 0.12 and sc["down"]["g0"] >= -0.10
    fast = PL.scenario_inputs({**d, "g0": 0.18}, PL.Params(base_rate=0.03, mrp=0.055, beta=1.0), None)
    assert fast["up"]["g0"] == 0.18      # never below the base


def test_confident_margin_after_years_of_decline_is_not_the_old_level():
    # adesso 2025: base 2.6 % (the margin fell for years), confident case 5.35 % = the level of years ago; 16 to 95 EUR per share
    from app.report_pdf import planning as PL
    p = PL.Params(base_rate=0.03, mrp=0.055, beta=1.0)
    d = {"yoy": [0.1] * 5, "all_margins": [0.07, 0.06, 0.055, 0.05, 0.04, 0.026], "all_capex": [0.02] * 6, "g0": 0.08, "margin": 0.026,
         "margin0": 0.028, "capex_pct": 0.02, "rules": ["margin_trend"]}
    sc = PL.scenario_inputs(d, p, None)
    assert sc["up"]["margin"] == pytest.approx(0.026 / 0.75)
    assert PL.scenario_inputs({**d, "margin0": 0.04}, p, None)["up"]["margin"] == 0.04      # the last twelve months may show more
    assert PL.scenario_inputs({**d, "rules": []}, p, None)["up"]["margin"] > 0.05          # no trend: the upper quarter of all years


def test_a_tax_rate_far_above_the_statutory_one_moves_to_it():
    h = hist(income_tax=[60] * 6)
    d, _, lim = P.drivers(h, 0.01, 0.30)
    assert d["tax0"] > 0.35 and d["tax"] == pytest.approx(0.30) and "tax_converges" in lim
    rows = P.plan(h, d)
    rates = [r["tax_rate"] for r in rows]
    assert rates[0] > rates[-1] and rates[-1] == pytest.approx(0.30) and all(a >= b for a, b in zip(rates, rates[1:]))
    d2, _, lim2 = P.drivers(hist(), 0.01, 0.30)      # a usual rate stays as it is
    assert d2["tax"] == d2["tax0"] and "tax_converges" not in lim2


def test_three_years_in_one_direction_are_a_trend():
    assert P.margin_level([0.0196, 0.0238, 0.0345], [0.097, 0.053, 0.0196, 0.0238, 0.0345]) == (0.0345, "margin_trend")
    assert P.margin_level([0.10, 0.08, 0.06], [0.10, 0.08, 0.06]) == (0.06, "margin_trend")
    assert P.margin_level([0.10, 0.08, 0.09], [0.10, 0.08, 0.09])[1] is None
