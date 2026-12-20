"""Object store helpers (local disk under data/objects) with a disk-safe policy.

Policy (v4):
- Originals that can be downloaded again from a public source (filings.xbrl.org report XHTML, SEC documents) are
  not kept after conversion unless KEEP_RAW_ORIGINALS=1. The database keeps sha256, size and the source URL
  (filing_documents.stored = false), so a later download can be verified.
- Markdown is the product and is always kept. With MARKDOWN_GZIP=1 new Markdown is written as `<key>.gz`;
  `read_text` reads both forms, so readers can switch to it before the flag is turned on.
- Cached xBRL-JSON and ESEF package members are deleted after a successful fact extraction (`drop_fact_cache`);
  only the small `_calc.json` (calculation tree used by the standardisation step) stays.
"""
import gzip
import os
from pathlib import Path

OBJECTS = Path(__file__).resolve().parent.parent / "data" / "objects"


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes")


def keep_raw() -> bool:
    return _flag("KEEP_RAW_ORIGINALS")


def markdown_gzip() -> bool:
    return _flag("MARKDOWN_GZIP")


def resolve(key: str) -> Path | None:
    """Path of a stored object: the key itself or its .gz variant; None if neither exists."""
    p = OBJECTS / key
    if p.exists():
        return p
    gz = p.with_name(p.name + ".gz")
    return gz if gz.exists() else None


def read_text(key: str) -> str:
    """Read a text object stored as `key` or `key.gz` (UTF-8). Raises FileNotFoundError if neither exists."""
    p = resolve(key)
    if p is None:
        raise FileNotFoundError(key)
    if p.suffix == ".gz":
        return gzip.decompress(p.read_bytes()).decode("utf-8")
    return p.read_text(encoding="utf-8")


def write_text(key: str, text: str) -> int:
    """Write a text object under `key` (gzip-compressed as `key.gz` when MARKDOWN_GZIP=1). Returns bytes on disk.

    The database always stores the logical key without `.gz`; readers use `read_text`."""
    p = OBJECTS / key
    p.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    if markdown_gzip():
        gz = p.with_name(p.name + ".gz")
        gz.write_bytes(gzip.compress(data, compresslevel=6))
        p.unlink(missing_ok=True)
        return gz.stat().st_size
    p.write_bytes(data)
    p.with_name(p.name + ".gz").unlink(missing_ok=True)
    return len(data)


def exists(key: str) -> bool:
    return resolve(key) is not None


def drop_fact_cache(fxo_id: str) -> int:
    """Delete cached xBRL-JSON and package members of one filing after extraction (keeps _calc.json). Bytes freed."""
    freed = 0
    j = OBJECTS / "xbrl-json" / f"{fxo_id}.json"
    if j.exists():
        freed += j.stat().st_size
        j.unlink()
    d = OBJECTS / "esef-packages" / fxo_id
    if d.is_dir():
        for f in d.iterdir():
            if f.is_file() and f.name != "_calc.json":
                freed += f.stat().st_size
                f.unlink()
    return freed
