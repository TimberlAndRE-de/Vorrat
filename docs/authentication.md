# Authentication architecture (issue #1)

Current release preparation is v1.3.0; historical implementation versions and
validation records below are preserved. The owner's physical centralized-backup
acceptance deferral is recorded in [release preparation](v1.3.0-release-preparation.md#owner-decision).
It does not defer runtime/security checks or relax recovery/credential revocation.

Current token, route, media and proxy policies extend this architecture in
[secure-api.md](secure-api.md). The validation record below is the historical
issue-#1 result; the issue-#2 PR records the current complete checks.

Status: review candidate on feature/1-authentication. Application version remains
1.2.0. No production deployment, release, merge or issue closure is part of this
change. Public exposure still requires the separate security review and the
remaining work in issues #2 and #3.

## First administrator and account lifecycle

Start the server with its persistent /data volume, then use a local terminal:

```sh
docker exec -it vorrat python -m app.auth_admin bootstrap
# Or: docker compose exec vorrat python -m app.auth_admin bootstrap
```

The command prompts for a username and password without echo, confirms the
password, and creates the first active administrator only if the identity store
has no users. Concurrent setup attempts serialize on SQLite BEGIN IMMEDIATE.
There is no setup URL, public registration, environment default password or
printed bootstrap credential. Access to the local Docker/host account is a
privileged recovery boundary. Do not mount the Docker socket in the application.

Usernames are stored as unique lowercase ASCII names (3?64 characters; letters,
digits, dot, underscore and hyphen). Passwords are 15?128 Unicode characters;
spaces are significant. No composition rule, silent trimming, periodic expiry
or truncation is imposed. Argon2id uses a fresh salt, 64 MiB memory, three passes,
one lane and the library's format/version. Hash verification and rehashing use
argon2-cffi, not custom cryptography. A four-slot per-process semaphore bounds
concurrent password-hash memory. Parameters are explicitly configured and hashes
are upgraded on successful authentication when needed.

Administrators create accounts, reset passwords, change roles, disable/re-enable
accounts and delete accounts. Every user can change their own password after
proving the old password. The last active administrator cannot be deleted,
disabled or demoted. Actor privileges are checked again inside the serialized
write transaction, protecting concurrent demotions. Password/role/status changes
revoke all affected sessions. Password changes require signing in again. Account
deletion removes credentials and sessions, never household inventory.

## Storage and legacy migration

Identity tables live in a separate SQLite file: /data/auth.db in Docker,
./auth.db in local development (AUTH_DATABASE_URL). The file is mode 0600 and
must be outside the uploads directory and separate from the inventory database.
The server fails startup if initialization fails or these invariants fail.
The original unversioned schema is identity v1. Issue #2 migrates it atomically
to explicit identity schema v2, adding hashed integration tokens and preserving
existing users/sessions. Issue #20 adds identity schema v3 with a non-destructive
legacy/persistent session marker; users, password hashes, permissions, token rows
and inventory are preserved. Issue #7 adds schema v5 with account-owned notification
preferences; passwords, existing sessions and integration tokens are preserved.
See [smart inventory](smart-inventory.md) for scope and recovery details.
Issue #6 adds schema v4 with immutable account UUIDs
and own-account preferences; existing credentials and session policy remain intact.
See [family activity migration](family-activity.md) and
[persistent-login migration](persistent-login.md). Future schema versions must migrate independently of
external offline recovery and are rejected by older applications.

Inventory remains in /data/vorrat.db and photos in /data/uploads. The existing
Alembic chain now adds a transactional activity ledger without removing existing
data. Existing v1.2.0 data gains no
user-owner or household filter: all signed-in users share existing and future
products, stock, categories, locations, shopping lists, settings and history.
The server fails closed to private requests until the local administrator exists.
Keep the entire /data volume persistent. Never delete auth.db to bypass login.

## Sessions and browser defenses

A successful login mints a fresh 256-bit opaque random token; an existing cookie
is never adopted. Only its SHA-256 digest is stored, along with user ID, a random
per-session CSRF token, creation time, last activity, expiration and policy marker. Session tokens
are never accepted in query strings or returned as JSON. At most ten sessions
per account are retained; expired sessions are cleaned during login.

The default cookie is __Host-vorrat_session: HttpOnly, Secure, SameSite=Strict,
Path=/, no Domain. HTTP development requires an explicit AUTH_COOKIE_SECURE=false
and uses vorrat_session instead; this does not remove HttpOnly, SameSite or CSRF.
Do not use that mode on an untrusted connection. Sign-in rejects non-HTTPS
requests in the default configuration, rather than issuing an unusable cookie.

GET /api/auth/session returns the current account and its CSRF token. Every
state-changing authenticated request, including multipart uploads, requires the
matching X-CSRF-Token plus a trusted Origin when the browser supplies one.
Origin null and untrusted cross-site requests are rejected. Login requires JSON
and trusted Origin; cross-site forms cannot perform login CSRF. CORS defaults to
no external origins; AUTH_ALLOWED_ORIGINS accepts only explicit HTTP(S) origins
with no wildcard, credentials or path. SameSite=Strict intentionally does not
support cross-site web clients; use same-origin hosting (or same-site dev ports).

Persistent sessions now default to **30 days of inactivity** and no short fixed
absolute limit. Persistent cookies survive browser/PWA restarts; the server row
remains authoritative. Only CSRF-protected `POST /api/auth/activity`, emitted for
foreground pointer/keyboard interaction, renews the deadline. GET session probes,
health/static/media reads and background polling never renew. Writes/cookie
refreshes are coalesced (60 seconds by default). Logout, logout-all, account
changes, password changes, CLI revocation and offline recovery revocation remain
effective; renewal rechecks the live session/account under a SQLite write lock
and cannot recreate a deleted or expired session. Optional absolute limits,
legacy configuration migration, storage/rotation tradeoffs and exact Compose
changes are documented in [persistent-login.md](persistent-login.md).

## Login throttling and failures

SQLite-backed fixed 15-minute budgets allow five attempts per normalized account,
30 per direct source address and 100 globally. Attempts, including successful
logins, consume budget. Current-password verification has a separate account key
and shares address/global limits. Transactional updates work across processes,
restart does not clear budgets, and username rotation cannot evade address/global
limits. Expired buckets are cleaned on attempts. HTTP 429 includes Retry-After;
there is no permanent account lockout. Account throttling can cause a temporary
15-minute denial of service to a known username; the global budget deliberately
prioritizes a small household's resource limits over high-volume access.

Missing, disabled and incorrect-password accounts have the same credential error
and perform an Argon2 verification (a dummy hash for unknown users). Passwords
are omitted from validation error bodies. Neither passwords nor session/CSRF
values are logged by this implementation. Do not enable HTTP body/header logging
at a proxy or tracing layer without redaction.

## API, images, integrations and coordination with issue #2

The default boundary protects every /api path and uploaded image, including
unknown future API paths. Only GET /api/health and POST /api/auth/login are public.
The Flutter shell/assets remain public so a user can reach the login screen.
API docs/OpenAPI are administrator-only. Backup/restore routes have been removed
under revised Issue #3. Private responses,
including failures and media, use private, no-store and Vary: Cookie, Origin.

The Flutter app restores browser sessions before rendering inventory, resets
navigation and inventory state on identity loss, and localizes login/account
management and authentication errors in German and English. Its credentialed
client sends CSRF for JSON, CSV and multipart requests. Android/iOS credentials
use platform-backed encrypted storage, bound to the exact HTTPS origin; desktop
credentials remain memory-only. Web cookies remain HttpOnly. Protected
images and downloads use the same client, avoiding unauthenticated external
browser launches. External product images use a separate credential-free fetch;
credentials are bound to an exact scheme/host/port. Redirects on credentialed
requests are disabled. Late login responses cannot reinstate a prior identity
after a server change. Scan history/queue are isolated by server origin and
account ID, hidden while authentication is unverified, and restored only after
server validation. Unattributed legacy cache keys remain stored but are not
exposed to a new identity. No personal inventory or media ownership is introduced.

Issue #2 should introduce a separate scoped, hashed, revocable integration-token
validator and explicit route permissions. Bearer integration headers now use the explicit read-only scopes documented
in secure-api.md; any request mixing a bearer and session cookie fails closed. Do not exempt integrations from the
boundary or reuse session cookies/CSRF tokens as API tokens. GET media must stay
protected. Trusted-host policy, deployment/proxy review, token scopes and broader
resource limits remain issue #2 work. Proxy headers in the container are trusted
only by the application from TRUSTED_PROXY_IPS (legacy FORWARDED_ALLOW_IPS), empty by default; configure exact proxy sources
and preserve Host/X-Forwarded-Proto. Do not set wildcard proxy trust.

## Backup and recovery

The complete persistent volume, including both inventory and identity databases,
must be captured consistently while the application is stopped. Restoring an
identity snapshot can revive sessions and tokens unless they are explicitly
revoked before network exposure. Run the existing local command against the
isolated restored volume, with the same identity configuration and no server:

```sh
docker run --rm --network none -v RECOVERY_VOLUME:/data \
  --entrypoint python REVIEW_IMAGE -m app.auth_admin revoke-credentials
```

This retains users, passwords and token metadata. The older `revoke-sessions`
command is session-only and insufficient for full recovery. See
[external backup and offline recovery](external-backups.md) for integrity,
permissions, isolation, legacy inventory archives and rollback. No remote reset,
backup or restore endpoint is exposed. The old in-app archive plan is superseded.

## Validation and remaining limitations

See the PR for the final commit and hosted CI status. Local validation uses
Flutter 3.44.0 / Dart 3.12.0 and Alpine Python 3.12.16 on linux/amd64. Tests cover
anonymous/role boundaries, cookie flags, session rotation/revocation/timeouts,
CSRF/origins, durable/concurrent rate limits, bootstrap and last-admin races,
password changes and private media. Current removed-route and external recovery
regressions are described in external-backups.md.
Frontend tests cover English/German forms, validation, account visibility,
credential propagation across all request types, origin isolation, session-loss
navigation and stale login responses. Existing inventory tests remain enabled.

Native Android/iOS builds, a real HTTPS reverse proxy, Synology/Docker 20.10.3,
MFA, email/password recovery and independent penetration testing are not verified
or implemented here. The existing Starlette TestClient httpx2 migration warning
is unrelated. Public deployment must wait for issues #2/#3 and security review.

### Executed local checks (2026-12-08)

- Linux backend: 245 tests pass, including the real local CLI and POSIX file
  modes; lock consistency, frozen installation and app import pass.
- Flutter: strict analysis reports no issues; all 103 frontend tests and
  English/German localization completeness pass. Production web image builds.
- All 33 installed Python runtime packages match uv.lock. Only argon2-cffi
  25.1.0, argon2-cffi-bindings 26.2.0, cffi 2.1.1 and pycparser 3.12 were added;
  existing package versions remain unchanged.
- Trivy 0.77.0 with the unchanged fixable HIGH/CRITICAL policy passes on the
  final review image. Non-root UID/GID 10001 startup/health succeeds and the
  identity file is owned by that UID with mode 0600.
- Real disposable container tests pass local CLI bootstrap, cookie login,
  missing-CSRF rejection, administration, logout, authenticated image/CSV and
  then-existing backup/restore smoke checks (removed by revised Issue #3). Sessions persist across restart and are rejected
  after the local revoke-sessions command.
- The representative v1.2.0 fixture retains all rows in all nine inventory
  tables and the image hash after startup; anonymous inventory access is denied.
- All application version strings remain 1.2.0. No production data was used.

Windows lacks time.tzset and its getpass console cannot be driven by the POSIX
subprocess test. The complete Linux suite executes both behaviors. The older
Windows run passed 226 tests with its existing timezone test failing; this is
not a claim that the final complete suite passes on Windows. Local bind-mounted
pytest cache permissions and the existing TestClient httpx2 warning do not affect
Linux test outcomes. Native builds and real TLS/proxy deployment remain untested.
