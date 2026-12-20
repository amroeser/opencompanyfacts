"""Consensus discovery (app.consensus.discover) and the newer parser layouts: network-free, real layouts in miniature."""
from __future__ import annotations

import struct
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

import pytest

from app import consensus as C
from app.consensus import discover as D
from app.consensus import parse as P


# ── parser: layouts and file formats ─────────────────────────────

def test_period_suffixes_and_quarter_of_fiscal_year():
    assert P._periods("in EUR m if not indicated otherwise Q1a 2024 FYa 2024 FYe 2026", 2026) == [
        ("Q1", 2024), ("FY", 2024), ("FY", 2026)]
    assert P._periods("Q4 FY25 Q4 FY26 FY26", 2026) == [("Q4", 2025), ("Q4", 2026), ("FY", 2026)]


def test_as_of_us_order_and_abbreviated_month():
    assert P._as_of("Analyst estimates as of Nov. 20, 2026") == date(2026, 11, 20)
    assert P._as_of("Analysts Estimates (as of 11/12/2020)") == date(2020, 12, 11)  # in the past: day/month as written
    y = date.today().year + 1  # read day/month, 1 March of next year is in the future: month/day (3 January)
    assert P._as_of(f"Analysts Estimates (as of 01/03/{y})") == date(y, 1, 3)


def test_blocks_layout_heading_per_period():
    lines = ["Analysts Estimates (as of 11/12/2026)", "BASF Share", "€ Average High Low",
             "Target share price 54.30 64.00 42.00", "Analyst Estimates - FY 2026", "Million € Average High Low",
             "Sales 64,820 66,128 62,368", "Net income 5,267 5,907 4,913", "Analyst Estimates - FY 2027",
             "Million € Average High Low", "Sales 65,807 69,556 63,155", "Segments - Analyst Estimates - FY 2027",
             "Million € Average High Low", "Chemicals", "Sales 2,805 3,084 2,222"]
    p = P.parse_blocks(lines, 2026)
    sales = {(v.fiscal_year, v.label): v for v in p.values}
    assert sales[(2026, "Sales")].mean == 64820 and sales[(2026, "Sales")].low == 62368 and sales[(2026, "Sales")].metric == "revenue"
    assert sales[(2027, "Sales")].high == 69556
    assert sales[(2027, "Chemicals: Sales")].metric == "other"  # a segment row never carries the group code
    assert p.ratings["target_price_mean"] == 54.3 and p.ratings["target_price_low"] == 42.0


def test_count_block_layout_skips_actuals_and_reads_counts():
    lines = ["Consensus Estimates - Pre Q4 FY26", "as of October 29, 2026",
             "Q4 FY25 Q4 FY26 FY25 FY26 FY27 FY27 ex SHL # Estimates",
             "Actual Estimate Actual Estimate Estimate Estimate Q4 FY26 FY26 FY27 FY27 ex SHL",
             "Revenue",
             "Digital Industries €m 5030 5429.97 17788 19513.7 21285.2 20 20 20 0",
             "Industrial Businesses €m 20816 22703 76596 80937.2 88165.8 63204.1 20 20 19 20",
             "Free Cash Flow", "Free Cash Flow €m 3000 4010.9 10000 10552.2 11572.3 18 18 17 0"]
    p = P.parse_count_block(lines, 2026)
    by = {(v.label, v.period, v.fiscal_year): v for v in p.values}
    di = by[("Revenue: Digital Industries", "FY", 2026)]
    assert (di.mean, di.n, di.unit) == (19513.7, 20, "€m")
    assert ("Revenue: Digital Industries", "Q4", 2025) not in by  # actual column skipped
    assert by[("Revenue: Industrial Businesses", "FY", 2027)].mean == 88165.8  # first of the two FY27 columns
    assert by[("Free Cash Flow", "FY", 2027)].metric == "fcf" and p.as_of == date(2026, 10, 29)


def test_stat_rows_with_item_and_statistic_in_one_row():
    lines = ["KPI [EUR m] Q3 2025 FY 2025 Q3 2026 E FY 2026 E",
             "Revenue Number of Estimates 11 14", "Revenue Highest 5,885.0 23,868.4",
             "Revenue Consensus (Mean) 5,477.0 22,554.0 5,790.7 23,689.9", "Revenue Median 5,794.7 23,695.0",
             "Revenue Lowest 5,703.6 23,557.1", "EPS (in EUR) Number of Estimates 9 9", "EPS (in EUR) Consensus (Mean) 0.81 3.70"]
    p = P.parse_stat_rows(lines, 2026)
    by = {(v.label, v.period, v.fiscal_year): v for v in p.values}
    fy = by[("Revenue", "FY", 2026)]
    assert (fy.mean, fy.median, fy.low, fy.high, fy.n) == (23689.9, 23695.0, 23557.1, 23868.4, 14)
    assert by[("EPS (in EUR)", "FY", 2026)].n == 9 and by[("EPS (in EUR)", "FY", 2026)].unit == "EUR"


def test_ingest_does_not_store_a_stale_file(monkeypatch):
    import app.consensus.discover as Dm
    old = P.Parsed(values=[P.Value(label="Revenue", fiscal_year=2023, period="FY", unit=None, mean=1.0, low=0.5, high=2.0)],
                   as_of=date.today() - timedelta(days=C.STALE_DAYS + 30))
    monkeypatch.setattr(Dm, "fetch", lambda url, max_bytes=0: (b"x", "application/pdf", url))
    monkeypatch.setattr(C, "robots_allows", lambda url: True)
    monkeypatch.setattr(C, "parse_auto", lambda raw, fmt, year, layout=None: (old, {"kind": "rows"}))
    out = C.ingest({"name": "X AG", "file_url": "https://x.com/consensus.pdf", "format": "pdf"})
    assert out["status"] == "stale file"


def test_newest_files_orders_by_date_then_the_format_that_parsed(monkeypatch):
    import app.consensus.discover as Dm
    page = ('<a href="/c/Consensus_Q2_2026.pdf">Consensus Q2 2026</a><a href="/c/Consensus_Q3_2026.xlsx">Consensus Q3 2026</a>'
            '<a href="/c/Consensus_Q3_2026.pdf">Consensus Q3 2026 (PDF)</a><a href="/c/annual_report_2026.pdf">AR</a>')
    monkeypatch.setattr(Dm, "fetch", lambda url, max_bytes=0: (page.encode(), "text/html", url))
    assert C.newest_files("https://x.com/ir/consensus", "pdf") == [
        "https://x.com/c/Consensus_Q3_2026.pdf", "https://x.com/c/Consensus_Q3_2026.xlsx", "https://x.com/c/Consensus_Q2_2026.pdf"]


def test_decimal_mark_is_chosen_from_unambiguous_numbers():
    lines = ["Revenue 4.640 4.865 20.117", "Gross margin (in %) 43,6 44,1 44,9", "EPS 0,48 0,55 2,39"]
    assert P.decimal_fit(lines, ",") == 1.0 and P.decimal_fit(lines, ".") == 0.0
    assert P.decimal_fit(["Revenue 4.640 4.865"], ".") == 1.0  # three digits after the mark: no evidence


def _ole(stream: bytes) -> bytes:
    """A minimal OLE2 compound file (512-byte sectors) holding one stream named Workbook (>= 4096 bytes)."""
    stream += b"\0" * (-len(stream) % 512)
    n = len(stream) // 512
    fat_sec, dir_sec = n, n + 1
    fat = list(range(1, n)) + [0xFFFFFFFE, 0xFFFFFFFD, 0xFFFFFFFE]
    fat += [0xFFFFFFFF] * (128 - len(fat))

    def entry(name: str, kind: int, start: int, size: int) -> bytes:
        nm = name.encode("utf-16-le") + b"\0\0"
        e = bytearray(128)
        e[:len(nm)] = nm
        struct.pack_into("<H", e, 0x40, len(nm))
        e[0x42] = kind
        struct.pack_into("<III", e, 0x44, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF)
        struct.pack_into("<II", e, 0x74, start, size)
        return bytes(e)

    directory = entry("Root Entry", 5, 0xFFFFFFFE, 0) + entry("Workbook", 2, 0, len(stream)) + bytes(256)
    hdr = bytearray(512)
    hdr[:8] = P.OLE_MAGIC
    struct.pack_into("<HHHH", hdr, 0x18, 0x3E, 3, 0xFFFE, 9)
    struct.pack_into("<H", hdr, 0x20, 6)
    struct.pack_into("<I", hdr, 0x2C, 1)
    struct.pack_into("<I", hdr, 0x30, dir_sec)
    struct.pack_into("<IIIII", hdr, 0x38, 4096, 0xFFFFFFFE, 0, 0xFFFFFFFE, 0)
    difat = [fat_sec] + [0xFFFFFFFF] * 108
    struct.pack_into("<109I", hdr, 0x4C, *difat)
    return bytes(hdr) + stream + struct.pack("<128I", *fat) + directory


def _rec(rt: int, data: bytes) -> bytes:
    return struct.pack("<HH", rt, len(data)) + data


def _xls_string(s: str) -> bytes:
    return struct.pack("<HB", len(s), 0) + s.encode("latin-1")


def test_legacy_xls_reader():
    s2 = _xls_string("Average High Low")  # split by a CONTINUE record inside its characters (flag byte restated)
    sst = _rec(0x00FC, struct.pack("<II", 2, 2) + _xls_string("Sales") + s2[:3 + 8]) + _rec(0x003C, b"\0" + s2[3 + 8:])
    globals_ = _rec(0x0809, struct.pack("<HH", 0x0600, 0x0005) + bytes(12)) + sst + _rec(0x00AA, bytes(4100)) + _rec(0x000A, b"")
    rk = (1500 << 2) | 2  # integer 1500
    sheet = (_rec(0x0809, struct.pack("<HH", 0x0600, 0x0010) + bytes(12))
             + _rec(0x00FD, struct.pack("<HHHI", 0, 1, 0, 1))
             + _rec(0x00FD, struct.pack("<HHHI", 1, 0, 0, 0))
             + _rec(0x0203, struct.pack("<HHHd", 1, 1, 0, 1234.5))
             + _rec(0x027E, struct.pack("<HHHI", 1, 2, 0, rk))
             + _rec(0x00BD, struct.pack("<HHHIHIH", 1, 3, 0, (2 << 2) | 2 | 1, 0, (7 << 2) | 2, 4))
             + _rec(0x000A, b""))
    lines = P.lines_from_xls(_ole(globals_ + sheet))
    assert lines == ["Average High Low", "Sales 1234.5 1500 0.02 7"]
    assert P._rk((5 << 2) | 2 | 1) == 0.05


# ── discovery: link ranking, filters, the crawl, scheduling ──────────────────

def test_link_score_prefers_consensus_and_ignores_section_prefix():
    cons = D.link_score("https://x.com/investors/share/analyst-estimates", "Analyst estimates")
    share = D.link_score("https://x.com/investors/share", "Share")
    event = D.link_score("https://x.com/investors/calendar/2025/q3-results", "More")
    assert cons > share > 0 >= event
    assert D.site_of("ir.example.co.uk") == "example.co.uk" and D.site_of("group.dhl.com") == "dhl.com"


def test_consensus_detection_rejects_news_items():
    assert D.is_consensus("https://x.com/investors/shares/analysts-and-consensus-estimates/")
    assert not D.is_consensus("https://x.com/en/financials/x-expects-results-above-market-expectations")
    assert not D.is_consensus("https://x.com/de/media/news-watch/news/2020/quartalsergebnis-besser-als-konsensus")
    assert not D.is_consensus("https://x.com/newsroom/press-releases/q1.pdf", "Q1 sales above expectations")


def test_links_and_sitemaps():
    page = "<a href='/ir/consensus'>Consensus</a><a href=\"mailto:ir@x.com\">mail</a><a href=\"#top\">top</a>"
    assert D.links(page, "https://x.com/ir/") == [("https://x.com/ir/consensus", "Consensus")]
    locs, is_index = D.sitemap_locs("<sitemapindex><sitemap><loc>https://x.com/a.xml</loc></sitemap></sitemapindex>")
    assert locs == ["https://x.com/a.xml"] and is_index
    assert D.sitemap_urls("User-agent: *\nSitemap: https://x.com/sm.xml\n") == ["https://x.com/sm.xml"]
    ranked = sorted(["https://x.com/sm/vn/en.xml", "https://x.com/sm/global/en.xml", "https://x.com/sm/news.xml"],
                    key=lambda u: D.child_sitemap_rank(u, {"global"}))
    assert ranked[0] == "https://x.com/sm/global/en.xml" and ranked[-1] == "https://x.com/sm/news.xml"


SITE = {
    "https://www.x.com/": '<a href="/en/investors">Investors</a><a href="/en/products">Products</a>',
    "https://www.x.com/en/investors": '<a href="/en/investors/share">The share</a>',
    "https://www.x.com/en/investors/share": '<a href="/en/investors/share/analysts-and-consensus">Analysts and consensus</a>',
    "https://www.x.com/en/investors/share/analysts-and-consensus":
        '<title>Analysts and consensus</title><iframe src="https://provider.example/x-consensus/"></iframe>',
    "https://provider.example/x-consensus/": "<p>Consensus as of: 2026-10-23</p><table>"
        "<tr><td>KPI</td><td>FY 2026 E</td><td>FY 2027 E</td></tr>"
        "<tr><td>Revenue</td><td>Consensus</td><td>100</td><td>110</td></tr>"
        "<tr><td>Revenue</td><td>Highest</td><td>105</td><td>120</td></tr>"
        "<tr><td>Revenue</td><td>Lowest</td><td>95</td><td>100</td></tr>"
        "<tr><td>Revenue</td><td>Number of Estimates</td><td>9</td><td>8</td></tr></table>",
}


@pytest.fixture
def fake_site(monkeypatch):
    fetched: list[str] = []

    def fetch(url, max_bytes=0):
        fetched.append(url)
        if url not in SITE:
            raise D.httpx.HTTPStatusError("404", request=None, response=type("R", (), {"status_code": 404})())
        return SITE[url].encode(), "text/html", url

    monkeypatch.setattr(D, "fetch", fetch)
    monkeypatch.setattr(D, "_sitemap_candidates", lambda base, prefer=frozenset(): [])
    return fetched


def test_discover_follows_issuer_links_and_reads_an_embedded_consensus(fake_site):
    rec = D.discover({"name": "X AG", "lei": "L1", "starts": ["https://www.x.com/"]})
    assert rec["status"] == "found" and rec["format"] == "html"
    assert rec["page_url"] == "https://provider.example/x-consensus/"
    assert "https://www.x.com/en/products" not in fake_site  # no investor-relations words: not crawled


def test_discover_follows_the_framed_page_to_the_providers_data_page(fake_site, monkeypatch):
    site = dict(SITE)
    site["https://provider.example/x-consensus/"] = '<p>Analyst list</p><a href="https://provider.example/x">Provider</a>'
    site["https://provider.example/x"] = SITE["https://provider.example/x-consensus/"]
    monkeypatch.setitem(globals(), "SITE", site)
    rec = D.discover({"name": "X AG", "lei": "L1", "starts": ["https://www.x.com/"]})
    assert rec["status"] == "found" and rec["page_url"] == "https://provider.example/x"


def test_discover_reports_bot_protection_without_bypassing(monkeypatch):
    def fetch(url, max_bytes=0):
        raise D.httpx.HTTPStatusError("403", request=None, response=type("R", (), {"status_code": 403})())

    monkeypatch.setattr(D, "fetch", fetch)
    monkeypatch.setattr(D, "_sitemap_candidates", lambda base, prefer=frozenset(): [])
    rec = D.discover({"name": "Y AG", "lei": "L2", "starts": ["https://www.y.com/"]})
    assert rec["status"] == "access_denied"
    assert D.discover({"name": "Z AG", "starts": []})["status"] == "no_start"


def test_due_orders_new_then_failing_then_stale():
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    cs = [{"name": n, "lei": n, "index": i} for n, i in (("new_mdax", "MDAX"), ("new_dax", "DAX"), ("failing", "DAX"),
                                                       ("stale", "DAX"), ("fresh", "DAX"))]
    state = {"failing": {"status": "found", "checked_at": now, "last_ingest_status": "no values parsed"},
             "stale": {"status": "not_found", "checked_at": now - timedelta(days=40)},
             "fresh": {"status": "not_found", "checked_at": now - timedelta(days=3)}}
    assert [c["name"] for c in D.due(cs, state, now)] == ["new_dax", "new_mdax", "failing", "stale"]
    assert len(D.due(cs, state, now, force=True)) == 5


def test_candidates_merge_index_list_and_database_addresses():
    idx = [{"name": "X AG", "lei": "L1", "index": "DAX", "ir_page_url": "https://x.com/ir", "website": "https://x.com"}]
    rows = [{"name": "X AG", "lei": "L1", "company_id": "c1", "ir_url": None, "homepage_url": "https://www.x.com/",
             "index": "DAX"}]
    [c] = D.candidates_from(idx, rows)
    assert c["company_id"] == "c1" and c["starts"] == ["https://x.com/ir", "https://x.com", "https://www.x.com/"]


def test_run_holds_no_transaction_during_network_requests(monkeypatch):
    state = {"open": 0}

    class Conn:
        def execute(self, *a):
            return type("R", (), {"fetchall": lambda s: [], "fetchone": lambda s: None})()

        def commit(self):
            pass

        def rollback(self):
            pass

    @contextmanager
    def connect():
        state["open"] += 1
        try:
            yield Conn()
        finally:
            state["open"] -= 1

    import app.db
    monkeypatch.setattr(app.db, "connect", connect)
    monkeypatch.setattr(D, "load_companies", lambda conn: [{"name": "X AG", "lei": "L1", "starts": ["https://x.com"]}])
    monkeypatch.setattr(D, "load_state", lambda conn: {})
    seen = []

    def fake_discover(c):
        seen.append(state["open"])
        return {"name": c["name"], "lei": "L1", "status": "not_found"}

    monkeypatch.setattr(D, "discover", fake_discover)
    monkeypatch.setattr(D, "save", lambda conn, r: seen.append(("save", state["open"])))
    D.run(batch=5, max_minutes=5)
    assert seen == [0, ("save", 1)]


def test_discovered_rows_override_the_seed_list():
    seed = [{"name": "A", "lei": "LA", "status": "found", "page_url": "https://a.com/old"},
            {"name": "B", "lei": "LB", "status": "not_found"}]
    rows = [{"source_key": "LA", "name": "A", "lei": "LA", "status": "found", "page_url": "https://a.com/new",
             "format": "pdf", "company_id": "c"},
            {"source_key": "LB", "name": "B", "lei": "LB", "status": "found", "page_url": "https://b.com/c", "format": "xlsx"}]
    out = {s["name"]: s for s in C.merge_sources(seed, rows)}
    assert out["A"]["page_url"] == "https://a.com/new" and out["B"]["format"] == "xlsx"
    assert C.merge_sources(seed, [{"source_key": "LA", "name": "A", "status": "not_found"}]) == []
