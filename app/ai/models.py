"""List the models a provider offers (for the model dropdown in /settings/ai)."""
from __future__ import annotations

import httpx

from app import robots_gate

from app.ai import AIUnavailable, DEFAULT_BASE
from app.i18n import tl


def list_models(provider: str, base_url: str | None, key: str | None) -> list[dict]:
    if provider == "anthropic":
        import anthropic

        if not key:
            raise AIUnavailable("no_key", tl("An Anthropic API key is needed to list models.", "Zum Auflisten der Modelle ist ein Anthropic-API-Schlüssel nötig."))
        try:
            page = anthropic.Anthropic(api_key=key, timeout=30.0).models.list(limit=100)
        except anthropic.AuthenticationError as e:
            raise AIUnavailable("auth", tl("The provider rejected the API key.", "Der Anbieter hat den API-Schlüssel abgelehnt.")) from e
        except anthropic.APIConnectionError as e:
            raise AIUnavailable("unreachable", tl("The provider could not be reached.", "Der Anbieter war nicht erreichbar.")) from e
        except anthropic.APIStatusError as e:
            raise AIUnavailable("provider_error", tl(f"Provider error {e.status_code}.", f"Fehler beim Anbieter {e.status_code}.")) from e
        return [{"id": m.id, "label": getattr(m, "display_name", None) or m.id} for m in page.data]
    if provider == "claude_code":
        from app.ai.claude_code import models
        return models()
    if provider == "fake":
        return [{"id": "fake-model", "label": tl("Deterministic test model", "Deterministisches Testmodell")}]
    base = (base_url or DEFAULT_BASE.get(provider, "")).rstrip("/")
    if not base:
        raise AIUnavailable("config", tl("Enter the base URL first.", "Zuerst die Basis-URL eingeben."))
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        if provider == "ollama":
            root = base[:-3] if base.endswith("/v1") else base
            with robots_gate.exempt("AI endpoint entered by the user"):
                r = httpx.get(f"{root}/api/tags", headers=headers, timeout=20)
            r.raise_for_status()
            return [{"id": m["name"], "label": m["name"]} for m in r.json().get("models", [])]
        with robots_gate.exempt("AI endpoint entered by the user"):
            r = httpx.get(f"{base}/models", headers=headers, timeout=20)
        if r.status_code in (401, 403):
            raise AIUnavailable("auth", tl("The endpoint rejected the API key.", "Der Endpunkt hat den API-Schlüssel abgelehnt."))
        r.raise_for_status()
        data = r.json()
        items = data.get("data", data if isinstance(data, list) else [])
        return [{"id": m["id"], "label": m.get("name") or m["id"]} for m in items if isinstance(m, dict) and m.get("id")]
    except AIUnavailable:
        raise
    except (httpx.HTTPError, ValueError, KeyError) as e:
        raise AIUnavailable("unreachable", tl(f"Could not list models at {base} ({e.__class__.__name__}).",
                                             f"Die Modelle unter {base} ließen sich nicht abrufen ({e.__class__.__name__}).")) from e
