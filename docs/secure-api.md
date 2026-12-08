# Secure API, media and integrations — issue #2

Current release preparation is v1.3.0; historical implementation versions and
validation records below are preserved. The owner's physical centralized-backup
acceptance deferral is recorded in [release preparation](v1.3.0-release-preparation.md#owner-decision).
It does not defer runtime/security checks or relax recovery/credential revocation.

Review implementation based on develop b0a0ac2525cdc57e3535df06886a043078189e40
and the independent review of PR #10 at dd066f6. Version stays 1.2.0. This work
does not authorize production deployment. Revised Issue #3 removes web archives;
see [external backups and offline recovery](external-backups.md).

## Explicit authorization and wire paths

app/authorization.py lists permitted method/path combinations. New API methods
receive no implicit session or token rights. A regression test compares every
current OpenAPI operation with the policy. Only GET /api/health and POST
/api/auth/login are public API operations. The Flutter shell and explicit static
asset namespaces remain public; API docs and identity/token management require
administrator sessions. There are no supported WebSocket APIs; upgrades fail
closed until a separately reviewed authentication policy exists.

RequestSecurity runs before CORS/routing/authentication. Raw and decoded paths
must agree with one canonical percent encoding. Encoded separators/unreserved
characters, residual encoded escapes, control characters, backslashes, dot
segments, duplicate slashes and trailing slashes are rejected with 400. Numeric
resource IDs use positive canonical ASCII decimal spellings. FastAPI's automatic
slash redirects are disabled. Unicode parameter values use canonical UTF-8
percent encoding; integration callers must not depend on alternate spellings.
Duplicate Host, Authorization, Cookie, CSRF, Content-Length/Transfer-Encoding
ambiguities are rejected. Unknown private routes fail closed, not through a
catch-all static mount. Malformed requests do not receive private response data.

## Integration credentials and identity schema

Administrators use Account → Integration tokens (German: Konto →
Integrationstokens). Names are descriptive, scopes are explicitly selected with
none checked by default, and expiration is mandatory (at most 366 days). The
creation response/dialog shows the secret exactly once. Closing it permanently
loses the ability to reveal that secret. The list shows creation, expiry,
last-used and revocation timestamps, never the secret or its hash.

Credentials are vrt_ plus 256 cryptographically random bits. Only SHA-256 digests
are stored; random tokens do not need a password KDF. Revocation is individual,
idempotent and permanent. Last-used is recorded only for an accepted scoped
request; updates cannot resurrect a revoked token. Issuer deletion, disablement,
role/password changes revoke their tokens, and every token check verifies the
issuer is still an active administrator. Reactivating/promoting the issuer does
not revive old credentials. Authorization is checked at request start; already
authorized in-flight reads can finish after a concurrent revocation.

Tokens belong to the separate /data/auth.db, never the inventory database.
Identity schema v2 adds integration_tokens and auth_schema_version in a serialized
transaction. The unversioned issue-#1 schema is recognized as v1; existing users,
password verifiers, sessions and rate limits are preserved. Future unknown schema
versions fail startup before DDL. Inventory models/Alembic migrations are unchanged.

| Scope | Permitted routes (GET only) | Data |
| --- | --- | --- |
| inventory:read | /api/products, /api/products/{id}, /api/stock, /api/categories, /api/locations | Existing read representations, including quantities/prices and image path references |
| statistics:read | /api/stats | Existing household aggregates, values and attention summary |
| expiry:read | /api/expiry | Stock/product IDs, product name, effective expiry date and status only |

Scopes do not imply each other. /api/expiry accepts days=0..366 (default 7),
limit=1..1000 (default 100) and offset. It reuses effective expiry (including opened
shelf life), excludes does-not-spoil products, and exposes no price or media bytes.
Existing inventory endpoints retain their established pagination/filter behavior.

No token can access mutations, user/token administration, sessions/login/logout,
identity files, docs, settings, barcode/OFF lookups, CSV or media. Removed backup
paths remain denied for every credential type.
Those exclusions apply even to a token with all scopes. Health checks should omit
Authorization. Secrets are accepted only in the Authorization header, never URL
parameters or cookies. A bearer request containing either browser-session cookie
is rejected, even if the cookie is expired. There is no session fallback for an
invalid bearer token and no token fallback for a bad browser session. Management
uses administrator cookies plus CSRF; token reads do not use browser CSRF.

### n8n

Create a separate named token for each workflow/consumer with the shortest useful
expiry. For expiry notifications alone, select only expiry:read. Add statistics
or detailed inventory only if the workflow needs them. In n8n HTTP Request use a
stored Header Auth credential: name Authorization, value Bearer followed by the
one-time secret. Restrict its allowed destination to the Vorrat HTTPS hostname,
disable redirects, keep TLS verification enabled, and send no Cookie header.
Do not hard-code secrets in workflow JSON, URLs, screenshots or execution logs.
Credential UI terminology depends on n8n version; consult its
[HTTP Request credentials documentation](https://github.com/n8n-io/n8n-docs/blob/main/docs/integrations/builtin/credentials/httprequest.md).

Example targets (credentials configured separately):

```text
GET https://inventory.example.com/api/expiry?days=7&limit=100&offset=0
GET https://inventory.example.com/api/stats
GET https://inventory.example.com/api/stock?limit=100&offset=0
```

401 means missing/invalid/expired/revoked/ambiguous credentials; 403 means the
valid credential lacks route rights. Renew by creating a new token, updating the
consumer, then revoking the old one. Listing/revoking cannot recover a lost secret.

## Media and request limits

Uploads and cached remote images are decoded/verified with locked Pillow 13.0.0.
JPEG, PNG, GIF and WebP remain supported. The actual format must match the MIME
type; truncated or spoofed images fail. Encoded bytes are capped at 10 MiB, each
dimension at 8192, total decoded pixels across frames at 16 million and frames
at 32. Two decode slots bound concurrent decoder memory. Valid existing raster
photos remain in place; oversized/corrupt legacy files are no longer served.
Animations within these bounds remain animated. Uploaded bytes are read in
64 KiB chunks and request bytes are counted before multipart spooling/parsing.

JSON requests are capped at 64 KiB, authentication requests at 8 KiB, CSV imports
at 10 MiB, and image multipart bodies at 10 MiB plus 64 KiB for the envelope.
There is no restore body exception or archive parser. Streamed/chunked requests
receive the same limits. Authentication precedes body parsing for private requests.

Private media is opened once, rejects symlinks/non-regular files and traversal,
and the same bounded descriptor bytes are validated and sent. It cannot reopen
a swapped path into auth.db. Responses use a verified image MIME type, nosniff,
inline safe filename and sandbox CSP. Private API/media responses (including
errors) use private, no-store and Vary: Cookie, Origin, Authorization. Range and
conditional-cache headers cannot bypass validation/authentication; images are
sent as complete bounded representations. A valid session is always required;
read-only tokens deliberately cannot fetch the referenced image bytes.

Remote image caching validates every redirect target, rejects URL credentials,
non-HTTP(S), non-global/multicast/mapped-private IPs and HTTPS downgrades. DNS is
resolved once per hop and the TCP connection is pinned to a checked IP, preserving
the original Host/TLS SNI and certificate verification. Environment proxies,
netrc and incoming credentials are not used. Failed downloads drop the image;
there is no unsafe redirect or hotlink fallback on save. Open Food Facts remains
an intentional service with the independent project User-Agent.

Flutter caps image bodies, disables redirects, refuses private API/identity paths
as image URLs and fetches third-party previews with a separate non-credentialed
client. Session cookie/CSRF are bound to an exact scheme/host/port. Every request
and body stream rejects stale identity generations; a delayed 401 cannot log out
the next identity, nor can old data/CSRF/cookies overwrite it. Login, session
hydration and logout are serialized. Logout hides private navigation immediately;
server-side revocation still requires the request to reach the server. Disposed
inventory providers discard delayed data and preferences. Browser cookie ordering
and offline failures are not a guarantee of remote revocation: use logout-all or
the local revocation command to confirm it when connectivity is restored.

## Reverse proxy contract

| Variable | Default | Required meaning |
| --- | --- | --- |
| TRUSTED_HOSTS | ["localhost","127.0.0.1","::1"] | Explicit hostname/IP list, no wildcards, schemes, ports or paths |
| TRUSTED_PROXY_IPS | [] | JSON list of actual proxy source IPs/CIDRs; prefer /32 or /128 |
| FORWARDED_ALLOW_IPS | empty | Legacy comma-separated alternative; cannot be combined with TRUSTED_PROXY_IPS |
| PUBLIC_ORIGIN | unset | Recommended exact external scheme/host/port, no path or trailing slash |
| AUTH_COOKIE_SECURE | true | Keep true through HTTPS termination |
| AUTH_ALLOWED_ORIGINS | [] | Keep empty for same-origin web hosting; no wildcard |

The container explicitly disables Uvicorn proxy-header handling. If running
Uvicorn manually, also pass --no-proxy-headers; two proxy parsers would destroy
the authoritative socket peer. Only the application's verified peer may supply
X-Forwarded-For and X-Forwarded-Proto. Untrusted peers supplying forwarded metadata
are rejected, not silently trusted. Duplicate/malformed forwarded values fail.
For a verified chain, addresses are traversed right-to-left, stopping at the first
untrusted hop; an injected leftmost client IP cannot select the login budget.
X-Forwarded-Host, Forwarded and X-Real-IP never determine authority. Host is
validated separately. Origin checks use PUBLIC_ORIGIN when configured.

### Synology DSM and Docker Engine 20.10.3: isolated review setup

This is the precise target configuration, not a claim that physical DSM/Engine
20.10.3 was tested. Do not change the production installation for this review.
Use the fresh, separate volume/port/project in
[deploy/compose.synology.example.yml](../deploy/compose.synology.example.yml).
Keep the intentional restart: no policy. Never reuse the production volume or
run two servers against the same SQLite database.

For older NAS build/manifest tooling, build a single amd64 Docker-format tar on a
modern machine, without pushing an image or creating a release:

```sh
docker buildx create --name vorrat-review-builder --driver docker-container
docker buildx build --builder vorrat-review-builder --platform linux/amd64 \
  --provenance=false --sbom=false -f vorrat/Dockerfile -t vorrat:secure-api-review \
  --output type=docker,dest=vorrat-review.tar,compression=gzip,oci-mediatypes=false .
```

Docker documents the [Docker-format exporter and gzip defaults](https://docs.docker.com/build/exporters/oci-docker/).
Copy that archive to the review NAS and use docker load -i vorrat-review.tar.
Do not weaken seccomp or run privileged to work around an old build runtime.

From a checkout on the NAS, with legacy docker-compose if Compose v2 is absent:

```sh
export VORRAT_PUBLIC_HOST=inventory.example.com
# First run deliberately trusts no proxy. Configure its exact source below.
export VORRAT_TRUSTED_PROXIES='[]'
docker-compose -p vorrat-review -f deploy/compose.synology.example.yml up -d
docker-compose -p vorrat-review -f deploy/compose.synology.example.yml exec vorrat python -m app.auth_admin bootstrap
```

DSM 7: Control Panel → Login Portal → Advanced → Reverse Proxy → Create
(DSM 6 uses Application Portal → Reverse Proxy). Configure source HTTPS,
hostname inventory.example.com, port 443; destination HTTP, hostname 127.0.0.1,
port 18099. Assign a certificate trusted by browsers/phones for that hostname
under Security → Certificate → Settings. Serve at the root, never a subpath.
Use [Synology's reverse-proxy/custom-header controls](https://kb.synology.com/en-global/DSM/help/DSM/AdminCenter/system_login_portal_advanced).

The upstream request must have exactly these semantics:

```nginx
proxy_set_header Host $http_host;
proxy_set_header X-Forwarded-Proto https;
proxy_set_header X-Forwarded-For $remote_addr;
```

In Custom Header, set X-Forwarded-Proto to https and X-Forwarded-For to
$remote_addr, preserve Host (including a non-default external port), and ensure
DSM overwrites rather than duplicates incoming values. Do not forward a client
supplied Host via X-Forwarded-Host or use $http_x_forwarded_for. If a DSM build
cannot produce this contract, stop and use a separately controlled proxy;
do not loosen application validation. Where available set proxy send/read
timeouts to 600 seconds. Proxy body limits must accommodate legitimate uploads
without exceeding the application limits; there is no web archive transfer.

Make one controlled request to https://inventory.example.com/api/health. It
initially returns 400 for untrusted forwarding. Inspect the corresponding
Uvicorn access-log socket peer (not any forwarded header):

```sh
docker-compose -p vorrat-review -f deploy/compose.synology.example.yml logs --tail=30 vorrat
```

Confirm that address is the controlled NAS proxy, then set ONLY that actual IP:

```sh
export VORRAT_TRUSTED_PROXIES='["ACTUAL_NAS_PROXY_SOURCE_IP/32"]'
docker-compose -p vorrat-review -f deploy/compose.synology.example.yml up -d
```

Use /128 for IPv6. Do not trust a whole Docker bridge, LAN, guessed gateway or
all interfaces. Keep FORWARDED_ALLOW_IPS unset when using this configuration.
For a non-443 source, update PUBLIC_ORIGIN in the example to the exact HTTPS
origin including that port. Do not disable Secure cookies to fix proxy mistakes.

Engine 20.10.3 is old: localhost publishing is NOT a sufficient firewall boundary.
[Docker documents pre-28.0.0 same-L2 localhost-port exposure](https://docs.docker.com/engine/network/port-publishing/).
Restrict the review NAS/backend port at network/firewall level and verify from a
second machine that 18099 is unreachable; account for Docker's forwarding rules.
Do not assume DSM UI firewall rules override Docker DNAT. If isolation cannot be
proved, use an isolated test network or upgrade the engine before proceeding.
This is no public-deployment endorsement for an unsupported legacy engine.

Acceptance on the actual NAS: validate the certificate, HTTPS login/cookie flags,
Origin rejection, two distinct controlled client IP budgets, blocked spoofed
Forwarded headers on direct backend access, token scopes/revocation, photos and
phone camera scanning. No production data was used for local validation here.

## Coordination with issue #3

Revised Issue #3 supersedes the internal archive/staged-restore plan. All backup
and restore routes, archive processing and UI controls are removed. Authentication
and integration-token boundaries remain unchanged. See [external backups and
offline recovery](external-backups.md) for complete `/data` capture while stopped,
isolated integrity validation, mandatory local `revoke-credentials` before network
exposure, legacy archive salvage and rollback. No live database swap is supported.

## Historical Issue #2 validation and limits

Final local regression results (2026-12-08): 323 backend tests and 115 Flutter
tests passed; strict Flutter analysis and complete EN/DE localization checks
passed. Frozen dependency consistency/import checks, production Docker build,
all 34 image/lock dependency comparisons, authenticated smoke tests (including
then-existing backup round-trip, now removed), and the real TLS proxy suite passed. The original
v1.2.0 fixture retained all nine inventory tables and its upload after startup.
Trivy 0.77.0 reported zero HIGH/CRITICAL vulnerabilities under the existing CI
policy (`--ignore-unfixed`). Application version remains 1.2.0. Backend warnings
were the existing Starlette/httpx deprecation and a read-only local pytest-cache
permission warning; neither indicates a failed test.


Local checks use Flutter 3.44.0/Dart 3.12.0, Alpine Python 3.12.16 and Docker
Desktop Engine 29.7.2 on linux/amd64. The test/CI report in the draft PR records
the final commit and hosted run. The real TLS test uses a disposable nginx proxy
and a private one-day test certificate, never installs a host trust anchor and
removes its own network, containers and volume. It verifies source-header
overwriting, strict/Secure/HttpOnly cookies, Host/Origin/CSRF, scopes and revocation.
It is a protocol-contract test, not physical Synology acceptance.

Pillow is a new bounded decoder dependency, so future parser/library CVEs still
need routine locked updates and image scans. Body/decoder limits are finite, not
a complete multi-tenant DoS defense. Native Android/iOS builds, actual DSM/Docker
20.10.3, a real user's volume and camera devices remain unverified. Independent
security review and physical external recovery acceptance must finish before
public access or deployment approval.
