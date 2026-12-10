# Integrated remediation candidate validation

This supplements, and does not alter, audit PR #27 at `d6318a7f34362226660ce59624675414f728062c` or its NO-GO recommendation. Application version remains 1.3.1. No merge, tag/release, GHCR publication, repository-setting change, production data access or deployment is authorized.

| Package | Base | Implementation HEAD | Draft PR | Hosted CI |
|---|---|---|---|---|
| A | 971d723280dd0f15515ed4c1a03e0c60b933fc0c | c86be578f97e96904e1bd71fd17a624e544ed64e | #28 | [48415283491](https://github.com/TimberlAndRE-de/Vorrat/actions/runs/48415283491), success |
| B | c86be578f97e96904e1bd71fd17a624e544ed64e | 0b4a7ccd178884564a6624f793b1303e414a6687 | #29 | [48420763746](https://github.com/TimberlAndRE-de/Vorrat/actions/runs/48420763746), success |
| C | 0b4a7ccd178884564a6624f793b1303e414a6687 | Recorded in final Draft PR description | #30 | Final exact-HEAD run linked in [Draft PR #30](https://github.com/TimberlAndRE-de/Vorrat/pull/30) |

A local validation: backend 468; frontend 166 complete plus two focused conflict UI cases; release/security 59; all Docker/registry/Trivy/dependency/runtime/HTTPS/OCR/recovery gates passed. The first hosted recovery run exposed an overwritten test login variable; the narrow fix retained every assertion. Final hosted A passed the whole suite.

B local validation: backend 485 complete then 58 affected low-stock/statistics/shopping/rearming cases after the extra decimal case; frontend 223 complete; strict analysis/localization; release/security 59; 28 screenshot/date/layout cases and six numeric-form cases passed. Hosted B passed every gate at the final HEAD. One initial local bootstrap-concurrency lock failure passed on an unchanged complete rerun; no identity code/assertion was weakened.

C local backend validation has passed 532 tests, including all preceding regressions plus streamed metadata, total deadlines, image writer barriers, stale-target races, uncertain commits, explicit null, calendar parity, bounded ORM/query counts and transactional-index rollback. The complete integrated frontend suite passed 223 tests, strict Flutter analysis and localization passed, and all 59 release/security tests passed. Frozen lock checks and all 34 installed production packages match. Linux/amd64 production build, exact source/version/config archive validation, local schema2/gzip registry/immutable promotion checks, Trivy HIGH/CRITICAL with the unchanged ignore-unfixed policy, actionlint, authenticated health/startup/data persistence/CSV/media/Compose smoke, real HTTPS proxy/Host/client-IP/Origin/CSRF/token/media checks, actual bounded OCR, cold external recovery/revocation/rollback, the full original-release upgrade chain and constrained nonroot runtime/ownership/recovery all passed locally. Candidate Compose parsing and missing-UID fail-closed checks passed without creating a deployment.

The first C hosted run `48425706432` passed backend/frontend and the existing Docker/security/persistence/HTTPS/recovery gates before the new original-release upgrade check exposed a test module-path mistake. Local nonroot startup separately found Docker empty-volume copy-up resetting prepared ownership. Corrections use module execution for the final upgrade check and a private marker in the generated nonroot test volume. No application authorization, runtime restriction or assertion was removed. Both complete new integration tests passed after correction. The final successful exact-HEAD hosted run is linked in Draft PR #30 to avoid a self-referential commit/CI URL cycle; its final HEAD is also reported in the handoff.

All data, credentials and images are synthetic. New screenshots are widget renders, not physical browser/native/camera acceptance. Performance evidence is modern local x86_64/WSL2 under explicit quotas, not NAS performance. The source-pinned release-upgrade fixture uses original schema/auth code with verified candidate Python dependencies, not an old production binary acceptance test.

`findings-status.json` preserves each original severity/blocking flag and records candidate implementation status, test/evidence, residual risk and deferral. No finding is independently accepted by this implementation assignment. SEC-002 remains partially remediated pending physical runtime ownership/activation; REL-001 remains outstanding physical acceptance.

Before any v2.0.0 release: independently review all three Draft PRs, resolve review findings, obtain explicit owner approval, complete physical Synology/Docker 20.10.3/Dockhand runtime/security and backup/restore, camera/native/PWA/browser accessibility and existing n8n acceptance. Preserve `/volume1/docker/vorrat2:/data`, port 8099, `restart: "no"`, separate identity state, existing reverse-proxy policy and external whole-data recovery. Do not treat successful CI or an empty production inventory as a waiver of physical acceptance.


## Candidate assessment and finding matrix

All ten original blocking application findings and the four fully addressed nonblocking application findings have implementation/regression evidence. No remaining application implementation blocker was identified by these checks; independent review is still required. SEC-002 remains partially remediated with a concrete, locally tested optional configuration and justified physical-activation deferral. REL-001 remains an outstanding release gate. **This is a review candidate, not release readiness or production authorization.**

| Original findings | Candidate status |
|---|---|
| TECH-001, TECH-002, TECH-009, TECH-006 | Implemented and tested (A) |
| TECH-003, TECH-004, UX-001, UX-002, UX-003, UX-004 | Implemented and tested (B) |
| SEC-001, TECH-005, TECH-007, TECH-008 | Implemented and tested (C) |
| SEC-002 | Partially remediated; production UID/ownership/containment activation deferred with evidence |
| REL-001 | Outstanding physical acceptance |

Remaining limitations: old mutation clients must adopt captured assertions; uncertain legacy Undo/product provenance is explicitly unsupported rather than fabricated; full inventory/notification evaluation remains bounded by existing limits and is not a speculative incremental engine; image native DNS/decoder work can outlive a request wait only inside two bounded non-publishing workers; OCR is not an OS sandbox; upgrade fixture generation uses pinned historical schema/auth source with candidate dependencies; screenshots are debug-widget renders and benchmarks are modern local synthetic measurements. These limits and the original NO-GO are preserved transparently.

Future production changes, if separately authorized after acceptance: use the optional UID/GID/read-only/capability-free/no-new-privileges/tmpfs candidate only after verifying ownership on an isolated recovery and physical target engine. No automatic ownership rewrite is supplied. The actual production bind, port, restart policy and configuration have not been touched. No backup automation or n8n service/workflow is implemented.


## Destination-lifetime independent review follow-up

Review 6275419863 on #28 is addressed on the existing Package A branch. Corrected A is `a1146c0f575fbf9ed1b7e9eb1ef8416779c30f77`, still based on develop `971d723280dd0f15515ed4c1a03e0c60b933fc0c`. Corrected B is `11d2a88b8c767224efc50d6fec1d8b87f040d61f`, based on that A HEAD. C is rebased onto corrected B; its exact final HEAD and all three successful exact-HEAD CI URLs are recorded in Draft PRs #28–#30 and the final handoff. The earlier table/runs describe the pre-review candidate and remain historical evidence.

Stock destination and named target lifetimes use captured UUID assertions; product default-location/category and free-text shopping category targets are covered too. Details and backward-client behavior are in package-a.md. The new additive category migration precedes C's indexes; C's forced-index-failure regression still verifies rollback against its actual corrected A schema. Four staging-barrier regressions also replace a selected location/category during product create/PATCH image staging and verify rejection without image or metadata publication.

Corrected A local Linux backend: 493 passed; complete Flutter: 172 passed, strict analysis and localization passed; the final focused first-party selection/CRUD tests also passed; release/security policy: 59 passed. An additional native Windows run had three environment-specific failures (symlink privilege, unavailable time.tzset and OCR resource isolation) and three platform skips; the complete Linux run passed without changing or skipping those assertions. Full exact-HEAD hosted CI remains the authoritative all-platform-deployment validation and its results are linked from the Draft PRs.

No application version, authentication/session policy, production settings, original audit evidence, publishing authorization or physical acceptance was changed. All three PRs remain Draft. REL-001 and the partial SEC-002 physical activation requirement remain outstanding.
