"""Incremental, bounded exports: unchanged tables are shared with the previous snapshot, old snapshots go, a run never
starts on a nearly full disk and never leaves a half-written folder."""
from __future__ import annotations

import json
import os
from collections import namedtuple

import pytest

from app import exports


def _snap(root, day, duckdb=True):
    d = root / day
    d.mkdir()
    (d / "companies.parquet").write_bytes(b"x")
    files = [{"name": "companies.parquet", "table": "companies", "bytes": 1}]
    if duckdb:
        (d / exports.DUCKDB_NAME).write_bytes(b"db")
        files.append({"name": exports.DUCKDB_NAME, "table": None, "bytes": 2})
    (d / "manifest.json").write_text(json.dumps({"date": day, "notes": "n", "files": files}))
    return d


def test_prune_keeps_the_newest_and_duckdb_only_in_the_newest(tmp_path):
    for day in ("2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"):
        _snap(tmp_path, day)
    (tmp_path / "unrelated").mkdir()
    assert exports.prune(tmp_path, keep=3) == ["2026-12-01"]
    assert [d.name for d in exports.snapshots(tmp_path)] == ["2026-12-02", "2026-12-03", "2026-12-04"]
    assert (tmp_path / "unrelated").is_dir()
    assert (tmp_path / "2026-12-04" / exports.DUCKDB_NAME).exists()
    for day in ("2026-12-02", "2026-12-03"):
        assert not (tmp_path / day / exports.DUCKDB_NAME).exists()
        m = json.loads((tmp_path / day / "manifest.json").read_text())
        assert [f["name"] for f in m["files"]] == ["companies.parquet"]


def test_stale_folders_of_aborted_runs_are_removed(tmp_path):
    (tmp_path / ".2026-12-18.tmp").mkdir()
    _snap(tmp_path, "2026-12-19")
    assert exports.clear_stale(tmp_path) == [".2026-12-18.tmp"]
    assert [p.name for p in tmp_path.iterdir()] == ["2026-12-19"]


def test_no_run_on_a_nearly_full_disk(tmp_path, monkeypatch):
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(exports.shutil, "disk_usage", lambda _p: usage(0, 0, 60e9))
    with pytest.raises(RuntimeError, match="EXPORTS_MIN_FREE_GB"):
        exports.check_space(tmp_path, {"files": [{"bytes": 30e9}]}, min_free_gb=50)
    exports.check_space(tmp_path, None, min_free_gb=50)            # first run: only the reserve counts
    exports.check_space(tmp_path, {"files": [{"bytes": 5e9}]}, min_free_gb=50)


def test_reuse_needs_same_fingerprint_and_a_recent_full_export(tmp_path):
    prev = _snap(tmp_path, "2026-12-10")
    old = {"name": "companies.parquet", "fingerprint": "a", "exported_on": "2026-12-10"}
    assert exports._reusable(old, "a", "2026-12-11", prev)
    assert not exports._reusable(old, "b", "2026-12-11", prev)                       # table changed
    assert not exports._reusable(old, "a", "2026-12-17", prev)                       # full export due
    assert not exports._reusable({**old, "exported_on": None}, "a", "2026-12-11", prev)
    assert not exports._reusable({**old, "name": "gone.parquet"}, "a", "2026-12-11", prev)


def test_second_run_shares_unchanged_tables(tmp_path, monkeypatch):
    monkeypatch.setattr(exports, "EXPORTS", tmp_path)
    monkeypatch.setattr(exports, "check_space", lambda *a, **k: None)
    first = exports.run("2026-12-01")
    second = exports.run("2026-12-02")
    m = json.loads((second / "manifest.json").read_text())
    assert m["tables_reused"] > 0, "nothing shared with the previous snapshot"
    shared = [f["name"] for f in m["files"] if f.get("table") and f["exported_on"] == "2026-12-01"]
    assert shared
    for name in shared:
        assert os.stat(first / name).st_ino == os.stat(second / name).st_ino
    assert not (first / exports.DUCKDB_NAME).exists()          # only the newest keeps the DuckDB file
    assert (second / exports.DUCKDB_NAME).exists()
    assert not list(tmp_path.glob(".*.tmp"))
