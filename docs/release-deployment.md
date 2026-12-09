# Verified release pipeline and staged Synology deployment

Issue #17 replaces the release-published/approval-variable workflow with a
protected-main version workflow. The implementation PR keeps **1.3.0** unchanged;
the reviewed version bump to **1.3.1** is a separate release preparation. No
publication or deployment is authorized by this implementation PR.

## Authorization and events

The owner's reviewed merge into protected **main** is release authorization.
The single `ci.yml` workflow runs backend, frontend and Docker validation on
PRs to main/develop, pushes to main/develop, and manual dispatch. Only a **main
push with a strictly increased stable application version** can publish. Manual
dispatch is always build-only; it has no publishing input. PRs, develop, tags,
GitHub Releases and workflow-run events cannot publish. No Git tag or GitHub
Release is a prerequisite. Documentation-only and unchanged-version merges
perform validation but skip registry authentication and publication entirely.

`release_policy.py` compares all five version sources at the push event's
`before` commit and checkout. Backend project/lock, Python source, Flutter
pubspec and Dockerfile default must agree and use canonical MAJOR.MINOR.PATCH.
The source must equal the push `after`/GITHUB_SHA and belong to main; the previous
commit must be an ancestor. Missing history, forced pushes, mismatches and
version decreases fail closed. Versions through **1.3.0** can never be published
by this pipeline. The write job repeats this source/version check.

Keep main protected: owner-reviewed PRs, required successful backend/frontend/
Docker CI, no force-push/deletion or direct unreviewed changes. Keep existing Git
tag protection. These are owner-maintained repository controls; code cannot
prove that a push was reviewed if an administrator bypasses protection. CI does
not change those settings. Independent review remains required for this PR.

## Build once, validate, publish the same image

`build_verified_image.sh` builds one linux/amd64 Docker archive with schema2/gzip,
`oci-mediatypes=false`, and embedded provenance/SBOM indexes disabled for Engine
20.10.3 compatibility. SOURCE_DATE_EPOCH records commit time. Existing pinned
Actions, SDKs, base images and BuildKit daemon are retained; dependencies remain
locked. Alpine security upgrades intentionally consume current distribution
patches, so this is not a bit-for-bit reproducibility claim.

The exact archive is loaded and tested for dependency consistency, Trivy
HIGH/CRITICAL under the existing ignore-unfixed policy, health, authenticated
inventory smoke, existing data persistence, cold external backup/recovery and
real HTTPS proxy/token security. Backend/frontend regression tests, strict Flutter
analysis, localization, release policy, Actionlint and Compose validation remain.
The Docker job uploads `verified-release-image` only for a new main version and
only after its checks succeed. Publishing depends on **all three successful jobs**.
The publisher downloads that same run's artifact once; no rebuild or cross-run
artifact selection occurs. It verifies archive SHA-256, config digest, source,
revision, version, architecture and MIT labels before registry authentication.

## GHCR names, immutable versions and latest

For a new stable X.Y.Z, publish:

| Tag | Contract |
| --- | --- |
| `vX.Y.Z-amd64` | Upload of the exact verified archive, immutable |
| `vX.Y.Z` | Same raw manifest bytes, immutable |
| `latest` | Same manifest bytes, promoted last |

Only `publish` receives `packages: write`; all validation has `contents: read`.
The short-lived GITHUB_TOKEN is passed through stdin/private temporary auth files,
never command-line passwords. Checkout credentials are not persisted by release
jobs. A job-level `ghcr-stable-release` concurrency group serializes publishers
without cancelling a running publication. No PR job receives package write access.

Before uploading, **both versioned tags must be absent**, even if an existing
manifest would match. An authenticated 404 with explicit MANIFEST_UNKNOWN or
NAME_UNKNOWN is absence; authentication, throttling, malformed responses, DNS,
TLS and network errors are failures. Latest's config is digest-verified and its
source/platform/labels checked; its stable numeric version must be older. Repeat
checks near writes detect observed concurrent changes. Every v1.3.0 image and
Git tag is left untouched.

Skopeo uploads the checksum-verified archive as Docker schema2/gzip and reports
its manifest digest. The registry manifest must hash to that digest, reference
the tested config, and use only ordinary gzip layers. The downloaded config must
hash to the tested digest and match source/revision/version. Skopeo's content-
addressed upload checks blob digests; the identical config binds the ordered
uncompressed rootfs diff IDs. Unlike v1.3.0 recovery of an uncertain existing
image, this new upload does not require full remote layer re-downloads. Aliases
are direct same-package PUTs of those verified manifest bytes, with no registry
copy or layer download. Both versioned aliases are read back before latest; all
three are compared again afterwards.

Authentication/manifest/write redirects remain rejected. Blob reads retain
HTTPS certificate/hostname verification, port 443, public DNS validation and
connection IP pinning, credential-free redirects, bounded sizes/time/hops and
SHA-256 verification. Signed URLs and credentials are never logged. The prior
GitHub ZIP request profile remains covered by regression tests but is not used
in the new release path, which uses the pinned official artifact action once.

## Failure and receipts

A small `published-digests.json` receipt records version, source revision,
platform, archive/config/manifest digests, tags and completion status. It is
checkpointed before writes and retained for **90 days**, including partial
failure (verified archives: seven days). Copy successful receipts into durable
operator release records; Actions retention is finite. The job summary records
the successful digest. Deploy by digest, never by floating latest.

Registry tags are not transactional. A timeout may leave a completed upload or
alias write. A partial failure records its phase, stops further promotion and
fails the job. A rerun encounters the existing versioned tag and fails closed;
there is **no automatic repair, deletion, overwrite or one-off recovery engine**.
Read the receipt and registry state independently. If a version is partially
published, leave it untouched and prepare a reviewed higher patch version.
Completed versions also refuse repeat publication. If latest's own write fails,
its outcome may be uncertain; inspect read-only before planning the next release.

GHCR has no conditional immutable-tag transaction: serialization covers this
workflow, not external writers or administrators. Restrict package writers to
this repository and authorized operators; do not run competing publishers.
Race detection is best effort, not registry-enforced write-once protection.

The package must remain linked to TimberlAndRE-de/Vorrat with repository Actions
write access. The owner chooses public visibility for anonymous pulls or provides
a separate least-privilege read:packages credential to Dockhand for private pulls.
Never put pull credentials in Compose or application environment. This PR changes
no package settings and does not publish to test access.

## Owner-controlled cleanup after acceptance

The active workflow no longer reads release approval variables or names an
environment. After independently accepting the new process, the owner may remove:

- `APPROVED_RELEASE_TAG`
- `APPROVED_RELEASE_SHA`
- `APPROVED_RECOVERY_RUN_ID`
- `APPROVED_RECOVERY_WORKFLOW_SHA`
- The obsolete `ghcr-release` environment and its obsolete deployment rules.

Do not remove main/Git-tag protections, required CI, package access restrictions
or runtime security controls. No repository settings are changed by this PR.
Old workflow/script/test snapshots are non-executable `.txt` historical records
under [history/v1.3.0-pipeline](history/v1.3.0-pipeline/README.md).
The [v1.3.0 release preparation](v1.3.0-release-preparation.md),
[GHCR recovery](ghcr-v1.3.0-recovery.md) and
[artifact preflight investigation](github-artifact-preflight.md) are historical,
not current approval instructions. Issue #5 remains open until its outstanding
runtime/security acceptance is complete.

## Proposed v1.3.1 procedure (not executed)

1. Independently review and merge Issue #17 into develop; wait for green CI.
2. In a separate reviewed release preparation, bump all five version sources to
   1.3.1, update uv.lock consistently, and finalize English technical release notes.
3. Open and review a release PR to protected main. Verify unchanged data/security
   behavior and complete backend/frontend/Docker validation. This implementation
   PR alone stays at 1.3.0 and cannot republish the existing release.
4. After explicit owner approval, merge that release PR. Its main push runs full
   CI, builds once and automatically publishes the tested archive if checks pass.
   No approval variables, environment approval, Git tag or Release are required.
5. Inspect the successful receipt and all three tag digests read-only; retain the
   receipt outside Actions. Any Git tag/Release documentation is optional and a
   separately authorized operation, never a publishing prerequisite.
6. Perform separately approved physical runtime/security acceptance before any
   production deployment. Physical Dockhand/Restic/Garage backup/restore acceptance
   stays deferred to **v2.0.0**, unchecked, and no backup automation is introduced.

## Docker Engine 20.10.3 contract

The release is a single linux/amd64 Docker distribution schema2 manifest, Docker
config metadata and ordinary gzip layers, not a multi-platform OCI/attestation
index or zstd layers. Those formats are machine-checked after registry transport.
OCI *labels* are ordinary image config labels and do not require OCI manifest
support. The NAS performs only pull/run; it needs no BuildKit or local build.
The modern builder/exporter/Skopeo run in CI, not on TIMBERHOME.

The runtime remains a standalone Alpine/Python container, port 8099 and `/data`,
without Home Assistant. The production example uses legacy Compose schema 2.4,
external named volumes, a Python stdlib HTTP healthcheck and restart "no".
Actual Docker 20.10.3, DSM kernel/libseccomp, image pull/start/health and Dockhand
Compose support must be tested physically; modern Docker/local registry tests
do not prove this. Never add privileged/seccomp-unconfined as a compatibility fix.
See [Docker exporter documentation](https://docs.docker.com/build/exporters/oci-docker/).

## Staged migration: inspect and preserve the real volume

All commands below are an operator plan, **not executed against TIMBERHOME**.
Do not start a new stack until the mount mapping is known. The upstream Compose
key `vorrat-data` may map to `PROJECT_vorrat-data` or another actual name.

1. In Dockhand, identify the exact running upstream v1.2.0 container. Record its
   image ID/digest, stack/Git configuration, project name, env, port bindings,
   UID/GID and complete mounts. Example read-only inspection:

   ```sh
   docker inspect ORIGINAL_CONTAINER --format '{{json .Mounts}}'
   docker inspect ORIGINAL_CONTAINER --format '{{.Image}} {{json .HostConfig.PortBindings}}'
   docker volume inspect VERIFIED_ACTUAL_VOLUME
   ```

   For `/data`, verify Type=volume, actual Name, Source and Destination, and
   confirm vorrat.db and original uploads exist. A bind mount needs an explicitly
   reviewed bind mapping instead of this named-volume example. Never guess a
   project prefix; do not dump secret-bearing configuration into public logs.
2. Record recovery instructions and preserve the original image locally plus
   registry digest/archive availability. Disable competing stack redeploy/watchdog
   actions and other writers. Cleanly stop the old app; require completed shutdown
   and exit zero. Follow the short local capture procedure in external-backups.md.
   Verify the complete safety copy before proceeding. Preserve the pre-migration
   original volume or an untouched verified copy for rollback.
3. Create a **separate** candidate volume from the safety capture; never test on
   the original. Verify both volume names and hashes/permissions. Pull the approved
   GHCR digest on an isolated network; inspect architecture/config and compare
   the release digest. Do not expose a test candidate on the public hostname.
4. Start candidate with no published ports/`--network none` first, preserving
   DATABASE_URL, UPLOADS_DIR and AUTH_DATABASE_URL. Existing forward migrations
   run at startup. Verify original tables, relationships, settings, shopping/history,
   stock, barcodes and image bytes against the recorded copy; no ownership of
   inventory is assigned to individual accounts.
5. Authentication creates a separate `/data/auth.db`. A true pre-auth volume has
   no users: bootstrap locally with `docker exec -it CANDIDATE python -m
   app.auth_admin bootstrap`. There are no defaults or public setup endpoints.
   If identity already exists, preserve accounts and perform offline
   `revoke-credentials` before any network exposure; see external recovery docs.
6. Only after isolated checks, prepare a restricted proxy/network acceptance
   installation. Block public traffic while validating the actual DSM contract
   below. Keep the old app stopped; never mount the same volume into two writers.

For a separately approved final image-based Dockhand stack, use
`deploy/compose.production.example.yml` with explicit values:

```sh
export VORRAT_IMAGE='ghcr.io/timberlandre-de/vorrat@sha256:APPROVED_MANIFEST_DIGEST'
export VORRAT_EXISTING_VOLUME='VERIFIED_ACTUAL_VOLUME_NAME'
export VORRAT_PUBLIC_HOST='vorrat.timberserver.synology.me'
export VORRAT_TRUSTED_PROXIES='["VERIFIED_PROXY_IP/32"]'
docker-compose -f deploy/compose.production.example.yml config
# Review rendered config and docker volume inspect BEFORE any up/create command.
```

Placeholders deliberately fail until replaced. `existing-data` is a Compose key;
`external: true` and explicit `name` refer to the verified pre-existing volume.
Compose must fail for a missing volume rather than create an empty replacement.
For candidate testing use the **candidate copy's** name, never the original name.
The final selected migration volume can be a verified copy, retaining the original
untouched; record that deliberate mapping. Do not run `down -v`, `volume prune`,
or remove/recreate the old stack with volume deletion enabled. Remove `build`
when switching from Git to image stack. Do not set restart always.

## Actual DSM proxy and network validation

Use the exact HTTPS origin https://vorrat.timberserver.synology.me, source 443,
valid certificate, root path and destination HTTP 127.0.0.1:8099. The example
publishes only loopback, but that is not sufficient network isolation on this
old Engine. [Docker documents pre-28 same-L2 localhost exposure](https://docs.docker.com/engine/network/port-publishing/).
Enforce and test network/firewall isolation accounting for Docker DNAT, from
separate LAN/L2 and untrusted clients. A 401/400 from a reachable backend is not
proof it is network-isolated. Do not expose publicly until those tests pass.

DSM must preserve actual Host and overwrite (not append/duplicate) forwarded
metadata: X-Forwarded-Proto=https and X-Forwarded-For=$remote_addr. Never trust
incoming client values, X-Forwarded-Host, an entire bridge/LAN or wildcard ranges.
Start the restricted probe with `TRUSTED_PROXY_IPS=[]`, observe the actual socket
peer in Uvicorn logs from a controlled request, verify it is the NAS proxy, then
configure that exact IP (/32 or /128). Do not guess its Docker gateway address.
Keep Uvicorn --no-proxy-headers and AUTH_COOKIE_SECURE=true. See secure-api.md for
the full DSM header setup and failure behavior. Actual GUI/header behavior and
available hooks are not assumed. If DSM cannot satisfy the contract, stop.

Validate two distinct real clients and spoofed header attempts: IP throttling
must follow the authoritative clients, not the NAS for all traffic or an injected
leftmost header. Test Host rejection, hostile Origin/CORS and CSRF, secure cookies,
logout/revocation, admin/member boundaries, phone camera/barcodes, image uploads,
CSV import/export and scoped n8n tokens before public access is considered.

## Rollback and operational acceptance

Stop and keep the candidate unexposed on any failed integrity/migration/data/image
comparison, missing account, proxy/IP-budget failure, direct-port reachability,
broken security check, platform incompatibility or failed recovery drill. Retain
logs without credentials. Never start the upstream image against the candidate's
potentially migrated volume. Restart the recorded old image only against its
untouched old volume or a fresh verified pre-migration copy, on its prior private
network. Restored identities require offline session/token revocation; do not
silently revive old credentials during rollback. Revert Dockhand image/mount/proxy
mapping deliberately and verify data/health. Freeze old and failed copies until
the incident is resolved. No automated rollback swaps live SQLite files.

Use [production-acceptance.md](production-acceptance.md) as the recorded physical
sign-off, and [external-backups.md](external-backups.md) for two-stage nightly
capture/upload and offline recovery. A code/CI review and a green simulated proxy
are not production authorization. No production data was accessed in this work.

## Historical Issue #5 implementation validation record

On 2026-12-08: 329 backend tests, 117 frontend tests and 27 dedicated release/
Compose policy tests passed. Strict Flutter analysis/localization, Actionlint,
production Compose rendering, Docker archive metadata/config checks, all 34
locked image dependency comparisons, authenticated inventory/media/CSV smoke,
real HTTPS proxy/token security, actual Docker healthcheck, legacy v1.2.0 fixture
migration and external recovery (including resumed live writes with an unchanged
capture) passed. Local registry schema2/gzip conversion and identical-digest
promotion/overwrite rejection passed. Trivy 0.77.0 reported no HIGH/CRITICAL
findings under the unchanged ignore-unfixed policy. Local Docker Desktop is
29.7.2/linux/amd64, not the physical target. Existing Starlette/httpx and local
read-only pytest-cache warnings remain; Docker retains its existing database-URL
name lint warning. Exact reviewed commit and hosted Actions are recorded in the PR.

Actual GHCR write/visibility/permission behavior, protected-environment settings,
production mounts, DSM/20.10.3/native devices and real Dockhand/Restic/Garage
acceptance are deliberately not exercised. No release tag/image publication or
production operation was performed. At that historical implementation stage,
application version remained 1.2.0; the current release candidate is 1.3.0.
