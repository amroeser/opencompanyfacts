"""Texts the server writes for financials, screener, scores, rates, trend signals, consensus, company loads and estimates
follow the request's language (app.i18n): English by default, German when asked for. Pure: no database."""
from datetime import date

import pytest

from app import company_load as cl
from app import completeness as cp
from app.estimates import attribution
from app.financials import ratios, template
from app.i18n import API_LANG
from app.routers import consensus, rates, screener
from app.scores import models
from app.trends.signals import localize as localize_reasons
from app.trends.signals import phase_of

ROW = dict(id="x", slug="x", name="X", lei="LEI0000000000000000X", wikidata_id=None, homepage_url=None, oics_code=None, industry_label=None,
           mmdd=None, idx=None, listed=True, flags=None, years=None, texts=0, text_error=None, last_fy=None, last_price=None, price_status=None,
           price_symbol=None, ticker=False, ticker_result=None, shares=False, chunks=False, chunks_open=False, guidance=False, people=False,
           news=False, news_note=None, instruments=False)


@pytest.fixture
def de():
    token = API_LANG.set("de")
    yield
    API_LANG.reset(token)


def test_english_by_default():
    assert template.label("revenue", "Revenue") == "Revenue" and ratios.label("roe", "Return on equity") == "Return on equity"
    assert models.zone_label("safe") == "safe" and rates.cross_note().startswith("Cross rate")
    assert attribution("fake").startswith("Source: Fake provider")


def test_labels_and_notes_in_german(de):
    assert template.label("revenue", "Revenue") == "Umsatzerlöse" and template.label("total_assets", "Total assets") == "Bilanzsumme"
    assert template.label("x_some_ifrs_item", "Some IFRS item") == "Some IFRS item"   # auto items keep the IFRS label
    assert template.describe("Formula: a - b") == "Formel: a - b"
    assert ratios.label("equity_ratio", "Equity ratio") == "Eigenkapitalquote"
    assert models.zone_label("distress") == "gefährdet"
    d = models.localize({"signals": [{"code": "cfo_positive", "label": "Operating cash flow > 0", "pass": True}], "note": "fewer than 2 pillars computable"})
    assert d["signals"][0]["label"] == "Operativer Cashflow > 0" and d["signals"][0]["pass"] is True and d["note"].startswith("weniger als")
    assert rates.fx_source()["name"].startswith("Europäische Zentralbank") and rates.cross_note().startswith("Kreuzkurs")
    assert rates._meta({"id": "bbk_bund", "label": "German Federal securities (zero-coupon yields)", "source": "Deutsche Bundesbank",
                        "source_url": "u", "licence": rates.ECB_LIC, "kind": "zero", "currency": "EUR", "country": "DE"})["label"].startswith("Bundeswertpapiere")
    assert consensus._label().startswith("Vom Unternehmen") and consensus._label("Provider's own note") == "Provider's own note"
    assert consensus._short_sources()["AMF"]["name"].endswith("(Frankreich)")
    assert screener.SCORES["piotroski_f"][2][1].startswith("0–9") and attribution("fake").startswith("Quelle: Fake provider")


def test_reasons_are_stored_in_both_languages_and_shown_in_one(de):
    p = phase_of({"research_n": 0, "media_n": 0}, {})
    assert p["phase"] == "unknown" and p["reasons"][0]["text"].startswith("Too little data") and p["reasons"][0]["text_de"].startswith("Zu wenige Daten")
    shown = localize_reasons(p["reasons"])
    assert shown[0]["text"].startswith("Zu wenige Daten") and "text_de" not in shown[0]
    assert localize_reasons([{"text": "Old stored reason", "holds": None}])[0]["text"] == "Old stored reason"


def test_completeness_items_in_german(de):
    its = cp.items(ROW, set(), None, 0, date(2026, 12, 3), [])
    rep = next(i for i in its if i["key"] == "reports")
    assert rep["why"].startswith("2025 not searched yet") and rep["why_de"].startswith("2025 noch nicht gesucht")
    shown = cp.localize(rep)
    assert shown["label"] == "Geschäftsbericht" and shown["why"].startswith("2025 noch nicht gesucht") and "why_de" not in shown
    assert shown["when"] == "nachts 01:40" and shown["job"] == rep["job"]
    row = {"id": "l", "company_id": "c", "origin": "click", "status": "done", "report_job_id": None, "created_at": None, "started_at": None,
           "finished_at": None, "error": cl.QUEUE_FULL, "missing": cp.missing({"items": its}),
           "steps": [{"key": "search", "label": "Search for annual reports", "status": "skipped", "seconds": None, "note": "already there"}]}
    out = cl.public(None, row)
    assert out["steps"][0]["label"] == "Suche nach Geschäftsberichten" and out["steps"][0]["note"] == "schon vorhanden"
    assert out["error"].startswith("Die Daten sind geladen") and all("why_de" not in m for m in out["missing"])
