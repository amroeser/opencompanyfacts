"""A small instruction model that runs on the instance's own CPU (llama.cpp), for the trend names when no AI provider is
configured: no key, no bill, nothing leaves the server. Qwen3-4B-Instruct-2507 (Apache 2.0), 4-bit, 2.5 GB, downloaded once
from Hugging Face at a pinned revision and checked against its SHA-256. Output is held to a JSON schema by grammar.

TREND_LOCAL_NAMES=0 switches it off; TREND_LOCAL_THREADS sets the CPU threads (default: half the cores, at least 2).
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

REPO = "unsloth/Qwen3-4B-Instruct-2507-GGUF"
REVISION = "a06e946bb6b655725eafa393f4a9745d460374c9"
FILE = "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
SHA256 = "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597"
LABEL = "Qwen3-4B-Instruct-2507 (local)"

_llm = None


def enabled() -> bool:
    return os.environ.get("TREND_LOCAL_NAMES", "1") not in ("0", "false", "no")


def _path() -> Path:
    base = Path(os.environ.get("FASTEMBED_CACHE_PATH") or "data/.cache/fastembed").parent / "llm"
    return base / FILE


def _download(dest: Path, log=print) -> None:
    import httpx
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    url = f"https://huggingface.co/{REPO}/resolve/{REVISION}/{FILE}"
    log(f"local model: downloading {FILE} (2.5 GB, once)")
    h = hashlib.sha256()
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as r, tmp.open("wb") as f:
        r.raise_for_status()
        for chunk in r.iter_bytes(1 << 20):
            h.update(chunk)
            f.write(chunk)
    if h.hexdigest() != SHA256:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("local model: checksum does not match, file discarded")
    tmp.rename(dest)


def model(log=print):
    global _llm
    if _llm is None:
        from llama_cpp import Llama
        p = _path()
        if not p.exists():
            _download(p, log)
        threads = int(os.environ.get("TREND_LOCAL_THREADS") or max(2, (os.cpu_count() or 4) // 2))
        _llm = Llama(model_path=str(p), n_ctx=4096, n_threads=threads, verbose=False)
    return _llm


def complete(system: str, user: str, schema: dict, max_tokens: int = 400, log=print) -> str:
    """The model's answer as a JSON string that fits the schema."""
    r = model(log).create_chat_completion(
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        response_format={"type": "json_object", "schema": schema}, temperature=0.2, max_tokens=max_tokens)
    return r["choices"][0]["message"]["content"]
