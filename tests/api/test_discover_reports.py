"""Report discovery strategies (app/discover_reports.py): pure unit tests, no network, no database.

    .venv/bin/python -m pytest tests/api/test_discover_reports.py -q
"""
from datetime import date

from app import discover_reports as dr


def test_wikidata_item_page_gives_every_official_website():
    html = """<div class="wikibase-statementgroupview" id="P856" data-property-id="P856">
      <div class="wikibase-statementgroupview-property"><a href="/wiki/Property:P856">official website</a></div>
      <div class="wikibase-snakview-value"><a rel="nofollow" class="external free" href="https://www.merckgroup.com/">x</a></div>
      <div class="wikibase-snakview-value"><a rel="nofollow" class="external free" href="https://www.emdgroup.com/">y</a></div>
      </div><div class="wikibase-statementgroupview listview-item" id="P2002">
      <a class="external free" href="https://twitter.com/x">t</a></div>"""
    assert dr.wikidata_websites(html) == ["https://www.merckgroup.com/", "https://www.emdgroup.com/"]
    assert dr.wikidata_websites("<html>no P856</html>") == []


def test_registrable_domain_and_own_hosts():
    assert dr.registrable("reports.emdgroup.com") == "emdgroup.com"
    assert dr.registrable("www.example.co.uk") == "example.co.uk"
    s = dr.Search({}, [], [2025], print, 0, domains={"vonovia.de"})
    assert s.own("report.vonovia.com")      # same name, other top-level domain
    assert not s.own("www.example.com")


def test_agm_portal_pages_are_matched_by_name_and_numbered_variants():
    locs = ["https://p.example/hv-termine/detail/eon-se.html", "https://p.example/hv-termine/detail/eon-se-3.html",
            "https://p.example/hv-termine/detail/leoni-ag.html", "https://p.example/hv-termine/detail/merck-kgaa-2.html",
            "https://p.example/hv-termine/detail/siemens-ag-4.html", "https://p.example/hv-termine/detail/siemens-energy-ag.html",
            "https://p.example/hv-termine/detail/porsche-automobil-holding-se-1.html"]
    assert dr.portal_pages(locs, ["E.ON SE"]) == locs[:2]
    assert dr.portal_pages(locs, ["MERCK Kommanditgesellschaft auf Aktien", "Merck KGaA"]) == [locs[3]]
    assert dr.portal_pages(locs, ["Siemens Aktiengesellschaft"]) == [locs[4]]      # exact name beats the prefix match
    assert dr.portal_pages(locs, ["Porsche Automobil Holding SE"]) == [locs[6]]
    assert dr.portal_pages(locs, ["Zalando SE"]) == []


def test_wkn_is_read_from_german_isins_only():
    assert dr.wkn_of("DE000ENAG999") == "ENAG99"
    assert dr.wkn_of("DE0006599905") == "659990"
    assert dr.wkn_of("NL0012169213") is None and dr.wkn_of(None) is None


def test_two_digit_years_in_file_names():
    assert dr.link_score("EON_GB25.pdf https://p.example/fileadmin/EON_GB25.pdf", 2025) >= 5
    assert dr.link_score("EON_GB25.pdf https://p.example/fileadmin/EON_GB25.pdf", 2024) == 0
    u = "https://c.example/media-download/Annual%20Report_Zalando%20SE_22_EN_230603_sc.pdf"
    assert dr.link_score(u, 2021) == 0 and dr.link_score(u, 2022) >= 5
    assert dr.link_score("Annual report https://x.example/2025-annual-report-v01-00-en.pdf", 2025) >= 5
    # the directory names the upload month, the file name the fiscal year
    assert dr.link_score("https://x.example/files/2025-03/annual-report-2024.pdf", 2025) == 0
    assert dr.link_score("Tagesordnung EON_TO26.pdf https://p.example/EON_TO26.pdf", 2025) == 0


def test_pdf_check_reads_the_title_year():
    body = "lorem " * 50
    assert dr.judge(300, f"Annual Report 2025 {body} 2024", 2025) is None
    assert dr.judge(300, f"Geschäftsbericht 2022 {body} 2023", 2023) == "the title names 2022"
    assert dr.judge(300, f"Annual Report 2023/2024 {body}", 2024) is None    # fiscal-year pair: the end year counts
    assert dr.judge(2, "Annual Report 2025", 2025).startswith("2 pages")
    assert dr.judge(300, f"Sustainability Report 2025 {body}", 2025) == "no annual-report title in the first pages"
    assert dr.title_year("Siemens Report for fiscal 2025") is None


def test_period_end_from_the_first_pages():
    assert dr.period_end_in("Konzernabschluss zum 30. September 2025 ... 30. September 2025", 2025) == "2025-09-30"
    assert dr.period_end_in("as of December 31, 2025 and 31 December 2025", 2025) == "2025-12-31"
    assert dr.period_end_in("Bilanz zum 31.12.2024", 2024) == "2024-12-31"
    assert dr.period_end_in("published 12 March 2026", 2025) is None


def test_wanted_years_backfill_history_and_respect_the_due_date():
    assert dr.wanted_years(set(), None, date(2026, 11, 30)) == [2025, 2024, 2023, 2022, 2021]
    assert dr.wanted_years({2025, 2023}, None, date(2026, 11, 30)) == [2024, 2022, 2021]
    assert dr.wanted_years(set(), "2025-09-30", date(2026, 11, 30), 2) == [2026, 2025]   # fiscal year to September
    assert dr.wanted_years(set(), None, date(2027, 2, 1), 1) == [2025]                   # 2026 not due before March


def test_retry_rules_for_misses():
    today = date(2026, 11, 30)
    assert dr.retry_due(None, [2025], today)
    assert not dr.retry_due(None, [], today)
    assert not dr.retry_due({"years": [2025], "tried": "2026-11-28", "version": dr.DISCOVERY_VERSION}, [2025], today)
    assert dr.retry_due({"years": [2025], "tried": "2026-11-20", "version": dr.DISCOVERY_VERSION}, [2025], today)
    assert not dr.retry_due({"years": [2022], "tried": "2026-11-20", "version": dr.DISCOVERY_VERSION}, [2022], today)   # history only: monthly
    assert dr.retry_due({"years": [2024], "tried": "2026-11-29", "version": dr.DISCOVERY_VERSION}, [2025, 2024], today)  # a new year is due


def test_bot_challenges_are_recognised_and_plain_errors_are_not():
    assert dr.challenged(403, {"Server": "cloudflare", "cf-ray": "1"}, b"<title>Just a moment...</title>")
    assert dr.challenged(403, {"Server": "AkamaiGHost"}, b"Access Denied")
    assert dr.challenged(403, {"cf-mitigated": "challenge"}, b"")
    assert not dr.challenged(404, {"Server": "cloudflare"}, b"not found")
    assert not dr.challenged(403, {"Server": "nginx"}, b"<h1>403 Forbidden</h1>")
    assert not dr.challenged(403, {"Server": "AmazonS3"}, b"<Error><Code>AccessDenied</Code><Message>Access Denied</Message>")
    assert not dr.challenged(200, {"Server": "cloudflare"}, b"Just a moment")
    assert dr.challenged(200, {"x-iinfo": "61-8"}, b'<html><script src="/_Incapsula_Resource?SWJIYLWA=5074"></script></html>')


def test_links_meta_refresh_and_page_priority():
    html = """<base href="https://r.example/en/"><meta http-equiv="refresh" content="0; URL=de/">
              <a href="_assets/downloads/entire-x-ar25.pdf">Entire report</a>
              <a href="investors/reports.html">Reports</a><a href="careers.html">Careers</a>
              <a href="mailto:ir@x.example">mail</a>"""
    pdfs, pages, refresh = dr.extract_links(html, "https://r.example/")
    assert pdfs == [("https://r.example/en/_assets/downloads/entire-x-ar25.pdf", "Entire report")]
    assert refresh == "https://r.example/en/de/"
    assert [u for u, _ in pages] == ["https://r.example/en/investors/reports.html", "https://r.example/en/careers.html"]
    years = [2025]
    assert dr.page_priority("https://r.example/en/investors/reports.html", "Reports", years) > 0
    assert dr.page_priority("https://r.example/en/careers.html", "Careers", years) == 0
    assert dr.page_priority("https://annualreport2025.example.com/", "Annual Report 2025", years) >= 5


def test_combined_reports_and_report_parts():
    assert dr.link_score("Annual and Sustainability Report 2025 https://x.example/HM_ASR25_en.pdf", 2025) >= 5
    assert dr.link_score("https://x.example/corporatereport/2025/Symrise_GB25_Weitere_Informationen_EN.pdf", 2025) == 0
    whole = dr.link_score("https://x.example/2025/Symrise_GB25_Konzernabschluss_EN.pdf", 2025)
    assert whole > dr.link_score("https://x.example/2025/Symrise_GB25_EN.pdf", 2025) > 0
    body = "lorem " * 50
    assert dr.judge(300, f"Annual and Sustainability Report 2025 {body}", 2025) is None
    assert dr.judge(300, f"Airbus SE FY 2025 Financial Statements {body}", 2025) is None


def test_the_parent_companys_own_statements_are_not_the_group_report():
    body = "lorem " * 50
    assert dr.judge(300, f"Allianz SE Geschäftsbericht 2023 Jahresabschluss und Lagebericht {body}", 2023) == \
        "the parent company's own financial statements, not the group's"
    assert dr.judge(300, f"Geschäftsbericht 2023 Konzernabschluss und Jahresabschluss {body}", 2023) is None


def _mock(monkeypatch, routes: dict):
    """ingest_ir's client answering from a dict {url: (status, headers, body)}; no delay, fresh robots state."""
    import httpx
    from app import ingest_ir as ir

    def handler(request):
        status, headers, body = routes.get(str(request.url), (404, {}, b""))
        return httpx.Response(status, headers=headers, content=body)
    monkeypatch.setattr(ir, "client", httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(ir, "HOST_DELAY_S", 0)
    monkeypatch.setattr(ir, "_robots", {})
    monkeypatch.setattr(dr, "BLOCKED", set())
    monkeypatch.setattr(dr, "_next_slot", {})


def test_robots_txt_is_checked_on_every_redirect_hop(monkeypatch):
    _mock(monkeypatch, {
        "https://a.example/robots.txt": (200, {}, b"User-agent: *\nAllow: /"),
        "https://a.example/report.pdf": (302, {"location": "https://b.example/private/report.pdf"}, b""),
        "https://b.example/robots.txt": (200, {}, b"User-agent: *\nDisallow: /private/"),
        "https://b.example/private/report.pdf": (200, {"content-type": "application/pdf"}, b"%PDF-1.7"),
        "https://a.example/ok.pdf": (301, {"location": "/files/ok.pdf"}, b""),
        "https://a.example/files/ok.pdf": (200, {"content-type": "application/pdf"}, b"%PDF-1.7 x"),
    })
    assert dr.fetch("https://a.example/report.pdf", log=lambda *_: None) is None
    r = dr.fetch("https://a.example/ok.pdf", log=lambda *_: None)
    assert r.url == "https://a.example/files/ok.pdf" and r.body.startswith(b"%PDF")
    assert dr.is_pdf_url("https://a.example/ok.pdf", log=lambda *_: None)


def test_a_challenged_host_is_left_alone(monkeypatch):
    _mock(monkeypatch, {
        "https://c.example/robots.txt": (403, {"server": "cloudflare"}, b"Just a moment..."),
        "https://c.example/": (403, {"server": "cloudflare", "cf-mitigated": "challenge"}, b"Just a moment..."),
    })
    seen = []
    assert dr.fetch("https://c.example/", log=seen.append) is None
    assert "c.example" in dr.BLOCKED and seen and "bot challenge" in seen[0]
    assert not dr.allowed("https://c.example/investors")   # no further request to that host


def test_agm_portal_step_checks_the_wkn(monkeypatch):
    def page(wkn):
        return f"""<html><body>Hauptversammlung E.ON SE <a href="/fileadmin/EON_GB25.pdf">EON_GB25.pdf</a>
                           <a href="/fileadmin/EON_TO26.pdf">EON_TO26.pdf</a> WKN: {wkn} Art: Namensaktie</body></html>""".encode()
    _mock(monkeypatch, {
        "https://p.example/robots.txt": (200, {}, b"User-agent: *\nSitemap: https://p.example/sitemap.xml"),
        "https://p.example/sitemap.xml": (200, {"content-type": "application/xml"},
                                          b"<urlset><url><loc>https://p.example/detail/eon-se-3.html</loc></url>"
                                          b"<url><loc>https://p.example/detail/eon-ag.html</loc></url></urlset>"),
        "https://p.example/detail/eon-se-3.html": (200, {"content-type": "text/html"}, page("ENAG99")),
        "https://p.example/detail/eon-ag.html": (200, {"content-type": "text/html"}, page("761440")),
    })
    monkeypatch.setattr(dr, "AGM_PORTALS", ("https://p.example/",))
    monkeypatch.setattr(dr, "_portal_cache", {})
    s = dr.Search({"name": "E.ON SE", "isin": "DE000ENAG999"}, [], [2025], lambda *_: None, float("inf"))
    monkeypatch.setattr(s, "validate", lambda: None)
    dr.agm_portals(s)
    assert list(s.cands) == ["https://p.example/fileadmin/EON_GB25.pdf", "https://p.example/fileadmin/EON_TO26.pdf"]
    assert {v[2] for v in s.cands.values()} == {"https://p.example/detail/eon-se-3.html"}


def test_sitemap_locs_absolute_and_run_together(monkeypatch):
    _mock(monkeypatch, {
        "https://s.example/robots.txt": (200, {}, b"User-agent: *\nAllow: /"),
        "https://s.example/sitemap.xml": (200, {"content-type": "application/xml"},
            b"<urlset><url><loc>https://s.examplehttps://cdn.example/ar-2025.pdf#page=93</loc></url>"
            b"<url><loc>/en/annual-report-2025/downloads.html</loc></url></urlset>"),
    })
    children, locs = dr.sitemap_locs("https://s.example/sitemap.xml", log=lambda *_: None)
    assert children == [] and locs == ["https://cdn.example/ar-2025.pdf", "https://s.example/en/annual-report-2025/downloads.html"]


def test_the_file_name_outweighs_a_report_directory():
    d = "https://x.example/documents/corporate/investors/annual-reports/2025/"
    assert dr.link_score(d + "2025-annual-report-v01-00-en.pdf", 2025) > dr.link_score(d + "2025-financial-data-2021-2025-en.pdf", 2025)
    assert dr.link_score(d + "Annual-Report-2025.pdf", 2025) > dr.link_score(d + "List-of-Shareholdings-2025.pdf", 2025)


def test_esef_links_are_recognised():
    lei = "MINO79WLOO247M1IL051"
    assert dr.is_esef_href("https://x.example/files/2026-02/mino79wloo247m1il051-2025-12-31-1-en.zip", "", lei)
    assert dr.is_esef_href("https://x.example/esef/report.xhtml", "ESEF report 2025")
    assert dr.is_esef_href("https://x.example/dl/529900ABCDEFGHIJKL12-2025-12-31-de.zip", "Download")
    assert not dr.is_esef_href("https://x.example/investors/reports.html", "Reports 2025-03-12")
    assert not dr.is_esef_href("https://x.example/assets/A1B2C3D4E5F6G7H8IJ12.html", "Products")
    assert not dr.is_esef_href("https://x.example/files/annual-report-2025.pdf", "ESEF")
    u = "https://x.example/files/2026-02/mino79wloo247m1il051-2025-12-31-1-en.zip"
    assert dr.esef_score(u, "", 2025, lei) > dr.esef_score("https://x.example/esef-2025.zip", "", 2025, lei) > 0
    assert dr.esef_score("https://x.example/esef-2024.zip", "", 2025, lei) == 0
    assert dr.esef_score("https://x.example/lei-2025-06-30-en.zip", "", 2025, lei) == 0   # half-year report
    ka = dr.esef_score("https://x.example/2026/Beiersdorf-annual-report-ka-2025.zip", "", 2025, lei)
    assert ka > dr.esef_score("https://x.example/2026/Beiersdorf_AG_JA-2025-ESEF.zip", "", 2025, lei)


def test_esef_period_and_entity_are_read_from_the_contexts():
    lei = "529900OAREIS0MOPTW25"
    x = f"""<ix:header><xbrli:context id="c1"><xbrli:entity><xbrli:identifier scheme="http://standards.iso.org/iso/17442">{lei}</xbrli:identifier></xbrli:entity>
            <xbrli:period><xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period></xbrli:context>
            <xbrli:context id="c2"><xbrli:period><xbrli:instant>2024-12-31</xbrli:instant></xbrli:period></xbrli:context></ix:header>"""
    end, leis = dr.esef_facts(x)
    assert end == "2025-12-31" and leis == {lei}
    assert dr.judge_esef((end, leis, "xhtml"), 2025, lei) is None
    assert dr.judge_esef((end, leis, "xhtml"), 2024, lei) == "the reporting period ends 2025-12-31"
    assert dr.judge_esef((end, leis, "xhtml"), 2025, "529900D82I6R9601CF26").startswith("another entity")
    assert dr.judge_esef("no inline XBRL", 2025, lei) == "no inline XBRL"


def test_an_esef_report_replaces_the_pdf_of_the_same_year():
    disc = {"documents": [], "misses": {}}
    c = {"name": "X AG", "lei": "529900D82I6R9601CF26", "index": "DAX"}
    found = {2025: ("https://x.example/ar-2025.pdf", "crawl", "p", "2025-12-31"),
             2024: ("https://x.example/ar-2024.pdf", "crawl", "p", "2024-12-31")}
    esef = {2025: ("https://x.example/x-2025-12-31-en.zip", "crawl", "p", "2025-12-31", "esef_zip")}
    dr.record(disc, c, [], [2025, 2024, 2023], found, date(2026, 11, 30), esef, [2025, 2024])
    got = {(d["fiscal_year"], d["format"]) for d in disc["documents"]}
    assert got == {(2025, "esef_zip"), (2024, "pdf")}
    assert disc["misses"][c["lei"]]["years"] == [2024, 2023]   # 2024 ESEF and 2023 still open

# ───────────────────────── the run always ends within its budget ─────────────────────────

import sys  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402

import httpx  # noqa: E402


def test_pdf_text_extraction_is_killed_after_its_time_limit():
    """pdfminer looped for an hour on one report (nested XObjects); the parser now runs in a process that is killed."""
    started = time.monotonic()
    out = dr.parse_pdf_head(b"%PDF-1.7", limit=1, cmd=[sys.executable, "-c", "import time; time.sleep(60)"])
    assert out == "unreadable (text extraction took over 1 s)"
    assert time.monotonic() - started < 20


def test_pdf_parser_answers_are_read():
    ok = [sys.executable, "-c", "import json,sys; sys.stdin.buffer.read(); print(json.dumps({'pages': 212, 'text': 'Annual Report 2025'}))"]
    assert dr.parse_pdf_head(b"%PDF", cmd=ok) == (212, "Annual Report 2025")
    err = [sys.executable, "-c", "import json; print(json.dumps({'error': 'PDFSyntaxError'}))"]
    assert dr.parse_pdf_head(b"%PDF", cmd=err) == "unreadable (PDFSyntaxError)"
    assert dr.parse_pdf_head(b"%PDF", cmd=[sys.executable, "-c", "raise SystemExit(3)"]) == "unreadable (parser exit 3)"


def test_pdf_probe_reads_the_first_pages_of_a_real_pdf():
    from app import pdf_probe
    # the smallest valid one-page PDF with a text line
    stream = b"BT /F1 12 Tf 72 720 Td (Annual Report 2025) Tj ET"
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    pdf, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % x for x in offsets)
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    n, text = pdf_probe.head(pdf)
    assert n == 1 and "Annual Report 2025" in text


def test_no_request_starts_after_the_company_deadline(monkeypatch):
    monkeypatch.setattr(dr, "allowed", lambda url: (_ for _ in ()).throw(AssertionError("no request expected")))
    dr._ctx.deadline = time.monotonic() - 1
    try:
        assert dr.fetch("https://reports.example.com/ar2025.pdf") is None
        assert dr.deadline_left() <= 0
    finally:
        del dr._ctx.deadline
    assert dr.deadline_left() == float("inf")


def test_a_host_that_times_out_repeatedly_is_left_alone(monkeypatch):
    host = "slow.example.com"
    monkeypatch.setattr(dr, "SLOW", set())
    monkeypatch.setattr(dr, "_strikes", dr.Counter())
    lines = []
    for _ in range(dr.SLOW_HOST_STRIKES - 1):
        dr.strike(host, lines.append)
    assert host not in dr.SLOW and not lines
    dr.strike(host, lines.append)
    assert host in dr.SLOW and len(lines) == 1
    assert dr.allowed(f"https://{host}/annual-report-2025.pdf") is False  # decided before robots.txt is asked


def test_a_trickling_download_is_cut_and_counts_against_its_host(monkeypatch):
    def slow_body():
        for _ in range(20):
            time.sleep(0.2)
            yield b"x" * 10

    transport = httpx.MockTransport(lambda req: httpx.Response(200, headers={"content-type": "application/pdf"},
                                                               content=slow_body()))
    monkeypatch.setattr(dr.ir, "client", httpx.Client(transport=transport))
    monkeypatch.setattr(dr, "FETCH_MAX_S", 0.5)
    monkeypatch.setattr(dr, "allowed", lambda url: True)
    monkeypatch.setattr(dr, "_polite", lambda url: None)
    monkeypatch.setattr(dr, "SLOW", set())
    monkeypatch.setattr(dr, "_strikes", dr.Counter())
    started = time.monotonic()
    assert dr.fetch("https://trickle.example.com/ar.pdf", log=lambda *a: None) is None
    assert time.monotonic() - started < 3
    assert dr._strikes["trickle.example.com"] == 1


def test_the_run_never_waits_past_its_deadline(monkeypatch):
    """One company stuck (here: waiting on an event) must not keep the run, and the others, from ending."""
    release = threading.Event()
    finished = []

    def job(j):
        if j == "stuck":
            release.wait(60)
        finished.append(j)

    started = time.monotonic()
    try:
        stuck = dr.run_all(job, ["a", "stuck", "b", "c"], threads=2, deadline=time.monotonic() + 1, grace=0.5)
        assert stuck == 1
        assert sorted(finished) == ["a", "b", "c"]
        assert time.monotonic() - started < 5
        assert dr._stop.is_set() and dr.deadline_left() == 0
    finally:
        release.set()
        dr._stop.clear()


def test_a_run_that_ends_in_time_stops_nothing():
    assert dr.run_all(lambda j: None, [1, 2, 3], threads=2, deadline=time.monotonic() + 30) == 0
    assert not dr._stop.is_set()


def test_share_isin_from_the_companys_instruments():
    """Index members without an ISIN in the index list get the one of their own shares (for the WKN on AGM portals)."""
    adidas = ["CA0069281057|EDMXXX|active", "DE000A1EWWW0|ESVUFR|active", "US00687A1079|EDXXXX|active"]
    assert dr.share_isin(adidas, "DE") == "DE000A1EWWW0"            # depositary receipts never
    adtran = ["DE000A3MQBT1|ESVUFR|terminated", "DE0005103006|ESVUFR|active"]
    assert dr.share_isin(adtran, "DE") == "DE0005103006"            # active before terminated
    ksb = ["DE0006292030|EPNXXX|active", "DE0006292006|ESVUFR|active"]
    assert dr.share_isin(ksb, "DE") == "DE0006292006"               # ordinary before preference shares
    assert dr.share_isin(["DE0005190037|EPNXXX|active"], "DE") == "DE0005190037"
    airbus = ["US0092791005|EDSXXX|active", "NL0000235190|ESVUFR|active"]
    assert dr.share_isin(airbus, "NL") == "NL0000235190"
    assert dr.share_isin(["AT0000A0E9W5|ESVUFR|active"], None) == "AT0000A0E9W5"
    assert dr.share_isin([], "DE") is None and dr.share_isin(None, "DE") is None
    assert dr.share_isin(["XS2240505268||active"], "DE") is None   # bonds and unknown kinds are no shares


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, sql, params):
        return self

    def fetchall(self):
        return self.rows


def test_index_members_from_the_database_get_isin_and_country_and_need_a_lei():
    row = dict(name="Kontron AG", lei="5299002PSXXMVHB26433", country_code="AT", homepage_url="http://www.kontron.com",
               ir_url=None, wikidata_id=None, fiscal_year_end_mmdd=None, index_code="SDAX", isin_as_listed=None,
               equities=["AT0000A0E9W5|ESVUFR|active"])
    no_lei = dict(row, name="Douglas Group AG", lei=None, equities=[])
    curated = {"companies": [{"name": "SAP SE", "lei": "529900D6BF99LW9R2E68", "isin": None}]}
    sap = dict(row, name="SAP SE", lei="529900D6BF99LW9R2E68", country_code="DE", index_code="DAX",
               equities=["DE0007164600|ESVUFR|active", "US8030542042|EDSXXX|active"])
    out = {c["name"]: c for c in dr.companies_to_check(_Rows([row, no_lei, sap]), curated)}
    assert set(out) == {"Kontron AG", "SAP SE"}            # a member without a LEI could not be filed
    assert out["Kontron AG"]["isin"] == "AT0000A0E9W5" and out["Kontron AG"]["country"] == "AT"
    assert out["SAP SE"]["isin"] == "DE0007164600"         # a curated entry without an ISIN gets one too


def test_agm_portal_pages_of_issuers_without_a_wkn_need_the_exact_name():
    locs = ["https://p.example/hv-termine/detail/qiagen-2.html", "https://p.example/hv-termine/detail/qiagen-holding-x.html",
            "https://p.example/hv-termine/detail/redcare-pharmacy-3.html", "https://p.example/hv-termine/detail/stabilus-se.html"]
    assert dr.portal_pages(locs, ["QIAGEN N.V."], exact_only=True) == [locs[0]]
    assert dr.portal_pages(locs, ["QIAGEN N.V."]) == [locs[0]]
    assert dr.portal_pages(locs, ["Redcare Pharmacy N.V."], exact_only=True) == [locs[2]]
    assert dr.portal_pages(locs, ["Stabilus"], exact_only=True) == [locs[3]]
    assert dr.portal_pages(locs, ["Redcare"], exact_only=True) == []          # a prefix is not enough without a WKN


def test_company_name_in_a_reports_first_pages():
    assert dr.name_in_text("Annual Report 2025 QIAGEN N.V. Venlo", ["QIAGEN N.V."])
    assert dr.name_in_text("Geschäftsbericht 2025 der Redcare Pharmacy", ["Redcare Pharmacy N.V."])
    assert not dr.name_in_text("Annual Report 2025 Redcare Logistics", ["Redcare Pharmacy N.V."])
    assert not dr.name_in_text("Annual Report 2025 Stabilusberg AG", ["Stabilus SE"])
    assert not dr.name_in_text("anything", [None, ""])


def test_portal_pdf_of_an_issuer_without_wkn_counts_only_when_it_names_the_company(monkeypatch):
    heads = {"https://p.example/a.pdf": (180, "Annual Report 2025 of another company"),
             "https://p.example/b.pdf": (180, "QIAGEN Annual Report 2025")}
    monkeypatch.setattr(dr, "pdf_head", lambda u, log=print: heads[u])
    s = dr.Search({"name": "QIAGEN N.V.", "lei": "54930036WK3GMCN17Z57"}, [], [2025], lambda *a: None, float("inf"))
    s.add("https://p.example/a.pdf", "Annual Report 2025", "agm-portal-name", "https://p.example/qiagen-3.html")
    s.validate()
    assert 2025 not in s.found
    s.add("https://p.example/b.pdf", "Annual Report 2025", "agm-portal-name", "https://p.example/qiagen-3.html")
    s.validate()
    assert s.found[2025][0] == "https://p.example/b.pdf"


def test_companies_named_on_the_command_line_are_searched_despite_the_retry_interval():
    today = date(2026, 12, 1)
    miss = {"years": [2025, 2024], "tried": "2026-12-01", "version": dr.DISCOVERY_VERSION}
    assert not dr.should_search(miss, [2025, 2024], today)
    assert dr.should_search(miss, [2025, 2024], today, forced=True)
    assert not dr.should_search(miss, [], today, forced=True)       # nothing wanted: nothing to search


def test_wkn_on_a_portal_page_is_matched_against_every_share_class():
    assert dr.wkn_matches("AUMOV1", {"AUM0V1"}, exact_name=False)          # O typed for 0
    assert dr.wkn_matches("SHA015", {"SHA001", "SHA015"}, exact_name=False)
    assert not dr.wkn_matches("SHA015", {"SHA001"}, exact_name=True)        # letters: no block rule
    assert dr.wkn_matches("608343", {"608340"}, exact_name=True)            # Hornbach Holding: same block
    assert not dr.wkn_matches("608343", {"608340"}, exact_name=False)       # only on a page of the exact name
    assert not dr.wkn_matches("716460", {"608340"}, exact_name=True)
    assert not dr.wkn_matches("A1PHFF", set(), exact_name=True)


def test_single_word_portal_pages_match_a_longer_company_name():
    locs = ["https://p.example/hv-termine/detail/auto1-ag-3.html", "https://p.example/hv-termine/detail/auto1-ag.html",
            "https://p.example/hv-termine/detail/autohaus-ag.html"]
    assert dr.portal_pages(locs, ["AUTO1 Group SE"]) == locs[:2]           # the WKN check decides (agm_portals)
    assert dr.portal_pages(locs, ["AUTO1 Group SE"], exact_only=True) == []


def test_an_empty_portal_sitemap_is_read_again_later(monkeypatch):
    calls = []
    monkeypatch.setattr(dr, "_portal_cache", {})
    monkeypatch.setattr(dr, "allowed", lambda url: True)
    monkeypatch.setattr(dr, "sitemap_locs", lambda sm, log=print: (calls.append(sm), ([], []))[1])
    portal = "https://portal.example/"
    assert dr.portal_locs(portal, lambda *a: None) == []
    assert dr.portal_locs(portal, lambda *a: None) == [] and len(calls) == 1      # not again at once
    dr._portal_cache[portal] = (time.monotonic() - dr.PORTAL_RETRY_S - 1, [])
    monkeypatch.setattr(dr, "sitemap_locs", lambda sm, log=print: (calls.append(sm), ([], [portal + "x.html"]))[1])
    assert dr.portal_locs(portal, lambda *a: None) == [portal + "x.html"]
    assert len(calls) == 2


def test_agm_portal_pages_by_wkn_and_by_exact_name(monkeypatch):
    base = "https://p.example/hv-termine/detail/"
    pages = {base + "schaeffler-ag.html": ("SHA001", "Schaeffler_GB23.pdf", "Geschäftsbericht 2023"),
             base + "schaeffler-ag-4.html": ("SHA015", "Schaeffler_GB25.pdf", "Geschäftsbericht 2025"),
             base + "schaeffler-holding-ag.html": ("ABC123", "Other_GB25.pdf", "Geschäftsbericht 2025")}
    monkeypatch.setattr(dr, "portal_locs", lambda portal, log=print: list(pages))

    class R:
        def __init__(self, u):
            self.url = u
            wkn, pdf, text = pages[u]
            self.html = f'<p><span>WKN:</span> {wkn}</p><a href="/fileadmin/{pdf}">{text}</a>'

        def text(self):
            return self.html

    monkeypatch.setattr(dr, "get_html", lambda u, log=print: R(u))
    monkeypatch.setattr(dr.Search, "validate", lambda self: None)
    s = dr.Search({"name": "Schaeffler AG", "isin": "DE000SHA0019"}, [], [2025, 2023], lambda *a: None, float("inf"))
    dr.agm_portals(s)
    got = {u.rsplit("/", 1)[-1]: how for u, (_, how, _) in s.cands.items()}
    assert got == {"Schaeffler_GB23.pdf": "agm-portal", "Schaeffler_GB25.pdf": "agm-portal-name"}


def test_a_connection_closed_by_the_server_is_retried_on_a_new_one(monkeypatch):
    """Apache's keep-alive timeout (5 s) equals the delay between two requests to a host: the pooled connection is
    often closed just as it is reused, and AGM-portal PDFs were lost to "Server disconnected"."""
    calls = []

    def handler(req):
        calls.append(req.url)
        if len(calls) == 1:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.", request=req)
        return httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF-1.7 ...")

    monkeypatch.setattr(dr.ir, "client", httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(dr, "allowed", lambda url: True)
    monkeypatch.setattr(dr, "_polite", lambda url: None)
    r = dr.fetch("https://portal.example/fileadmin/AR_GB25.pdf", log=lambda *a: None)
    assert r is not None and r.status == 200 and r.body.startswith(b"%PDF") and len(calls) == 2



def test_ingest_download_retries_a_connection_closed_by_the_server(monkeypatch):
    """The discovered reports are downloaded again by app.ingest_ir: the same keep-alive race must not lose them."""
    calls = []

    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.", request=req)
        return httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF-1.7 ...")

    monkeypatch.setattr(dr.ir, "client", httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(dr.ir, "_wait", lambda host: None)
    body, ctype, _ = dr.ir.download("https://portal.example/fileadmin/AR_GB25.pdf")
    assert body.startswith(b"%PDF") and ctype == "application/pdf" and len(calls) == 2
    calls.clear()
    monkeypatch.setattr(dr.ir, "client", httpx.Client(transport=httpx.MockTransport(
        lambda req: (_ for _ in ()).throw(httpx.RemoteProtocolError("gone", request=req)))))
    try:
        dr.ir.download("https://portal.example/x.pdf")
        raise AssertionError("a second failure is raised")
    except httpx.RemoteProtocolError:
        pass


def test_misses_of_an_older_search_are_retried_at_once():
    from datetime import date

    from app.discover_reports import DISCOVERY_VERSION, retry_due
    today = date(2026, 12, 1)
    miss = {"years": [2025], "tried": "2026-12-01", "version": DISCOVERY_VERSION}
    assert not retry_due(miss, [2025], today)
    assert retry_due({**miss, "version": DISCOVERY_VERSION - 1}, [2025], today)
    assert retry_due({"years": [2025], "tried": "2026-12-01"}, [2025], today)  # no version: older search


# ── complete English reports for FULL_REPORT_INDICES (DAX DIGITAL MONITOR panel) ──

DE_HEAD = "Geschäftsbericht 2023 der Gesellschaft. " + "Die Entwicklung und der Umsatz des Konzerns wird mit den Zielen für das Jahr verglichen. " * 6
EN_HEAD = "Annual Report 2023 of the Group. " + "The development and the revenue of the group is compared with the targets for the year. " * 6


def test_text_language_by_function_words():
    assert dr.text_language(DE_HEAD) == "de"
    assert dr.text_language(EN_HEAD) == "en"
    assert dr.text_language("Annual Report 2023") is None  # too little text to tell


def test_full_history_only_for_the_listed_indices():
    assert dr.full_history({"index": "DAX"}) == dr.FULL_REPORT_INDICES["DAX"]
    assert dr.full_history({"index": "MDAX"}) is None
    assert dr.full_history({}) is None


def test_floors_from_what_the_database_holds():
    state = {"any": {2021, 2022, 2023, 2024}, "full": {2022, 2023, 2024}, "en_full": {2024}, "urls": set()}
    f = dr.floors(state, pending={2023}, years=[2025, 2024, 2023, 2022, 2021, 2020])
    assert f == {2025: "any", 2022: "en_full", 2021: "full", 2020: "any"}


def test_whole_report_and_english_rank_before_statements_part():
    whole = dr.link_score("entire-basf-ar23.pdf /en/entire-basf-ar23.pdf", 2023) + dr.whole_bonus("/en/entire-basf-ar23.pdf")
    part = dr.link_score("cfs-financial-statements-basf-gb23.pdf /de/cfs-financial-statements-basf-gb23.pdf", 2023) + dr.whole_bonus("/de/cfs-financial-statements-basf-gb23.pdf")
    assert whole > part


def _search(monkeypatch, heads, floor):
    monkeypatch.setattr(dr, "pdf_head", lambda u, log=print: heads[u])
    s = dr.Search({"name": "BASF SE", "lei": "529900PM64WH8AF1E917", "index": "DAX", "_floor": floor}, [], [2023],
                  lambda *a: None, float("inf"))
    for u in heads:
        s.add(u, f"Annual Report 2023 {u}", "crawl", "test")
    return s


def test_a_short_german_report_is_only_a_fallback_while_the_complete_english_one_is_looked_for(monkeypatch):
    heads = {"https://x.example/de/konzernabschluss-gb23.pdf": (15, DE_HEAD),
             "https://x.example/en/annual-report-2023.pdf": (320, EN_HEAD)}
    s = _search(monkeypatch, heads, {2023: "any"})
    s.validate()
    assert s.found[2023][0] == "https://x.example/en/annual-report-2023.pdf"


def test_the_best_fallback_is_taken_when_no_complete_english_report_exists(monkeypatch):
    heads = {"https://x.example/de/konzernabschluss-gb23.pdf": (15, DE_HEAD),
             "https://x.example/de/geschaeftsbericht-2023.pdf": (300, DE_HEAD)}
    s = _search(monkeypatch, heads, {2023: "any"})
    s.validate()
    assert 2023 not in s.found
    assert s.fallback[2023][1][0] == "https://x.example/de/geschaeftsbericht-2023.pdf"
    assert s.fallback[2023][0] == (True, False)


def test_a_german_report_is_not_taken_again_when_a_complete_german_one_is_known(monkeypatch):
    heads = {"https://x.example/de/geschaeftsbericht-2023.pdf": (300, DE_HEAD)}
    s = _search(monkeypatch, heads, {2023: "en_full"})
    s.validate()
    assert 2023 not in s.found and 2023 not in s.fallback


def test_companies_outside_the_full_report_indices_keep_the_usual_rule(monkeypatch):
    heads = {"https://x.example/de/konzernabschluss-gb23.pdf": (15, DE_HEAD)}
    s = _search(monkeypatch, heads, {})
    s.validate()
    assert s.found[2023][0] == "https://x.example/de/konzernabschluss-gb23.pdf"


# ── Internet Archive step ──

def test_cdx_rows_keep_archived_pdfs_with_status_200():
    text = ("https://bericht.basf.com/2021/de/_assets/downloads/entire-basf-gb21.pdf 20261120095616 200 21893992\n"
            "https://bericht.basf.com/2021/de/x.pdf 20220101000000 404 100\n"
            "https://bericht.basf.com/2021/de/index.html 20220101000000 200 100\n")
    rows = dr.cdx_rows(text)
    assert rows == [("https://bericht.basf.com/2021/de/_assets/downloads/entire-basf-gb21.pdf", "20261120095616", 21893992)]
    assert dr.archived(*rows[0][:2]) == "https://web.archive.org/web/20261120095616id_/https://bericht.basf.com/2021/de/_assets/downloads/entire-basf-gb21.pdf"


def test_wayback_hosts_from_known_reports_without_portals():
    hosts = dr.wayback_hosts(["https://bericht.basf.com/2024/de/a.pdf", "https://bericht.basf.com/2025/de/b.pdf",
                              "https://www.hauptversammlung.de/fileadmin/x.pdf"], {"basf.com"})
    assert hosts == ["bericht.basf.com", "www.basf.com"]


def test_an_archived_candidate_is_scored_by_its_original_url():
    orig = "https://bericht.basf.com/2021/de/_assets/downloads/entire-basf-gb21.pdf"
    url = dr.archived(orig, "20261120095616")
    assert dr.link_score(f"{orig} {url}", 2021) > 0
    assert dr.link_score(f"{orig} {url}", 2022) == 0



def test_report_sections_and_years_of_microsites():
    assert dr.section_file("https://reports.emdgroup.com/en/annualreport/2021/_assets/downloads/nt-notes-emd-ar21.pdf")
    assert dr.section_file("https://bericht.basf.com/2023/de/_assets/downloads/cfs-financial-statements-basf-gb23.pdf")
    assert not dr.section_file("https://bericht.basf.com/2021/de/_assets/downloads/entire-basf-gb21.pdf")
    assert not dr.section_file("https://www.hochtief.com/fileadmin/2019_HOCHTIEF_Group_Report.pdf")
    assert not dr.year_fits("https://x/6-DE_Rheinmetall_GB_2022.pdf", "Geschäftsbericht 2019 2020 2021 2022", 2019)
    assert dr.year_fits("https://x/entire-basf-gb21.pdf", "", 2021)
    assert not dr.year_fits("https://x/report.pdf", "2022 2022 2022 2019", 2019)
    assert dr.year_fits("https://x/report.pdf", "Annual Report 2019 2019 2018", 2019)
    assert dr.report_rank(300, "", "https://x/nt-notes-emd-ar21.pdf")[0] is False


def test_sibling_variants_whole_report_beside_a_section_file():
    v = dr.sibling_variants("https://bericht.basf.com/2021/de/_assets/downloads/cfs-financial-statements-basf-gb21.pdf")
    assert "https://bericht.basf.com/2021/de/_assets/downloads/entire-basf-gb21.pdf" in v
    assert "https://report.basf.com/2021/en/_assets/downloads/entire-basf-ar21.pdf" in v


def test_sibling_variants_other_language_edition_and_year():
    url = "https://report.telekom.com/annual-report-2024/_assets/downloads/entire-dtag-ar24.pdf"
    v = dr.sibling_variants(url)
    assert v == ["https://bericht.telekom.com/geschaeftsbericht-2024/_assets/downloads/entire-dtag-gb24.pdf"]
    assert "https://bericht.telekom.com/geschaeftsbericht-2023/_assets/downloads/entire-dtag-gb23.pdf" in dr.year_variants(v[0], 2024, 2023)


def test_sibling_variants_leave_unrelated_files_alone():
    assert dr.sibling_variants("https://www.example.com/media/report.pdf") == []


def test_file_years_read_upper_case_report_codes():
    assert dr._file_years("Symrise_GB24.pdf") == {2024}
    assert not dr.year_fits("https://www.hauptversammlung.de/fileadmin/public/user_upload/Symrise_GB24.pdf", "", 2022)
