# Sanitized audit evidence

All application source and references target
`971d723280dd0f15515ed4c1a03e0c60b933fc0c`. These are generated synthetic records,
not production data. No cookies, passwords, bearer secrets, signed URLs or backup
credentials are retained.

| Artifact | Meaning |
| --- | --- |
| `baseline-ci.json` | Exact develop baseline and successful hosted run |
| `pr-review-context.json` | Public feature reviews/follow-ups inspected for PRs #23–#26 |
| `repository-rules.json` | Read-only observed rulesets; classic protection API limitation |
| `environment.json` | Selected tool/runtime/resource metadata and exact image provenance |
| `runtime-licenses.json` | Installed OS/Python license metadata, not source compatibility certification |
| `route-inventory.json` | 85 supported method/path authorization and token-scope entries |
| `reproductions.jsonl` | 18 backend probes: 14 defect observations and four independent role-matrix cases |
| `ui-results.jsonl` | 26 actual-widget viewport/input observations; expected defects are recorded explicitly |
| `benchmarks.json` | Three synthetic dataset sizes, SQL/load counts, timings, query plans, allocated pages |
| `startup.json` | Fresh localhost-only container readiness and post-readiness memory sample |
| `check-results.json` | Consolidated existing suites and isolated integration checks |

The Python/Dart harnesses in this directory are audit documentation, excluded
from the application test locations. **They intentionally assert observed
baseline defects**, so their passing result is not application acceptance.
During remediation, turn the reproductions into desired-behavior regressions;
do not change the audited baseline to make these historical observations green.
Use the exact baseline in a separate checkout when reproducing this report.

`reproduce_test.py` reuses only the repository's synthetic pytest fixture. OFF
responses use HTTPX MockTransport; the writer-lock probe uses a controlled event
barrier and its own file-backed SQLite database. The regular stock/UUID/photo/
session tests are unchanged. `benchmark.py` uses in-memory SQLite, not NAS disk;
allocated pages are a database-size proxy, not measured filesystem/WAL usage.

`ui_probe_test.dart` imports the existing synthetic screenshot helper, renders
actual widgets with Material 3/test fonts and captures controlled async errors.
It does not repair the widget, alter application files or simulate a real camera.
The numeric payload is recorded after submission; screenshots capture the input
state. Keyboard images simulate layout insets without drawing an OS keyboard.
The old-date assertion is a debug-widget observation, not a proven release crash.

Run only against disposable data. Example Linux/Docker commands from the exact
baseline checkout (local image names are examples, not published images):

```sh
docker build --target backend-builder -f vorrat/Dockerfile -t vorrat-audit-builder .
docker run --rm \
  -v "$PWD/backend:/src:ro" -v "$PWD/docs/audit-v2.0.0:/audit" -w /src \
  -e UV_PROJECT_ENVIRONMENT=/tmp/audit-env -e PYTHONPATH=/src:/src/tests \
  -e AUDIT_OUTPUT=/audit/evidence/reproductions-rerun.jsonl \
  vorrat-audit-builder sh -c 'uv sync --frozen && uv run pytest -p conftest -p no:cacheprovider -q /audit/evidence/reproduce_test.py'

docker run --rm --network none -e PYTHONPATH=/app \
  -v "$PWD/docs/audit-v2.0.0:/audit" --entrypoint python BASELINE_IMAGE \
  /audit/evidence/benchmark.py

docker run --rm -v "$PWD:/repo" -w /repo/frontend \
  -e SCREENSHOT_DIR=/repo/docs/audit-v2.0.0/screenshots \
  -e AUDIT_EVIDENCE=/repo/docs/audit-v2.0.0/evidence \
  ghcr.io/cirruslabs/flutter:3.44.0 \
  flutter test ../docs/audit-v2.0.0/evidence/ui_probe_test.dart
```

Build `BASELINE_IMAGE` using the unchanged production Dockerfile at the pinned
baseline, with version 1.3.1 and the baseline VCS_REF. The actual audit used its
verified Docker-format archive and config digest; see test-results.md. Docker
archive/registry/HTTPS/recovery/Trivy commands used the existing scripts and
isolated volumes, never a production mount. Re-running a harness can append to
its output; preserve the committed evidence or direct rerun output elsewhere.
