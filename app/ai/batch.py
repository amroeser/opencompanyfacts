"""Message Batches (Anthropic): the section drafts of a report at half price, finished within minutes to 24 hours.

Refused or failed requests are simply not in the result; the pipeline then makes a normal call for that section."""
from __future__ import annotations


def _client(key: str):
    import anthropic
    return anthropic.Anthropic(api_key=key, timeout=180.0, max_retries=2)


def submit(key: str, requests: list[dict]) -> str:
    """requests: [{custom_id, params}] -> batch id. One company's confirmed report only."""
    from app.ai import gate
    gate.require("anthropic", False)
    return _client(key).messages.batches.create(requests=requests).id


def ended(key: str, batch_id: str) -> bool:
    return _client(key).messages.batches.retrieve(batch_id).processing_status == "ended"


def cancel(key: str, batch_id: str) -> None:
    _client(key).messages.batches.cancel(batch_id)


def results(key: str, batch_id: str) -> dict[str, dict]:
    """custom_id -> {text, model, tin, tout, meta, stop} of every succeeded request (order of results is arbitrary)."""
    out = {}
    for r in _client(key).messages.batches.results(batch_id):
        if r.result.type != "succeeded":
            continue
        msg = r.result.message
        u = msg.usage
        read, write = getattr(u, "cache_read_input_tokens", 0) or 0, getattr(u, "cache_creation_input_tokens", 0) or 0
        out[r.custom_id] = {"text": "".join(b.text for b in msg.content if getattr(b, "type", None) == "text"), "model": msg.model, "stop": msg.stop_reason,
                            "tin": u.input_tokens + read + write, "tout": u.output_tokens, "meta": {"cache_read": read, "cache_write": write}}
    return out
