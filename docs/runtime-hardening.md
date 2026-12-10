# Optional least-privilege runtime candidate

This is a candidate for separately authorized physical acceptance, not an instruction to change TIMBERHOME now. The production image retains its existing default UID: changing to a fixed nonroot UID without knowing the owner of `/volume1/docker/vorrat2:/data` could prevent private `auth.db`, SQLite journals, media, migrations or recovery commands from working. No automatic recursive chown/chmod, production Compose edit or infrastructure action is implemented.

## Candidate

`deploy/compose.hardening.candidate.yml` is a complete standalone candidate, not an overlay that replaces the production mount with a named volume. It keeps port 8099, `restart: 'no'`, the exact `/volume1/docker/vorrat2:/data` bind, separate inventory/identity databases, HTTPS-only cookies, current session policy and explicit Host/proxy configuration. It requires verified UID and GID values rather than choosing an arbitrary default, drops all capabilities, enables no-new-privileges, makes the root filesystem read-only, and provides a bounded noexec/nosuid/nodev `/tmp` tmpfs. The existing production example remains unchanged.

The settings use the existing Docker/Compose 2.4 contract; **physical Engine 20.10.3/DSM/Dockhand acceptance is still required**. The local test runs a chosen synthetic UID/GID on a newly generated volume with these constraints. It proves startup migrations, private identity permissions, journals, users/sessions/tokens/preferences, uploads/thumbnails, the actual bounded OCR engine, cold copy/recovery, owner/mode preservation and credential revocation on the local engine. It does not activate or prove the existing Synology bind-mount ownership.

## Required physical acceptance before activation

1. Independently review and authorize the candidate. Verify the actual host UID/GID, ownership, permissions and ACLs for the existing data directory, both SQLite databases, any journals, uploads, archived photos and additional persistent state. Do not copy illustrative UID 12345 from the synthetic test into production.
2. If the chosen nonroot user cannot read/write the required existing data with private identity/media permissions, stop. Design a separately authorized ownership transition on an isolated restored copy and retain a verified original whole-data rollback capture. Do not recursively change ownership/permissions on live production data as a startup fix.
3. Validate Compose parsing and actual container `User`, `ReadonlyRootfs`, dropped capabilities and no-new-privileges on physical Docker Engine 20.10.3/DSM/Dockhand. Verify `/tmp` size/flags and that `/data` remains the only persistent writable application tree. Do not grant Docker-socket access or privileged mode.
4. Exercise startup migrations, local administrator commands, login/logout, session policy, scoped tokens, household writes, images/thumbnails and actual OCR. Check database/journal ownership and `auth.db` mode 0600. Recheck HTTPS proxy, Host/Origin/CSRF and authoritative client IP behavior.
5. Follow [external backups](external-backups.md): clean shutdown (verify exit status) or a verified consistent snapshot of **the complete data volume**, never a live independent SQLite/media copy. Verify backup-reader access without making private files world-readable. Restore offline into an isolated volume, verify integrity/foreign keys/ownership/modes, revoke sessions and integration tokens with the same intended runtime UID before network exposure, and verify rollback. Existing physical Dockhand/Restic/Garage acceptance remains outstanding.

Do not change the production bind path, deploy another n8n instance or activate any workflow as part of this candidate. REL-001 remains open.

## Residual containment risk

Tesseract and image decoders still run under the same application identity and can access data that the application legitimately owns. Read-only root, dropped capabilities, no-new-privileges and resource limits reduce impact but are **not a complete OS security sandbox**. OCR RLIMIT CPU/address-space/wall limits alone are not such a sandbox. No extra service, privileged helper or speculative target-specific seccomp policy is introduced.

Remote master-image waits have an eight-second request deadline and at most two workers, outside the inventory writer transaction. Uninterruptible native DNS/decoder work can outlive that wait in a bounded worker; it cannot publish files or mutate inventory. Always verify a clean container exit before a cold capture; a forced-stop timeout is not successful clean-shutdown acceptance.
