#!/usr/bin/env bash
# Runs on Vercel during each build (see vercel.json). Vercel installs the
# requirements and runs collectstatic itself.
set -euo pipefail

# Preview builds of other branches must not change the live database.
if [ "${VERCEL_ENV:-}" = "production" ]; then
  # Migrations need a direct connection, not the pooled one.
  DATABASE_URL="${DATABASE_URL_UNPOOLED:-${DATABASE_URL:-}}" \
    python manage.py migrate --noinput
fi
