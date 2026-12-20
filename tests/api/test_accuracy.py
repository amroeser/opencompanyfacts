"""Track record (app/accuracy, app/routers/accuracy.py): Wilson intervals and the minimum count, consensus against the
first published figure, guidance published after the figures, signal rules and their outcome, and one company end to end
against the test database (skipped without the accuracy tables)."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.accuracy import MIN_N, add_months, median, share, wilson
from app.accuracy import consensus as C
from app.accuracy import guidance as G
from app.accuracy import signals as SG
from app.accuracy import summary as S

UTC = timezone.utc
TODAY = date(2026, 12, 13)


# ───────────────────────── shares ─────────────────────────

def test_wilson_interval_known_values():
    assert wilson(0, 0) is None
    lo, hi = wilson(50, 100)
    assert round(lo, 4) == 0.4038 and round(hi, 4) == 0.5962
    lo, hi = wilson(0, 30)                      # no hits: the interval still has width, unlike p ± z·se
    assert lo == 0.0 and 0.11 < hi < 0.12
    lo, hi = wilson(30, 30)
    assert hi == 1.0 and 0.88 < lo < 0.89


def test_no_percentage_below_the_minimum_count():
    s = share(20, MIN_N - 1)
    assert s["rate"] is None and s["ci_low"] is None and s["enough"] is False and (s["k"], s["n"]) == (20, MIN_N - 1)
    s = share(20, MIN_N)
    assert s["enough"] and round(s["rate"], 4) == round(20 / MIN_N, 4) and s["ci_low"] < s["rate"] < s["ci_high"]


def test_add_months_and_median():
    assert add_months(date(2025, 8, 31), 6) == date(2026, 2, 28)
    assert add_months(date(2023, 8, 31), 6) == date(2024, 2, 29)
    assert add_months(date(2025, 3, 13), 12) == date(2026, 3, 13)
    assert median([3.0, 1.0, 2.0]) == 2.0 and median([1.0, 2.0]) == 1.5 and median([]) is None


# ───────────────────────── consensus ─────────────────────────

def first(value, reported_on=date(2024, 3, 14), currency="EUR", code="revenue"):
    return {"value": value, "currency": currency, "reported_on": reported_on, "filing_id": None, "code": code}


def val(metric="revenue", label="Revenue", unit="€ million", mean=20000.0, fy=2023, period="FY", as_of=date(2024, 1, 20)):
    return {"metric": metric, "label": label, "unit": unit, "mean": mean, "fiscal_year": fy, "period": period, "as_of": as_of}


def test_surprise_against_the_first_published_figure():
    r = C.resolve(val(), first(21e9), None, TODAY)
    assert r["status"] == "resolved" and r["scale"] == 1e6 and r["scale_basis"] == "unit"
    assert round(r["surprise_pct"], 6) == 5.0 and r["direction"] == "beat" and round(r["abs_error"]) == 1e9
    assert round(r["abs_pct_error"], 4) == round(1e9 / 21e9 * 100, 4)
    r = C.resolve(val(mean=20000.0), first(20.1e9), None, TODAY)             # +0.5 %: in line
    assert r["direction"] == "inline"
    r = C.resolve(val(metric="capex", label="Capex"), first(21e9, code="capex_total"), None, TODAY)
    assert r["direction"] == "above"                                          # costs: above / below, not beat / miss


def test_consensus_dated_on_or_after_the_report_is_no_forecast():
    assert C.resolve(val(as_of=date(2024, 3, 14)), first(21e9), None, TODAY) is None
    assert C.resolve(val(as_of=date(2024, 5, 1)), first(21e9), None, TODAY) is None


def test_void_rules():
    assert C.resolve(val(label="Adj. EBIT", metric="ebit"), first(2e9), None, TODAY)["void_reason"].startswith("adjusted")
    assert C.resolve(val(label="EBIT before special items", metric="ebit"), first(2e9), None, TODAY)["status"] == "void"
    assert C.resolve(val(label="EBIT - operativ", metric="ebit"), first(2e9), None, TODAY)["status"] == "void"
    assert C.resolve(val(label="EPS reported No of Est.", metric="eps", unit=None, mean=8), first(3.0), None, TODAY)["status"] == "void"
    assert "not an amount" in C.resolve(val(unit="m unit cases"), first(21e9), None, TODAY)["void_reason"]
    assert "currency" in C.resolve(val(unit="£m"), first(21e9), None, TODAY)["void_reason"]
    assert "scale" in C.resolve(val(unit=None), first(21e9), None, TODAY)["void_reason"]
    assert "factor" in C.resolve(val(mean=2000.0), first(21e9), None, TODAY)["void_reason"]
    assert C.resolve(val(mean=None), first(21e9), None, TODAY)["void_reason"] == "no consensus mean"


def test_scale_from_the_prior_year_known_on_the_consensus_date():
    r = C.resolve(val(unit=None, mean=20080.0), first(20.5e9), 19.4e9, TODAY)
    assert r["status"] == "resolved" and r["scale"] == 1e6 and r["scale_basis"] == "prior_year"
    assert C.scale_from_prior(12.0, 11.5e9) == 1e9 and C.scale_from_prior(5.0, 11.5e9) == 1e9
    assert C.scale_from_prior(12.0, None) is None


def test_per_share_pence_and_cents():
    r = C.resolve(val(metric="eps", label="Adjusted EPS (p)", unit=None, mean=202.0), first(2.1, currency="GBP", code="eps_diluted"), None, TODAY)
    assert r["status"] == "void"                                              # adjusted: void before any scale question
    r = C.resolve(val(metric="eps", label="EPS (p)", unit=None, mean=202.0), first(2.1, currency="GBP", code="eps_diluted"), None, TODAY)
    assert r["status"] == "resolved" and r["scale"] == 0.01 and round(r["consensus_mean"], 2) == 2.02
    r = C.resolve(val(metric="eps", label="EPS", unit=None, mean=202.0), first(2.1, currency="GBP", code="eps_diluted"), None, TODAY)
    assert r["status"] == "resolved" and r["scale_basis"] == "minor_unit"     # pence quoted without saying so
    r = C.resolve(val(metric="eps", label="EPS reported (in EUR)", unit="EUR", mean=2.72), first(2.80, code="eps_diluted"), None, TODAY)
    assert r["status"] == "resolved" and r["scale"] == 1.0 and r["direction"] == "beat"


def test_pending_and_overdue():
    r = C.resolve(val(fy=2026, as_of=date(2026, 11, 1)), None, None, TODAY)
    assert r["status"] == "pending" and r["consensus_mean"] == 20000.0 * 1e6
    assert C.resolve(val(fy=2024, as_of=date(2024, 6, 1)), None, None, TODAY)["status"] == "void"


def test_latest_snapshot_before_the_report_counts():
    rows = [{"metric": "revenue", "fiscal_year": 2023, "period": "FY", "as_of": date(2023, 11, 1), "status": "resolved", "n_analysts": 20, "label": "a"},
            {"metric": "revenue", "fiscal_year": 2023, "period": "FY", "as_of": date(2024, 2, 1), "status": "resolved", "n_analysts": 5, "label": "a"},
            {"metric": "revenue", "fiscal_year": 2023, "period": "FY", "as_of": date(2024, 2, 1), "status": "void", "n_analysts": 30, "label": "b"},
            {"metric": "eps", "fiscal_year": 2023, "period": "FY", "as_of": date(2023, 11, 1), "status": "pending", "n_analysts": None, "label": "c"}]
    C.mark_last(rows)
    assert [r["last_before_report"] for r in rows] == [False, True, False, True]


def test_unit_words():
    assert C.scale_from_text("Million €", "Sales", False) == (1e6, "unit")
    assert C.scale_from_text(None, "Revenue (£m)", False) == (1e6, "unit")
    assert C.scale_from_text("EUR bn", None, False) == (1e9, "unit")
    assert C.scale_from_text("TEUR", None, False) == (1e3, "unit")
    assert C.scale_from_text("EUR", "Sales", False) == (None, None)
    assert C.currencies_named("€m", "Revenue") == {"EUR"} and C.currencies_named(None, "Revenue (£m)") == {"GBP"}
    assert C.currencies_named("m", "Sales") is None


# ───────────────────────── guidance ─────────────────────────

def test_guidance_published_after_the_figures_is_void():
    s = {"id": "x", "company_id": "c", "metric": "revenue", "fiscal_year": 2024, "published_at": datetime(2025, 3, 20, tzinfo=UTC)}
    chk = {"status": "within", "label": "met", "actual": 1.0, "rule": "range"}
    o = G.outcome(s, chk, date(2025, 3, 13))
    assert o["status"] == "void" and o["label"] is None and "after the report" in o["reason"]
    o = G.outcome({**s, "published_at": datetime(2024, 3, 14, tzinfo=UTC)}, chk, date(2025, 3, 13))
    assert o["status"] == "within" and o["label"] == "met"
    o = G.outcome(s, {"status": "pending", "reason": "not yet"}, None)
    assert o["status"] == "pending"


def test_guidance_stats_counts_only_below_the_minimum():
    rows = [{"metric": "revenue", "status": "within", "label": "met"}] * 10 + [{"metric": "revenue", "status": "above", "label": "beat"}] * 5 \
        + [{"metric": "capex", "status": "below", "label": "below"}] * 3 + [{"metric": "revenue", "status": "pending", "label": None}]
    st = S.guidance_stats(rows)
    assert (st["checked"], st["met"], st["beat"], st["below"], st["pending"]) == (18, 10, 5, 3, 1)
    assert st["met_share"]["rate"] is None and st["met_share"]["k"] == 10
    st = S.guidance_stats(rows * 2)
    assert st["met_share"]["rate"] == 20 / 36 and st["met_or_beat_share"]["n"] == 30 and st["met_or_beat_share"]["rate"] == 1.0


# ───────────────────────── signals ─────────────────────────

def test_signal_rules():
    assert SG.classify_fair_value(125.0, 100.0) == ("fair_value_under", 0.25)
    assert SG.classify_fair_value(70.0, 100.0)[0] == "fair_value_over"
    assert SG.classify_fair_value(110.0, 100.0) == (None, pytest.approx(0.1))
    assert SG.classify_fair_value(110.0, None) == (None, None)
    assert SG.classify_piotroski(9.0, 9) == "piotroski_high" and SG.classify_piotroski(8.0, 8) == "piotroski_high"
    assert SG.classify_piotroski(9.0, 7) is None and SG.classify_piotroski(2.0, 9) == "piotroski_low" and SG.classify_piotroski(5.0, 9) is None
    assert SG.classify_dss(70.0) == "dss_strong" and SG.classify_dss(49.9) == "dss_weak" and SG.classify_dss(60.0) is None


def test_rows_fix_rule_horizon_and_origin():
    rows = SG.rows_for("piotroski_high", "c", date(2026, 12, 10), TODAY, {"f_score": 9})
    assert [r["horizon_months"] for r in rows] == [6, 12] and all(r["origin"] == "live" for r in rows)
    assert rows[1]["due_on"] == date(2027, 12, 10) and rows[0]["expectation"] == "outperform" and "12 months" in rows[1]["rule"]
    assert SG.rows_for("piotroski_low", "c", date(2024, 3, 14), TODAY, {})[0]["origin"] == "reconstructed"


def bars(start: date, days: int, growth: float, adj_extra: float = 0.0):
    out, px, adj, d = [], 100.0, 100.0, start
    for _ in range(days):
        if d.weekday() < 5:
            out.append((d, px, adj))
        d += timedelta(days=1)
        px *= 1 + growth
        adj *= 1 + growth + adj_extra
    return out


def test_outcome_excess_return_and_void():
    b = bars(date(2024, 1, 1), 500, 0.0005)
    lv = [(d, 1000.0 * (1.0001 ** i)) for i, (d, _, _) in enumerate(b)]
    row = {"issued_on": date(2024, 3, 14), "due_on": date(2024, 9, 14), "expectation": "outperform"}
    o = SG.outcome(row, b, lv, "ZZZ", TODAY)
    assert o["status"] == "yes" and o["excess_return"] > 0 and o["start_date"] == date(2024, 3, 15) and o["end_date"] == date(2024, 9, 13)
    assert SG.outcome({**row, "expectation": "underperform"}, b, lv, "ZZZ", TODAY)["status"] == "no"
    # no benchmark: open until the grace period has passed, then void
    assert SG.outcome(row, b, [], None, date(2024, 10, 1))["status"] == "open"
    o = SG.outcome(row, b, [], None, TODAY)
    assert o["status"] == "void" and o["void_reason"] == "no benchmark index level"
    # prices stop before the due day (delisted): void after the grace period
    o = SG.outcome({**row, "due_on": date(2026, 6, 1)}, b, lv, "ZZZ", TODAY)
    assert o["status"] == "void" and o["void_reason"] == "no close near the due day"


def test_total_return_only_against_performance_indices():
    b = bars(date(2024, 1, 1), 400, 0.0, adj_extra=0.0002)                 # flat price, dividends in the adjusted close
    lv = [(d, 1000.0) for d, _, _ in b]
    row = {"issued_on": date(2024, 3, 14), "due_on": date(2024, 9, 14), "expectation": "outperform"}
    assert SG.outcome(row, b, lv, "DAX", TODAY)["status"] == "yes"            # DAX is a performance index
    assert SG.outcome(row, b, lv, "CAC", TODAY)["status"] == "no"             # a price index: price against price


def test_signal_stats_and_min_count():
    rows = [{"status": "yes", "excess_return": 0.05}] * 20 + [{"status": "no", "excess_return": -0.02}] * 9 + [{"status": "void", "excess_return": None}] * 3
    st = S.signal_stats(rows)
    assert (st["yes"], st["no"], st["void"]) == (20, 9, 3) and st["hit_rate"]["rate"] is None and st["mean_excess_return"] is None
    st = S.signal_stats(rows + [{"status": "no", "excess_return": -0.01}])
    assert st["hit_rate"]["n"] == 30 and st["hit_rate"]["rate"] == 20 / 30 and st["mean_excess_return"] is not None
    assert st["void_share"]["n"] == 33


def test_consensus_stats():
    rows = [{"status": "resolved", "direction": "beat", "surprise_pct": 2.0, "abs_pct_error": 2.0}] * 18 \
        + [{"status": "resolved", "direction": "miss", "surprise_pct": -3.0, "abs_pct_error": 3.1}] * 12 + [{"status": "void", "direction": None}]
    st = S.consensus_stats(rows)
    assert st["n"] == 30 and st["above_consensus"]["rate"] == 0.6 and st["median_surprise_pct"] == 2.0 and st["void"] == 1
    st = S.consensus_stats(rows[:29])
    assert st["above_consensus"]["rate"] is None and st["median_surprise_pct"] is None and st["counts"]["beat"] == 18


def test_void_reasons_in_german():
    from app.i18n import API_LANG
    tok = API_LANG.set("de")
    try:
        assert S.reason("no benchmark index level") == "kein Stand des Vergleichsindex"
        assert S.reason("consensus and reported figure differ by more than a factor of 5: x").startswith("Konsens und berichtete")
        assert S.signal_label("piotroski_high") == "Piotroski-F-Score 8-9"
    finally:
        API_LANG.reset(tok)


def test_worker_and_export_rules():
    from app import exports, worker
    assert worker.JOBS["accuracy"].module == "app.accuracy" and worker.JOBS["release_gate"].module == "app.release_gate"
    labels = {label for label, *_ in worker.SCHEDULE}
    assert {"track record", "release gate"} <= labels
    assert {"accuracy_consensus", "accuracy_signals"} <= exports.EXCLUDED_TABLES
    assert worker.module_exists("app.accuracy") and worker.module_exists("app.release_gate")


# ───────────────────────── one company end to end (database) ─────────────────────────

def _db():
    from app.db import connect
    try:
        c = connect()
        conn = c.__enter__()
        conn.execute("select 1 from accuracy_signals limit 1")
        return c, conn
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"no database with the accuracy tables: {e}")


PIO = {  # three improving years: every Piotroski signal passes in 2023 and 2024
    2022: {"revenue": 18e9, "gross_profit": 7.0e9, "net_income": 1.0e9, "operating_cash_flow": 1.5e9, "total_assets": 30e9,
           "noncurrent_borrowings": 8e9, "total_current_assets": 10e9, "total_current_liabilities": 8e9, "shares_weighted_basic": 1e9},
    2023: {"revenue": 21e9, "gross_profit": 8.5e9, "net_income": 1.5e9, "operating_cash_flow": 2.0e9, "total_assets": 30e9,
           "noncurrent_borrowings": 7e9, "total_current_assets": 11e9, "total_current_liabilities": 8e9, "shares_weighted_basic": 1e9},
    2024: {"revenue": 23e9, "gross_profit": 9.6e9, "net_income": 1.9e9, "operating_cash_flow": 2.6e9, "total_assets": 30e9,
           "noncurrent_borrowings": 6e9, "total_current_assets": 12e9, "total_current_liabilities": 8e9, "shares_weighted_basic": 1e9},
}
RELEASED = {2022: datetime(2023, 3, 15, 7, tzinfo=UTC), 2023: datetime(2024, 3, 14, 7, tzinfo=UTC), 2024: datetime(2025, 3, 13, 7, tzinfo=UTC)}


@pytest.fixture
def world(monkeypatch):
    from app.analysis import fair_value
    # the point-in-time DCF itself is tested in test_fair_value; here one point: fair value 200 on the FY2023 report date
    monkeypatch.setattr(fair_value, "history", lambda *a, **k: {"points": [
        {"plotted": True, "metric": "per_share", "base": 200.0, "date": "2024-03-14", "date_estimated": False, "fiscal_year": 2023,
         "filing": {"id": None}}]})
    ctx, conn = _db()
    tag = uuid.uuid4().hex[:8]
    slug, code = f"acc-test-{tag}", f"ZAC{tag[:5].upper()}"
    node = conn.execute("select code from oics_nodes where code like '%.%' order by code limit 1").fetchone()
    if not node:
        pytest.skip("no OICS classification in the test database")
    cid = conn.execute("insert into companies (slug, name, country_code, oics_code) values (%s, %s, 'DE', %s) returning id::text",
                       (slug, f"Accuracy Test {tag}", node["code"])).fetchone()["id"]
    src = conn.execute("select id from sources order by key limit 1").fetchone()["id"]
    fil = {}
    for y, rel in RELEASED.items():
        fil[y] = conn.execute(
            """insert into filings (company_id, source_id, source_filing_id, source_url, title, released_at, fiscal_year, fiscal_period,
                                    period_end, status) values (%s, %s, %s, 'https://example.invalid/r', %s, %s, %s, 'FY', %s, 'completed')
               returning id::text""", (cid, src, f"acc-{tag}-{y}", f"Annual report {y}", rel, y, date(y, 12, 31))).fetchone()["id"]
        with conn.cursor() as cur:
            cur.executemany(
                """insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_end, value, currency,
                                                 source_filing_id, method, mapping_version, known_from)
                   values (%s, %s, %s, 'FY', %s, %s, 'EUR', %s, 'xbrl', 'test', %s)""",
                [(cid, k, y, date(y, 12, 31), v, fil[y], rel) for k, v in PIO[y].items()])
    # consensus before the FY2023 report (revenue in EUR m, an adjusted EBIT), one after it (no forecast), one for FY2026
    s1 = conn.execute("""insert into consensus_snapshots (company_id, as_of, source_url, format, n_analysts, retrieved_at)
                         values (%s, '2024-01-20', 'https://example.invalid/c1', 'pdf', 12, '2024-01-21') returning id""", (cid,)).fetchone()["id"]
    s2 = conn.execute("""insert into consensus_snapshots (company_id, as_of, source_url, format, n_analysts)
                         values (%s, '2026-11-20', 'https://example.invalid/c2', 'pdf', 12) returning id""", (cid,)).fetchone()["id"]
    with conn.cursor() as cur:
        cur.executemany("""insert into consensus_values (snapshot_id, metric, label, fiscal_year, period, unit, mean, n)
                           values (%s, %s, %s, %s, 'FY', %s, %s, %s)""",
                        [(s1, "revenue", "Sales", 2023, "EUR m", 20000.0, 12), (s1, "ebit", "Adj. EBIT", 2023, "EUR m", 2000.0, 12),
                         (s2, "revenue", "Sales", 2023, "EUR m", 21000.0, 12), (s2, "revenue", "Sales", 2026, "EUR m", 25000.0, 12)])
    g1 = conn.execute(
        """insert into guidance_statements (company_id, filing_id, source_kind, published_at, fiscal_year, fiscal_period, scope, metric,
                                            line_item_code, kind, low, high, unit, currency, basis, sentence, confidence, extractor_version)
           values (%s, %s, 'annual_report', %s, 2024, 'FY', 'group', 'revenue', 'revenue', 'range', 22e9, 24e9, 'currency', 'EUR', 'reported',
                   %s, 0.9, 'test') returning id::text""", (cid, fil[2023], RELEASED[2023], f"We expect revenue of EUR 22 to 24 billion {tag}.")).fetchone()["id"]
    g2 = conn.execute(
        """insert into guidance_statements (company_id, filing_id, source_kind, published_at, fiscal_year, fiscal_period, scope, metric,
                                            line_item_code, kind, low, high, unit, currency, basis, sentence, confidence, extractor_version)
           values (%s, %s, 'annual_report', %s, 2024, 'FY', 'group', 'revenue', 'revenue', 'range', 22e9, 24e9, 'currency', 'EUR', 'reported',
                   %s, 0.9, 'test') returning id::text""", (cid, fil[2024], RELEASED[2024], f"Revenue was EUR 22 to 24 billion {tag}.")).fetchone()["id"]
    # prices: the share +20 % a year, its index +5 %
    conn.execute("insert into indices (code, name, region, sort_order) values (%s, %s, 'ZZ', 1)", (code, f"Acc index {tag}"))
    conn.execute("""insert into index_members (index_code, company_id, name_as_listed, match_method, as_of)
                    values (%s, %s, 'Accuracy Test', 'created', current_date)""", (code, cid))
    conn.execute("""insert into price_symbols (company_id, symbol, mic, provider, currency, status) values (%s, %s, 'XETR', 'test-acc', 'EUR', 'ok')""",
                 (cid, f"ACC{tag}.DE"))
    days, d = [], date(2023, 1, 2)
    while d <= date(2026, 12, 4):
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    with conn.cursor() as cur:
        cur.executemany("insert into price_bars (company_id, symbol, date, close, currency, provider) values (%s, %s, %s, %s, 'EUR', 'test-acc')",
                        [(cid, f"ACC{tag}.DE", x, 50.0 * 1.2 ** (i / 260)) for i, x in enumerate(days)])
        cur.executemany("insert into index_levels (index_code, date, close, provider) values (%s, %s, %s, 'test-acc')",
                        [(code, x, 1000.0 * 1.05 ** (i / 260)) for i, x in enumerate(days)])
    conn.commit()
    yield {"conn": conn, "cid": cid, "slug": slug, "code": code, "g1": g1, "g2": g2, "sector": node["code"].split(".")[0]}
    conn.rollback()
    conn.execute("delete from financial_values where company_id = %s", (cid,))
    conn.execute("delete from guidance_statements where company_id = %s", (cid,))
    conn.execute("delete from consensus_snapshots where company_id = %s", (cid,))
    conn.execute("delete from filings where company_id = %s", (cid,))
    conn.execute("delete from companies where id = %s", (cid,))
    conn.execute("delete from indices where code = %s", (code,))
    conn.commit()
    ctx.__exit__(None, None, None)


def test_company_end_to_end(world):
    conn, cid, slug, code, sector = world["conn"], world["cid"], world["slug"], world["code"], world["sector"]
    st = C.run(conn, TODAY, slug)
    rows = {(r["label"], r["fiscal_year"], str(r["snapshot_id"])): r for r in conn.execute(
        "select * from accuracy_consensus where company_id = %s", (cid,)).fetchall()}
    rev = next(r for (lab, fy, _), r in rows.items() if lab == "Sales" and fy == 2023)
    assert len([k for k in rows if k[0] == "Sales" and k[1] == 2023]) == 1        # the snapshot after the report is no forecast
    assert rev["status"] == "resolved" and round(rev["surprise_pct"], 6) == 5.0 and rev["direction"] == "beat"
    assert rev["reported_on"] == date(2024, 3, 14) and rev["recorded_before_report"] is True and rev["last_before_report"]
    assert next(r for (lab, *_), r in rows.items() if lab == "Adj. EBIT")["status"] == "void"
    assert next(r for (lab, fy, _), r in rows.items() if fy == 2026)["status"] == "pending"
    assert st["resolved"] >= 1

    G.run(conn, slug)
    g = {r["statement_id"]: r for r in conn.execute("select statement_id::text, status, label, reason from accuracy_guidance where company_id = %s", (cid,)).fetchall()}
    assert g[world["g1"]]["status"] == "within" and g[world["g1"]]["label"] == "met"
    assert g[world["g2"]]["status"] == "void"                                     # written in the report that published the figure

    out = SG.reconstruct(conn, TODAY, slug=slug, force=True)
    assert out.get("errors", 0) == 0, out
    SG.resolve(conn, TODAY, slug)
    sig = conn.execute("""select signal, origin, issued_on, horizon_months, status, benchmark_code, excess_return, rule
                          from accuracy_signals where company_id = %s and signal like 'piotroski%%' order by issued_on, horizon_months""", (cid,)).fetchall()
    assert [(s["signal"], s["issued_on"], s["horizon_months"]) for s in sig] == [
        ("piotroski_high", date(2024, 3, 14), 6), ("piotroski_high", date(2024, 3, 14), 12),
        ("piotroski_high", date(2025, 3, 13), 6), ("piotroski_high", date(2025, 3, 13), 12)]
    assert all(s["status"] == "yes" and s["origin"] == "reconstructed" and s["benchmark_code"] == code and s["excess_return"] > 0 for s in sig)
    fv = conn.execute("""select status, horizon_months, basis from accuracy_signals where company_id = %s and signal = 'fair_value_under'
                         order by horizon_months""", (cid,)).fetchall()
    assert [f["horizon_months"] for f in fv] == [6, 12] and all(f["status"] == "yes" and f["basis"]["margin"] > 0.25 for f in fv)
    assert conn.execute("select fv_margin from accuracy_company_state where company_id = %s", (cid,)).fetchone()["fv_margin"] > 0.25
    d = SG.record_dss(conn, TODAY, slug=slug)
    assert d.get("errors", 0) == 0 and d["companies"] == 1, d
    st = conn.execute("select dss_total, dss_at from accuracy_company_state where company_id = %s", (cid,)).fetchone()
    assert st["dss_at"] is not None
    assert SG.record_dss(conn, TODAY, slug=slug)["companies"] == 0                 # once a month
    # a second run adds nothing and keeps the recorded rule
    before = conn.execute("select count(*) as n from accuracy_signals where company_id = %s", (cid,)).fetchone()["n"]
    SG.reconstruct(conn, TODAY, slug=slug, force=True)
    assert conn.execute("select count(*) as n from accuracy_signals where company_id = %s", (cid,)).fetchone()["n"] == before
    conn.commit()

    from app.main import app
    from app.routers import accuracy as R
    R._CACHE.clear()
    client = TestClient(app)
    d = client.get(f"/v1/companies/{slug}/accuracy").json()
    s = d["consensus"]["surprises"]
    assert len(s) == 1 and s[0]["metric"] == "revenue" and round(s[0]["surprise_pct"], 6) == 5.0 and s[0]["actual"] == 21e9
    assert d["consensus"]["pending"][0]["fiscal_year"] == 2026 and d["consensus"]["void"][0]["reason"].startswith("adjusted")
    assert d["guidance"]["met"] == 1 and d["guidance"]["met_share"]["rate"] is None and d["min_n"] == MIN_N
    assert {i["signal"] for i in d["signals"]["items"]} >= {"piotroski_high"} and d["signals"]["summary"]["hit_rate"]["rate"] is None
    a = client.get("/v1/accuracy", params={"index": code}).json()
    assert a["consensus"]["overall"]["n"] == 1 and a["consensus"]["overall"]["above_consensus"]["rate"] is None
    pio = [x for x in a["signals"] if x["signal"] == "piotroski_high"]
    assert {x["horizon_months"] for x in pio} == {6, 12} and all(x["yes"] == 2 and x["hit_rate"]["rate"] is None for x in pio)
    assert len(a["method"]["rules"]) == len(SG.RULES)
    de = client.get("/v1/accuracy", params={"sector": sector, "lang": "de"}).json()
    assert de["consensus"]["by_metric"][0]["label"] == "Umsatz" and "Wilson" in de["method"]["share"]
    b = client.get("/v1/accuracy/breakdown", params={"kind": "signals", "by": "index", "index": code, "signal": "piotroski_high"}).json()
    assert b["items"][0]["key"] == code and b["items"][0]["yes"] == 4
    b = client.get("/v1/accuracy/breakdown", params={"kind": "consensus", "by": "company", "sector": sector}).json()
    assert b["items"][0]["key"] == slug and b["items"][0]["n"] == 1
    assert client.get("/v1/companies/does-not-exist-acc/accuracy").status_code == 404
