"""Log retention (app.retention): old rows go, recent rows stay."""
import uuid

from app import retention
from app.db import connect


def test_retention_deletes_only_old_mcp_audit_rows():
    ident = f"test-retention-{uuid.uuid4().hex[:8]}"
    with connect() as conn:
        conn.execute("""insert into mcp_audit (at, identity, tier, tool, outcome, duration_ms)
                        values (now() - interval '200 days', %s, 'anon', 't', 'ok', 1),
                               (now() - interval '1 day', %s, 'anon', 't', 'ok', 1)""", (ident, ident))
        conn.commit()
    try:
        assert retention.run(dry_run=True)["mcp_audit"] >= 1
        retention.run()
        with connect() as conn:
            n = conn.execute("select count(*) as n from mcp_audit where identity = %s", (ident,)).fetchone()["n"]
        assert n == 1, "the recent row must stay, the 200-day-old row must go"
    finally:
        with connect() as conn:
            conn.execute("delete from mcp_audit where identity = %s", (ident,))
            conn.commit()


def test_worker_schedules_retention():
    from app import worker
    assert "retention" in worker.JOBS
    assert any(label == "retention" for label, *_ in worker.SCHEDULE)
