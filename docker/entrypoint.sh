#!/bin/sh
set -eu

# If an explicit command is supplied (e.g., worker or scheduler), execute it directly
# so migrations and seeds only run once in the primary app container.
if [ "$#" -gt 0 ]; then
  exec "$@"
fi

echo "[entrypoint] Running database migrations..."
alembic upgrade head

echo "[entrypoint] Seeding stores and curated catalog..."
python -X utf8 -m app.seeds.cli all

echo "[entrypoint] Starting Scent Scrapper (API + Frontend) on port ${APP_PORT:-8000}..."
exec uvicorn app.main:app --host 0.0.0.0 --port "${APP_PORT:-8000}"
