# Family activity and personal settings (Issue #6)

One shared inventory and shopping list remain available to every authorized family
member. Version stays 1.3.1 during feature development. Issue #20's session policy,
image architecture, deployment paths and verified publishing policy are unchanged.

## Activity and attribution

`vorrat.db.household_activity` contains server microsecond timestamps, monotonic
activity IDs, event kinds, immutable actor UUIDs, actor-name snapshots, historical
product/batch/shopping references, product-name snapshots, quantities/units,
structured before/after values, source and operation UUID. It has no cross-database
foreign keys. Snapshots survive account, batch and product deletion. Credentials
and private authentication metadata are never copied. No history-edit/delete API
exists. Host administrators remain a privileged boundary; this is not a
database-level audit log against direct SQL edits.

Stock additions, partial consumption, discard/deletion, corrections, date changes,
moves, undo, meaningful product edits/merge/deletion and shopping changes record
events in the inventory mutation's transaction. Compound changes may emit several
semantic events with one operation UUID. Bulk actions record each affected item
under the validated caller; CSV records each accepted row under that caller with
source `csv`, retaining the existing partial-success contract. Low-stock list
generation uses `low_stock`. Integration tokens gain no permissions.

Actors come only from validated middleware state, never request JSON. Schema 4
assigns unique account UUIDs, preventing reassignment of history, preferences and
scan caches after numeric user-ID reuse. Renames leave previous name snapshots
unchanged. Existing numeric product/batch IDs can be reused by SQLite: historical
references are snapshots, not live links, and a product filter may include both
lifetimes. Historical consumption is backfilled with original timestamps,
quantities, units, prices and reasons and **unknown actors**. Available product
names at migration time are not claims about the name at the original event.

Activity is the primary household change history. The existing consumption report
and CSV remain available via its report action and existing stock tools for
consumption analytics/undo. Existing product deletion still removes product-bound
consumption-report rows; the independent activity ledger preserves those events.
Read requests, name-only category/location edits and household setting changes do
not create stock/shopping events. Direct ORM fixture seeding and external SQL do
not automatically create activity. Maintenance callers explicitly using the
recording helper have unknown actors and source `maintenance`.

## Consistency, concurrency and retries

Mutating inventory routers acquire SQLite `BEGIN IMMEDIATE` before reading
snapshots, serializing cooperating writers across processes. Existing conditional
stock decrements also prevent over-consumption. Readers use normal transactions.
Activity insertion flushes before commit: failures roll back the mutation too.
Undo removes its original consumption row once and appends a restoration linked
to the original activity; it never rewrites the ledger. Existing bulk code
deduplicates entry IDs.

The writer timeout is 15 seconds. A busy reservation returns 503 `inventory_busy`
and `Retry-After: 1`, localized by the UI. Reservations can span existing product
metadata/image operations; long writes can delay other writers. This prioritizes
correct household snapshots over throughput. There is no new retry/idempotency
engine. Repeating a successful non-idempotent POST or CSV import creates another
operation. UI submission guards reduce duplicate taps, but after a network
timeout refresh inventory/history before manually retrying an uncertain mutation.

## API, privacy and performance

Sessions may GET `/api/activity`, `/api/activity/actors` and
`/api/activity/products`. Explicit policy rejects anonymous callers and integration
tokens. Existing private/no-store restrictions apply. Reads never renew sessions;
the timeline has no background polling. Page size defaults to 30, maximum 100;
ordering is `(occurred_at, id)` descending with keyset cursors. Actor UUID, event
kind and positive product-ID filters are validated. Composite indexes cover each
filter plus ordering. Historical actor/product pickers return at most 100 options
(50 default), with searchable latest snapshots and no per-event auth lookup.
Combined filters may need additional SQLite filtering at large scale.

History is never silently pruned. Storage grows with accepted mutation count and
snapshot size; monitor volume size. Future retention requires explicit data-loss
review. Response-size limits do not impose a storage retention limit.

## Preference ownership and UI

| Scope | Values and persistence |
| --- | --- |
| Account | Inventory sort (`bestBeforeDate`, `name`, `amount`, `location`), view (`flat`, `grouped`, `breakdown`), language (`system`, `en`, `de`), appearance (`system`, `light`, `dark`); `auth.db.personal_preferences`, keyed by immutable account UUID |
| Device | Server URL, device/camera/scanning controls, unsubmitted scans; local storage with validated origin/account isolation for private caches |
| Household | Existing currency, expiry thresholds, products, locations, categories and shopping list; inventory database |

Defaults are `bestBeforeDate`, `flat`, `system`, `system`. Own-only GET/PATCH/DELETE
`/api/auth/preferences` accepts no target-account selector. PATCH rejects unknown
keys/values, merges supplied fields only and has a 1024-byte cap. DELETE resets
defaults. Writes require existing session/Origin/CSRF checks. Credentials are not
stored in preferences; account deletion removes its preference row. Administrative
account reads do not expose private preferences.

Preferences load after validated login/session restoration and on opening personal
settings. They follow the account on another device; there is no real-time
cross-device broadcast. Serialized writes and identity/request generation checks
discard stale reads/queued writes after identity or server changes. Failures expose
retry controls. Unattributed legacy local preferences/scan caches remain
quarantined, never silently assigned to another user.

Preference writes bind their captured owner with `X-Vorrat-Account`; the server
compares it with the authenticated UUID inside the write transaction (409 on
mismatch), never treating it as an account selector. Older direct clients without
this optional assertion still operate only on their authenticated account.
Accepted requests can commit for their original account after a UI transition;
stale acknowledgements reject rather than report success for the new identity.
Queued writes are rejected during identity transitions. Image uploads and
alternate-barcode changes emit transactional `product_updated` records; image
snapshots include presence/change flags only, never URLs, filenames or contents.

Issue #8 subsequently replaces new custom product-master uploads with batch-only
photo attachments. Its `photo_added`/`photo_removed` events use this same actor and
transaction architecture; see [batch photos](batch-photos.md). Barcode auditing
and existing historical product-image events remain intact.

Activity navigation and Settings > Personal settings are localized in German and
English. The mobile timeline uses initials and explicit descriptions, quantity,
date, batch and before/after changes. Collapsed searchable filters, refresh,
load-more, loading/error/empty states do not rely on color. These views do not
change foreground-only 30-day sliding-session renewal.

Synthetic mobile test captures: [German](screenshots/issue6/issue6-activity-de.png)
and [English](screenshots/issue6/issue6-activity-en.png). These use generated fixture
activity and test fonts, never production names or data. Regenerate with the
Flutter widget suite's `SCREENSHOT_DIR` environment variable in the CI Flutter
container (the destination directory must exist).

## Migration, backup and rollback

Inventory revision `d620260001` follows `a52a8abe125b`: it creates the ledger/indexes,
adds nullable `consumption_log.activity_id`, and backfills consumption. SQLite DDL
and data changes are transactional; a failure test verifies the original
schema/version remains. No inventory rows, images or paths are removed. Identity
schema 4 atomically adds UUIDs/preferences while preserving numeric IDs, Argon2id
hashes, sessions, CSRF state and tokens. Schema 1–3 stores remain migratable.

Take a **cold consistent complete `/data` capture** before upgrade, following
[external-backups.md](external-backups.md). Preserve inventory, identity, media and
extra state together. Recovery remains isolated/offline, with integrity and
foreign-key checks, ownership validation, and mandatory
`python -m app.auth_admin revoke-credentials` before exposure. Revocation removes
sessions/revokes tokens without deleting users, history or preferences. The
recovery regression covers nonempty history/preferences and exact original
fixture preservation. No backup automation or live-file-copy consistency claim
is introduced. Physical Dockhand/Restic/Garage acceptance remains deferred to
final v2.0.0 acceptance.

Inventory downgrade intentionally fails instead of deleting history. Older apps
cannot read identity schema 4. Roll back using the matched pre-upgrade whole-volume
capture and old image in isolation; revoke credentials and validate before
authorized exposure. Reconcile later writes separately; never lower schema
markers or manually drop tables.

## Manual acceptance before separately authorized deployment

1. Use two family accounts/devices. Add, partially consume, correct, move, discard
   and edit expiry; verify the same inventory and correct actor snapshots.
2. Exercise shopping completion/removal, CSV, bulk actions and one-shot undo.
   Interrupt a mutation and refresh before deciding whether to retry.
3. Filter/paginate on a narrow phone and desktop with long names. Check German,
   English, keyboard/back navigation, touch targets and system/dark appearance.
4. Change each account's preferences independently; reopen on another device,
   reset defaults and switch identity/server during delayed responses.
5. Rename/disable/delete a synthetic account. Verify preserved snapshots and fresh
   preferences on recreation. Confirm no background session renewal.
6. Rehearse cold upgrade/recovery and failed-validation rollback on synthetic data,
   revoke restored credentials, then verify images, shared state and preferences.

Automated counts and hosted CI evidence are recorded in the PR. No production
access, merge, issue closure, publication or deployment is authorized by these
checks. Issues #5 and #20 remain open; #7/#8 features are excluded.
