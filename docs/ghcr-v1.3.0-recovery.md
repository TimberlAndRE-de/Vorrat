# v1.3.0 partial GHCR publication: investigation and proposed recovery

> Historical v1.3.0 record. The active process is now documented in
> [release-deployment.md](release-deployment.md); the former release and recovery
> workflows are retired. Preserve this evidence; do not use its approval steps
> for new releases.


For the subsequent read-only GitHub artifact preflight failure, see the
[API header investigation and correction](github-artifact-preflight.md).

This is a read-only investigation and a proposed, separately reviewed recovery.
No image/tag was deleted, overwritten or promoted; no recovery job was dispatched.
Application version remains 1.3.0. Issue #5 stays open. No TIMBERHOME access,
visibility/protection change or deployment is part of this fix.

## Root cause and observed package state

Original [release run 48148496418](https://github.com/TimberlAndRE-de/Vorrat/actions/runs/48148496418),
attempt 1, ran the approved immutable release commit
`8a28f98224b6e0d86ea7f3dca372d840cbfde059`. Approval and all reusable CI jobs passed;
publish job 147771566871 transferred the base image and its manifest successfully.
It then failed while reading the config blob because `NoRedirect` rejected a
legitimate storage redirect. The log shows 302 handling; a read-only live probe
also observed 307 to `pkg-containers.githubusercontent.com`. Both are valid blob
delivery patterns under the [Distribution API](https://distribution.github.io/distribution/spec/api/).

Anonymous read-only manifest/blob requests and the package's tags listing confirmed
the following state on 2026-12-08 (tags listing at 20:32:35 UTC):

| Tag | State | Manifest SHA-256 | Configuration SHA-256 |
| --- | --- | --- | --- |
| v1.3.0-amd64 | Present | `215938cb9b6c4eaad7d9525ca5660055ecfaa1aa6b0eb2ef3ec0daef1f9bd867` | `ef3e269ee0c6604f5f0f320b6a76720984c1a2a5d7f66677aa7186d46b0dd7eb` |
| v1.3.0 | Absent, authenticated manifest request returned 404 | — | — |
| latest | Absent, authenticated manifest request returned 404 | — | — |

All digests above use the `sha256:` prefix. The tags listing contained only
v1.3.0-amd64. Anonymous pulls work; package settings/visibility were not changed.
This is a dated observation: recovery rechecks the live state, never assumes it.

The existing manifest is single-platform Docker distribution schema2 with ten
ordinary gzip layers. Its configuration is linux/amd64, version 1.3.0, source
https://github.com/TimberlAndRE-de/Vorrat, revision 8a28f98224b6e0d86ea7f3dca372d840cbfde059
and MIT license metadata.

Original GitHub artifact `verified-release-image`, ID **16209702690**, was still
available and unexpired during investigation. The original ZIP was downloaded
through the authenticated connector and its bytes matched GitHub's artifact digest:

- Artifact ZIP SHA-256: `164a3ae4fd206dabbd804c276720716bc8e1a95b94ae782d040b3c4330260706`.
- Original `verified-image.tar` SHA-256: `e67b26dfc81b909f7f389ed3045839defc909a79768b1e89515b0e5211c6292c`.
- Original config SHA-256: `ef3e269ee0c6604f5f0f320b6a76720984c1a2a5d7f66677aa7186d46b0dd7eb`.

The checksum file, image metadata and archive configuration all matched those
pins. **All ten remote blobs were downloaded read-only**, their compressed
SHA-256 digests verified, decompressed without extracting files, and compared to
both the original archive's uncompressed layer content and config rootfs diff IDs.
All matched. Thus this is a verified partial publication, not evidence that the
failed run published nothing. Signed storage URLs and credentials are not recorded.

## Redirect/security fix

`registry_blobs.py` handles blob GETs separately from authentication and manifest
operations. Authentication and unexpected registry-operation redirects still fail
closed. Each blob redirect is followed with a freshly constructed header set:
**no Authorization, Cookie, Proxy-Authorization or Referer**, even on a same-origin
redirect. Response Set-Cookie is ignored; there is no cookie jar. Environment
proxies are not inherited. Registry credentials are sent only to the initial
explicit registry URL; no challenge from another host causes reauthentication.

Only HTTPS, certificate/hostname verification and port 443 are accepted. URL
credentials, fragments, controls, backslashes, IP literals and non-public DNS
results are rejected. All resolved addresses must be public, with mapped/
transition IPv6 rejected. The selected validated IP is pinned for the TCP
connection while original Host and TLS SNI/name verification are retained, closing
a validation/connect DNS-rebinding window. The production resolver has no
environment switch allowing private test destinations.

Downloads use finite redirect hops (five), loop detection, DNS/socket/read
timeouts, a streaming deadline and size caps. Configuration/metadata is capped at
2 MiB; recovery layers at 256 MiB compressed and 512 MiB expanded per layer,
with a compressed aggregate cap. Hashes are verified before configurations are
parsed or layers decompressed. TLS verification cannot be disabled. Exceptions
and Skopeo diagnostics are sanitized so they cannot print signed URLs or secrets.
The ordinary publisher retains version-tag absence checks, same-image/config
verification, schema2/gzip policy, latest monotonicity and protected approval gates.

## Why rerunning the old workflow is not recovery

Protected Git tag **v1.3.0 remains at 8a28f98224b6e0d86ea7f3dca372d840cbfde059**.
Do not move, delete or recreate it. The original release workflow checks out that
immutable source; merging this fix into main does not change its old publisher.
Moreover its normal immutable-tag guard now sees v1.3.0-amd64 and refuses a repeat
publication. Do not remove the tag/image or bypass that guard to make a rerun work.

## Proposed one-release recovery procedure — NOT executed

Recovery is technically supportable because the original artifact and all remote
contents matched. The new `recover-v1.3.0.yml` is manual-only and runs reviewed
**main** code against the original image, not release-tag code and not a rebuilt
image. The standard fix-PR CI builds a new test image for regressions; that image
can never substitute for the recovery artifact.

After independent review, a **separate owner decision** would authorize:

1. Merge the reviewed fix into main through the normal protected PR process and
   wait for complete main CI. Record that actual main commit. No merge is performed
   by this task, and a pre-merge branch SHA must not be assumed to be the final SHA.
2. Verify there are no competing release jobs or external package writers. The
   recovery and ordinary publisher share `ghcr-stable-release` concurrency, but
   GHCR has no compare-and-swap protection against an administrator/other writer.
   If exclusive control cannot be established, stop; do not claim atomic safety.
3. Keep the existing protected tag and release approval unchanged:
   `APPROVED_RELEASE_TAG=v1.3.0`,
   `APPROVED_RELEASE_SHA=8a28f98224b6e0d86ea7f3dca372d840cbfde059`.
   Explicitly add repository variables:
   `APPROVED_RECOVERY_RUN_ID=48148496418` and
   `APPROVED_RECOVERY_WORKFLOW_SHA=<exact independently approved MAIN fix commit>`.
   These pins are checked again by both jobs; no arbitrary release/run/artifact
   input exists. Do not set these variables during review.
4. Preserve the owner's explicitly approved `ghcr-release` configuration:
   required reviewer **TimberlAndRE-de**, **Prevent self-review disabled**, and
   **administrator bypass disabled**. The owner's manual GitHub deployment
   approval is separate from the independent technical code review required
   before operational approval; a second human reviewer is not required by this
   deployment procedure. Disabling self-review prevention does not bypass the
   required manual approval. The environment may allow only `v*` tags. This
   workflow dispatch runs on **main**, so the owner must separately authorize
   an exact **Branch main** deployment rule before any recovery dispatch,
   retaining existing tag rules and the owner approval gate. Do not allow
   arbitrary branches.
   No environment/protection changes are performed by this task; if this
   prerequisite is not separately authorized, do not trigger recovery.
5. From the owner's `TimberlAndRE-de` account, dispatch **Reviewed v1.3.0 alias recovery** on main and type exactly
   `recover-v1.3.0-from-48148496418`. This is a new invocation from main, not a
   rerun of run 48148496418. The exact workflow ref, initiating actor and rerun
   actor are also checked; other accounts cannot initiate/retrigger recovery.
   Do not dispatch it based merely on this proposal.
6. The read-only job verifies repository/main/code approval and unchanged tag,
   original run ID/path/attempt/source, successful original approval/backend/
   frontend/docker jobs and failed publish, published stable Release metadata,
   unexpired artifact ID/name/source/digest, ZIP/archive/checksum/config pins,
   every remote compressed and uncompressed layer, and current aliases. Missing,
   expired, replaced or unavailable original artifacts fail closed. No registry
   write permission exists in this job.
   Its `v1.3.0-recovery-preflight` artifact records the pinned source/ZIP/archive/
   config/manifest, reviewed workflow revision, layer count and missing aliases
   for inspection before the protected write approval.
7. After the separate independent technical code review, the owner
   **TimberlAndRE-de** inspects the run/preflight report and explicitly approves
   the protected environment as its required reviewer. This manual deployment
   approval may be performed by the same owner who initiated the run because
   Prevent self-review is disabled; administrator bypass remains disabled.
   The write job downloads the original artifact **again**, repeats
   every verification against live state and the approval variables, then promotes
   the verified existing base by **manifest digest**. Since every blob already
   exists in the same package, it PUTs only the identical pinned manifest bytes
   to the two allowed alias paths. Authenticated writes reject all redirects;
   recovery uses no Skopeo/blob-copy/config-upload path. It never uploads/replaces
   v1.3.0-amd64 and never rebuilds. Existing matching version aliases are skipped;
   an existing mismatching v1.3.0 aborts before writes. Only missing v1.3.0 is
   created. Latest is processed last, skipped if already identical and rejected
   if it represents the same version with different contents or any newer version.
   An older latest can advance only after its config digest/version is verified.
8. Re-read all three aliases and retain `v1.3.0-recovery-record`. Verify they all
   resolve to manifest `sha256:215938cb9b6c4eaad7d9525ca5660055ecfaa1aa6b0eb2ef3ec0daef1f9bd867`
   and the original config. Clear the recovery variables after completion or
   cancellation. Preserve digest records durably; artifact retention is finite.

Only the recovery write job gets packages:write; both use contents/actions read,
and the preflight gets packages:read. Authentication is short-lived GITHUB_TOKEN
without persistent registry login files. No PAT, package-visibility change, tag rewrite or
TIMBERHOME access is needed. Idempotent matching-alias handling supports a later
explicitly approved retry if interrupted between alias creation and latest;
it is not an automatic retry. A registry timeout can leave an uncertain completed
write, so inspect state before retrying. External writers remain an operational
race limitation, as with the original pipeline.

## Alternative: separately approved v1.3.1

If the original artifact expires/disappears, any pinned digest/content/provenance
differs, the base image is absent, exclusive publishing cannot be assured, or
the owner does not approve the recovery prerequisites, stop this recovery.
Propose a normal **v1.3.1** release from the reviewed fixed main code instead:
a separately reviewed version bump, fresh full CI/artifact, new protected tag,
new explicit tag/SHA approval and protected environment review. Leave v1.3.0 and
its partial image untouched. This costs a new version and leaves the old release
partial, but avoids reconstructing or silently replacing an approved artifact.
No v1.3.1 bump/tag/publication is performed here. Both choices require owner
approval **before** any publishing action; successful investigation is not consent.

## Validation and remaining prerequisites

Unit regressions cover credential-free same/cross-origin HTTPS redirects, unsafe
destinations/downgrades/private DNS, IP pinning, loops/hops/timeouts/size/digest
failures, strict authentication/manifest handling, sanitized errors, original
artifact/run/approval pins, expired/missing artifacts, complete layer comparison,
partial publication, matching/mismatching aliases and latest downgrade prevention.
The local registry integration now exercises real TLS with two distinct test
origins and a storage redirect/Set-Cookie response, asserts no credentials or
cookies arrive at storage, and retains schema2/gzip/same-digest/no-overwrite tests.
Only that isolated fixture substitutes private Docker DNS and trusts its own
temporary certificate; production public-DNS/TLS checks remain enabled.

All existing backend/frontend, strict analysis/localization, Docker dependency/
Trivy/health/smoke, migration, external recovery and HTTPS proxy checks remain.
Local validation on 2026-12-08 passed: 329 backend tests, 117 frontend tests and
59 release/redirect/recovery policy tests; strict Flutter analysis/localization,
Actionlint, Docker build/health/dependency checks (all 34 locked packages),
Trivy 0.77.0 (zero HIGH/CRITICAL under the unchanged ignore-unfixed policy),
authenticated image/CSV smoke, legacy migration, external recovery and real HTTPS
proxy security. The extended local registry's real TLS redirect and no-credential
assertions passed. All ten actual public GHCR blobs matched the original artifact
in read-only verification. Existing local pytest-cache/Starlette and Docker
URL-name lint warnings remain. Exact fix commit and hosted CI are recorded in
the draft PR.
The actual recovery write job/environment/artifact transfer is intentionally not
triggered. GitHub permissions, current artifact retention and the exact-main
environment rule must be checked again after approval. Physical runtime/security
acceptance remains pending; the owner's prior physical centralized-backup
deferral remains unchanged. Issue #5 stays open through approved release and
physical runtime/security acceptance. This investigation changes neither status.
