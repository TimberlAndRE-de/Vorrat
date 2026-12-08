# Vorrat v1.3.0

**Prepared release notes.** Sources are versioned 1.3.0. The GitHub Release,
container publication and production deployment remain subject to separate approval.

Vorrat becomes an independent, self-hosted household inventory application with
a standalone Docker runtime and a German/English Flutter interface.

- Independent Alpine/Python runtime, fail-fast startup migrations, preserved MIT
  attribution and no Home Assistant supervisor dependency.
- Secure local administrator setup, Argon2id passwords, server-side revocable
  sessions, secure HttpOnly cookies, CSRF protection and login rate limits.
- Administrator-managed household accounts, password changes and last-admin
  protection. All accounts share the existing household inventory.
- Explicit deny-by-default API authorization, protected/validated media, bounded
  uploads, trusted Host/proxy controls and cross-origin credential isolation.
- Named, expiring, individually revocable integration tokens with one-time secret
  display and read-only inventory, statistics and expiry scopes for n8n. Tokens
  cannot administer users, mutate inventory or access identity/media data.
- In-app archive backup and restore removed. CSV import/export remains. Complete
  external volume backups and safe offline recovery include both SQLite databases,
  media and mandatory restored-session/token revocation.
- Reviewed CI and a gated GHCR release pipeline for verified linux/amd64 images,
  immutable version-tag policy, digest records and Docker schema2/gzip transport.
- Image-based Synology/Dockhand Compose example, staged migration, rollback,
  short local backup capture before long Restic/Garage uploads, and a production
  acceptance checklist.

## Upgrade and operational changes

Existing upstream v1.2.0 inventory data and uploaded media retain their `/data`
paths. Authentication adds the separate `/data/auth.db`; bootstrap the first
administrator locally. There are no default credentials or public registration.
Keep port 8099 and restart policy "no". Discover the **actual** existing Docker
volume name before changing stacks; never let a new Compose project create an
apparently empty replacement volume.

Back up the complete stopped persistent volume into a verified immutable local
capture before migration. Keep the untouched original/copy and old image for
rollback. Test a candidate on an isolated copy. The former backup/restore API
and Settings controls are intentionally unavailable; legitimate legacy archives
can be recovered offline by an operator. See [external backup and recovery](external-backups.md).

HTTPS, explicit trusted hosts/proxy peers and tested direct-port isolation are
required. Physical DSM/Docker Engine 20.10.3 and runtime/security/device acceptance
remain required before deployment/public exposure. The owner has deferred physical
Dockhand/Restic/Garage backup integration and end-to-end restore acceptance to
v2.0.0 because the current production inventory is empty (owner-reported, not
inspected by this change). Those checks are deferred, not passed. External backup
and offline recovery documentation, all synthetic recovery tests and mandatory
restored-session/token revocation remain unchanged guarantees. No backup automation
is introduced; automated production backups must not be assumed to exist.
Do not treat a green CI result as physical production approval. Product-image
redesign and all v2.0.0 features remain outside this release.
