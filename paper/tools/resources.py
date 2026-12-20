"""Footprint of the development instance and coverage by country (for the paper's figures). Read-only.

    PYTHONPATH=. .venv/bin/python paper/tools/resources.py > paper/data/resources.json
"""
import json
import os
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from app.db import connect

ROOT = Path(__file__).resolve().parents[2]


def sh(*cmd: str) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=600).stdout.strip()
    except Exception:  # noqa: BLE001 - optional facts
        return ""


def du_bytes(path: Path) -> int | None:
    out = sh("du", "-sk", str(path))
    return int(out.split()[0]) * 1024 if out else None


def main() -> None:
    res = {"measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    res["machine"] = {"model": sh("sysctl", "-n", "hw.model"), "cpu": sh("sysctl", "-n", "machdep.cpu.brand_string"),
                      "cores": sh("sysctl", "-n", "hw.ncpu"), "memory_bytes": sh("sysctl", "-n", "hw.memsize"),
                      "os": platform.platform()}
    res["images"] = dict(line.split(" ", 1) for line in sh(
        "docker", "images", "--format", "{{.Repository}}:{{.Tag}} {{.Size}}").splitlines() if line.startswith("opencompanyfacts"))
    res["db_container_memory"] = sh("docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", os.environ.get("DB_CONTAINER", "opencompanyfacts-db-1"))
    with connect() as conn:
        res["database_bytes"] = conn.execute("select pg_database_size(current_database()) b").fetchone()["b"]
        res["largest_tables_bytes"] = {r["relname"]: r["b"] for r in conn.execute(
            """select relname, pg_total_relation_size(c.oid) b from pg_class c
               where relkind = 'r' and relnamespace = 'public'::regnamespace order by 2 desc limit 8""").fetchall()}
        res["companies_with_filings_by_country"] = {r["cc"] or "unknown": r["n"] for r in conn.execute(
            """select c.country_code cc, count(*) n from companies c
               where exists (select 1 from filings f where f.company_id = c.id) group by 1 order by 2 desc""").fetchall()}
        res["companies_with_values_by_country"] = {r["cc"] or "unknown": r["n"] for r in conn.execute(
            """select c.country_code cc, count(*) n from companies c
               where exists (select 1 from financial_values v where v.company_id = c.id and v.known_to is null)
               group by 1 order by 2 desc""").fetchall()}
    res["object_store_bytes"] = du_bytes(ROOT / "data" / "objects")
    exports = sorted((ROOT / "data" / "exports").glob("20*"))
    res["latest_export"] = {"name": exports[-1].name, "bytes": du_bytes(exports[-1])} if exports else None
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
