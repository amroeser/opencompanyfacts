"""Create a citable, reproducible dataset release manifest for an export snapshot.

    .venv/bin/python tools/dataset_release.py [data/exports/<date>]   # default: latest snapshot

Writes <snapshot>/release.json with:
  release_id      opencompanyfacts-data-<date>-<short hash>  (hash over file checksums + schema + mapping versions)
  schema_hash     sha256 of the public schema (tables, columns, types) at release time
  migrations      applied migrations (name + sha256)
  mapping_versions financial mapping versions present in financial_values
  sources         source keys, names and licences
  files           name, rows, bytes, sha256 (verified against the files on disk)
and updates .zenodo.json "version" to the release id so the snapshot can be deposited for a DOI.
Read-only on the database.
"""
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.db import connect  # noqa: E402


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    exports = ROOT / "data" / "exports"
    snap = Path(sys.argv[1]) if len(sys.argv) > 1 else max((p for p in exports.iterdir() if p.is_dir()), default=None)
    if not snap or not (snap / "manifest.json").exists():
        sys.exit("no export snapshot with manifest.json found (run: python -m app.exports)")
    manifest = json.loads((snap / "manifest.json").read_text())

    files, mismatches = [], []
    for f in manifest.get("files", []):
        p = snap / f["name"]
        actual = sha256(p) if p.exists() else None
        if f.get("sha256") and actual != f["sha256"]:
            mismatches.append(f["name"])
        files.append({"name": f["name"], "rows": f.get("rows"), "bytes": p.stat().st_size if p.exists() else None, "sha256": actual})
    if mismatches:
        sys.exit(f"checksum mismatch, snapshot changed after export: {mismatches}")

    with connect() as conn:
        schema = conn.execute(
            """select table_name, column_name, data_type from information_schema.columns
               where table_schema = 'public' order by table_name, ordinal_position""").fetchall()
        migrations = conn.execute("select name, sha256 from schema_migrations order by name").fetchall()
        mappings = [r["mapping_version"] for r in conn.execute(
            "select distinct mapping_version from financial_values where known_to is null order by 1").fetchall()]
        sources = conn.execute("select key, name, licence from sources order by key").fetchall()

    schema_hash = hashlib.sha256(json.dumps([list(r.values()) for r in schema]).encode()).hexdigest()
    digest = hashlib.sha256(json.dumps({"files": [f["sha256"] for f in files], "schema": schema_hash,
                                        "mappings": mappings}).encode()).hexdigest()[:10]
    release_id = f"opencompanyfacts-data-{manifest.get('date', snap.name)}-{digest}"
    release = {
        "release_id": release_id,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "snapshot": snap.name,
        "schema_hash": schema_hash,
        "migrations": [dict(m) for m in migrations],
        "mapping_versions": mappings,
        "excluded_tables": manifest.get("excluded_tables", []),
        "sources": [dict(s) for s in sources],
        "files": files,
        "citation": "Cite the software (CITATION.cff) and this release_id; cite original sources per sources.csv.",
    }
    (snap / "release.json").write_text(json.dumps(release, indent=2, ensure_ascii=False) + "\n")

    zen = ROOT / ".zenodo.json"
    if zen.exists():
        z = json.loads(zen.read_text())
        z["version"] = release_id
        z["publication_date"] = datetime.now(UTC).date().isoformat()
        zen.write_text(json.dumps(z, indent=2, ensure_ascii=False) + "\n")
    print(f"{release_id}: {len(files)} files, schema {schema_hash[:12]}, mappings {mappings}")


if __name__ == "__main__":
    main()
