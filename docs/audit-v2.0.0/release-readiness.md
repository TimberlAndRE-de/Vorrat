# Release readiness and recovery

Exact baseline: `971d723280dd0f15515ed4c1a03e0c60b933fc0c`; current application version **1.3.1**. Recommendation: **NO-GO** for production v2.0.0. This document neither authorizes a version bump nor initiates publishing. The audit branch/PR is documentation-only against develop.

## Decision gates

- [ ] Resolve the blocking findings in findings.json (including retention/semantics decisions), add desired-behavior regressions, and independently re-review the new application head.
- [ ] Rerun complete backend/frontend/release-policy/Docker/Trivy/HTTPS/registry/recovery/OCR checks on that exact head.
- [ ] Complete REL-001 physical acceptance with separate owner authorization and evidence. Synthetic tests do not check these boxes.
- [ ] Approve English v2.0.0 release notes and an explicitly authorized release/version-bump PR, with all five sources consistent.
- [ ] Record the owner's production-deployment approval after the independent review. This audit issues no such approval.

## Upgrade from production v1.3.1

- [x] Source review and synthetic migration/recovery coverage: separate inventory/identity databases, transactional additive migrations, data/identity/session/hash/token preservation, UUID/legacy provenance and notification initialization.
- [x] Baseline tests verify existing persistent rows/images and cold isolated recovery; see test-results.md for exact evidence.
- [ ] Inspect and record the actual production v1.3.1 digest, schema heads, UID/GID, environment and `/data` **bind source**; no production inspection was performed here.
- [ ] Quiesce competing writers/watchdogs, cleanly stop the old container, and capture the complete `/data` tree (both SQLite files, journals/sidecars, all media and other persistent state). Never assume a live file copy is consistent.
- [ ] Retain the matching old image and verified untouched pre-upgrade capture. Upgrade only a separately restored candidate copy first.
- [ ] Verify all row relationships/counts, UUID lifetimes, original/thumbnail hashes, legacy unbound evidence, account preferences, ledger and notification state on the real candidate. The already-reviewed conservative legacy handling must not invent ownership.
- [ ] Preserve the actual bind mapping, port **8099**, and **restart: "no"**. The repository's named-volume example is not a drop-in replacement for the owner's bind mount.

The v1.3.1 inventory chain advances through family activity `d620260001`, photos/product lifetimes `d820260001`/`d820260002`, and notifications `d720260001`; identity advances from v2 to v5, preserving legacy credentials and marking legacy sessions conservatively. Older images reject future identity schema; rollback is **old image plus matched pre-upgrade whole data capture**, never an in-place Alembic downgrade. No migration or internal backup engine was changed by this audit.

## Session environment and proxy

- [ ] Remove retired `AUTH_SESSION_HOURS`/`AUTH_IDLE_MINUTES` production overrides. Set explicit `AUTH_SESSION_IDLE_DAYS=30`, `AUTH_SESSION_ABSOLUTE_DAYS=0` and `AUTH_SESSION_RENEW_SECONDS=60` as the reviewed policy. If legacy variables temporarily remain, startup demands explicit acknowledgement; do not infer new semantics from old values.
- [ ] Retain `AUTH_COOKIE_SECURE=true`, explicit HTTPS `PUBLIC_ORIGIN`, explicit `TRUSTED_HOSTS` (plus local healthcheck hosts), and literal verified `TRUSTED_PROXY_IPS`; no wildcard network trust or permissive CORS.
- [ ] On DSM verify the proxy replaces Host/X-Forwarded-Proto/X-Forwarded-For as documented; prove spoofing rejection and separate client-IP login budgets from two physical clients.
- [ ] Ensure Uvicorn still uses `--no-proxy-headers` and direct 8099 access is restricted; verify actual Docker 20.10.3 loopback/DNAT behavior rather than inferring it from a modern Docker result.
- [ ] Verify Secure/HttpOnly/SameSite cookies, 30-day explicit-activity renewal, no polling/token renewal, offline logout, native secure storage and account/server transitions on actual supported devices.

## Image/release policy

- [x] Local amd64 schema2/gzip artifact/source/version/config verification, workflow lint, immutable-tag/latest-monotonic local-registry tests and read-only ruleset inspection passed.
- [x] Baseline develop CI passed; publishing skipped. Documentation PR CI is build-only too.
- [ ] Owner reconfirms main/status/ruleset and package access/visibility before a future approved main merge. Observed rulesets require PR and strict backend/frontend/docker status checks; required approving-review count is 0 and no main bypass actors were listed. Classic branch-protection details were not accessible to this integration. Do not introduce a second-human requirement contrary to owner policy.
- [ ] A future protected-main stable version increase triggers the existing automatic verified-artifact publisher after all CI. No approval variables, release tag or additional publishing-environment gate should be reintroduced based on obsolete v1.3.0 recovery documentation.
- [ ] Pull and run the approved digest on physical amd64 Synology Engine **20.10.3**; verify health, permissions, memory, no local build requirement and rollback. Modern runner tests are compatibility evidence, not physical acceptance.

## External recovery and operational acceptance

- [x] Synthetic clean-stop whole-volume capture, isolated restore, database integrity/foreign-key checks, exact media/identity/notification preservation, offline session/token revocation, rejection of old credentials and untouched rollback source passed.
- [ ] Physically configure/verify the already planned Dockhand/Restic/Garage backup path, retention, object-storage access and an actual isolated restore. The earlier deferral ends at v2.0.0; it is not marked passed.
- [ ] Before restored network exposure, run the documented offline all-session/all-token revocation using the matching candidate image; preserve legitimate passwords/users and validate fresh login. Never expose a restored credential snapshot first.
- [ ] Verify restored file ownership/modes, SQLite journals, both databases, original/thumbnail bytes, additional state and error/rollback handling. Reject a failed candidate without modifying the original volume/capture.
- [ ] On the **existing** n8n instance import/review the inactive example with placeholder replacements and separately stored scoped credentials. Test expiry/revocation, backlog pagination, stable downstream dedupe, delivery failure, retry and acknowledgement. Do not activate it during this audit and do not deploy another n8n.
- [ ] Accept UTC inventory-day semantics versus 06:00 Europe/Berlin scheduling explicitly; test local midnight/DST expectations and date-kind wording.
- [ ] Complete real camera/PWA/browser/Android/iOS, keyboard, text scaling, screen-reader/focus and dark-theme checks after UX fixes.
- [ ] Assign disk/backup/health alert ownership. Archives, legacy/OFF caches and notification/activity history can grow; monitor capacity and use only reviewed offline quarantine. Do not add destructive automatic cleanup or claim protected backups before acceptance.

## REL-001 — Physical v2.0.0 upgrade, security and recovery acceptance has not been evidenced

**Severity:** High · **Confidence:** High · **Status:** open_acceptance_gate · **Block v2.0.0:** Yes

**Component:** Release gate, existing NAS deployment and recovery

**Source:** [docs/production-acceptance.md:75](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/docs/production-acceptance.md#L75), [docs/persistent-login.md:184](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/docs/persistent-login.md#L184), [docs/release-deployment.md:197](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/docs/release-deployment.md#L197)

**Description:** The prior owner deferral was until v2.0.0, not a permanent waiver. Synthetic tests validate much of the procedure but cannot establish actual Synology/Docker 20.10.3 proxy behavior, bind ownership, device credentials/camera, n8n delivery or remote backup/restore. No separate authorization/evidence for those checks was provided.

**Evidence:** Existing production-acceptance/persistent-login/external-backup documentation; release-readiness.md: unchecked physical acceptance gates; evidence/environment.json: modern local Docker Desktop, not the target NAS

**Reproduction:**

1. Compare the documented v2.0.0 physical gates with the supplied owner/test evidence.
2. Observe that this audit ran solely on synthetic local/hosted resources.

**Expected:** Separately authorized operator acceptance on an isolated candidate copy, with recorded rollback/recovery and owner sign-off before production exposure.

**Actual:** Those physical checks remain outstanding. Repository rulesets are readable, but the classic branch-protection API returns 403 to this integration; live package settings were not audited.

**Impact:** A GO decision would overstate release/deployment safety despite known data/UI blockers and unverified infrastructure behavior.

**Recommended remediation:**

- Complete the dedicated release checklist after code remediation and a refreshed audit.
- Preserve the actual /data bind path, port 8099 and restart no; do not substitute the named-volume example blindly.
- Use the existing n8n instance, never deploy a second one.

**Suggested regression tests:**

- Physical cold capture/isolated restore/integrity/revocation/rollback; proxy spoofing and client-IP throttling; browser/native/PWA restart/logout; actual n8n dedupe/retry/ack and UTC/local-day acceptance.

**Estimated effort:** Owner/operator scheduling; estimate 1–2 focused acceptance sessions after fixes (indicative, not a commitment).

**Related existing issues:** #5, #20, #6, #7, #8
