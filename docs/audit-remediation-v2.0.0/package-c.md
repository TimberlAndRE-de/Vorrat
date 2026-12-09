# Package C: Security, performance and runtime robustness

Base: Package B `0b4a7ccd178884564a6624f793b1303e414a6687`. Branch `fix/v2.0.0-audit-hardening`. Exact final HEAD and hosted CI are recorded in the Draft PR. Original audit [#27](https://github.com/TimberlAndRE-de/Vorrat/pull/27), evidence `d6318a7f34362226660ce59624675414f728062c` and its NO-GO recommendation remain immutable. Version remains 1.3.1.

## SEC-001: External metadata

OFF requests stream at most 128 KiB of wire and decoded data, request only needed fields, validate JSON content type/UTF-8/object shape, bound field lengths and reject malformed/nonfinite/inappropriate quantities. Gzip/deflate decoding uses an explicit bounded output buffer; unsupported encodings and truncated streams fail closed. Requests, retries and backoff share a ten-second total deadline. Only a genuine 404 or well-formed status-zero response is a cacheable miss. Malformed/transport/deadline failures return sanitized OffLookupError and are never cached as unknown products. Redirect following and environment credentials/proxies remain disabled; no browser cookies or Authorization headers enter OFF requests.

## TECH-005: External image work and writer reservations

Product create/update stages bounded DNS, pinned-address HTTPS requests, manual revalidated redirects and image validation before acquiring the inventory writer. A bounded two-worker executor and eight-second request deadline prevent an unbounded queue. Native resolver/decoder work can outlive a timed-out wait only inside those bounded workers, with no file/DB publication. Optional image fetch failures preserve the existing best-effort no-hotlink behavior. Encoded image HTTP bodies are refused rather than permitting an unbounded decompressor; requests ask for identity encoding. Existing public-address, TLS SNI, redirect, downgrade and image-content controls remain authoritative.

After staging, the read snapshot is rolled back/expired, `BEGIN IMMEDIATE` is acquired, and captured product UUID/revision, references, barcode and unit rules are revalidated. Stale/deleted/merged/replaced products cannot receive staged bytes. New uniquely named files use exclusive creation, mode 0600 and file/directory fsync before metadata commit. Referenced or potentially committed files are never deleted on commit uncertainty. Existing explicit offline reconciliation remains the cleanup path; no automatic purge is added. OFF refresh is read-only without a writer reservation and rechecks the captured product snapshot after awaiting metadata.

Controlled barrier tests prove another household writer proceeds during a delayed image fetch and verify rename/delete/merge/replacement rejection, bounded waits and a genuinely committed-but-lost response retaining its file. Captured-state, actor/activity and shared-household guarantees remain intact.

## TECH-007: Null versus omission

PATCH schemas reject explicit null for nonnullable product name/unit/nonspoil fields, stock amount/kind, shopping amount/done, and global currency/horizon/notification enablement before SQL. Omitted fields still remain unchanged. Intentional clearing of nullable image, date, location, price and other optional fields is retained. Named entity writes already reject null names. Tests verify controlled 422, unchanged activity and successful clearing separately.

## TECH-008: Targeted query work

Stock filtering, null-last effective-expiry/id ordering and pagination run in SQLite before ORM construction. The SQL expression is exhaustively compared with the Python reference over missing/old/leap/far-future dates and legacy negative/zero/positive shelf lives, including calendar saturation. A limit of 25 loads only 25 entries; full exports still intentionally load the requested complete inventory.

Notification evaluation batches only previous events that must actually be deactivated, and bulk-inserts new event rows, preserving episode criteria, sequence ordering, consumers and acknowledgements. Unchanged feeds do not load prior event bodies. Additive transactional migration `e020260002` adds measured indexes for product stock references, active notification states and product-lifetime/time activity pages. A forced DDL failure rolls back every new index and leaves data/version unchanged. Destructive downgrade remains refused in favor of a matched pre-upgrade whole-data capture.

See [benchmarks](benchmarks/README.md) for identical before/after datasets, query calls and parameter sets, latency, approximate writer-reservation duration, Python/RSS memory, query plans and storage overhead. The benchmark uses the actual production `autoflush=False` policy; original audit numbers using default Session autoflush are preserved as reference, not conflated with this run. No physical NAS performance is claimed.

## SEC-002: Candidate, not production activation

[Runtime hardening](../runtime-hardening.md) and `deploy/compose.hardening.candidate.yml` provide an explicit UID/GID, no-capabilities/no-new-privileges/read-only-root candidate with bounded temporary storage. The production image's default UID and actual production configuration remain unchanged because bind-mount ownership is unverified. Activation is deliberately deferred to authorized physical tests; this finding remains **Partially remediated**, not independently accepted. The nonroot runtime/recovery test uses only generated synthetic volumes. OCR resource limits and this candidate are not a complete OS sandbox.

## Integration validation

CI retains every previous gate and adds a pinned original-v1.3.1 → baseline → candidate upgrade test plus a constrained nonroot runtime/ownership/recovery test. Historical source pins are fixed commits; fixture generation uses the verified candidate Python dependencies, not an assertion that an old production binary was exercised. Complete inventory/identity rows, original passwords/session deadlines/token state, preferences, UUIDs, consumption/activity, originals/thumbnails, legacy provenance and acknowledged notifications are compared across upgrades. Cold recovery verifies offline credential revocation and untouched rollback captures. Final results are recorded in `integration-validation.md` and the Draft PR.


Final local integration results: backend 532; frontend 223; release/security 59; strict analysis/localization; all frozen dependency, Docker/registry/Trivy/actionlint, authenticated runtime/HTTPS/OCR and full external recovery checks passed. Both newly added constrained nonroot/ownership/revocation and original-release upgrade-chain tests passed after narrow fixture corrections, with all assertions retained. See integration-validation.md and Draft PR #30 for the final exact HEAD and hosted CI result. The application version, source pins, publishing policy and every earlier security gate remain unchanged.
