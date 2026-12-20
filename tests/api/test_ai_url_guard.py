"""Visitor-supplied AI base URLs must not let the server reach internal services (SSRF)."""
import dataclasses

import pytest
from fastapi.testclient import TestClient

from app import ai
from app.main import app


@pytest.fixture
def production(monkeypatch):
    import app.core.config as config

    prod = dataclasses.replace(config.settings(), env="production")
    monkeypatch.setattr(config, "settings", lambda: prod)


@pytest.mark.parametrize("url", ["http://169.254.169.254/latest", "https://127.0.0.1:11434/v1", "https://10.0.0.5/v1",
                                 "https://user:pw@api.example.org/v1", "file:///etc/passwd"])
def test_internal_or_unsafe_urls_are_refused_in_production(production, url):
    with pytest.raises(ai.AIUnavailable) as e:
        ai.byok_url_check(url)
    assert e.value.reason == "config"


def test_public_models_route_refuses_internal_base_url(production):
    r = TestClient(app).post("/v1/ai/models", json={"provider": "openai_compatible", "base_url": "http://169.254.169.254"},
                             headers={"X-AI-Key": "sk-test-not-used"})
    assert r.status_code == 503 and "base URL is not allowed" in r.json()["detail"], r.text


def test_scheme_and_credentials_checked_outside_production(monkeypatch):
    monkeypatch.delenv("WEBHOOKS_ALLOW_PRIVATE_TARGETS", raising=False)
    with pytest.raises(ai.AIUnavailable):
        ai.byok_url_check("ftp://example.org/")
    with pytest.raises(ai.AIUnavailable):
        ai.byok_url_check("https://user:pw@example.org/")
    with pytest.raises(ai.AIUnavailable):            # internal addresses: refused outside production too
        ai.byok_url_check("http://localhost:11434/v1")
    monkeypatch.setenv("WEBHOOKS_ALLOW_PRIVATE_TARGETS", "1")
    ai.byok_url_check("http://localhost:11434/v1")  # local Ollama on a development machine: explicit opt-in
