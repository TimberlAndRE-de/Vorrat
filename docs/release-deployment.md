# Release pipeline and staged Synology deployment

For the first real v1.3.0 partial publication and proposed reviewed recovery, see
[GHCR redirect failure and exact recovery procedure](ghcr-v1.3.0-recovery.md).
Do not rerun the immutable old publisher or overwrite existing version tags.

Issue #5 prepares release infrastructure; it does not authorize a release or
deployment. The release candidate is versioned **1.3.0**. Issues #1–#5 and independent
reviews of PRs #9–#13 are integrated into develop. See the [release preparation
record and exact manual GitHub setup](v1.3.0-release-preparation.md) and
[finalized English release notes](release-notes-v1.3.0.md). Their code/CI acceptance did
not establish physical TIMBERHOME acceptance. Product-image redesign (#8) and
v2.0.0 features are outside this work.

## Exact release trigger and approvals

CI runs on PRs targeting develop/main, pushes to develop/main, manual validation,
and the release workflow's reusable call. Every release repeats the **entire**
CI suite at the tag's commit. A prior green branch build does not substitute.

Publishing is triggered only by a GitHub **Release published** event, from this
repository, with `target_commitish: main`, neither draft nor prerelease. It is
not triggered by a tag push, PR, feature-branch push or manual workflow dispatch.
`release_policy.py` independently requires:

- Stable canonical `vMAJOR.MINOR.PATCH`, at least v1.3.0; development v1.2.0 is
  always rejected. No RC/build/architecture suffix is a Git release version.
- Identical versions in backend project, backend lock, Python source and Flutter
  pubspec and Dockerfile default APP_VERSION. The tagged commit must match the checkout and belong to main.
- Repository Actions variables `APPROVED_RELEASE_TAG` and `APPROVED_RELEASE_SHA`
  exactly matching this release's tag and full 40-character commit. Empty values
  block publishing. These are explicit per-release operator approval, not secrets.
- A publish job depending on successful approval **and all reusable CI jobs**,
  followed by the `ghcr-release` environment gate. The policy is repeated inside
  that job before any registry operation.

Before the separately approved first release, a repository administrator must:

1. Protect main with PR review and required CI; restrict creation/update/deletion
   of `v*` Git tags to release operators. Keep feature/develop commits untagged.
2. Retain the owner's explicitly approved `ghcr-release` configuration: required
   reviewer `TimberlAndRE-de`, Prevent self-review **disabled**, administrator
   bypass **disabled**. Independent technical code review is separate from the
   owner's manual deployment approval; no second human deployment reviewer is
   required. Retain tag deployment rules for approved `v*` releases; do not
   exclude tag runs by selecting only main. The exact Branch main deployment
   rule for recovery requires separate owner authorization before dispatch.
   A workflow's environment name alone does not configure these controls, and
   this documentation correction changes no repository settings.
3. Keep approval variables empty until a specific release commit is approved.
   Only trusted administrators may change them. They are checked again after the
   environment wait, so withdrawing approval blocks a delayed publication.
4. Configure GHCR package access as below. No settings are changed by this PR.

The release/v1.3.0 PR prepares the version bump and notes, but performs none of
the merge, tag, Release, package publication or deployment actions. After its
independent approval, use the actual approved **main** commit for the tag/SHA
variables, not an assumed pre-merge branch SHA. Follow the exact manual steps in
v1.3.0-release-preparation.md. Physical runtime/security acceptance remains a gate;
only physical Dockhand/Restic/Garage integration and restore acceptance are
owner-deferred to v2.0.0. Deferred items remain unchecked, and all recovery
procedures/tests and credential-revocation guarantees remain in force. Issue #5
stays open until the approved release and runtime/security acceptance are complete.

## Build once, validate, publish the same image

`build_verified_image.sh` uses a modern CI builder, linux/amd64, Docker export,
gzip, `oci-mediatypes=false`, and disabled embedded provenance/SBOM indexes for
the old-engine target. It records source commit time via SOURCE_DATE_EPOCH.
Flutter/uv/Alpine bases, the CI BuildKit daemon and Actions are digest/SHA pinned; application dependency
sets are locked. Alpine's security `apk upgrade` intentionally consumes current
patched distribution packages: this is **not** a bit-for-bit reproducibility
claim. One release builds once and promotes that verified artifact, never rebuilds
in the write job. Future dependency/base updates require CI and review.

OCI labels record source, version, revision and MIT license; LICENSE is preserved
inside the image. `verified-image.json` identifies the image config digest,
platform, version and revision. The Docker archive has a separate SHA-256 file.
The loaded artifact undergoes dependency consistency, Trivy HIGH/CRITICAL with
the existing ignore-unfixed policy, healthcheck, authenticated smoke tests, legacy
data persistence, complete external recovery and real HTTPS proxy security tests.
Backend/frontend regressions, strict Flutter analysis/localization and release
policy/Actionlint/Compose checks also remain mandatory.

An isolated **local** registry test verifies actual Skopeo transport, Docker v2
schema2 manifests, ordinary gzip layer media types, identical tested config and
three identical manifest digests, including rejection of an existing version tag.
It does not contact GHCR or establish NAS acceptance. The archive is uploaded as
`verified-release-image` only after successful image checks. The publish job
downloads this same run's artifact and verifies checksum, config, labels, version
and source revision before authentication/push.

## GHCR names, immutability and permissions

Registry path: **ghcr.io/timberlandre-de/vorrat**. For the intended first release:

| Tag | Meaning |
| --- | --- |
| `v1.3.0-amd64` | First immutable version artifact, linux/amd64 |
| `v1.3.0` | Same exact manifest digest |
| `latest` | Same digest, promoted last after version verification |

Future stable versions follow the same naming. No development/branch/PR tags are
published. The workflow never overwrites either versioned tag, even on a rerun
with identical input. Registry absence must be an explicit authenticated 404;
permission errors, rate limits and transport errors fail closed. All releases
share a concurrency group with cancellation disabled. Only this workflow should
have package write access; revoke competing robot writers and disallow manual
version-tag replacement operationally. GHCR tags are technically mutable to
administrators: the pipeline's immutability policy is not a registry-enforced
write-once guarantee against an administrator or a competing external writer.

Skopeo uploads the tested archive as Docker schema2/gzip, verifies its config
digest/labels, then copies by the registry manifest digest with preserve-digests.
All three raw tag manifests must be identical. A monotonic-version check prevents
an older release replacing latest. `published-digests.json` and the job summary
record tags, registry manifest digest, config digest, revision and archive hash.
Copy that record into durable approved release records/notes; Actions artifacts
are retained 90 days, verified image archives seven days. Deploy by digest, not
latest. Tags across a registry are not an atomic transaction: if a partial publish
fails, latest is not intentionally promoted until version checks succeed. Inspect
the actual registry state; a timeout can leave an uncertain completed write.
Never delete/overwrite version tags just to retry. Investigate independently and
use a newly approved patch version when an immutable artifact already exists.

Only the publish job receives `contents: read` and `packages: write`; all validation
uses read-only contents. Authentication is its short-lived GITHUB_TOKEN; no PAT
or stored registry secret is needed for publishing. Checkout does not persist
credentials in release jobs. Credentials go through stdin/private temporary auth
files and are removed after the process; registry metadata requests reject
redirects. No production service receives the GitHub token or Docker socket.

Link the GHCR package to TimberlAndRE-de/Vorrat and grant that repository Actions
write access. Existing packages may need an explicit Actions-access grant.
Initial package visibility may be private even for a public repository: the
owner must deliberately set it public for anonymous pulls, or provision a
separate least-privilege read:packages credential in Dockhand for private pulls.
Do not put pull credentials in Compose environment or commit them. Verify package
access, visibility and the first actual GHCR publish in the separately approved
release step; this PR does not publish to test those settings. See
[GitHub package workflow permissions](https://docs.github.com/en/packages/managing-github-packages-using-github-actions-workflows/publishing-and-installing-a-package-with-github-actions).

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
