# Synthetic browser evidence

These screenshots were captured by `scripts/browser/regression.py` from the actual release Flutter web build served by the real backend over isolated HTTPS. All accounts, products, dates and images are generated test data. No production data was accessed. The source baseline is `ceb23a380f4f79ab63f0d0cf17fe4df21e4e373e`; the implementation is reviewed in Draft PR #38.

The local capture includes the application changes committed with this evidence. It is development evidence, not an approved release artifact. CI repeats the browser runner against its own exact built revision and retains its own screenshots plus `results.json` for seven days. The final successful CI URL and exact HEAD are in the PR description.

Pinned tooling: Playwright 1.57.0 / Chromium in `mcr.microsoft.com/playwright/python:v1.57.0-noble@sha256:3de745b23fc4b33fccbcb3f592ee52dd5c80ce79f19f839c825ce23364e403c1`. Viewports: desktop 1200 x 1000 and mobile 390 x 844, English locale. Screenshots capture the viewport; no native phone keyboard is present.

| View | Desktop | Mobile |
| --- | --- | --- |
| Grouped inventory / master thumbnails | [Desktop](grouped-desktop.png) | [Mobile](grouped-mobile.png) |
| Individual batches / edit and photo actions | [Desktop](individual-desktop.png) | [Mobile](individual-mobile.png) |
| Fast manual expiry entry | [Desktop](fast-date-desktop.png) | [Mobile](fast-date-mobile.png) |
| OCR success / explicit manual correction | [Desktop](ocr-success-desktop.png) | [Mobile](ocr-success-mobile.png) |
| Unsupported-image fallback / retained draft | [Desktop](ocr-error-desktop.png) | [Mobile](ocr-error-mobile.png) |
| Batch-specific photo management | [Desktop](batch-photos-desktop.png) | [Mobile](batch-photos-mobile.png) |

[Checkpoint receipt](results.json) records 27 successful checks and sanitized upload MIME/SHA-256 evidence. It contains no session cookie, CSRF value, password, signed URL or original user image. Successful OCR uses actual Tesseract. OFF metadata/master image have a fixture-only upstream stub; timeout and network failure are deliberate controlled injections. No compiled application test bypass is used.

These captures do not establish physical smartphone camera/gallery, installed PWA, OS Back/keyboard, live OFF availability or Synology Docker 20.10.3 acceptance. Follow the [separate practical acceptance checklist](../v2.0.1-usability.md#suggested-owner-acceptance-separate-authorization).
