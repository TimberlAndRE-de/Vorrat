# Production acceptance record — v1.3.0 pending, backup acceptance deferred

Record operator, independent technical code review, owner's manual approval,
dates, image/source/config/manifest digests,
old/new/candidate actual volume names, snapshot IDs, measured downtime, results
and evidence locations. Never include passwords, session/token secrets or backup
keys. All boxes below are **unverified on physical TIMBERHOME** until separately
executed. No checklist tick is implied by local CI.

## Owner decision (2026-12-08)

The owner reports that the current production inventory is empty and explicitly
defers physical Dockhand/Restic/Garage backup integration and end-to-end restore
acceptance to v2.0.0. Those checks are **deferred, not passed**, and are not v1.3.0
release blockers under that decision. Production backup protection must not be
claimed. All documented manual safety/recovery procedures, mandatory restored
credential revocation and synthetic recovery tests remain required and unchanged.
Physical runtime/security acceptance is not deferred. Issue #5 stays open until
the approved release and runtime/security acceptance are completed. See
[v1.3.0 release preparation](v1.3.0-release-preparation.md#owner-decision).

## Required v1.3.0 release and runtime/security checks

- [ ] Main/tag protections and required backend/frontend/Docker CI verified.
  The Issue #17 process publishes a new stable version only after the owner's
  reviewed merge into protected main and full validation; no per-release
  variables or extra publishing environment gate remain. Historical v1.3.0
  approval evidence is retained separately. No physical acceptance is implied.
- [ ] Approved v1.3.0 version-bump commit, main ancestry and release notes reviewed.
- [ ] First approved GHCR publish uses GITHUB_TOKEN, correct package linkage/access
  and deliberate visibility; all three tag digests equal recorded manifest digest.
- [ ] NAS x86_64 / Engine 20.10.3 pulls exact schema2/gzip digest, starts without
  local build/BuildKit/privilege bypass, and healthcheck becomes healthy.
- [ ] Dockhand supports the rendered Compose example, restart "no" and explicit
  existing external volume; no empty replacement volume is created.
- [ ] Original upstream v1.2 container/image/stack/project/UID/GID/mount mapping
  recorded; actual volume inspected rather than inferred from vorrat-data key.
- [ ] Competing writers/watchdogs disabled; clean stop confirmed (exit zero).
- [ ] Whole-volume safety copy verified, including sidecars and additional state;
  pre-migration original/capture and matching old image retained untouched.
- [ ] Candidate tested on isolated copy with integrity/foreign-key/schema checks.
- [ ] Inventory counts/relationships, stock, categories, locations, alternate
  barcodes, shopping/history, settings/currency and image bytes match expectations.
- [ ] Separate identity initialization and local first-admin bootstrap succeed;
  existing identities/password hashes preserved where present; no default/public setup.
- [ ] All restored sessions and integration tokens revoked offline before network
  exposure; old credentials rejected, legitimate user passwords still work.
- [ ] File ownership/modes verified as actual runtime UID/GID; SQLite journal and
  image writes work without broad permissions or privileged mode.
- [ ] Actual DSM certificate/HTTPS origin vorrat.timberserver.synology.me and root
  route validated; only verified proxy peer trusted; no wildcard/bridge trust.
- [ ] Host/X-Forwarded-Proto/X-Forwarded-For replacement verified with spoofed
  incoming headers; authoritative client IP and separate throttling budgets for
  two clients proven behind the physical proxy.
- [ ] Secure/HttpOnly/SameSite cookies, Origin/CORS/CSRF rejection, login/logout,
  password changes, account disabling, last-admin protection and member restrictions pass.
- [ ] Direct backend 8099 is unreachable from forbidden LAN/L2/external clients;
  Docker 20.10.3 localhost/DNAT behavior tested, not inferred from DSM firewall UI.
- [ ] Anonymous/media/canonical-path protection and stale identity/server switching
  pass in actual browsers/devices; offline logout limitation understood.
- [ ] Administrator and regular-user shared-inventory workflows work on desktop
  and phone; camera HTTPS permission, scans, uploads and CSV import/export pass.
- [ ] n8n read-only inventory/statistics/expiry scopes, separate credentials,
  expiration and individual revocation pass; no writes/identity/media privilege.
- [ ] Failed candidate is rejected; rollback to the untouched pre-migration
  volume/safety copy with the matching old image is verified without overwrites.
  Synthetic corrupted-recovery rejection remains mandatory in CI; the physical
  remote-backup restore drill is deferred below.
- [ ] Runtime monitoring, health-failure response (no automatic restart), disk
  capacity and operator responsibility are assigned.
- [ ] Independent technical code review and the owner's separate manual
  deployment approval recorded before any public exposure. The exact main
  deployment rule must be separately owner-authorized before recovery dispatch.

## Deferred to v2.0.0 — not passed

The owner-authorized deferral applies only to physical centralized backup
integration and restore acceptance. Keep every item unchecked until actually
verified. These entries are retained so the work cannot disappear into a general
"production accepted" statement.

- [ ] Actual Dockhand hooks/snapshot prerequisites identified rather than assumed.
- [ ] Short immutable local capture verified; service resumes before long Restic
  upload; capture remains unchanged while application receives new writes.
- [ ] Staging space, permissions, protection from competing jobs, retention,
  cleanup eligibility and failed-capture/upload handling tested under realistic load.
- [ ] Restic to Garage finishes without unreadable/skipped files, snapshot ID and
  correct immutable capture recorded, keys/retention/access controls verified.
- [ ] Isolated restore from a selected real infrastructure snapshot passes both
  database checks, data/media/identity validation and mandatory credential revocation.
- [ ] Physical damaged/failed remote recovery is rejected and retry/rollback is
  rehearsed using an untouched capture; no live production files are overwritten.
- [ ] Nightly backup failure alerts, capture retention and periodic remote restore
  drills have an accountable operator and verified schedule.

No backup automation or other v2.0.0 implementation belongs in this release PR.

Outstanding native Android/iOS builds/device acceptance remain explicit if those
clients will be used. No v2.0.0 functionality or Issue #8 image redesign is part
of this release. Release and deployment are separate approvals.
