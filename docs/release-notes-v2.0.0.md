# Vorrat v2.0.0 — family inventory and smart stock management

**Prepared release candidate for owner review.** This release PR updates the application version from 1.3.1 to 2.0.0 and brings the already reviewed, integrated develop feature and audit-remediation changes to protected main. Opening this Draft PR does not publish an image, create a Git tag/GitHub Release, or deploy to TIMBERHOME.

## Family, sessions and privacy

- Persistent login with a sliding 30-day inactivity window, foreground-only renewal, revocable sessions, secure browser cookies, native secure credential storage and offline logout recovery. Existing authenticated household data and users are retained.
- Immutable account identities, append-only shared-household activity, historically honest actor attribution, filterable history and personal appearance, language, sorting and view preferences.
- Shared inventory and shopping remain household-wide; administrators manage member accounts. No public registration is introduced.

## Batch photos and smart inventory

- Optional camera/gallery/file attachments are exclusive to individual stock batches, with private original/thumbnail delivery, expiry-label and barcode-scan evidence, explicit captions and safe archival/Undo handling. Product master imagery remains restricted to Open Food Facts; legacy images retain provenance and are never silently assigned to arbitrary batches.
- Local bounded OCR suggests expiry dates and requires explicit user confirmation before changing a batch. GS1 fields and GTIN validation supplement ordinary barcode scanning. No expiry date is inferred from an ordinary EAN.
- Configurable expiry and low-stock notification feeds with persistent, deduplicated episodes, acknowledgement and separately scoped read/ack integration tokens for the existing n8n instance. Notifications are pull-driven; no background scheduler or new n8n service is introduced.

## Data correctness and usability

- UUID- and revision-based mutation preconditions prevent stale/recycled product, batch, shopping, location and category identifiers from silently changing another object. Bulk actions validate all targets transactionally; Undo uses retained idempotent operation receipts.
- Product deletion and merging preserve historical consumption and activity; incompatible quantity units are not silently converted or merged.
- Localized decimal validation prevents accidental default quantities, CSV preserves best-before/use-by/expiration semantics, and low-stock equality is consistent with notifications, statistics and shopping.
- German/English responsive forms, keyboard, date picker and date-kind labels are corrected and covered by synthetic UI regressions.

## Security, robustness and performance

- Open Food Facts metadata and remote product-image requests have strict size, type and time bounds. External image fetching occurs outside the inventory writer reservation, with a final captured-state check under the write lock.
- PATCH null validation, SQL-side stock filtering/pagination, batched notification updates and targeted indexes improve correctness and reduce query overhead.
- Optional nonroot/read-only/capability-restricted Compose hardening is documented and synthetically tested, **not enabled for production** pending verification of Synology/Docker Engine 20.10.3 UID/GID and ownership.
- The initial v2.0.0 audit and its NO-GO recommendation remain in their original documentation; all ten identified application release-blocker implementations have targeted regression evidence. Physical acceptance and an independent final deployment decision remain outstanding. See `docs/audit-v2.0.0/` and `docs/audit-remediation-v2.0.0/`.

## Upgrade and deployment obligations

- This release adds forward-only, additive migrations for family activity, persistent sessions, batch photo provenance, smart notifications, durable mutation identities, category reference lifetimes and query indexes. Existing users, passwords, inventory, originals, tokens and history must be preserved; tests use synthetic volumes.
- Production uses the existing **`/volume1/docker/vorrat2:/data`** bind mount, container port **8099**, and **`restart: "no"`**. Do not copy the repository's named-volume example over the actual Dockhand stack.
- Remove old `AUTH_SESSION_HOURS` / `AUTH_IDLE_MINUTES` overrides. Set `AUTH_SESSION_IDLE_DAYS=30`, `AUTH_SESSION_ABSOLUTE_DAYS=0`, `AUTH_SESSION_RENEW_SECONDS=60`; preserve Secure cookies, explicit host/origin and validated proxy IPs.
- Before any destructive production change: stop the v1.3.1 container cleanly, capture and verify the **complete** persistent `/data` tree (both SQLite databases, journals, uploaded and archived media), retain the original image/digest and test an isolated candidate copy. Never run the old image on migrated data. Rollback uses matching pre-upgrade data **and** old image.
- Physical DSM reverse-proxy and network isolation, actual Docker 20.10.3 startup/permissions, real camera/native/PWA/browser accessibility, and the existing n8n integration need operator acceptance.
- Complete actual Restic/Garage backup/restore and offline session/token revocation acceptance before declaring the release operationally accepted; successful hosted CI is not evidence of this physical test.
- No automatic destructive media/history cleanup is introduced. OCR resource limits and optional Compose hardening do not claim a complete operating-system security sandbox.

## Publishing gate

All five version sources in this PR move to **2.0.0**, with unchanged dependency selection. The GitHub CI must prove version/lock consistency, backend/frontend/security regressions, Docker compatibility, Trivy, real HTTPS proxy smoke and synthetic upgrade/recovery.

A separately authorized merge of this PR into protected **main** is release authorization: the existing GitHub Actions workflow then validates and automatically publishes the tested linux/amd64 Docker schema2/gzip image to GHCR under `v2.0.0-amd64`, `v2.0.0` and `latest` if every publishing gate passes. Draft PR and develop runs are build-only. The resulting immutable manifest digest must be verified before an approved production deployment. Issue #5 remains open until actual physical acceptance.
