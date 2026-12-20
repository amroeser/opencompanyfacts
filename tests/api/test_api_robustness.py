"""Bad paths and missing reference sources are answered, not crashed on."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.analysis import reference
from app.main import app


def test_nul_in_path_is_a_client_error():
    assert TestClient(app, raise_server_exceptions=False).get("/v1/companies/%00/esg").status_code == 400


def test_stored_treasury_curve_is_used_before_the_website(monkeypatch):
    monkeypatch.setattr(reference, "_ust_year_stored", lambda y: {f"{y}-06-30": 0.04})
    monkeypatch.setattr(reference, "_get", lambda url: pytest.fail("website asked"))
    assert reference._ust_year(2023)["observations"] == {"2023-06-30": 0.04}


def test_website_is_asked_without_stored_curve(monkeypatch):
    def gone(url):
        raise httpx.HTTPError("404")
    monkeypatch.setattr(reference, "_ust_year_stored", lambda y: {})
    monkeypatch.setattr(reference, "_get", gone)
    with pytest.raises(httpx.HTTPError):
        reference._ust_year(2023)
