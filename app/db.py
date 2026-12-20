"""Database access (psycopg 3). One connection pool for API and ingest."""
import os
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from app.core.config import _get  # environment, then .env

DSN = _get("DATABASE_URL", "postgresql://opencompanyfacts:opencompanyfacts-dev@127.0.0.1:54329/opencompanyfacts?gssencmode=disable")  # GSS negotiation can hang on macOS

# Safety nets (2026-12-01: a job that kept a transaction open during a long network run, plus a migration waiting
# for its lock, queued every API request for 15 minutes):
# - a transaction left idle for 30 minutes is ended by the server, so it cannot hold locks all night;
# - the API service sets DB_STATEMENT_TIMEOUT_MS (docker-compose.yml) so a request fails fast instead of hanging.
IDLE_IN_TX_MS = int(os.environ.get("DB_IDLE_IN_TX_TIMEOUT_MS") or 30 * 60 * 1000)


def _options() -> str:
    opts = [f"-c idle_in_transaction_session_timeout={IDLE_IN_TX_MS}"]
    if os.environ.get("DB_STATEMENT_TIMEOUT_MS"):
        opts.append(f"-c statement_timeout={int(os.environ['DB_STATEMENT_TIMEOUT_MS'])}")
    if os.environ.get("DB_READ_ONLY") == "1":  # reports and checks against a database that must not change (PGOPTIONS is overridden here)
        opts.append("-c default_transaction_read_only=on")
    return " ".join(opts)


@contextmanager
def connect():
    with psycopg.connect(DSN, row_factory=dict_row, options=_options()) as conn:
        yield conn
