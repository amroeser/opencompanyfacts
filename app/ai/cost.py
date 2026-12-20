"""What AI calls cost: price list, cost profiles, hard budget, answer cache. Estimates are estimates: tokens are counted locally
from text length (no call is made), the real cost is computed from the usage the provider reports."""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field

from app.i18n import tl

# USD per million tokens (input, output); list as of 2026-11-03, check before relying on it for a budget
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50), "claude-fable-5-1": (10.0, 50.0),
          "claude-opus-5": (5.0, 25.0), "claude-sonnet-5": (2.0, 10.0), "claude-opus-4-8": (5.0, 25.0)}
HAIKU_LONG = (0.50, 2.50)             # claude-haiku-5-5 with a prompt above 100,000 tokens
CACHE_READ = {"claude-opus-5-5": 0.05, "claude-sonnet-5-5": 0.05}    # share of the input price; 0.1 for every other model
CACHE_WRITE = 1.25
BATCH = 0.5
WEB_SEARCH_USD = 0.01                 # per search, on top of the tokens
MIN_CACHE_TOKENS = 512                # shorter prefixes are not cached on the current models
FREE = {"ollama", "lmstudio", "fake", "claude_code"}   # no bill per token
CHARS_PER_TOKEN = 3.2                 # German and English report text, current tokenizer: an estimate
SAFE_CHARS_PER_TOKEN = 2.3            # for budget reservations: rather too many tokens than too few


class BudgetExceeded(Exception):
    pass


def tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def safe_tokens(text: str) -> int:
    return math.ceil(len(text) / SAFE_CHARS_PER_TOKEN)


def rates(model: str | None, prompt_tokens: int = 0) -> tuple[float, float] | None:
    if model == "claude-haiku-5-5" and prompt_tokens > 100_000:
        return HAIKU_LONG
    return PRICES.get(model or "")


def usd(model: str | None, tin: int, tout: int, cache_read: int = 0, cache_write: int = 0, batch: bool = False) -> float | None:
    """Cost of one call; tin excludes cached tokens (as in the provider's usage). None when the price is unknown."""
    r = rates(model, tin + cache_read + cache_write)
    if r is None:
        return None
    c = (tin * r[0] + cache_read * r[0] * CACHE_READ.get(model or "", 0.1) + cache_write * r[0] * CACHE_WRITE + tout * r[1]) / 1e6
    return c * BATCH if batch else c


@dataclass(frozen=True)
class Profile:
    key: str
    label: str
    models: dict[str, str] = field(default_factory=dict)   # step -> model; a missing step uses the instance's model
    effort: str = "medium"
    plan: bool = True            # ask a model for key points first
    review: bool = True          # ask a model for a review (the rule-based checklist always runs)
    figures: int = 30
    passages: int = 5
    passage_chars: int = 1800
    max_tokens: int = 4000


HAIKU, SONNET = "claude-haiku-5-5", "claude-sonnet-5-5"
STEPS = ("plan", "draft", "fix", "executive_summary", "review", "recommendation")
PROFILES = {
    "standard": Profile("standard", "Standard: every step with the instance's model"),
    "ausgewogen": Profile("ausgewogen", "Balanced: Haiku drafts, Sonnet writes the summary and the recommendation", {"draft": HAIKU, "fix": HAIKU, "executive_summary": SONNET, "recommendation": SONNET},
                          "low", plan=False, review=False, figures=24, passages=4, passage_chars=1200),
    "sparsam": Profile("sparsam", "Economical: Haiku for every step, fewer calls, less evidence per section", {s: HAIKU for s in STEPS}, "low", plan=False, review=False,
                       figures=20, passages=3, passage_chars=900, max_tokens=3000),
}

PROFILE_LABELS_DE = {"standard": "Standard: jeder Schritt mit dem Modell der Instanz",
                     "ausgewogen": "Ausgewogen: Haiku entwirft, Sonnet schreibt die Zusammenfassung und die Empfehlung",
                     "sparsam": "Sparsam: Haiku für jeden Schritt, weniger Aufrufe, weniger Belege je Abschnitt"}


def profile_label(key: str) -> str:
    """The label of a profile in the request's language."""
    return tl(PROFILES[key].label, PROFILE_LABELS_DE.get(key, PROFILES[key].label))

def model_for(step: str, profile: Profile, provider: str, default: str | None, chosen: dict | None = None) -> str | None:
    """Model of a step: the user's choice, then the profile (Anthropic only), then the instance's model."""
    if chosen and chosen.get(step):
        return chosen[step]
    return (profile.models.get(step) if provider == "anthropic" else None) or default


def reserve(provider: str, model: str | None, prompt: str, max_tokens: int, budget_usd: float | None, spent: float, fallback: bool = False,
            floor: int = 1500, batch: bool = False) -> int:
    """Hard budget: the largest max_tokens (up to the wanted one) whose worst case still fits; raises when none does.
    A refusal fallback can bill a second model at up to the Opus price, so such calls reserve for both."""
    if budget_usd is None or provider in FREE:
        return max_tokens
    r = rates(model, safe_tokens(prompt))
    if r is None:
        raise BudgetExceeded(tl(f"The price of '{model}' is unknown, so a USD budget cannot be kept. Remove the budget or choose another model.",
                                f"Der Preis von '{model}' ist unbekannt, daher lässt sich kein USD-Budget einhalten. Das Budget entfernen oder ein anderes Modell wählen."))
    in_rate, out_rate = r
    if fallback:
        in_rate, out_rate = in_rate + PRICES["claude-opus-5"][0], out_rate + PRICES["claude-opus-5"][1]
    f = BATCH if batch else 1.0
    left = budget_usd - spent - safe_tokens(prompt) * in_rate * CACHE_WRITE / 1e6 * f
    fit = int(left * 1e6 / (out_rate * f)) if left > 0 else 0
    if fit < min(floor, max_tokens):
        raise BudgetExceeded(tl(f"Budget of USD {budget_usd:.2f} reached (spent USD {spent:.4f}); the next call could exceed it.",
                                f"Budget von {budget_usd:.2f} USD erreicht ({spent:.4f} USD ausgegeben); der nächste Aufruf könnte es überschreiten.".replace(".", ",", 2)))
    return min(max_tokens, fit)


def cache_key(owner: str | None, provider: str, model: str | None, effort: str, system: str | None, prefix: str | None, prompt: str, schema: dict | None) -> str:
    """Everything that decides the answer. The owner is part of it: one user's paid answers are not another user's."""
    return hashlib.sha256(json.dumps([owner or "", provider, model or "", effort, system or "", prefix or "", prompt, schema or {}], sort_keys=True).encode()).hexdigest()


def cache_get(key: str) -> dict | None:
    from app.db import connect
    try:
        with connect() as conn:
            r = conn.execute("select model, text from ai_response_cache where key = %s", (key,)).fetchone()
        return dict(r) if r else None
    except Exception:  # noqa: BLE001 - the cache must never stop a report
        return None


def cache_put(key: str, model: str, text: str, tin: int, tout: int) -> None:
    from app.db import connect
    if not text.strip():
        return
    try:
        with connect() as conn:
            conn.execute("""insert into ai_response_cache (key, model, text, tokens_in, tokens_out) values (%s, %s, %s, %s, %s)
                            on conflict (key) do update set model = excluded.model, text = excluded.text, created_at = now()""", (key, model, text, tin, tout))
            conn.commit()
    except Exception:  # noqa: BLE001
        pass


def result_usd(provider: str, model: str | None, tin: int, tout: int, meta: dict, batch: bool = False) -> float:
    """Cost of a finished call. An unknown model (a fallback) is charged at the dearest known price, never at zero."""
    if provider in FREE:
        return 0.0
    read, write = int(meta.get("cache_read") or 0), int(meta.get("cache_write") or 0)
    c = usd(model, max(0, tin - read - write), tout, read, write, batch)
    return c if c is not None else max(usd(m, tin, tout) or 0.0 for m in PRICES)


THINK = {"low": 400, "medium": 1200, "high": 3000}     # assumed thinking tokens per call, billed as output


def estimate(calls: list[dict], batch: bool = False) -> dict:
    """calls: [{step, model, prefix, prompt, out, effort, times}]. Shared prefixes count as one cache write, then reads."""
    tin = tout = 0
    total: float | None = 0.0
    seen: set[tuple[str, str]] = set()
    for c in calls:
        pre, pr, out = tokens(c["prefix"]), tokens(c["prompt"]), c["out"] + THINK.get(c["effort"], 1200)
        k = (c["model"] or "", c["prefix"])
        cacheable = pre >= MIN_CACHE_TOKENS
        in_batch = batch and c["step"] == "draft"
        n = c["times"]
        tin += int((pre + pr) * n)
        tout += int(out * n)
        if rates(c["model"]) is None:
            total = None
            continue
        if not cacheable or in_batch:          # cache hits inside a batch are best effort: not counted
            one = usd(c["model"], pre + pr, out, batch=in_batch)
        elif k in seen:
            one = usd(c["model"], pr, out, cache_read=pre)
        else:
            one = usd(c["model"], pr, out, cache_write=pre)
            seen.add(k)
        if total is not None:
            total += (one or 0.0) * n
    return {"input_tokens": tin, "output_tokens": tout, "cost_usd": round(total, 4) if total is not None else None, "calls": round(sum(c["times"] for c in calls), 1)}
