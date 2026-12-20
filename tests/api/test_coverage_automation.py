"""Coverage automation without hand work: report discovery, page-map variants, AIA certificates, local page maps.
Pure unit tests (no database, no network).

    .venv/bin/python -m pytest tests/api/test_coverage_automation.py -q
"""
import json
from datetime import date

from app import discover_reports as dr
from app.financials_pdf import pagemaps
from app.ingest_ir import aia_url
from app.pipeline_de import variants


def test_year_variants_cover_the_url_styles_seen_in_dax_reports():
    v = dr.year_variants("https://www.hauptversammlung.de/fileadmin/public/user_upload/EON_GB25.pdf", 2025, 2026)
    assert "https://www.hauptversammlung.de/fileadmin/public/user_upload/EON_GB26.pdf" in v
    v = dr.year_variants("https://x.example/annualreport-25/PSE-GB_Englisch_2025_.pdf", 2025, 2026)
    assert "https://x.example/annualreport-26/PSE-GB_Englisch_2026_.pdf" in v
    v = dr.year_variants("https://x.example/reports/annual-report-2024-2025.pdf", 2025, 2026)
    assert v[0] == "https://x.example/reports/annual-report-2025-2026.pdf"
    v = dr.year_variants("https://x.example/2025/_assets/downloads/cfs-consolidated-financial-statements-emd-ar25.pdf", 2025, 2026)
    assert "https://x.example/2026/_assets/downloads/cfs-consolidated-financial-statements-emd-ar26.pdf" in v


def test_link_score_prefers_the_target_years_annual_report():
    t = 2025
    assert dr.link_score("Annual Report 2025 (PDF, English) /media/ar-2025-en.pdf", t) > dr.link_score("Annual Report /media/ar.pdf", t) > 0
    assert dr.link_score("Geschäftsbericht 2025 /gb25.pdf", t) > 0
    assert dr.link_score("Sustainability Report 2025 /sr25.pdf", t) == 0
    assert dr.link_score("Remuneration report 2025 /rem.pdf", t) == 0
    assert dr.link_score("Annual Report 2024 /ar-2024.pdf", t) == 0
    assert dr.link_score("Q3 2025 interim report /q3.pdf", t) == 0


def test_pdf_links_reads_anchors_and_report_pages():
    html = """<a href="/files/annual-report-2025.pdf">Annual Report 2025</a>
              <a href="/files/sustainability-2025.pdf">Sustainability 2025</a>
              <a href="/investors/reports">Reports and presentations</a>
              <a href="https://other.example/x">Elsewhere</a>"""
    pdfs, pages = dr.pdf_links(html, "https://ir.example/investors", 2025)
    assert [u for _, u in pdfs] == ["https://ir.example/files/annual-report-2025.pdf"]
    assert pages == ["https://ir.example/investors/reports"]


def test_due_waits_for_the_fiscal_year_end_plus_60_days():
    assert not dr.due(2026, "2026-12-31", date(2027, 2, 1))
    assert dr.due(2026, "2026-12-31", date(2027, 3, 2))
    assert dr.due(2026, "2026-09-30", date(2026, 11, 30))   # Siemens-style fiscal year


def test_variants_try_other_parsers_and_the_next_balance_sheet_page():
    cfg = {"IS": [166], "CI": [167], "BS": [168], "CF": [170], "fiscal_year_end": "12-31", "auto": True}
    vs = variants(cfg)
    assert {"IS": [166], "CI": [167], "BS": [168], "CF": [170], "fiscal_year_end": "12-31", "parser": "columns"} in vs
    assert any(v["BS"] == [168, 169] for v in vs)
    assert not any(v.get("parser") == "auto" and v["BS"] == [168] for v in vs)  # the reading that already failed
    cfg2 = {"IS": [1], "BS": [2], "CF": [3]}
    assert not any(3 in v["BS"] for v in variants(cfg2))  # never borrow another statement's page


def test_locator_skips_contents_pages_and_knows_the_german_ci_title():
    from app.financials_pdf.locate import is_contents_page, title_line
    toc = "152\nE.ON Integrierter Geschäftsbericht 2025\nGewinn- und Verlustrechnung 153\nAufstellung der im Eigenkapital erfassten Erträge und Aufwendungen 154\nBilanz 155\nKapitalflussrechnung 157"
    assert is_contents_page(toc)
    ci = "Konzernabschluss\nAufstellung der im Eigenkapital erfassten Erträge und Aufwendungen\nin Mio € 2025 2024"
    assert title_line(ci, "CI") and not is_contents_page(ci)


def test_note_column_header_is_not_a_notes_page():
    from app.financials_pdf.locate import score_page
    nums = " ".join(f"{i}.{i:03d}" for i in range(100, 140))
    bs = f"Konzernabschluss → Bilanz 155\nBilanz\nBilanz – Aktiva\n31. Dezember\nin Mio € Anhang 2025 2024\nGoodwill 14 15.978 16.573\nSachanlagen Vorräte Eigenkapital Verbindlichkeiten Bilanzsumme Zahlungsmittel\n{nums}"
    assert score_page(bs, "BS") >= 8
    notes = f"Konzernabschluss → Anhang 162\nErläuterungen\n{nums}"
    assert score_page(notes, "BS") == 0


def test_worker_catches_up_missed_and_never_run_jobs():
    from datetime import UTC, datetime
    from app.worker import _next, first_due
    now = datetime(2026, 11, 30, 17, 10, tzinfo=UTC)
    daily_7 = lambda n: _next(n, minute=0, hour=7)  # noqa: E731
    assert first_due("market data", daily_7, now, {}) == now                                         # never ran
    assert first_due("market data", daily_7, now, {"market data": "2026-11-29T07:00:00+00:00"}) == now  # missed 30 Nov 07:00
    assert first_due("market data", daily_7, now, {"market data": "2026-11-30T07:00:05+00:00"}) == datetime(2026, 12, 1, 7, 0, tzinfo=UTC)


def test_aia_url_is_found_in_der_bytes():
    der = b"\x30\x82garbage\x86\x31http://secure.globalsign.com/cacert/gsrsaovsslca2018.crt\x30more"
    assert aia_url(der) == "http://secure.globalsign.com/cacert/gsrsaovsslca2018.crt"
    assert aia_url(b"no url here") is None


def test_local_page_maps_survive_and_curated_maps_win(tmp_path, monkeypatch):
    base, local = tmp_path / "pages.json", tmp_path / "data" / "pages.local.json"
    base.write_text(json.dumps({"_about": "x", "aaa": {"IS": [1], "BS": [2]}, "bbb": {"IS": [5], "BS": [6], "auto": True}}))
    monkeypatch.setattr(pagemaps, "BASE", base)
    monkeypatch.setattr(pagemaps, "LOCAL", local)
    pages = pagemaps.load()
    pages["ccc"] = {"IS": [9], "BS": [10], "auto": True}
    pages["bbb"] = {"IS": [5], "BS": [6, 7], "auto": True, "variant": "parser=columns"}
    pages["aaa"] = {"IS": [1], "BS": [3], "auto": True}  # a pipeline map must not replace a curated one
    pagemaps.save(pages)
    again = pagemaps.load()
    assert again["ccc"]["BS"] == [10] and again["bbb"]["BS"] == [6, 7]
    assert again["aaa"] == {"IS": [1], "BS": [2]}
