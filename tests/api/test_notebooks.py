"""The teaching notebooks in notebooks/ run end to end against the local API (skipped when it is not running)."""
from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
import pytest

NB = Path(__file__).resolve().parents[2] / "notebooks"
BASE = os.environ.get("OPENCOMPANYFACTS_URL", "http://localhost:8765")


def _api_up() -> bool:
    try:
        return httpx.get(f"{BASE}/healthz", timeout=5).status_code == 200
    except httpx.HTTPError:
        return False


@pytest.mark.parametrize("name", ["01_regression.ipynb", "02_rag_citations.ipynb", "03_peers.ipynb"])
def test_notebook_runs(name, monkeypatch):
    if not _api_up():
        pytest.skip(f"API not running at {BASE}")
    pytest.importorskip("pandas")
    pytest.importorskip("matplotlib")
    import matplotlib

    matplotlib.use("Agg")
    monkeypatch.chdir(NB)
    cells = [c for c in json.loads((NB / name).read_text())["cells"] if c["cell_type"] == "code"]
    assert cells and not any(c["outputs"] for c in cells), "notebooks are committed without outputs"
    ns: dict = {"__name__": "__notebook__"}
    for i, c in enumerate(cells):
        try:
            exec(compile("".join(c["source"]), f"{name}[{i}]", "exec"), ns)  # noqa: S102 - our own notebook code
        except Exception as e:  # noqa: BLE001
            pytest.fail(f"{name} cell {i} failed: {e.__class__.__name__}: {e}")
