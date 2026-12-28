#!/bin/sh
set -eu

echo "[entrypoint] Running database migrations..."
alembic upgrade head

echo "[entrypoint] Seeding stores and curated catalog..."
python -X utf8 -m app.seeds.cli all

echo "[entrypoint] Starting Scent Scrapper (API + Frontend) on port ${APP_PORT:-8000}..."
exec uvicorn app.main:app --host 0.0.0.0 --port "${APP_PORT:-8000}"
