#!/usr/bin/env bash
set -euo pipefail

# Restores a pg_dump custom-format archive into a NEW verification database by default.
# Refuses to overwrite the live POSTGRES_DB unless --confirm-overwrite is explicitly supplied.
#
# Usage:
#   scripts/restore.sh <dump_file> [--target-db <db_name>] [--confirm-overwrite]

if [ "$#" -lt 1 ]; then
  echo "Usage: $0 <dump_file> [--target-db <db_name>] [--confirm-overwrite]" >&2
  exit 1
fi

DUMP_FILE="$1"
shift

TARGET_DB=""
CONFIRM_OVERWRITE="false"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --target-db)
      if [ "$#" -lt 2 ]; then
        echo "[restore] ERROR: --target-db requires a database name." >&2
        exit 1
      fi
      TARGET_DB="$2"
      shift 2
      ;;
    --confirm-overwrite)
      CONFIRM_OVERWRITE="true"
      shift
      ;;
    *)
      echo "[restore] ERROR: Unknown option '$1'." >&2
      exit 1
      ;;
  esac
done

if [ ! -s "$DUMP_FILE" ]; then
  echo "[restore] ERROR: Dump file '${DUMP_FILE}' does not exist or is empty." >&2
  exit 1
fi

COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-foliopilot}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-.env}"
DC_ARGS=(-p "$COMPOSE_PROJECT_NAME" -f "$COMPOSE_FILE" --env-file "$ENV_FILE")

LIVE_DB=$(docker compose "${DC_ARGS[@]}" exec -T db sh -c 'printf "%s" "$POSTGRES_DB"')
DB_USER=$(docker compose "${DC_ARGS[@]}" exec -T db sh -c 'printf "%s" "$POSTGRES_USER"')

if [ -z "$TARGET_DB" ]; then
  TIMESTAMP=$(date -u +"%Y%m%dT%H%M%SZ")
  TARGET_DB="foliopilot_restore_${TIMESTAMP}"
fi

# Reject unsafe characters in database identifier
case "$TARGET_DB" in
  *[!a-zA-Z0-9_]*|"")
    echo "[restore] ERROR: Invalid database identifier '${TARGET_DB}'." >&2
    exit 1
    ;;
esac

if [ "$TARGET_DB" = "$LIVE_DB" ]; then
  if [ "$CONFIRM_OVERWRITE" != "true" ]; then
    echo "[restore] REFUSED: Target database matches live database '${LIVE_DB}'. Pass --confirm-overwrite to overwrite." >&2
    exit 1
  fi
  echo "[restore] WARNING: Overwriting live database '${LIVE_DB}' (--confirm-overwrite set)..."
  docker compose "${DC_ARGS[@]}" exec -T db psql -U "$DB_USER" -d postgres -v ON_ERROR_STOP=1 -c \
    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '${TARGET_DB}' AND pid <> pg_backend_pid();" >/dev/null
  docker compose "${DC_ARGS[@]}" exec -T db psql -U "$DB_USER" -d postgres -v ON_ERROR_STOP=1 -c \
    "DROP DATABASE IF EXISTS \"${TARGET_DB}\";"
  docker compose "${DC_ARGS[@]}" exec -T db psql -U "$DB_USER" -d postgres -v ON_ERROR_STOP=1 -c \
    "CREATE DATABASE \"${TARGET_DB}\";"
else
  echo "[restore] Creating fresh verification database '${TARGET_DB}' (live '${LIVE_DB}' untouched)..."
  docker compose "${DC_ARGS[@]}" exec -T db psql -U "$DB_USER" -d postgres -v ON_ERROR_STOP=1 -c \
    "DROP DATABASE IF EXISTS \"${TARGET_DB}\";"
  docker compose "${DC_ARGS[@]}" exec -T db psql -U "$DB_USER" -d postgres -v ON_ERROR_STOP=1 -c \
    "CREATE DATABASE \"${TARGET_DB}\";"
fi

echo "[restore] Running pg_restore into '${TARGET_DB}'..."
docker compose "${DC_ARGS[@]}" exec -T db pg_restore -U "$DB_USER" -d "$TARGET_DB" --no-owner --no-privileges < "$DUMP_FILE"

echo "[restore] Restore completed into database '${TARGET_DB}'."
