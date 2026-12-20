"""Shared AI provider layer. Every feature of the platform works without it.

    from app.ai import complete, AIUnavailable
    r = complete("Explain ...", system="...", feature="report_drafting")   # -> AIResult(text, model, usage, ...)

Providers
  anthropic          Claude via the official Anthropic SDK (default model claude-opus-5-5, cheaper option
                     claude-sonnet-5-5). Adaptive thinking, explicit effort, server-side refusal fallback ("default").
  openai_compatible  any endpoint implementing POST {base_url}/chat/completions (self-hosted gateways, vLLM, ...).
  ollama             a local Ollama server through its OpenAI-compatible endpoint (default http://localhost:11434/v1).
Configuration: environment (AI_PROVIDER, AI_MODEL, AI_CHEAP_MODEL, AI_BASE_URL, ANTHROPIC_API_KEY, OPENAI_API_KEY,
  AI_MONTHLY_TOKEN_BUDGET) or the admin page /settings/ai (row in `ai_settings`, which wins over the environment).
  Keys stored server-side are encrypted with Fernet (key derived from OPENCOMPANYFACTS_SECRET_KEY); without that secret
  the server refuses to store keys. Bring-your-own key: sent per request in `X-AI-Key` (optionally `X-AI-Provider`,
  `X-AI-Model`, `X-AI-Base-URL`), held only in the browser, never stored or logged, not counted against the budget.
Usage (tokens per feature and month, no prompt text) is recorded in `ai_usage`; the monthly budget applies to the
instance key only.
"""
from __future__ import annotations

import base64
import hashlib
import time
from dataclasses import dataclass, field

import httpx

from app import robots_gate

from app.core.config import _get
from app.db import connect
from app.i18n import pick, tl

DEFAULT_MODELS = {"anthropic": ("claude-opus-5-5", "claude-sonnet-5-5"), "claude_code": ("opus", "sonnet"),
                  "fake": ("fake-model", "fake-model"), "openai_compatible": ("", ""),
                  "ollama": ("llama3.1", "llama3.1")}
DEFAULT_BASE = {"ollama": "http://localhost:11434/v1", "lmstudio": "http://localhost:1234/v1"}
KEYLESS = {"ollama", "claude_code", "fake"}   # claude_code: the CLI's own login is used when no setup-token is stored
FEATURES = {      # (English, German); feature_labels() gives them in the request's language
    "report_drafting": ("Draft report sections with citations", "Berichtsabschnitte mit Belegen entwerfen"),
    "report_review": ("Review a report against the DVFA checklist", "Bericht anhand der DVFA-Checkliste prüfen"),
    "explain_number": ("Explain a number and its source", "Eine Zahl und ihre Quelle erklären"),
    "filing_qa": ("Questions over the company's filings", "Fragen zu den Berichten des Unternehmens"),
    "decision_support": ("Decision-support synthesis (dissertation layer)", "Synthese zur Entscheidungsunterstützung (Dissertationsebene)"),
    "fund_assessment": ("Assessment of a fund from its SEC filings", "Einschätzung eines Fonds aus seinen SEC-Meldungen"),
    "trend_names": ("Names and one-line context for trend radar topics (cheap model)",
                    "Namen und einzeiliger Kontext für Themen des Trendradars (günstiges Modell)"),
}


def feature_labels() -> dict[str, str]:
    return {k: pick(v) for k, v in FEATURES.items()}
# Models that accept the server-side refusal fallback ("default" form, beta server-side-fallback-2026-07-01)
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-fable-5-1", "claude-sonnet-5-5"}
DATA_NOTICE = (("When an AI feature runs, the prompt is sent to the configured provider: your question or draft, "
                "the company's name, figures from its filings and passages of filing text that were retrieved for "
                "the question; for a fund, the figures from its SEC filings; for the trend radar, a topic's key phrases and quoted sentences from annual reports. No account data, API keys of this instance or other users' content are sent. "
                "With a local Ollama server nothing leaves the instance."),
               ("Wenn eine KI-Funktion läuft, geht der Prompt an den eingestellten Anbieter: die Frage oder der Entwurf, der Name "
                "des Unternehmens, Zahlen aus seinen Berichten und die zur Frage gefundenen Textpassagen; bei einem Fonds die Zahlen "
                "aus seinen SEC-Meldungen; beim Trendradar die Schlüsselbegriffe eines Themas und zitierte Sätze aus Geschäftsberichten. "
                "Kontodaten, API-Schlüssel dieser Instanz und Inhalte anderer Nutzer werden nicht gesendet. Mit einem lokalen "
                "Ollama-Server verlässt nichts die Instanz."))      # (English, German): pick(DATA_NOTICE)


class AIUnavailable(Exception):
    """AI is off, not configured, disabled for the feature, over budget, or the provider failed."""

    def __init__(self, reason: str, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.retry_after = retry_after      # seconds the provider asked to wait


@dataclass
class AIResult:
    text: str
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    stop_reason: str | None = None
    byok: bool = False
    meta: dict = field(default_factory=dict)


# ───────────────────────── settings ─────────────────────────

def _fernet():
    secret = _get("OPENCOMPANYFACTS_SECRET_KEY")
    if not secret:
        return None
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def encrypt_key(key: str) -> str:
    f = _fernet()
    if f is None:
        raise AIUnavailable("no_secret", tl("OPENCOMPANYFACTS_SECRET_KEY is not set: the server cannot store API keys. "
                                            "Use an environment variable or bring your own key in the browser.",
                                            "OPENCOMPANYFACTS_SECRET_KEY ist nicht gesetzt: Der Server kann keine API-Schlüssel speichern. "
                                            "Eine Umgebungsvariable verwenden oder einen eigenen Schlüssel im Browser hinterlegen."))
    return f.encrypt(key.encode()).decode()


def decrypt_key(token: str | None) -> str | None:
    if not token:
        return None
    f = _fernet()
    if f is None:
        return None
    try:
        return f.decrypt(token.encode()).decode()
    except Exception:  # wrong secret or corrupted value: treat as missing, never raise the token
        return None


def mask(key: str | None) -> str | None:
    return None if not key else ("•" * 8 + key[-4:] if len(key) > 8 else "•" * len(key))


_CACHE: dict = {"ts": 0.0, "row": None}


def _db_row() -> dict | None:
    if time.monotonic() - _CACHE["ts"] < 10:
        return _CACHE["row"]
    row = None
    try:
        with connect() as conn:
            row = conn.execute("select * from ai_settings where id = 1").fetchone()
    except Exception:  # table missing before the migration: environment only
        row = None
    _CACHE.update(ts=time.monotonic(), row=row)
    return row


def invalidate() -> None:
    _CACHE["ts"] = 0.0


def settings() -> dict:
    """Effective settings (no secrets): DB row over environment over defaults."""
    row = _db_row() or {}
    env_provider = _get("AI_PROVIDER") or ("anthropic" if _get("ANTHROPIC_API_KEY") else
                                           "openai_compatible" if _get("OPENAI_API_KEY") and _get("AI_BASE_URL") else "off")
    provider = row.get("provider") or env_provider
    d_model, d_cheap = DEFAULT_MODELS.get(provider, ("", ""))
    stored_key = decrypt_key(row.get("api_key_enc"))
    env_key = (_get("ANTHROPIC_API_KEY") if provider == "anthropic" else _get("OPENAI_API_KEY") if provider == "openai_compatible"
               else _get("CLAUDE_CODE_OAUTH_TOKEN") if provider == "claude_code" else None)
    features = {k: True for k in FEATURES}
    features.update(row.get("features") or {})
    budget = row.get("monthly_token_budget")
    if budget is None and _get("AI_MONTHLY_TOKEN_BUDGET"):
        budget = int(_get("AI_MONTHLY_TOKEN_BUDGET"))
    return {
        "provider": provider,
        "model": row.get("model") or _get("AI_MODEL") or d_model,
        "cheap_model": row.get("cheap_model") or _get("AI_CHEAP_MODEL") or d_cheap,
        "base_url": row.get("base_url") or _get("AI_BASE_URL") or DEFAULT_BASE.get(provider, ""),
        "features": features,
        "monthly_token_budget": budget,
        "allow_byok": row.get("allow_byok", True) if row else True,
        "key_source": "stored (encrypted)" if stored_key else "environment" if env_key else
                      ("CLI login" if provider == "claude_code" else "not needed" if provider in KEYLESS else "none"),
        "key_masked": mask(stored_key or env_key),
        "_key": stored_key or env_key,
        "updated_at": row.get("updated_at").isoformat() if row.get("updated_at") else None,
        "can_store_keys": _fernet() is not None,
    }


def public_status() -> dict:
    s = settings()
    configured = s["provider"] != "off" and (s["_key"] or s["provider"] in KEYLESS)
    return {"enabled": bool(configured), "provider": s["provider"], "model": s["model"], "cheap_model": s["cheap_model"],
            "features": {k: bool(configured and v) for k, v in s["features"].items()}, "feature_labels": feature_labels(),
            "allow_byok": s["allow_byok"], "usage_this_month": usage_this_month(), "monthly_token_budget": s["monthly_token_budget"],
            "data_notice": pick(DATA_NOTICE)}


def usage_this_month() -> int:
    try:
        with connect() as conn:
            r = conn.execute("""select coalesce(sum(input_tokens + output_tokens), 0) as n from ai_usage
                                where month = date_trunc('month', current_date)::date and not byok""").fetchone()
        return int(r["n"])
    except Exception:
        return 0


def _record(feature: str, res: AIResult) -> None:
    try:
        with connect() as conn:
            conn.execute("""insert into ai_usage (month, feature, provider, model, input_tokens, output_tokens, byok)
                            values (date_trunc('month', current_date)::date, %s, %s, %s, %s, %s, %s)""",
                         (feature, res.provider, res.model, res.input_tokens, res.output_tokens, res.byok))
            conn.commit()
    except Exception:
        pass


# ───────────────────────── providers ─────────────────────────

def anthropic_params(model: str, system: str | None, messages: list[dict], max_tokens: int, effort: str, prefix: str | None = None,
                     schema: dict | None = None) -> dict:
    """Messages API parameters. `prefix` is the part shared by the calls of one report: it stands before everything that changes
    and carries the cache mark. Thinking is adaptive; effort is always explicit; JSON comes from output_config.format."""
    kw: dict = {"model": model, "max_tokens": max_tokens, "messages": messages, "thinking": {"type": "adaptive"}, "output_config": {"effort": effort}}
    if schema:
        kw["output_config"]["format"] = {"type": "json_schema", "schema": schema}
    if prefix:
        kw["system"] = ([{"type": "text", "text": system}] if system else []) + [{"type": "text", "text": prefix, "cache_control": {"type": "ephemeral"}}]
    elif system:
        kw["system"] = system
    return kw


def _anthropic(key: str, model: str, system: str | None, messages: list[dict], max_tokens: int, effort: str,
               base_url: str | None = None, prefix: str | None = None, schema: dict | None = None, retries: int | None = None) -> AIResult:
    import anthropic

    client = anthropic.Anthropic(api_key=key, timeout=180.0, max_retries=2 if retries is None else retries, **({"base_url": base_url} if base_url else {}))
    kwargs = anthropic_params(model, system, messages, max_tokens, effort, prefix, schema)
    if model in FALLBACK_MODELS:
        kwargs["betas"] = ["server-side-fallback-2026-07-01"]
        kwargs["fallbacks"] = "default"
    try:
        resp = client.beta.messages.create(**kwargs)
    except anthropic.AuthenticationError as e:
        raise AIUnavailable("auth", tl("The provider rejected the API key.", "Der Anbieter hat den API-Schlüssel abgelehnt.")) from e
    except anthropic.PermissionDeniedError as e:
        raise AIUnavailable("permission", tl("The API key has no access to this model.", "Der API-Schlüssel hat keinen Zugriff auf dieses Modell.")) from e
    except anthropic.NotFoundError as e:
        raise AIUnavailable("model", tl(f"Model '{model}' not found at the provider.", f"Modell '{model}' beim Anbieter nicht gefunden.")) from e
    except anthropic.RateLimitError as e:
        raise AIUnavailable("rate_limited", tl("The provider's rate limit was reached; try again shortly.", "Das Ratenlimit des Anbieters ist erreicht; bitte gleich erneut versuchen."), _retry_after(e)) from e
    except anthropic.BadRequestError as e:
        raise AIUnavailable("bad_request", tl(f"The provider refused the request ({e.status_code}).", f"Der Anbieter hat die Anfrage abgelehnt ({e.status_code}).")) from e
    except anthropic.APIStatusError as e:
        raise AIUnavailable("provider_error", tl(f"Provider error {e.status_code}.", f"Fehler beim Anbieter {e.status_code}.")) from e
    except anthropic.APIConnectionError as e:
        raise AIUnavailable("unreachable", tl("The provider could not be reached.", "Der Anbieter war nicht erreichbar.")) from e
    if resp.stop_reason == "refusal":
        raise AIUnavailable("refusal", tl("The model declined this request.", "Das Modell hat diese Anfrage abgelehnt."))
    text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
    # input_tokens of the result is the whole prompt; the cached parts are listed in meta
    read = getattr(resp.usage, "cache_read_input_tokens", 0) or 0
    write = getattr(resp.usage, "cache_creation_input_tokens", 0) or 0
    return AIResult(text=text, provider="anthropic", model=resp.model, input_tokens=resp.usage.input_tokens + read + write,
                    output_tokens=resp.usage.output_tokens, stop_reason=resp.stop_reason, meta={"cache_read": read, "cache_write": write})


def _retry_after(e) -> float | None:
    try:
        return float(e.response.headers.get("retry-after"))
    except (AttributeError, TypeError, ValueError):
        return None


def _openai_compatible(provider: str, key: str | None, model: str, base_url: str, system: str | None,
                       messages: list[dict], max_tokens: int) -> AIResult:
    if not base_url:
        raise AIUnavailable("config", tl("No base URL configured for the OpenAI-compatible provider.", "Für den OpenAI-kompatiblen Anbieter ist keine Basis-URL eingestellt."))
    msgs = ([{"role": "system", "content": system}] if system else []) + messages
    headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})}
    # OpenAI's current models refuse `max_tokens`, other servers may not know its successor: the one that fits first, the other
    # only when the server refused this very parameter (no tokens are billed for a refused request)
    limits = ["max_completion_tokens", "max_tokens"]
    if httpx.URL(base_url).host != "api.openai.com":
        limits.reverse()
    try:
        with robots_gate.exempt("AI endpoint entered by the user"):
            for limit in limits:
                r = httpx.post(base_url.rstrip("/") + "/chat/completions", headers=headers, timeout=300,
                               json={"model": model, "messages": msgs, limit: max_tokens})
                if r.status_code not in (400, 422) or limit not in r.text:
                    break
    except httpx.HTTPError as e:
        raise AIUnavailable("unreachable", tl(f"The {provider} endpoint could not be reached.", f"Der Endpunkt von {provider} war nicht erreichbar.")) from e
    if r.status_code == 429:
        try:
            wait = float(r.headers.get("retry-after") or "")
        except ValueError:
            wait = None
        raise AIUnavailable("rate_limited", tl("The provider's rate limit was reached; try again shortly.", "Das Ratenlimit des Anbieters ist erreicht; bitte gleich erneut versuchen."), wait)
    if r.status_code in (401, 403):
        raise AIUnavailable("auth", tl("The provider rejected the API key.", "Der Anbieter hat den API-Schlüssel abgelehnt."))
    if r.status_code >= 400:
        raise AIUnavailable("provider_error", tl(f"Provider error {r.status_code}.", f"Fehler beim Anbieter {r.status_code}."))
    data = r.json()
    choice = (data.get("choices") or [{}])[0]
    usage = data.get("usage") or {}
    return AIResult(text=(choice.get("message") or {}).get("content") or "", provider=provider, model=data.get("model") or model,
                    input_tokens=int(usage.get("prompt_tokens") or 0), output_tokens=int(usage.get("completion_tokens") or 0),
                    stop_reason=choice.get("finish_reason"))


def complete(prompt: str | list[dict], *, system: str | None = None, feature: str = "general", max_tokens: int = 8000,
             effort: str = "medium", cheap: bool = False, byok: dict | None = None, model: str | None = None,
             prefix: str | None = None, schema: dict | None = None, retries: int | None = None) -> AIResult:
    """Run one completion. `byok` = {key, provider?, model?, base_url?} from request headers (never stored).

    Raises AIUnavailable with a user-readable message; callers fall back to their non-AI output.
    """
    s = settings()
    messages = [{"role": "user", "content": prompt}] if isinstance(prompt, str) else prompt
    want = model
    if byok and byok.get("key"):
        if not s["allow_byok"]:
            raise AIUnavailable("byok_disabled", tl("This instance does not accept personal API keys.", "Diese Instanz nimmt keine persönlichen API-Schlüssel an."))
        provider = byok.get("provider") or ("anthropic" if s["provider"] in ("off", "anthropic") else s["provider"])
        d_model, d_cheap = DEFAULT_MODELS.get(provider, ("", ""))
        model = byok.get("model") or (d_cheap if cheap else d_model) or s["model"]
        key, base_url, is_byok = byok["key"], byok.get("base_url") or DEFAULT_BASE.get(provider, ""), True
        if byok.get("base_url"):
            byok_url_check(byok["base_url"])
        if provider == "openai_compatible" and not base_url:
            base_url = s["base_url"]
    else:
        provider = s["provider"]
        if provider == "off":
            raise AIUnavailable("off", tl("AI is not configured on this instance. An administrator can enable it under "
                                          "Settings → AI, or you can use your own key.",
                                          "KI ist auf dieser Instanz nicht eingerichtet. Ein Administrator kann sie unter Einstellungen → KI "
                                          "aktivieren, oder ein eigener Schlüssel wird verwendet."))
        if feature in s["features"] and not s["features"][feature]:
            raise AIUnavailable("feature_disabled", tl(f"The AI feature '{feature}' is turned off on this instance.",
                                                       f"Die KI-Funktion '{feature}' ist auf dieser Instanz ausgeschaltet."))
        budget = s["monthly_token_budget"]
        if budget and usage_this_month() >= budget:
            raise AIUnavailable("budget", tl("The instance's monthly AI token budget is used up.", "Das monatliche KI-Token-Budget der Instanz ist aufgebraucht."))
        key, model, base_url, is_byok = s["_key"], (s["cheap_model"] if cheap else s["model"]), s["base_url"], False
        if not key and provider not in KEYLESS:
            raise AIUnavailable("no_key", tl("No API key is configured for the AI provider.", "Für den KI-Anbieter ist kein API-Schlüssel eingestellt."))
    from app.ai import gate
    from app.ai.cost import FREE
    gate.require(provider, provider in FREE)
    model = want or model
    if not model:
        raise AIUnavailable("config", tl("No model configured.", "Kein Modell eingestellt."))
    if prefix and provider != "anthropic":   # no cache mark there: the shared part goes in front of the prompt
        messages = [{**messages[0], "content": f"{prefix}\n\n{messages[0]['content']}"}, *messages[1:]]
    if provider == "anthropic":
        res = _anthropic(key, model, system, messages, max_tokens, effort, prefix=prefix, schema=schema, retries=retries)
    elif provider == "claude_code":
        from app.ai import claude_code
        res = claude_code.run(key, model, system, messages)
    elif provider == "fake":
        from app.ai import fake
        if not fake.allowed():
            raise AIUnavailable("config", tl("The test provider is available only outside production.", "Der Testanbieter ist nur außerhalb der Produktion verfügbar."))
        res = fake.run(model, system, messages)
    elif provider in ("openai_compatible", "ollama", "lmstudio"):
        res = _openai_compatible(provider, key, model, base_url, system, messages, max_tokens)
    else:
        raise AIUnavailable("config", tl(f"Unknown provider '{provider}'.", f"Unbekannter Anbieter '{provider}'."))
    res.byok = is_byok
    _record(feature, res)
    return res


def byok_url_check(url: str) -> None:
    """A base URL sent by a visitor makes the server call it: apply the webhook URL policy (in production: https, public
    address only, no credentials), so a personal key cannot be used to reach internal services (SSRF)."""
    from app.webhooks import url_problem

    problem = url_problem(url)
    if problem:
        raise AIUnavailable("config", tl(f"This base URL is not allowed: {problem}.", f"Diese Basis-URL ist nicht erlaubt: {problem}."))


def byok_from_headers(headers) -> dict | None:
    key = headers.get("x-ai-key")
    if not key:
        return None
    return {"key": key.strip(), "provider": headers.get("x-ai-provider") or None, "model": headers.get("x-ai-model") or None,
            "base_url": headers.get("x-ai-base-url") or None}


def to_json(res: AIResult) -> dict:
    return {"provider": res.provider, "model": res.model, "usage": {"input_tokens": res.input_tokens,
            "output_tokens": res.output_tokens}, "byok": res.byok, "stop_reason": res.stop_reason}


__all__ = ["AIResult", "AIUnavailable", "complete", "settings", "public_status", "byok_from_headers", "FEATURES",
           "DATA_NOTICE", "encrypt_key", "mask", "invalidate", "to_json"]
