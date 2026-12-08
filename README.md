# Vorrat

Self-hosted household inventory management built with Flutter, FastAPI,
SQLAlchemy, SQLite, Alembic and uv. Android, iOS and web clients share one API.

## Development status and security

The independent v1.3.0 release is under development; it is not released or
production-ready. The application currently has no authentication or access
control, and permits cross-origin API requests. Anyone who can reach the server
can read and change inventory, upload files, and use backup/restore.
**Do not expose it publicly until authentication and access control have been
implemented and verified under issues #1–#3.** Use a trusted private network,
firewall or private VPN. HTTPS alone does not provide access control.
Container publishing is pending issue #5; build locally for now.

## Features

- Stock batches with expiry dates, opened dates, quantities, prices and locations
- Barcode scanning, alternate barcodes, scan history and an offline scan queue
- Open Food Facts product lookup and locally stored product photos
- Consumption and waste history with undo for supported actions
- Shopping lists with a low-stock shortcut, categories and locations
- CSV stock import/export and in-app database plus photo backup/restore
- German and English translations, light and dark themes

See [CSV format](docs/csv-format.md) and
[Open Food Facts development](docs/off-client-development.md).

## Standalone Docker installation

From this repository checkout:

```sh
docker build -f vorrat/Dockerfile -t vorrat:local .
docker run -d --name vorrat -p 8099:8099 -v vorrat-data:/data vorrat:local
```

Open http://localhost:8099 on the host. The server listens on port 8099.
Use firewall rules to limit access to your trusted network.

With Docker Compose (or `docker-compose` on older installations):

```sh
docker compose up -d --build
```

The intentional restart policy is `"no"`: a failed migration or startup needs
operator attention. Do not remove the volume with `docker compose down -v`.
The runtime uses standard Linux amd64 images and requires no supervisor service.
Older amd64 Docker Engine 20.10.3 installations are a compatibility target;
validation on the actual Synology platform remains necessary.

## Persistent data, backups and existing installations

Persist the whole `/data` directory:

| Path | Contents |
| --- | --- |
| `/data/vorrat.db` | SQLite inventory, settings, shopping lists and history |
| `/data/uploads` | Uploaded and cached product images |

Before upgrading, stop the old container and back up the entire data directory,
including any SQLite journal/WAL files. Keep the old image and an untouched copy
of the backup. In-app backups from Settings supplement this offline backup.
Never run two application containers against the same SQLite database.

For an existing v1.2.0 standalone installation, reuse its existing volume or bind
mount at `/data`. Compose normally prefixes named volumes with the project name;
verify the old mount with `docker inspect` before changing directories or Compose
project names. For a copied installation, place the database at `/data/vorrat.db`
and its original photos under `/data/uploads`. Test the copy on an isolated port
before replacing the old container; verify stock, products, categories, locations,
shopping lists, consumption history, settings and photos.

The entrypoint runs `alembic upgrade head` before starting the server and exits
on migration failure. The server replaces the shell process for graceful signal
handling. Schema changes can make rollback unsafe: restore the offline backup
before starting an older image. Never test migration on the production volume.

The default runtime retains root to support existing root-owned volumes without
a recursive ownership change. For a new installation, provision a writable data
directory for a dedicated UID/GID and use `docker run --user UID:GID` (or Compose
`user: "UID:GID"`). The database directory and uploads must both be writable by
that user; source and installed dependencies only need read/execute access.

## Configuration

Environment names are case-insensitive. Existing variables remain supported.

| Variable | Container default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:////data/vorrat.db` | SQLAlchemy database URL |
| `UPLOADS_DIR` | `/data/uploads` | Persistent image directory |
| `OFF_USER_AGENT` | `Vorrat/0.1 (+https://github.com/TimberlAndRE-de/Vorrat)` | Open Food Facts contact |
| `OFF_BASE_URL` | `https://world.openfoodfacts.org` | Open Food Facts service |
| `EXPIRING_SOON_DAYS` | `3` | Initial expiry threshold |

Runtime settings also store the expiry threshold and display currency in the
database. Local development defaults to `sqlite:///./vorrat.db` and `uploads`.
Keep Open Food Facts enabled and use this repository's URL for project contact.

## Camera scanning and mobile clients

Browser cameras require a secure context: use HTTPS with a trusted certificate
for access from other devices. Plain HTTP on a LAN IP cannot provide browser
camera scanning; localhost is a browser exception. A TLS proxy must forward the
root document, `/api` and `/uploads` to port 8099. Subpath hosting is not supported.
Native apps can use the configured server URL; the web app leaves it empty when
served by the backend. The pairing QR uses the configured URL or web origin,
including any HTTPS proxy port.

Build Android with `flutter build apk --release` in `frontend/`. The package is
`de.timberlandre.vorrat`; iOS uses the same bundle identifier. An app with this
new identifier installs separately from the previous identity; configure its
server URL again. Android currently uses the debug signing key for local builds;
release signing and store distribution are not configured.

## Local development and tests

Use Python 3.11+ and uv. In `backend/`:

```sh
uv lock --check
uv sync --frozen
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8099
uv run pytest
```

Interactive API documentation is at http://localhost:8099/docs.
Use Flutter **3.44.0**, matching CI and the pinned Docker build image. In `frontend/`:

```sh
flutter pub get
flutter analyze
flutter test
python3 scripts/check_arb_completeness.py
flutter run -d chrome
```

Set the local frontend's Server URL to http://localhost:8099. Translation sources
are `frontend/lib/l10n/app_en.arb` and `app_de.arb`. Preserve keys and placeholders;
`flutter pub get` generates localization code. Keep all translations complete.

After building `vorrat:local`, check its dependencies from the repository root:

```sh
uv run backend/scripts/check_image_deps.py vorrat:local
```

On an isolated running test instance, run
`BASE=http://localhost:8099 backend/scripts/smoke_test.sh` (Bash, curl and jq).
The smoke suite changes data and exercises restore; never target production.
CI also scans the built image with Trivy for fixable HIGH and CRITICAL findings.
See [migration verification notes](docs/independent-runtime-verification.md) for
SDK follow-up work and the limits of compatibility testing.

## License

[MIT](LICENSE). Original copyright and third-party notices are preserved.
Historical changelog entries retain their original development record; their
issue numbers refer to the original project, not this repository's issue tracker.
