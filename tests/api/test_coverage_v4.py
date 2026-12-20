"""Coverage v4: listing-status rules, disk-safe storage helpers, SEC country mapping."""
from datetime import date, timedelta

from app import storage
from app.listing import derive

REF = date(2026, 11, 6)


def row(**kw):
    base = {"gleif_entity_status": None, "gleif_date": None, "dereg_form": None, "dereg_filed": None, "last_periodic": None,
            "last_bar": None, "provider": None, "ref_date": REF, "cik": None, "index_code": None, "index_as_of": None,
            "ticker": None, "mic": None, "figi_result": None, "figi_date": None, "isins_tried": 0, "isins": 0,
            "sec_meta": False, "esef": False, "ua_ifrs": False}
    return {**base, **kw}


def test_inactive_wins():
    s, b = derive(row(gleif_entity_status="INACTIVE", last_bar=REF), None, REF)
    assert s == "inactive" and "GLEIF" in b


def test_form25_after_last_periodic_is_delisted():
    s, b = derive(row(cik="1", dereg_form="25-NSE", dereg_filed=date(2025, 5, 1), last_periodic=date(2025, 2, 1)), {"1": "NYSE"}, REF)
    assert s == "delisted" and "25-NSE" in b
    s, _ = derive(row(cik="1", dereg_form="15-12B", dereg_filed=date(2020, 5, 1), last_periodic=date(2025, 2, 1)), {"1": "NYSE"}, REF)
    assert s == "listed"  # re-listed later: periodic reports continued


def test_prices_recent_and_stopped():
    assert derive(row(last_bar=REF - timedelta(days=3), provider="yfinance"), None, REF)[0] == "listed"
    assert derive(row(last_bar=REF - timedelta(days=90), provider="yfinance"), None, REF)[0] == "delisted"
    # between 14 and 30 days: no price verdict, falls through
    assert derive(row(last_bar=REF - timedelta(days=20)), None, REF)[0] == "unknown"


def test_esef_rules():
    assert derive(row(esef=True, ticker="SIE", mic="XETR", figi_result="ok SIE GY BBG"), None, REF)[0] == "listed"
    s, b = derive(row(esef=True, figi_result="no equity listing found", isins=12, isins_tried=10), None, REF)
    assert s == "debt_only" and "12 ISINs" in b
    s, b = derive(row(esef=True, isins=3), None, REF)
    assert s == "unknown" and "pending" in b


def test_index_and_ua():
    assert derive(row(index_code="MDAX", index_as_of=REF), None, REF)[0] == "listed"
    s, b = derive(row(ua_ifrs=True), None, REF)
    assert s == "unknown" and "EDRPOU" in b


def test_storage_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "OBJECTS", tmp_path)
    monkeypatch.setenv("MARKDOWN_GZIP", "1")
    n = storage.write_text("markdown/x.md", "Hallo " * 1000)
    assert (tmp_path / "markdown/x.md.gz").exists() and not (tmp_path / "markdown/x.md").exists()
    assert n < 6000 and storage.read_text("markdown/x.md") == "Hallo " * 1000
    monkeypatch.setenv("MARKDOWN_GZIP", "0")
    storage.write_text("markdown/x.md", "plain")
    assert storage.read_text("markdown/x.md") == "plain" and not (tmp_path / "markdown/x.md.gz").exists()


def test_drop_fact_cache_keeps_calc(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "OBJECTS", tmp_path)
    (tmp_path / "xbrl-json").mkdir()
    (tmp_path / "xbrl-json" / "F1.json").write_text("{}" * 100)
    pkg = tmp_path / "esef-packages" / "F1"
    pkg.mkdir(parents=True)
    (pkg / "a_pre.xml").write_text("x" * 50)
    (pkg / "_calc.json").write_text("[]")
    assert storage.drop_fact_cache("F1") == 250
    assert [p.name for p in pkg.iterdir()] == ["_calc.json"]


def test_sec_country(monkeypatch):
    from app import ingest_edgar
    monkeypatch.setattr(ingest_edgar, "_COUNTRY_NAMES", {"japan": "JP", "canada (federal level)": "CA"})
    assert ingest_edgar.sec_country({"addresses": {"business": {"stateOrCountry": "CA"}}}) == "US"
    assert ingest_edgar.sec_country({"addresses": {"business": {"stateOrCountry": "M0", "stateOrCountryDescription": "Japan"}}}) == "JP"
    assert ingest_edgar.sec_country({"addresses": {}, "stateOfIncorporation": "Z4",
                                     "stateOfIncorporationDescription": "CANADA (FEDERAL LEVEL)"}) == "CA"
    assert ingest_edgar.sec_country({"addresses": {"business": {"stateOrCountry": "P7"}}}) == "NL"
    assert ingest_edgar.sec_country({"addresses": {}}) is None
