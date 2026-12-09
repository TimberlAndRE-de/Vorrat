# Technical and architectural audit

Exact baseline: `971d723280dd0f15515ed4c1a03e0c60b933fc0c`. Findings below include inherited catalog/stock/CSV behavior and new-feature interactions. No fixes were made.

## Architecture assessment and coverage

FastAPI routers use explicit schemas, a centralized deny-by-default boundary and two SQLite stores. Flutter uses Provider, a shared credentialed client, identity generations and per-account preferences. These are maintainable choices for one household; a rewrite, message broker or new database server is not warranted.

The audit traced product create/edit/merge/delete, alternate codes, category/location CRUD, stock single/bulk changes, CSV, consumption/report/export/Undo, shopping completion/restock offers, family history, settings, notifications and photo lifecycle. Named CRUD/shared-setting changes are not currently ledger events; the atomicity claim applies to instrumented stock/product/shopping/photo mutations, not an exhaustive audit log of every configuration edit. Existing tests inject activity failures and exercise serialized/concurrent writers. A new probe additionally demonstrates that serialization does not prevent stale intent (TECH-001).

Foreign keys are enabled per connection in both stores. `BEGIN IMMEDIATE` serializes inventory mutations; the identity store separately serializes last-admin, revocation and schema operations. There is deliberately no distributed transaction. An already authorized in-flight inventory operation is not proven atomically cancellable by a later identity-store revocation; no post-revocation credential re-use bypass was reproduced. Match cross-store recovery by clean-stopping the complete `/data` volume.

Migration review covered the Alembic chain, identity v2→v5, account UUIDs, batch/product UUID backfills, legacy image provenance and notification schema. UUIDs remain app-generated and unique; migrated columns rely on backfill/application invariants where SQLite DDL leaves them nullable. No destructive migration was added in this audit. Normal media/legacy chooser UUID protections and conservative unbound legacy handling survive prior fixes; they do not protect the ordinary mutations in TECH-001.

Batch media uses normalized EXIF-free JPEGs, exclusive creation, descriptor-based reads, directory/file fsync, transactional metadata/activity and preservation on uncertain commit. Full/partial consume, Undo, deletion archives and merges are exercised by existing tests and cold recovery. Offline maintenance validates referenced originals/digests before moving only old, provably orphaned generated batch files; it does not sweep ambiguous OFF/legacy caches. Thumbnail presence/size is checked; its bytes do not have a separate expected digest in the live photo table. Media corruption beyond the exercised integrity/copy checks is not claimed to be fully detected. Global archive/history growth remains an operator capacity concern, not justification for destructive automatic cleanup.

OCR is offloaded and bounded; candidates require confirmation and lifetime/previous-state checks. Parser/GS1 tests cover DE/EN formats, ambiguity, month precision, production/lot exclusions, GTIN normalization and malformed structures. No new OCR correctness defect was demonstrated beyond the date-kind/CSV/UI interactions below. Previously reviewed positive-correction/merge restock rearming remains fixed; all 19 existing regressions passed. Stable episode UUIDs and per-consumer receipts remain persistent/idempotent. Notifications use UTC; normal stock/history/client relative-day calculations can use system/client-local calendars, so intended local-day behavior must be explicitly accepted (REL-001), not inferred from a 06:00 Berlin schedule.

Performance evidence is reproducible and separated from NAS acceptance. At 100/1000/5000 batches the benchmark measures ORM loads, SQL counts, keyset activity pages, notification materialization/rearming and SQLite allocated pages. Activity paging uses its time index and returned quickly in these runs; no activity-page N+1 defect was demonstrated. Stock query counts are small but object loading is unbounded by page size; changed notification criteria do produce N+1 SQL (TECH-008). The real OCR resource fixture, final image footprint and runtime memory are in test-results.md. No live OFF latency benchmark or long-duration NAS soak was attempted.

Error handling is strongest at auth/media boundaries and less consistent in inherited CRUD (TECH-007). Some comments/imports still describe removed product uploads, single-user assumptions or retired behavior. Clean those after correctness work; retain the simple centralized policy/client/transaction design. This audit does not recommend an enterprise architecture or new infrastructure.

## TECH-001 — Stale numeric-ID writes can change a replacement batch or undo another consumption

**Severity:** High · **Confidence:** High · **Status:** confirmed · **Block v2.0.0:** Yes

**Component:** Stock mutations, product lifetimes, Undo and concurrent editing

**Source:** [backend/app/routers/stock.py:605](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/routers/stock.py#L605), [backend/app/routers/stock.py:634](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/routers/stock.py#L634), [backend/app/routers/stock.py:649](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/routers/stock.py#L649), [backend/app/models.py:253](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/models.py#L253), [frontend/lib/state/stock_provider.dart:355](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/frontend/lib/state/stock_provider.dart#L355)

**Description:** Stock PATCH/consume/delete and Undo identify their target by recyclable integer only. The batch UUID already used by OCR/photo flows is not enforced by ordinary stock mutations, even when supplied as a header. A stale absolute amount also overwrites a concurrent consumption of the same lifetime. Serialized writers prevent simultaneous SQL corruption but cannot validate stale client intent.

**Evidence:** evidence/reproductions.jsonl: stale_batch_patch, stale_batch_consume, stale_batch_delete, stale_undo, lost_update

**Reproduction:**

1. Create a batch, retain its ID/UUID, consume it completely, then create another product/batch; SQLite reuses the batch integer.
2. PATCH/consume/delete using the old integer and old X-Vorrat-Batch header: the replacement is modified.
3. Consume, Undo, consume the restored portion, then retry the original Undo ID: the new consumption is undone.
4. Separately load amount 2, consume 1 from another client, then save an old form containing amount 2.

**Expected:** Reject replaced lifetimes and conflicting snapshots; a retry must not affect a different operation.

**Actual:** Replacement PATCH returns 200 with amount 9; stale consume returns 200; stale delete returns 204. Reused Undo ID returns 201. The stale form changes remaining quantity 1 back to 2.

**Impact:** Unintended consumption, removal or resurrection of another household item and incorrect audit intent. This is an authorized shared-household integrity defect, not unauthorized cross-household access.

**Recommended remediation:**

- Require stable lifetime assertions for ordinary single/bulk product and stock mutations, not only media/OCR.
- Use a non-recycled Undo operation identity and explicit replay semantics.
- Add an optimistic revision/expected-state precondition for absolute quantity edits; reject conflicts with a refresh/review path.

**Suggested regression tests:**

- Recycled IDs for PATCH/consume/delete/bulk/Undo and stale product actions.
- Two-client edit/consume races and retries after a lost response; preserve atomic activity and photo ownership.

**Estimated effort:** 2–4 development days plus concurrency/UI regression review (indicative, not a commitment).

**Related existing issues:** #6, #8, #7

## TECH-002 — Merges and unit edits reinterpret stock quantities without conversion

**Severity:** High · **Confidence:** High · **Status:** confirmed · **Block v2.0.0:** Yes

**Component:** Products, stock totals, prices and Undo

**Source:** [backend/app/routers/products.py:436](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/routers/products.py#L436), [backend/app/routers/products.py:309](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/routers/products.py#L309), [backend/app/routers/stock.py:649](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/routers/stock.py#L649)

**Description:** A merge repoints stock to the keeper without checking quantity_unit. Live stock has no unit snapshot, and an ordinary product unit edit re-labels all remaining quantities. Undo reconstructs an old amount against the current product unit, despite the consumption log retaining the original unit.

**Evidence:** evidence/reproductions.jsonl: merge_units, unit_edit_and_undo

**Reproduction:**

1. Create 2 kg for one product and 3 pcs for another, then merge the first into the second.
2. Separately consume 1 kg from 2 kg, change the product unit to pcs, then Undo.

**Expected:** Require compatible units or an explicitly reviewed conversion that consistently adjusts quantities, per-unit prices and thresholds; preserve Undo semantics.

**Actual:** Merge returns 200 and displays 5 pcs. The unit-edit/Undo sequence displays 2 pcs without any conversion or warning.

**Impact:** Inventory totals, low-stock conditions, costs and restored stock can silently acquire the wrong physical meaning.

**Recommended remediation:**

- Reject incompatible-unit merges by default.
- Define an explicit unit-correction/conversion policy for existing stock and outstanding Undo records; validate all affected values atomically.

**Suggested regression tests:**

- kg/pcs rejection; deliberate kg/g conversion if supported; price/threshold conversion; unit edit with live stock and pending Undo.

**Estimated effort:** 1–3 days for rejection/preconditions; explicit conversion needs a separate design (indicative, not a commitment).

**Related existing issues:** #7, #6, #8

## TECH-003 — CSV export/import loses use-by date semantics

**Severity:** Medium · **Confidence:** High · **Status:** confirmed · **Block v2.0.0:** Yes

**Component:** Stock CSV contract

**Source:** [backend/app/routers/stock.py:162](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/routers/stock.py#L162), [backend/app/routers/stock.py:307](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/routers/stock.py#L307), [backend/app/schemas.py:110](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/schemas.py#L110)

**Description:** The stock CSV preserves the printed date and opened state but omits expiry_kind. Reimport of a use_by batch silently defaults to best_before. This is an inherited CSV feature interacting with the new date-kind feature.

**Evidence:** evidence/reproductions.jsonl: csv_date_kind

**Reproduction:**

1. Set a batch date to 2028-02-29 and kind use_by.
2. Export stock CSV and import that file into an isolated copy or fresh fixture.
3. Compare the imported date and kind.

**Expected:** Round-trip both date and kind; legacy files without the new column may retain a documented compatible default.

**Actual:** The CSV has no expiry_kind column; the imported row is best_before while the original is use_by.

**Impact:** A safety-relevant label distinction is silently weakened during a legitimate CSV transfer. CSV remains export/import, not a backup format.

**Recommended remediation:**

- Add a validated optional expiry_kind column to export/import; retain old-file compatibility and reject unknown nonempty kinds.

**Suggested regression tests:**

- Round-trip best_before/use_by/expiration/unknown, opened shelf-life and legacy CSVs, including failed-row/transaction behavior.

**Estimated effort:** 0.5–1 day (indicative, not a commitment).

**Related existing issues:** #7, #3

## TECH-004 — Low-stock equality differs between notifications, statistics and shopping

**Severity:** Medium · **Confidence:** High · **Status:** confirmed · **Block v2.0.0:** Yes

**Component:** Shared low-stock policy

**Source:** [backend/app/notifications.py:47](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/notifications.py#L47), [backend/app/routers/stats.py:31](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/routers/stats.py#L31), [frontend/lib/state/stock_provider.dart:46](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/frontend/lib/state/stock_provider.dart#L46)

**Description:** Existing statistics, grouped UI and add-low-stock use amount <= threshold; notification conditions use amount < threshold. The same saved setting therefore produces contradictory results across everyday and n8n workflows.

**Evidence:** evidence/reproductions.jsonl: threshold_equality

**Reproduction:**

1. Set stock amount and low-stock threshold both to 2.
2. Enable household/personal notifications.
3. Read statistics/feed and invoke add-low-stock.

**Expected:** One explicitly defined boundary policy reused consistently, or a clearly separate user-visible setting.

**Actual:** Statistics reports one low-stock product and shopping queues it; the notification feed is empty.

**Impact:** Users see a low-stock warning but scheduled notification delivery omits it at the boundary.

**Recommended remediation:**

- Choose/document the intended equality policy and share it across statistics, shopping, notification and frontend grouping.

**Suggested regression tests:**

- Below/equal/above threshold, zero stock, decimal quantities and all read/summary/shopping consumers; keep rearming/ack tests intact.

**Estimated effort:** 0.5–1 day (indicative, not a commitment).

**Related existing issues:** #7

## TECH-005 — Remote product-image retrieval holds the inventory writer reservation

**Severity:** Medium · **Confidence:** High · **Status:** confirmed · **Block v2.0.0:** No

**Component:** Product save, SQLite contention, OFF image caching

**Source:** [backend/app/activity.py:35](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/activity.py#L35), [backend/app/routers/products.py:286](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/routers/products.py#L286), [backend/app/routers/products.py:102](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/routers/products.py#L102)

**Description:** The inventory dependency acquires BEGIN IMMEDIATE before create/update reads. Product saving then performs DNS, redirects, network reads and image validation before committing. The fetch has per-I/O timeouts, not one total wall deadline, so external delay occupies the household-wide writer slot.

**Evidence:** evidence/reproductions.jsonl: remote_image_writer_lock; controlled paused fetch rejects a separate SQLite writer after approximately 0.1 s

**Reproduction:**

1. Use the supplied file-backed SQLite probe with a barrier in the remote-image fetch.
2. While saving is paused in the fetch, attempt BEGIN IMMEDIATE on a separate connection.

**Expected:** Network/decode work should finish before taking the shared writer lock; revalidate identity/state once the lock is acquired.

**Actual:** The unrelated writer receives database-is-locked while the remote fetch is paused. OCR correctly avoids this reservation; product images do not.

**Impact:** A slow CDN can stall corrections, consumption, uploads and household activity writes; after the configured 15-second database wait other mutations can fail busy.

**Recommended remediation:**

- Stage a bounded image fetch outside the inventory write transaction, then recheck product UUID/version and commit metadata/files safely.
- Add a total fetch deadline and preserve uncertain-commit/orphan safety.

**Suggested regression tests:**

- Slow/dripping controlled response plus simultaneous consume/correction, stale product after fetch, disk failure and uncertain commit.

**Estimated effort:** 1–2 days (indicative, not a commitment).

**Related existing issues:** #2, #8

## TECH-006 — Activity product filters conflate different product lifetimes

**Severity:** Medium · **Confidence:** High · **Status:** confirmed · **Block v2.0.0:** No

**Component:** Family activity history and filtering

**Source:** [backend/app/routers/activity.py:63](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/routers/activity.py#L63), [backend/app/models.py:300](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/models.py#L300)

**Description:** Activity snapshots preserve original names, but product filtering/options group solely by recyclable product_id. The newly added product UUID is not recorded on the ledger. Deleting and recreating a product can make its filter include unrelated old history.

**Evidence:** evidence/reproductions.jsonl: activity_lifetime

**Reproduction:**

1. Create and delete Synthetic old lifetime with no stock.
2. Create Synthetic new lifetime; confirm the same integer and a different UUID.
3. Filter /api/activity by the new product ID and inspect product options.

**Expected:** Filter and label history by immutable product lifetime; uncertain old rows must not be assigned invented ownership.

**Actual:** The new-product filter contains both old and new names; options choose the latest snapshot per integer.

**Impact:** Misleading household history and investigation/export filters. Existing snapshots are retained; this does not change current stock.

**Recommended remediation:**

- Record product lifetime identity in future ledger events and use it in filters/options; preserve historical uncertain rows conservatively.
- Coordinate the stale-object work in TECH-001 without rewriting old attribution.

**Suggested regression tests:**

- Delete/reuse and merge-history filters; legacy events without provable lifetime; no actor UUID regression.

**Estimated effort:** 1–2 days including additive migration/API compatibility review (indicative, not a commitment).

**Related existing issues:** #6, #8

## TECH-007 — Explicit null for required PATCH fields reaches database errors

**Severity:** Low · **Confidence:** High · **Status:** confirmed · **Block v2.0.0:** No

**Component:** Request validation and error contract

**Source:** [backend/app/schemas.py:43](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/schemas.py#L43), [backend/app/routers/stock.py:617](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/routers/stock.py#L617)

**Description:** Optional PATCH models distinguish omitted fields with exclude_unset but also accept explicit null for nonnullable fields. For example amount:null is applied to StockEntry and fails the database constraint rather than being rejected as client input.

**Evidence:** evidence/reproductions.jsonl: null_amount

**Reproduction:**

1. PATCH an existing /api/stock/{id} with JSON {"amount":null}.

**Expected:** Return a sanitized 422/400 without attempting an invalid write; retain legitimate nullable date/location clearing.

**Actual:** A database IntegrityError is raised (a live server returns 500). The transaction rolls back and the original amount remains intact.

**Impact:** Misleading server-error feedback and avoidable error logs; no data loss was demonstrated.

**Recommended remediation:**

- Validate explicit null per field and audit analogous product/stock nonnullable updates; do not forbid null for intentionally clearable fields.

**Suggested regression tests:**

- Omitted versus null versus valid values for required and nullable fields, with unchanged inventory/activity after rejection.

**Estimated effort:** 0.5–1 day (indicative, not a commitment).

**Related existing issues:** No exact existing issue identified; do not create an issue without owner direction.

## TECH-008 — Limited stock reads load all rows; notification rearming produces N+1 SQL under a writer lock

**Severity:** Medium · **Confidence:** High · **Status:** confirmed · **Block v2.0.0:** No

**Component:** Larger-inventory performance and storage

**Source:** [backend/app/routers/stock.py:111](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/routers/stock.py#L111), [backend/app/notifications.py:66](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/notifications.py#L66), [backend/app/notifications.py:55](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/notifications.py#L55)

**Description:** Stock pagination is applied after loading/sorting matching ORM objects. Product-filter query plans scan stock_entries without a product_id index. Notification synchronization queries each previous event separately when criteria change and holds BEGIN IMMEDIATE throughout.

**Evidence:** evidence/benchmarks.json: 100/1000/5000 batches, ORM load counts, statement counts, timings, query plans and allocated SQLite pages

**Reproduction:**

1. Run evidence/benchmark.py offline in the pinned baseline image.
2. Compare limit=25 ORM rows loaded at each dataset size.
3. Change the shared expiry horizon after materializing events, then synchronize again.

**Expected:** Bound work in proportion to returned data where semantics allow; batch event updates and keep writer reservations short.

**Actual:** At 5000 batches, limit=25 still loads 5000 rows; horizon rearming executes 20,006 statements and takes about 4.8 s in the in-memory synthetic run. See raw measurements for exact timings.

**Impact:** Latency and contention grow with household size/history. This is measured runner behavior, not a NAS forecast; small datasets were fast.

**Recommended remediation:**

- Profile SQL before changing pagination; preserve effective-expiry filtering/sorting when moving work into SQL.
- Add justified stock foreign-key/filter indexes and batch previous-event reads/updates.
- Set a measured NAS latency/storage budget; retain conservative archival policy rather than adding destructive cleanup.

**Suggested regression tests:**

- Correct pagination under opened shelf-life, query-count budgets, concurrent writer latency and large event-history/rearming benchmarks.

**Estimated effort:** 2–4 days for targeted query changes and performance regressions (indicative, not a commitment).

**Related existing issues:** #7, #6, #8

## TECH-009 — Deleting an out-of-stock product silently removes its consumption history

**Severity:** High · **Confidence:** High · **Status:** confirmed · **Block v2.0.0:** Yes

**Component:** Destructive product deletion and historical reports

**Source:** [backend/app/routers/products.py:496](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/routers/products.py#L496), [frontend/lib/l10n/app_en.arb:396](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/frontend/lib/l10n/app_en.arb#L396)

**Description:** The backend deliberately bulk-deletes the product consumption log when deleting an empty product. The UI confirmation mentions deleting the product and blocking live stock, but does not disclose loss of consumption/waste history or outstanding Undo. Family activity remains, which can misleadingly suggest historical reports were preserved.

**Evidence:** evidence/reproductions.jsonl: product_delete_history

**Reproduction:**

1. Consume/spoil the last 2 units of a product.
2. Verify its row appears in the consumption report.
3. Delete the now-empty product through the normal confirmed operation, then revisit the report/CSV.

**Expected:** Preserve historical reporting with a snapshot/tombstone, or obtain informed explicit approval for a clearly disclosed destructive history purge.

**Actual:** DELETE returns 204; consumption rows drop from 1 to 0. The regular confirmation does not mention history loss.

**Impact:** Irrecoverable report/export data loss without an external backup; past waste/usage totals change after ordinary catalog cleanup.

**Recommended remediation:**

- Prefer retained historical snapshots or product tombstones with safe FK semantics.
- If purge remains a product decision, disclose its exact effect, require explicit confirmation and offer export; obtain owner acceptance.

**Suggested regression tests:**

- Delete an exhausted product with used/spoiled logs and pending Undo; verify chosen retention/reporting policy, audit attribution and archived photo preservation.

**Estimated effort:** 1–3 days depending on retention policy/migration (indicative, not a commitment).

**Related existing issues:** #6, #3
