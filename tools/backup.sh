#!/usr/bin/env bash
# Backup of an Open Company Facts instance: Postgres dump (custom format) + manifest of stored objects.
#   tools/backup.sh [target_dir]        default: backups/<UTC timestamp>
# Restore with tools/restore.sh <backup_dir>. Objects (data/objects) are large: back them up with your
# file-level backup tool; this script records a checksum manifest so a restore can be verified.
set -euo pipefail
cd "$(dirname "$0")/.."
TS=$(date -u +%Y%m%dT%H%M%SZ)
OUT=${1:-backups/$TS}
mkdir -p "$OUT"
DB_SERVICE=${DB_SERVICE:-db}
DB_USER=${POSTGRES_USER:-opencompanyfacts}
DB_NAME=${POSTGRES_DB:-opencompanyfacts}

echo "dumping database $DB_NAME -> $OUT/opencompanyfacts.dump"
docker compose exec -T "$DB_SERVICE" pg_dump -U "$DB_USER" -d "$DB_NAME" -Fc --no-owner > "$OUT/opencompanyfacts.dump"
docker compose exec -T "$DB_SERVICE" psql -U "$DB_USER" -d "$DB_NAME" -tAc \
  "select name || ' ' || sha256 from schema_migrations order by name" > "$OUT/migrations.txt" || true

echo "writing object manifest"
if [ -d data/objects ]; then
  (cd data/objects && find . -type f -print0 | sort -z | xargs -0 shasum -a 256) > "$OUT/objects.sha256"
fi
shasum -a 256 "$OUT/opencompanyfacts.dump" > "$OUT/dump.sha256"
cat > "$OUT/backup.json" <<JSON
{"created_at": "$TS", "database": "$DB_NAME", "dump": "opencompanyfacts.dump", "objects_manifest": "objects.sha256",
 "objects_dir": "data/objects", "note": "restore with tools/restore.sh $OUT"}
JSON
echo "backup complete: $OUT ($(du -sh "$OUT" | cut -f1))"
