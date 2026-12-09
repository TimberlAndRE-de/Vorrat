# Smart inventory (Issue #7, target v2.0.0)

Application version remains 1.3.1 until a separately authorized release. This work
is stacked on the batch-photo work; it neither publishes nor deploys an image.

## Local date assistance

Camera/gallery input while adding or editing a batch is an ephemeral draft.
Existing private batch photos can also be read. OCR never creates a product image,
retains a draft image, or saves a date automatically. The user selects a candidate,
corrects it if needed and explicitly confirms. Production dates and lot numbers
are not selectable expiry dates. Month/year labels require a manually chosen day;
slash dates can produce two candidates. Two-digit years mean 2000–2099 and are
shown as candidates, never applied implicitly. German and English numeric and
textual dates are supported. Recognition quality depends on lighting, rotation,
print quality and packaging; manual entry remains available on failure.

Existing-batch confirmation compares its lifetime UUID, previous date and date
kind, then changes the date and other edited fields atomically with household
activity. Use-by, best-before, unspecified expiration and unknown labels remain
distinct. Normal inventory edits retain their existing audit behavior. Cancellation,
account/origin changes and a different form target discard outstanding UI results.
An already accepted OCR worker can continue only until its execution bound.

The engine is local [Tesseract](https://tesseract-ocr.github.io/tessdoc/Home.html),
Apache-2.0, with German/English integer `tessdata_fast` models (Apache-2.0).
[Pinned sources, sizes and SHA-256 values](../backend/ocr-models.json) are checked
during the Docker build; their license is shipped in `/app/ocr-data/LICENSE`.
The system Leptonica dependency uses BSD-2-Clause; Alpine package dependencies
retain their upstream licenses. No paid service, external AI, new Python/Dart
package, Redis, broker or database server is introduced. Tesseract was selected
over larger neural OCR stacks for its CPU-only deployment and small fast models;
browser-only OCR would require large per-device downloads and varying PWA support.

Authenticated, CSRF-protected session requests alone can use OCR. Integration
tokens cannot read images or run OCR. The worker validates MIME and decoded image
budgets, normalizes orientation, and limits its largest edge to 2200 pixels.
Input is capped at 10 MiB, existing image validation at 16 megapixels/8192 edge/32
frames, CPU at 8 seconds, wall time at 12 seconds, address space at 384 MiB and
output file at 1 MiB (only 16 KiB is parsed). There is one worker at a time across
processes, one OpenMP thread, and no inventory writer reservation while it runs.
The separate worker has no network task; temporary files have a private temporary
directory and are removed after the request. Resource exhaustion fails closed
and leaves manual inventory operations available.

Synthetic Linux measurements: Tesseract 5.5.1 read a 1000×220 label in 1.376 s,
worker peak RSS 50,824 KiB; the two models total 5,638,524 bytes. An identical
Alpine/Python image comparison measured 22,295,928 bytes without OCR versus
39,641,249 with engine/models: +17,345,321 bytes (16.54 MiB). This isolates OCR
from application layers. Full-image size and idle API memory are recorded by CI.
There is no idle OCR process, scheduler or notification polling timer. These are
synthetic runner measurements, not Synology performance acceptance.

## Structured barcode assistance

Ordinary EAN/UPC and QR codes do not imply an expiry date. Explicit GS1 prefixes
`]d2`, `]C1`, parenthesized AI notation, or DataMatrix/Code128 with FNC1 can carry
GTIN (01), lot (10), production date (11), best-before (15) and expiration (17).
See the [GS1 application identifier reference](https://ref.gs1.org/ai/).
GTIN check digits, field lengths and supported AIs are validated. Day 00 stays
month precision. Unknown/malformed AIs fail rather than guessing. Lot data is
displayed as assistance, not automatically stored. Canonical GTIN representations
are matched against primary and alternate local barcodes before OFF lookup;
conflicting local owners require resolution. Existing offline queues and scan
modes remain; a short camera duplicate guard does not limit manual entry.
Camera symbology/FNC1 delivery varies by browser/device scanner, so explicit
manual structured input remains supported. Physical camera/PWA acceptance is open.

## Notifications and persistence

Household notification enablement defaults off. Existing household/product expiry
horizons and product low-stock thresholds are reused. Personal enablement and
category switches default off for delivery and are stored separately per account
in the identity database. Every household member may configure their own choices;
integration tokens see only the shared inventory feed, never personal preferences.

Conditions are evaluated on explicit feed/summary requests in UTC, with no server
scheduler. Expired means before today; today is expiring. Opened shelf-life can
shorten the date and is identified explicitly. At most 5000 batches and 1000
threshold-bearing products are evaluated; larger inventories receive 503 instead
of a misleading incomplete feed. Summary output is capped at 1000 and signals
truncation. There are no automatic stock changes.

The feed persists condition episodes and immutable payload snapshots in SQLite.
Repeated reads/restarts return the same event UUID, not a new notification.
Resolution closes the episode; a new condition, date correction, threshold change
or restock can rearm it. Transactional revision markers catch restocks/date edits
that occur entirely between pulls. Restocking while still below threshold rearms
once; ordinary consumption does not repeatedly rearm an active low-stock event.
Expiry progresses to a separate expired episode at UTC midnight on the next pull.
Each user/token acknowledges independently and idempotently. Old inactive events
and receipts remain; no automatic destructive retention is introduced. Historical
snapshots can show an earlier quantity/name; the summary gives current values.

Migration `d720260001` adds date-kind fields, household enablement and four
notification tables. Identity schema 5 adds account-owned notification preferences.
Existing users, sessions, tokens, images and all inventory rows remain. Existing
tokens gain no scopes. Undo preserves the batch's date kind. All persistent state
remains under the existing `/data` paths; transient OCR work is under `/tmp`.
Use the existing clean-stop whole-volume external backup procedure. Recovery
tests compare inventory/identity rows, photos, notification events, preferences and
receipts, then revoke restored credentials before network exposure. Rollback uses
the previous image plus its complete pre-upgrade isolated volume snapshot; do not
attempt schema downgrade or copy only live SQLite files. No in-app restore exists.

## Acceptance still required

- Independent review of both stacked Draft PRs and their successful full CI.
- Synology amd64 / Docker Engine 20.10.3 OCR latency and idle/peak memory.
- German/English mobile, desktop and installed PWA camera permission, FNC1,
  cancellation, offline queue and identity/server transition checks.
- Import/configure the inactive n8n example, test a real idempotent downstream
  receiver, retries, pagination and timezone policy; no workflow was activated here.
- Physical Dockhand/Restic/Garage backup and restore, filesystem permissions and
  credential revocation acceptance remain open. No production data was accessed.

No additional production Compose service, port, mount, secret or scheduler is
required. Existing port 8099, `/data`, reverse-proxy security and `restart: "no"`
remain. No deployment configuration was changed.
