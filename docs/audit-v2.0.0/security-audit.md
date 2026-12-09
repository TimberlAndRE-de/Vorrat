# Security and privacy audit

Exact baseline: `971d723280dd0f15515ed4c1a03e0c60b933fc0c`. No authorization bypass, plaintext credential store, SSRF into private addresses or session-renewal bypass was demonstrated. This is bounded evidence, not proof that none exists. Confirmed security findings are distinct from conditional hardening concerns.

## Threat model and positive controls

The supported deployment is an HTTPS reverse proxy in front of one shared household. Members intentionally share stock/photos/history; that is not tenant isolation. Administrators manage identities/tokens. Integration tokens are a separate bearer mode with independently selected read/ack scopes and no inventory writes, personal preferences, identities, activity or media bytes. Inventory tokens can see image-reference metadata; the private media routes themselves remain denied.

All 85 supported method/path entries (including admin docs and upload HEAD) have an explicit policy in evidence/route-inventory.json. Unknown routes/methods deny by default. The independently executed role matrix checks products, stock, stats, expiry, activity, both preference stores, notification events, users, tokens, originals/thumbnails, OCR prerequisites and noncanonical spellings. Existing security tests additionally cover malicious/encoded paths, method changes, duplicate sensitive/forwarded headers, upload limits, cross-origin credentials and token expiry/revocation. Real HTTPS proxy smoke verifies secure cookies, authoritative client IP, Host/Origin/CSRF, media/token boundaries and the corrected between-pull notification case.

Argon2id uses t=3, 64 MiB, p=1, with bounded hashing concurrency. Bootstrap is local-only without default credentials/public registration. Login budgets are account/IP/global and serialize across workers; their global budget has a deliberate household availability trade-off under attack. Sessions and integration secrets have 256 random bits and hashed database storage. Cookie HttpOnly/Secure/SameSite, separate identity storage, last-admin protection, password/deactivation/deletion revocation and issuer-admin checks are covered by source review and the regression suite. No raw session/token values were retained in evidence.

Persistent login uses explicit foreground activity, with no renewal by health, polling, GET/media, notifications or n8n. Existing frontend tests exercise secure storage, origin/identity epochs, stale responses, offline logout intent and private cache/queue isolation. Android/iOS secure storage and actual cross-tab/browser/PWA behavior are still physical/browser acceptance gaps, not completed by unit tests. Ordinary stale inventory writes are tracked as TECH-001 rather than duplicated as a security finding. There is no demonstrated cross-household data exposure.

Batch image validation checks actual format/MIME, decoded pixels/dimensions/frame count and size, then strips metadata. Descriptor/no-follow reads, generated names and strict route authorization resist traversal/symlink substitution. OCR exec uses an argument array, minimal environment, no shell, a private temporary directory, output/time/memory/CPU/concurrency bounds and cleanup. The actual engine rejected malformed/over-budget input. UI cancellation suppresses results; it does not instantly cancel an accepted worker, which remains bounded. A hard process/container crash may require operator inspection of transient files; no claim of crash-proof tmp erasure is made.

Remote product-image fetching validates every redirect/public DNS address, pins the checked TCP address with original TLS SNI/Host, strips environmental credentials and forbids HTTPS downgrade. New master URLs are restricted to HTTPS OFF image hosting; uncertain historical URLs remain evidence, not fetched legacy previews. Frontend external previews use a separate credential-free client with redirects disabled; OFF lookups/previews can still disclose the scanned code or client/server IP to the upstream service. Controlled fixtures were used; no intrusive external requests were made. OFF metadata response bounds are the separate confirmed gap SEC-001; product-image writer contention is TECH-005.

## Deployment and supply chain

Base images/actions are digest/commit pinned, uv and Flutter lockfiles are enforced, OCR model sources/SHA-256 and Apache-2.0 license are bundled, and the 34 locked runtime packages match. Application MIT notices remain untouched. Tesseract/fast models are Apache-2.0 and Leptonica BSD-2-Clause; installed metadata/license evidence is supplemental, not a full legal review of every transitive source. Trivy's unchanged fixed HIGH/CRITICAL gate passed. No known-vulnerability finding was invented from a clean scanner result; lower/unfixed/future vulnerabilities remain outside that result.

CI uses pull_request rather than pull_request_target; checkout does not persist credentials. PR/develop jobs cannot publish. Only a protected-main push with a stable version increase after all three required jobs can enter the packages-write publishing job; it consumes the tested artifact and rechecks checksum/config/source/format. Local-registry tests exercise immutable complete/partial/conflicting tags, redirected blobs and monotonic latest promotion. No GHCR publishing was performed in this audit.

Read-only ruleset evidence shows active default-main PR/strict backend+frontend+docker checks, no bypass actors there, required approving-review count 0 (the existing owner-approved process), protected v* updates/deletions and separately restricted tag creation. Do not invent a second-human approval requirement. Classic branch-protection API access returned 403; settings and live GHCR package permissions were not changed or comprehensively verified. Required owner/independent review and physical deployment approval remain procedural gates; no repository settings were modified.

## SEC-001 — Open Food Facts JSON downloads have no application response-size or shape bound

**Severity:** Medium · **Confidence:** High · **Status:** confirmed · **Block v2.0.0:** Yes

**Component:** External metadata trust boundary and availability

**Source:** [backend/app/off_client.py:136](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/off_client.py#L136), [backend/app/off_client.py:174](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/off_client.py#L174)

**Description:** OFF metadata uses a buffered HTTP GET followed by response.json(), without a byte cap or validated top-level/product shape. An unexpected JSON list raises AttributeError; oversized strings are accepted into transformed results. TLS and per-I/O timeouts do not provide a response-memory bound.

**Evidence:** evidence/reproductions.jsonl: off_untrusted_response; HTTPX MockTransport accepts a 2 MiB name and [] raises AttributeError

**Reproduction:**

1. Use only the supplied controlled MockTransport fixture, not the public OFF service.
2. Return HTTP 200 with a 2 MiB product_name; then return a JSON array.

**Expected:** Cap decoded response bytes before buffering/parsing, validate expected types/field lengths and return a sanitized retryable failure when malformed.

**Actual:** The 2 MiB name is returned with no bound; a nonobject JSON response escapes as a server error.

**Impact:** Malformed or excessively large upstream responses can consume API memory, poison usability and cause failed scans. No SSRF, credential leak or third-party exploit was demonstrated; exploitation depends on upstream/transport content.

**Recommended remediation:**

- Stream metadata with a strict decoded-byte and total-time budget, request only needed OFF fields and validate shape/types/finite numbers.
- Treat malformed upstream content as unavailable rather than a durable unknown-product result.

**Suggested regression tests:**

- Oversized chunked/compressed bodies, nonobject JSON, malformed product fields, nonfinite amounts, timeout/retry behavior and no cached transport failure.

**Estimated effort:** 1 day (indicative, not a commitment).

**Related existing issues:** #2, #7

## SEC-002 — Runtime and OCR worker run as root with resource limits but no privilege separation

**Severity:** Low · **Confidence:** High · **Status:** confirmed_hardening_gap · **Block v2.0.0:** No

**Component:** Container hardening and OCR containment

**Source:** [vorrat/Dockerfile:31](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/vorrat/Dockerfile#L31), [backend/app/ocr_worker.py:25](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/backend/app/ocr_worker.py#L25), [deploy/compose.production.example.yml:4](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/deploy/compose.production.example.yml#L4)

**Description:** The image has no USER instruction; an isolated id invocation confirms uid=0. OCR uses the same UID and mounted data access as the API. Its CPU/memory/file/concurrency limits are useful, but are not an OS filesystem/network sandbox. The example has no additional capability/no-new-privileges policy.

**Evidence:** evidence/environment.json: runtime_id and image.user; backend/app/ocr_worker.py and deploy/compose.production.example.yml source inspection

**Reproduction:**

1. Inspect the baseline image Config.User and run id in a disposable network-disabled container.
2. Review OCR exec and inherited data permissions; no exploit payload is required or attempted.

**Expected:** A least-privilege runtime with explicitly writable data/temp paths and tested hardening settings, or a documented accepted containment model.

**Actual:** The actual process is uid=0; resource limits do not remove its access to identity/inventory files.

**Impact:** Conditional blast-radius concern if a native image/OCR/API dependency is compromised. This is a confirmed hardening gap, NOT a demonstrated RCE, host escape or auth bypass.

**Recommended remediation:**

- Evaluate a nonroot UID/GID with preserved bind-mount ownership, reduced capabilities and no-new-privileges.
- Test any read-only-root/tmpfs or worker separation proposal against Synology Engine 20.10.3, upgrades and recovery before adopting it.

**Suggested regression tests:**

- Startup migrations, auth.db modes, SQLite journals, photos/OCR/tmp and offline recovery under the chosen UID/GID and hardening flags.

**Estimated effort:** 1–2 days plus authorized physical ownership acceptance (indicative, not a commitment).

**Related existing issues:** #2, #5
