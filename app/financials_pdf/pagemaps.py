"""Page maps (statement pages per stored PDF): the curated file in the repo plus the maps the pipeline finds.

pages.json in the repo holds curated maps (checked by hand) and maps shipped with a release. The pipeline's own
findings (auto-located, retried, rejected) go to data/financials_pdf/pages.local.json in the data volume, so an
image rebuild no longer throws them away. A curated map (no "auto" key) wins over a local one, except a curated
rejection: a later automatic attempt replaces it (TAG Immobilien, PNE), accepted by the gate or rejected with its
own reason, so it is retried once per locator version and not on every run.
"""
from __future__ import annotations

import json
from pathlib import Path

BASE = Path(__file__).resolve().parent / "pages.json"
LOCAL = Path(__file__).resolve().parent.parent.parent / "data" / "financials_pdf" / "pages.local.json"


def _read(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def superseded(curated: dict, local: dict) -> bool:
    """A curated rejection gives way to a later automatic attempt (a local map with a locator version)."""
    return bool(curated.get("rejected")) and "locator" in local


def load() -> dict:
    base, local = _read(BASE), _read(LOCAL)
    out = dict(base)
    for key, cfg in local.items():
        if key == "_about" or (key in base and not base[key].get("auto") and not superseded(base[key], cfg)):
            continue  # curated maps are not overridden
        out[key] = cfg
    return out


def save(pages: dict) -> None:
    """Write every map that differs from the repo file to the local file (atomic replace)."""
    base = _read(BASE)
    local = {k: v for k, v in pages.items() if k != "_about" and base.get(k) != v}
    LOCAL.parent.mkdir(parents=True, exist_ok=True)
    tmp = LOCAL.with_suffix(".tmp")
    tmp.write_text(json.dumps(local, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(LOCAL)
