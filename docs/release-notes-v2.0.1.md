# Vorrat v2.0.1

## Improvements
- #32: Product thumbnails in inventory and detail views.
- #33: Correct image MIME detection from bytes and preserve same-account forms on camera/gallery resume; improved OCR and photo upload feedback.
- #34: Direct batch editing and photo actions in individual-batch inventory.
- #35: Browser history navigation and unsaved-form protection.
- #36: Fast manual expiry date entry with validated compact and formatted dates.

## Upgrade
No new application dependencies, database migrations or production configuration changes. Back up the full data volume before replacing the image with `ghcr.io/timberlandre-de/vorrat:v2.0.1-amd64`.

## Validation and known limitations
Implementation PR #38 passed 562 backend, 279 Flutter, 59 policy tests and 27 browser checks. Physical smartphone/PWA/keyboard, live OFF and Synology Docker 20.10.3 acceptance remain pending. The historical production OCR image was not inspected; the renamed JPEG reproduction was fixed. #39 tracks a deferred edge case where a previously staged OCR photo may remain selected after a failed or cancelled replacement. Verify the intended attachment before saving.
