"""Retention: delete old operational log rows (privacy and disk). Runs nightly from the worker.

    .venv/bin/python -m app.retention [--dry-run]

Periods (override with env, in days):
  mcp_audit         90  (MCP_AUDIT_RETENTION_DAYS)     holds the client address for anonymous MCP calls
  webhook_attempts  90  (WEBHOOK_LOG_RETENTION_DAYS)   delivery attempt log
  api_audit_log    365  (ADMIN_AUDIT_RETENTION_DAYS)   admin actions (key issue/revoke, webhook changes)
  api_usage        400  (API_USAGE_RETENTION_DAYS)     per-key daily counters, no addresses
"""
import os
import sys

from app.db import connect

RULES = (  # table, timestamp column, env var, default days
    ("mcp_audit", "at", "MCP_AUDIT_RETENTION_DAYS", 90),
    ("webhook_attempts", "attempted_at", "WEBHOOK_LOG_RETENTION_DAYS", 90),
    ("api_audit_log", "at", "ADMIN_AUDIT_RETENTION_DAYS", 365),
    ("api_usage", "day", "API_USAGE_RETENTION_DAYS", 400),
)


def run(dry_run: bool = False) -> dict[str, int]:
    out = {}
    with connect() as conn:
        tables = {r["table_name"] for r in conn.execute(
            "select table_name from information_schema.tables where table_schema = 'public'").fetchall()}
        for table, col, env, default in RULES:
            if table not in tables:
                continue
            days = int(os.environ.get(env) or default)
            where = f"{col} < now() - make_interval(days => %s)"
            if dry_run:
                out[table] = conn.execute(f"select count(*) as n from {table} where {where}", (days,)).fetchone()["n"]
            else:
                out[table] = conn.execute(f"delete from {table} where {where}", (days,)).rowcount
        if not dry_run:
            conn.commit()
    return out


if __name__ == "__main__":
    for t, n in run("--dry-run" in sys.argv).items():
        print(f"  {t}: {n} rows {'would be ' if '--dry-run' in sys.argv else ''}deleted")
