# Persistent login (Issue #20, v2.0.0 feature preparation)

Feature development stays at application **1.3.1**. The existing branch starts
at synchronized develop `c14b8beef7c2f07a316d04ff0a4b3e7f1ee570c9`. This change
does not authorize a release, merge, repository-setting change or deployment.

## Lifetime and activity policy

New sessions use a sliding **30-day inactivity deadline**. There is no default
fixed absolute lifetime: regularly active users can remain signed in without
periodic credential prompts. The same 256-bit opaque credential is retained
during renewal, avoiding cookie-rotation races across simultaneous requests.
Only its SHA-256 digest is stored server-side. Explicit login still replaces the
presented session with a fresh credential. There is no refresh token or JWT.

Every protected session request checks expiration, account status and the live
server row. A cookie or locally cached account is never sufficient proof of
authentication. At the exact server deadline (`now >= deadline`), access and
renewal fail. An optional absolute cap is also authoritative and caps cookie
expiration; enabling one necessarily causes periodic sign-in at that age.

Renewal is explicit `POST /api/auth/activity`, authorized for browser/native
sessions only and protected by Origin/CSRF. The Flutter root emits it only for
foreground pointer/keyboard interaction with an authenticated, validated session.
Rebuilds, timers, lifecycle resumes, session probes, health checks, static/media
requests, inventory polling and automatic refresh never renew. Resume validates
the session without extending it. An explicit successful inventory read alone
also does not renew: the foreground interaction is the activity signal.

Client requests are coalesced to at most one per minute. Server renewal writes
are independently coalesced; ordinary requests perform no last-seen writes.
Renewal rereads the account/session after `BEGIN IMMEDIATE`; a concurrent logout,
password reset, disablement or CLI revocation cannot be undone. No upsert/new row
occurs during renewal. Independent client/server sampling can make the observed inactivity interval
slightly shorter than the last interaction: a conservative bound is the server
renewal interval plus the client's 60 seconds (up to two minutes at defaults).
The stored deadline remains exact and authoritative. No background heartbeat
is added.

Expired rows are removed during login, renewal cleanup and expired credential
validation. Existing ten-session-per-account bounds remain. Each device has its
own independent inactivity deadline. Integration-token lifetimes, scopes,
last-used semantics and revocation behavior are unchanged.

The longer credential lifetime increases the time a stolen credential or an
unattended unlocked device could be used. HTTPS, HttpOnly/SameSite cookies, CSRF,
Argon2id, rate limiting, Host/proxy validation and explicit route permissions
remain mandatory. Scripts with a valid session and CSRF can call activity; an
activity signal is not cryptographic proof of a human. Revoke a device with
logout, all account sessions with logout-all, an administrator account update,
or the local `auth_admin revoke-sessions` command. Password changes also revoke
sessions; offline recovery must revoke sessions **and integration tokens** using
the existing `revoke-credentials` procedure. Secure-cookie responses arriving
after logout may leave a stale cookie, but the deleted server row cannot revive.

## Configuration and exact TIMBERHOME Compose migration

| Environment variable | Default | Meaning |
| --- | --- | --- |
| `AUTH_COOKIE_SECURE` | `true` | HTTPS-only, host-only secure HttpOnly cookie; keep true in production |
| `AUTH_SESSION_IDLE_DAYS` | `30` | Sliding inactivity window, integer 1–365 days |
| `AUTH_SESSION_ABSOLUTE_DAYS` | `0` | No absolute cap; optional 1–3650 day cap from original session creation |
| `AUTH_SESSION_RENEW_SECONDS` | `60` | Minimum server write/cookie renewal interval, integer 1–3600 seconds |
| `AUTH_SESSION_HOURS` | unset | Retired; never limits a newly persistent session |
| `AUTH_IDLE_MINUTES` | unset | Legacy-session idle validation only (fallback 30 minutes), not persistent policy |

The old production overrides `AUTH_SESSION_HOURS=12` / `AUTH_IDLE_MINUTES=30`
must not silently keep new sessions short or be silently reinterpreted. If either
is present without an **explicit** `AUTH_SESSION_IDLE_DAYS`, startup fails with
an actionable migration error. Explicitly setting the new idle variable while
retaining old values is acknowledged with a startup warning: hours is retired,
minutes validates unconverted legacy rows only. Recommended configuration removes
both old variables entirely. Invalid ranges fail validation.

For the separately authorized v2 deployment, change only these session entries
in the existing TIMBERHOME Compose environment:

```diff
 AUTH_COOKIE_SECURE: "true"
-AUTH_SESSION_HOURS: "12"
-AUTH_IDLE_MINUTES: "30"
+AUTH_SESSION_IDLE_DAYS: "30"
+AUTH_SESSION_ABSOLUTE_DAYS: "0"
+AUTH_SESSION_RENEW_SECONDS: "60"
```

Keep the actual existing `/data` volume, identity/inventory paths, port 8099,
restart `"no"`, trusted hosts/proxy peers, public HTTPS origin and other settings.
Do not remove the obsolete release approval variables/environment yet as part
of this feature. No production configuration is accessed or changed here.

## Identity migration and rollback

Issue #6 subsequently extends identity schema to **v4**, adds an inventory activity
migration and keys personal preferences/scan cache isolation by immutable account
UUID. The session migration and lifetime behavior below remain unchanged. Current
rollback requires a matched whole-volume capture predating the newest migration;
see [family activity](family-activity.md).

Identity schema **v3** adds one `persistent` boolean column with default false
for pre-existing rows, inside the existing serialized identity initialization.
It changes no inventory schema and deletes no migration data. Users, Argon2id
password hashes, IDs, permissions, integration-token rows and existing session
digests/CSRF/deadlines are preserved. Initialization is idempotent and unknown
future versions fail before schema changes.

Legacy sessions retain their stored absolute expiration and legacy idle window.
The first successful foreground activity upgrades a **still-valid** legacy row
to the persistent policy and refreshes the cookie. An expired/revoked legacy
credential is never promoted. Therefore an existing usable cookie can survive
the upgrade; users with an expired idle session, a lost session cookie or the
old memory-only native client need a one-time sign-in. The migration itself
does not silently invalidate sessions or extend already expired credentials.

Take a clean, complete offline `/data` capture before upgrading and test on an
isolated volume. v1.3.1 understands identity versions through v2 and deliberately
refuses v3. Rollback requires the matching **pre-upgrade full-volume capture**
and matching old image, followed by isolated validation and mandatory restored
credential revocation before exposure. Do not edit the schema version downward
or point the old application at v3 data. Retain the failed candidate untouched;
restore into a separate volume. See [external backups](external-backups.md).

## Client storage, offline behavior and identity isolation

Browsers/PWAs retain a persistent Secure/HttpOnly/SameSite=Strict cookie with
Max-Age and Expires, no Domain. JavaScript never reads it, and no browser
localStorage authentication token or password is introduced. The only persisted
web session metadata is a non-secret pending-logout intent (origin and scope).
Browser privacy settings, cookie clearing or OS storage eviction can still
require sign-in. This feature does not add offline authenticated access.

Android/iOS use pinned `flutter_secure_storage` **11.2.0** and its platform-backed
storage: Android default Keystore-backed RSA-OAEP/AES-GCM; iOS Keychain with
`first_unlock_this_device`, synchronization disabled. See the
[plugin documentation](https://pub.dev/packages/flutter_secure_storage) and
[iOS options](https://pub.dev/documentation/flutter_secure_storage/latest/flutter_secure_storage/IOSOptions-class.html).
Android backup is disabled and shared preferences excluded from cloud/device
transfer; iOS entitlement configuration is included. Only an exact HTTPS-origin
cookie is eligible for native persistence. CSRF is retrieved from the server
after restart and never persisted. Desktop/native HTTP development credentials remain
memory-only. Platform storage errors do not fall back to plaintext.

Initial validation and resume block private screens until the server answers.
A currently open, previously validated screen may retain cached observations
and the existing offline scan workflow during a transient transport failure;
these are not proof of current server authorization, cannot renew a deadline,
and cannot authorize an API operation. Every protected operation is checked
server-side. Restart/resume never authenticates from that cache.
Validation network errors show a localized retry screen and retain credentials;
401 forgets the credential and returns to login. Logout immediately hides private
UI, clears in-memory credentials and invalidates pending responses. A durable
logout intent is written before attempting revocation; native credentials needed
only for that revocation remain encrypted. On the next connected validation,
resume/retry or explicit login, logout/logout-all is completed before showing an
identity. No background renewal is used to achieve this. If offline indefinitely,
the remote credential cannot be revoked until connectivity returns or an
administrator/CLI revokes it; a storage failure is surfaced, not hidden.

Switching servers forgets normal credential state. Pending revocation is kept
in a separate origin-bound slot (encrypted on native); it can only complete
logout when that origin is configured again, never restore its signed-in UI.
Use of another server cannot erase that intent. Exact scheme/host/port binding,
epoch checks and serialized storage operations reject stale responses/writes.
Private images/downloads retain the same credentialed client; external images
remain credential-free and redirects are not followed. Scan queues/history are
namespaced by server origin and user ID and hidden while identity is unknown.
Old unscoped cache keys are retained but quarantined because their owner cannot
be established. Inventory/media remain shared household server data; no personal
ownership, UI redesign or features from #6/#7/#8 are introduced.

## Verification and recommended manual acceptance

Automated coverage uses disposable databases/volumes and controlled clocks for
30-day boundaries, explicit activity/no background renewal, cookie attributes,
optional cap, coalesced concurrent requests, logout/replay, devices, legacy v2
migration and token preservation, configuration migration and existing account/
password/admin revocation. Flutter tests simulate secure-store persistence,
browser/PWA transport restart, offline restoration/logout, cache/origin isolation,
foreground events and verification UI. The real TLS proxy integration also
exercises activity cookies/CSRF and token exclusion. Existing release/security,
external recovery and full CI remain required. Exact final counts/run are in
the draft PR. Automated mocks are **not physical-device acceptance**.

Before final v2.0.0 acceptance, an authorized operator should:

1. Validate isolated upgrade/rollback captures, exact Compose changes and an
   actionable failure with unacknowledged legacy overrides.
2. Test browser close/reopen, device restart and installed PWA restart on actual
   supported Chrome/Safari platforms, including cookie eviction/private modes.
3. Test signed Android/iOS builds on physical devices: secure storage availability,
   reboot/first unlock, app force-close/restart, backup/transfer exclusions and
   iOS entitlements. Also verify the documented desktop/HTTP limitations.
4. Verify validation network loss on startup/resume blocks private UI without
   losing sign-in, and explicit server-change remains available; offline
   logout and logout-all remain signed out across restart and revoke on reconnect.
5. Test server/account switching with delayed responses and pending scans; confirm
   that old credentials/data never appear under the new identity.
6. Exercise logout/replay, password change, account disablement, administrator/CLI
   revocation and multiple devices under real HTTPS proxy configuration.
7. Verify inactivity/optional-cap behavior on isolated controlled-clock builds;
   do not alter the production device/server clock to simulate 30 days.

No physical TIMBERHOME or device tests were performed. Physical centralized
Dockhand/Restic/Garage backup/restore acceptance remains deferred to final v2.0.0
acceptance, unchecked. Issue #5 stays open; Issue #20 awaits independent review
and explicit owner authorization before merge or closure.
