# UI, UX and accessibility audit

Exact baseline: `971d723280dd0f15515ed4c1a03e0c60b933fc0c`. Evidence renders actual Flutter widgets in an isolated Material 3 test host using real font files and synthetic data. Test-host colors are not a certification of the production theme. No physical Android/iOS camera, PWA, screen reader or real browser session was exercised. The debug date assertion is not claimed as a release-mode crash.

## Executed viewport and interaction checks

The additional harness runs 26 probes: DE/EN at 360×800, 390×844, 430×932, 768×1024, 1440×900, 1920×1080 and 844×390 landscape; simulated 300px keyboard insets at 360/390 widths; submitted decimal input; use-by batch display; stored old-date navigation; and notifications at 200% text. All ordinary no-keyboard portrait/tablet/desktop batch cases were free of recorded layout exceptions. The keyboard/landscape cases reproduce UX-001. Notifications at 200% text recorded no overflow; this is not full accessibility acceptance.

Screenshots are named with locale/viewport and are cross-referenced per finding. A simulated keyboard inset reserves layout space but does not draw a real OS keyboard. The amount screenshot shows input before submission; ui-results.jsonl records the resulting API payload. The old-date screenshot shows the input state; the captured exception supplies error evidence. No screenshot is presented as a physical camera or production-data capture.

The existing 164 Flutter tests were rerun, including login/account/token controls, persistent login, private client/queue isolation, stock sorting/filtering/grouping, scanner modes/offline queue, duplicate-product prompts, shopping Undo/restock offers, photos, family activity, personal preferences and OCR/notification flows. Each journey's evidence level is below; mocks are not a continuous release-browser end-to-end session.

| Journey | Evidence exercised / limitation |
| --- | --- |
| First login | auth_screens_test + real HTTPS login; no real browser automation |
| Persistent login/restart | persistent_login_test, backend legacy/session tests and recovery; native/PWA restart unverified |
| Account/server switch | session/secure_api/personal-preference transition tests; cross-tab/browser acceptance remains |
| Known barcode / unknown manual product | scan_mode/off_quantity/duplicate-product tests and backend barcode tests; camera decoder not physical |
| Multiple batches | product_batches/scan tests and real API fixture; stale mutation risk TECH-001 |
| Capture expiry photo | batch_photos picker/scanner simulations + real multipart HTTPS upload; camera permission remains physical |
| OCR choose/correct/cancel/ambiguity | smart_inventory tests + actual bounded OCR engine fixture; packaging-quality acceptance remains |
| Multiple photos/zoom | batch_photos tests, source inspection and real media/recovery; physical gestures/assistive navigation unverified |
| Consume/Undo/correction/move | stock/bulk/Undo tests, new HTTP and audit probes; TECH-001/002 identify missed interactions |
| Shared shopping | shopping_list_to_stock/undo + backend atomicity tests; no new n8n instance |
| Family activity | family_activity_ui + backend keyset/attribution tests; TECH-006 filter issue |
| Personal settings | personal_preferences/family UI tests and independent own-account checks |
| Notifications | smart_inventory + 19 rearming regressions + HTTPS smoke; TECH-004 boundary issue |
| Integration tokens | token screen tests + independent bearer matrix; secret shown once, no production credentials |
| Household users | auth screen/backend tests for admin/last-admin/deactivation; physical device acceptance pending |
| Network failure/retry | pending scans, refresh races, session and OCR failure tests; no full mobile packet-loss soak |

## Accessibility, errors and interaction assessment

Source review found use of standard Material focus/semantics and labels/tooltips on key icon actions, distinct loading/error/retry/cancel states and account-specific language/appearance. A screen-reader/focus-order/contrast certification was not performed. Notification large-text probes passed; keyboard/landscape batch reachability did not. Light-theme screenshots were inspected; dark-mode state selection is regression-tested and theme source reviewed, but dark screenshots and OS high-contrast modes are not included. Numeric/date input consistency and semantic date labels are more urgent than cosmetic changes.

Forms preserve editable state on many request failures and stock actions offer Undo, but no general lost-response idempotency guarantee exists for adding stock; retries after ambiguous network completion require a refreshed collection. No automatic replay bug for create-stock was claimed without a controlled dropped-response test. Likewise, outside-tap/back unsaved-change behavior and screen-reader/photo-zoom focus need explicit device/browser acceptance. Do not equate complete ARB key coverage with correct terminology: UX-003 is a concrete counterexample.

## UX-001 — Batch entry sheet overflows with a keyboard or landscape viewport

**Severity:** Medium · **Confidence:** High · **Status:** confirmed · **Block v2.0.0:** Yes

**Component:** Add/edit batch form and accessibility

**Source:** [frontend/lib/widgets/add_batch_sheet.dart:192](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/frontend/lib/widgets/add_batch_sheet.dart#L192), [frontend/lib/widgets/add_batch_sheet.dart:54](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/frontend/lib/widgets/add_batch_sheet.dart#L54)

**Description:** The modal form uses a fixed non-scrollable Column while adding keyboard bottom padding. Location chips, OCR controls and date chips compete for constrained height. This affects the ordinary batch workflow rather than a cosmetic edge.

**Evidence:** evidence/ui-results.jsonl: batch-*-360x800-keyboard300, batch-*-390x844-keyboard300, batch-*-844x390; screenshots/batch-de-360x800-keyboard300.png; screenshots/batch-en-844x390.png

**Reproduction:**

1. Open a batch form with the three supplied synthetic locations.
2. Simulate 360x800/390x844 with a 300px keyboard inset, or 844x390 landscape.
3. Inspect overflow and reachability of form actions.

**Expected:** All fields and actions remain scrollable/reachable with keyboard, orientation changes and larger text.

**Actual:** German 360x800 overflows by 104px; English by 48px; 390x844 by 4px; landscape by 110px. The test paints overflow stripes. Real keyboard/device behavior remains to be verified.

**Impact:** Clipped/occluded controls and a blocked everyday add/edit flow on constrained screens.

**Recommended remediation:**

- Use a height-constrained scrollable form with keyboard-aware insets and reachable actions; preserve loading/confirmation behavior.

**Suggested regression tests:**

- Both languages, listed phone/tablet/desktop sizes, landscape, 300–380px keyboard insets, long names/locations and 200% text.

**Estimated effort:** 0.5–1 day (indicative, not a commitment).

**Related existing issues:** #7, #8

## UX-002 — Invalid or comma-decimal amount input silently saves quantity one

**Severity:** High · **Confidence:** High · **Status:** confirmed · **Block v2.0.0:** Yes

**Component:** German/English batch and manual-product numeric input

**Source:** [frontend/lib/widgets/add_batch_sheet.dart:145](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/frontend/lib/widgets/add_batch_sheet.dart#L145), [frontend/lib/screens/product_detail_screen.dart:186](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/frontend/lib/screens/product_detail_screen.dart#L186)

**Description:** Both save flows use double.tryParse(text) ?? 1 instead of validating submitted input. A common German decimal separator is not recognized. Invalid optional price input similarly becomes null, potentially clearing an edited price.

**Evidence:** evidence/ui-results.jsonl: quantity-de, quantity-en; screenshots/quantity-comma-de-1440x900.png; screenshots/quantity-comma-en-1440x900.png

**Reproduction:**

1. Open the batch form in German or English.
2. Type 1,5 into Menge/Amount and submit.
3. Inspect the submitted API payload captured by the isolated fake client.

**Expected:** Accept the documented locale-aware decimal value or show an inline validation error without writing anything.

**Actual:** The actual widget submits amount=1.0, with no error. Source inspection confirms the same fallback in manual product entry.

**Impact:** Silent wrong inventory values in a normal household journey; repeated scanning, low-stock alerts and price totals can be wrong.

**Recommended remediation:**

- Use a shared locale-aware numeric parser and Form validation; do not substitute a default for nonempty invalid text.
- Validate positive/finite amounts and distinguish blank optional price from invalid text.

**Suggested regression tests:**

- 1,5 / 1.5 / blank / letters / zero / negatives / nonfinite values in DE/EN add/edit/manual flows; no save or silent price clearing on rejection.

**Estimated effort:** 0.5–1.5 days (indicative, not a commitment).

**Related existing issues:** #7

## UX-003 — Use-by dates are displayed as best-before in the ordinary batch list

**Severity:** Medium · **Confidence:** High · **Status:** confirmed · **Block v2.0.0:** Yes

**Component:** Product batch detail date labels

**Source:** [frontend/lib/screens/product_batches_screen.dart:415](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/frontend/lib/screens/product_batches_screen.dart#L415), [frontend/lib/models/models.dart:138](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/frontend/lib/models/models.dart#L138)

**Description:** The data model and OCR/notification UI distinguish expiry kinds, but the normal batch row always renders bbdLabel. A stored use_by date is therefore explicitly labeled MHD/BBD rather than its actual kind.

**Evidence:** evidence/ui-results.jsonl: use-by-de, use-by-en; screenshots/use-by-de-390x844.png; screenshots/use-by-en-390x844.png

**Reproduction:**

1. Store/recognize and confirm a use_by date.
2. Open the ordinary ProductBatchesScreen rather than the OCR or notification dialog.

**Expected:** Display the saved kind consistently, including use-by versus best-before and opened-shelf-life context.

**Actual:** The real widget displays MHD: 2028-02-29 in German and BBD: 2028-02-29 in English for expiryKind=use_by.

**Impact:** Misleading interpretation of a date after the user deliberately confirmed the correct label. TECH-003 is the separate CSV data-loss cause.

**Recommended remediation:**

- Reuse localized date-kind labels in normal stock/batch views and review all best-before-only labels for semantic consistency.

**Suggested regression tests:**

- All four stored kinds in normal/expanded/list/edit/notification views and CSV round trips, with DE/EN assertions.

**Estimated effort:** 0.5–1 day (indicative, not a commitment).

**Related existing issues:** #7

## UX-004 — Calendar bounds exclude valid stored/OCR dates

**Severity:** Medium · **Confidence:** High · **Status:** confirmed · **Block v2.0.0:** Yes

**Component:** Date correction and legacy inventory UX

**Source:** [frontend/lib/widgets/add_batch_sheet.dart:125](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/frontend/lib/widgets/add_batch_sheet.dart#L125), [frontend/lib/screens/product_detail_screen.dart:118](https://github.com/TimberlAndRE-de/Vorrat/blob/971d723280dd0f15515ed4c1a03e0c60b933fc0c/frontend/lib/screens/product_detail_screen.dart#L118)

**Description:** The calendar accepts only approximately last year through five years ahead, but initialDate is taken from stored input without reconciling those bounds. Backend/OCR confirmation accepts a wider year range. Legitimate old inventory therefore violates the widget contract.

**Evidence:** evidence/ui-results.jsonl: old-calendar-de, old-calendar-en; screenshots/old-date-de-1440x900.png; screenshots/old-date-en-1440x900.png

**Reproduction:**

1. Open an existing batch with best_before_date=2020-01-01.
2. Activate its date chip/calendar.
3. Observe the captured asynchronous error in the audit widget harness.

**Expected:** The picker opens with a selectable/current value or a clear supported-range/manual-correction path.

**Actual:** Flutter debug asserts initialDate must be on/after firstDate (2025-12-09 on the audit date). Release-mode behavior was not exercised; assertions are not evidence of a release-mode crash, but the declared range conflict is confirmed.

**Impact:** Existing dates cannot be reliably reviewed/corrected through this calendar; release behavior needs explicit validation.

**Recommended remediation:**

- Make bounds cover the stored date and supported input range, or safely clamp only display navigation while preserving the original value and manual correction.

**Suggested regression tests:**

- Old and far-future stored dates, leap dates, OCR/GS1 results, both languages, debug and release builds.

**Estimated effort:** 0.5 day plus release-mode validation (indicative, not a commitment).

**Related existing issues:** #7
