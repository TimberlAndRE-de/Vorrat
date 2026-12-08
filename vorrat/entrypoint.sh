#!/bin/sh
set -eu
mkdir -p "$UPLOADS_DIR"
alembic upgrade head
# Trust forwarded headers only from explicitly configured proxy addresses.
export FORWARDED_ALLOW_IPS="${FORWARDED_ALLOW_IPS:-}"
exec python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8099 --no-proxy-headers
