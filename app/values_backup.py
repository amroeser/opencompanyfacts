"""Backup and restore of everything the figure jobs change (before a deploy that re-reads reports).

    python -m app.values_backup save /w/data/backups/values-2026-12-02
    python -m app.values_backup check /w/data/backups/values-2026-12-02     # does the database equal the backup?
    python -m app.values_backup restore /w/data/backups/values-2026-12-02

save reads the tables in one snapshot (no locks) into gzip COPY files and copies the PDF page maps. restore runs in one
transaction and locks the tables; stop the workers first. Rows of filings that were added after the backup stay; rows of
filings in the backup are put back as they were. The database role must be a superuser (session_replication_role).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import sys
from pathlib import Path

from app.db import connect

LOCAL_MAPS = Path(__file__).resolve().parent.parent / "data" / "financials_pdf"
# table -> (key columns, condition on alias t for rows that belong to filings of the backup; None = whole rows by key)
TABLES: dict[str, tuple[tuple[str, ...], str | None]] = {
    "filings": (("id",), None),
    "line_item_definitions": (("code",), None),
    "concept_mappings": (("taxonomy", "concept", "line_item_code", "mapping_version"), None),
    "sec_company_meta": (("company_id",), None),
    "pdf_extract_state": (("filing_id", "extractor"), "t.filing_id in (select id from b_filings)"),
    "statement_roles": (("id",), "t.filing_id in (select id from b_filings)"),
    "statement_lines": (("id",), "t.role_id in (select id from statement_roles r where r.filing_id in (select id from b_filings))"),
    "xbrl_facts": (("id",), "t.filing_id in (select id from b_filings)"),
    "financial_values": (("id",), "t.source_filing_id in (select id from b_filings)"),
}
PUT_BACK = ("statement_lines", "statement_roles", "pdf_extract_state", "financial_values", "xbrl_facts")  # deleted, then loaded
FILING_COLUMNS = ("filing_type_id", "type_confidence", "type_method", "title", "fiscal_year", "fiscal_period", "status", "status_detail")


def columns(conn, table: str) -> list[str]:
    return [r["column_name"] for r in conn.execute(
        """select column_name from information_schema.columns where table_schema = 'public' and table_name = %s
           and is_generated = 'NEVER' order by ordinal_position""", (table,)).fetchall()]


def save(conn, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=False)
    conn.execute("set transaction isolation level repeatable read read only")
    meta = {}
    for table in TABLES:
        cols = columns(conn, table)
        n = 0
        with gzip.open(out / f"{table}.copy.gz", "wb", compresslevel=3) as fh, conn.cursor().copy(
                f"copy {table} ({', '.join(chr(34) + c + chr(34) for c in cols)}) to stdout") as cp:
            for block in cp:
                fh.write(block)
                n += bytes(block).count(b"\n")
        meta[table] = {"rows": n, "columns": cols}
    if LOCAL_MAPS.exists():
        shutil.copytree(LOCAL_MAPS, out / "financials_pdf")
    (out / "meta.json").write_text(json.dumps(meta, indent=1))
    return meta


def load_temp(conn, src: Path, meta: dict, table: str) -> None:
    cols = ", ".join(f'"{c}"' for c in meta[table]["columns"])
    conn.execute(f"create temp table b_{table} on commit drop as select {cols} from {table} limit 0")
    with gzip.open(src / f"{table}.copy.gz", "rb") as fh, conn.cursor().copy(f"copy b_{table} ({cols}) from stdin") as cp:
        while block := fh.read(1 << 20):
            cp.write(block)


def restore(conn, src: Path) -> dict:
    meta = json.loads((src / "meta.json").read_text())
    conn.execute("set local session_replication_role = replica")  # no triggers and foreign-key actions while rows are swapped
    for table in TABLES:
        load_temp(conn, src, meta, table)
    conn.execute("create index on b_filings (id)")
    conn.execute("analyze b_filings")
    conn.execute("lock table financial_values, xbrl_facts, statement_roles, statement_lines, pdf_extract_state in exclusive mode")
    done = {}
    sets = ", ".join(f"{c} = b.{c}" for c in FILING_COLUMNS)
    same = " or ".join(f"t.{c} is distinct from b.{c}" for c in FILING_COLUMNS)
    done["filings"] = conn.execute(f"update filings t set {sets} from b_filings b where b.id = t.id and ({same})").rowcount
    done["sec_company_meta"] = conn.execute(
        "update sec_company_meta t set facts_fetched_at = b.facts_fetched_at from b_sec_company_meta b where b.company_id = t.company_id").rowcount
    for table in ("line_item_definitions", "concept_mappings"):
        cols = ", ".join(f'"{c}"' for c in meta[table]["columns"])
        conn.execute(f"insert into {table} ({cols}) select {cols} from b_{table} on conflict do nothing")
    for table in PUT_BACK:
        conn.execute(f"delete from {table} t where {TABLES[table][1]}")
    for table in reversed(PUT_BACK):
        cols = ", ".join(f'"{c}"' for c in meta[table]["columns"])
        # a filing deleted since the backup has no rows to put back
        cond = {"statement_lines": "b.role_id in (select id from statement_roles)", "financial_values": "b.source_filing_id in (select id from filings)"}.get(
            table, "b.filing_id in (select id from filings)")
        done[table] = conn.execute(f"insert into {table} ({cols}) select {cols} from b_{table} b where {cond}").rowcount
    return done


def restore_maps(src: Path) -> bool:
    if not (src / "financials_pdf").exists():
        return False
    LOCAL_MAPS.mkdir(parents=True, exist_ok=True)
    for f in (src / "financials_pdf").iterdir():
        if f.is_file():
            tmp = LOCAL_MAPS / (f.name + ".tmp")
            shutil.copy2(f, tmp)
            tmp.replace(LOCAL_MAPS / f.name)
    return True


def check(conn, src: Path) -> list[str]:
    """Tables whose rows (of filings in the backup) differ from the backup; empty = restored exactly."""
    meta = json.loads((src / "meta.json").read_text())
    load_temp(conn, src, meta, "filings")
    conn.execute("create index on b_filings (id)")
    bad = []
    for table in (*PUT_BACK, "filings"):
        if table != "filings":
            load_temp(conn, src, meta, table)
        cols = FILING_COLUMNS + ("id",) if table == "filings" else tuple(meta[table]["columns"])
        expr = "md5(row(" + ", ".join(f't."{c}"' for c in cols) + ")::text)"
        agg = f"count(*) as n, coalesce(sum(('x' || substr({expr}, 1, 15))::bit(60)::bigint::numeric), 0) as h"
        where = "t.id in (select id from b_filings)" if table == "filings" else TABLES[table][1]
        a = conn.execute(f"select {agg} from {table} t where {where}").fetchone()
        b = conn.execute(f"select {agg} from b_{table} t").fetchone()
        if (a["n"], a["h"]) != (b["n"], b["h"]):
            bad.append(f"{table}: {a['n']} rows now, {b['n']} in the backup" + (" (contents differ)" if a["n"] == b["n"] else ""))
    return bad


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("save", "restore", "check"):
        print(__doc__)
        return 2
    path = Path(argv[1])
    with connect() as conn:
        if argv[0] == "save":
            for t, m in save(conn, path).items():
                print(f"{t:24} {m['rows']:>10} rows")
            print(f"saved to {path}")
        elif argv[0] == "restore":
            print(restore(conn, path))
            conn.commit()
            print("page maps restored" if restore_maps(path) else "no page maps in the backup")
        else:
            bad = check(conn, path)
            conn.rollback()
            print("\n".join(bad) or "equal to the backup")
            return 1 if bad else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
