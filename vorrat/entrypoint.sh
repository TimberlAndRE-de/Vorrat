#!/bin/sh
set -eu
mkdir -p "$UPLOADS_DIR"
alembic upgrade head
exec python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8099
