# Issue #17: simplified verified publishing

## Starting point and reference

The existing branch `feature/17-simplified-release-pipeline` started at synchronized
develop **b1114df7c586bbc030a48b554e35378aa45374dd**, the reviewed merge of PR #18.
It contains released v1.3.0 and all reviewed GHCR/recovery fixes from main through
**bab6d2e75a3ff018158b0a86e50650af494116d2**. No alternate feature branch was created.

The actual GamesCollector main implementation was inspected at
**677f65a8d7d12d63faf89a0cfec1481399095058**:
`.github/workflows/ghcr-images.yml`, `.github/scripts/publish-images.mjs`,
`check-release-version.mjs`, `image-artifact.mjs`, and its release-version/image
tests. Adopted principles are protected-main authorization, build-only manual
validation, verified local image identity, immutable tags, serialized publishing,
and a compact digest receipt. Vorrat keeps one image, existing Python tooling and
all mandatory CI; it does not adopt GamesCollector's multi-image/privacy policies,
release-target file, architecture matrix or elaborate latest-recovery machinery.
Vorrat additionally restricts publication to a new stable main version and keeps
package write permission solely in the publishing job.

## Previous and new behavior

Previously a published GitHub Release triggered reusable CI, per-tag/per-commit
approval variables and a protected environment; an interrupted first release
needed a separately approved one-off artifact recovery workflow.

Now the existing CI workflow validates every supported event. It compares all
five version sources with the previous main commit. A strictly increased stable
version on a normal main push can publish only after backend, frontend and Docker
jobs succeed. All other events and unchanged versions are build-only. The owner-
reviewed merge through protected main is release authorization. Git tags, GitHub
Releases, manual approval variables and an extra environment gate are absent
from the active path. The current implementation remains **1.3.0**, so merging
the implementation itself cannot republish the release.

One tested archive is downloaded once. Its checksum, config, labels, source and
revision are checked before authentication. A new architecture tag is uploaded
once; the returned digest, registry manifest and config are verified before
identical manifest bytes are PUT as the version alias and finally latest. Full
registry layer downloads are unnecessary for a new digest-verified upload.
Existing, conflicting or partially published versioned tags fail closed. There
is no automatic recovery or overwriting, including a matching rerun.

## Changed and retired components

- `ci.yml`: main version decision, successful-job dependency and isolated
  serialized publishing job; all existing validation remains.
- `release_policy.py`: previous-main/current version and source checks, replacing
  release-event/approval-variable policy.
- `publish_verified_image.py`: one upload, digest/config verification, direct
  identical-manifest aliases, monotonic latest and compact success/failure receipt.
- `build_verified_image.sh`: remove the obsolete reusable-release input.
- `registry_smoke_test.py`: exercise the shared publisher against a disposable
  registry with real partial writes and two-origin HTTPS blob delivery.
- Release, registry/blob and artifact regression tests: retain generic security
  coverage; replace obsolete approval/recovery rules with new policy tests.
- Retire active `release.yml`, `recover-v1.3.0.yml` and `recover_v130.py`; preserve
  original snapshots and superseded tests under `docs/history/v1.3.0-pipeline/`.
- Update current release instructions and physical acceptance references; mark
  v1.3.0 approval/recovery records as historical.

No application runtime, schema, authentication, inventory/media ownership,
database path, port, Compose deployment, MIT attribution or version change is
included. Issues #6/#7/#8 and backup automation remain outside this work.

## Validation and limits

Local verification: **59 release/security tests pass**, pinned Actionlint passes,
and the disposable local-registry integration passes. The registry integration
checks the actual application archive format/config, then synthetic 1.3.x
archives with the real shared publisher: identical aliases, complete-tag refusal,
interrupted first upload, partial-tag retry refusal, conflicting orphan aliases,
older-version rejection and credential-free HTTPS storage redirects. No
production GHCR writes are used. Final full hosted CI counts and URL are recorded
in the draft PR so they identify its exact final commit.

The full suite retains backend/frontend regressions, strict Flutter analysis,
localization, dependency/version consistency, Docker build, Trivy HIGH/CRITICAL,
authenticated smoke, persistence/migration, cold external recovery/offline
revocation and real HTTPS proxy security. Synthetic CI does not establish
physical Docker Engine 20.10.3, Synology or Dockhand acceptance.

Main protection is an owner-maintained trust boundary. Registry tag writes are
not transactional and external writers cannot be atomically excluded by GHCR;
restrict package writers and retain main/tag protections. On partial failure,
inspect the receipt and registry read-only and use a reviewed higher patch
version, never delete/overwrite existing version tags. Artifact receipts expire
after 90 days unless copied into durable operator records. No actual GHCR publish
or repository-setting change is part of implementation testing.

The [current release/deployment procedure](release-deployment.md) lists the exact
owner-controlled obsolete-variable/environment cleanup and proposed separate
v1.3.1 release preparation. Independent review and explicit owner approval remain
pending. Issues #17 and #5 stay open. Physical centralized backup/restore acceptance
is still **deferred, not passed**, to v2.0.0; runtime/security acceptance is separate.
