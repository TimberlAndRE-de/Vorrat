# Vorrat

Self-hosted household inventory management built with Flutter, FastAPI,
SQLAlchemy, SQLite, Alembic and uv. Android, iOS and web clients share one API.

## Development status and security

The independent v1.3.0 release is prepared but **not published or deployed**.
Authentication, user administration, scoped tokens, API/media/proxy security and
external backup support are integrated. The approved-release pipeline and
image-based production example are documented in
[release and deployment](docs/release-deployment.md). Application version is
1.3.0 on the release candidate; no tag, release or image has been published by
this preparation. [Finalized English release notes](docs/release-notes-v1.3.0.md)
and [manual release prerequisites](docs/v1.3.0-release-preparation.md) are ready
for review. Physical Synology/Docker 20.10.3, proxy and runtime/security acceptance
remain pending. Physical Dockhand/Restic/Garage backup integration and restore
acceptance are owner-deferred to v2.0.0, not passed; current production inventory
is owner-reported empty. Public
exposure is not authorized by code/CI review. Build privately for review until an
approved GHCR digest exists. HTTPS is required by default.

See [authentication architecture and setup](docs/authentication.md) for first-use
setup and account/session behavior, and [secure API/integrations](docs/secure-api.md)
for token scopes, media limits, Synology configuration and recovery precautions.

## Features

- Stock batches with expiry dates, opened dates, quantities, prices and locations
- Barcode scanning, alternate barcodes, scan history and an offline scan queue
- Open Food Facts product lookup and locally stored product photos
- Consumption and waste history with undo for supported actions
- Shopping lists with a low-stock shortcut, categories and locations
- CSV stock import/export; external whole-volume backups and offline recovery
- Local administrator bootstrap, login, password changes and administrator-managed users
- Named, expiring read-only integration tokens for n8n inventory/statistics/expiry workflows
- German and English translations, light and dark themes

See [CSV format](docs/csv-format.md) and
[Open Food Facts development](docs/off-client-development.md).

## Standalone Docker installation

From this repository checkout:

```sh
docker build -f vorrat/Dockerfile -t vorrat:local .
docker run -d --name vorrat -p 8099:8099 -v vorrat-data:/data vorrat:local
```

The server listens on port 8099. Put a trusted HTTPS proxy in front of it and
open its HTTPS URL. Restrict direct access with firewall rules and explicitly
configure `TRUSTED_HOSTS`, `PUBLIC_ORIGIN` and `TRUSTED_PROXY_IPS` for that proxy.
See the [isolated Synology/legacy Docker example](docs/secure-api.md#synology-dsm-and-docker-engine-20103-isolated-review-setup). There are no default credentials.
Create the first administrator locally, then sign in:

```sh
docker exec -it vorrat python -m app.auth_admin bootstrap
# Compose alternative:
docker compose exec vorrat python -m app.auth_admin bootstrap
```

Passwords are entered without echo. The command refuses to run after the first
account exists. No public registration or HTTP setup endpoint is available.
For isolated HTTP development/testing only, explicitly set `AUTH_COOKIE_SECURE=false`;
this sends credentials over HTTP and must not be used on untrusted networks.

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
| `/data/auth.db` | Separate accounts, sessions, integration tokens and login limits |

Before upgrading, stop the old container and back up the entire data directory,
including any SQLite journal/WAL files. Keep the old image and an untouched copy
of the backup. There are no in-app backup or restore endpoints or controls.
See [external backups and offline recovery](docs/external-backups.md) for the
consistent whole-volume procedure, revocation and legacy archive recovery.
Never run two application containers against the same SQLite database.

For an existing v1.2.0 standalone installation, reuse its existing volume or bind
mount at `/data`. Compose normally prefixes named volumes with the project name;
verify the old mount with `docker inspect` before changing directories or Compose
project names. For a copied installation, place the database at `/data/vorrat.db`
and its original photos under `/data/uploads`. Test the copy on an isolated port
before replacing the old container; verify stock, products, categories, locations,
shopping lists, consumption history, settings and photos.

Authentication adds its separate identity store without rewriting inventory tables.
Existing v1.2.0 inventory remains shared by every account; nobody claims ownership
of old records. After upgrading, run the local initial-administrator command.
External backups must include both databases and media in the same cold capture.
Before starting after a full offline restore, revoke all sessions and integration tokens
as described in [authentication recovery](docs/authentication.md#backup-and-recovery).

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
| `OFF_USER_AGENT` | `Vorrat/1.3.0 (+https://github.com/TimberlAndRE-de/Vorrat)` | Open Food Facts contact |
| `OFF_BASE_URL` | `https://world.openfoodfacts.org` | Open Food Facts service |
| `AUTH_DATABASE_URL` | `sqlite:////data/auth.db` | Separate identity store; never share the inventory/media path |
| `AUTH_COOKIE_SECURE` | `true` | HTTPS-only, host-only HttpOnly SameSite=Strict cookie |
| `AUTH_ALLOWED_ORIGINS` | `[]` | JSON array of explicit trusted browser origins; no wildcard |
| `AUTH_SESSION_HOURS` | `12` | Absolute server-side session lifetime |
| `AUTH_IDLE_MINUTES` | `30` | Idle timeout |
| `TRUSTED_HOSTS` | `["localhost","127.0.0.1","::1"]` | Explicit public hostname/IP allowlist |
| `TRUSTED_PROXY_IPS` | `[]` | JSON array of actual proxy source IPs/CIDRs |
| `PUBLIC_ORIGIN` | unset | Exact external HTTPS origin, recommended behind a proxy |
| `FORWARDED_ALLOW_IPS` | empty | Legacy comma-separated alternative to `TRUSTED_PROXY_IPS`; application-managed |
| `EXPIRING_SOON_DAYS` | `3` | Initial expiry threshold |

Runtime settings also store the expiry threshold and display currency in the
database. Local development defaults to `sqlite:///./vorrat.db`, `sqlite:///./auth.db` and `uploads`.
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
uv run python -m app.auth_admin bootstrap
AUTH_COOKIE_SECURE=false uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8099 --no-proxy-headers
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
Set `SMOKE_USERNAME` and `SMOKE_PASSWORD` to a disposable administrator.
The smoke suite changes disposable data; never target production. CI separately
checks cold whole-volume capture and offline recovery with synthetic identities,
media and explicit credential revocation.
CI also scans the built image with Trivy for fixable HIGH and CRITICAL findings.
See [migration verification notes](docs/independent-runtime-verification.md) for
SDK follow-up work and the limits of compatibility testing.

## License

[MIT](LICENSE). Original copyright and third-party notices are preserved.
Historical changelog entries retain their original development record; their
issue numbers refer to the original project, not this repository's issue tracker.
