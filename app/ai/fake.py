"""Deterministic test provider ("fake"): no network, no model. Available only outside production.

It answers the report pipeline's tasks (marked by a `TASK:` line in the prompt) from the evidence in the prompt, so
tests can run the whole pipeline. Its first draft of every section deliberately contains one number that is not in the
evidence (123,456,789), so the claim checker and the correction step are exercised.
"""
from __future__ import annotations

import json
import re

from app.core.config import _get

WRONG = "123,456,789"


def allowed() -> bool:
    return _get("OPENCOMPANYFACTS_ENV", "development") != "production"


def run(model: str, system: str | None, messages: list[dict]):
    from app.ai import AIResult

    prompt = messages[-1]["content"] if isinstance(messages[-1]["content"], str) else ""
    task = (re.search(r"^TASK:\s*(\w+)", prompt, re.M) or [None, "free"])[1]
    blocks = re.findall(r"^\[([FP]\d+)\][ \t]*([^ \t\n].*)$", prompt, re.M)  # no overlapping quantifiers (ReDoS)
    if task == "plan":
        keys = re.findall(r"^- section (\w+)", prompt, re.M)
        text = json.dumps({"sections": {k: [f"Key facts for {k}"] for k in keys}})
    elif task in ("draft", "revise"):
        lines = [f"{b[1].split('(source')[0].strip()} [{b[0]}]." for b in blocks[:3]] or ["Not in the sources."]
        text = " ".join(lines) + f" The company also reported {WRONG} widgets [F1]."
    elif task == "fix":
        draft = prompt.partition("<draft>\n")[2].partition("\n</draft>")[0]
        # drop every sentence that carries the wrong number (split, not a backtracking regex)
        text = " ".join(s for s in re.split(r"(?<=\.)\s+", draft) if WRONG not in s).strip()
    elif task == "qualitative":
        # true sentences from the first evidence, plus everything the check has to remove: wrong number, no id, foreign id, thesis without counter-evidence
        ev = re.findall(r"^\[(E\d+)\] \([^)]*\) (.+)$", prompt, re.M)
        ids = [i for i, _ in ev]
        first = ev[0][1].split(". ")[0].rstrip(".") + "." if ev else ""
        text = json.dumps({"sentences": [{"text": first, "ids": ids[:1]}, {"text": f"Das Unternehmen verkaufte {WRONG} Stück.", "ids": ids[:1]}, {"text": "Das ist ein Satz ohne Beleg.", "ids": []},
                                         {"text": "Dieser Satz nennt einen fremden Beleg.", "ids": ["E9999"]}],
                           "theses": [{"text": "Die Lage ist im Bericht beschrieben.", "for": ids[:1], "against": ids[1:2], "confidence": "hoch"}, {"text": "Eine These ohne Gegenbeleg.", "for": ids[:1], "against": [], "confidence": "hoch"}]})
    elif task == "hypotheses":
        # three that pass, one with an invented threshold, one without counter-evidence
        ev = re.findall(r"^\[(E\d+)\] \([^)]*\) (.+)$", prompt, re.M)
        a, b = [i for i, _ in ev][:1], [i for i, _ in ev][1:2]
        h = [{"statement": f"Das Geschäft entwickelt sich wie im Bericht beschrieben, Teil {w}.", "why": "Es wirkt auf das Wachstum.", "measure": "none", "op": ">=", "threshold": 0, "test": "Bericht des nächsten Jahres", "horizon": "nächstes Jahr", "for": a, "against": b} for w in ("eins", "zwei", "drei")]
        h.append({**h[0], "statement": "Die Marge bleibt auf einem erfundenen Wert.", "measure": "ebit_margin", "threshold": 0.987})
        h.append({**h[0], "statement": "Eine Annahme ohne Gegenbeleg steht hier.", "against": []})
        text = json.dumps({"hypotheses": h})
    elif task == "critic":
        text = json.dumps({"findings": [{"sentence": "S9999", "problem": "overclaim", "ids": []}, {"sentence": "S1", "problem": "contradiction", "ids": []}]})      # both invalid: nothing may change
    elif task == "summary":
        ev = re.findall(r"^\[(E\d+)\] \([^)]*\) (.+)$", prompt, re.M)
        text = json.dumps({"sentences": [{"text": t, "ids": [i]} for i, t in ev[:3]] + [{"text": f"Insgesamt {WRONG} Stück.", "ids": [ev[0][0]] if ev else []}], "theses": []})
    elif task == "review":
        text = json.dumps({"issues": []})
    elif task == "recommendation":
        text = json.dumps({"rating": "Hold (AI draft)", "type": "relative", "reference_index": "STOXX Europe 600",
                           "horizon_months": 12, "rationale": "Educational draft based on the valuation range [F1]."})
    elif task == "fund_assessment":
        # one heading per section requested, each with a true sentence from a fact, and one number the check has to remove
        heads = re.search(r"with these headings[^:]*: (.+?)\. \d", prompt).group(1).split("; ")
        text = "\n\n".join(f"## {h}\n{blocks[i % len(blocks)][1].split(': ', 1)[-1]} [{blocks[i % len(blocks)][0]}]" for i, h in enumerate(heads)) if blocks else "Not in the facts."
        text += f"\n\nThe fund also holds {WRONG} shares [F1]."
    else:
        text = "ready"
    return AIResult(text=text, provider="fake", model=model or "fake-model", input_tokens=len(prompt) // 4,
                    output_tokens=len(text) // 4, stop_reason="end_turn")
