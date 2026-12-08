# Vorrat

Self-hosted household inventory management with barcode scanning, expiry tracking, shared shopping lists and Open Food Facts lookup.

## Development status

The independent v1.3.0 release is under development. Until authentication and access-control tests are complete, run only on a trusted private network. Do not expose port 8099 publicly.

## Docker

```sh
docker compose up -d --build
```

Open http://localhost:8099 on the Docker host. For camera scanning on other devices, use HTTPS with a trusted certificate. The named volume stores the SQLite database and uploads under /data. Back up this volume before upgrades; never remove it during an update.

## Development

Backend: from backend/, run uv sync --frozen, uv run alembic upgrade head, uv run uvicorn app.main:app --port 8099 and uv run pytest.

Frontend: from frontend/, run flutter pub get, flutter analyze and flutter test.

Build: docker build -f vorrat/Dockerfile -t vorrat .

Configuration: DATABASE_URL, UPLOADS_DIR, OFF_USER_AGENT, OFF_BASE_URL and EXPIRING_SOON_DAYS. See backend/app/config.py for defaults.

See [CSV format](docs/csv-format.md) and [Open Food Facts development](docs/off-client-development.md).

## License

MIT; see [LICENSE](LICENSE).
