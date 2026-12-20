"""Last four quarters from 10-K and 10-Q facts (the Nvidia case: fiscal year ends in January)."""
from datetime import date

from app import ttm


def rec(start, end, val, form="10-Q", filed="2026-08-26"):
    return {"start": start, "end": end, "val": val, "form": form, "filed": filed, "accn": "a-" + filed, "fy": 2027, "fp": "Q2"}


YEAR = ("2025-01-27", "2026-01-25")
NOW = ("2026-01-26", "2026-07-26")
BEFORE = ("2025-01-27", "2025-07-27")


def facts(**kw):
    return {"facts": {"us-gaap": kw}}


def three(a, b, c):
    return [rec(*YEAR, a, "10-K", "2026-02-25"), rec(*NOW, b), rec(*BEFORE, c)]


SH = {"WeightedAverageNumberOfDilutedSharesOutstanding": {"units": {"shares": [rec("2026-04-27", "2026-07-26", 24285)]}}}


def test_year_plus_current_months_less_the_same_months_before():
    t = ttm.trailing(three(120067, 118010, 45197))
    assert t["value"] == 192880 and t["end"] == date(2026, 7, 26) and t["fy_end"] == date(2026, 1, 25)


def test_nothing_without_all_three_parts():
    assert ttm.trailing([rec(*YEAR, 1, "10-K"), rec(*NOW, 1)]) is None
    assert ttm.trailing([rec(*YEAR, 1, "10-K")]) is None


def test_a_proxy_statement_is_not_a_report_and_a_restatement_wins():
    recs = [rec(*YEAR, 999, "DEF 14A", "2026-05-12")] + three(100, 60, 40) + [rec(*BEFORE, 45, "10-Q", "2026-09-01")]
    assert ttm.trailing(recs)["value"] == 115


def test_eps_is_checked_against_net_income_and_shares():
    ni = {"NetIncomeLoss": {"units": {"USD": three(120067, 118010, 45197)}}}
    good = ttm.compute(facts(**ni, **SH, EarningsPerShareDiluted={"units": {"USD/shares": three(4.9, 4.85, 1.84)}}))
    assert round(good["eps_diluted"]["value"], 2) == 7.91
    split = ttm.compute(facts(**ni, **SH, EarningsPerShareDiluted={"units": {"USD/shares": three(49.0, 4.85, 18.4)}}))
    assert round(split["eps_diluted"]["value"], 2) == round(192880 / 24285, 2)
    alone = ttm.compute(facts(**ni, EarningsPerShareDiluted={"units": {"USD/shares": three(4.9, 4.85, 1.84)}}))
    assert "eps_diluted" not in alone


def test_ebitda_needs_operating_income_and_depreciation_of_the_same_months():
    ni = {"NetIncomeLoss": {"units": {"USD": three(100, 60, 40)}}}
    op = {"OperatingIncomeLoss": {"units": {"USD": three(130, 80, 50)}}}
    assert "ebitda" not in ttm.compute(facts(**ni, **op))


def test_apply_replaces_only_earnings_and_names_the_period():
    q = {"values": {"eps_diluted": 7.91, "net_income": 192880.0}, "end": date(2026, 7, 26)}
    f, on = ttm.apply({"eps_diluted": 4.9, "net_income": 120067.0, "total_equity": 5.0, "ebitda": 9.0}, q)
    assert f == {"eps_diluted": 7.91, "net_income": 192880.0, "total_equity": 5.0, "ebitda": 9.0} and on == {"pe": date(2026, 7, 26)}
    assert ttm.apply({"eps_diluted": 4.9}, {}) == ({"eps_diluted": 4.9}, {})
