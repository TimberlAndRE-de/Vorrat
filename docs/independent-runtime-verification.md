> Historical runtime-migration report. The then-existing web backup/restore
> checks below were removed by revised Issue #3. Current external persistence
> and recovery procedures are in [external-backups.md](external-backups.md).

# Independent runtime verification

Historical report for issue #4, before authentication. Current access controls
and limitations are documented in [authentication.md](authentication.md).

Scope: issue #4, existing draft PR #9 against develop. Application version remains
1.2.0; v1.3.0 is under development. Authentication and publishing are separate work.

## Decisions and audit

The existing migration already removed the external publishing credentials,
legacy runtime scripts, backend path rewriting, mobile identities and old OCI
source URL. Review found remaining integration wording in translations, comments,
smoke tests, and pairing behavior. These are removed; the pairing QR now uses the
configured server URL or web origin rather than forcing port 8099.

The repository-wide case-insensitive audit covered tracked source, workflows,
platform projects, web metadata, tests, scripts, docs, URLs and packaging. The MIT
copyright in LICENSE remains unchanged and is included in the container. Historical
changelog prose, commit identifiers and original issue numbers are preserved;
links to the former repository were removed without assigning those numbers to
local issues. Historical integration/release-tooling entries describe past work,
not supported installation or publishing instructions. The GitHub fork relation
and Git history are preserved. No external publishing workflow remains.

The default runtime remains root for compatibility with existing root-owned
volumes. Explicit non-root operation is supported with a pre-provisioned writable
/data mount. No ownership rewrite, extra runtime package or schema change is
introduced. The entrypoint uses fail-fast migration followed by exec of Uvicorn.
Shell scripts use LF endings; the Docker context excludes local environments,
databases and uploads. The Compose restart policy remains "no".

## Dependency and SDK fixes

CI previously followed latest stable Flutter, unlike the production 3.44.0 image.
CI now pins 3.44.0 and verifies the installed SDK against the Dockerfile. Analysis
remains strict. Flutter 3.44.0 includes Dart 3.12.0, compatible with the project's
^3.11.0 requirement. Pub resolved only the SDK-constrained matcher (0.12.18 to
0.12.19), meta (1.17.0 to 1.18.0), and test_api (0.7.9 to 0.7.11) updates.

The targeted `uv lock --upgrade-package certifi` updates certifi 2026.6.17 to
2026.11.20; all other package versions are unchanged. uv 0.13.13 regenerated the
lock format; the runtime's uv 0.11.28 successfully reads it and passes lock --check.
The [reviewed advisory](https://github.com/advisories/GHSA-6q48-6c7w-9gw2)
identifies CVE-2026-144304 as fixed from 2026.10.18. No ignore rule is added.

Missing-container diagnostics now check existence before requesting logs. Build,
scan and readiness failures still fail their jobs. Workflow permissions are
contents: read, with PR/push coverage for develop/main and manual dispatch.
Dispatch may require this workflow to exist on the default branch; do not merge
solely to enable it. Docker CI additionally checks seeded inventory persistence.

## SDK modernization follow-up

A future SDK upgrade should migrate the deprecated Material imports and
GlobalMaterialLocalizations usage reported by newer stable SDKs. Handle it as a
focused frontend task, updating CI and Docker together and rerunning analysis,
widget tests, localization, web build and mobile builds. Do not suppress findings.
The backend currently warns about Starlette TestClient's future httpx2 migration;
that dependency modernization is separate from this targeted security update.

## Verification results (2026-12-08)

- Flutter 3.44.0 / Dart 3.12.0: analysis reports no issues; 90 tests pass;
  German/English localization completeness passes; web production build passes.
- Alpine Linux / Python 3.12.16: lock check, frozen sync, app import and all
  178 backend tests pass. Warnings: future TestClient httpx2 migration and a
  local bind-mount pytest-cache permission warning.
- Windows / Python 3.14.3: 177 tests pass; the Linux-specific timezone test
  cannot run because Windows lacks time.tzset. The Linux suite covers it.
- Full standalone Docker image build succeeds. Trivy 0.77.0 with the existing
  fixable HIGH/CRITICAL policy reports zero findings for Alpine/Python packages.
- The image dependency checker matches all 29 locked runtime packages. The live
  smoke suite passes health, CORS, image upload/replacement, web root, numeric
  validation, CSV download and database/photo backup-restore round trip.
- Fresh startup completes all migrations. Upgrade from the seeded baseline
  preserves every row in all nine tables and the uploaded image SHA-256.
  Both health endpoints return status ok and version 1.2.0; the web root serves
  the expected standalone base href.
- A dedicated UID/GID 10001 starts and serves health with a writable data volume
  (including its uploads directory). Root and non-root servers shut down cleanly
  with Uvicorn process 1 and exit code 0 after docker stop.
- An intentionally invalid database directory causes migration failure and exit
  code 1 before Uvicorn starts. The actual production deployment was not touched.
- The additional CI seed/start/readiness/snapshot step also passes locally.
- One live TLS Open Food Facts lookup for 3017620422003 succeeds with the updated
  certifi bundle and independent project User-Agent.
- The first Windows Docker checkout needed LF normalization before its entrypoint
  could execute; .gitattributes now enforces this for subsequent checkouts.

## Repeating the data preservation check

Use disposable volumes only. `backend/scripts/runtime_fixture.py` seeds a
migrated empty database, snapshots every table and hashes uploaded images. The
seed includes products, alternate barcodes, stock, categories, locations, shopping
lists, consumption history and custom settings. `check` compares every row and
upload byte after container startup. CI generates the v1.2.0 schema using the
unchanged migration chain; local validation also uses baseline source at
35bc38b0c5f3a30d6a6556a46077312579db0b62. Models and migration files have no diff
from that baseline. This is representative synthetic data, not a production copy.

Actual Docker Engine 20.10.3 / Synology and native Android/iOS builds require
platform validation. Local tests use Docker Desktop Engine 29.7.2 on linux/amd64.
The application must remain private until authentication/access control is
implemented and verified. A clean vulnerability scan does not provide it.

## Repository metadata limitation

GitHub's repository description still mentions the former integration. The
connected GitHub tools expose no repository-settings mutation, so the owner
should change the description to the standalone application summary. This text
is not a runtime dependency. The fork relationship may remain.
