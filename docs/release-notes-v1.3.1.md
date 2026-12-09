# Vorrat v1.3.1

**Prepared technical release.** These notes and version 1.3.1 are submitted for
independent review. No image publication, Git tag, GitHub Release or production
deployment is performed by this release PR.

## Simplified verified publishing

- New stable application versions publish automatically after the owner's
  reviewed merge into protected main and successful backend, frontend and Docker
  validation. The protected-main merge is release authorization; Git tags and
  GitHub Releases are no longer publishing prerequisites.
- Pull requests, develop builds, manual validation runs and unchanged application
  versions remain build-only. The release PR cannot publish images. Manual
  dispatch has no publishing input.
- Manually maintained release approval variables and the additional publishing
  environment approval are no longer required by the active pipeline. Existing
  repository variables and environment settings are left unchanged pending
  separate owner-controlled cleanup after acceptance.
- The pipeline builds the release image once, validates it and publishes that
  exact checksum-verified archive. Only the serialized publishing job receives
  package write permission.
- Versioned image tags remain immutable. The architecture tag, version alias
  and latest must reference the same verified manifest digest. Latest is promoted
  last and cannot move backwards. Existing or partially published versioned tags
  fail closed rather than being overwritten or automatically repaired.
- Publication receipts record image identity, source revision, archive/config/
  manifest digests, tags and completion status. Secure credential-free HTTPS blob
  redirects, digest checks and bounded downloads remain enforced.

## Validation and compatibility

Backend and frontend regressions, strict Flutter analysis, localization checks,
dependency/version consistency, pinned workflow tooling, Trivy HIGH/CRITICAL
scanning under the existing policy, authenticated Docker smoke tests, persistence,
external recovery/offline credential revocation and real HTTPS proxy security
tests remain mandatory.

Images retain the Docker Engine **20.10.3-compatible** transport contract:
single-platform linux/amd64, Docker distribution schema2 manifests and ordinary
gzip layers. No multi-platform/attestation index or zstd layers are introduced.
Physical Synology/Engine/Dockhand pull, startup and runtime/security acceptance
remain separate requirements; successful modern CI does not establish them.

## Application and data

This technical patch changes the release pipeline and application version only.
There are **no application functionality or database schema changes** relative
to v1.3.0. Authentication, session lifetimes, account/token behavior, shared
inventory, media ownership and existing persistent paths are unchanged. Port
8099, restart policy "no" and MIT attribution are preserved.

Historical v1.3.0 release/recovery records, images and Git tags remain intact.
The legacy release/recovery workflows are retired; their audit snapshots remain
available. See [the current release and deployment procedure](release-deployment.md).

Persistent login (#20), alongside #6, #7 and #8, is scheduled for v2.0.0 and is
not included. Physical Dockhand/Restic/Garage centralized backup integration and
restore acceptance remain **deferred, not passed**, to v2.0.0. No backup automation
is introduced; existing external backup/recovery documentation, synthetic tests
and mandatory restored-session/token revocation remain in force.

Issues #17 and #5 remain open pending their required acceptance. Independent
review and explicit owner approval are required before merging this release PR
into main. That subsequently authorized merge may trigger publishing after all
checks pass; it does not authorize deployment to TIMBERHOME.
