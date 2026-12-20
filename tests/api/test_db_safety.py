"""Database safety nets (app/db.py, app/worker.py migrate): no unbounded waits behind locks. No database needed."""
from app import db


def test_connections_end_idle_transactions_and_api_statements(monkeypatch):
    monkeypatch.delenv("DB_STATEMENT_TIMEOUT_MS", raising=False)
    assert db._options() == f"-c idle_in_transaction_session_timeout={db.IDLE_IN_TX_MS}"
    monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "60000")
    assert db._options().endswith("-c statement_timeout=60000")


def test_migrations_give_up_on_busy_tables_instead_of_queueing_requests():
    from app import worker
    assert worker.MIGRATION_LOCK_TIMEOUT == "5s" and worker.MIGRATION_LOCK_RETRIES >= 5
