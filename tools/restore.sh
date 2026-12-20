#!/usr/bin/env bash
# Restore an Open Company Facts backup created by tools/backup.sh.
#   tools/restore.sh <backup_dir> [--yes]
# WARNING: replaces the current database content. Stop the API/worker first.
set -euo pipefail
cd "$(dirname "$0")/.."
IN=${1:?usage: tools/restore.sh <backup_dir> [--yes]}
DB_SERVICE=${DB_SERVICE:-db}
DB_USER=${POSTGRES_USER:-opencompanyfacts}
DB_NAME=${POSTGRES_DB:-opencompanyfacts}

shasum -a 256 -c "$IN/dump.sha256" >/dev/null || { echo "dump checksum mismatch"; exit 1; }
if [ "${2:-}" != "--yes" ]; then
  read -r -p "This replaces database '$DB_NAME'. Type the database name to continue: " ans
  [ "$ans" = "$DB_NAME" ] || { echo "aborted"; exit 1; }
fi
echo "restoring $IN/opencompanyfacts.dump into $DB_NAME"
docker compose exec -T "$DB_SERVICE" pg_restore -U "$DB_USER" -d "$DB_NAME" --clean --if-exists --no-owner < "$IN/opencompanyfacts.dump"
if [ -f "$IN/objects.sha256" ] && [ -d data/objects ]; then
  echo "verifying stored objects against the manifest (missing files are listed)"
  (cd data/objects && shasum -a 256 -c --quiet "../../$IN/objects.sha256" 2>&1 | head -20) || true
fi
echo "restore complete; run '.venv/bin/python -m app.worker migrate' to apply newer migrations"
