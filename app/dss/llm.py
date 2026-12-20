"""Optional LLM synthesis of the decision-support report (output layer, Röser 2026 section 3.2.4: R = LLM({O_k}, S_total, P)).

Runs through the shared AI layer (`from app.ai import complete`): whichever provider the instance or the
user configured (Anthropic API, Claude Code subscription, OpenAI-compatible, local model). Off when AI is not
configured or the `decision_support` feature is switched off; the rule-based report is unchanged then.

Rules given to the model: use only the evidence provided, cite every factual sentence with its evidence id [E1],
say whether the share's risk fits profile P, never recommend buying or selling.
"""
from __future__ import annotations

import json
import re

from app.i18n import lang

SYSTEM = (
    "You write the summary section of a teaching report on one listed company for university students. "
    "Use only the evidence items you are given. Every sentence that states a fact or number ends with the id of its "
    "evidence item in square brackets, for example [E3]. Write 120 to 220 words of plain English in three short "
    "paragraphs: (1) the overall score and what drives it, (2) the main risks, including any possibly uncovered "
    "commodity or currency exposure, (3) whether the share's risk fits the reader's risk profile. Do not recommend "
    "buying, selling or holding, and do not predict prices. If evidence is missing, say what is missing."
)


def enabled() -> bool:
    from app import ai

    st = ai.public_status()
    return bool(st["enabled"] and st["features"].get("decision_support", True))


def evidence_items(outputs: dict[str, dict], total: dict, fit: dict, profile: str) -> list[dict]:
    """Flatten the category outputs into numbered evidence items (id, text, source)."""
    items = [{"id": "E1", "text": f"Total score {total.get('score')} of 100 ({total.get('band')}) for a {profile} profile; "
                                  f"weights {json.dumps(total.get('weights'))}; missing categories: {total.get('missing')}.",
              "source": "Open Company Facts scoring layer"},
             {"id": "E2", "text": fit.get("text", ""), "source": "Open Company Facts risk metrics"}]
    for k, o in outputs.items():
        for line in o.get("lines", []):
            items.append({"id": f"E{len(items) + 1}", "text": f"{k}: {line['text']}", "source": line.get("source")})
    return items


def synthesise(outputs: dict[str, dict], total: dict, fit: dict, profile: str, byok: dict | None = None) -> dict:
    """Return {available, text, citations[], model} or {available: False, reason}."""
    from app import ai

    items = evidence_items(outputs, total, fit, profile)
    prompt = "Evidence items:\n" + "\n".join(f"[{i['id']}] {i['text']} (source: {i['source']})" for i in items)
    try:
        system = SYSTEM if lang() != "de" else SYSTEM.replace("plain English", "plain German (formal, no \"du\")")
        r = ai.complete(prompt, system=system, feature="decision_support", max_tokens=8000, effort="medium", byok=byok)
    except ai.AIUnavailable as e:
        return {"available": False, "reason": e.message}
    text = r.text.strip()
    used = sorted(set(re.findall(r"\[(E\d+)\]", text)), key=lambda s: int(s[1:]))
    by_id = {i["id"]: i for i in items}
    return {"available": True, "model": r.model, "provider": r.provider, "text": text,
            "citations": [by_id[u] for u in used if u in by_id],
            "uncited_sentences": [s for s in re.split(r"(?<=[.!?])\s+", text) if s and not re.search(r"\[E\d+\]", s)]}
