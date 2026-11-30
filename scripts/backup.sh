#!/usr/bin/env bash
set -euo pipefail

# Timestamped PostgreSQL backup in custom format (-Fc) from the `db` container.
# Keeps BACKUP_KEEP_DAYS (default: 14) days of local backups.
# Optionally uploads to BACKUP_S3_URI when BOTH BACKUP_S3_URI is set and `aws` CLI exists.

COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-foliopilot}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-.env}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
BACKUP_KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
BACKUP_S3_URI="${BACKUP_S3_URI:-}"

DC_ARGS=(-p "$COMPOSE_PROJECT_NAME" -f "$COMPOSE_FILE" --env-file "$ENV_FILE")

mkdir -p "$BACKUP_DIR"

TIMESTAMP=$(date -u +"%Y%m%dT%H%M%SZ")
DUMP_FILE="${BACKUP_DIR%/}/foliopilot_${TIMESTAMP}.dump"

echo "[backup] Dumping PostgreSQL database from project '${COMPOSE_PROJECT_NAME}' to ${DUMP_FILE}..."
docker compose "${DC_ARGS[@]}" exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$DUMP_FILE"

if [ ! -s "$DUMP_FILE" ]; then
  echo "[backup] ERROR: Backup file '${DUMP_FILE}' is empty!" >&2
  rm -f "$DUMP_FILE"
  exit 1
fi

if command -v sha256sum >/dev/null 2>&1; then
  sha256sum "$DUMP_FILE" > "${DUMP_FILE}.sha256"
fi

echo "[backup] Pruning local backups older than ${BACKUP_KEEP_DAYS} day(s) in ${BACKUP_DIR}..."
find "$BACKUP_DIR" -maxdepth 1 -type f \( -name 'foliopilot_*.dump' -o -name 'foliopilot_*.dump.sha256' \) -mtime +"$BACKUP_KEEP_DAYS" -delete

if [ -n "$BACKUP_S3_URI" ]; then
  if command -v aws >/dev/null 2>&1; then
    DEST="${BACKUP_S3_URI%/}/$(basename "$DUMP_FILE")"
    echo "[backup] Uploading offsite copy to ${DEST}..."
    aws s3 cp "$DUMP_FILE" "$DEST"
  else
    echo "[backup] WARNING: BACKUP_S3_URI is set, but 'aws' CLI is not installed; skipping offsite upload." >&2
  fi
fi

echo "[backup] Completed successfully: ${DUMP_FILE}"
