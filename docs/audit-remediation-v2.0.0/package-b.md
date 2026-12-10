# Package B: Input validation, expiry semantics and usability

Stacked on Package A `c86be578f97e96904e1bd71fd17a624e544ed64e`, branch `fix/v2.0.0-audit-usability`. Exact final HEAD and hosted CI are recorded in the Draft PR description. Original audit [PR #27](https://github.com/TimberlAndRE-de/Vorrat/pull/27), immutable evidence `d6318a7f34362226660ce59624675414f728062c` and its NO-GO assessment are unchanged. Version stays 1.3.1.

## UX-002: Numeric intent

The shared parser accepts German decimal comma and decimal point, rejects embedded grouping/whitespace, repeated/mixed separators, malformed input, NaN and infinity, and enforces field-specific positivity. Quantities/thresholds are positive; optional price permits zero; blank optional fields clear intentionally. Invalid nonempty price never clears an existing price. New API writes enforce finite quantities/prices at most 1e12; day defaults are integers 0–36500 and horizons positive integers up to 36500. Existing database values are not migrated or rewritten.

Single three-digit groups such as `1,234` or `1.234` are ambiguous and refused, rather than guessed. The localized error explains that a trailing fractional zero (`1,2340`) makes a decimal explicit. Zero-leading fractions and explicit scientific notation are unambiguous. Editable prefills use round-trip precision and append that zero when needed, so unchanged three-decimal quantities/prices/thresholds remain valid and retain their value. Display-only rounding remains separate.

Add/edit batch, manual stock creation, shopping quantities, product thresholds/consume amounts/default days and the consume prompt use shared parsing/validation. Errors stay inline, invalid submission is blocked before network writes, and field text is retained. The existing captured-state conflict review from Package A remains intact. A saving guard prevents double submission.

## TECH-003: CSV semantics

Export/import preserves `expiry_kind` (`best_before`, `use_by`, `expiration`, `unknown`), printed/opened dates, quantities/units/prices, product opened shelf life and nonspoil semantics. Missing/blank kind in legacy CSV defaults to best-before. Unknown nonempty kinds or invalid dates reject that row before row writes. Product-level shelf-life/nonspoil values are applied to new products; supplied values conflicting with a matched existing product reject the row rather than changing other batches. Unit mismatch remains refused under Package A policy. See [CSV format](../csv-format.md).

Bad rows remain independently reported; database failures still roll back the full import transaction. CSV is partial interchange, not backup, and does not carry identity, media, receipts or complete product settings.

## UX-003 / UX-004: Printed and derived dates

Batch lists, inventory rows, manual/edit forms, OCR review and notifications show the stored date kind. Unknown values remain unknown; notification payloads without a kind no longer imply best-before. A separate opened shelf-life label is used for an earlier effective expiry. The editable kind selector supports all four stored kinds. Manual date selection preserves the selected kind unless the user changes it explicitly.

Date pickers use the supported calendar domain, years 0001–9999, retaining the actual stored initial date rather than clamping it. Manual/OCR review rejects year zero and impossible dates. Derived opened expiries beyond Python's representable calendar saturate at its boundary for safe ordering; stored printed/opened dates are never rewritten. Tests cover old and far-future years, leap dates and both languages. These are deterministic Flutter debug-widget regressions plus production web compilation in CI, not a claim of physical browser/date-picker acceptance.

## TECH-004: Inclusive low stock

Low stock means total quantity **less than or equal to** a configured threshold. Notifications now agree with statistics, shopping suggestions, frontend grouping and scoped n8n reads. A missing threshold disables the condition. Existing episode IDs, restocking revisions, per-consumer receipts and idempotent acknowledgement remain unchanged. No global reset occurs. A product exactly at its threshold can legitimately produce its first event after the corrected boundary is evaluated. SQL, Python and frontend comparison allow a relative 1e-15 rounding margin at the threshold, so sums such as 0.1 + 0.2 agree with 0.3. Stored amounts and editable precision are not rounded; materially above-threshold quantities remain above. No decimal-storage migration is introduced.

## UX-001: Reachable batch forms

The batch sheet is height constrained to the available keyboard-aware viewport and scrolls, including its actions. Amount entry expands rather than relying on a narrow fixed width. Long product/location names, numeric errors, date-kind/OCR controls and 200% text remain inside the scroll surface. Tests exercise DE/EN 360×800 with 300px keyboard inset, 800×360 landscape with/without 300px inset, 360×800 with 380px inset/200% text, and 1200×900/200% text. Save remains reachable and no overflow is accepted. Additional tests retain editable input after numeric errors and revision conflicts.

## Evidence and limits

Before screenshots are immutable original audit evidence: [small DE phone with keyboard](https://github.com/TimberlAndRE-de/Vorrat/blob/d6318a7f34362226660ce59624675414f728062c/docs/audit-v2.0.0/screenshots/batch-de-360x800-keyboard300.png) and [DE landscape](https://github.com/TimberlAndRE-de/Vorrat/blob/d6318a7f34362226660ce59624675414f728062c/docs/audit-v2.0.0/screenshots/batch-de-844x390.png). New screenshots under `screenshots/` use synthetic fixtures and pinned Flutter 3.44.0 fonts. They show simulated insets, not an actual OS keyboard, and are not browser/native/PWA, camera or accessibility acceptance.

Local and hosted final validation is recorded in the Draft PR. Original application schema rows, identity/session policy, production deployment and the original audit are preserved. No new database migration is needed for Package B. REL-001 remains outstanding physical acceptance.


Local validation before handoff: complete backend 485 passed; after the decimal-boundary correction, all 58 affected boundary/statistics/shopping/rearming regressions passed, including the additional split-decimal case. The first complete backend attempt encountered an existing concurrent-bootstrap SQLite initialization lock; an unchanged full rerun passed, with no identity code or test assertion changed. Complete frontend 222 passed before the additional threshold rounding regression; the final full frontend and hosted results are recorded in the PR. Strict Flutter analysis/localization, 59 release/security policy tests and all 28 screenshot/date/layout cases passed. Six dedicated product/manual/shopping numeric form tests passed. Sixteen synthetic PNGs are committed.
