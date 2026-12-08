# External backups and offline recovery

Issue #3 replaces the previous in-app archive plan. There is no backup/restore
web API, archive parser, scheduler or application backup format. CSV remains an
inventory interchange format, not a backup. Vorrat has no Dockhand, Restic or
Garage dependency: the operator's infrastructure owns scheduling, encrypted
storage, retention, monitoring and restore drills. The intended production stack
uses those tools for nightly backups; physical acceptance remains separate.

## Capture the complete persistent state

Preserve the existing `/data` mount and port 8099. Default container paths:

| Path | State |
| --- | --- |
| `/data/vorrat.db` | Inventory, relationships, settings, shopping list, history |
| `/data/auth.db` | Users/password hashes, sessions, tokens, throttling, identity schema version |
| `/data/uploads/` | Original uploaded/cached images; image architecture is unchanged |
| Other `/data` files | SQLite `-wal`, `-shm`, `-journal` sidecars and any additional persistent state |

Capture the whole directory recursively, with ownership, modes and timestamps;
do not use a `*.db` whitelist or exclude SQLite sidecars. Keep deployment
configuration, exact image identity, mount mapping, custom database/upload paths,
UID/GID, secrets and backup decryption keys in a separately protected recovery
record. Custom paths outside `/data` require an explicit additional capture;
they do not become covered automatically. Do not copy secrets into public logs.

## Consistency contract for infrastructure jobs

Use a cold capture as the supported baseline:

1. Select the correct container and resolve its actual mount using `docker
   inspect`. Coordinate exclusive maintenance: prevent Dockhand/Compose, any
   watchdog and operators from starting it or another writer during capture.
   Preserve `restart: "no"`. Check there are no other mounts/writers to the data.
2. Stop the application cleanly (`docker stop -t 60 CONTAINER`). Verify it is
   exited, exit code is zero and logs show completed shutdown. A timeout/SIGKILL,
   exit 137, storage error or uncertain writer state invalidates this procedure;
   investigate rather than label the copy consistent. Do not remove sidecars.
3. Keep it stopped until the infrastructure has captured **all** of `/data`.
   Restic can read that quiescent tree directly, or upload an immutable cold
   filesystem snapshot. A Restic job starting is not proof capture is complete.
4. Require the job's successful completion, no skipped/unreadable files, expected
   paths and a recorded snapshot ID/time. If it fails, retain previous backups
   and alert; do not silently count a partial snapshot as successful. Only then
   restart the application (or after the immutable snapshot is proven captured).
5. Verify health/login and periodically restore a selected snapshot into an
   isolated volume. Test repository integrity and recovery keys under the
   infrastructure's policy, rather than relying only on a successful upload.

A live sequential copy of two SQLite files and images is **not** a consistent
backup. Separate SQLite backup calls also do not coordinate both databases and
media. An alternative snapshot mechanism must demonstrate an atomic common
point across every persistent path plus application quiescence/durability and a
successful recovery drill. Until that is established on the actual NAS, use the
cold procedure. See [SQLite's corruption guidance](https://www.sqlite.org/howtocorrupt.html)
and [Restic's backup/error handling documentation](https://github.com/restic/restic/blob/master/doc/040_backup.rst).

Backups contain password hashes, session/token hashes, personal inventory and
media. Restrict access, encrypt transport/storage, protect keys separately, and
monitor retention/capacity. No backup credentials belong in the Vorrat container.

## Recover offline into a new volume

Never overwrite the original volume. Keep the application stopped and the old
image, configuration and source snapshot untouched for rollback. All commands
below use a **new disposable recovery volume**, with no published port and
`--network none`; replace placeholders deliberately. No production operations
are executed by this repository's tests.

1. Restore the complete chosen infrastructure snapshot into a new empty volume
   or directory. Preserve file paths and sidecars as a set; do not mix inventory,
   media and identity from unrelated capture times. Check the infrastructure
   manifest and checksums, disk capacity and expected file counts. Reject
   unexpected links/devices or paths escaping the recovery directory.
2. With no application process using it, inspect **both** databases using the
   candidate image's SQLite library. On the isolated recovery copy, SQLite may
   perform journal recovery; retain the immutable source snapshot unchanged.
   Example (same mount/configuration variables as the intended container):

   ```sh
   docker run --rm --network none -v RECOVERY_VOLUME:/data \
     --entrypoint python REVIEW_IMAGE -c '
   import sqlite3
   for path in ("/data/vorrat.db", "/data/auth.db"):
       with sqlite3.connect("file:" + path + "?mode=rw", uri=True) as db:
           assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
           assert not db.execute("PRAGMA foreign_key_check").fetchall()
   '
   ```

   `mode=rw` prevents accidentally creating a missing database. For a legitimate
   pre-auth v1.2.0 installation, `auth.db` did not exist: explicitly record that
   fact, validate inventory, then initialize the identity store locally. Missing
   identity data from an installation that had accounts is a recovery failure,
   not a reason to silently bootstrap a replacement administrator.
3. Confirm expected schema versions and the correct application image. Run
   existing forward migrations only on this isolated copy:

   ```sh
   docker run --rm --network none -v RECOVERY_VOLUME:/data \
     --entrypoint sh REVIEW_IMAGE -c 'alembic upgrade head'
   ```

   Inventory migrations are unchanged; identity initialization is versioned and
   refuses an unknown future version. Never start an older image against a
   migrated volume. Re-run integrity/foreign-key checks after migration.
4. Verify UID/GID and modes against the intended runtime identity. Both database
   parent directories must be writable for SQLite journals, and uploads writable
   for images. The default image retains the existing root behavior; dedicated
   UID/GID deployments should provision only their isolated copy accordingly.
   Do not use `chmod 777`, recursive production ownership changes or Docker
   privileged mode. Test reads/writes as the configured runtime user.
5. **Before starting a server or granting any network access**, revoke all
   restored sessions and integration tokens using the existing local command:

   ```sh
   docker run --rm --network none -v RECOVERY_VOLUME:/data \
     --entrypoint python REVIEW_IMAGE -m app.auth_admin revoke-credentials
   ```

   Supply the same identity configuration and `--user` as the real service.
   Check its exit status. Verify `sessions` is empty and no
   `integration_tokens.revoked_at IS NULL` remain. This preserves users/passwords
   and token metadata, but requires fresh login and newly issued integration
   tokens. `revoke-sessions` alone is insufficient. If passwords may be
   compromised, also rotate affected credentials through the normal account
   workflow during isolated validation. No public reset endpoint is provided.
6. Start the candidate against the recovery volume with `--network none`, no
   published ports and `--restart=no`. Probe HTTP from inside that container.
   Test existing admin/member login, permissions, inventory relationships,
   settings, shopping/history, image contents, CSV export and old credential
   rejection. Compare with snapshot expectations; health alone is insufficient.
   For an actual pre-auth volume, bootstrap the first admin via local CLI.
7. Only after validation and a separate deployment decision attach the intended
   proxy/network. Restore HTTPS-only cookies, trusted Host/proxy configuration
   and restrictive origins; replace revoked n8n tokens with least-privilege new
   tokens. Preserve port 8099, existing data paths and `restart: "no"`.

If any check fails, stop/remove the isolated candidate and leave it unexposed.
Keep the failed volume for diagnosis if appropriate. Retry from a **fresh** copy
of the immutable capture, or point the matching old image at its untouched old
volume. Never roll back by mixing migrated files into the original volume.
Operational rollback to an older identity snapshot must also revoke restored
credentials before exposure. Record the selected snapshot, image, validation and
revocation results without recording raw passwords or tokens.

## Legitimate legacy v1.2.0 application archives

Legacy exports are inventory-only: either a SQLite `vorrat.db` file or a ZIP
containing `vorrat.db` and optional flat `uploads/<filename>` members. They never
provide the complete identity store. This is an offline operator salvage path,
not an archive ingestion feature or a replacement for full-volume backups.

Keep the original archive read-only. Work without networking, with an unprivileged
operator and resource limits in a fresh staging directory. Verify provenance and
checksum first. List ZIP entries **before extraction**: accept exactly one
`vorrat.db` and optionally `uploads/` plus ordinary flat files beneath it. Reject
duplicates, absolute paths, `..`, backslashes, nested unexpected paths, symlinks,
devices, encrypted members and unreasonable total expanded size/compression
ratios. Do not run blanket `unzip`/`extractall` on an unreviewed archive. Copy only
the explicitly reviewed database member and media to fixed destinations within
the staging root; retain filenames referenced by the inventory. No executable
archive contents should be run. Damaged or suspicious archives need separate
forensic recovery; do not relax these checks to admit them.

Place the recovered database at `/data/vorrat.db` and reviewed images under
`/data/uploads` in a new isolated volume. A raw `.db` legacy export has no images:
recover them from the corresponding original volume if available; missing photos
cannot be reconstructed from the database. Validate SQLite integrity, foreign
keys, expected Vorrat tables/Alembic revision and product image references before
running the existing forward migrations. Do not replace identity with any
identity-shaped tables found in an inventory database.

If recovering an installation that already had authentication, recover its
matching external `auth.db` capture as well; do not pretend the legacy inventory
archive contains accounts. If it truly predates authentication, use local first
admin bootstrap after validation. If combining an older inventory with a newer
identity capture is intentional, record the mismatch and verify it explicitly.
Then follow the same offline revocation, permissions, isolated validation and
rollback steps above. There is no web-based restore endpoint, even for admins.

## Verification and limits

CI runs the production image through `scripts/external_recovery_test.py`, a
disposable infrastructure regression, not an installed backup engine. It creates
synthetic inventory covering all nine tables, media, two users, real sessions,
scoped tokens and additional state. It verifies clean shutdown, byte-identical
whole-volume cold capture and recovery, both databases' integrity/foreign keys,
unchanged users/password hashes/token metadata, offline revocation, recovered
HTTP behavior and an untouched rollback capture. No production paths are mounted.

The legacy inventory fixture remains covered by the startup migration check.
Backend tests also recover trusted synthetic legacy `.db` and ZIP exports offline,
verify inventory/media equality and prove no identity store is supplied by those
archives. Damaged whole-volume recovery is rejected while the rollback capture
remains untouched. Backend tests deny removed routes and aliases; frontend tests cover both locales
and retained CSV controls. Existing authorization, CSV, media and HTTPS proxy
regressions remain enabled. Final local validation (2026-12-08): 329 backend tests and 117 frontend tests
passed, including both legacy export cases and both admin UI locales. Strict
Flutter analysis (`--fatal-infos --fatal-warnings`), localization completeness,
frozen dependency/import checks, production Docker build, all 34 image/lock
package comparisons, authenticated inventory/media/CSV smoke tests, real HTTPS
proxy security tests and the whole-volume recovery test passed. Trivy 0.77.0
reported zero HIGH/CRITICAL findings under the unchanged `--ignore-unfixed`
policy. A synthetic volume seeded by the earlier pre-authentication standalone
v1.2.0 image retained all nine inventory tables and its upload after upgrade;
identity schema v2 initialized without default users. Backend warnings were the
existing Starlette/httpx deprecation and the local read-only pytest cache. The
Docker build retains its existing database-URL-name lint warning; no secret is
embedded there. Application version remains 1.2.0. Exact commit and hosted CI
results are recorded in the draft PR.

Physical Synology DSM / Docker Engine 20.10.3, the actual Dockhand stop/start
hooks, Restic/Garage credentials/retention, storage snapshots, permissions and
nightly restore drills remain deployment acceptance work. No new Engine feature
is required by the runtime. No production TIMBERHOME data is read or modified,
no GHCR image is published and no deployment is performed. Product-image
architecture changes remain Issue #8.
