#!/bin/sh
set -eu

if [ "${AUTO_MIGRATE:-true}" = "true" ]; then
    echo "Applying Alembic database migrations..."
    flask db upgrade
fi

if [ "${AUTO_SEED:-true}" = "true" ]; then
    echo "Checking initial database seed..."
    flask auto-seed
fi

if [ "${FLASK_ENV:-production}" = "development" ]; then
    exec flask run --host=0.0.0.0 --port=5000
fi

exec gunicorn \
    --bind 0.0.0.0:5000 \
    --workers "${GUNICORN_WORKERS:-1}" \
    --threads "${GUNICORN_THREADS:-8}" \
    --timeout "${GUNICORN_TIMEOUT:-120}" \
    wsgi:app
