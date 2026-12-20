"""Jobs cover every index, not only the DAX: identifiers and industries from the stored Wikidata item, run budgets
that grow with the backlog, guidance for every index member (and interim reports), consensus/issuer-notice queues
that include new constituents. Pure functions; the few database reads only need the indices table."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.core.budget import run_batch, run_minutes


# ── adaptive run budgets ────────────────────────────────────────────────────────────────────────────────────────────

def test_run_minutes_grows_with_backlog_between_base_and_cap():
    assert run_minutes(20, 0, 0.4, 150) == 20          # nothing due: the base
    assert run_minutes(20, 100, 0.4, 150) == 40        # 100 due companies: 40 minutes
    assert run_minutes(20, 10_000, 0.4, 150) == 150    # never beyond the cap


def test_run_batch_clears_backlog_within_runs():
    assert run_batch(12, 5, 10) == 12                   # small queue: the base batch
    assert run_batch(12, 300, 10) == 30                 # 300 due in 10 runs
    assert run_batch(12, 3000, 10, cap=60) == 60


def test_news_gdelt_budget_follows_minutes():
    from app.news import GDELT_BUDGET, GDELT_DELAY, gdelt_budget
    assert gdelt_budget(1) == GDELT_BUDGET
    assert gdelt_budget(120) == int(120 * 60 / GDELT_DELAY)


# ── identifiers from the Wikidata item ──────────────────────────────────────────────────────────────────────────────

def _claim(value, rank="normal", qualifiers=None):
    c = {"mainsnak": {"datavalue": {"value": value}}, "rank": rank}
    if qualifiers:
        c["qualifiers"] = qualifiers
    return c


def test_wikidata_listing_ids_reads_isin_and_frankfurt_ticker():
    from app.identifiers import wikidata_listing_ids
    ent = {"claims": {
        "P946": [_claim("DE000A2LQ884"), _claim("DE000OLD0000", rank="deprecated"), _claim("not an isin")],
        "P414": [_claim({"id": "Q151139"}, qualifiers={"P249": [{"datavalue": {"value": "ag1"}}]}),   # Frankfurt -> XETR
                 _claim({"id": "Q1930860"}, qualifiers={"P249": [{"datavalue": {"value": "EVKIF"}}]})],  # OTC: no MIC
    }}
    isins, tickers = wikidata_listing_ids(ent)
    assert isins == ["DE000A2LQ884"]
    assert tickers == [("AG1", "XETR")]
    assert wikidata_listing_ids({}) == ([], [])


class FakeConn:
    """Records inserts; answers 'exists' lookups from what it holds."""

    def __init__(self, taken=()):
        self.rows: list[tuple] = []
        self.taken = set(taken)

    def execute(self, sql, params=()):
        s = " ".join(sql.split())
        res = None
        if s.startswith("insert"):
            self.rows.append(params)
        elif "scheme = 'isin' and is_primary" in s:
            res = next((r for r in self.rows if r[0] == params[0] and len(r) == 4 and r[2]), None)
        elif "scheme = 'isin' and value = %s" in s:
            res = 1 if params[0] in self.taken or any(r[1] == params[0] for r in self.rows) else None
        elif "scheme = 'ticker' and mic = %s" in s:
            res = 1 if (params[1], params[0]) in self.taken else None
        elif "scheme = 'ticker' and is_primary" in s:
            res = next((r for r in self.rows if len(r) == 5 and r[3]), None)
        return type("R", (), {"fetchone": lambda self_: res})()


def test_store_wikidata_ids_marks_home_isin_primary_and_skips_taken():
    from app.identifiers import store_wikidata_ids
    conn = FakeConn(taken={"DE000TAKEN01"})
    n = store_wikidata_ids(conn, "c1", "DE", ["US0000000001", "DE000A2LQ884", "DE000TAKEN01"], [("AG1", "XETR")], None)
    assert n == (2, 1)
    isin_rows = [r for r in conn.rows if len(r) == 4]
    assert isin_rows[0] == ("c1", "DE000A2LQ884", True, None)       # home-country ISIN first, primary
    assert ("c1", "US0000000001", False, None) in isin_rows
    assert ("c1", "AG1", "XETR", True, None) in conn.rows


def test_index_exchange_preference_for_foreign_index_members():
    from app.identifiers import index_exchanges, pick_primary
    assert index_exchanges(["XETR", "XFRA"])[0] == "GY" and "GR" in index_exchanges(["XETR", "XFRA"])
    eq = lambda code, t: {"exchCode": code, "marketSector": "Equity", "securityType2": "Common Stock", "ticker": t}  # noqa: E731
    data = [eq("LX", "ATLX"), eq("GY", "AT1")]
    assert pick_primary(data, "LU")["ticker"] == "ATLX"                          # home country alone: Luxembourg
    assert pick_primary(data, "LU", index_exchanges(["XETR"]))["ticker"] == "AT1"  # MDAX member: Xetra


def test_openfigi_queue_retries_index_members_without_ticker():
    import inspect

    from app import identifiers
    src = inspect.getsource(identifiers.queue)
    assert "index_members" in src and "order by in_index desc" in src and "20 hours" in src


# ── consensus discovery queue ───────────────────────────────────────────────────────────────────────────────────────

def test_consensus_due_waits_for_an_address_and_rechecks_no_start():
    from app.consensus import discover as D
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    cs = [{"name": "no_address", "lei": "a", "index": "SDAX", "starts": []},
          {"name": "now_has_address", "lei": "b", "index": "SDAX", "starts": ["https://b.example"]},
          {"name": "tec", "lei": "c", "index": "TECDAX", "starts": ["https://c.example"]},
          {"name": "other", "lei": "d", "index": "CAC", "starts": ["https://d.example"]}]
    state = {"b": {"status": "no_start", "checked_at": now - timedelta(days=1)}}
    assert [c["name"] for c in D.due(cs, state, now)] == ["now_has_address", "tec", "other"]


# ── guidance ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_interim_report_guides_the_running_year_and_needs_an_outlook_section():
    from app.guidance.extract import extract
    text = "## Outlook\n\nWe confirm our forecast. Markets stay weak.\nFor fiscal 2026, we expect revenue growth of 4% to 6%.\n"
    recs = extract(text, 2026, "interim_report", company="Example AG")
    assert [(r["metric"], r["fiscal_year"], r["low"], r["high"]) for r in recs] == [("revenue_growth", 2026, 4.0, 6.0)]
    assert extract("Some interim text. We expect revenue of EUR 5 billion in 2026.", 2026, "interim_report") == []


def test_guidance_default_reads_every_index():
    from app.db import connect
    from app.guidance.run import default_indices
    with connect() as conn:
        codes = default_indices(conn)
    if not codes:
        pytest.skip("no index members loaded")
    assert "DAX" in codes and len(codes) > 1


def test_migration_allows_interim_reports():
    from pathlib import Path
    sql = (Path(__file__).resolve().parents[2] / "app" / "migrations" / "0054_guidance_interim_reports.sql").read_text()
    assert "'interim_report'" in sql and "'annual_report'" in sql and "'earnings_release'" in sql


# ── issuer notices and the worker schedule ──────────────────────────────────────────────────────────────────────────

def test_issuer_notices_default_covers_non_us_indices():
    from app.db import connect
    from app.issuer_notices.__main__ import eu_indices
    with connect() as conn:
        codes = eu_indices(conn)
    if not codes:
        pytest.skip("no indices loaded")
    assert "SPX" not in codes and "NDX" not in codes
    assert {"DAX", "MDAX"} <= set(codes)


def test_worker_has_no_fixed_small_batches_and_enriches_new_members():
    from app import worker
    assert "--batch" not in worker.JOBS["consensus_discover"].args
    assert "--max-minutes" not in worker.JOBS["issuer_notices"].args
    import inspect
    src = inspect.getsource(worker.enrich_new_members)
    for job in ("wikidata", "identifiers", "industry", "oics"):
        assert f'"{job}"' in src and job in worker.JOBS

def test_wikidata_crosswalk_maps_labels_of_new_constituents():
    from app.oics import node_map
    from app.oics.__main__ import wikidata_rules
    rules, nodes = wikidata_rules(), node_map()
    for label, code in (("cloud computing", "TC.IT.ITS.CLD"), ("airport", "IN.TP.TIS.TIS"), ("machine tool", "IN.EQ.MCH.IMC"),
                        ("technical analyses, tests and inspections", "IN.BS.APS.TIC")):
        assert rules[label][0] == code
    assert all(code in nodes and 0.5 <= conf <= 1 for code, conf, _ in rules.values())

def test_prices_fetch_new_index_symbols_first():
    import inspect

    from datetime import UTC, date, datetime

    from app.prices import __main__ as P
    now = datetime(2026, 12, 14, 22, 30, tzinfo=UTC)
    row = lambda cid, status=None, last=None, idx=False: {"company_id": cid, "status": status, "last_date": last,  # noqa: E731
                                                          "in_index": idx, "mic": "XETR", "stored_mic": "XETR"}
    plan = P.plan([row("old", "ok", date(2026, 12, 1)), row("new"), row("new-member", idx=True)], now)
    assert [r["company_id"] for r in plan][0] == "new-member"        # a new index constituent gets prices in the first batch
    assert "plan(" in inspect.getsource(P.candidates)

def test_relative_address_is_never_fetched_for_robots():
    from app import ingest_ir
    assert ingest_ir.robots_allows("/robots.txt") is False      # crashed the issuer-notice run (ValueError) before
    assert ingest_ir.robots_allows("mailto:ir@example.com") is False


def test_relative_sitemap_in_robots_txt_is_resolved(monkeypatch):
    from app import ingest_ir
    from app.issuer_notices import ir
    monkeypatch.setitem(ingest_ir._robots, "https://ex.example", "User-agent: *\nAllow: /\nSitemap: /sitemap_index.xml\n")
    seen = []
    monkeypatch.setattr(ir, "get", lambda url: (seen.append(url), (b"<urlset><loc>https://ex.example/ir</loc></urlset>", "text/xml"))[1])
    assert ir.sitemap_urls("https://ex.example/") == ["https://ex.example/ir"]
    assert seen == ["https://ex.example/sitemap_index.xml"]

def test_issuer_notice_run_survives_a_failing_website(monkeypatch):
    from app.issuer_notices import ir

    class Conn:
        def execute(self, *a, **k):
            return type("R", (), {"fetchall": lambda s: []})()

        def commit(self):
            pass
    comps = [{"id": "1", "name": "Bad AG", "stale": True, "status": None}, {"id": "2", "name": "Good AG", "stale": True, "status": None}]
    monkeypatch.setattr(ir, "companies", lambda *a, **k: comps)

    def disc(c, deadline):
        if c["name"] == "Bad AG":
            raise ValueError("unknown url type: '/robots.txt'")
        return ir.Result(c, status="none")
    monkeypatch.setattr(ir, "discover", disc)
    saved = []
    monkeypatch.setattr(ir, "save", lambda conn, res: (saved.append((res.company["name"], res.status)), (0, 0))[1])
    stats = ir.run(Conn(), None, None, 1)
    assert sorted(saved) == [("Bad AG", "unreachable"), ("Good AG", "none")] and stats["companies"] == 2

def test_implausible_voting_rights_percentages_are_not_stored():
    from app.issuer_notices.ir import plausible_vr
    assert plausible_vr({"voting_rights_pct": 3.02, "total_pct": None})
    assert not plausible_vr({"voting_rights_pct": 31234.5})
    assert not plausible_vr({"total_pct": -1})


def test_consensus_ingest_runs_right_after_discovery(monkeypatch):
    """Found consensus pages are ingested the same night, not on the next Sunday."""
    from app import worker
    calls = []
    monkeypatch.setattr(worker, "run_job", lambda name: calls.append(name) or True)
    entry = [e for e in worker.SCHEDULE if e[0] == "consensus"]
    assert len(entry) == 1 and not any(e[0] == "consensus discovery" for e in worker.SCHEDULE)
    entry[0][2]()
    assert calls == ["consensus_discover", "consensus_ingest"]
    assert worker.JOBS["consensus_ingest"].args == ("--discover-batch", "0")
    from datetime import UTC, datetime, timedelta
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    assert entry[0][1](now) - now < timedelta(days=1)  # daily
