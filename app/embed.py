"""Local multilingual embeddings for filing chunks (fastembed / ONNX on CPU, no API cost).

    .venv/bin/python -m app.embed            # embed chunks without a vector or with another model's vector
    .venv/bin/python -m app.embed --limit 500

Model choice: paraphrase-multilingual-MiniLM-L12-v2, 384-dim,
~110 chunks/s on this Mac vs ~5/s for multilingual-e5-large. Its input window is 128 tokens, so each
chunk is split into short windows whose normalised vectors are averaged (one vector per chunk).
Idempotent: only rows with embedding is null or embedding_model <> MODEL are processed.

CPU budget (measured on the self-hosted server, 10 cores shared with other stacks, 2026-12-01): onnxruntime's default of one
spinning thread per core burnt ~1.8 CPU-seconds per chunk under load; 2 threads without spin-waiting do the same
vectors (cosine 1.0) in ~0.6 CPU-s at the same wall time. EMBED_THREADS overrides the thread count. Batches of 16
windows without onnxruntime's memory arena keep the peak RSS at ~750 MB instead of ~1.1 GB.
"""
import contextlib
import ctypes
import gc
import os
import sys
import threading
import time

import numpy as np

from app.db import connect

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DIM = 384
WINDOW = 600  # characters per window (~128 tokens)
MAX_WINDOWS = 4  # cap cost per chunk
BATCH = 16  # windows per onnx run: same vectors, lower peak memory than 64

_model = None
_last_used = 0.0
_lock = threading.Lock()  # concurrent first searches loaded one model each (~0.6 GB apiece) before
# EMBED_IDLE_UNLOAD_S (the API sets 600): drop the model after that many idle seconds and give the memory back; the next
# query loads it again (~1-2 s). 0 keeps it for the life of the process (batch embedding).
IDLE_UNLOAD_S = float(os.environ.get("EMBED_IDLE_UNLOAD_S") or 0)
_reaper: threading.Thread | None = None


@contextlib.contextmanager
def _no_spinning():
    """fastembed builds its own SessionOptions; switch off onnxruntime's spin-waiting threads, which only burn CPU
    on a shared host (the option is not exposed by fastembed 0.9)."""
    import onnxruntime as ort

    orig = ort.SessionOptions

    def options():
        so = orig()
        so.add_session_config_entry("session.intra_op.allow_spinning", "0")
        so.add_session_config_entry("session.inter_op.allow_spinning", "0")
        return so

    ort.SessionOptions = options
    try:
        yield
    finally:
        ort.SessionOptions = orig


def model(threads: int | None = None):
    """The embedding model, loaded once per process. threads: onnx intra-op threads (default EMBED_THREADS or 2)."""
    global _model, _last_used, _reaper
    with _lock:
        if _model is None:
            from fastembed import TextEmbedding

            n = threads or int(os.environ.get("EMBED_THREADS") or 2)
            with _no_spinning():
                _model = TextEmbedding(MODEL, threads=n, enable_cpu_mem_arena=False)
            if IDLE_UNLOAD_S > 0 and _reaper is None:
                _reaper = threading.Thread(target=_unload_when_idle, name="embed-unload", daemon=True)
                _reaper.start()
        _last_used = time.monotonic()
        return _model


def _unload_when_idle() -> None:
    global _model
    while True:
        time.sleep(min(60.0, IDLE_UNLOAD_S))
        with _lock:
            if _model is None or time.monotonic() - _last_used < IDLE_UNLOAD_S:
                continue
            _model = None  # a query still running keeps its own reference until it returns
        gc.collect()
        with contextlib.suppress(OSError, AttributeError):
            ctypes.CDLL("libc.so.6").malloc_trim(0)  # glibc keeps freed heap pages otherwise


def windows(text: str) -> list[str]:
    text = " ".join(text.split())
    if not text:
        return [""]
    parts = [text[i:i + WINDOW] for i in range(0, len(text), WINDOW)]
    if len(parts) > MAX_WINDOWS:  # spread windows over the chunk instead of taking only the start
        step = len(parts) / MAX_WINDOWS
        parts = [parts[int(i * step)] for i in range(MAX_WINDOWS)]
    return parts


def _norm(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.where(n == 0, 1, n)


def embed_texts(texts: list[str]) -> list[list[float]]:
    """One normalised vector per text (mean of window vectors)."""
    flat, owner = [], []
    for i, t in enumerate(texts):
        for w in windows(t):
            flat.append(w)
            owner.append(i)
    vecs = _norm(np.array(list(model().embed(flat, batch_size=BATCH)), dtype=np.float32))
    out = np.zeros((len(texts), DIM), dtype=np.float32)
    counts = np.zeros(len(texts))
    for o, v in zip(owner, vecs):
        out[o] += v
        counts[o] += 1
    out = _norm(out / np.maximum(counts, 1)[:, None])
    return out.tolist()


def embed_query(q: str) -> list[float]:
    return _norm(np.array(list(model().embed([q])), dtype=np.float32))[0].tolist()


def to_pgvector(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


def main(limit: int | None = None, sections: list[str] | None = None) -> None:
    """Embed the chunks still without a vector. With sections: only annual-report chunks inside those sections
    (std_key), so what the trend radar reads gets its vectors first."""
    t0 = time.time()
    done = 0
    only = ""
    args: tuple = (MODEL,)
    if sections:
        only = """ and filing_id in (select f.id from filings f join filing_types ft on ft.id = f.filing_type_id where ft.code = 'AR')
                   and exists (select 1 from filing_sections s where s.filing_id = filing_chunks.filing_id and s.std_key = any(%s)
                               and filing_chunks.char_start >= s.char_start and filing_chunks.char_start < s.char_end)"""
        args = (MODEL, sections)
    with connect() as conn:
        total = conn.execute(
            "select count(*) as n from filing_chunks where (embedding is null or embedding_model is distinct from %s)" + only, args
        ).fetchone()["n"]
        print(f"{total} chunks to embed with {MODEL}")
        while True:
            rows = conn.execute(
                """select id, content from filing_chunks
                   where (embedding is null or embedding_model is distinct from %s)""" + only + """
                   order by id limit %s
                   for update skip locked""",  # parallel runs share the work instead of embedding the same rows
                (*args, 256),
            ).fetchall()
            if not rows or (limit and done >= limit):
                break
            vecs = embed_texts([r["content"] for r in rows])
            with conn.cursor() as cur:
                cur.executemany(
                    "update filing_chunks set embedding = %s::vector, embedding_model = %s where id = %s",
                    [(to_pgvector(v), MODEL, r["id"]) for r, v in zip(rows, vecs)],
                )
            conn.commit()
            done += len(rows)
            rate = done / (time.time() - t0)
            print(f"  {done}/{total}  {rate:.0f} chunks/s", flush=True)
        if done or not conn.execute("select 1 from company_profiles limit 1").fetchone():
            from app.valuation import profiles      # new passages can change what a company is said to do
            print(f"profiles: {profiles.refresh(conn)} companies")
    print(f"done: {done} chunks in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    lim = None
    if "--limit" in sys.argv:
        lim = int(sys.argv[sys.argv.index("--limit") + 1])
    secs = sys.argv[sys.argv.index("--sections") + 1].split(",") if "--sections" in sys.argv else None
    main(lim, secs)
