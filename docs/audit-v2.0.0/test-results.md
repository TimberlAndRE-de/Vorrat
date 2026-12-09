# Test results, environment and reproducibility

Audited source: `971d723280dd0f15515ed4c1a03e0c60b933fc0c` (develop).
Application version **1.3.1**. Test date 2026-12-09. No application fixes,
migrations, dependencies or workflows were changed.

## Existing automated checks

Baseline hosted CI [48366475122](https://github.com/TimberlAndRE-de/Vorrat/actions/runs/48366475122)
completed successfully on the exact source SHA. Backend, frontend and Docker
jobs passed; publish was skipped. The audit documentation PR runs the unchanged
suite again; its final exact head/run is recorded in the PR and handoff, separate
from this source-baseline result.

| Check executed locally at the baseline | Result |
| --- | --- |
| `uv lock --check`, frozen sync, app import, complete backend pytest | **439 passed**; 196.11 s |
| Flutter generation and strict `analyze --fatal-infos --fatal-warnings` | Pass; no analysis issues |
| Complete Flutter widget/unit tests | **164 passed** |
| DE/EN ARB completeness | Pass |
| Complete release/publisher/redirect security unittest suite | **59 passed** |
| Exact-source linux/amd64 production Docker build and archive/config/version verification | Pass, Docker schema2/gzip |
| Workflow actionlint and production Compose policy | Pass |
| Final-image dependency consistency | All **34 locked packages match** |
| Trivy existing fixed HIGH/CRITICAL gate | Pass, zero findings in selected gate |
| Actual application local-registry redirects/promotion/immutable aliases/latest monotonicity | Pass; disposable local registry only |
| Container health, authenticated smoke, root web document and CSV download | Pass |
| Original startup fixture preservation | All **16 tables and 1 original upload** preserved |
| Cold whole-volume capture and isolated recovery | Pass; integrity/FKs, exact inventory/identity/media/notification preservation, revoked restored sessions/tokens, fresh login and untouched rollback source |
| Real HTTPS reverse proxy | Pass; cookie/IP/Host/Origin/CSRF, media/token/OCR boundary and corrected between-pull rearming/acknowledgement |
| Actual local OCR with malformed/over-budget input and resource limits | Pass, network-disabled test container |

The existing suite contains **662 tests**. Existing local warnings were the
Starlette/httpx TestClient deprecation and unwritable local pytest cache; hosted
tests do not establish device acceptance. Docker emitted its existing generic
`SecretsUsedInArgOrEnv` naming warning for AUTH_DATABASE_URL, whose configured
value here is a SQLite path, not a password. No security gate was weakened.
Windows PowerShell can label native stderr notices as NativeCommandError;
program assertions/summaries and completed hosted jobs were used to distinguish
notices from failures. Scanner results apply only to the recorded image/database
and selected fixed HIGH/CRITICAL policy, not all possible vulnerabilities.

## Independent audit probes

- **18 backend probes** completed: fourteen defect observations (including three
  stale-batch operations) and four independent role-matrix cases. Network fixtures
  were controlled HTTPX transports/barriers; no intrusive third-party requests.
- **26 UI probes** completed across both locales: six requested viewports plus
  landscape, keyboard constraints, numeric submission, use-by label, old-date
  navigation and 200% notification text. **26 synthetic screenshots** are retained.
- **85 supported method/path policies** inventoried, including docs and upload
  HEAD; no supported API method lacked a policy. Unlisted methods/routes deny.
- The first UI harness run surfaced two uncaught async date-picker assertions;
  the final harness captures those expected baseline errors explicitly. No widget
  or application behavior was repaired. A benchmark harness import-path setup
  error was corrected in the harness only before the final successful run.

These probes intentionally assert the **observed defective behavior**, so their
passing result is evidence of the findings, not release acceptance. See
[reproductions](evidence/reproductions.jsonl), [UI observations](evidence/ui-results.jsonl),
[policy inventory](evidence/route-inventory.json) and runnable sources in
[evidence](evidence/README.md). Existing application tests remain untouched.

## Environment and resource measurements

- Host shell/workspace: Windows PowerShell; Git git version 2.56.1.windows.2.
- Docker Desktop Engine **29.7.2**, Linux amd64,
  **12 logical CPUs** and **16,692,490,240 bytes**
  visible memory. Linux kernel reported by the benchmark: Linux-6.6.87.2-microsoft-standard-WSL2-x86_64-with.
  Exact CPU model/NAS disk hardware was not recorded; CPU capacity is reported as
  exposed vCPUs. This is **not the physical Synology**.
- Runtime Python **3.12.16**, SQLite **3.53.4**; Flutter
  **3.44.0**, Trivy **0.69.3**, actionlint **1.7.12**. uv/base images/actions are
  the unchanged repository pins. [Environment JSON](evidence/environment.json).
- Verified local config digest: `sha256:e6a26b935a458454211c3d8e2524159073faf17fbd72c584108f2a5d340e6b28`. Image label source
  is the exact baseline and version 1.3.1. Local Docker inspect size:
  **78,114,975 bytes**. Docker Desktop aggregate disk
  accounting differs from inspect; local/hosted compressed artifacts need not be
  bit-identical across builders. The release publisher verifies one tested
  artifact within its own run and does not rebuild in the write job.
- Fresh-volume Docker-run-to-HTTP-readiness: **8.457 s**,
  including Docker start/migrations/imports and polling overhead. A single cold
  sample is not a startup SLA. The sample after readiness was
  87.92MiB / 15.55GiB with CPU 11.98%;
  the later idle sample after an additional 10 s was
  **87.92MiB / 15.55GiB**, CPU **0.10%**.
  [Raw startup data](evidence/startup.json). Docker stats is container working
  memory, not a per-module RSS attribution. Baseline hosted post-smoke idle sample
  was 71.43 MiB on its different runner.
- Real Tesseract **5.5.1** generated-label result: **1.982 s**, child peak
  **67,392 KiB** across valid and invalid/over-budget cases;
  models **5,638,524 bytes**. Limits remain 384 MiB address space,
  8 CPU seconds, 12 wall seconds and one worker. This measures a clean synthetic
  label, not wrinkled packaging or camera quality. No resident OCR worker,
  notification timer or extra service was introduced.

## Synthetic SQLite benchmark

Each dataset has five unit-amount batches per product, one date two days ahead,
low-stock threshold 10, notifications enabled and twice as many activity rows as
batches. Runs are direct SQLAlchemy/router-function calls on **in-memory SQLite**
inside the exact image, with fresh sessions, not full HTTP/network/NAS I/O.
The limited-stock value is the median of three calls; remaining timings are single
samples. SQLite row loads/statements and query plans are counted explicitly.
Process high-water memory includes imports, seed generation and prior cases, not
an isolated request allocation. Images/OFF data are not included in these tables.

| Batches/products/activity | Stock limit 25 median / loaded | Full stock | Search + limit | Activity page 30 | Notify cold | Notify unchanged | Horizon change / SQL statements | SQLite allocated bytes after two episodes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100 / 20 / 200 | 0.0034 s / 100 rows | 0.0056 s | 0.0048 s | 0.0024 s | 0.0319 s | 0.0067 s | 0.0844 s / 406 SQL | 327,680 |
| 1000 / 200 / 2000 | 0.0227 s / 1000 rows | 0.0833 s | 0.0051 s | 0.0019 s | 0.2595 s | 0.0511 s | 0.9891 s / 4006 SQL | 1,851,392 |
| 5000 / 1000 / 10000 | 0.1420 s / 5000 rows | 0.2896 s | 0.0055 s | 0.0015 s | 1.3799 s | 0.3276 s | 4.7889 s / 20006 SQL | 8,536,064 |

At 5000 batches the limited response still loads all 5000 objects. The stock
product filter plan is `SCAN stock_entries`; activity paging uses
`ix_activity_time`. Horizon changes execute 20,006 statements under the writer
reservation. The largest process high-water RSS was 124,048 KiB. See TECH-008;
these results identify scaling costs rather than proving a practical small-home
latency failure. Search for a selective synthetic name was much cheaper.

Allocated pages are a storage proxy, not physical file/WAL/fsync measurements.
Event/receipt/activity/archive retention can grow persistently; no long-term NAS
soak or production capacity estimate was attempted. Existing batch bounds allow
12 photos and 60 MiB of normalized originals per live batch plus thumbnails;
archived/legacy/OFF files need independent capacity monitoring. OFF cache cleanup
remains conservatively deferred where provenance cannot be proved.

## Security and deployment evidence boundaries

Read-only repository rulesets were inspected and saved; main PR/status rules
and tag protections are present as recorded. The classic branch-protection API
returned 403 to the integration. No rules/settings changed and no package
publication/visibility operation occurred. The existing owner-approved zero
required-review-count configuration is described rather than replaced by an
invented second-reviewer requirement. Public review history was inspected for
PRs #23–#26, including the resolved rearming finding; related open issues are
#5/#6/#7/#8/#20. No finding issues were created.

Physical Synology/DSM/Docker 20.10.3, actual bind ownership, Dockhand/Restic/Garage
backup/restore, camera/PWA/native secure storage, screen reader/contrast/dark-theme
runtime and actual existing-n8n import/delivery remain unverified. Full browser
cross-tab, release-calendar and lost-response create-stock end-to-end testing were
not performed. OFF/image external requests were source/fixture reviewed; no live
service load, DNS infrastructure attack or exploit attempt was made. This is not
a formal external penetration test or organizationally independent sign-off.

No production data/mount, TIMBERHOME infrastructure, Git tag, GitHub Release,
GHCR image or n8n workflow was modified. Temporary synthetic containers/volumes
were removed. Application source/migrations/dependencies/workflows and all five
version sources are unchanged. The final docs-only diff and machine-readable
findings/links are validated before push.
