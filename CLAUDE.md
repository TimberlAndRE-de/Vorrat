# Development guide

Vorrat is a standalone Flutter and FastAPI household inventory application. Use develop for integration and feature branches for changes. Preserve existing data and MIT license notices.

Backend: SQLAlchemy, SQLite, Alembic and uv. Run uv lock --check, uv sync --frozen and uv run pytest in backend/. Frontend: Flutter 3.44.0 (Dart 3.12.0), aligned with CI and Docker; run flutter analyze, flutter test and python3 scripts/check_arb_completeness.py in frontend/. Keep German and English localization aligned.

Docker: vorrat/Dockerfile builds the web frontend and locked backend dependencies. vorrat/entrypoint.sh migrates the database before starting Uvicorn. Persist /data. Run the CI image dependency check and smoke tests before release.

Authentication architecture and local bootstrap/recovery are in docs/authentication.md. Preserve the separate identity store across inventory restores. Never add public registration or an authentication bypass for tests. Do not expose review builds publicly before issues #2/#3 and security review. Publishing is paused until the independent release pipeline is ready. See issues #1–#5 for v1.3.0 requirements.

Use the migration fixture only on disposable data volumes. See docs/independent-runtime-verification.md for results, SDK modernization and platform limits. Keep application versions aligned; publishing is handled separately under #5.

Issue #2 policies and deployment contract: docs/secure-api.md. Keep method/path policies explicit for every new route. Browser sessions and bearer tokens must never fall back to each other. Uvicorn must use --no-proxy-headers; only RequestSecurity derives trusted forwarding. Preserve identity schema version migrations and keep all credentials outside inventory restores.
