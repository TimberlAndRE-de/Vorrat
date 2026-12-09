# Development guide

Vorrat is a standalone Flutter and FastAPI household inventory application. Use develop for integration and feature branches for changes. Preserve existing data and MIT license notices.

Backend: SQLAlchemy, SQLite, Alembic and uv. Run uv lock --check, uv sync --frozen and uv run pytest in backend/. Frontend: Flutter 3.44.0 (Dart 3.12.0), aligned with CI and Docker; run flutter analyze, flutter test and python3 scripts/check_arb_completeness.py in frontend/. Keep German and English localization aligned.

Docker: vorrat/Dockerfile builds the web frontend and locked backend dependencies. vorrat/entrypoint.sh migrates the database before starting Uvicorn. Persist /data. Run the CI image dependency check and smoke tests before release.

Authentication architecture and local bootstrap/recovery are in docs/authentication.md. Preserve both identity and inventory stores during offline recovery. Never add public registration or an authentication bypass for tests. Do not expose review builds publicly before issues #2/#3 and security review. Publishing is paused until the independent release pipeline is ready. See issues #1–#5 for v1.3.0 requirements.

Use the migration fixture only on disposable data volumes. See docs/independent-runtime-verification.md for results, SDK modernization and platform limits. Keep application versions aligned; publishing is handled separately under #5.

Issue #2 policies and deployment contract: docs/secure-api.md. Keep method/path policies explicit for every new route. Browser sessions and bearer tokens must never fall back to each other. Uvicorn must use --no-proxy-headers; only RequestSecurity derives trusted forwarding. Preserve identity schema version migrations and keep the identity database separate from inventory. Revised Issue #3 removes all web archive functions; docs/external-backups.md defines cold whole-volume capture, isolated recovery and mandatory offline credential revocation. Never add an internal backup engine.

Issue #5 release policy: docs/release-deployment.md. Publishing is automatic only for a stable version increase on protected main after all CI succeeds; the owner-reviewed merge is authorization. Manual dispatch, PR and develop are build-only. No approval variables, environment gate, Git tag or Release prerequisite. Never rebuild in the write job. Preserve the same tested Docker schema2/gzip manifest across all tags and explicit external-volume mapping. Physical acceptance remains separate.

Release/v1.3.0 prepares version 1.3.0 only; do not merge/tag/publish/deploy without separate authorization. Owner-deferred physical Dockhand/Restic/Garage integration and restore acceptance belongs to v2.0.0, never mark it passed or weaken recovery/security tests. Runtime/security acceptance and Issue #5 remain open. See docs/v1.3.0-release-preparation.md.

GHCR blob downloads may redirect to HTTPS storage; never forward credentials/cookies across redirects or permit private DNS. docs/ghcr-v1.3.0-recovery.md is historical; its one-off workflow/script are retired under Issue #17. Never overwrite immutable tags or substitute a rebuilt image.
