"""Server texts of the core, macro, indices, trust, saved-search and supply-chain routes follow the request language
(app.i18n): English by default, German when API_LANG is "de". No database needed."""
import pytest

from app import i18n
from app.macro.catalog import INDICATORS, INDICATORS_DE, LICENCE_DE, SOURCES


@pytest.fixture
def de():
    token = i18n.API_LANG.set("de")
    yield
    i18n.API_LANG.reset(token)


def _ind(code):
    c, label, unit, cat, desc, prio, _ = next(x for x in INDICATORS if x[0] == code)
    return {"code": c, "label": label, "unit": unit, "category": cat, "description": desc, "source_priority": prio}


def test_german_texts_cover_every_catalog_entry():
    assert set(INDICATORS_DE) == {i[0] for i in INDICATORS}
    assert set(LICENCE_DE) == set(SOURCES)


def test_macro_indicator_english_by_default():
    from app.routers.macro import _indicator
    ind = _indicator(_ind("unemployment"), {})
    assert ind.label == "Unemployment rate" and ind.category == ind.category_label == "Labour"


def test_macro_indicator_german_keeps_keys(de):
    from app.routers.macro import _indicator, _licence
    ind = _indicator(_ind("unemployment"), {})
    assert ind.label == "Arbeitslosenquote" and ind.category_label == "Arbeitsmarkt"
    assert ind.category == "Labour" and ind.unit == "%" and ind.code == "unemployment"  # keys and units unchanged
    assert _licence("wb", "World Bank, CC BY 4.0") == "Weltbank, CC BY 4.0"


def test_filing_type_and_registry_labels(de):
    from app.main import REGISTRY_IDS, _type_texts
    r = _type_texts({"type_code": "AR", "type_name": "Annual report", "type_description": "x"})
    assert r["type_name"] == "Geschäftsbericht" and r["type_code"] == "AR"
    assert _type_texts({"type_code": None, "type_name": None})["type_name"] is None
    assert i18n.pick(REGISTRY_IDS["edinet_code"][0]) == "EDINET-Code"


def test_filing_type_english_unchanged():
    from app.main import _type_texts
    r = {"type_code": "AR", "type_name": "Annual report", "type_description": "x"}
    assert _type_texts(r) == r


def test_supply_chain_note(de):
    from app.routers.supply_chain import NOTE
    assert i18n.pick(NOTE).startswith("Regelbasiert")
    i18n.API_LANG.set("en")
    assert i18n.pick(NOTE).startswith("Extracted by rules")
