# Package A: Inventory integrity and historical records

Candidate implementation for independent review, not independent acceptance or release authorization. Original audit PR [#27](https://github.com/TimberlAndRE-de/Vorrat/pull/27), evidence commit `d6318a7f34362226660ce59624675414f728062c`, and its NO-GO assessment remain unchanged.

Base: develop `971d723280dd0f15515ed4c1a03e0c60b933fc0c`. Branch: `fix/v2.0.0-audit-integrity`. Exact final HEAD and hosted CI are recorded in the Draft PR description. Application version remains 1.3.1.

## TECH-001: Captured intent, serialization and retry semantics

Existing product, batch and shopping mutations require an explicit client snapshot. `X-Vorrat-Objects` is a bounded JSON object such as `{"stock:7":["batch-uuid",4]}`. The UUID is the immutable lifetime and 4 is the observed revision. Missing assertions return 428, malformed assertions 400, replaced/deleted lifetimes or changed revisions 409, absent numeric targets 404. Assertions are checked inside the existing SQLite `BEGIN IMMEDIATE` transaction before writes. Canonical route authorization still rejects alternative spellings; session/token policy is unchanged.

New stock and linked shopping items include `product_uuid` and `product_revision` alongside `product_id`. Merge includes `into_product_uuid` and `into_revision`; the source is pinned by the header. Bulk stock bodies include `targets` mapping every intended ID to its UUID/revision; all targets are checked before any mutation or activity. Clearing completed shopping items removes only the explicitly captured set and rejects any changed member atomically.

First-party callers pass rendered/captured objects. They never GET a fresh UUID to authorize a stale action. Selection snapshots are captured before confirmation dialogs. Forms retain controllers after failures. A revision conflict permits a separate read-and-review dialog; only explicit confirmation adopts the reviewed revision, and Save is a separate subsequent action. Lifetime, parent and unit changes cannot be adopted this way. Requests remain subject to the existing account/server generation guard.

Photos require their existing batch UUID header for mutation, and OCR confirmation additionally requires the observed batch revision. OCR results carry that revision. Read-only recognition does not reserve the inventory writer.

Consumption responses return an `operation_uuid`. Undo requires `X-Vorrat-Operation` matching that UUID. Consumption records are retained as durable idempotency receipts with `undone` and `restored_batch_uuid`: retries return the same surviving restored batch; if it is gone, return 409 without recreating stock. Recycled numeric operation IDs cannot authorize an old intent. The UI forgets Undo receipts on identity/server reset. Restore preserves quantity, unit, dates/kind, price, location lifetime and photos; a missing/replaced location, deleted/merged product or unknown legacy provenance refuses restoration. Undone records do not count as consumption/waste.

## TECH-002: Conservative unit policy

Merge requires exactly equal unit strings; no conversions or normalization assumptions. The UI explains incompatible units before the destructive confirmation. Unit edits refuse stock, any consumption/Undo history, shopping quantities, thresholds, target stock or default consume amounts. An empty, unconfigured product can be corrected explicitly. Per-unit prices are protected by their stock/history association. CSV cannot apply a row with a different unit to an existing product. Failed requests leave quantities and activity unchanged.

## TECH-009: Historical retention

Deletion creates a product tombstone, clears barcode claims and removes it from the active catalog/statistics/notifications. It retains consumption, waste, activity, media and the original product UUID. Linked shopping items become named/unit-preserving free text. Merge transfers live stock/shopping and barcode aliases only; original consumption records keep their source product. New history snapshots the original product UUID/name/unit/price and existing attribution/activity. No automatic history purge is introduced. Archived photo access remains session-only.

## TECH-006: Lifetime-aware activity

Future activity records include product UUID. Product options and filters use UUID, including deleted/merged lifetimes. Numeric-only product filters return 428. Old rows remain NULL because previous merges/renames cannot be reconstructed reliably; the UI exposes an explicit unknown historical identity option. Legacy consumption similarly exposes unknown product UUID while retaining available linked names, original unit snapshots and timestamps. No actor, product lifetime or original name is fabricated.

## Migration and compatibility

Additive transactional inventory migration `e020260001` adds revisions, tombstones, shopping/operation/location UUIDs, Undo receipts/location lifetime and historical product identity. Repeated upgrade retains generated identities. Existing data columns and files remain intact; identity schema/session policy/token scopes do not change. Destructive downgrade is refused: rollback requires the matching old image and verified pre-upgrade whole-/data capture.

Old read-only integrations remain compatible. Older clients which omit assertions can no longer mutate existing inventory; deploy the matching frontend/backend together. This fail-closed change is intentional. CSV remains import/export rather than backup. Legacy Undo with uncertain product provenance is explicitly unsupported; its record remains readable. A restored batch may subsequently change; retry never creates a replacement batch.

Regression semantics tests use a test-only request adapter to represent freshly rendered legacy callers. New raw contract tests disable that adapter and verify missing, stale and mismatched assertions directly. Authorization checks still execute normally. External recovery uses explicit snapshots and verifies operation replay after offline capture/revocation.

## Validation

Local validation on the Package A tree: backend 468 passed; complete frontend 166 passed plus two focused DE/EN conflict tests passed; strict Flutter analysis and localization complete; release/security policy 59 passed. Linux/amd64 production build and archive source/version/config validation passed (config `sha256:062e1f55ed63629e8f99e018e8deceba990b0d6a3d86ad910bb30334a55e32d9` at application commit `c1de223f0a2d56242e9cba22a32a9e1e2a2a623f`). All 34 locked production dependencies match. Trivy HIGH/CRITICAL gate, actionlint, actual bounded OCR, local schema2/gzip registry immutability tests, authenticated runtime/health/persistence/Compose smoke, HTTPS reverse-proxy tests and cold whole-volume recovery/revocation/replay tests passed.

First hosted run `48392983431` passed backend/frontend and the Docker build, policy, dependency, vulnerability, runtime and startup-preservation checks. Recovery then exposed a test fixture variable collision (`r` no longer held login JSON). The correction stores login identity explicitly and preserves every existing assertion and every added fixture check. Local recovery passed after correction. The final successful hosted run is linked in the Draft PR description. Physical Synology/Docker 20.10.3, bind-mount ownership, camera/PWA/browser accessibility, n8n and Dockhand/Restic/Garage acceptance remain outstanding (REL-001). Production `/volume1/docker/vorrat2:/data`, port 8099 and `restart: "no"` are unchanged. Only synthetic data is used.
