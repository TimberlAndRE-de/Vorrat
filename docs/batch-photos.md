# Batch photos and Open Food Facts master images (Issue #8)

This feature is stacked on the corrected Issue #6 branch. Application version
remains 1.3.1; release publishing, MIT attribution, port 8099, `/data` paths,
restart policy and Docker Engine 20.10.3 deployment contract remain unchanged.
It introduces no OCR, notifications, internal backup service or production change.
Read-only CI also runs for stacked PRs targeting `feature/**`; the publishing
job still requires a protected-main push and the existing release-policy approval.

## Ownership and lifecycle

Product master images may originate only from HTTPS `images.openfoodfacts.org`
sources. The server validates the initial URL, downloads through the existing
bounded SSRF-resistant cache (checked/pinned public IP, no credentials), validates
content and stores the cached image. OFF lookup/refresh behavior remains; no
custom product upload endpoint or camera/gallery controls remain on product edit.
Arbitrary external URLs and new local upload paths cannot be assigned as product
master images. Missing images use the existing inventory placeholders.

All new user photos belong to an explicitly selected stock entry. Several batches
of one product have independent collections. Each collection supports 12 photos,
at most 10 MiB input per photo and 60 MiB of normalized originals per live batch;
thumbnails add bounded overhead. Captions are optional (200 characters), purpose
is `general`, `expiry` or `scan`. Purpose is evidence metadata, never OCR output.

| Inventory operation | Photo ownership |
| --- | --- |
| Partial consume/discard | Remains with the original remaining batch; partial Undo creates a new batch with no copied photos |
| Full single consume/discard | Moves transactionally to the consumption record; original and thumbnail remain available to authenticated household members |
| Undo full consumption | Moves the same photo IDs/files to the new restored batch before removing the undo record |
| Bulk consumption | Retains photos with the consumption record, even when that operation is not undoable |
| Explicit batch deletion / bulk deletion | Retains photo metadata/files as an unassigned archive; existing delete is not an undoable operation |
| Move, correction, expiry edit | Keeps the collection on the same batch |
| Product merge | Stock/log IDs remain stable, so photos follow their existing batch/log; original product-name snapshot stays historical |
| Product deletion | Archives photos before deleting product-bound consumption logs; photos and legacy originals are not deleted |
| Individual photo removal | Deletes its active metadata and appends an activity record atomically; files await offline reconciliation |

Archived photographs are readable through their authenticated photo ID endpoint,
not silently attached to another batch or reused numeric stock ID. There is no
automatic archive retention deletion or arbitrary archive-to-batch reassignment.
Storage can therefore grow; monitor `/data` and decide any future retention policy
explicitly. Existing supported Undo never loses required media.

An additive immutable `stock_entries.batch_uuid` identifies each physical batch
lifetime despite numeric ID reuse. The UI captures it from stock listing/creation
and sends `X-Vorrat-Batch` on collection reads and writes. The server checks this
assertion against the selected batch under its transaction and rejects stale
intent with 409. It is not authentication or an arbitrary ownership selector.
Direct API callers may omit this optional precondition when intentionally addressing
the current numeric ID; clients retaining batch references should always send it.

## Storage, validation and security

Inventory revision `d820260001` follows `d620260001`. `batch_photos` holds generated
UUID IDs, optional stock/consumption references, product-name snapshot, caption,
purpose, normalized original SHA-256/size/dimensions and actual upload timestamp.
`legacy_product_images` preserves ambiguous product references and name snapshots
without an invented original actor/date/batch. Identity schema remains 4: users,
password hashes, preferences, sessions and integration tokens are untouched.

Persistent originals and thumbnails live directly under `/data/uploads` as
`batch-<generated UUID>.jpg` and `batch-<generated UUID>-thumb.jpg`. Filenames never
come from clients. Exclusive/no-follow creation, bounded regular-file reads and
symlink rejection protect media operations. Files are created mode 0600. Trust
the configured volume directory and its host administrators as before.

Actual content must match declared PNG/JPEG/WebP/GIF MIME. Existing decode limits
remain: 8192 maximum dimension, 16 million total decoded pixels, 32 animation
frames, 10 MiB input, two concurrent validation decoders. Photos are normalized
to JPEG with visual EXIF orientation applied; EXIF/GPS is stripped, and animated
inputs retain the first real frame. Thumbnails are generated once at at most
384 × 384 pixels. Collection listing reads metadata, not full-resolution pixels.

Explicit authorization allows household sessions only. All original, thumbnail,
legacy, listing and mutation APIs deny anonymous callers and integration tokens;
no new integration scope exists. Mutation CSRF/Origin checks and private/no-store
responses remain. `/uploads/batch-*` direct access is rejected: photo metadata is
authoritative for serving, including after removal. Frontend media URLs use the
credentialed client only for narrowly allowed paths on the configured origin;
redirects cannot move credentials to another server. Activity events expose only
photo IDs/purpose/source and historical product/batch snapshots, never captions,
original names, bytes, private paths, EXIF or authentication metadata.

## Atomicity and interrupted writes

Uploads/deletion use Issue #6's `BEGIN IMMEDIATE` writer reservation. Upload limits,
batch existence, stock consumption and ownership changes serialize across workers.
The original and thumbnail are written/fsynced under fresh names before the
metadata/activity transaction commits; the parent directory is fsynced on POSIX.
Handled pre-commit filesystem/DB failures roll back the mutation and remove newly
written files. Once a commit starts, an uncertain failure preserves files for
DB-aware reconciliation instead of risking deletion of a committed original.
A process/power failure before commit
may leave unreferenced generated files; it must not delete an existing original.
Committed metadata is the authority for filesystem reconciliation. A DB commit
whose acknowledgement is lost remains an uncertain successful upload: the client
refreshes the collection and never automatically repeats it. Inspect the refreshed
collection before explicitly retrying. This is not a distributed filesystem/DB
transaction or general idempotency service.

Offline reconciliation is explicit, never a background scheduler. Stop the
application and take a cold volume capture first:

```sh
python -m app.photo_maintenance --data /data --confirm-container-stopped
python -m app.photo_maintenance --data /data --confirm-container-stopped --quarantine
```

The first command reports eligible orphans and validates referenced originals'
digests/files. The second moves only unreferenced generated batch files older
than 24 hours to `/data/uploads/orphan-quarantine`. It respects active, undo,
archived, legacy and product references; it never deletes referenced originals.
Missing/corrupt references fail closed. Inspect/recover quarantine offline before
any separately authorized permanent deletion. Existing historical non-batch files
are intentionally not automatically garbage-collected. No production script is
run by development/CI.

## Legacy migration and rollback

Review correction A1 adds immutable product UUIDs. Fresh `d820260001` migrations
capture each legacy image's UUID at the original migration boundary. Additive
revision `d820260002` also accepts previous review builds: it backfills current
product lifetimes but leaves previously unbound legacy rows unassigned, because
numeric IDs may already have been reused. Those files/rows remain protected for
offline operator recovery, never guessed into the normal chooser. Choosers bind
to product UUID and legacy assignment validates the batch product UUID under the
writer lock. Deletion or merge does not transfer a legacy UUID to a new product
lifetime; existing batch attachments continue to follow their documented lifecycle.

OFF cache reclamation is deliberately deferred (review A2). The historical and
current cache writer uses the same filename scheme as ambiguous custom images,
and no durable per-file source ledger survives replacement/deletion. Even a
currently known OFF URL does not prove that an arbitrary unreferenced filename
was fetched after migration. The offline reconciler therefore quarantines only
its recognized batch-photo files, preserving every legacy/product reference;
it never sweeps old OFF-looking filenames. Monitor volume growth. Safe future
cache reclamation needs a durable provenance/digest registry before files become
unreferenced; no automatic destructive cleanup is introduced in this PR.

Old local product uploads and OFF caches share the same filename scheme and have
no reliable provenance marker. They are **all conservatively preserved** in
`legacy_product_images`, and removed only from master display. No file is deleted,
no stock entry receives an inferred photo, and no actor/time is fabricated.
An existing exact HTTPS OFF image URL is reliably identified by its source host
and stays on the master. Unknown external references are preserved in the DB for
operator recovery but are never fetched by the legacy UI. Malformed sources are
preserved conservatively too.

In a selected batch's Photos screen, expand Preserved legacy photos and explicitly
choose Copy to batch. Only a safe local protected image can be copied; its original
remains unchanged. The new batch attachment has the current validated actor/time,
source `legacy_assignment` and independent generated files. Migration is versioned,
transactional, repeatable and has no media filesystem side effects. User data,
relationships, activity, credentials and persistent paths survive.

Take a matched pre-upgrade cold **whole `/data` capture**. Downgrade refuses to
discard photo ownership/history. Roll back with that capture and the matching old
image, isolated validation and mandatory session/token revocation; reconcile later
writes separately. Never drop tables or lower schema markers manually.

## Mobile capture, scanner and offline behavior

Each batch has a discoverable Photos action. Camera, gallery and file selection
lead to a local preview with optional caption/purpose, explicit Attach, measured
upload progress, cancellation and errors. Thumbnails open a zoomable full image;
individual removal requires confirmation. All controls are localized in German
and English. Adding stock without photos uses the existing fast flow.

Synthetic mobile screenshots: [German](screenshots/issue8/issue8-batch-photos-de.png)
and [English](screenshots/issue8/issue8-batch-photos-en.png). The label is an explicit
test fixture, not a photograph of any household's production stock. Regenerate
with `SCREENSHOT_DIR` while running `test/batch_photos_test.dart` in the CI Flutter
container; the destination directory must exist.

Original barcode frame retention is a **device setting, off by default**. The
scanner requests the actual platform frame only when opted in. In Add mode it is
offered for the newly created batch, never merely a matching product or existing
batch. The user must explicitly attach it. Unsupported platforms returning no
frame produce no fabricated image. Cancelling scan/stock creation stores no photo.
Use/Open/Discard scanning does not retain a frame.

Frames awaiting confirmation stay in memory only. They are discarded on identity
or server transitions with the private navigation scope. Offline scan queues
retain only their existing origin/account-scoped barcodes, **not photo bytes**.
The UI explicitly says an offline frame was discarded and must be captured again
after creating a batch online. This avoids adding plaintext persistent image
queues; it is a documented limitation rather than silent delayed attachment.
No automatic photo upload can run later under a different account. Delayed API
responses retain identity-generation guards; upload retries are explicit.

## External recovery and acceptance

The existing [cold whole-volume procedure](external-backups.md) captures both
databases, uploads (including thumbnails/archives/quarantine) and extra state.
No backup engine or live SQLite/media copy assumption is introduced. Recovery
tests capture different same-product batches with separate photos, verify exact
original/thumbnail bytes and metadata/associations, preserve identity/preferences/
activity, revoke restored sessions/tokens offline and validate isolated access.
Real HTTPS proxy tests also exercise authenticated photo upload/read and token
denial. PR results record exact unit/widget counts and hosted CI evidence.

Before separately authorized deployment, manually verify:

1. Android/iOS camera permission denial, cancellation, gallery and file selection;
   desktop and PWA capture support; long captions and narrow German layouts.
2. Two batches of the same product with several different photos; thumbnail/zoom,
   expiry-label purpose, confirmed deletion and interrupted upload reconciliation.
3. Scanner opt-in/default-off, actual frame availability, cancelled creation and
   offline barcode-only queue notice; account/server switching mid-request.
4. Partial/full use/discard, Undo, bulk deletion, moves and product merges; no
   photo reassignment through recycled numeric IDs.
5. Upgrade a disposable legacy volume, inspect preserved photos and explicitly
   copy one to a chosen batch; rehearse cold recovery, revocation and rollback.
6. Monitor archive growth; rehearse offline dry-run/quarantine with a disposable
   orphan and confirm referenced original protection.

Automated simulated camera/picker tests and screenshots are not physical-device
acceptance. Native camera/PWA behavior, Synology runtime and centralized physical
Dockhand/Restic/Garage backup/restore acceptance remain outstanding for v2.0.0.
