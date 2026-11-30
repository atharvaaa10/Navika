#!/bin/sh
set -eu

if [ "${ENVIRONMENT:-}" = "production" ]; then
  python -m app.cli check-config
fi

exec "$@"
