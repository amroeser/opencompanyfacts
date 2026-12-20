"""One worker per schedule entry: the second one must not repeat the whole pipeline after the first."""
from datetime import UTC, datetime, timedelta

import pytest

from app import worker


@pytest.fixture
def lock(monkeypatch, tmp_path):
    state = {"free": True}

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, args):
            return self

        def fetchone(self):
            return (state["free"],)

    monkeypatch.setattr(worker.psycopg, "connect", lambda *a, **k: Conn())
    monkeypatch.setattr(worker, "STATE", tmp_path / "s.json")
    monkeypatch.setattr(worker, "_stopping", False)
    return state


def test_slot_runs_once(lock):
    calls, due = [], datetime.now(UTC) - timedelta(seconds=1)
    assert worker.run_slot("x", due, lambda: calls.append(1)) and worker.run_slot("x", due, lambda: calls.append(1))
    assert calls == [1]


def test_slot_held_elsewhere_is_not_run_and_not_marked(lock):
    lock["free"] = False
    calls = []
    assert worker.run_slot("x", datetime.now(UTC), lambda: calls.append(1)) is False
    assert calls == [] and worker._state() == {}


def test_crash_is_logged_and_marked(lock):
    assert worker.run_slot("x", datetime.now(UTC), lambda: 1 / 0) and "x" in worker._state()


def test_stopped_job_is_not_marked(lock, monkeypatch):
    def stop():
        monkeypatch.setattr(worker, "_stopping", True)
        raise SystemExit(0)
    with pytest.raises(SystemExit):
        worker.run_slot("x", datetime.now(UTC), stop)
    assert worker._state() == {}


def test_every_hours_does_not_skip_the_slot_of_the_running_hour():
    def at(h, m):
        return worker._every_hours(datetime(2026, 12, 3, h, m, tzinfo=UTC), hours=6, minute=50)
    assert at(12, 29) == datetime(2026, 12, 3, 12, 50, tzinfo=UTC)
    assert at(12, 50) == datetime(2026, 12, 3, 18, 50, tzinfo=UTC)
    assert at(17, 0) == datetime(2026, 12, 3, 18, 50, tzinfo=UTC)
    assert at(19, 0) == datetime(2026, 12, 4, 0, 50, tzinfo=UTC)


def test_unchanged_inputs_skip_the_job_for_a_day(monkeypatch, tmp_path):
    rows = {"v": (1,)}

    class Conn:
        def execute(self, sql):
            return self

        def fetchone(self):
            return rows["v"]

    monkeypatch.setattr(worker, "STATE", tmp_path / "s.json")
    monkeypatch.setattr(worker, "_code_hash", lambda: "a")
    conn, job, now = Conn(), worker.JOBS["esg"], datetime(2026, 12, 3, 12, tzinfo=UTC)
    assert not worker._unchanged(conn, job, now)
    worker._remember_inputs(conn, job, now)
    assert worker._unchanged(conn, job, now + timedelta(hours=1))
    assert not worker._unchanged(conn, job, now + timedelta(hours=24))
    rows["v"] = (2,)
    assert not worker._unchanged(conn, job, now + timedelta(hours=1))
    rows["v"] = (1,)
    monkeypatch.setattr(worker, "_code_hash", lambda: "b")
    assert not worker._unchanged(conn, job, now + timedelta(hours=1))
