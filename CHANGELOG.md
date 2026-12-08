# Changelog

## 1.3.0 (prepared; not yet published)

First independent release: standalone runtime, authentication/user management,
secure API/media and scoped integration tokens, external backup/recovery support
and gated image publishing. See [finalized English release notes](docs/release-notes-v1.3.0.md)
for upgrade requirements and the owner-deferred physical backup acceptance.

Historical entries below describe inherited development. Issue numbers refer to
the original project and are retained as historical identifiers, not local issues.

## 1.2.0 (2026-07-27)


### Features

* add a currency setting and format prices with it (73bb3ae), closes #324
* **backend:** surface the value of what left stock (b4da7fd), closes #321
* consume a per-product default amount instead of the whole batch (f3ac6fb), closes #332
* **frontend:** add an in-app consumption/waste history screen (5dd59aa), closes #322
* **frontend:** consume an already-opened batch before a sealed one (93777e2), closes #331
* **frontend:** duplicate a product to reuse its defaults (27183f8), closes #334
* **frontend:** let a new location be typed straight into the product form (478162b), closes #338
* **frontend:** offer to add a ticked-off shopping list item to stock (29e4abd), closes #323
* merge a duplicate product into another (9a2ad19), closes #333

## 1.1.0 (2026-07-27)


### Features

* **backend:** back up uploaded product photos alongside the database (2993b77), closes #325
* **backend:** list what needs using up in /api/stats (ad24d51), closes #327
* **frontend:** edit a stock batch instead of deleting and re-adding it (45a0805), closes #319


### Bug Fixes

* **backend:** exclude does_not_spoil products from earliest_expiry (cf42aac), closes #320
* **backend:** fold UPC-A/UPC-E barcodes into their EAN-13 form (c4fbe3a), closes #328
* **backend:** migrate an older-schema backup before swapping it in (1d49ba0), closes #326
* **frontend:** give uploads their own timeout and a progress dialog (92fbdc1), closes #335
* **frontend:** name the insecure origin when the browser withholds the camera (6c422fd), closes #329

## 1.0.0 (2026-07-21)


### Features

* **backend:** add per-product does_not_spoil flag and expiring-soon override (#292) (9fea2da)
* **frontend:** add does-not-spoil toggle and expiring-soon override to product edit (#292) (84fa293)
* **frontend:** group shopping list by category (#293) (0314d4d)


### Bug Fixes

* **backend:** compare consumption-log since/until against UTC, not local date (2fc3e5c)
* **backend:** reject valid-but-foreign SQLite files on backup restore (#289) (9c345fa)
* **backend:** restrict cached product image_url fetches to public hosts (#288) (fa20647)
* **backend:** update smoke test for the #288 SSRF guard (fe2ff75)
* **frontend:** add INTERNET permission to release APK manifest (#287) (2965d98)
* **frontend:** give stock stat tiles distinct expired/expiring filters (#295) (8055b33)

## 0.21.2 (2026-07-19)


### Bug Fixes

* **backend:** harden /api/backup/restore validation and stop blocking the event loop (592b718)
* **backend:** make CSV formula-injection escaping losslessly reversible (e3e482d)
* **backend:** prevent path traversal via product image_url deletion (5f74c7b)
* **backend:** stream remote product image downloads to enforce the size cap (4606b79)
* **backend:** surface OFF outages from refresh-from-off as 503, not 500 (51c5cac)
* **frontend:** map finite_number validation errors to a friendly message (6c44c66)

## 0.21.1 (2026-07-19)


### Bug Fixes

* **backend:** enable Alembic batch mode for safe SQLite schema changes (#263) (dc9539f)
* **frontend:** add bottom padding so FAB doesn't cover last list row (#253) (1e556ba)
* **frontend:** dedupe low-stock shopping list action and add persistent banner state (#254) (3fad896)
* **frontend:** grouped stock total reflects true stock, not filtered subtotal (#255) (057c3a7)

## 0.21.0 (2026-07-19)


### Features

* **backend:** introduce pytest unit test suite with TestClient (db40751), closes #261


### Bug Fixes

* **backend,frontend:** surface OFF network failures as 503, not a false 404 (dd273ab), closes #260
* **frontend:** localize scan screen's camera error fallback text (d162fee), closes #251
* **frontend:** show a friendly, localized reason for save errors instead of raw backend JSON (8cf8d71), closes #250

## 0.20.0 (2026-07-18)


### Features

* **products:** cache external product images locally instead of hotlinking (#262) (185f527)

## 0.19.0 (2026-07-18)


### Features

* **backend,frontend:** in-app SQLite backup/restore from Settings (e1d063a), closes #212
* **products:** upload a custom product photo (#210) (77b7cc1)

## 0.18.3 (2026-07-18)


### Bug Fixes

* **backend:** escape CSV formula injection in stock and consumption log exports (0568b14), closes #226

## 0.18.2 (2026-07-18)


### Bug Fixes

* **backend:** add location name validation and normalization (6308cf7)
* **backend:** bound CSV import size and move it off the event loop (e2c5eaa)
* **backend:** enforce global barcode uniqueness across primary and alternate codes (34be439), closes #223
* **backend:** make stock undo server-authoritative (b30f54a), closes #224
* **backend:** preserve purchased_date/opened_at/price/quantity_unit in stock CSV round-trip (28bb425)
* **backend:** reject NaN and infinity in float request schemas (095a3fc)
* **backend:** reject NaN and infinity in float request schemas (ccaa60d)
* **backend:** use effective expiry consistently in filters and response (3056fe3), closes #225
* **frontend:** apply a bounded timeout to every ApiClient request (39c6747), closes #233
* **frontend:** bucket and display expiry by effective_expiry_date (1fa3820), closes #225
* **frontend:** drop client stock data from undo call (d8f68b9), closes #224
* **frontend:** guard StockProvider.refresh against stale slow responses (4b40b13)
* **frontend:** icon-only fallback for product batch action row (d5ffbec)
* **frontend:** icon-only fallback for stock item action row (21ebe28)
* **frontend:** keep stock filter pills on one line (bca877c)


### Performance Improvements

* **backend:** eliminate N+1 barcode queries in GET /api/products (abb4d46)
* **backend:** reuse a lifecycle-managed HTTP client for OFF lookups (6d21c94)

## 0.18.1 (2026-07-18)


### Bug Fixes

* **frontend:** pin stock stat-strip labels to one line (7fb11a3)
* **frontend:** wrap stock item action buttons instead of clipping them (e30a5dc)

## 0.18.0 (2026-07-16)


### Features

* **backend:** add optional price tracking to stock entries (742e294), closes #126
* **shopping-list:** allow categorizing free-text shopping list items (430afd1)
* support multiple barcodes per product (23b4224), closes #208


### Bug Fixes

* **frontend:** guide native users to Settings when no server URL is set (421b108)
* **frontend:** style SnackBars to match the app's light/dark theme (d85ec87)
* **frontend:** update scan_mode_test for the new price field (9b6cffc)

## 0.17.1 (2026-07-15)


### Bug Fixes

* **frontend:** check for a duplicate product name on barcode-scanned adds too (e5ce6cb)

## 0.17.0 (2026-07-15)


### Features

* **frontend:** revamp UI to match new wireframe design (233ce57)

## 0.16.1 (2026-07-15)


### Bug Fixes

* **backend:** no-cache static assets so add-on updates don't need a hard reload (#179) (18d45b5)
* **frontend:** auto-dismiss Undo SnackBars instead of staying open forever (#178) (8d7fa22)
* **frontend:** visual polish pass for empty states, filter rows, and dark theme (ce31809), closes #199

## 0.16.0 (2026-07-15)


### Features

* **ci:** carry the release CHANGELOG.md into the HA add-on wrapper repo (5899ec5), closes #193


### Bug Fixes

* **frontend:** correct German l10n gender agreement and quote style (beacaf7)

## 0.15.0 (2026-07-15)


### Features

* **frontend:** add bulk consume/delete/move to StockProvider (e207377)
* **frontend:** add selection-mode UI for bulk stock actions (#123) (1eb8096)

## 0.14.1 (2026-07-15)


### Bug Fixes

* **backend:** cache genuine OFF 404 responses as not-found instead of retrying (5a8f1c6), closes #183
* **backend:** escape X-Ingress-Path before splicing into base href (5919499)
* **backend:** make consumption log 'until' filter inclusive of the whole day (9d5beab), closes #185
* **backend:** treat default_open_shelf_life_days=0 as a real value, not unset (ca2e85c)
* **backend:** URL-encode barcode before building the OFF request URL (a5902aa), closes #182
* **ci:** guard fromJSON(pr) in release-please workflow, sync uv.lock (798e143), closes #191

## 0.14.0 (2026-07-14)


### Features

* **android:** wire release signing config for Play Store builds (4320646)
* **backend:** add /api/stock/undo/{log_id} to reverse a consume atomically (0cd9a43), closes #160
* **frontend:** wire Undo through the new atomic /stock/undo endpoint (#160) (9135704)


### Bug Fixes

* add NSCameraUsageDescription for iOS camera access (#161) (c694840)
* **backend:** preserve shopping-list items when deleting a linked product (0ab9b52), closes #157
* **backend:** reject PATCH that would drop shopping-list item's product_id and name (18160ba), closes #158
* **backend:** reject stock consumes that exceed an entry's remaining amount (5b596c8), closes #156
* **backend:** return clean 4xx instead of 500 for bad FK refs and duplicate barcodes (256a30c), closes #159
* **frontend:** validate consume amount against available stock (7b226ad)
* remove unsupported armv7 architecture (#165) (58a8fe0)
* update overconsume smoke test for the consume response shape from #160 (f58aa4c)

## 0.13.0 (2026-07-14)


### Features

* **backend:** add target_stock_level to Product (#117) (8dffb25)
* **backend:** restock to target_stock_level in add-low-stock (#117) (09f13da)
* **frontend:** edit target_stock_level on the product screen (#117) (73ac6c3)
* roll out the new logo as favicon, app icon, and HA add-on icon (5f16135)

## 0.12.0 (2026-07-14)


### Features

* add bulk consume/delete/move endpoints for stock entries (#123) (ebf2cf8)
* add bulkConsumeStock/bulkDeleteStock/bulkMoveStock to ApiClient (#123) (e69f1f6)
* add consumption-log CSV export endpoint (#127) (191ae00)
* add consumption-log CSV export to Settings (#127) (bb07cd1)
* add NavigationRail for wide-screen layout (#135) (405ed94)
* add quantityUnit field to ConsumptionLogEntry model (#118) (da5ab2e)
* add undo to swipe consume/spoil and shopping-list delete (#137) (f66a1bb)
* **backend:** add limit/offset pagination to list endpoints (#114) (8524090)
* cap and center shell content width on wide screens (#135) (640d1fe)
* debounce live search on Products screen (#140) (d758528)
* debounce live search on Stock screen (#140) (919f336)
* expose quantity_unit in consumption-log response and CSV export (#118) (3e45692)
* expose the consumption-log until param in the API client (#121) (c10e507)
* **frontend:** add limit/offset params to paginated list client methods (#114) (cf2c0a5)
* generate/show QR labels for products (#105) (f47a9c7)
* retry off_client network calls with backoff (#120) (4f6db1d)
* snapshot quantity_unit onto ConsumptionLog at write time (#118) (35d168c)


### Bug Fixes

* add missing tooltip to the add-location button (#139) (e3d9518)
* add pull-to-refresh to Categories, Locations and Products screens (#139) (15bc40d)
* make the Settings screen scrollable (#134) (72f9749)
* show inline validation instead of silently ignoring bad dialog input (#139) (b7fdee9)
* strip trailing .0 from whole-number amount displays (#133) (f8b2a56)
* use decimal keyboard for the add-to-stock amount field (#139) (d591810)

## 0.11.0 (2026-07-14)


### Features

* add AddBatchSheet widget for inline batch entry (#98) (241d177)
* add CSV bulk import endpoint for stock (#95) (4432718)
* cache Open Food Facts lookups with a TTL (#96) (de774ff)
* import stock from CSV on the Settings screen (#95) (44221a9)
* keep Add mode on the scan screen for known products (#98) (44e212b)
* make the Open Food Facts base URL configurable (#97) (94e4565)


### Bug Fixes

* clamp float residue when consuming stock to zero (#92) (47c22cd)
* delete consumption log rows with their product (#91) (d9533c7)
* don't cache OFF network errors as not-found (#96) (9c04959)
* handle location-load failure in the add-batch sheet (#98) (f95e43f)
* keep pending scans reachable when the Scan tab is hidden (#94) (d283368)
* surface errors when deleting a stock entry (#93) (3adda0e)

## 0.10.0 (2026-07-14)


### Features

* add /api/stats summary endpoint for HA sensors (#35) (e6f5692)
* add shopping list CRUD router (#88) (fdd0752)
* add shopping list model and API client methods (#88) (06250b7)
* add shopping list screen and tab (#88) (c6eaa8a)
* add ShoppingListItem model and migration (#88) (de930c0)


### Bug Fixes

* harden category resolution, swipe-consume, and scan-open against silent failures (#84) (385f53b)
* tolerate concurrent seeding of the singleton app_settings row (#78) (#86) (8a432d9)

## 0.9.0 (2026-07-13)


### Features

* add a setting to disable Open Food Facts category suggestions (#79) (493a2c2)
* category becomes a real entity with an autocomplete field (#77) (4b033bf)
* choose the scan action up front instead of after each scan (#82) (c1e7211)
* prefill the OFF category suggestion instead of just hinting it (#80) (f0f4357)
* quantity unit as a dropdown instead of free text (#67) (dcc33a3)
* quick use/spoil buttons and swipe actions on stock items (#81) (002c291)
* use a lock-open icon for the mark-as-opened action (#76) (b1784e6)

## 0.8.0 (2026-07-13)


### Features

* category filtering plus a non-committal OFF prefill (#64) (f1e57e1)
* highlight low stock via a per-product threshold (#65) (818dca2)
* let scanning a known barcode open/consume/discard existing stock (#66) (f508b9f)
* make barcode scanning a platform-defaulted setting (#59) (9e16c79)
* remove the Brand field (#62) (dae7949)
* warn on likely duplicate barcode-less product names (#63) (30b6e85)


### Bug Fixes

* trim whitespace when storing/matching barcodes (#61) (955a974)

## 0.7.0 (2026-07-13)


### Features

* add a per-product detail view showing all its batches (#32) (80eb0c3)
* add a way to refresh a product's data from Open Food Facts (#40) (b9a61b5)
* add an expiry breakdown view (#34) (4fd3bb7)
* add CSV export of current stock (#51) (339e76f)
* add manual barcode entry as a scan fallback (#37) (b767b44)
* add product management (list + edit) to the frontend (#43) (832bd27)
* add scan history for quick re-scans (#38) (cf36cbc)
* add search and sort controls to the Stock overview (#30) (fee1798)
* group Stock overview by product with total quantity (#29) (e98b2e2)
* make the 'expiring soon' threshold configurable (#33) (3723395)
* prefill amount/unit from OFF's quantity data (#42) (c936424)
* set up Flutter i18n with English and German (#48) (5956b8c)
* show relative time for best-before and purchase dates (#53) (e454e0b)
* show the OFF product image and a review hint before saving (#39) (f994c67)
* track used vs. spoiled stock, with a simple waste summary (#52) (73e4891)
* track when a stock entry was opened (#50) (93b342b)
* validate barcode format before running a lookup (#41) (0d88341)


### Bug Fixes

* reject empty product names (#45) (013c32c)
* reject non-positive amounts in StockEntryCreate/Update (#44) (6b929e3)

## 0.6.0 (2026-07-13)


### Features

* add a location filter to the Stock overview (#25) (58fff1a)
* add a locations management screen with rename/delete (#26) (7bf06ce)
* add a manual add-product flow that skips barcode scanning (#14) (673b932)
* add GitHub Actions CI (#18) (48da208)
* queue barcode scans locally when the server is unreachable (#27) (79cfdc2)
* sync queued barcode scans once back online (#28) (cdb2d6f)


### Bug Fixes

* hint at the Settings server URL on scan lookup failure (#17) (e8768b1)
* keep backend/app/__init__.py's __version__ in sync with releases (d579799)

## 0.5.0 (2026-07-13)


### Features

* auto-sync vorrat-hassio-addon on release (#19) (70198a4)

## 0.4.0 (2026-07-13)


### Features

* automate version bumps with release-please (#21) (8c4ec32)
* show a pairing QR code in the web UI's Settings screen (#12) (9efb031)


### Bug Fixes

* use annotation-based generic updater for YAML version bumps (#21) (6ba1d10)
